# Traffic Info X

Voice traffic-summary skill for Tesla in-car Grok. Speaks exactly three sentences: weather, congested segments, ETA. Korean version: [README.ko.md](README.ko.md).

- Trigger phrases: `경로 교통정보 요약` (route), `교통정보 요약` (route if a route exists, else nearby), `주변 교통정보` (nearby). Other phrases do not trigger. Source of truth: `SKILL.md`; implementation: `triggers.py`.
- Output format, fallbacks, forbidden phrases: see `SKILL.md`. X/site data must be ≤30 minutes old.
- If the `ev planer` connector is connected, weather/ETA/congestion/incident data is requested through it first (`references/ev-planer.md`); otherwise falls back to public sources.
- Data sources and region mapping: `references/sources.md` (X handles are marked unverified).
- Install: `./install.sh` (copies `SKILL.md` and `references/` only). Verify: `python3 eval_pipeline.py`.
- Status: automated checks cover structure, triggers, and response format. In-vehicle testing is not yet recorded (`TEST_LOG.md`).
