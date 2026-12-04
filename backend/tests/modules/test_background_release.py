import json
import os
import subprocess
import sys
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from time import monotonic, sleep
from uuid import uuid4

import joblib
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.session import acquire_transaction_lock
from app.main import create_app
from app.modules.alerts.models import Alert, AlertRule
from app.modules.audit.models import AuditLog
from app.modules.companies.models import Company, FinancialFeature
from app.modules.model_versions.models import ModelVersion
from app.modules.portfolio.service import CACHE_GENERATION_KEY
from app.modules.scores.models import Score, ScoreRevision
from app.modules.watchlist.models import Watchlist, WatchlistItem
from app.workers.celery_app import RUN_BATCH_SCORING, create_celery_app


ADMIN = "/api/v1/admin"
INFERENCE = "/api/v1/inference"
FEATURES = {"leverage": 0.9, "liquidity": 1.0}


def admin_headers(client, login):
    return {"Authorization": f"Bearer {login(client, 'admin')['access_token']}"}


def test_register_promote_and_rollback_in_running_api(seeded_settings, database, login, tmp_path):
    root = tmp_path / "registry"
    seeded_settings.model_artifacts_dir = root
    versions = []
    for version, auc, threshold in [("release-v1", 0.8, 0.7), ("release-v2", 0.9, 0.9)]:
        payload = joblib.load(seeded_settings.model_path)
        source = tmp_path / version / "model.pkl"
        source.parent.mkdir()
        joblib.dump(payload | {"threshold": threshold}, source)
        digest = sha256(source.read_bytes()).hexdigest()
        source.with_name("checksums.sha256").write_text(f"{digest}  {source.name}\n", encoding="utf-8")
        metadata = source.with_suffix(".metadata.json")
        metadata.write_text(json.dumps({
            "model_version": version, "metrics": {"auc": auc},
            "trained_at": "2026-01-02T03:04:05Z",
        }), encoding="utf-8")
        command = subprocess.run(
            [sys.executable, "-m", "scripts.register_model", "--model", str(source), "--metadata", str(metadata)],
            env=os.environ | {"DATABASE_URL": seeded_settings.database_url, "MODEL_ARTIFACTS_DIR": str(root)},
            capture_output=True, text=True, check=False,
        )
        assert command.returncode == 0, command.stderr
        identifier = json.loads(command.stdout)["id"]
        versions.append(identifier)
        with Session(database) as session:
            row = session.get(ModelVersion, identifier)
            assert row.stage == "staging"
            artifact = root / row.artifact_path
            assert artifact.read_bytes() == source.read_bytes()
            if os.name == "posix":
                # The host registrar and the Compose runtime use different UIDs.
                assert artifact.parent.stat().st_mode & 0o005 == 0o005
                assert artifact.stat().st_mode & 0o004
                assert artifact.with_suffix(".metadata.json").stat().st_mode & 0o004

    v1, v2 = versions
    with TestClient(create_app(seeded_settings)) as primary, TestClient(create_app(seeded_settings)) as replica:
        headers = admin_headers(primary, login)
        assert primary.post(f"{ADMIN}/model-versions/{v1}/promote", headers=headers).status_code == 200
        assert primary.post(f"{ADMIN}/model-versions/{v2}/promote", headers=headers).status_code == 200
        for client in (primary, replica):
            predicted = client.post(f"{INFERENCE}/predict", headers=headers, json={"features": FEATURES})
            assert predicted.status_code == 200, predicted.text
            assert predicted.json()["model_version"] == "release-v2"
            assert predicted.json()["prediction"] == 0
        explicit = primary.post(
            f"{INFERENCE}/predict", headers=headers, params={"model_version_id": v1}, json={"features": FEATURES},
        ).json()
        assert explicit["model_version"] == "release-v1" and explicit["prediction"] == 1
        info = primary.get(f"{INFERENCE}/model-info", headers=headers).json()
        assert info["feature_names"] == ["leverage", "liquidity"]
        assert info["threshold"] == 0.9 and info["metrics"] == {"auc": 0.9}
        assert info["trained_at"] == "2026-01-02T03:04:05Z"
        rolled_back = primary.post(f"{ADMIN}/model-versions/{v2}/rollback", headers=headers)
        assert rolled_back.status_code == 200, rolled_back.text
        assert rolled_back.json()["id"] == v1
        for client in (primary, replica):
            predicted = client.post(f"{INFERENCE}/predict", headers=headers, json={"features": FEATURES})
            assert predicted.json()["model_version"] == "release-v1"
            assert predicted.json()["prediction"] == 1

    with Session(database) as session:
        changes = session.scalars(select(AuditLog).where(
            AuditLog.action.in_(["admin.model_version.promote", "admin.model_version.rollback"]),
        ).order_by(AuditLog.id)).all()
        assert [(event.action, event.entity_id) for event in changes] == [
            ("admin.model_version.promote", str(v1)), ("admin.model_version.promote", str(v2)),
            ("admin.model_version.rollback", str(v1)),
        ]
        assert json.loads(changes[-1].payload)["previous_production_versions"] == ["release-v2"]


def wait_for_job(client, headers, task_id):
    deadline = monotonic() + 15
    while monotonic() < deadline:
        response = client.get(f"{ADMIN}/jobs/{task_id}", headers=headers)
        assert response.status_code == 200, response.text
        payload = response.json()
        if payload["status"] in {"SUCCESS", "FAILURE"}:
            assert payload["status"] == "SUCCESS", payload
            return payload["result"]
        sleep(0.05)
    pytest.fail(f"Celery did not finish task {task_id}")


@contextmanager
def running_batch_worker(celery, settings, log_path):
    queue = f"test-batch-{uuid4().hex}"
    node = f"{queue}@localhost"
    celery.conf.task_default_queue = queue
    environment = os.environ | {
        "ENV": "test",
        "DATABASE_URL": settings.database_url,
        "REDIS_URL": settings.redis_url,
        "MODEL_PATH": str(settings.model_path),
        "MODEL_ARTIFACTS_DIR": str(settings.model_artifacts_dir or settings.model_path.parent),
        "PYTHONPATH": str(Path(__file__).resolve().parents[2]),
        "LOG_LEVEL": "INFO",
    }
    with log_path.open("w", encoding="utf-8") as output:
        worker = subprocess.Popen(
            [sys.executable, "-m", "celery", "-A", "app.workers.celery_app:celery_app", "worker",
             "--pool=solo", f"--queues={queue}", f"--hostname={node}", "--loglevel=INFO",
             "--without-gossip", "--without-mingle"],
            cwd=log_path.parent, env=environment, stdout=output, stderr=subprocess.STDOUT,
        )
    try:
        deadline = monotonic() + 30
        while monotonic() < deadline and worker.poll() is None:
            if celery.control.ping(destination=[node], timeout=0.5):
                break
        else:
            pytest.fail(f"Celery worker did not start:\n{log_path.read_text(encoding='utf-8')}")
        yield
    finally:
        if worker.poll() is None:
            worker.terminate()
            try:
                worker.wait(timeout=15)
            except subprocess.TimeoutExpired:
                worker.kill()
                worker.wait(timeout=5)


def test_admin_batch_persists_ten_scores_and_alerts(seeded_settings, database, login, tmp_path):
    tables = [Watchlist.__table__, WatchlistItem.__table__, AlertRule.__table__, Alert.__table__]
    Base.metadata.create_all(database, tables=tables)
    try:
        with TestClient(create_app(seeded_settings)) as client:
            headers = admin_headers(client, login)
            url = f"{ADMIN}/jobs/batch-scoring"
            viewer = {"Authorization": f"Bearer {login(client, 'viewer')['access_token']}"}
            assert client.post(url, headers=viewer, json={"year": 2025}).status_code == 403
            with Session(database) as session, session.begin():
                version = ModelVersion(
                    version="test-v1", stage="production", artifact_path=seeded_settings.model_path.name,
                    artifact_sha256=sha256(seeded_settings.model_path.read_bytes()).hexdigest(),
                    metrics="{}", feature_names='["leverage","liquidity"]', threshold=0.7,
                    trained_at=datetime(2025, 1, 1),
                )
                session.add(version)
                for index in range(10):
                    company = Company(ticker=f"B{index}", name=f"Batch {index}", exchange="HOSE")
                    session.add(company)
                    session.flush()
                    features = FEATURES if index < 5 else {"leverage": 0.1, "liquidity": 2.0}
                    session.add(FinancialFeature(company_id=company.id, fiscal_year=2025,
                                                 feature_data=json.dumps(features | {"total_assets": 100})))
                version_id = version.id
            rule = client.post("/api/v1/alerts/rules", headers=headers, json={
                "name": "High risk", "rule_type": "score_threshold",
                "config": {"threshold": 0.7, "severity": "warning"},
            })
            assert rule.status_code == 201, rule.text

            celery = client.app.state.celery
            assert client.get(f"{ADMIN}/jobs/{uuid4()}", headers=headers).json()["status"] == "PENDING"
            client.app.state.redis.set(CACHE_GENERATION_KEY, uuid4().hex)
            dashboard = "/api/v1/portfolio/summary"
            assert client.get(dashboard, headers=viewer).json()["total_companies"] == 0
            with running_batch_worker(celery, seeded_settings, tmp_path / "batch-worker.log"):
                accepted = client.post(url, headers=headers, json={"year": 2025})
                assert accepted.status_code == 202, accepted.text
                task_id = accepted.json()["task_id"]
                result = wait_for_job(client, headers, task_id)
                assert (result["scored"], result["errors"], result["alerts_created"]) == (10, 0, 5)
                assert client.get(dashboard, headers=viewer).json()["total_companies"] == 10
                inbox = client.get("/api/v1/alerts", headers=headers).json()
                assert {item["ticker"] for item in inbox["items"]} == {"B0", "B1", "B2", "B3", "B4"}

                with Session(database) as session, session.begin():
                    rows = session.scalars(select(Score).order_by(Score.company_id)).all()
                    assert len(rows) == 10
                    assert all(row.model_version == "test-v1" and row.scored_at for row in rows)
                    assert [row.prediction for row in rows] == [True] * 5 + [False] * 5
                    assert rows[0].score == pytest.approx(0.82866, abs=0.001)
                    changed = session.scalar(select(FinancialFeature).where(FinancialFeature.company_id == rows[0].company_id))
                    changed.feature_data = '{"leverage":0.1,"liquidity":2}'
                    bad = session.scalar(select(FinancialFeature).where(FinancialFeature.company_id == rows[-1].company_id))
                    bad.feature_data = '{"total_assets":100}'
                    saved_id, saved_time = rows[0].id, rows[0].scored_at
                    saved_company_id, unchanged_id, unchanged_time = rows[0].company_id, rows[1].id, rows[1].scored_at

                celery.AsyncResult(task_id).forget()
                assert client.get(f"{ADMIN}/jobs/{task_id}", headers=headers).json()["status"] == "PENDING"
                with Session(database) as lock_session, lock_session.begin():
                    assert acquire_transaction_lock(lock_session, "load_financial_universe")
                    retry = celery.send_task(RUN_BATCH_SCORING, kwargs={"year": 2025}, task_id=task_id)
                    replay = retry.get(timeout=15)
                assert replay == result
                skipped = client.post(url, headers=headers, json={"year": 2025, "model_version_id": version_id})
                skipped_result = wait_for_job(client, headers, skipped.json()["task_id"])
                assert (skipped_result["scored"], skipped_result["skipped"]) == (0, 10)
                updated = client.post(url, headers=headers, json={"year": 2025, "overwrite": True})
                updated_result = wait_for_job(client, headers, updated.json()["task_id"])
                assert (updated_result["scored"], updated_result["skipped"], updated_result["errors"], updated_result["alerts_created"]) == (1, 8, 1, 0)
                schedule = celery.conf.beat_schedule["weekly-batch-scoring"]
                assert schedule["kwargs"] == {"year": None, "overwrite": False}
                scheduled = celery.send_task(schedule["task"], kwargs=schedule["kwargs"])
                scheduled_result = wait_for_job(client, headers, scheduled.id)
                assert scheduled_result["year"] == 2025 and scheduled_result["scored"] == 0 and scheduled_result["skipped"] == 10
                with Session(database) as session:
                    revisions = session.scalars(select(ScoreRevision)).all()
                    assert len(revisions) == 1
                    assert revisions[0].company_id == saved_company_id
                    assert revisions[0].score == pytest.approx(0.82866, abs=0.001)
                    unchanged_row = session.get(Score, unchanged_id)
                    assert unchanged_row.scored_at == unchanged_time

            with Session(database) as session:
                row = session.get(Score, saved_id)
                assert row.scored_at > saved_time and not row.prediction
                events = session.scalars(select(AuditLog).where(AuditLog.action == "batch_scoring")).all()
                initial = [event for event in events if event.entity_id == task_id]
                assert len(initial) == 1 and initial[0].user_id is not None
                assert json.loads(initial[0].payload) == result
    finally:
        Base.metadata.drop_all(database, tables=tables)


def test_cleanup_removes_only_expired_report_files(seeded_settings, monkeypatch, tmp_path):
    from app.workers import reports

    monkeypatch.setattr(reports, "get_settings", lambda: seeded_settings)
    seeded_settings.reports_storage_path = tmp_path / "reports"
    directory = seeded_settings.reports_storage_path / "1"
    directory.mkdir(parents=True)
    stale = directory / "1.pdf"
    recent = directory / "2.xlsx"
    unrelated = directory / "notes.txt"
    expired = (datetime.now(UTC) - timedelta(days=31)).timestamp()
    for path in (stale, recent, unrelated):
        path.touch()
    for path in (stale, unrelated):
        os.utime(path, (expired, expired))
    assert reports.cleanup_old_reports.run(30) == 1
    assert not stale.exists() and recent.exists() and unrelated.exists()
    assert reports.cleanup_old_reports.run(30) == 0


def test_batch_retries_three_times_and_audits_terminal_failure(seeded_settings, database, tmp_path):
    log_path = tmp_path / "retry-worker.log"
    with create_celery_app(seeded_settings) as celery, running_batch_worker(celery, seeded_settings, log_path):
        with Session(database) as lock_session, lock_session.begin():
            assert acquire_transaction_lock(lock_session, "load_financial_universe")
            task = celery.send_task(RUN_BATCH_SCORING, kwargs={"year": 2025})
            failure = task.get(timeout=75, propagate=False)
            assert task.state == "FAILURE"
            assert str(failure) == "Financial universe is being updated"
            task.forget()
    task_id = task.id
    retry_delays = []
    for line in log_path.read_text(encoding="utf-8").splitlines():
        if line.startswith("{"):
            record = json.loads(line)
            if record["message"] == "batch_scoring_retry" and record["job"]["task_id"] == task_id:
                retry_delays.append(record["job"]["delay_seconds"])
    assert retry_delays == [1, 2, 4]
    with Session(database) as session:
        events = session.scalars(select(AuditLog).where(AuditLog.entity_id == task_id)).all()
        assert len(events) == 1 and events[0].action == "batch_scoring"
        summary = json.loads(events[0].payload)
        assert (summary["status"], summary["scored"], summary["errors"]) == ("failed", 0, 1)


def test_shadow_batch_ineligible_entities_and_zero_alert_storm(seeded_settings, database, login, tmp_path):
    tables = [Watchlist.__table__, WatchlistItem.__table__, AlertRule.__table__, Alert.__table__]
    Base.metadata.create_all(database, tables=tables)
    try:
        with TestClient(create_app(seeded_settings)) as client:
            headers = admin_headers(client, login)
            url = f"{ADMIN}/jobs/batch-scoring"
            with Session(database) as session, session.begin():
                digest = sha256(seeded_settings.model_path.read_bytes()).hexdigest()
                prod = ModelVersion(
                    version="test-v1", model_family="vn_distress", stage="production",
                    artifact_path=seeded_settings.model_path.name, artifact_sha256=digest,
                    metrics="{}", feature_names='["leverage","liquidity"]', threshold=0.7,
                    trained_at=datetime(2025, 1, 1),
                )
                shadow_path = seeded_settings.model_path.with_name("shadow.pkl")
                payload = joblib.load(seeded_settings.model_path) | {"model_version": "shadow-v2"}
                joblib.dump(payload, shadow_path)
                shadow_path.with_suffix(".metadata.json").write_text('{"model_version":"shadow-v2"}', encoding="utf-8")
                shadow = ModelVersion(
                    version="shadow-v2", model_family="vn_distress", stage="staging",
                    artifact_path=shadow_path.name, artifact_sha256=sha256(shadow_path.read_bytes()).hexdigest(),
                    metrics="{}", feature_names='["leverage","liquidity"]', threshold=0.7,
                    trained_at=datetime(2025, 1, 2),
                )
                nf = Company(ticker="NF1", name="Non Financial 1", exchange="HOSE")
                bank = Company(ticker="BK1", name="Bank 1", exchange="HOSE")
                session.add_all([prod, shadow, nf, bank])
                session.flush()
                session.add_all([
                    FinancialFeature(
                        company_id=nf.id, fiscal_year=2025,
                        feature_data=json.dumps({
                            **FEATURES, "total_assets": 100,
                            "reported_financials": {"entity_type": "non_financial", "ebit": 5.0, "interest_expense": 10.0},
                        }),
                    ),
                    FinancialFeature(
                        company_id=bank.id, fiscal_year=2025,
                        feature_data=json.dumps({"reported_financials": {"entity_type": "bank"}, "total_assets": 1000}),
                    ),
                ])
                shadow_id, nf_id = shadow.id, nf.id

            assert client.post("/api/v1/alerts/rules", headers=headers, json={
                "name": "High risk", "rule_type": "score_threshold",
                "config": {"threshold": 0.7, "severity": "warning"},
            }).status_code == 201

            celery = client.app.state.celery
            with running_batch_worker(celery, seeded_settings, tmp_path / "shadow-worker.log"):
                r1 = wait_for_job(client, headers, client.post(url, headers=headers, json={"year": 2025}).json()["task_id"])
                assert (r1["run_purpose"], r1["scored"], r1["ineligible_entity"], r1["errors"], r1["alerts_created"]) == ("production", 1, 1, 0, 1)

                r2 = wait_for_job(client, headers, client.post(url, headers=headers, json={"year": 2025, "overwrite": False}).json()["task_id"])
                r3 = wait_for_job(client, headers, client.post(url, headers=headers, json={"year": 2025, "overwrite": True}).json()["task_id"])
                r4 = wait_for_job(client, headers, client.post(url, headers=headers, json={"year": 2025, "overwrite": True}).json()["task_id"])
                assert (r2["alerts_created"], r3["alerts_created"], r4["alerts_created"]) == (0, 0, 0)
                assert (r3["scored"], r3["skipped"]) == (0, 1)

                with Session(database) as session:
                    assert session.scalar(select(Score).where(Score.company_id == nf_id)).current_interest_shortfall is True
                    assert len(session.scalars(select(ScoreRevision)).all()) == 0

                client.app.state.redis.set(CACHE_GENERATION_KEY, "keep-generation")
                sh = wait_for_job(client, headers, client.post(
                    url, headers=headers, json={"year": 2025, "model_version_id": shadow_id},
                ).json()["task_id"])
                assert (sh["run_purpose"], sh["scored"], sh["alerts_created"]) == ("shadow", 1, 0)
                assert client.app.state.redis.get(CACHE_GENERATION_KEY) == "keep-generation"
    finally:
        Base.metadata.drop_all(database, tables=tables)


def test_shadow_promotion_upgrades_and_shadow_never_overwrites_production(seeded_settings, database, login, tmp_path):
    tables = [Watchlist.__table__, WatchlistItem.__table__, AlertRule.__table__, Alert.__table__]
    Base.metadata.create_all(database, tables=tables)
    try:
        with TestClient(create_app(seeded_settings)) as client:
            headers = admin_headers(client, login)
            url = f"{ADMIN}/jobs/batch-scoring"
            with Session(database) as session, session.begin():
                digest = sha256(seeded_settings.model_path.read_bytes()).hexdigest()
                version = ModelVersion(
                    version="test-v1", model_family="vn_distress", stage="staging",
                    artifact_path=seeded_settings.model_path.name, artifact_sha256=digest,
                    metrics="{}", feature_names='["leverage","liquidity"]', threshold=0.7,
                    trained_at=datetime(2025, 1, 1),
                )
                company = Company(ticker="SH1", name="Shadow Upgrade Co", exchange="HOSE")
                session.add_all([version, company])
                session.flush()
                session.add(FinancialFeature(
                    company_id=company.id, fiscal_year=2025,
                    feature_data=json.dumps({**FEATURES, "total_assets": 100}),
                ))
                version_id, company_id = version.id, company.id

            assert client.post("/api/v1/alerts/rules", headers=headers, json={
                "name": "High risk", "rule_type": "score_threshold",
                "config": {"threshold": 0.7, "severity": "warning"},
            }).status_code == 201

            celery = client.app.state.celery
            with running_batch_worker(celery, seeded_settings, tmp_path / "shadow-upgrade.log"):
                r_shadow = wait_for_job(client, headers, client.post(
                    url, headers=headers, json={"year": 2025, "model_version_id": version_id},
                ).json()["task_id"])
                assert (r_shadow["run_purpose"], r_shadow["scored"], r_shadow["alerts_created"]) == ("shadow", 1, 0)

                assert client.post(f"{ADMIN}/model-versions/{version_id}/promote", headers=headers).status_code == 200

                # Production batch with overwrite=False MUST upgrade existing shadow row to production
                r_upgrade = wait_for_job(client, headers, client.post(
                    url, headers=headers, json={"year": 2025, "overwrite": False},
                ).json()["task_id"])
                assert (r_upgrade["run_purpose"], r_upgrade["scored"], r_upgrade["skipped"], r_upgrade["alerts_created"]) == (
                    "production", 1, 0, 1,
                )

                with Session(database) as session, session.begin():
                    score_row = session.scalar(select(Score).where(Score.company_id == company_id))
                    assert score_row.run_purpose == "production"
                    revisions = session.scalars(select(ScoreRevision).where(ScoreRevision.company_id == company_id)).all()
                    assert len(revisions) == 1
                    assert revisions[0].run_purpose == "shadow"
                    mv = session.get(ModelVersion, version_id)
                    mv.stage = "archived"

                # Shadow batch with overwrite=True MUST NOT overwrite existing production row
                r_protect = wait_for_job(client, headers, client.post(
                    url, headers=headers, json={"year": 2025, "model_version_id": version_id, "overwrite": True},
                ).json()["task_id"])
                assert (r_protect["run_purpose"], r_protect["scored"], r_protect["skipped"], r_protect["alerts_created"]) == (
                    "shadow", 0, 1, 0,
                )

                with Session(database) as session:
                    score_row = session.scalar(select(Score).where(Score.company_id == company_id))
                    assert score_row.run_purpose == "production"
                    revisions = session.scalars(select(ScoreRevision).where(ScoreRevision.company_id == company_id)).all()
                    assert len(revisions) == 1
    finally:
        Base.metadata.drop_all(database, tables=tables)


def test_score_unchanged_backfills_breakdown_and_worker_loads_outside_lock(seeded_settings, database, monkeypatch):
    from app.modules.inference.loader import load_model
    from app.modules.inference.service import ScoringService
    from app.workers import scoring

    tables = [Watchlist.__table__, WatchlistItem.__table__, AlertRule.__table__, Alert.__table__]
    Base.metadata.create_all(database, tables=tables)
    try:
        digest = sha256(seeded_settings.model_path.read_bytes()).hexdigest()
        loaded = load_model(seeded_settings.model_path, expected_sha256=digest)
        service = ScoringService(loaded)
        result = service.score_samples([FEATURES])[0]
        breakdown_json = json.dumps([item.model_dump() for item in result.feature_contributions])

        with Session(database) as session, session.begin():
            version = ModelVersion(
                version="test-v1", model_family="vn_distress", stage="production",
                artifact_path=seeded_settings.model_path.name, artifact_sha256=digest,
                metrics="{}", feature_names='["leverage","liquidity"]', threshold=0.7,
                trained_at=datetime(2025, 1, 1),
            )
            company = Company(ticker="BKF1", name="Backfill Co", exchange="HOSE")
            bank = Company(ticker="BKF2", name="Bank Co", exchange="HOSE")
            session.add_all([version, company, bank])
            session.flush()
            session.add_all([
                FinancialFeature(company_id=company.id, fiscal_year=2025, feature_data=json.dumps(FEATURES)),
                FinancialFeature(
                    company_id=bank.id, fiscal_year=2025,
                    feature_data=json.dumps({"reported_financials": {"entity_type": "bank"}}),
                ),
                Score(
                    company_id=company.id, fiscal_year=2025, model_version="test-v1", run_purpose="production",
                    score=result.score, prediction=bool(result.prediction), threshold=result.threshold_used,
                    current_interest_shortfall=None, breakdown=None,
                ),
            ])
            company_id, version_id = company.id, version.id

        with Session(database) as session:
            existing_row = session.scalar(select(Score).where(Score.company_id == company_id))
            assert scoring._score_unchanged(existing_row, result, "production", None, breakdown_json) is False

        events: list[str] = []
        orig_load = scoring.load_registered_model
        orig_lock = scoring.acquire_transaction_lock

        def tracked_load(ver, cfg):
            events.append("load")
            return orig_load(ver, cfg)

        def tracked_lock(sess, name):
            events.append("lock")
            return orig_lock(sess, name)

        monkeypatch.setattr(scoring, "get_settings", lambda: seeded_settings)
        monkeypatch.setattr(scoring, "load_registered_model", tracked_load)
        monkeypatch.setattr(scoring, "acquire_transaction_lock", tracked_lock)

        summary = scoring.run_batch_scoring.run(2025, model_version_id=version_id, overwrite=True)
        assert events == ["load", "lock"]
        assert (summary["scored"], summary["skipped"], summary["ineligible_entity"]) == (1, 0, 1)
        with Session(database) as session:
            refreshed = session.scalar(select(Score).where(Score.company_id == company_id))
            assert refreshed.breakdown == breakdown_json

        # Simulate stage change mid-scoring -> rolls back and resets failure audit counters with safe error_code
        orig_score_universe = scoring._score_universe

        def flip_stage_during_scoring(sess, svc, yr, ov, rp, sm):
            orig_score_universe(sess, svc, yr, ov, rp, sm)
            with Session(database) as other, other.begin():
                mv = other.get(ModelVersion, version_id)
                mv.stage = "archived"

        monkeypatch.setattr(scoring, "_score_universe", flip_stage_during_scoring)
        task_id = str(uuid4())
        with pytest.raises(RuntimeError):
            scoring.run_batch_scoring.apply(args=(2025,), kwargs={"model_version_id": version_id, "overwrite": True}, task_id=task_id).get()

        with Session(database) as session:
            audit = session.scalar(select(AuditLog).where(AuditLog.entity_id == task_id, AuditLog.action == "batch_scoring"))
            assert audit is not None
            payload = json.loads(audit.payload)
            assert payload["status"] == "failed"
            assert (payload["scored"], payload["skipped"], payload["ineligible_entity"], payload["alerts_created"]) == (0, 0, 0, 0)
            assert isinstance(payload.get("error_code"), str) and payload["error_code"]
    finally:
        Base.metadata.drop_all(database, tables=tables)
