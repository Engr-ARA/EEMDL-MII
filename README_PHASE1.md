# MII Phase 1 — input clarity and validation

This release extends the Hybrid MII prototype without changing its published-study calculation pathway for existing workbooks.

## New workbook functionality

- `Data_Dictionary`: units, definitions, examples, required/conditional status, and precedence for key fields.
- Wrapped headers and README notes, widened columns, input-cell comments, and Excel validation lists for TD category and combustion driver type.
- Two optional `Stations` columns: `LDAR_surveys_per_year` and `LDAR_interval_hours`.
- `Leaks_Surveys` remains the preferred station-specific source of actual survey activity.

## Leak input hierarchy

1. If a station has rows in `Leaks_Surveys`, the model sums `leaks_found * rate * interval_hours` across those rows. `Stations.Leak_per_survey` is ignored for that station and a warning is shown if it is also populated.
2. If no survey rows exist for that station, the model uses `Leak_per_survey * LDAR_surveys_per_year * LDAR_interval_hours * rate`.
3. Missing station-level LDAR fields fall back to `Config.surveys_per_year` and `Config.survey_interval_hours`.
4. The survey-row `interval_hours` is required when survey rows are supplied. Blank or invalid values block the run rather than silently defaulting.

`BU_Leaks` contains measured **rates**, not survey counts. These rates are modeled separately from survey activity.

## Validation

- Before source-method selection and before model execution, the tool checks workbook structure, invalid/negative rates, duplicate IDs, compressor hours, LDAR inputs, invalid tank/malfunction fractions, and redundant leak counts.
- Blocking errors prevent execution; warnings do not. Download a CSV validation report from the validation panel.
- A `Validation_Report` sheet is included in the exported results.
- The validator is not a complete scientific or OGMP compliance audit; it cannot confirm the representativeness of measurements, appropriateness of factors, or TD attribution.

## Scope limits

This is Phase 1 only. It does not add dehydrators, flares, CCVs, event-based releases, joint attribution of aerial detections, or a full station-specific source-method override system. The existing hybrid factor placeholders are still test-only.

## Local test

From the `MII_Hybrid_OGMP` directory run `streamlit run app.py`, download the filled sample, upload it, review its expected duplicate-leak-count warnings, and run the model.
