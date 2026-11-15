# Responsive daily stock screener

Date: 2026-11-15. Status: implementation authorized; verification in progress.

## Confirmed behavior

- Desktop and mobile can browse TW/US stocks quickly through sector lists and previous/next actions.
- Major/middle/small classification paths support multiple memberships and deduplicated parent statistics.
- One or two synchronized daily charts support independent symbol selection and active-pane list navigation.
- All filters in [the catalog](../../docs/egm/screener-filter-catalog.md) are in scope. Current price means the completed session's close. Price above SMA50/150/200 are independent exact comparisons; unknown data remains unknown.
- A separate statistics page ranks strong sectors, explains metrics and coverage, and opens the corresponding list.
- Daily data acquisition and validation produces one identifiable result for website, Gmail, LINE and Notion. Website publication and each delivery have independent states, retry/deduplication, and clear missing-configuration states.
- Preserve member authentication, private credentials, saved-strategy boundaries, and source/date/adjustment disclosure.

## Acceptance

1. Selecting a new stock redraws the active pane; the other pane retains its selection. Single-pane mode is usable, and restoring dual mode retains comparison context.
2. Empty/error results clear obsolete charts. Late responses cannot overwrite a newer selection.
3. Each filter works independently and in conjunction with others; true/false/unknown are distinguishable, and ranking is not recomputed within a chosen sector.
4. Mobile layouts provide reachable list/filter/chart controls and touch targets without page overflow. Desktop layouts show list and charts together. Both chart modes work on both layouts.
5. All hierarchy levels are browsable. Shared child memberships do not double-count a stock within a parent. Unknown taxonomy remains explicitly labelled.
6. New dates and same-date corrections are distinguishable, served site data agrees with result identity, and failed/incomplete updates cannot masquerade as newer complete results.
7. Notification retries do not blindly duplicate an ambiguous send; one failed/missing channel does not prevent another ready channel or the website.
8. Actual external delivery, scheduling and remote availability are reported only after their respective verification. Credential/destination/provider gaps remain explicit.

## Verification approach

Use BDD scenarios above and targeted automated tests. TDD applies to deterministic indicators, filters, publication and delivery state transitions. Visual layout changes use runtime browser inspection in addition to structural tests. Full Python/frontend/Django/migration/build checks are required before accepting the increment. Generated data, login credentials, tokens and receipts remain ignored local artifacts.
