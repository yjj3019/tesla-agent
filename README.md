# tesla-agent

**English** | [한국어](README.ko.md)

Prompts and skills for **Tesla in-car Grok**. Grok only; other agents (Claude, ChatGPT, …) are not supported.

| Path | What |
|------|------|
| [`traffic-info-x/`](traffic-info-x/) | Traffic-briefing skill (Korean). Collects weather, route, congestion, incidents and the charging plan from the `ev planer` connector and answers with short spoken sentences in the car (ETA first on long trips) and with an at-a-glance table format in the Grok app. The decision rules are also implemented in `engine.py`. |
| [`tesla-agent/`](tesla-agent/) | System prompt (`AGENT.md`) that routes traffic requests to the skill. |

## Install

```bash
git clone https://github.com/yjj3019/tesla-agent.git
cd tesla-agent/traffic-info-x
./install.sh
```

Restart Grok afterwards. Other methods (ask Grok to install from the GitHub URL, manual copy) and uninstall: [`traffic-info-x/README.md`](traffic-info-x/README.md#installation). Whether Grok offers a marketplace-style install is not verified.

## Use

| Say | Mode |
|-----|------|
| **경로 교통정보 요약** | route (recommended) |
| **교통정보 요약** | route if a destination is set, otherwise nearby |
| **주변 교통정보** | nearby (5 km) |
| **다른 길 없어?**, **더 빠른 길 있어?** | alt (compares routes, answers in 2 sentences) |

Spacing and particle variants such as `교통정보를 요약해줘` also work; `교통정보` alone does not. Details, output format and fallbacks: [`traffic-info-x/README.md`](traffic-info-x/README.md).

## Verify

```bash
cd traffic-info-x && python3 eval_pipeline.py
```

## Status
Automated checks cover structure, triggers, response format and decision-engine scenarios (fields taken from the connector server source). In-vehicle testing has not been done yet. The `ev planer` response format changed on 2026-12-24; weather, route planning, congestion, events, route comparison and local traffic were checked with real calls. The highway congestion feed was frozen at the time, so its healthy state was checked only with the last values before it froze. Official documentation does not confirm how in-car Grok uses custom connectors or skills; [`references/grok-integration.md`](traffic-info-x/references/grok-integration.md) separates what is confirmed from what is not.

## License
[MIT](LICENSE)
