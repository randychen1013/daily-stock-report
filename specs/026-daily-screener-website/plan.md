# Implementation plan

Extend the existing Django application and Python daily pipeline. Keep the screener model/rendering, technical calculations, sector hierarchy, acquisition, website publication and notification adapters separate.

- Enrich the daily SQLite bundle with nullable indicators, exact flags, hierarchy paths and real-OHLC provenance. Preserve old bundles where supported; never calculate high/volume signals from synthetic fallback data.
- Use responsive templates and browser modules with separate active pane state, one/two-pane rendering, independently controlled filters and a dedicated statistics route.
- Introduce versioned incremental acquisition and publication to a stable current bundle. Use content-aware identities to invalidate same-date corrections.
- Reuse secure Gmail delivery; add independent LINE/Notion adapters. Private configuration supplies tokens and destinations; absence is a blocked channel, not success.
- Test acquisition and notification failures with injected transports. Verify local current data and site behavior before enabling recurring operation.
- Prefer existing local tooling and connected Gmail. Hosting/scheduling cannot be claimed complete merely because code or a sample scheduler file exists. Existing Sites hosting supports static/Worker artifacts rather than this Django process; deployment must preserve the authenticated backend.

Resource assessment: at phase start, ordinary usage allowed; short window 14% used, weekly 36% used. Exact token remainder is unavailable. Delegate three bounded workstreams and reserve root capacity for integration, visual QA, source review, tests, Git and recoverable status. Reassess before real acquisition and external delivery.
