import hashlib
import json
import logging
from dataclasses import dataclass
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier,RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from .schemas import BankruptcyRequest,BankruptcyResult,BankruptcyContribution,FEATURES

logger=logging.getLogger(__name__)


@dataclass
class BankruptcyRelease:
    model: object
    metadata: dict
    contract: dict
    metrics: dict
    examples: list
    digest: str
    explainer: object


def load_release(root: Path) -> BankruptcyRelease:
    manifest=json.loads((root/'manifest.json').read_text(encoding='utf8'))
    required={'model.joblib','metadata.json','feature_contract.json','metrics.json','examples.json','selection.json'}
    if set(manifest)!=required: raise ValueError('Incomplete bankruptcy manifest')
    for name,digest in manifest.items():
        if hashlib.sha256((root/name).read_bytes()).hexdigest()!=digest:
            raise ValueError('Bankruptcy artifact checksum mismatch')
    bundle=joblib.load(root/'model.joblib')
    metadata=json.loads((root/'metadata.json').read_text(encoding='utf8'))
    contract=json.loads((root/'feature_contract.json').read_text(encoding='utf8'))
    if list(bundle['feature_names'])!=list(FEATURES) or [f['key'] for f in contract['features']]!=list(FEATURES):
        raise ValueError('Bankruptcy feature contract mismatch')
    if bundle['model_version']!=metadata['model_version'] or bundle['threshold']!=metadata['threshold']:
        raise ValueError('Bankruptcy metadata mismatch')
    if not 0<=metadata['threshold']<=1: raise ValueError('Invalid threshold')
    model=bundle['pipeline']
    if list(model.classes_)!=[0,1]: raise ValueError('Invalid positive class')
    estimator=model.steps[-1][1]
    explainer=None
    if isinstance(estimator,(HistGradientBoostingClassifier,RandomForestClassifier)):
        from shap import TreeExplainer
        explainer=TreeExplainer(estimator)
    return BankruptcyRelease(model,metadata,contract,
        json.loads((root/'metrics.json').read_text()),json.loads((root/'examples.json').read_text(encoding='utf8')),
        manifest['model.joblib'],explainer)


def predict(release: BankruptcyRelease,payload: BankruptcyRequest) -> BankruptcyResult:
    frame=pd.DataFrame([{key:payload.features[key] for key in FEATURES}])
    score=float(release.model.predict_proba(frame)[0,1])
    if not np.isfinite(score) or not 0<=score<=1: raise ValueError('Invalid model score')
    values=release.model[:-1].transform(frame)
    estimator=release.model.steps[-1][1]
    contributions=[]; base=None; space='unavailable'; status='unavailable'
    try:
        if isinstance(estimator,LogisticRegression):
            effects=values[0]*estimator.coef_[0]; base=float(estimator.intercept_[0]); space='log_odds'
        elif release.explainer is not None:
            result=np.asarray(release.explainer.shap_values(values))
            if isinstance(estimator,RandomForestClassifier):
                effects=result[0,:,1]; base=float(np.asarray(release.explainer.expected_value)[1]); space='probability'
            else:
                effects=result[0]; base=float(np.asarray(release.explainer.expected_value).reshape(-1)[0]); space='log_odds'
        else: effects=None
        if effects is not None:
            expected=score if space=='probability' else float(estimator.decision_function(values)[0])
            if not np.isclose(base+sum(effects),expected,atol=1e-5): raise ValueError('Explanation does not reproduce output')
            contributions=[BankruptcyContribution(feature=k,label=f['label'],value=payload.features[k],contribution=float(c))
                for k,f,c in zip(FEATURES,release.contract['features'],effects,strict=True)]
            if not all(np.isfinite(c.contribution) for c in contributions): raise ValueError('Nonfinite explanation')
            status='available'
    except Exception:
        logger.warning('Bankruptcy explanation unavailable',exc_info=True)
        contributions=[];base=None;space='unavailable'
    warning='Nhãn sự kiện được tái dựng theo bộ dữ liệu Mỹ; không phải dự báo 12 tháng từ hôm nay.'
    if payload.market!='US': warning+=' Chưa kiểm chứng khả năng áp dụng tại thị trường này.'
    data_warnings=[f['label']+' nằm ngoài khoảng giá trị quan sát trong tập huấn luyện.'
        for f in release.contract['features'] if 'training_min' in f and
        not f['training_min']<=payload.features[f['key']]<=f['training_max']]
    return BankruptcyResult(score=score,prediction=int(score>=release.metadata['threshold']),
        threshold_used=release.metadata['threshold'],model_version=release.metadata['model_version'],
        artifact_sha256=release.digest,target_definition=release.metadata['target_definition'],
        target_year=payload.report_year+1,scope_warning=warning,contributions=contributions,
        explanation_space=space,base_value=base,explanation_status=status,data_warnings=data_warnings)
