# MII Phase 2: expanded emissions accounting (prototype)

This version extends Phase 1 while retaining **one consolidated workbook upload**. The new worksheets are optional and intentionally blank in both supplied templates. Existing inventories therefore retain their previous results unless operators add new records. These additions are **not automatically Bayesian-updated by aerial detections** and should not be described as OGMP Level 5 source estimates.

## Additional_Sources

Use for dehydrators, heaters, flares/combustors, crankcase vents, or other identified methane sources. Enter a unique `source_id`, valid `station_id`, `source_type`, `method`, `cv` (coefficient of variation, nonnegative; zero means deterministic), and `citation` describing the calculation. Choose one method:

- `measured_rate`: `rate_kg_h` (kg CH4/h) × `operating_hours` (h/year).
- `factor_activity`: `factor_kg_unit` (kg CH4/activity unit) × `activity_units_year` (activity units/year). Document the activity unit in the citation; this method does **not** infer factor units or perform conversions.
- `annual_mass`: `annual_kg` (kg CH4/year) carried through as provided.

For a flare, calculate **uncombusted methane** separately using defensible inlet methane flow and destruction efficiency, then enter its annual mass or rate. Do not enter the entire inlet gas flow as emitted methane. For dehydrators, distinguish process venting from any downstream control device and avoid duplicate records.

## Emission_Events

Use for planned blowdowns, emergency releases, or other discrete methane releases. Provide `event_id`, `station_id`, `event_type`, `cv`, and `citation`, plus **either** `annual_kg` (kg CH4/year) **or** `mass_kg_event` (kg CH4/event) and `event_count` (events/year). If `annual_kg` is present it takes precedence. Document if the event was observed by an aerial survey. An optional `overlap_id` must be unique across Additional_Sources and Emission_Events. This is a manual cross-check, **not** automatic TD matching.

## Component_Leaks

Use one row per station and component type. `method` is `leaker_factor` or `measured_leaker_rate`; `rate_kg_h_leaker` is a methane rate **per identified leaker**, not a population-average component factor. The model calculates `leaks_found × rate_kg_h_leaker × duration_hours`, with optional `cv`. A citation is mandatory. When any Component_Leaks row exists for a station, the legacy leak calculation for that station is **replaced** by the component-level estimate. Do not also put these same leaks in Additional_Sources. Zero-duration and zero-leaker records are permitted. Current Phase 2 does not implement a separate population-factor pathway or event persistence inference.

## Shared_Fuel and Fuel_Allocation

Use together when one annual fuel meter covers multiple compressor units. `Shared_Fuel` requires unique `meter_id`, `station_id`, `meter_mmbtu_year` (MMBtu/year), and `allocation_method=weighted`. `Fuel_Allocation` contains one row per participating unit with `meter_id`, `station_id`, `unit_id`, and nonnegative `weight` (for example rated fuel input × load factor × operating hours). Allocated unit fuel = meter fuel × unit weight / sum of participating weights. Existing unit-level `fuel_mmbtu_yr` for those units must be **zero or blank**, otherwise the run is rejected. The model does not guess allocation weights. Each compressor can belong to at most one shared meter.

## Model boundaries and uncertainty

The new source modules use independent lognormal distributions when `cv>0`, and deterministic annual quantities otherwise. This is a **simplifying uncertainty assumption**; correlations, measurement bias, event recurrence uncertainty, and shared factor uncertainty are not modeled. For source overlap, unique IDs and manual documentation are necessary. Additional source/event estimates are included in asset and station totals and the stacked station chart. Their provenance is exported in `Additional_Source_Audit`; fuel allocation is exported in `Fuel_Allocation_Audit`.

**No new EPA factors are pre-populated for dehydrators, flares, heaters, or component leaks.** Operators must supply scientifically appropriate values and citations. The legacy source-factor library remains unchanged.

## Suggested test

1. Start with `streamlit run app.py` and upload the supplied filled workbook. With all optional Phase 2 sheets empty, the numerical results should match Phase 1.
2. Add a row to Additional_Sources for `Station 001`, `method=measured_rate`, `rate_kg_h=1`, `operating_hours=100`, `cv=0`, and citation `test only`. This adds **0.1 mt CH4/year**.
3. Add a blowdown event with `mass_kg_event=10`, `event_count=2`, `cv=0`, citation `test only`; this adds **0.02 mt CH4/year**.
4. Add a Component_Leaks row and confirm that legacy station leak emissions are replaced rather than added.
5. For a shared meter, clear the existing fuel input of participating compressors before adding Shared_Fuel/Fuel_Allocation rows.

This is a prototype for operator testing; it has not been independently validated for regulatory reporting.
