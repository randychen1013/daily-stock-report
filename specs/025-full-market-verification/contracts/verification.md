# Verification calculation API

Module: `daily_stock_report.verification`（inputs validated via `parse_snapshot`/`load_snapshot`; pure computation without env/network/DB）.

- `moving_average_columns(market, symbol) -> MovingAverageColumns`: independent 50/150/200-day exact `Fraction` SMAs and strict `>` flags (`tie -> False`, missing/short -> `None` with sorted `reason_codes`).
- `rs_line_history(market, symbol) -> RsLineHistory`: checks the latest 63 market sessions against each session's 252-session window (`314` sessions for full coverage); any valid strict high -> `True`, all 63 complete with no high -> `False`, otherwise `None`.
- `build_verification_export(snapshot, *, excluded_kinds=MIXED_EXCLUDED_KINDS) -> VerificationExport`: `scope="declared_snapshot_universe"`, sorted TW/US markets, excludes only `excluded_kinds` (default `("index",)` so ETFs and emerging shares participate in mixed primary PR while `equity_pr` tracks pure-equity reference PR over `PURE_EQUITY_KINDS`).
- `sample_rankings(export, *, kinds=None) -> dict[str, dict[str, int]]`: ranks computed raw scores separately without unblocking `blocked_incomplete` full-market status; supports `kinds=PURE_EQUITY_KINDS` for pure-equity sample PR.
- `verification_to_dict(export) -> dict`: JSON-ready projection including `kind`, `pr`, `equity_pr`, exact `pr_weights`, and schema-4 listing/quality fields (`listed_on`, `history_start`, `history_sessions_is_lower_bound`, `score_reason_codes`, `score_missing_dates`).
- Snapshot schemas `3`/`4` preserve observed `history_start` lower bounds without fabricating IPO dates (`listed_on=None` with `< 253` observed sessions stays `source_incomplete`, never partial-RS).
