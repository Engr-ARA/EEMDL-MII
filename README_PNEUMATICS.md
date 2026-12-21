# Routine pneumatic devices in the source-category configuration

The four routine pneumatic device types now appear in the **same** "Configure source categories (including routine pneumatics)" expander as the other source categories. There is no separate routine-pneumatics configuration section.

Each device offers EPA emission factor, operator emission factor, or measurement data from the single uploaded workbook. The default factors remain 2.3 (intermittent bleed), 6.8 (low bleed), 30.0 (high bleed), and 13.3 (pump), in scf CH4/hour/device. These were identified by the project as EPA-derived values. Their specific regulatory source, vintage, equipment applicability and methane-versus-gas basis still need confirmation before reporting; the UI requests a citation and allows the user to change the values.

For measurement-based inputs, use the `Routine_Pneumatics` worksheet in the same workbook: `device_type` and `rate_kgh` (kg CH4/hour/device). Zero-emission observations are retained. Measurement distributions are pooled by device type, not station.

The input-method audit includes all 21 categories. The routine pneumatic device types are not merged with malfunctioning pneumatics because they use different activity calculations and emission mechanisms.
