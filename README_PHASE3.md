# Phase 3 — conservative attribution and station-level overrides

The existing input workbook remains valid without the two new optional worksheets.

## TD_Attribution
Populate `detection_id` in `TD_Detections` and add one row per reviewed detection to `TD_Attribution`.
Statuses: `confirmed`, `probable`, `ambiguous`, `unattributed`, `false_positive`, `offsite`.
`resolved_category` must match an existing source-rate category for confirmed/probable records.
`event_id` can match an entry in `Emission_Events`: matched observations are excluded from the source-rate Bayesian update to avoid counting the same event as a representative source measurement. All unreviewed detections are excluded when attribution records exist. This is a conservative filtering rule, **not** a joint Bayesian likelihood for mixed detections. Document ambiguous detections rather than splitting them arbitrarily.

## Station_Source_Overrides
One row per `(station_id, category)` with `method=factor`, `factor_kg_h`, `cv`, `citation`; `frequency` 0..1 required for BDV/ISO and Tank. Engine categories 2SLB/4SLB/Turbine use kg CH4/MMBtu instead. The same category-factor uncertainty is sampled with the same random draws across stations to represent common parameter uncertainty (perfectly shared within the category), not independently re-drawn at every station. Different factor values at different stations are still driven by the same standardized uncertainty draw. `asset_default` means no override.

## Limitations
Station-specific **measurement** distributions and hierarchical Bayesian inference are not implemented. No automatic allocation of ambiguous detections, no TD correction of event mass, no automated physical overlap detection beyond event_id matching. Correlations between different categories are not modeled. No regulatory certification is implied.

## Test
Run `streamlit run app.py` in this directory. The filled sample leaves Phase 3 sheets blank and should reproduce the Phase 2 results. To test attribution, add a `detection_id` column to `TD_Detections` with unique values and matching rows in `TD_Attribution`. To test station override, add a factor row in `Station_Source_Overrides` and compare station and asset results.
