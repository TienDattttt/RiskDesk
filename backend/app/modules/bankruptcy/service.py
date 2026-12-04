import hashlib
import json
import logging
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from fastapi import HTTPException
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.bankruptcy.altman_us import compute_altman_z_1968
from app.modules.bankruptcy.models import BankruptcyAssessment
from app.modules.bankruptcy.schemas import (
    FEATURES,
    BankruptcyAssessmentDetail,
    BankruptcyAssessmentPage,
    BankruptcyAssessmentSummary,
    BankruptcyContribution,
    BankruptcyInfo,
    BankruptcyRequest,
    BankruptcyResult,
)
from app.modules.users.models import User


logger = logging.getLogger(__name__)


class BankruptcyRelease:
    def __init__(
        self,
        model: object,
        metadata: dict,
        contract: dict,
        metrics: dict,
        examples: list,
        digest: str,
        explainer: object,
    ) -> None:
        self.model = model
        self.metadata = metadata
        self.contract = contract
        self.metrics = metrics
        self.examples = examples
        self.digest = digest
        self.explainer = explainer


def load_release(root: Path) -> BankruptcyRelease:
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    documents = {"metadata.json", "feature_contract.json", "metrics.json", "examples.json", "selection.json"}
    if not isinstance(manifest, dict) or manifest.keys() != documents | {"model.joblib"}:
        raise ValueError("Incomplete bankruptcy manifest")
    verified_documents: dict[str, bytes] = {}
    for name in documents:
        content = (root / name).read_bytes()
        if hashlib.sha256(content).hexdigest() != manifest[name]:
            raise ValueError(f"Bankruptcy artifact checksum mismatch: {name}")
        verified_documents[name] = content

    with (root / "model.joblib").open("rb") as artifact:
        digest = hashlib.file_digest(artifact, "sha256").hexdigest()
        if digest != manifest["model.joblib"]:
            raise ValueError("Bankruptcy artifact checksum mismatch: model.joblib")
        artifact.seek(0)
        bundle = joblib.load(artifact)

    metadata = json.loads(verified_documents["metadata.json"].decode("utf-8"))
    contract = json.loads(verified_documents["feature_contract.json"].decode("utf-8"))
    if list(bundle["feature_names"]) != list(FEATURES) or [f["key"] for f in contract["features"]] != list(FEATURES):
        raise ValueError("Bankruptcy feature contract mismatch")
    if bundle["model_version"] != metadata["model_version"] or bundle["threshold"] != metadata["threshold"]:
        raise ValueError("Bankruptcy metadata mismatch")
    if not 0 <= metadata["threshold"] <= 1:
        raise ValueError("Invalid threshold")
    model = bundle["pipeline"]
    if list(model.classes_) != [0, 1]:
        raise ValueError("Invalid positive class")
    estimator = model.steps[-1][1]
    explainer = None
    if isinstance(estimator, (HistGradientBoostingClassifier, RandomForestClassifier)):
        from shap import TreeExplainer

        explainer = TreeExplainer(estimator)
    return BankruptcyRelease(
        model,
        metadata,
        contract,
        json.loads(verified_documents["metrics.json"].decode("utf-8")),
        json.loads(verified_documents["examples.json"].decode("utf-8")),
        digest,
        explainer,
    )


def build_model_info(release: BankruptcyRelease) -> BankruptcyInfo:
    metrics_payload = dict(release.metrics)
    if metrics_payload.get("seen_company_overlap_ratio") is None:
        total_rows = metrics_payload.get("n") or 0
        unseen = metrics_payload.get("unseen_companies")
        if total_rows > 0 and isinstance(unseen, dict) and "rows" in unseen:
            metrics_payload["seen_company_overlap_ratio"] = max(
                0.0, min(1.0, (total_rows - int(unseen["rows"])) / total_rows),
            )
    payload = {
        **release.metadata,
        **release.contract,
        "examples": release.examples,
        "metrics": metrics_payload,
    }
    return BankruptcyInfo.model_validate(payload)


def predict(release: BankruptcyRelease, payload: BankruptcyRequest) -> BankruptcyResult:
    frame = pd.DataFrame([{key: payload.features[key] for key in FEATURES}])
    score = float(release.model.predict_proba(frame)[0, 1])
    if not np.isfinite(score) or not 0 <= score <= 1:
        raise ValueError("Invalid model score")
    values = release.model[:-1].transform(frame)
    estimator = release.model.steps[-1][1]
    contributions: list[BankruptcyContribution] = []
    base: float | None = None
    space = "unavailable"
    status = "unavailable"
    try:
        if isinstance(estimator, LogisticRegression):
            effects = values[0] * estimator.coef_[0]
            base = float(estimator.intercept_[0])
            space = "log_odds"
        elif release.explainer is not None:
            result = np.asarray(release.explainer.shap_values(values))
            if isinstance(estimator, RandomForestClassifier):
                effects = result[0, :, 1]
                base = float(np.asarray(release.explainer.expected_value)[1])
                space = "probability"
            else:
                effects = result[0]
                base = float(np.asarray(release.explainer.expected_value).reshape(-1)[0])
                space = "log_odds"
        else:
            effects = None
        if effects is not None:
            expected = score if space == "probability" else float(estimator.decision_function(values)[0])
            if not np.isclose(base + sum(effects), expected, atol=1e-5):
                raise ValueError("Explanation does not reproduce output")
            contributions = [
                BankruptcyContribution(feature=k, label=f["label"], value=payload.features[k], contribution=float(c))
                for k, f, c in zip(FEATURES, release.contract["features"], effects, strict=True)
            ]
            if not all(np.isfinite(c.contribution) for c in contributions):
                raise ValueError("Nonfinite explanation")
            status = "available"
    except Exception:
        logger.warning("Bankruptcy explanation unavailable", exc_info=True)
        contributions = []
        base = None
        space = "unavailable"

    warning = (
        "Áp dụng cho doanh nghiệp niêm yết Hoa Kỳ (NYSE/NASDAQ · US GAAP). "
        "Nhãn sự kiện được tái dựng theo bộ dữ liệu nghiên cứu; không phải dự báo 12 tháng từ hôm nay."
    )
    data_warnings = [
        f["label"] + " nằm ngoài khoảng giá trị quan sát trong tập huấn luyện."
        for f in release.contract["features"]
        if "training_min" in f and not f["training_min"] <= payload.features[f["key"]] <= f["training_max"]
    ]
    altman_result = compute_altman_z_1968(payload.features)
    return BankruptcyResult(
        score=score,
        prediction=int(score >= release.metadata["threshold"]),
        threshold_used=float(release.metadata["threshold"]),
        model_version=release.metadata["model_version"],
        artifact_sha256=release.digest,
        target_definition=release.metadata["target_definition"],
        target_year=payload.report_year + 1,
        calibrated=bool(release.metadata.get("calibrated", False)),
        research_only=bool(release.metadata.get("research_only", True)),
        scope_warning=warning,
        altman_z_1968=altman_result,
        contributions=contributions,
        explanation_space=space,
        base_value=base,
        explanation_status=status,
        data_warnings=data_warnings,
    )


def save_assessment(
    session: Session,
    user: User,
    payload: BankruptcyRequest,
    result: BankruptcyResult,
) -> BankruptcyAssessment:
    row = BankruptcyAssessment(
        user_id=user.id,
        display_name=payload.display_name,
        report_year=payload.report_year,
        target_year=result.target_year,
        market=payload.market,
        input_unit=payload.input_unit,
        model_version=result.model_version,
        artifact_sha256=result.artifact_sha256,
        score=result.score,
        prediction=bool(result.prediction),
        threshold_used=result.threshold_used,
        altman_z=result.altman_z_1968.value,
        altman_zone=result.altman_z_1968.zone,
        calibrated=result.calibrated,
        base_value=result.base_value,
        explanation_space=result.explanation_space,
        features_json=json.dumps({key: float(payload.features[key]) for key in FEATURES}),
        contributions_json=json.dumps([item.model_dump() for item in result.contributions]),
        data_warnings_json=json.dumps(result.data_warnings),
    )
    session.add(row)
    session.flush()
    return row


def _assessment_summary(row: BankruptcyAssessment) -> BankruptcyAssessmentSummary:
    return BankruptcyAssessmentSummary(
        id=row.id,
        user_id=row.user_id,
        display_name=row.display_name,
        report_year=row.report_year,
        target_year=row.target_year,
        market=row.market,
        input_unit=row.input_unit,
        model_version=row.model_version,
        artifact_sha256=row.artifact_sha256,
        score=row.score,
        prediction=row.prediction,
        threshold_used=row.threshold_used,
        altman_z=row.altman_z,
        altman_zone=row.altman_zone,
        calibrated=row.calibrated,
        created_at=row.created_at,
    )


def list_assessments(
    session: Session,
    user: User,
    *,
    page: int = 1,
    page_size: int = 20,
) -> BankruptcyAssessmentPage:
    filters = (BankruptcyAssessment.user_id == user.id,)
    total = session.scalar(select(func.count()).select_from(BankruptcyAssessment).where(*filters)) or 0
    rows = session.scalars(
        select(BankruptcyAssessment)
        .where(*filters)
        .order_by(BankruptcyAssessment.created_at.desc(), BankruptcyAssessment.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return BankruptcyAssessmentPage(
        items=[_assessment_summary(row) for row in rows],
        total=int(total),
        page=page,
        page_size=page_size,
    )


def get_assessment(session: Session, user: User, assessment_id: int) -> BankruptcyAssessment:
    row = session.scalar(
        select(BankruptcyAssessment).where(
            BankruptcyAssessment.id == assessment_id,
            BankruptcyAssessment.user_id == user.id,
        )
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Bankruptcy assessment not found")
    return row


def assessment_detail(row: BankruptcyAssessment) -> BankruptcyAssessmentDetail:
    features = {str(key): float(value) for key, value in json.loads(row.features_json).items()}
    contributions = [BankruptcyContribution.model_validate(item) for item in json.loads(row.contributions_json)]
    raw_warnings = json.loads(row.data_warnings_json) if row.data_warnings_json else []
    data_warnings = [str(item) for item in raw_warnings] if isinstance(raw_warnings, list) else []
    altman = compute_altman_z_1968(features)
    return BankruptcyAssessmentDetail(
        **_assessment_summary(row).model_dump(),
        features=features,
        contributions=contributions,
        altman_z_1968=altman,
        base_value=row.base_value,
        explanation_space=row.explanation_space,
        data_warnings=data_warnings,
    )


def delete_assessment(session: Session, user: User, assessment_id: int) -> None:
    row = session.scalar(
        select(BankruptcyAssessment).where(
            BankruptcyAssessment.id == assessment_id,
            BankruptcyAssessment.user_id == user.id,
        )
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Bankruptcy assessment not found")
    session.delete(row)
    session.commit()
