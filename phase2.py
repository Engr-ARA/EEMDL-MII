"""Optional Phase 2 source accounting. All quantities are methane mass (kg CH4).

No new source is silently inferred. Blank optional sheets preserve legacy results.
"""
import numpy as np
import pandas as pd

SHEETS = {
 'Additional_Sources': ['source_id','station_id','source_type','method','rate_kg_h','factor_kg_unit','activity_units_year','operating_hours','annual_kg','cv','citation','overlap_id'],
 'Emission_Events': ['event_id','station_id','event_type','mass_kg_event','event_count','annual_kg','cv','citation','overlap_id'],
 'Component_Leaks': ['station_id','component_type','method','leaks_found','rate_kg_h_leaker','duration_hours','cv','citation'],
 'Shared_Fuel': ['meter_id','station_id','meter_mmbtu_year','allocation_method'],
 'Fuel_Allocation': ['meter_id','station_id','unit_id','weight'],
}

def _num(value, label, default=None):
    if pd.isna(value) or value == '':
        if default is not None: return default
        raise ValueError(f'{label} is required')
    try: v = float(value)
    except (TypeError, ValueError): raise ValueError(f'{label} must be numeric')
    if not np.isfinite(v) or v < 0: raise ValueError(f'{label} must be finite and nonnegative')
    return v

def _text(value):
    return '' if pd.isna(value) else str(value).strip()

def read_optional(xls):
    out = {}
    for name, columns in SHEETS.items():
        if name not in xls.sheet_names:
            out[name] = pd.DataFrame(columns=columns)
            continue
        df = xls.parse(name, dtype={'station_id':str,'unit_id':str,'meter_id':str})
        if df.empty:
            out[name] = pd.DataFrame(columns=columns)
            continue
        absent = set(columns) - set(df.columns)
        if absent: raise ValueError(f'{name}: missing columns {sorted(absent)}')
        out[name] = df.dropna(how='all').reset_index(drop=True)
    return out

def allocate_fuel(compressors, frames):
    """Allocate a shared meter by explicit weights; no double counting of fuel."""
    meters, alloc = frames['Shared_Fuel'], frames['Fuel_Allocation']
    compressors = compressors.copy()
    if meters.empty and alloc.empty: return compressors, pd.DataFrame()
    if meters.empty or alloc.empty: raise ValueError('Shared_Fuel and Fuel_Allocation must both be populated')
    if meters['meter_id'].duplicated().any(): raise ValueError('Shared_Fuel meter_id must be unique')
    audit=[]; used_units=set()
    for _, meter in meters.iterrows():
        mid=_text(meter['meter_id']); sid=_text(meter['station_id'])
        if _text(meter['allocation_method']).lower() != 'weighted':
            raise ValueError(f'{mid}: only explicit weighted allocation is supported')
        total=_num(meter['meter_mmbtu_year'],f'{mid} meter_mmbtu_year')
        rows=alloc[alloc['meter_id'].astype(str).str.strip()==mid]
        if rows.empty: raise ValueError(f'{mid}: no allocation rows')
        weights=[]; indexes=[]
        for _,r in rows.iterrows():
            if _text(r['station_id']) != sid: raise ValueError(f'{mid}: allocation station mismatch')
            uid=_text(r['unit_id']); key=(sid,uid)
            if key in used_units: raise ValueError(f'{key}: unit assigned to more than one meter')
            matches=compressors.index[(compressors['station_id'].astype(str).str.strip()==sid)&(compressors['unit_id'].astype(str).str.strip()==uid)]
            if len(matches)!=1: raise ValueError(f'{mid}: unit {uid} must match exactly one compressor')
            prior=_num(compressors.at[matches[0],'fuel_mmbtu_yr'],f'{uid} existing fuel',default=0)
            if prior>0: raise ValueError(f'{mid}: {uid} has unit fuel already; clear it to avoid double counting')
            indexes.append(matches[0]); weights.append(_num(r['weight'],f'{mid}/{uid} weight'))
            used_units.add(key)
        weight_sum=sum(weights)
        if weight_sum<=0: raise ValueError(f'{mid}: weights sum to zero')
        for idx,w in zip(indexes,weights):
            allocated=total*w/weight_sum
            compressors.at[idx,'fuel_mmbtu_yr']=allocated
            audit.append({'meter_id':mid,'station_id':sid,'unit_id':_text(compressors.at[idx,'unit_id']), 'allocated_mmbtu_yr':allocated,'weight':w})
    return compressors,pd.DataFrame(audit)

def _draw(mean,cv,n,seed):
    if mean==0 or cv==0: return np.full(n,mean)
    sigma=np.sqrt(np.log1p(cv*cv)); rng=np.random.default_rng(seed)
    return rng.lognormal(np.log(mean)-sigma*sigma/2,sigma,n)

def calculate_optional(frames,cfg,station_ids):
    """Annual additional source/event/leaker distributions and row-level provenance."""
    by_station={}; audit=[]; overlaps=set(); has_component=set()
    def add(sid,category,key,mean,cv,citation,source_type,overlap=''):
        if sid not in station_ids: raise ValueError(f'{category} {key}: unknown station {sid}')
        if not citation: raise ValueError(f'{category} {key}: citation/assumption is required')
        if overlap:
            if overlap in overlaps: raise ValueError(f'overlap_id {overlap} repeated; possible double counting')
            overlaps.add(overlap)
        arr=_draw(mean,cv,cfg.n_resamples,cfg.random_state+9000+len(audit))
        by_station.setdefault(sid,{}).setdefault(category,np.zeros(cfg.n_resamples))
        by_station[sid][category]+=arr
        audit.append({'station_id':sid,'category':category,'source_id':key,'source_type':source_type,
                      'annual_mean_kg':mean,'cv':cv,'citation':citation,'overlap_id':overlap,
                      'td_updated':False,'estimation_basis':'Engineering / carry-through (not TD updated)'})
    for _,r in frames['Additional_Sources'].iterrows():
        sid=_text(r['station_id']); key=_text(r['source_id']); method=_text(r['method']).lower()
        cv=_num(r['cv'],f'{key} cv',0); cite=_text(r['citation']); overlap=_text(r['overlap_id'])
        if method=='measured_rate':
            mean=_num(r['rate_kg_h'],f'{key} rate_kg_h')*_num(r['operating_hours'],f'{key} operating_hours')
        elif method=='factor_activity':
            mean=_num(r['factor_kg_unit'],f'{key} factor_kg_unit')*_num(r['activity_units_year'],f'{key} activity_units_year')
        elif method=='annual_mass': mean=_num(r['annual_kg'],f'{key} annual_kg')
        else: raise ValueError(f'{key}: method must be measured_rate, factor_activity, or annual_mass')
        add(sid,'Additional sources',key,mean,cv,cite,_text(r['source_type']),overlap)
    for _,r in frames['Emission_Events'].iterrows():
        sid=_text(r['station_id']); key=_text(r['event_id']); cv=_num(r['cv'],f'{key} cv',0)
        annual=r['annual_kg']
        if pd.notna(annual): mean=_num(annual,f'{key} annual_kg')
        else: mean=_num(r['mass_kg_event'],f'{key} mass_kg_event')*_num(r['event_count'],f'{key} event_count')
        add(sid,'Release events',key,mean,cv,_text(r['citation']),_text(r['event_type']),_text(r['overlap_id']))
    for i,r in frames['Component_Leaks'].iterrows():
        sid=_text(r['station_id']); kind=_text(r['component_type']); method=_text(r['method']).lower()
        if method not in ('measured_leaker_rate','leaker_factor'):
            raise ValueError(f'Component_Leaks row {i+2}: invalid method')
        mean=_num(r['leaks_found'],f'{kind} leaks_found')*_num(r['rate_kg_h_leaker'],f'{kind} rate_kg_h_leaker')*_num(r['duration_hours'],f'{kind} duration_hours')
        add(sid,'Component leaks',f'{kind} row {i+2}',mean,_num(r['cv'],f'{kind} cv',0),_text(r['citation']),method)
        has_component.add(sid)
    return by_station,pd.DataFrame(audit),has_component
