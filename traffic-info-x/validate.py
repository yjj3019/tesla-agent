#!/usr/bin/env python3
"""스킬 구조 검증 (외부 경로 의존 없음). 사용: python3 validate.py"""
import re
import sys
from pathlib import Path

D = Path(__file__).parent
TOOLS = ("weather_get_forecast", "place_search", "highway_plan_route",
         "highway_get_congestion", "highway_get_events", "highway_get_local_traffic",
         "highway_compare_routes", "highway_get_traffic_summary",
         "highway_get_travel_forecast", "highway_get_congestion_history", "highway_get_road_speeds",
         "highway_search_rest_areas", "highway_get_rest_area_overview", "highway_list_official_rest_areas",
         "ev_find_tesla_superchargers", "ev_find_chargers_nearby", "ev_get_regional_rapid_chargers",
         "ev_get_station_status", "ev_get_availability_pattern", "ev_get_charging_prices",
         "place_get_info", "highway_get_vms_messages", "highway_get_entry_control",
         "highway_get_ex_alerts", "highway_find_speed_cameras", "system_get_data_status")

# 2026-12-24 서버 개편으로 사라진 도구·필드. 문서에 남아 있으면 Grok이 없는 도구를 부르거나 값을 못 찾는다
GONE = ("ev_get_data_coverage", "highway_get_rest_area_details", "system_get_source_status", "dataStatus", "stdTime",
        "conzoneName", "routeName", "totalDuration", "totalDistance", "tollFare", "destinationArrivalSoc", "speedCameras",
        "liveTrafficCoveragePct", "weather_label", "distFromRouteKm", "oppositeSuspect")


def run() -> list:
    errs = []
    for doc in ("SKILL.md", "references/ev-planer.md", "references/engine.md", "references/details.md", "references/examples.md",
                "references/congestion-list.md"):
        text = (D / doc).read_text(encoding="utf-8")
        errs += [f"{doc}에 없어진 이름: {x}" for x in GONE if x in text]
    md = (D / "SKILL.md").read_text(encoding="utf-8").replace("\r\n", "\n")
    m = re.match(r"---\n(.*?)\n---\n", md, re.S)
    if not m:
        return ["SKILL.md frontmatter 없음"]
    fm = dict(re.findall(r"^(\w+):\s*(.+)$", m.group(1), re.M))
    if fm.get("name", "").strip('"') != "traffic-info-x":
        errs.append("name != traffic-info-x")
    if len(fm.get("description", "")) < 20:
        errs.append("description 누락/짧음")
    if "ev planer" not in fm.get("description", ""):
        errs.append("description에 ev planer 수집 언급 없음")
    if len(fm.get("description", "")) > 1024:
        errs.append("description 1024자 초과")
    for ref in ("references/details.md", "references/sources.md", "references/ev-planer.md", "references/engine.md",
                "references/grok-integration.md", "references/examples.md", "references/congestion-list.md"):
        if not (D / ref).exists():
            errs.append(f"파일 없음: {ref}")
        if ref not in md:
            errs.append(f"SKILL.md가 {ref}를 참조하지 않음")
    if "2-4a" not in md or "## 조회 방법" not in (D / "references/sources.md").read_text(encoding="utf-8"):
        errs.append("공개 사이트·X 폴백 절차(SKILL.md 2-4a, sources.md 조회 방법) 없음")
    if "2-4b" not in md or "/brief" not in md:
        errs.append("공개 요약 주소 폴백(SKILL.md 2-4b, /brief) 없음")
    if "```example-screen" not in md or any(x not in md for x in ("signJams", "tmapJams", "onRoute")):
        errs.append("화면 형식(SKILL.md 3-F)이나 tmapJams·signJams·onRoute 규칙(2-5a, 2-5b) 없음")
    if "```length" not in md or "### 3-G" not in md:
        errs.append("짧은 답(SKILL.md 1절 length 블록, 3-G) 없음")
    if "```worksheet" not in md:
        errs.append("SKILL.md에 작업표(worksheet) 블록 없음")
    for tool in TOOLS:
        if tool not in md:
            errs.append(f"SKILL.md 수집 절차에 도구 없음: {tool}")
        if tool not in (D / "references/ev-planer.md").read_text(encoding="utf-8"):
            errs.append(f"ev-planer.md에 도구 없음: {tool}")
    try:
        import triggers
        if [m for m, _ in triggers.RULES] != ["route", "nearby", "alt", "auto"]:
            errs.append("triggers 블록 모드 순서는 route, nearby, alt, auto")
        import check_response
        if not check_response.FORBIDDEN:
            errs.append("forbidden 블록 비어 있음")
        import engine
        for k in ("LONG_MIN", "MIN_SAVE_MIN", "MIN_SAVE_RATIO", "FALLBACK_WEATHER", "FALLBACK_ETA",
                  "FALLBACK_SEG", "NEARBY_S3", "NO_CAUSE", "CORE_NONE", "NO_SOURCE", "HEAD_NONE", "ALT_NONE", "ALT_UNKNOWN"):
            if getattr(engine, k) != getattr(check_response, k):
                errs.append(f"engine.py와 check_response.py의 {k} 값이 다름")
        if not engine.JAM_UNKNOWN.startswith(check_response.JAM_UNKNOWN):
            errs.append("engine.py와 check_response.py의 정체 미확인 문장이 다름")
        if engine.CAUSE_UNKNOWN != check_response.CAUSE_NONE2:
            errs.append("engine.py와 check_response.py의 원인 미확인 문장이 다름")
    except (ValueError, ImportError) as e:
        errs.append(str(e))
    for f in ("evals/dataset.jsonl", "evals/triggers.json", "evals/responses.jsonl"):
        if not (D / f).exists():
            errs.append(f"파일 없음: {f}")
    return errs


if __name__ == "__main__":
    sys.path.insert(0, str(D))
    e = run()
    print("OK" if not e else "\n".join("FAIL: " + x for x in e))
    sys.exit(1 if e else 0)
