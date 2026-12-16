# Implementation plan

Extend the Django application and Python daily pipeline while keeping calculation, market-data acquisition, SQLite bundle publication, web UI, and optional notification adapters decoupled.

- Enrich the daily SQLite bundle (`web-bundle-v2`) with nullable indicators, exact flags, 3-level hierarchy paths, mixed-universe primary PR + pure-equity reference PR, and real-OHLC provenance without synthesizing missing bars.
- Serve responsive desktop/mobile templates and browser ES modules with independent dual-pane state, owner-private presets/watchlists, and dedicated sector statistics.
- Maintain versioned incremental daily acquisition (TW official post-close daily batch overlays + US grouped daily/splits with EOD release gating and non-blocking deferral), read-only preflight + caller-locked cloud input preparation, and atomic SQLite publication guarded against observed-history regression.
- Verify deterministic calculations, API/CSRF/ownership boundaries, failure isolation, and loopback demo HTTP workflows via `scripts/check.sh` and `scripts/check_web_http.sh`.

## Momentum filters

- TDD for exact high spans, zero-volume/missing inputs, two-window calculations, authenticated read-only query, private preset validation and browser state. Exercise all four acceptance cases 9–12. Use a synthetic bundle and isolated HTTP state, then the full project checks.
- Record the valid trailing span and strict-high span in daily indicators. Keep daily range/return inputs in a separate versioned SQLite table, read only the requested metric on demand with a source check. Store each daily percentage in units of 10⁻⁸ percentage points, compare sums or variances before rounding the display. Never send market-wide candle history in the overview. Version changes participate in the existing offline rebuild.
- Scope and capacity assessment (2026-12-16, Taipei). One website increment plus read-only project review, local Python/Node available. Exact agent quota unavailable. Prioritize verified calendar math and the website round trip, reserve time for regressions, audit and relay. Keep optional improvements separate. No competing fetch jobs or production changes.
