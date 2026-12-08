#!/usr/bin/env python3
"""스킬 구조 검증 (외부 경로 의존 없음). 사용: python3 validate.py"""
import re
import sys
from pathlib import Path

D = Path(__file__).parent


def run() -> list:
    errs = []
    md = (D / "SKILL.md").read_text(encoding="utf-8")
    m = re.match(r"---\n(.*?)\n---\n", md, re.S)
    if not m:
        return ["SKILL.md frontmatter 없음"]
    fm = dict(re.findall(r"^(\w+):\s*(.+)$", m.group(1), re.M))
    if fm.get("name", "").strip('"') != "traffic-info-x":
        errs.append("name != traffic-info-x")
    if len(fm.get("description", "")) < 20:
        errs.append("description 누락/짧음")
    for ref in ("references/details.md", "references/sources.md", "references/ev-planer.md"):
        if not (D / ref).exists():
            errs.append(f"파일 없음: {ref}")
        if ref not in md:
            errs.append(f"SKILL.md가 {ref}를 참조하지 않음")
    for tool in ("weather_get_forecast", "place_search", "highway_plan_route",
                 "highway_get_congestion", "highway_get_events", "highway_get_local_traffic"):
        if tool not in (D / "references/ev-planer.md").read_text(encoding="utf-8"):
            errs.append(f"ev-planer.md에 도구 없음: {tool}")
    for f in ("triggers.py", "evals/dataset.jsonl", "evals/triggers.json",
              "evals/responses.jsonl"):
        if not (D / f).exists():
            errs.append(f"파일 없음: {f}")
    return errs


if __name__ == "__main__":
    e = run()
    print("OK" if not e else "\n".join("FAIL: " + x for x in e))
    sys.exit(1 if e else 0)
