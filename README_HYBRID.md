# MII Hybrid Tool

This version uses one consolidated `.xlsx` upload and one hybrid workflow. For each modeled source category, the operator selects measurement data, an EPA emission factor, or an operator emission factor. There is no separate measurement-only mode because the inventory can legitimately combine measurement-based and factor-based source estimates.

The web interface is intentionally compact: two source configuration cards per row. Factor citation text is not requested on the page. Built-in EPA-factor provenance remains in the internal factor library/export where available; operator-entered factors are identified as operator inputs.

Publication: https://doi.org/10.1021/acs.est.6c14604

Phase 1 adds input documentation, validation, leak precedence, and station-specific LDAR fallbacks. Phase 2 adds optional additional sources, emission events, component-level leaks, and shared-fuel allocation. Phase 3 adds conservative TD attribution/event matching and station-specific factor overrides. TD_Detections now includes a unique `detection_id` field so TD_Attribution works with the distributed template.
