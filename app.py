"""
MII Tool — Streamlit UI
=======================
Thin UI layer over mii_model.run_inventory(). Runs identically as:
  - a normal Streamlit app (`streamlit run app.py`), and
  - a static browser app via stlite (see index.html).

Nothing here does computation itself — all modeling lives in mii_model.py.
"""
import io
import hashlib
import json
import zipfile
from pathlib import Path
import pandas as pd
import streamlit as st

from mii_model import run_inventory, Config, PNEUMATIC_EF_SCFHR
from validation import validate_workbook, validate_phase2, validate_phase3

with open("ef_library.json", encoding="utf-8") as _ef_file:
    EPA_FACTOR_LIBRARY = json.load(_ef_file)

st.set_page_config(page_title="EEMDL MII Tool", layout="wide")

# ---- Brand theme (white + UT Austin burnt orange) ------------------------
# Background/body text stay white/near-black for readability; burnt orange is
# reserved for headings, links, buttons, and other accent/interactive
# elements (also set as the Streamlit theme primaryColor in
# .streamlit/config.toml, which covers buttons, sliders, and the active-tab
# underline that CSS alone can't reach).
BURNT_ORANGE = "#BF5700"
st.markdown(f"""
<style>
  h1, h2, h3 {{
      color: {BURNT_ORANGE} !important;
  }}
  h1 {{
      border-bottom: 3px solid {BURNT_ORANGE};
      padding-bottom: 0.3rem;
  }}
  a, a:visited {{
      color: {BURNT_ORANGE} !important;
  }}
  [data-testid="stMetricValue"] {{
      color: {BURNT_ORANGE};
  }}
  [data-testid="stSidebar"] {{
      background-color: #F7F3EF;
  }}
  .block-container {{
      padding-top: 2.4rem !important;
      padding-bottom: 2rem !important;
  }}
  [data-testid="stImage"] img {{
      margin-bottom: -0.35rem;
  }}
  .mii-workflow {{
      padding: 0.55rem 0.8rem; border: 1px solid #E5E1DC; border-radius: 0.5rem;
      background: #FBFAF8; margin: 0.35rem 0 0.8rem 0; font-weight: 600;
      text-align: center; letter-spacing: 0.01em;
  }}
</style>
""", unsafe_allow_html=True)

# Render from file bytes so the logo works in local Streamlit and stlite/GitHub Pages.
_logo = Path(__file__).resolve().parent / "eemdl_logo.png"
if _logo.is_file():
    st.image(_logo.read_bytes(), width=270)

st.title("Measurement-Integrated Inventory Tool")
st.caption(
    "Build an annual methane inventory for compressor stations using operational data, "
    "source-level measurements, and emission factors."
)
st.markdown(
    "This tool implements the measurement-integrated inventory framework described in the accompanying paper. "
    "For each applicable source category, operators can use **measurement data** or an **emission factor**. "
    "Where measurements are selected, the tool uses bootstrap resampling to characterize source-level variability "
    "and incorporates eligible aerial or site-level detections into the inventory estimate. Where an emission factor "
    "is selected, the factor is combined with the corresponding equipment activity data. "
    "The tool produces annual methane estimates at the station and asset levels, with source-category breakdowns "
    "and quantified uncertainty. It is designed to support transparent inventory development and OGMP 2.0 reporting."
)
st.caption(
    "Read the paper: [Raji et al., Environmental Science & Technology (2026)]"
    "(https://doi.org/10.1021/acs.est.6c14604) · In the GitHub Pages deployment, workbook data are processed locally in your browser."
)
st.markdown(
    '<div class="mii-workflow">1 Upload &nbsp;→&nbsp; 2 Validate &nbsp;→&nbsp; 3 Configure &nbsp;→&nbsp; 4 Run &nbsp;→&nbsp; 5 Results</div>',
    unsafe_allow_html=True,
)

# ---- Sidebar: run controls ---------------------------------------------
with st.sidebar:
    st.header("Run settings")
    quick = st.toggle("Quick preview (fewer iterations)", value=True,
                      help="2,000 bootstrap iterations instead of 9,999. "
                           "Faster, slightly noisier. Use the full run for final numbers.")
    estimate_type = st.radio("Estimate", ["Posterior (BU + TD)", "Prior (BU only)"],
                             help="Posterior integrates aerial TD detections; "
                                  "prior uses operator BU data only.")
    seed = st.number_input("Random seed", value=10, step=1,
                           help="Fix for reproducible results.")

    st.divider()
    st.markdown("**Need the template?**")
    # Streamlit serves downloads from Python bytes. Relative HTML links can
    # download the app's HTML shell instead of an actual XLSX when run locally.
    xlsx_mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    for filename, label in (
        ("Inventory_Template.xlsx", "Download blank template"),
        ("Inventory_Template_FILLED.xlsx", "Download filled sample (test data)"),
    ):
        path = Path(__file__).resolve().parent / filename
        if path.is_file():
            st.download_button(label, data=path.read_bytes(), file_name=filename,
                               mime=xlsx_mime, key=f"download_{filename}")
        else:
            st.warning(f"Template unavailable: {filename}")
    st.caption("Sample contains synthetic data for testing only.")

# ---- One consolidated workbook for all measurements ------------------------
st.subheader("1 · Upload inventory")
uploaded = st.file_uploader("Upload one completed MII inventory workbook (.xlsx)", type=["xlsx"])
if uploaded is None:
    for _key in ("mii_result", "mii_run_key", "mii_input_audit"):
        st.session_state.pop(_key, None)
    st.info("Upload one completed inventory workbook containing station activity and available measurements.")
    st.stop()

file_bytes = uploaded.getvalue()
# Check the actual file content, not just its .xlsx filename. A common failure
# is downloading an HTML page from a relative link named *.xlsx.
if not zipfile.is_zipfile(io.BytesIO(file_bytes)):
    st.error(
        "This is not a valid Excel .xlsx workbook. The file may be an HTML "
        "page saved with an .xlsx extension. Download the filled sample again "
        "using the sidebar's **Download filled sample (test data)** button, "
        "then upload that file."
    )
    st.stop()
# ---- Workbook recognition -------------------------------------------------
@st.cache_data(show_spinner=False)
def inspect_workbook_summary(workbook_bytes):
    """Summarize what the uploaded workbook actually contains."""
    xls = pd.ExcelFile(io.BytesIO(workbook_bytes), engine="openpyxl")

    def parse(name):
        return xls.parse(name) if name in xls.sheet_names else pd.DataFrame()

    stations = parse("Stations")
    compressors = parse("Compressors")
    td = parse("TD_Detections")

    station_count = (stations["station_id"].dropna().astype(str).str.strip()
                     .replace("", pd.NA).dropna().nunique()) if "station_id" in stations else 0
    if {"station_id", "unit_id"}.issubset(compressors.columns):
        comp_ids = (compressors[["station_id", "unit_id"]].dropna(how="all")
                    .fillna("").astype(str).apply(lambda r: "::".join(x.strip() for x in r), axis=1))
        compressor_count = comp_ids[comp_ids.str.replace("::", "", regex=False) != ""].nunique()
    elif "unit_id" in compressors:
        compressor_count = compressors["unit_id"].dropna().astype(str).str.strip().replace("", pd.NA).dropna().nunique()
    else:
        compressor_count = 0

    bu_specs = [
        ("BU_StackTests", "Driver Type", "ch4_kg_mmbtu", ["2SLB", "4SLB", "Turbine"]),
        ("BU_VentEmissions", "category", "rate_kgh", None),
        ("BU_Tanks", None, "rate_kgh", ["Tank"]),
        ("BU_Leaks", None, "rate_kgh", ["Leak"]),
        ("BU_Pneumatics", None, "rate_kgh", ["Pneumatic"]),
    ]
    bu_measurements = 0
    covered = set()
    for sheet, cat_col, value_col, fixed_cats in bu_specs:
        frame = parse(sheet)
        if value_col not in frame:
            continue
        vals = pd.to_numeric(frame[value_col], errors="coerce")
        valid = vals.notna() & (vals >= 0)
        bu_measurements += int(valid.sum())
        if fixed_cats:
            if cat_col and cat_col in frame:
                for cat in fixed_cats:
                    mask = frame[cat_col].astype(str).str.strip().eq(cat) & valid
                    if mask.any(): covered.add(cat)
            elif valid.any():
                covered.update(fixed_cats)
        elif cat_col in frame:
            covered.update(frame.loc[valid, cat_col].dropna().astype(str).str.strip().replace("", pd.NA).dropna().unique())

    routine = parse("Routine_Pneumatics")
    if {"device_type", "rate_kgh"}.issubset(routine.columns):
        vals = pd.to_numeric(routine["rate_kgh"], errors="coerce")
        valid = vals.notna() & (vals >= 0)
        bu_measurements += int(valid.sum())
        for dev in routine.loc[valid, "device_type"].dropna().astype(str).str.strip().replace("", pd.NA).dropna().unique():
            covered.add(f"routine:{dev}")

    if "rate_kgh" in td:
        td_vals = pd.to_numeric(td["rate_kgh"], errors="coerce")
        td_count = int((td_vals.notna() & (td_vals >= 0)).sum())
    else:
        td_count = 0

    return {
        "stations": int(station_count),
        "compressors": int(compressor_count),
        "bu_measurements": int(bu_measurements),
        "td_detections": int(td_count),
        "measurement_coverage": int(len(covered)),
    }

try:
    workbook_summary = inspect_workbook_summary(file_bytes)
except Exception as exc:
    st.error(f"Could not inspect workbook contents: {exc}")
    st.stop()

st.markdown("**Workbook recognized**")
st.caption(f"{uploaded.name} · {len(file_bytes) / 1024:,.1f} KB")
_m1, _m2, _m3, _m4, _m5 = st.columns(5)
_m1.metric("Stations", workbook_summary["stations"])
_m2.metric("Compressors", workbook_summary["compressors"])
_m3.metric("BU measurements", workbook_summary["bu_measurements"])
_m4.metric("TD detections", workbook_summary["td_detections"])
_m5.metric(
    "Measured source categories",
    f'{workbook_summary["measurement_coverage"]}/21',
    help="Configurable source categories with at least one valid workbook measurement; this is not the share of annual emissions measured.",
)
st.caption(
    "Measured source categories = configurable source categories with at least one valid measurement in the workbook. "
    "It is not a percentage of annual emissions."
)

# Pre-run structural and operational validation (not a substitute for QA of inputs).
validation_issues = pd.concat([validate_workbook(file_bytes), validate_phase2(file_bytes), validate_phase3(file_bytes)], ignore_index=True)
errors = validation_issues[validation_issues["severity"] == "ERROR"]
warnings = validation_issues[validation_issues["severity"] == "WARNING"]
st.subheader("2 · Validate")
with st.expander(f"Input validation: {len(errors)} error(s), {len(warnings)} warning(s)", expanded=len(errors)>0):
    if len(validation_issues):
        st.table(validation_issues)
        st.download_button("Download validation report (.csv)", validation_issues.to_csv(index=False).encode(),
                           "MII_validation_report.csv", mime="text/csv")
    else:
        st.success("No structural or operational issues detected by automated checks.")
if len(errors):
    st.error("Correct the blocking errors listed above before running the model.")
    st.stop()
if len(warnings):
    st.warning("Review the input warnings. The model can still run; survey-level leak records take precedence over station fallback values.")

@st.cache_data(show_spinner=False)
def inspect_measurements(workbook_bytes):
    """Count usable measurements from the master workbook, not separate uploads."""
    xls = pd.ExcelFile(io.BytesIO(workbook_bytes), engine="openpyxl")
    sheets = {
        "BU_StackTests": ("Driver Type", "ch4_kg_mmbtu"),
        "BU_VentEmissions": ("category", "rate_kgh"),
        "BU_Tanks": (None, "rate_kgh"),
        "BU_Leaks": (None, "rate_kgh"),
        "BU_Pneumatics": (None, "rate_kgh"),
        "TD_Detections": ("category", "rate_kgh"),
    }
    missing_sheets = [name for name in sheets if name not in xls.sheet_names]
    if missing_sheets:
        raise ValueError("Missing required worksheets: " + ", ".join(missing_sheets))
    data = {}
    for name, (category_col, value_col) in sheets.items():
        frame = xls.parse(name)
        needed = [value_col] + ([category_col] if category_col else [])
        absent = [col for col in needed if col not in frame.columns]
        if absent:
            raise ValueError(f"{name}: missing columns: {', '.join(absent)}")
        data[name] = frame
    counts = {}
    for cat, _, _ in SOURCE_CATEGORIES:
        if cat in ("2SLB", "4SLB", "Turbine"):
            frame = data["BU_StackTests"]
            values = frame.loc[frame["Driver Type"] == cat, "ch4_kg_mmbtu"]
        elif cat in ("Tank", "Leak", "Pneumatic"):
            name = {"Tank": "BU_Tanks", "Leak": "BU_Leaks", "Pneumatic": "BU_Pneumatics"}[cat]
            values = data[name]["rate_kgh"]
        else:
            frame = data["BU_VentEmissions"]
            values = frame.loc[frame["category"] == cat, "rate_kgh"]
        numeric = pd.to_numeric(values, errors="coerce")
        counts[cat] = {"valid": int((numeric.notna() & (numeric >= 0)).sum()),
                       "positive": int((numeric > 0).sum()),
                       "invalid": int((numeric < 0).sum())}
    return counts

# Source list is defined below; inspection runs only after that definition.

SOURCE_CATEGORIES = [
    ("2SLB", "Engine exhaust — 2-stroke lean-burn", "kg CH4/MMBtu"),
    ("4SLB", "Engine exhaust — 4-stroke lean-burn", "kg CH4/MMBtu"),
    ("Turbine", "Engine exhaust — gas turbine", "kg CH4/MMBtu"),
    ("RPV_Op", "Reciprocating packing vents — operating", "kg CH4/h"),
    ("RPV_Stdby", "Reciprocating packing vents — standby", "kg CH4/h"),
    ("DSV_Op", "Dry-seal vents — operating", "kg CH4/h"),
    ("DSV_Stdby", "Dry-seal vents — standby", "kg CH4/h"),
    ("WSV_Op", "Wet-seal vents — operating", "kg CH4/h"),
    ("BDV_Recip_Op", "Reciprocating blowdown valve — operating", "kg CH4/h"),
    ("BDV_Recip_Stdby", "Reciprocating blowdown valve — standby", "kg CH4/h"),
    ("BDV_Cent_Op", "Centrifugal blowdown valve — operating", "kg CH4/h"),
    ("BDV_Cent_Stdby", "Centrifugal blowdown valve — standby", "kg CH4/h"),
    ("ISO_Recip", "Reciprocating isolation valve", "kg CH4/h"),
    ("ISO_Cent", "Centrifugal isolation valve", "kg CH4/h"),
    ("Tank", "Tank emissions", "kg CH4/h"),
    ("Leak", "Equipment leaks", "kg CH4/h"),
    ("Pneumatic", "Malfunctioning pneumatic devices", "kg CH4/h"),
]

try:
    measurement_counts = inspect_measurements(file_bytes)
except Exception as exc:
    st.error(f"Cannot validate the uploaded workbook: {exc}")
    st.stop()

st.subheader("3 · Configure source methods")
st.caption("Choose the data basis for each source. Measurements are read from the single uploaded workbook; emission factors can use the built-in EPA library or an operator-entered value.")

# Routine-pneumatic measurements are stored in the same master workbook.
try:
    _routine_xls = pd.ExcelFile(io.BytesIO(file_bytes), engine="openpyxl")
    _routine_df = (_routine_xls.parse("Routine_Pneumatics") if "Routine_Pneumatics" in _routine_xls.sheet_names
                   else pd.DataFrame(columns=["device_type", "rate_kgh"]))
except Exception:
    _routine_df = pd.DataFrame(columns=["device_type", "rate_kgh"])

category_inputs = {}
routine_inputs = {}
routine_audit = []
input_fingerprint = []

# One compact configuration surface: three source cards per row.
ALL_SOURCE_CARDS = [("standard", c, label, units) for c, label, units in SOURCE_CATEGORIES] + [
    ("routine", device, f"Routine pneumatic — {device.replace('_', ' ').title()}", "scf CH4/h/device")
    for device in PNEUMATIC_EF_SCFHR
]

st.info("EPA library values are prefilled where available. Temporary test-only defaults are clearly flagged and must be replaced before reporting.")

for i in range(0, len(ALL_SOURCE_CARDS), 3):
    cols = st.columns(3, gap="small")
    for col, card in zip(cols, ALL_SOURCE_CARDS[i:i+3]):
        kind, key, label, units = card
        with col:
            with st.container(border=True):
                st.markdown(f"**{label}**")

                if kind == "standard":
                    default = EPA_FACTOR_LIBRARY[key]
                    nonzero_n = measurement_counts[key]["positive"]
                    measurement_available = nonzero_n >= 2
                    choices = (["Measurement data", "EPA emission factor", "Operator emission factor"]
                               if measurement_available else
                               ["EPA emission factor", "Operator emission factor"])
                    if not measurement_available:
                        st.error(
                            f"Only {nonzero_n} nonzero measurement(s). At least 2 are needed "
                            "to construct a bootstrap distribution; select an emission factor."
                        )
                    choice = st.selectbox(
                        "Data basis",
                        choices,
                        key=f"basis_{key}",
                    )
                    if choice == "Measurement data":
                        category_inputs[key] = {"mode": "measurement"}
                        input_fingerprint.append((key, "measurement"))
                    else:
                        is_epa = choice.startswith("EPA")
                        rate = st.number_input(
                            f"Factor ({units})", min_value=0.0,
                            value=float(default["rate"]) if is_epa else 0.0,
                            format="%.6f", key=f"ef_{key}")
                        cv = st.number_input("Factor CV", min_value=0.0, value=0.0,
                                             format="%.3f", key=f"cv_{key}")
                        frequency = 1.0
                        if key.startswith(("BDV_", "ISO_")) or key == "Tank":
                            frequency = st.number_input("Emitting fraction", min_value=0.0,
                                max_value=1.0, value=1.0, step=0.05, key=f"freq_{key}")
                        is_placeholder = is_epa and default["status"].startswith("TEMPORARY") and abs(rate-default["rate"]) < 1e-12
                        if is_placeholder:
                            st.warning("Temporary test-only default")
                        citation = default.get("citation", "") if is_epa else "Operator-entered factor"
                        status = ("TEMPORARY PLACEHOLDER — NOT EPA" if is_placeholder else
                                  ("EPA verified" if is_epa and default["status"] == "EPA verified" and abs(rate-default["rate"])<1e-12
                                   else "Operator-entered / modified"))
                        category_inputs[key] = {"mode": "factor", "rate": rate, "cv": cv,
                            "frequency": frequency, "citation": citation, "basis": choice,
                            "units": units, "factor_status": status}
                        input_fingerprint.append((key, choice, rate, cv, frequency, status))
                else:
                    default_ef = float(PNEUMATIC_EF_SCFHR[key])
                    _routine_values = pd.to_numeric(_routine_df.loc[
                        _routine_df["device_type"].astype(str).str.strip() == key, "rate_kgh"], errors="coerce"
                    ) if {"device_type", "rate_kgh"}.issubset(_routine_df.columns) else pd.Series(dtype=float)
                    _routine_nonzero = int((_routine_values > 0).sum())
                    _routine_choices = ["EPA emission factor", "Operator emission factor"]
                    if _routine_nonzero >= 2 and not (_routine_values < 0).any():
                        _routine_choices.append("Measurement data")
                    else:
                        st.error(
                            f"{_routine_nonzero} nonzero measurement(s). At least 2 are needed "
                            "to construct a bootstrap distribution."
                        )
                    selected = st.selectbox("Data basis", _routine_choices,
                        key=f"routine_basis_{key}")
                    if selected == "Measurement data":
                        if {"device_type", "rate_kgh"}.issubset(_routine_df.columns):
                            vals = pd.to_numeric(_routine_df.loc[
                                _routine_df["device_type"].astype(str).str.strip() == key, "rate_kgh"], errors="coerce")
                            valid = int((vals.notna() & (vals >= 0)).sum())
                            invalid = int((vals < 0).sum())
                        else:
                            valid, invalid = 0, 0
                        routine_inputs[key] = {"mode": "measurement"}
                        citation = "Routine_Pneumatics worksheet"
                        routine_audit.append({"category": f"Routine pneumatic — {key}", "basis": "Measurement data",
                            "rate": None, "units": "kg CH4/h/device", "cv": None, "citation": citation,
                            "factor_status": "Measured", "emitting_fraction": None})
                        input_fingerprint.append((key, "measurement"))
                    else:
                        is_epa = selected.startswith("EPA")
                        factor = st.number_input("Factor (scf CH4/h/device)", min_value=0.0,
                            value=default_ef if is_epa else 0.0, format="%.4f", key=f"routine_ef_{key}")
                        cv = st.number_input("Factor CV", min_value=0.0, value=0.0,
                            format="%.3f", key=f"routine_cv_{key}")
                        citation = "EPA routine-pneumatic factor library" if is_epa else "Operator-entered factor"
                        routine_inputs[key] = {"mode": "factor", "rate_scfhr": factor, "cv": cv, "citation": citation}
                        routine_audit.append({"category": f"Routine pneumatic — {key}",
                            "basis": "EPA emission factor" if is_epa else "Operator emission factor",
                            "rate": factor, "units": "scf CH4/h/device", "cv": cv, "citation": citation,
                            "factor_status": "EPA default" if is_epa and factor == default_ef else "Operator-entered / modified",
                            "emitting_fraction": None})
                        input_fingerprint.append((key, selected, factor, cv))

st.caption("Emission-factor selections replace the source-rate distribution for that category; TD updating is not applied to those categories. CV represents factor uncertainty.")

# ---- Explicit model run ---------------------------------------------------
st.subheader("4 · Review & run")
# A hash lets us tell whether the selected file/settings differ from the result
# currently stored in this browser session.
file_hash = hashlib.sha256(file_bytes).hexdigest()
requested_resamples = 2000 if quick else 9999
use_posterior = estimate_type.startswith("Posterior")
run_key = (file_hash, requested_resamples, int(seed), use_posterior,
           hashlib.sha256(repr(input_fingerprint).encode()).hexdigest())

_method_counts = {"Measurement": 0, "EPA EF": 0, "Operator EF": 0}
for _entry in category_inputs.values():
    if _entry.get("mode") == "measurement": _method_counts["Measurement"] += 1
    elif str(_entry.get("basis", "")).startswith("EPA"): _method_counts["EPA EF"] += 1
    else: _method_counts["Operator EF"] += 1
for _entry in routine_inputs.values():
    if _entry.get("mode") == "measurement": _method_counts["Measurement"] += 1
    elif "EPA" in str(_entry.get("citation", "")): _method_counts["EPA EF"] += 1
    else: _method_counts["Operator EF"] += 1
_r1, _r2, _r3, _r4 = st.columns(4)
_r1.metric("Measurement", _method_counts["Measurement"])
_r2.metric("EPA EF", _method_counts["EPA EF"])
_r3.metric("Operator EF", _method_counts["Operator EF"])
_r4.metric("Iterations", f"{requested_resamples:,}")

run_clicked = st.button(
    "Run MII model",
    type="primary",
    use_container_width=True,
)

if run_clicked:
    cfg = Config(
        n_resamples=requested_resamples,
        random_state=int(seed),
    )
    model_input = io.BytesIO(file_bytes)

    missing_measurements = [cat for cat, entry in category_inputs.items()
                            if entry["mode"] == "measurement" and
                            measurement_counts[cat]["positive"] < 2]
    if missing_measurements:
        st.error("Measurement data selected, but fewer than two nonzero observations were found for: "
                 + ", ".join(missing_measurements)
                 + ". Add measurements to the corresponding worksheet in the single workbook, "
                   "or choose an emission factor for those categories.")
        st.stop()
    invalid_measurements = [cat for cat, entry in category_inputs.items()
                            if entry["mode"] == "measurement" and
                            measurement_counts[cat]["invalid"] > 0]
    if invalid_measurements:
        st.error("Negative measurement rates are not permitted for: "
                 + ", ".join(invalid_measurements))
        st.stop()
    progress = st.progress(0, text="Starting MII model…")

    def _update_progress(percent, message):
        progress.progress(percent, text=f"{percent}% · {message}")

    try:
        result = run_inventory(
            model_input,
            config=cfg,
            use_posterior=use_posterior,
            preserve_run_settings=True,
            category_inputs=category_inputs,
            routine_pneumatic_inputs=routine_inputs,
            progress_callback=_update_progress,
        )
    except Exception as e:
        progress.empty()
        st.error(f"Could not process the file: {e}")
        st.exception(e)
        st.stop()

    st.session_state["mii_result"] = result
    st.session_state["mii_run_key"] = run_key
    st.session_state["mii_input_audit"] = [
        {"category": cat, "basis": ent.get("basis", "Measurement data"),
         "rate": ent.get("rate"), "units": ent.get("units", "kg CH4/h"),
         "cv": ent.get("cv"), "emitting_fraction": ent.get("frequency"),
         "citation": ent.get("citation", "Consolidated inventory workbook"),
         "factor_status": ent.get("factor_status", "Measurement data")}
        for cat, ent in (category_inputs if category_inputs else
            {cat: {"mode": "measurement"} for cat, _, _ in SOURCE_CATEGORIES}).items()] + routine_audit

    progress.progress(100, text="100% · Model run complete")
    st.success(
        f"✓ Model run complete — {result.config.n_resamples:,} bootstrap/Monte Carlo iterations used."
    )

# Keep the completed result visible when users click download buttons, change
# tabs, or otherwise trigger a normal Streamlit rerun.
result = st.session_state.get("mii_result")
stored_key = st.session_state.get("mii_run_key")

if result is None:
    st.info("The file is ready. Select your run settings, then click **Run MII model**.")
    st.stop()

if stored_key != run_key:
    st.warning(
        "The uploaded file or run settings have changed since the displayed results were generated. "
        "Click **Run MII model** to update the results."
    )

cfg = result.config


import figures as figmod


# ---- Figure display helper ----------------------------------------------
# st.pyplot rasterizes at a modest dpi and the browser then rescales it, which
# looks soft. Instead we render each figure to a 300-dpi PNG ourselves, show
# that image (the browser downsamples a large image = crisp), and offer the
# very same high-res PNG for download.
FIG_DPI = 300

def _show(fig, fname):
    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight", dpi=FIG_DPI, facecolor="white")
    png = buf.getvalue()
    st.image(png, use_container_width=True)
    st.download_button(f"Download {fname}", png, fname, mime="image/png",
                       key=f"dl_{fname}")

st.header("5 · Results")

# Audit metadata used by the Data quality tab and export workbook.
_audit = pd.DataFrame(st.session_state.get("mii_input_audit", []))
if not _audit.empty:
    _audit["method_group"] = _audit.apply(
        lambda r: "Measurement" if r["basis"] == "Measurement data" else
        ("Temporary placeholder" if "TEMPORARY" in str(r["factor_status"]) else
         ("EPA factor" if r["basis"].startswith("EPA") else "Operator factor")), axis=1)
    _counts = _audit["method_group"].value_counts()
else:
    _counts = pd.Series(dtype="int64")

def _display_table(df):
    d = df.copy()
    for c in d.select_dtypes(include="number").columns:
        d[c] = d[c].round(2)
    # Set station_id / unit_id as index just for tidy display (st.table always
    # shows an index; using an ID keeps it meaningful instead of 0..n-1).
    for id_col in ("station_id", "unit_id"):
        if id_col in d.columns:
            d = d.set_index(id_col)
            break
    return d



tab_overview, tab_sources, tab_stations, tab_recon, tab_quality, tab_export = st.tabs(
    ["Overview", "Sources", "Stations", "Reconciliation", "Data quality", "Export"]
)

with tab_overview:
    st.subheader("Asset methane inventory")
    fs = result.asset_summary
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Mean (mt CH₄/yr)", f"{fs['mean_mt_yr']:,.0f}")
    c2.metric("10th percentile", f"{fs['p10_mt_yr']:,.0f}")
    c3.metric("Median", f"{fs['p50_mt_yr']:,.0f}")
    c4.metric("90th percentile", f"{fs['p90_mt_yr']:,.0f}")

    import matplotlib.pyplot as _plt
    _fig, _ax = _plt.subplots(figsize=(7, 3.5), dpi=150)
    _samples = result.asset_total_samples
    _ax.hist(_samples, bins=40, color="#1f5fbf", alpha=0.85, edgecolor="white", linewidth=0.3)
    _ax.axvline(fs["mean_mt_yr"], color="red", linestyle="--", linewidth=1.4,
                label=f"Mean {fs['mean_mt_yr']:,.0f}")
    _ax.axvline(fs["p10_mt_yr"], color="gray", linestyle=":", linewidth=1.2,
                label=f"P10 {fs['p10_mt_yr']:,.0f}")
    _ax.axvline(fs["p90_mt_yr"], color="gray", linestyle=":", linewidth=1.2,
                label=f"P90 {fs['p90_mt_yr']:,.0f}")
    _ax.set_xlabel("Asset annual emissions (mt CH$_4$ yr$^{-1}$)")
    _ax.set_ylabel("Frequency")
    _ax.legend(fontsize=8, frameon=False)
    _ax.set_yticks([])
    _fig.tight_layout()
    _show(_fig, "Asset_total_distribution.png")

    fbc = result.asset_by_category
    if fbc is not None and len(fbc):
        st.subheader("Largest source contributions")
        _overview = fbc[["source_category", "L5_mt_yr", "pct_of_asset_L5"]].copy().head(7)
        st.table(_overview.round(1).rename(columns={
            "source_category": "Source category",
            "L5_mt_yr": "Annual emissions (mt/yr)",
            "pct_of_asset_L5": "% of asset",
        }).set_index("Source category"))

with tab_sources:
    st.subheader("Asset total by source category")
    st.caption("Bottom-up (L4) versus measurement-integrated (L5) annual emissions.")
    fbc = result.asset_by_category
    if fbc is not None and len(fbc):
        _fig2, _ax2 = _plt.subplots(figsize=(7.5, 4.2), dpi=150)
        _y = range(len(fbc))
        _ax2.barh(_y, fbc["L4_mt_yr"], height=0.38, color="#1f5fbf", alpha=0.85,
                  label="Bottom-up (L4)", align="edge")
        _ax2.barh([i - 0.38 for i in _y], fbc["L5_mt_yr"], height=0.38, color="#e07b00",
                  alpha=0.85, label="Measurement-integrated (L5)", align="edge")
        _ax2.set_yticks(_y)
        _ax2.set_yticklabels(fbc["source_category"], fontsize=9)
        _ax2.invert_yaxis()
        _ax2.set_xlabel("Asset annual emissions (mt CH$_4$ yr$^{-1}$)")
        _ax2.legend(fontsize=8, frameon=False)
        _ax2.grid(True, axis="x", linewidth=0.3, alpha=0.4)
        _fig2.tight_layout()
        _show(_fig2, "Asset_total_by_source_category.png")
        st.table(fbc.round(1).rename(columns={
            "source_category": "Source category",
            "L4_mt_yr": "L4 (mt/yr)",
            "L5_mt_yr": "L5 (mt/yr)",
            "pct_of_asset_L5": "% of asset (L5)",
            "revision_mt_yr": "Revision (mt/yr)",
            "pct_of_revision": "% of total revision",
        }).set_index("Source category"))
    else:
        st.info("Asset-by-category breakdown not available.")

    st.subheader("Source distributions")
    fig_tabs = st.tabs(["Prior distributions", "Prior vs posterior"])
    with fig_tabs[0]:
        _show(figmod.figure2_prior_distributions(result), "Figure2_prior_distributions.png")
    with fig_tabs[1]:
        _show(figmod.figure4_prior_posterior(result), "Figure4_prior_posterior.png")

with tab_stations:
    st.subheader("Source-category contribution by station")
    st.caption("Each bar is one station; segments show that station's source-category mix.")
    _show(figmod.figure_station_source_breakdown(result), "Figure_station_source_breakdown.png")
    st.subheader("Per-station estimates")
    st.table(_display_table(result.per_station))
    st.subheader("Per-compressor breakdown")
    st.caption("Each row is one physical compressor unit. Exhaust is zero for electric-driven units.")
    st.table(_display_table(result.per_compressor))

with tab_recon:
    st.subheader("Source categories: prior vs posterior")
    st.caption("Mean emission rate before and after integrating eligible TD detections.")
    st.table(_display_table(result.category_summary))
    _show(figmod.figure4_prior_posterior(result), "Figure4_prior_posterior_reconciliation.png")
    st.subheader("TD attribution")
    if result.td_attribution_audit is not None and not result.td_attribution_audit.empty:
        st.table(result.td_attribution_audit.fillna(""))
    else:
        st.info("No TD attribution records were provided; legacy TD processing was used.")

with tab_quality:
    if int(_counts.get("Temporary placeholder", 0)):
        st.error(
            "Results contain temporary, unverified factors. These estimates are for demonstration only, "
            "not OGMP reporting or compliance use."
        )

    st.subheader("Input methods")
    if not _audit.empty:
        st.table(
            _audit[["category", "method_group", "rate", "units", "cv",
                    "emitting_fraction", "factor_status"]].fillna("—")
        )
    else:
        st.info("No input-method audit information is available.")

    st.subheader("Validation")
    if len(validation_issues):
        st.table(validation_issues)
    else:
        st.success("No structural or operational issues detected by automated checks.")

    st.subheader("Additional sources and overrides")
    if result.additional_source_audit is not None and not result.additional_source_audit.empty:
        st.table(result.additional_source_audit.round(3))
    else:
        st.info("No additional source or event records were provided.")
    if result.fuel_allocation_audit is not None and not result.fuel_allocation_audit.empty:
        st.markdown("**Shared fuel-meter allocation**")
        st.table(result.fuel_allocation_audit.round(3))
    if result.station_override_audit is not None and not result.station_override_audit.empty:
        st.markdown("**Station-specific factor overrides**")
        st.table(result.station_override_audit.fillna(""))

with tab_export:
    st.subheader("Export results")
def build_results_xlsx() -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        result.per_station.to_excel(xw, sheet_name="Per_Station", index=False)
        if result.additional_source_audit is not None:
            result.additional_source_audit.to_excel(xw, sheet_name="Additional_Source_Audit", index=False)
        if result.fuel_allocation_audit is not None:
            result.fuel_allocation_audit.to_excel(xw, sheet_name="Fuel_Allocation_Audit", index=False)
        validation_issues.to_excel(xw, sheet_name="Validation_Report", index=False)
        if result.td_attribution_audit is not None:
            result.td_attribution_audit.to_excel(xw, sheet_name="TD_Attribution_Audit", index=False)
        if result.station_override_audit is not None:
            result.station_override_audit.to_excel(xw, sheet_name="Station_Overrides", index=False)
        result.per_compressor.to_excel(xw, sheet_name="Per_Compressor", index=False)
        result.category_summary.to_excel(xw, sheet_name="Categories", index=False)
        if st.session_state.get("mii_input_audit"):
            pd.DataFrame(st.session_state["mii_input_audit"]).to_excel(
                xw, sheet_name="Source_Input_Audit", index=False)
            if not _audit.empty:
                _audit.to_excel(xw, sheet_name="Input_Method_Summary", index=False)
        if result.asset_by_category is not None:
            result.asset_by_category.to_excel(xw, sheet_name="Asset_By_Category", index=False)
        pd.DataFrame([result.asset_summary]).to_excel(xw, sheet_name="Asset_Total", index=False)
        # provenance: record the exact config used
        pd.DataFrame([{
            "n_resamples": cfg.n_resamples,
            "random_state": cfg.random_state,
            "estimate": "posterior" if use_posterior else "prior",
        }]).to_excel(xw, sheet_name="Run_Config", index=False)
    return buf.getvalue()


    st.download_button("Download results (.xlsx)", build_results_xlsx(),
                       "MII_results.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    if len(validation_issues):
        st.download_button("Download validation report (.csv)",
                           validation_issues.to_csv(index=False).encode(),
                           "MII_validation_report.csv", mime="text/csv", key="validation_export_tab")

