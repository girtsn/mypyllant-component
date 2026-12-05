# v0.9.33 — Recognize bounded timing differences

- Preserve strict daily mismatch counts while distinguishing bounded, offsetting discrepancies from persistent energy differences. A timing classification is a diagnostic hypothesis, not proof of midnight allocation.
- Show cumulative and rolling two- and seven-day differences, net-to-absolute ratio, lag-one and cross-profile correlations in saved verification results and JSON export.
- Only classify complete periods of at least seven consecutive days with at least two strict mismatch days, both signs, at most 10% residual relative to absolute differences, and bounded cumulative and rolling deviations. Significant daily deviations, persistent weekly discrepancies and missing records remain actionable.
- Absolute guards: 1 kWh gas / 0.1 kWh electricity for cumulative and rolling discrepancies, half those limits for the closing residual. No new cloud calls or historical statistic writes.
- After upgrading, rerun the previous month's verification to populate the new fields. Review email automation so `timing_difference` and `minor_difference` are informational.

# v0.9.32 — Historical energy verification and reporting

- Retain the strict 10 Wh / 1% daily comparison, but classify small discrepancies as `minor_difference`; actionable differences retain the `mismatch` state. Incomplete data remains actionable.
- Report recorded and reported totals, net and absolute deviations, percentage differences, per-profile severity and daily coverage. Check exact hourly timestamps, including daylight-saving days.
- Keep up to 60 comparison snapshots (one latest result per checked range) locally, and include overlapping daily details in the existing date-based JSON export. Existing historical results without detailed data cannot be reconstructed without a fresh comparison.
- Allow one delayed retry of the scheduled monthly comparison after a transient unavailable API; do not retry quota or authentication failures automatically.
- Historical verification is read-only. No synthetic hourly data, automatic repair of old cumulative statistics, changed polling intervals, or changed statistic IDs. Use the existing reconciliation service to recheck a completed month.

Update via HACS and restart Home Assistant. Review automations that send email for the `mismatch` or `incomplete` state; `minor_difference` does not require urgent notification.

# v0.9.31 — Local period JSON export

- New administrator-only Vaillant Boiler Monitor sidebar: choose inclusive local dates, review available Recorder sources and download a single JSON file with preparation, initiation and error messages.
- Includes existing four external energy statistics, diagnostic sensor history, units, coverage and the latest separately labelled quality reconciliation. No cloud requests, statistics changes or polling changes. Existing export/report actions remain unchanged.
- File names include the integration and selected period. Live HA verification required.

# v0.9.30 — Recover rejected Vaillant OAuth sessions

- Serialize OAuth refreshes across system, energy and VR 921 gateway diagnostics polling. Refresh-token rotation is now protected by one lock and token expiry is rechecked after acquiring it.
- When Vaillant rejects a stale/revoked refresh token (`invalid_grant`), make a single synchronized fresh-login attempt. Trigger Home Assistant reauthentication if account credentials are rejected. Transient errors are not mislabeled as invalid credentials.
- Classify the underlying failed API request in the Vaillant Cloud Connection State `failure_reason` attribute (including authentication), rather than misreporting every failed token refresh as `api_unavailable`.
- Preserve physical gateway connectivity as a separate diagnostic, and retain all entity IDs, energy statistics IDs, cloud polling intervals, and read-only operation.
- Add regression tests for concurrent refreshes, session recovery, failed login, and diagnostic categorization.

Update via HACS and restart Home Assistant.

# v0.9.29 — Remove deprecated Home Assistant connection-class API

- Remove the obsolete `ConfigFlow.CONNECTION_CLASS` declaration that imported `CONN_CLASS_CLOUD_POLL` and triggered a Home Assistant 2026.11 startup warning (scheduled for removal in Home Assistant 2027.5).
- Continue declaring `"iot_class": "cloud_polling"` in the integration manifest, as Home Assistant requires.
- No changes to Vaillant login, cloud polling cadence, configuration entries, entity IDs, temperature handling, or other functionality.

# v0.9.28 — Home Assistant 2026.11 climate and water-heater API

Updated every Vaillant room thermostat, Ambisense room, ventilation climate entity, and domestic hot water entity to provide native temperature units, readings and setpoints using the new Home Assistant `native_*` properties. This resolves climate and water-heater deprecation warnings (removal scheduled in Home Assistant 2027.11) without changing physical units, device commands, or entity IDs.

- The existing climate tests now verify the native temperature properties.
- Home Assistant 2026.11.0 or later is required for this release.
- HACS users: update the integration and restart Home Assistant.

# v0.9.27 — Show actual reported Vaillant fault codes

Extends the v0.9.26 **Vaillant Reported Faults** diagnostic on the existing
ecoTEC device: it now retains the actual fault information already retrieved
from `/systems/{systemId}/diagnostic-trouble-codes`.

New diagnostic attributes:
- `reported_fault_count`: total number of reported codes, unchanged
- `reported_fault_codes`: up to 20 structured entries containing only safe
  `code`, `type`, `title`, `description`, and `occurred_at` (when returned)
- `fault_codes_truncated`: whether the full list exceeds the displayed list

No serial numbers, device identifiers, article numbers or raw API payloads
are copied into Home Assistant attributes. Fault code strings, status values,
text length and timestamp formats are validated and bounded.

Upstream myPyllant test fixtures confirm the nested shape: each returned
device entry has a `codes` array, and individual codes can contain the five
fields listed above. Empty successful arrays mean no faults reported through
this API; malformed/error responses remain unavailable, never a false 'healthy'.

**No new network requests or different polling cadence:** continues using
the v0.9.26 four-hour read-only gateway diagnostics coordinator.
The existing Energy dashboard, statistics, daily sensors, entity unique IDs
and historical data are not changed. Upgrade in HACS and restart Home Assistant.
