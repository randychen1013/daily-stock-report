# Implementation plan

Extend the Django application and Python daily pipeline while keeping calculation, market-data acquisition, SQLite bundle publication, web UI, and optional notification adapters decoupled.

- Enrich the daily SQLite bundle (`web-bundle-v3`) with nullable indicators, exact flags, 3-level hierarchy paths, mixed-universe primary PR + pure-equity reference PR, and real-OHLC provenance without synthesizing missing bars.
- Serve responsive desktop/mobile templates and browser ES modules with independent dual-pane state, owner-private presets/watchlists, and dedicated sector statistics.
- Maintain versioned incremental daily acquisition (TW official post-close daily batch overlays + US grouped daily/splits with EOD release gating and non-blocking deferral), read-only preflight + caller-locked cloud input preparation, and atomic SQLite publication guarded against observed-history regression.
- Verify deterministic calculations, API/CSRF/ownership boundaries, failure isolation, and loopback demo HTTP workflows via `scripts/check.sh` and `scripts/check_web_http.sh`.

## Momentum filters

- TDD for exact high spans, zero-volume/missing inputs, two-window calculations, authenticated read-only query, private preset validation and browser state. Exercise all four acceptance cases 9–12. Use a synthetic bundle and isolated HTTP state, then the full project checks.
- Record the valid trailing span and strict-high span in daily indicators. Keep daily range/return inputs in a separate versioned SQLite table, read only the requested metric on demand with a source check. Store each daily percentage in units of 10⁻⁸ percentage points, compare sums or variances before rounding the display. Never send market-wide candle history in the overview. Version changes participate in the existing offline rebuild.
- Scope and capacity assessment (2026-12-16, Taipei). One website increment plus read-only project review, local Python/Node available. Exact agent quota unavailable. Prioritize verified calendar math and the website round trip, reserve time for regressions, audit and relay. Keep optional improvements separate. No competing fetch jobs or production changes.

## Momentum trading release

Isolate validation, data-quality repairs, owner workflows, forward tracking and release verification. Work estimates include tests, migration and deployment. Exact model quota is unavailable. The source-reconciliation work depends on independent dated exchange evidence. Test all deterministic transitions from synthetic inputs before implementation, then use isolated runtime checks and existing CI. If a phase is blocked, retain the previous verified release and record its exact boundary.

Use a dated availability bound on MomentumDay and the published session_closes map, including time zones and short sessions. Test the timestamp boundary first, then verify day changes, pause and resume, both markets and 5/10/20-session persistence. Run the migration on isolated state before deployment and verify production row counts afterward. This bounded correction fits the available local tools and deployment window. Exact quota is unavailable.

Use a reviewed set of dated terms for the opening gap, then retain validated exchange terms in daily quality metadata. Test isolated failures, conflicting evidence, source matching and repeat replay first. Rebuild offline in a separate directory and verify the publication on Railway. Local disk and CLI are available, exact agent quota is unknown. Reserve deployment time and avoid concurrent downloads.

## Option C · 2026-12-18

Extend the immutable bundle with precomputed true range percentages and exact adjusted high/low pairs for the last 252 sessions. Reuse the authenticated snapshot-bound volatility endpoint for two independently validated requests. Keep inputs out of the overview, intersect by symbol, and check demo, old bundle, presets, and desktop/mobile behavior. Publish new evidence only after offline rebuild.

## Fractional volume preservation · 2026-12-18

Preserve verified positive fractional volumes (`0 < volume < 1`) as floats in serialized bundle candles instead of rounding them down to `0` (`round(0.5) == 0` included), while keeping integer rounding for `volume >= 1`, exact `0` for `volume == 0`, and `source_volume=False` when `raw close <= 0`. Bump `WEB_BUNDLE_VERSION` to `web-bundle-v5` so startup rebuild and `_sources_fingerprint` invalidate prior `web-bundle-v4` bundles and stale held fingerprints without refetching market APIs. Follow TDD (red → green) across candle serialization, history-regression guard, two-date RS, momentum forward path, scheduler fingerprint invalidation, and `alignSeries`, then verify with `scripts/check.sh`, `scripts/check_web_http.sh`, and an isolated offline replay against real `data/local/daily-sources/` (no edits to live `data/local/` or remote deployment without approval). Scope and capacity: bounded single-module fix plus tests and docs using local Python/Node; exact agent quota remainder is unavailable, with conservative headroom kept for full checks and relay handoff. Deferred (unmodified, pending decision): per-market publish isolation, upstream Massive 6-decimal underflow (`v == 0` with `n > 0`), upstream Massive mid-refresh split-factor oscillation observed on `2026-04-28`–`2026-06-16` for six symbols, and `formatVolume` sub-1 display precision.
