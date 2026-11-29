import json
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from time import monotonic, sleep
from uuid import uuid4

import joblib
import pytest
from celery.contrib.testing.worker import start_worker
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.base import Base
from app.main import create_app
from app.modules.alerts.models import Alert, AlertRule
from app.modules.audit.models import AuditLog
from app.modules.companies.models import Company, FinancialFeature
from app.modules.model_versions.models import ModelVersion
from app.modules.portfolio.service import CACHE_GENERATION_KEY
from app.modules.scores.models import Score
from app.modules.watchlist.models import Watchlist, WatchlistItem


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
        source = tmp_path / f"{version}.pkl"
        joblib.dump(payload | {"threshold": threshold}, source)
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


def test_admin_batch_persists_ten_scores_and_alerts(seeded_settings, database, login, monkeypatch):
    redis_url = os.environ.get("REDIS_TEST_URL")
    seeded_settings.redis_url = redis_url or "redis://127.0.0.1:1/0"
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

            from app.workers import scoring

            monkeypatch.setattr(scoring, "get_settings", lambda: seeded_settings)
            celery = client.app.state.celery
            celery.conf.update(broker_url=redis_url or "memory://", result_backend=redis_url or "cache+memory://")
            assert client.get(f"{ADMIN}/jobs/{uuid4()}", headers=headers).json()["status"] == "PENDING"
            if redis_url:
                client.app.state.redis.set(CACHE_GENERATION_KEY, uuid4().hex)
            dashboard = "/api/v1/portfolio/summary"
            assert client.get(dashboard, headers=viewer).json()["total_companies"] == 0
            with start_worker(celery, perform_ping_check=False):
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

                with monkeypatch.context() as during_import:
                    during_import.setattr(scoring, "acquire_transaction_lock", lambda *_: False)
                    replay = celery.tasks["scoring.run_batch"].apply(kwargs={"year": 2025}, task_id=task_id).get()
                assert replay == result
                skipped = client.post(url, headers=headers, json={"year": 2025, "model_version_id": version_id})
                skipped_result = wait_for_job(client, headers, skipped.json()["task_id"])
                assert (skipped_result["scored"], skipped_result["skipped"]) == (0, 10)
                updated = client.post(url, headers=headers, json={"year": 2025, "overwrite": True})
                updated_result = wait_for_job(client, headers, updated.json()["task_id"])
                assert (updated_result["scored"], updated_result["errors"], updated_result["alerts_created"]) == (9, 1, 4)
                schedule = celery.conf.beat_schedule["weekly-batch-scoring"]
                scheduled = celery.tasks[schedule["task"]].apply_async(kwargs=schedule["kwargs"])
                scheduled_result = wait_for_job(client, headers, scheduled.id)
                assert scheduled_result["year"] == 2025 and scheduled_result["scored"] == 9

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


def test_batch_retries_three_times_and_audits_terminal_failure(seeded_settings, database, monkeypatch):
    from celery.exceptions import Retry

    from app.workers import scoring

    monkeypatch.setattr(scoring, "get_settings", lambda: seeded_settings)
    monkeypatch.setattr(scoring, "acquire_transaction_lock", lambda *_: False)
    task = scoring.run_batch_scoring
    task_id = str(uuid4())
    for attempt in range(4):
        task.push_request(id=task_id, retries=attempt, is_eager=True, called_directly=False)
        try:
            if attempt < 3:
                with pytest.raises(Retry) as retry:
                    task.run(2025)
                assert retry.value.when == 2 ** attempt
            else:
                with pytest.raises(scoring.BatchLockUnavailable):
                    task.run(2025)
        finally:
            task.pop_request()
    with Session(database) as session:
        events = session.scalars(select(AuditLog).where(AuditLog.entity_id == task_id)).all()
        assert len(events) == 1 and events[0].action == "batch_scoring"
        summary = json.loads(events[0].payload)
        assert (summary["status"], summary["scored"], summary["errors"]) == ("failed", 0, 1)
