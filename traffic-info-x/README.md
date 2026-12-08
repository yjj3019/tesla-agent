# Traffic Info X

Voice traffic-summary skill for Tesla in-car Grok. Speaks exactly three sentences: weather, congested segments, ETA. Korean version: [README.ko.md](README.ko.md).

- Trigger phrases: `경로 교통정보 요약` (route), `교통정보 요약` (route if a route exists, else nearby), `주변 교통정보` (nearby). Other phrases do not trigger. Source of truth: `SKILL.md`; implementation: `triggers.py`.
- Spacing/particle variants are recognized; negations (`…말고`, `…하지 마`) are excluded. Rules live in the `triggers` block of `SKILL.md`, which `triggers.py` reads.
- Procedure: decide mode → one parallel fetch (8 s budget, no interim speech) → write 3 sentences → self-check → speak once.
- Output format, fallbacks, forbidden phrases: see `SKILL.md`. X/site data must be ≤30 minutes old.
- The `ev planer` connector is the primary data source: on invocation, weather/route/ETA/congestion/incident data is fetched through it (`references/ev-planer.md`); otherwise falls back to public sources. Current and destination coordinates are sent to the connector provider; check notice/consent requirements before deployment.
- Data sources and region mapping: `references/sources.md` (X handles are marked unverified).
- Install: `./install.sh` (copies `SKILL.md` and `references/` only). Verify: `python3 eval_pipeline.py`.
- Status: automated checks cover structure, triggers, and response format. In-vehicle testing is not yet recorded (`TEST_LOG.md`).
