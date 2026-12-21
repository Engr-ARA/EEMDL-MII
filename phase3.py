"""Phase 3: conservative TD attribution, event matching, station-level factor overrides."""
import numpy as np
import pandas as pd

ATTR_COLS=['detection_id','station_id','attribution_status','resolved_category','event_id','notes']
OVERRIDE_COLS=['station_id','category','method','factor_kg_h','cv','frequency','citation']
VALID_STATUS={'confirmed','probable','ambiguous','unattributed','false_positive','offsite'}

def _sheet(xls,name,cols):
    if name not in xls.sheet_names: return pd.DataFrame(columns=cols)
    df=xls.parse(name,dtype={'station_id':str,'detection_id':str,'event_id':str})
    if df.empty: return pd.DataFrame(columns=cols)
    missing=set(cols)-set(df.columns)
    if missing: raise ValueError(f'{name}: missing columns {sorted(missing)}')
    return df.dropna(how='all').reset_index(drop=True)

def prepare_td(xls,td,phase2_frames,station_ids,valid_categories):
    audit=_sheet(xls,'TD_Attribution',ATTR_COLS)
    if audit.empty: return td,audit
    if 'detection_id' not in td.columns: raise ValueError('TD_Detections needs detection_id when TD_Attribution is used')
    if td['detection_id'].isna().any() or td['detection_id'].astype(str).duplicated().any():
        raise ValueError('TD_Detections detection_id must be unique and nonblank')
    if audit['detection_id'].isna().any() or audit['detection_id'].astype(str).duplicated().any():
        raise ValueError('TD_Attribution detection_id must be unique and nonblank')
    ids=set(td['detection_id'].astype(str)); event_df=phase2_frames['Emission_Events']
    event_ids=set(event_df['event_id'].dropna().astype(str))
    keep=td.copy();keep['detection_id']=keep['detection_id'].astype(str)
    if 'station_id' in keep.columns: keep['station_id']=keep['station_id'].astype(str)
    excluded=set(); updates={}; rows=[]
    for _,r in audit.iterrows():
        did=str(r['detection_id']).strip(); status=str(r['attribution_status']).strip().lower()
        sid='' if pd.isna(r['station_id']) else str(r['station_id']).strip()
        cat='' if pd.isna(r['resolved_category']) else str(r['resolved_category']).strip()
        eid='' if pd.isna(r['event_id']) else str(r['event_id']).strip()
        if did not in ids: raise ValueError(f'TD_Attribution: unknown detection_id {did}')
        if status not in VALID_STATUS: raise ValueError(f'{did}: invalid attribution_status {status}')
        if sid and sid not in station_ids: raise ValueError(f'{did}: unknown station_id {sid}')
        if eid and eid not in event_ids: raise ValueError(f'{did}: event_id {eid} not in Emission_Events')
        if eid and status in ('confirmed','probable'):
            # A detection matched to an accounted event cannot also update a source-rate distribution.
            excluded.add(did); decision='excluded_event_matched'
        elif status in ('confirmed','probable'):
            if cat not in valid_categories: raise ValueError(f'{did}: resolved_category {cat} is invalid')
            updates[did]=cat;decision='included_resolved'
        else:
            excluded.add(did);decision='excluded_unresolved_or_offsite'
        rows.append({**r.to_dict(),'decision':decision})
    # An explicit attribution sheet is an allowlist; unreviewed detections are excluded.
    included=set(updates)
    keep=keep[keep['detection_id'].isin(included)].copy()
    keep['category']=keep['detection_id'].map(updates)
    if 'station_id' in keep.columns:
        for r in rows:
            if r['detection_id'] in included and r['station_id'] and str(r['station_id'])!=str(keep.loc[keep['detection_id']==r['detection_id'],'station_id'].iloc[0]):
                raise ValueError(f"{r['detection_id']}: station_id mismatch")
    for did in ids-included:
        if did not in set(audit['detection_id'].astype(str)):
            rows.append({'detection_id':did,'decision':'excluded_not_reviewed'})
    return keep,pd.DataFrame(rows)

def read_overrides(xls,station_ids,allowed_categories,cfg):
    df=_sheet(xls,'Station_Source_Overrides',OVERRIDE_COLS)
    overrides={};audit=[]
    for i,r in df.iterrows():
        sid=str(r['station_id']).strip();cat=str(r['category']).strip();method=str(r['method']).strip().lower()
        if sid not in station_ids: raise ValueError(f'Override row {i+2}: unknown station {sid}')
        if cat not in allowed_categories: raise ValueError(f'Override row {i+2}: unknown category {cat}')
        if method not in ('factor','asset_default'): raise ValueError(f'Override row {i+2}: method must be factor or asset_default')
        key=(sid,cat)
        if key in overrides: raise ValueError(f'Duplicate station/category override: {key}')
        if method=='asset_default': continue
        rate=float(r['factor_kg_h']);cv=float(r['cv']) if pd.notna(r['cv']) else 0.0
        citation='' if pd.isna(r['citation']) else str(r['citation']).strip()
        if not np.isfinite(rate) or rate<0 or not np.isfinite(cv) or cv<0 or not citation:
            raise ValueError(f'{key}: nonnegative factor/CV and citation required')
        frequency= float(r['frequency']) if pd.notna(r['frequency']) else None
        if cat.startswith(('BDV_','ISO_')) or cat=='Tank':
            if frequency is None or not 0<=frequency<=1: raise ValueError(f'{key}: frequency 0..1 required')
        overrides[key]={'rate':rate,'cv':cv,'frequency':frequency,'citation':citation}
        audit.append({'station_id':sid,'category':cat,'method':'factor','factor_kg_h':rate,'cv':cv,'frequency':frequency,'citation':citation})
    return overrides,pd.DataFrame(audit,columns=OVERRIDE_COLS)

def apply_station_overrides(sid,sources,engines,frequencies,tank_frequency,overrides,cfg):
    matches={cat:v for (station,cat),v in overrides.items() if station==sid}
    if not matches:return sources,engines,frequencies,tank_frequency
    sources=dict(sources);engines=dict(engines);frequencies=dict(frequencies)
    for cat,v in matches.items():
        rate,cv=v['rate'],v['cv']
        if rate==0 or cv==0:arr=np.full(cfg.n_resamples,rate)
        else:
            sigma=np.sqrt(np.log1p(cv*cv))
            # Reuse same seed for the same factor category across stations:
            # shared parameter uncertainty must not average away when aggregating.
            seed=cfg.random_state+13000+sum((i+1)*ord(ch) for i,ch in enumerate(cat))
            arr=np.random.default_rng(seed).lognormal(np.log(rate)-sigma*sigma/2,sigma,cfg.n_resamples)
        if cat in engines:engines[cat]=arr
        else:sources[cat]={'prior':arr,'posterior':arr}
        if cat.startswith(('BDV_','ISO_')):frequencies[cat]=v['frequency']
        if cat=='Tank':tank_frequency=v['frequency']
    return sources,engines,frequencies,tank_frequency
