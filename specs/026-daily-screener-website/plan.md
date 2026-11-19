# Implementation plan

Extend the Django application and Python daily pipeline while keeping calculation, market-data acquisition, SQLite bundle publication, web UI, and optional notification adapters decoupled.

- Enrich the daily SQLite bundle (`web-bundle-v2`) with nullable indicators, exact flags, 3-level hierarchy paths, mixed-universe primary PR + pure-equity reference PR, and real-OHLC provenance without synthesizing missing bars.
- Serve responsive desktop/mobile templates and browser ES modules with independent dual-pane state, owner-private presets/watchlists, and dedicated sector statistics.
- Maintain versioned incremental daily acquisition (TW official post-close daily batch overlays + US grouped daily/splits with EOD release gating and non-blocking deferral), read-only preflight + caller-locked cloud input preparation, and atomic SQLite publication guarded against observed-history regression.
- Verify deterministic calculations, API/CSRF/ownership boundaries, failure isolation, and loopback demo HTTP workflows via `scripts/check.sh` and `scripts/check_web_http.sh`.
