"""Phase 1 pre-run input validation and downloadable diagnostics."""
import io
import numpy as np
import pandas as pd

REQUIRED = {
    "BU_StackTests": ["Driver Type", "ch4_kg_mmbtu"],
    "BU_VentEmissions": ["category", "rate_kgh"],
    "BU_Tanks": ["rate_kgh"], "BU_Leaks": ["rate_kgh"],
    "BU_Pneumatics": ["rate_kgh"],
    "TD_Detections": ["category", "rate_kgh"],
    "Compressors": ["station_id", "unit_id", "compressor_type", "driver_type", "operating_hours", "standby_pressurized_hours", "fuel_mmbtu_yr"],
    "Stations": ["station_id", "Leak_per_survey"],
}
CATEGORIES = {"RPV_Op","RPV_Stdby","DSV_Op","DSV_Stdby","WSV_Op", "BDV_Recip_Op","BDV_Recip_Stdby","BDV_Cent_Op","BDV_Cent_Stdby","ISO_Recip","ISO_Cent"}

def validate_workbook(data):
    issues = []
    def add(severity, sheet, row, field, message, action):
        issues.append(dict(severity=severity, worksheet=sheet, row=row, field=field, issue=message, suggested_action=action))
    try:
        xls = pd.ExcelFile(io.BytesIO(data), engine="openpyxl")
    except Exception as exc:
        add("ERROR","Workbook","","file",str(exc),"Upload a valid .xlsx workbook")
        return pd.DataFrame(issues)
    frames = {}
    for name, cols in REQUIRED.items():
        if name not in xls.sheet_names:
            add("ERROR",name,"","worksheet","Required worksheet missing","Restore the sheet from the template")
            continue
        df = xls.parse(name)
        frames[name] = df
        for col in cols:
            if col not in df.columns:
                add("ERROR",name,1,col,"Required column missing","Use the template column name")
    if any(i["severity"] == "ERROR" for i in issues):
        return pd.DataFrame(issues)
    stations=frames["Stations"]
    compressors=frames["Compressors"]
    station_ids=set(stations["station_id"].dropna().astype(str).str.strip())
    if stations["station_id"].isna().any() or stations["station_id"].astype(str).duplicated().any():
        add("ERROR","Stations","","station_id","Blank or duplicate station ID","Provide unique station IDs")
    for i,r in compressors.iterrows():
        row=i+2; sid=str(r.get("station_id","")).strip()
        if sid not in station_ids:
            add("WARNING","Compressors",row,"station_id","Station not listed in Stations; model includes compressor but not station-only sources","Add station to Stations")
        hours=[]
        for col in ("operating_hours","standby_pressurized_hours","depressurized_hours"):
            v=r.get(col, np.nan)
            if pd.notna(v):
                n=pd.to_numeric(v,errors="coerce")
                if pd.isna(n) or n<0 or n>8760:
                    add("ERROR","Compressors",row,col,"Invalid annual operating-state hours","Use a value between 0 and 8760")
                else: hours.append(float(n))
        if sum(hours)>8760.00001:
            add("ERROR","Compressors",row,"hours","Operating-state hours exceed 8760","Correct operating/standby/depressurized hours")
        fuel=pd.to_numeric(r.get("fuel_mmbtu_yr"),errors="coerce")
        if pd.notna(fuel) and fuel<0:
            add("ERROR","Compressors",row,"fuel_mmbtu_yr","Negative fuel throughput","Enter nonnegative fuel")
    for name in ("BU_StackTests","BU_VentEmissions","BU_Tanks","BU_Leaks","BU_Pneumatics","TD_Detections"):
        df=frames[name]; col="ch4_kg_mmbtu" if name=="BU_StackTests" else "rate_kgh"
        for i,val in enumerate(df[col]):
            if pd.notna(val):
                n=pd.to_numeric(val,errors="coerce")
                if pd.isna(n) or not np.isfinite(n) or n<0:
                    add("ERROR",name,i+2,col,"Invalid or negative measurement","Enter a nonnegative numeric rate or leave blank")
    for i,r in stations.iterrows():
        row=i+2
        for col in ("Tank_emit_frequency","Pneumatic_malfunc_fraction"):
            if col in stations and pd.notna(r[col]):
                v=pd.to_numeric(r[col],errors="coerce")
                if pd.isna(v) or v<0 or v>1:
                    add("ERROR","Stations",row,col,"Fraction outside 0–1","Enter a fraction between 0 and 1")
        for col in ("LDAR_interval_hours","LDAR_surveys_per_year","Leak_per_survey"):
            if col in stations and pd.notna(r[col]):
                v=pd.to_numeric(r[col],errors="coerce")
                if pd.isna(v) or v<0 or (col=="LDAR_interval_hours" and v==0):
                    add("ERROR","Stations",row,col,"Invalid LDAR activity input","Use nonnegative numeric values; interval must be positive")
    if "Leaks_Surveys" in xls.sheet_names:
        survey=xls.parse("Leaks_Surveys",dtype={"station_id":str})
        for col in ("station_id","leaks_found","interval_hours"):
            if col not in survey:
                add("ERROR","Leaks_Surveys",1,col,"Required survey column missing","Restore required column")
        if {"station_id","leaks_found","interval_hours"}.issubset(survey.columns):
            for i,r in survey.iterrows():
                row=i+2; sid=str(r["station_id"]).strip()
                if sid not in station_ids:
                    add("ERROR","Leaks_Surveys",row,"station_id","Unknown station","Match an ID in Stations")
                for col in ("leaks_found","interval_hours"):
                    v=pd.to_numeric(r[col],errors="coerce")
                    if pd.isna(v) or v<0 or (col=="interval_hours" and v==0):
                        add("ERROR","Leaks_Surveys",row,col,"Invalid or missing survey activity","Enter a nonnegative count and positive interval")
            survey_ids=set(survey["station_id"].dropna().str.strip())
            for i,r in stations.iterrows():
                if str(r["station_id"]).strip() in survey_ids and pd.notna(r.get("Leak_per_survey")) and float(r["Leak_per_survey"])>0:
                    add("WARNING","Stations",i+2,"Leak_per_survey","Both survey records and fallback leak count are provided; survey records take precedence","Leave fallback for documentation or clear it")
    else:
        add("WARNING","Leaks_Surveys","","worksheet","No survey-level records; station fallback is used","Supply survey records where available")
    if "TD_Detections" in frames:
        td=frames["TD_Detections"]
        for i,cat in enumerate(td["category"]):
            if pd.notna(cat) and cat not in CATEGORIES and cat not in {"Tank","Leak","Pneumatic"}:
                add("WARNING","TD_Detections",i+2,"category","Category not among currently modeled TD categories","Review attribution before interpreting TD update")
    return pd.DataFrame(issues,columns=["severity","worksheet","row","field","issue","suggested_action"])

# Phase 2 checks are invoked by the model itself (read_optional, allocate_fuel,
# calculate_optional); the UI additionally runs this before the model.
def validate_phase2(data):
    from phase2 import read_optional, allocate_fuel, calculate_optional
    from mii_model import Config
    issues=[]
    try:
        xls=pd.ExcelFile(io.BytesIO(data),engine='openpyxl')
        frames=read_optional(xls)
        stations=xls.parse('Stations',dtype={'station_id':str})
        compressors=xls.parse('Compressors',dtype={'station_id':str,'unit_id':str})
        allocate_fuel(compressors,frames)
        ids=set(stations['station_id'].dropna().astype(str))|set(compressors['station_id'].dropna().astype(str))
        calculate_optional(frames,Config(n_resamples=20),ids)
    except Exception as exc:
        issues.append(dict(severity='ERROR',worksheet='Phase 2',row='',field='optional sheets',issue=str(exc),suggested_action='Review the Phase 2 workbook instructions'))
    return pd.DataFrame(issues,columns=['severity','worksheet','row','field','issue','suggested_action'])

def validate_phase3(data):
    """Pre-run checks for TD attribution and station-specific factor overrides."""
    issues=[]
    def add(severity,sheet,row,field,msg,action):
        issues.append(dict(severity=severity,worksheet=sheet,row=row,field=field,issue=msg,suggested_action=action))
    try:
        xls=pd.ExcelFile(io.BytesIO(data),engine='openpyxl')
        stations=xls.parse('Stations',dtype={'station_id':str})
        compressors=xls.parse('Compressors',dtype={'station_id':str})
        station_ids=set(stations['station_id'].dropna().astype(str).str.strip())|set(compressors['station_id'].dropna().astype(str).str.strip())
        td=xls.parse('TD_Detections',dtype={'station_id':str,'detection_id':str})
        if 'TD_Attribution' in xls.sheet_names:
            a=xls.parse('TD_Attribution',dtype={'station_id':str,'detection_id':str,'event_id':str}).dropna(how='all')
            if not a.empty:
                for c in ('detection_id','station_id','attribution_status','resolved_category','event_id','notes'):
                    if c not in a.columns: add('ERROR','TD_Attribution',1,c,'Required Phase 3 column missing','Restore the column from the template')
                if 'detection_id' not in td.columns:
                    add('ERROR','TD_Detections',1,'detection_id','TD attribution requires a unique detection_id','Use the updated template with detection_id')
                else:
                    ids=td['detection_id'].dropna().astype(str).str.strip()
                    if td['detection_id'].isna().any() or ids.duplicated().any() or (ids=='').any():
                        add('ERROR','TD_Detections','','detection_id','Detection IDs must be unique and nonblank when attribution is used','Assign one unique ID per detection')
                    known=set(ids)
                    if 'detection_id' in a:
                        aids=a['detection_id'].dropna().astype(str).str.strip()
                        if a['detection_id'].isna().any() or aids.duplicated().any() or (aids=='').any(): add('ERROR','TD_Attribution','','detection_id','Attribution IDs must be unique and nonblank','Use each detection once')
                        for i,d in aids.items():
                            if d not in known: add('ERROR','TD_Attribution',i+2,'detection_id',f'Unknown detection_id {d}','Match an ID in TD_Detections')
                    valid={'confirmed','probable','ambiguous','unattributed','false_positive','offsite'}
                    if 'attribution_status' in a:
                        for i,v in a['attribution_status'].items():
                            if str(v).strip().lower() not in valid: add('ERROR','TD_Attribution',i+2,'attribution_status',f'Invalid status {v}','Use a permitted attribution status')
        if 'Station_Source_Overrides' in xls.sheet_names:
            o=xls.parse('Station_Source_Overrides',dtype={'station_id':str}).dropna(how='all')
            if not o.empty:
                required=('station_id','category','method','factor_kg_h','cv','frequency','citation')
                for c in required:
                    if c not in o.columns: add('ERROR','Station_Source_Overrides',1,c,'Required Phase 3 column missing','Restore the column from the template')
                if set(required).issubset(o.columns):
                    seen=set()
                    for i,r in o.iterrows():
                        sid=str(r['station_id']).strip(); cat=str(r['category']).strip(); method=str(r['method']).strip().lower(); key=(sid,cat)
                        if sid not in station_ids: add('ERROR','Station_Source_Overrides',i+2,'station_id',f'Unknown station {sid}','Match a station in Stations/Compressors')
                        if key in seen: add('ERROR','Station_Source_Overrides',i+2,'category','Duplicate station/category override','Keep one override per station and category')
                        seen.add(key)
                        if method not in ('factor','asset_default'): add('ERROR','Station_Source_Overrides',i+2,'method','Method must be factor or asset_default','Use an allowed method')
    except Exception as exc:
        add('ERROR','Phase 3','','attribution/overrides',str(exc),'Review Phase 3 inputs')
    return pd.DataFrame(issues,columns=['severity','worksheet','row','field','issue','suggested_action'])
