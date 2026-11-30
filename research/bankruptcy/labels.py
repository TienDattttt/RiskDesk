import pandas as pd


def label_dataset(frame: pd.DataFrame) -> pd.DataFrame:
    data=frame.copy()
    if data.duplicated(['company_name','year']).any():
        raise ValueError('Duplicate company/year')
    if not set(data.status_label).issubset({'alive','failed'}):
        raise ValueError('Unknown status')
    if data.groupby('company_name').status_label.nunique().gt(1).any():
        raise ValueError('Mixed company status')
    data['year']=pd.to_numeric(data.year,errors='raise').astype(int)
    data=data.sort_values(['company_name','year']).reset_index(drop=True)
    data['target_year']=data.year+1
    data['last_observed_year']=data.groupby('company_name').year.transform('max')
    data['inferred_event_year']=(data.last_observed_year+1).where(data.status_label.eq('failed')).astype('Int64')
    keys=set(zip(data.company_name,data.year))
    observed=pd.Series([(c,int(y)+1) in keys for c,y in zip(data.company_name,data.year)],index=data.index)
    positive=data.inferred_event_year.eq(data.target_year).fillna(False)
    data['target']=pd.Series(pd.NA,index=data.index,dtype='Int64')
    data.loc[observed,'target']=0
    data.loc[positive,'target']=1
    data['primary_eligible']=data.target.notna() & data.target_year.le(2018)
    data['eligibility_reason']='insufficient_followup'
    data.loc[observed,'eligibility_reason']='observed_next_calendar_year'
    data.loc[positive,'eligibility_reason']='inferred_event'
    data.loc[data.target_year.gt(2018),'eligibility_reason']='outside_primary_window'
    data['evidence_level']='aggregate_consistent'
    return data


def split_dataset(data: pd.DataFrame) -> dict[str,pd.DataFrame]:
    return {name:data.loc[data.primary_eligible & data.target_year.between(lo,hi)].copy()
            for name,lo,hi in [('train',2000,2011),('validation',2013,2014),('test',2016,2018)]}
