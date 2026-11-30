"""Reproducible retrospective benchmark. No claim of legally verified event dates."""
import argparse
import hashlib
import json
import platform
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.base import clone
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import RandomForestClassifier,HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (average_precision_score,roc_auc_score,precision_score,recall_score,
                            f1_score,fbeta_score,confusion_matrix,brier_score_loss,precision_recall_curve)
from sklearn.model_selection import GridSearchCV
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import RobustScaler
from research.bankruptcy.labels import label_dataset,split_dataset

FEATURES=[f'X{i}' for i in range(1,19)]
NAMES=['Tài sản ngắn hạn','Giá vốn hàng bán','Khấu hao','EBITDA','Hàng tồn kho','Lợi nhuận ròng',
       'Các khoản phải thu','Vốn hóa thị trường','Doanh thu thuần','Tổng tài sản','Nợ dài hạn','EBIT',
       'Lợi nhuận gộp','Nợ ngắn hạn','Lợi nhuận giữ lại','Tổng doanh thu','Tổng nợ phải trả','Chi phí hoạt động']
GROUPS=[0,2,3,3,0,3,0,4,2,0,1,3,2,1,1,2,1,2]
EXPECTED_HASH='cff2c899a97ecd629415cb22f59186000e74e1c0a78cfae036c0a53025419b5e'


def choose_threshold(y,score):
    labels=np.asarray(y,dtype=int); score=np.asarray(score)
    thresholds=np.unique(np.r_[0.,score,1.])
    order=np.argsort(score); prefix=np.r_[0,np.cumsum(labels[order])]
    indices=np.searchsorted(score[order],thresholds,side='left')
    tp=labels.sum()-prefix[indices]; count=len(labels)-indices
    fp=count-tp; fn=labels.sum()-tp
    precision=np.divide(tp,count,out=np.zeros_like(tp,dtype=float),where=count>0)
    denominator=5*tp+fp+4*fn
    f2=np.divide(5*tp,denominator,out=np.zeros_like(tp,dtype=float),where=denominator>0)
    return float(max(zip(f2,precision,thresholds))[2])


def metrics(y,score,threshold):
    pred=np.asarray(score)>=threshold
    return dict(n=len(y),positives=int(np.sum(y)),prevalence=float(np.mean(y)),
        AP=float(average_precision_score(y,score)),ROC_AUC=float(roc_auc_score(y,score)),
        precision=float(precision_score(y,pred,zero_division=0)),recall=float(recall_score(y,pred,zero_division=0)),
        F1=float(f1_score(y,pred,zero_division=0)),F2=float(fbeta_score(y,pred,beta=2,zero_division=0)),
        brier=float(brier_score_loss(y,score)),confusion_matrix=confusion_matrix(y,pred,labels=[0,1]).tolist())


def train(input_path: Path,output: Path):
    digest=hashlib.sha256(input_path.read_bytes()).hexdigest()
    if digest!=EXPECTED_HASH: raise ValueError('Source hash differs from audited Kaggle snapshot')
    raw=pd.read_csv(input_path)
    if raw[FEATURES].isna().any().any() or not np.isfinite(raw[FEATURES].to_numpy()).all():
        raise ValueError('Source contains missing/non-finite financial inputs')
    data=label_dataset(raw)
    parts=split_dataset(data)
    output.mkdir(parents=True,exist_ok=True)
    audit_cols=['company_name','year','target_year','status_label','last_observed_year','inferred_event_year','target','primary_eligible','eligibility_reason','evidence_level']
    data[audit_cols].to_csv(output/'label_audit.csv',index=False)
    split_summary={name:dict(rows=len(p),companies=p.company_name.nunique(),positives=int(p.target.sum()),
         target_min=int(p.target_year.min()),target_max=int(p.target_year.max())) for name,p in parts.items()}
    for p in parts.values():
        if set(p.target)!= {0,1}: raise ValueError('Split must contain both classes')
    if not (parts['train'].target_year.max()<parts['validation'].year.min() and parts['validation'].target_year.max()<parts['test'].year.min()):
        raise ValueError('Split leaks outcome years')
    train_df=parts['train'].reset_index(drop=True)
    x=train_df[FEATURES]; y=train_df.target.astype(int)
    folds=[]
    for cutoff,valid in [(2004,2006),(2006,2008),(2008,2010)]:
        a=np.flatnonzero(train_df.target_year.le(cutoff)); b=np.flatnonzero(train_df.target_year.eq(valid))
        if set(y.iloc[a])!={0,1} or set(y.iloc[b])!={0,1}: raise ValueError('Temporal fold lacks a class')
        folds.append((a,b))
    def pipeline(est,scale=False):
        return Pipeline([('imputer',SimpleImputer(strategy='median',keep_empty_features=True)),
                         ('scale',RobustScaler() if scale else 'passthrough'),('model',est)])
    candidates={
      'logistic_regression':(pipeline(LogisticRegression(max_iter=5000,random_state=42),True),{'model__C':[.1,1,10],'model__class_weight':[None,'balanced']}),
      'hist_gradient_boosting':(pipeline(HistGradientBoostingClassifier(max_iter=150,early_stopping=False,random_state=42)),{'model__learning_rate':[.05,.1],'model__max_leaf_nodes':[7,15],'model__class_weight':[None,'balanced']}),
      'random_forest':(pipeline(RandomForestClassifier(n_estimators=200,n_jobs=1,random_state=42)),{'model__max_depth':[6,None],'model__min_samples_leaf':[5,15],'model__class_weight':[None,'balanced']})}
    fitted={}; cv=[]
    for order,(name,(pipe,grid)) in enumerate(candidates.items()):
        search=GridSearchCV(pipe,grid,scoring='average_precision',cv=folds,n_jobs=1,error_score='raise')
        search.fit(x,y); fitted[name]=search.best_estimator_
        cv.append(dict(name=name,AP=float(search.best_score_),params=search.best_params_,order=order))
        print('CV',name,search.best_score_,flush=True)
    cv.sort(key=lambda r:(-r['AP'],r['order']))
    winner=cv[0]['name']; model=fitted[winner]
    valid=parts['validation']; vy=valid.target.astype(int)
    vs=model.predict_proba(valid[FEATURES])[:,1]
    threshold=choose_threshold(vy,vs)
    # Save selection before computing test predictions.
    (output/'selection.json').write_text(json.dumps(dict(winner=winner,cv=cv,threshold=threshold,seed=42,split=split_summary),indent=2),encoding='utf8',newline='\n')
    test=parts['test']; ty=test.target.astype(int); ts=model.predict_proba(test[FEATURES])[:,1]
    report=metrics(ty,ts,threshold)
    baseline=DummyClassifier(strategy='prior').fit(x,y)
    report['baseline']=metrics(ty,baseline.predict_proba(test[FEATURES])[:,1],threshold)
    report['validation']=metrics(vy,vs,threshold)
    seen=set(parts['train'].company_name)|set(valid.company_name)
    unseen=~test.company_name.isin(seen)
    report['unseen_companies']=dict(rows=int(unseen.sum()),positives=int(ty[unseen].sum()))
    if len(set(ty[unseen]))==2: report['unseen_companies']['metrics']=metrics(ty[unseen],ts[unseen],threshold)
    report['by_target_year']={str(int(yr)):metrics(ty[test.target_year.eq(yr)],ts[test.target_year.eq(yr)],threshold) for yr in sorted(test.target_year.unique())}
    # Cluster bootstrap uses company counts, avoiding row-level independence assumptions.
    pred=ts>=threshold
    counts=pd.DataFrame(dict(company=test.company_name.to_numpy(),TP=(ty.to_numpy()==1)&pred,
       FP=(ty.to_numpy()==0)&pred,FN=(ty.to_numpy()==1)&~pred)).groupby('company').sum().to_numpy()
    rng=np.random.default_rng(42); samples=[]
    for _ in range(1000):
        tp,fp,fn=counts[rng.integers(0,len(counts),len(counts))].sum(axis=0)
        samples.append(5*tp/(5*tp+fp+4*fn) if 5*tp+fp+4*fn else 0.)
    report['F2_cluster_bootstrap_CI95']=np.quantile(samples,[.025,.975]).tolist()
    version='bankruptcy-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    target='Inferred Chapter 7/11 event in next fiscal year under source dataset convention'
    joblib.dump(dict(pipeline=model,feature_names=FEATURES,threshold=threshold,model_version=version,target_definition=target),output/'model.joblib')
    contract=dict(input_unit='dataset_native',unit_verified=False,unit_label='Đơn vị gốc của bộ dữ liệu nghiên cứu',
        unit_notice='Chưa xác minh quy đổi tiền tệ. Không nhập trực tiếp số tiền VND/USD; chỉ dùng số liệu tương thích thang đo bộ dữ liệu.',
        features=[dict(key=k,label=n,group=g,nonnegative=bool(train_df[k].ge(0).all()),
                       training_min=float(train_df[k].min()),training_max=float(train_df[k].max())) for k,n,g in zip(FEATURES,NAMES,GROUPS)])
    (output/'feature_contract.json').write_text(json.dumps(contract,ensure_ascii=False,indent=2),encoding='utf8',newline='\n')
    metadata=dict(model_version=version,winner=winner,threshold=threshold,source_sha256=digest,calibrated=False,
        target_definition=target,horizon_basis='fiscal_year_dataset_convention',evidence_level='aggregate_consistent',
        research_only=True,python=platform.python_version(),sklearn=sklearn.__version__,split=split_summary,
        limitations=['Inferred event years; not independently verified legal events','No publication timestamps; not a point-in-time or 12-month backtest','Currency scale not independently verified','Not validated for Vietnam'],
        trained_until_target_year=2011,primary_test_target_years=[2016,2017,2018])
    (output/'metadata.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2),encoding='utf8',newline='\n')
    (output/'metrics.json').write_text(json.dumps(report,indent=2),encoding='utf8',newline='\n')
    # Real training observations for a clearly marked reproducible demonstration.
    examples=[]
    for label in [0,1]:
        row=train_df.loc[y.eq(label)].iloc[0]
        examples.append(dict(name=f'Mẫu nghiên cứu {len(examples)+1}',report_year=int(row.year),features={k:float(row[k]) for k in FEATURES}))
    (output/'examples.json').write_text(json.dumps(examples,ensure_ascii=False,indent=2),encoding='utf8',newline='\n')
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from sklearn.metrics import RocCurveDisplay,PrecisionRecallDisplay,ConfusionMatrixDisplay
    fig,axes=plt.subplots(1,3,figsize=(15,4))
    RocCurveDisplay.from_predictions(ty,ts,ax=axes[0]); PrecisionRecallDisplay.from_predictions(ty,ts,ax=axes[1])
    ConfusionMatrixDisplay.from_predictions(ty,pred,ax=axes[2],colorbar=False)
    fig.tight_layout(); fig.savefig(output/'evaluation.png',dpi=160); plt.close(fig)
    files=['model.joblib','metadata.json','feature_contract.json','metrics.json','examples.json','selection.json']
    manifest={name:hashlib.sha256((output/name).read_bytes()).hexdigest() for name in files}
    (output/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf8',newline='\n')
    reloaded=joblib.load(output/'model.joblib')['pipeline']
    np.testing.assert_allclose(reloaded.predict_proba(test[FEATURES]),model.predict_proba(test[FEATURES]),rtol=0,atol=1e-12)
    print(json.dumps(dict(winner=winner,threshold=threshold,split=split_summary,test=report),indent=2),flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('--input',type=Path,required=True); parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args(); train(args.input,args.output)
