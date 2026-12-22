# EEMDL Measurement-Integrated Inventory (MII) Tool

## Overview

The MII tool develops annual methane inventories for compressor stations using operational data, source-level measurements, and emission factors. For each applicable source category, operators can select measurement data or an emission factor. Measurement-based categories use bootstrap resampling to characterize source-level variability and incorporate eligible aerial or site-level detections. Emission-factor categories apply the selected factor to the corresponding equipment activity data.

The tool produces station- and asset-level annual methane estimates, source-category breakdowns, and quantified uncertainty. It supports transparent inventory development and OGMP 2.0 reporting.

**Published methodology:** Raji et al., *Environmental Science & Technology* (2026).
https://doi.org/10.1021/acs.est.6c14604

## Quick test

1. Open the deployed tool in Chrome, Edge, or Firefox.
2. On first visit, allow time for the browser-based Python environment and scientific packages to load.
3. Download the blank template or the filled sample workbook from the sidebar.
4. Upload one consolidated inventory workbook.
5. Review workbook recognition and validation findings.
6. Configure each source category using measurement data, an EPA factor, or an operator-supplied factor.
7. Click **Run MII model** and review the asset, source, station, reconciliation, and data-quality results.

The filled sample contains synthetic data for testing only. Do not use its results for facility reporting.

## Measurement sufficiency

A measurement-based source distribution requires at least **two nonzero observations**. Categories with fewer than two nonzero observations are flagged and should use an emission factor unless additional measurements are supplied. More observations generally provide a more informative representation of variability.

## Local execution

Install the packages listed in requirements.txt, then run:

```bash
streamlit run app.py
```

The GitHub Pages deployment runs the application in the browser using stlite. Uploaded workbook data are processed locally in that browser deployment.

## Important notes

- Review all validation errors and warnings before running the model.
- Temporary factor placeholders are for software testing only and must be replaced before reporting.
- Emission-factor estimates are not updated by source-specific measurement distributions.
- Ambiguous, unattributed, false-positive, and offsite detections are not assigned to a source category for Bayesian updating.
- The tool is a research and inventory-development application; users remain responsible for confirming factor applicability, units, and reporting requirements.