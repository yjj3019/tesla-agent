#!/usr/bin/env python3
"""engine.py 검사: evals/fixtures/*.json 시나리오와 보조 함수. 실패 목록을 돌려준다.
시나리오는 ev planer(highway_ev_mcp) 실제 응답 필드 이름으로 만든 입력과 기대 결과다."""
import json
import re
import sys
from pathlib import Path

import check_response
import engine
import triggers

D = Path(__file__).parent / "evals" / "fixtures"


def _unit():
    errs = []
    cases = [
        (engine.spoken("신탄진IC-남청주IC"), "신탄진 나들목 남청주 나들목"),
        (engine.spoken("천안삼거리휴게소(부산방향)"), "천안삼거리휴게소"),
        (engine.road_key("경부고속도로"), engine.road_key("경부선")),
        (engine.josa("경부선"), "은"),
        (engine.josa("올림픽대로"), "는"),
        (engine.josa_ro("경로"), "로"),
        (engine.josa_ro("서울역"), "으로"),
        (engine.fmt_dur(125), "2시간 5분"),
        (engine.fmt_clock(engine.parse_time("2026-12-12T00:05:00+09:00")[0]), "오전 12시 5분"),
        (engine.parse_time("2026121214")[1], 60),
        (engine.delay_for(1, 0, 0), 8),
        (engine.delay_for(0, 0, 1), 3),
        # 같은 도로는 모아서 두 번째부터 도로명을 뺀다(순서는 도로별 첫 등장 순)
        (engine.spoken_items([{"key": "경부", "road": "경부선", "loc": "A 부근"},
                              {"key": "중부", "road": "중부선", "loc": "B 부근"},
                              {"key": "경부", "road": "경부선", "loc": "C 부근"}]),
         ["경부선 A 부근", "C 부근", "중부선 B 부근"]),
    ]
    # 기준점이 드물면 이웃한 두 기준점 사이에서 어림하고, 경로에서 멀면 모른다고 한다
    plan = {"cameras": {"items": [{"road": "A선", "km": 10, "lat": 37.0, "lng": 127.0},
                                  {"road": "A선", "km": 50, "lat": 36.6, "lng": 127.0}]}}
    cases += [(engine.along_km(plan, 36.8, 127.0), 30), (engine.along_km(plan, 36.8, 127.6), None)]
    # 전광판 문구: 정해진 꼴의 정체만 읽고, 다른 노선 안내와 단속 문구를 구별한다
    cases += [(engine.VMS_JAM.findall("동수원-북수원 정체 양지-용인 정체"), [("동수원", "북수원", "", ""), ("양지", "용인", "", "")]),
              (engine.VMS_JAM.findall("칠원분기점→창원1터널 4km정체 추돌조심"), [("칠원분기점", "창원1터널", "4", "")]),
              (engine.VMS_JAM.findall("정체시 크루즈기능 맹신말고"), []),
              (engine.VMS_ROAD.match("중부내륙선(창원) 여주분기점 정체").groups(), ("중부내륙선", "창원")),
              (engine.road_key("중부내륙지선") == engine.road_key("중부내륙선"), False)]
    # 고장차·낙하물은 사고라고 하지 않고, 실제 사고를 먼저 쓴다
    now = engine.parse_time("2026-12-24T17:00:00+09:00")[0]
    evs = [{"type": t, "road": "경부선"} for t in ("고장차량", "낙하물", "행사", "사고", "공사")]
    kinds = [e["kind"] for e in engine.event_items(evs, now, {engine.road_key("경부선"): "경부선"}, None)]
    cases += [(kinds, ["사고", "공사", "고장차", "낙하물"])]
    # 전광판 지명은 구간의 통과 지명과 맞을 때만: 서울요금소는 서울산이 아니다
    south = ("영천", "서울산", "양산", "구서")
    cases += [(engine._spot("서울 요금소", south), None), (engine._spot("양산쉼터", south), 2), (engine._spot("천안 휴게소", south), None)]
    # 제설은 type이 공사로 와도 공사가 아니고, 기타로 온 눈길을 빠뜨리지 않는다
    kind = lambda t, text: engine.event_kind({"type": t, "text": text})
    cases += [(kind("공사", "(차로교대) 제설 작업중"), "제설"), (kind("공사", "(차로교대)예비살포 작업중"), "제설"), (kind("공사", "(1차로) 포장 공사"), "공사"),
              (kind("기타", '"눈길"주의'), "눈길"), (kind("기타", '"도로살얼음" 주의'), "살얼음"), (kind("행사", "마라톤"), None)]
    # 이어진 구간만 합치고, 떨어진 구간은 따로 둔다
    snow = lambda *pts: [h["loc"] for h in engine.hazard_items(engine.event_items(
        [{"type": "기타", "road": "서해안선", "text": "눈길 주의", "point": p} for p in pts], now, {engine.road_key("서해안선"): "서해안선"}, None))]
    cases += [(snow("일로부근(4K)-영광(58K)", "영광(60K)-군산(146K)"), ["일로에서 군산 구간"]), (snow("송악(273K)-홍성(224K)", "홍성(224K)-군산(146K)"), ["송악에서 군산 구간"]),
              (len(snow("일로(4K)-영광(58K)", "홍성(224K)-송악(273K)")), 2)]
    # 지나는지 모르는 노선: 고속도로가 바뀌는 사이와 양 끝만 보고, 같은 고속도로가 이어지는 자리와 먼 곳은 뺀다
    gp = {"cameras": {"items": [{"road": r, "km": k, "lat": 37 - k / 100, "lng": 127.0} for r, k in (("A선", 30), ("A선", 60), ("B선", 100), ("시내로", 3), ("시내로", 130))]}}
    zone = lambda k, lng=127.0: (engine.gap_zone(gp, {"A": "A선", "B": "B선"}, 37 - k / 100, lng) or [None])[0]
    cases += [(zone(5), "출발지 부근"), (zone(128), "도착지 부근"), (zone(100, 127.02), "도착지 부근"), (zone(62), "A선에서 B선으로 갈아타는 곳 부근"),
              (zone(5, 127.3), "경로 부근"), (engine.gap_zone(gp, {"A": "A선", "B": "B선"}, None, None), ("경로 부근", None)), (engine.gap_zone({"cameras": {"items": [{"road": "A선", "km": k, "lat": 37 - k / 100, "lng": 127.0} for k in (10, 40, 70)]}}, {"A": "A선"}, 36.6, 127.0), None),
              (engine.gap_zone({"cameras": {"items": [{"road": "A선", "km": k, "lat": 37 - k / 100, "lng": 127.0} for k in (10, 40, 70)]}}, {"A": "A선"}, 36.6, 127.3), None)]
    # 막대는 늘 열 칸이고, 정체가 1% 이상이면 보인다
    bar = lambda good, bad, cover: engine.traffic_bar({"route": {"smoothPct": good, "congestedPct": bad}, "trafficCoveragePct": cover})
    cases += [(bar(83, 0, 83.2).split()[0], "🟩" * 8 + "⬜" * 2), (bar(97, 2, 100).split()[0], "🟥" + "🟩" * 9), (bar(None, None, 0), None)]
    # 화면은 글로 묻거나 화면을 달라고 할 때만. 차 안이거나 모르면 음성
    out = triggers.choose_output
    cases += [(out("경로 교통정보 요약해줘"), "voice"), (out("경로 교통정보 요약해줘", "typed"), "screen"), (out("화면으로 경로 교통정보 요약해줘"), "screen"),
              (out("표로 경로 교통정보 요약해줘", "voice"), "voice"), (out("경로 교통정보 음성으로 요약해줘", "typed"), "voice"),
              (out("A역에서 B역까지 교통정보 요약해줘"), "voice"), (out("A역에서 B역까지 교통정보 요약해줘", None, "screen"), "screen"),
              (out("A역에서 B역까지 교통정보 요약해줘", "typed", "voice"), "voice"), (out("화면으로 다시 보여줘", "typed", "voice"), "screen"),
              (out("경로 교통정보 보여줘"), "voice")]
    hz = lambda *ks: [{"key": "a", "road": "A선", "kind": k, "loc": p, "work": False} for k, p in ks]
    cases += [(engine.hazard_sentence(hz(("눈길", "가 부근"), ("눈길", "나 부근"), ("눈길", "다 부근"))), "눈길 주의 구간은 A선 가 부근, 나 부근 등 3곳입니다."),
              (engine.hazard_rest(hz(("살얼음", "가 부근"), ("눈길", "나 부근"), ("안개", "다 부근"), ("제설", "라 부근"))), "그 밖에 안개 주의 구간, 제설 작업 구간도 있습니다."),
              (engine.hazard_rest(hz(("눈길", "가 부근"))), None)]
    ac = [{"key": "a", "road": "A선", "kind": "사고", "loc": f"{p} 부근", "lane": ""} for p in "가나다라"]
    cases += [(engine.accident_sentence(ac), "경로에 A선 가 부근 사고, 나 부근 사고, 다 부근 사고 등 4건이 있습니다."), (bool(check_response.ACCIDENT.match(engine.accident_sentence(ac))), True)]
    for got, want in cases:
        if got != want:
            errs.append(f"unit: {got!r} != {want!r}")
    return errs


def _fixture(path):
    f = json.loads(path.read_text(encoding="utf-8"))
    exp, name = f["expect"], f["name"]
    out = engine.brief(f["bundle"])
    errs = [f"{name}: 규격 {e}" for e in check_response.check(out["text"], out["mode"])]
    dec = out["decisions"]
    if "format" in exp and out["format"] != exp["format"]:
        errs.append(f"{name}: format {out['format']} != {exp['format']}")
    if "text" in exp and out["text"] != exp["text"]:
        errs.append(f"{name}: text\n    got  {out['text']}\n    want {exp['text']}")
    for s in exp.get("contains", []):
        if s not in out["text"]:
            errs.append(f"{name}: '{s}' 없음")
    for s in exp.get("absent", []):
        if s in out["text"]:
            errs.append(f"{name}: '{s}'가 들어감")
    screen = out.get("screen") or ""
    if out["mode"] == "route" and dec.get("N") is not None:
        errs += [f"{name}: 화면 {e}" for e in check_response.check_screen(screen, dec)]
    errs += [f"{name}: 화면에 '{s}' 없음" for s in exp.get("screenContains", []) if s not in screen]
    errs += [f"{name}: 화면에 '{s}'가 들어감" for s in exp.get("screenAbsent", []) if s in screen]
    for k in ("jam", "slow", "work", "vmsJam", "hazard", "unsure"):
        if k in exp and dec.get(k) != exp[k]:
            errs.append(f"{name}: {k} {dec.get(k)} != {exp[k]}")
    if "fallbackNeeded" in exp and sorted(out["fallbackNeeded"]) != sorted(exp["fallbackNeeded"]):
        errs.append(f"{name}: fallbackNeeded {out['fallbackNeeded']} != {exp['fallbackNeeded']}")
    if "proposal" in exp and bool(out["proposal"]) != exp["proposal"]:
        errs.append(f"{name}: proposal {bool(out['proposal'])} != {exp['proposal']} ({dec.get('alternative')})")
    p = out["proposal"]
    if p:
        if "altName" in exp and p["name"] != exp["altName"]:
            errs.append(f"{name}: 대안 {p['name']} != {exp['altName']}")
        if "saveMin" in exp and p["saveMin"] != exp["saveMin"]:
            errs.append(f"{name}: 단축 {p['saveMin']} != {exp['saveMin']}")
        errs += [f"{name}: 근거 {e}" for e in check_response.check_evidence(out["evidence"], out["sentences"][-1])]
    if "nextCalls" in exp and [c["tool"] for c in out.get("nextCalls", [])] != exp["nextCalls"]:
        errs.append(f"{name}: nextCalls {[c['tool'] for c in out.get('nextCalls', [])]} != {exp['nextCalls']}")
    if "battery" in exp:
        has = any(check_response.BATTERY.match(s) for s in out["sentences"])
        if has != exp["battery"]:
            errs.append(f"{name}: 배터리 경고 {has} != {exp['battery']}")
    if out["format"] == "long" and dec["readSecs"] > exp.get("maxSecs", engine.BUDGET_SEC["long"]):
        errs.append(f"{name}: 낭독 {dec['readSecs']}초 > 예산 {engine.BUDGET_SEC['long']}초")
    if out["mode"] == "route":          # 차에서는 음성이 전부다. 화면에 있는 안전 정보는 음성에도 있어야 한다
        kinds = set(re.findall(r"^\| (?:⚠️|❄️) (\S+) \|", screen, re.M))
        errs += [f"{name}: 음성에 {k} 없음" for k in kinds if k not in out["text"]]
        if dec.get("unsure") and "확인이 필요합니다" not in out["text"]:
            errs.append(f"{name}: 음성에 확인 필요 없음")
        if dec.get("accident") and "경로에 " not in out["text"]:
            errs.append(f"{name}: 음성에 사고 없음")
    if engine.brief(f["bundle"]) != out:
        errs.append(f"{name}: 같은 입력에 다른 결과")
    return errs


SCREEN_EXAMPLE = re.compile(r"```example-screen (\S+)\n(.*?)\n```", re.S)
EXAMPLE = re.compile(r"```example (\S+)\n(.*?)\n```", re.S)
FORMAT_KO = {"3-A": "short", "3-B": "long", "3-C": "alt"}
SHEET_KEY = {"N": "N", "지연": "delay", "M": "M", "정체": "jam", "서행": "slow", "공사": "work",
             "사고": "accident", "안전": "hazard", "확인": "unsure", "기준": "baseMin"}


def _examples():
    """SKILL.md 3-E와 references/examples.md의 예시가 엔진 결과와 같은지 본다(예시가 규칙과 어긋나지 않게)."""
    errs, seen = [], 0
    root = D.parent.parent
    for doc in ("SKILL.md", "references/examples.md"):
        text = (root / doc).read_text(encoding="utf-8")
        for name, body in EXAMPLE.findall(text):
            seen += 1
            tag = f"{doc} 예시 {name}"
            fx = D / f"{name}.json"
            if not fx.exists():
                errs.append(f"{tag}: 시나리오 파일 없음")
                continue
            out = engine.brief(json.loads(fx.read_text(encoding="utf-8"))["bundle"])
            lines = dict(x.split(": ", 1) for x in body.splitlines() if ": " in x)
            if lines.get("말") != out["text"]:
                errs.append(f"{tag}: 말\n    doc    {lines.get('말')}\n    engine {out['text']}")
            for kv in lines.get("작업표", "").split():
                k, v = kv.split("=", 1)
                if k == "형식":
                    got, want = out["format"], FORMAT_KO.get(v)
                elif k == "단축":
                    got, want = (out["proposal"] or {}).get("saveMin"), None if v == "없음" else int(v)
                elif k in SHEET_KEY:
                    got, want = out["decisions"].get(SHEET_KEY[k]), None if v == "없음" else int(v)
                else:
                    errs.append(f"{tag}: 모르는 작업표 칸 {k}")
                    continue
                if got != want:
                    errs.append(f"{tag}: 작업표 {k}={v}, 엔진 {got}")
        for name, body in SCREEN_EXAMPLE.findall(text):
            if engine.brief(json.loads((D / f"{name}.json").read_text(encoding="utf-8"))["bundle"])["screen"] != body:
                errs.append(f"{doc} 화면 예시 {name}: 엔진 결과와 다름")
    if seen < 5:
        errs.append(f"예시 블록이 {seen}개뿐(5개 이상 필요)")
    return errs


def _tables():
    """references/vms-fallback.md의 지명표·분기점표·구간표 예가 엔진과 같은지 본다(Grok은 문서를, 엔진은 코드를 읽는다)."""
    md = (D.parent.parent / "references" / "vms-fallback.md").read_text(encoding="utf-8")
    block = lambda tag: re.search(rf"```{tag}[^\n]*\n(.*?)\n```", md, re.S).group(1)
    places = {k: tuple(v.split()) for k, v in re.findall(r"^(\S+?)\([^)]*\): (.+)$", block("places"), re.M)}
    junctions = {(a, b): n for a, b, n in re.findall(r"([가-힣\d]+)-([가-힣\d]+) ([가-힣]+)", block("junctions"))}
    errs = [] if places == engine.ROAD_ORDER else ["vms-fallback.md places 표가 engine.ROAD_ORDER와 다름"]
    errs += [] if junctions == engine.JUNCTIONS else ["vms-fallback.md junctions 표가 engine.JUNCTIONS와 다름"]
    errs += [f"분기점 {n}이 {k} 지명표에 없음" for (a, b), n in engine.JUNCTIONS.items() for k in (a, b)
             if k in engine.ROAD_ORDER and n not in engine.ROAD_ORDER[k]]
    name = re.search(r"```segments (\S+)", md).group(1)
    b = json.loads((D / f"{name}.json").read_text(encoding="utf-8"))["bundle"]
    roads, _ = engine.route_roads(b)
    want = [f"{s['key']} {s['places'][0]}→{s['places'][-1]} {s['dir']}: {' '.join(s['places'])}"
            for s in engine.route_segments(b["plan"], roads, engine.route_dirs(b))]
    if [x for x in block("segments").splitlines() if not x.endswith("안 씀")] != want:
        errs.append("vms-fallback.md segments 예가 엔진 구간과 다름")
    return errs


def run():
    errs = _unit() + _examples() + _tables()
    files = sorted(D.glob("*.json"))
    for p in files:
        try:
            errs += _fixture(p)
        except Exception as e:  # 시나리오 하나의 예외가 전체 평가를 멈추지 않게 실패로 기록
            errs.append(f"{p.stem}: 예외 {type(e).__name__}: {e}")
    return errs, len(files)


if __name__ == "__main__":
    errs, n = run()
    for e in errs:
        print("FAIL", e)
    print(f"시나리오 {n}개, 실패 {len(errs)}")
    sys.exit(1 if errs else 0)
