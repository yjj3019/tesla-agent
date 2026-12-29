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
    # 고장차·낙하물은 사고라고 하지 않고, 실제 사고를 먼저 쓴다
    now = engine.parse_time("2026-12-24T17:00:00+09:00")[0]
    evs = [{"type": t, "road": "경부선"} for t in ("고장차량", "낙하물", "행사", "사고", "공사")]
    kinds = [e["kind"] for e in engine.event_items(evs, now, {engine.road_key("경부선"): "경부선"}, None)]
    cases += [(kinds, ["행사", "사고", "공사", "고장차", "낙하물"])]
    # 제설은 type이 공사로 와도 공사가 아니고, 기타로 온 눈길을 빠뜨리지 않는다
    kind = lambda t, text: engine.event_kind({"type": t, "text": text})
    cases += [(kind("공사", "(차로교대) 제설 작업중"), "제설"), (kind("공사", "(차로교대)예비살포 작업중"), "제설"), (kind("공사", "(1차로) 포장 공사"), "공사"),
              (kind("기타", '"눈길"주의'), "눈길"), (kind("기타", '"도로살얼음" 주의'), "살얼음"), (kind("행사", "마라톤"), "행사"),
              # 처음 보는 type도 빠지지 않는다. '터널내'는 문구와 맞지 않아 옮기지 않고, 정체·홍보와 휴게소 안내는 돌발이 아니다
              (kind("터널내보행자", "(갓길)보행자 처리중"), "보행자"), (kind("터널내화재", ""), "화재"), (kind("터널 내 고장차량", ""), "고장차"), (kind("역주행", ""), "역주행"),
              (kind("지반침하", "[지반침하][복구중]"), "지반침하"), (kind("WRONG_WAY", "x"), "돌발 상황"), (kind("강설", "주의"), "눈길"),
              (kind("기타", "(갓길)보행자 처리중"), "보행자"), (kind("기타돌발", "역주행 차량 처리중"), "역주행"), (kind("기타", "화물차 라운지 잠정 중단"), None),
              (kind(None, ""), None), (kind("차량증가/정체", "3km 정체"), None), (kind("이벤트/홍보", "안전띠"), None),
              # 통제는 문구에 공사가 있어도 통제이고, 막은 차로를 함께 말한다
              (kind("통제", "<통제>::가로::A::B::1차로::공사명: 상수도, 빗길"), "통제"),
              *((engine._lane({"type": "통제", "text": f"<통제>::가로::A::B::{x}::공사"}), w) for x, w in (("1차로", "1차로 "), ("양방향 1차로", "양방향 1차로 "), ("3,4차로", "3차로와 4차로 "), ("1,2,3차로", "3개 차로 "), ("전면", ""))),
              (engine.event_location({"text": "<통제>::가로::옥산교::옥산교차로::1차로::공사"}), "옥산교에서 옥산교차로 구간")]
    # 시설 안내의 결빙·침수·강풍은 도로 위험이 아니다(첫 줄은 12월 28일 실제 문구). 도로 이야기가 섞이거나 애매하면 위험으로 남긴다
    cases += [([kind("기타", x) for x in ("** (부산방향) 화장실 이용불가 (배관결빙)  **", "** (양방향)화장실 이용불가 **", "주유소 강풍으로 영업중단", "화장실 침수로 폐쇄", "수도관 결빙으로 단수")], [None] * 5),
              ([kind("기타", x) for x in ("노면 결빙주의", "결빙", "노면 결빙주의 / 화장실 이용불가 (배관결빙)", "배관 누수로 결빙", "휴게소 진입로 결빙으로 이용불가", "주유소 앞 결빙주의, 이용불가", "주차장 결빙")], ["살얼음"] * 7),
              ([kind("기타", x) for x in ("침수 / 화장실 이용불가", "휴게소 침수", '"노면습기"주의 / 화장실 이용불가')], ["침수", "침수", engine.WET]),
              ([kind(t, "화장실 이용불가") for t in ("눈길", "강풍", "고장차량")], ["눈길", "강풍", "고장차"])]
    # 이어진 구간만 합치고, 떨어진 구간은 따로 둔다
    snow = lambda *pts: [h["loc"] for h in engine.hazard_items(engine.event_items(
        [{"type": "기타", "road": "서해안선", "text": "눈길 주의", "point": p} for p in pts], now, {engine.road_key("서해안선"): "서해안선"}, None))]
    cases += [(snow("일로부근(4K)-영광(58K)", "영광(60K)-군산(146K)"), ["일로에서 군산 구간"]), (snow("송악(273K)-홍성(224K)", "홍성(224K)-군산(146K)"), ["송악에서 군산 구간"]),
              (len(snow("일로(4K)-영광(58K)", "홍성(224K)-송악(273K)")), 2)]
    # 지명 없이 km만 온 고장차는 가까운 휴게소로 말한다
    stops = engine.rest_stops({"stops": [{"name": "대", "km": 99}, {"name": "오수 휴게소", "km": 78.1}, {"name": "안성휴게소 E-pit", "km": 266}]})
    at = lambda km: engine.event_location({"text": "고장", "fromKm": km}, stops)
    cases += [(at(70), "오수휴게소 8킬로미터 전"), (at(99), "오수휴게소 21킬로미터 지난 곳"), (at(265.2), "안성휴게소 부근"), (at(150), "약 150킬로미터 앞 부근")]
    # 구간 이름이 없는 티맵 정체도 말한다. 이름이 반만 있으면 시작 자리와 길이로, 도로 이름이 없으면 '경로'로 말한다
    at17 = "2026-12-24T17:00:00+09:00"
    jam = lambda a, b, sec=None, road="경부고속도로": {"road": road, "section": sec, "level": "정체", "fromKm": a, "toKm": b, "lengthKm": b - a}
    tm = lambda *items, **kw: engine.tmap_jams({"tmapJams": {"observedAt": at17, "items": list(items)}, "trafficCoveragePct": 90,
                                                "stops": [{"name": "안성휴게소", "km": 266}], **kw}, now)
    locs = lambda t: [(x["road"], x["loc"], x["km"], x["named"]) for x in t["jams"]]
    cases += [(locs(tm(jam(260, 263), jam(264, 266, "안성IC → 오산IC"))), [("경부고속도로", "안성휴게소 6킬로미터 전", 5, False)]),
              (locs(tm(jam(260, 263, "안성IC → 오산IC"), jam(264, 266))), [("경부고속도로", "안성휴게소 6킬로미터 전", 5, False)]),
              (locs(tm(jam(0, 2))), [("경부고속도로", "출발지 부근", 2, False)]), (locs(tm(jam(100, 102, road=None))), [("경로", "약 100킬로미터 앞 부근", 2, False)]),
              ([(t["clear"], t["short"]) for t in (tm(), tm(jam(5, 5.6)), tm(jam(5, 9)), tm({"road": "경부고속도로", "level": "정체"}))],
               [(True, False), (True, True), (False, False), (False, False)])]
    # 전광판 정체가 1킬로미터 미만인 조각과만 겹치면 버리지 않는다. 둘 다 빠지면 아무 데서도 말하지 않게 된다
    sign = {"collectedAt": at17, "items": [{"road": "경부선", "direction": "서울", "section": "안성 → 오산", "fromKm": 4, "toKm": 10, "lengthKm": 6}]}
    cases += [([len(tm(jam(5, b), signJams=sign)["signs"]) for b in (5.6, 8)], [1, 0])]
    # 도로공사 목록도 같다. 어디인지 모르는 정체뿐이면 '없습니다'가 아니라 확인하지 못한 것이다
    clear = json.loads((D / "screen_all_clear.json").read_text(encoding="utf-8"))["bundle"]
    for res in [r for _, r in engine.congestion_sources(clear)]:
        road = next(iter(engine.route_roads(clear)[0].values()))
        res["items"] = (res.get("items") or []) + [{"road": road, "speedKmh": 10, "trafficAmount": 5}]
    got = engine.brief(clear)
    cases += [((engine.HEAD_NONE in got["text"], got["decisions"]["segmentsKnown"], "✅" in got["screen"]), (False, False, False))]
    # 서버는 시작 시각 순으로 준다. 줄여 말할 때 가까운 곳이 빠지지 않게 먼저 지나는 순서로 바꾼다. 사고는 고장차보다 앞이다
    ev = lambda t, p, km: {"type": t, "road": "경부선", "text": "처리중", "point": p, "onRoute": True, "fromKm": km}
    order = lambda *es: [e["loc"] for e in engine.event_items(es, now, {}, None)]
    cases += [(order(ev("사고", "다", 90), ev("고장차량", "가", 5), ev("사고", "나", 20)), ["나 부근", "다 부근", "가 부근"]),
              (order(ev("공사", "다", 90), ev("공사", "가", 5)), ["가 부근", "다 부근"]),
              ([h["loc"] for h in engine.hazard_items(engine.event_items([{**ev("눈길", "라(9K)-마(20K)", 30), "road": "호남선"}, ev("눈길", "나(50K)-다(80K)", 60),
                                                                          ev("눈길", "(5K)-나(49K)", 10)], now, {}, None))], ["진입 지점에서 다 구간", "라에서 마 구간"]),
              (engine.event_location({"point": "안성(361K)-(387K)"}), "안성에서 나가는 지점 구간"),
              (engine.weather_phrase({"tempC": -0.3, "sky": "맑음", "issuedAt": "x"}), "맑음 섭씨 0도")]
    # 눈길과 겹치는 제설은 한 줄이다. 눈길 밖의 제설은 눈길이라고 하지도, 빠뜨리지도 않는다(앞 작업과 이어져 있어도). 바로 이어진 짧은 작업은 묻는다
    haz = lambda *es: [(h["kind"], h["loc"], h["work"]) for h in engine.hazard_items(engine.event_items([{**ev("공사" if w else "눈길", p, km), "text": "예비살포 작업중" if w else "눈길 주의"} for w, p, km in es], now, {}, None))]
    cases += [(haz((1, "나(246K)-다(230K)", 70), (0, "가(314K)-터널(250K)", 2), (1, "가(313K)-나(247K)", 2)), [("눈길", "가에서 터널 구간", True), ("제설", "나에서 다 구간", False)]),
              (haz((0, "나(10K)-다(0K)", 20), (1, "가(11K)-나(10K)", 19)), [("눈길", "나에서 다 구간", True)]),
              (haz((0, "나(40K)-라(0K)", 12), (1, "가(50K)-라(0K)", 2)), [("눈길", "나에서 라 구간", True)]),
              (haz((0, "괴산IC(210K)-괴산(209K)", 1), (1, "괴산IC(210K)-연풍(195K)", 1)), [("눈길", "괴산 나들목 부근", True), ("제설", "괴산 나들목에서 연풍 구간", False)])]
    # 이정 없이 한 지점으로 온 눈길('서평택IC 부근')은 경로 위 km로 견준다. 그 지점을 지나는 긴 제설은 따로 적고, 짧은 작업과 같은 지점의 작업은 묻는다
    pt = lambda *es: [(h["kind"], h["loc"], h["work"]) for h in engine.hazard_items(engine.event_items(
        [{**ev("공사" if w else "눈길", p, a), "text": "제설 작업중" if w else "눈길 주의", "toKm": b} for w, p, a, b in es], now, {}, None))]
    snow_pt = (0, "서평택IC 부근", 54.6, 54.6)
    cases += [(pt(snow_pt, (1, "안산분기점(326K)-서평택(285K)", 13.5, 54.6), (1, "홍성(224K)-대천(198K)", 115.5, 141.5)),
               [("눈길", "서평택 나들목 부근", True), ("제설", "안산 분기점에서 서평택 구간", False), ("제설", "홍성에서 대천 구간", False)]),
              (pt(snow_pt, (1, "홍성(224K)-대천(198K)", 115.5, 141.5)), [("눈길", "서평택 나들목 부근", False), ("제설", "홍성에서 대천 구간", False)]),
              (pt(snow_pt, (1, "서평택IC 부근", 54.6, 54.6)), [("눈길", "서평택 나들목 부근", True)]),
              (pt(snow_pt, (1, "가(287K)-나(284K)", 52, 55)), [("눈길", "서평택 나들목 부근", True)]),
              (pt((0, "서평택(285K)-홍성(225K)", 54.6, 114.5), (1, "당진 부근", 88, 88)), [("눈길", "서평택에서 홍성 구간", True)]),
              (pt(snow_pt, (0, "서평택(285K)-홍성(225K)", 54.6, 114.5)), [("눈길", "서평택에서 홍성 구간", False)]),
              (pt((1, "안산(326K)-서평택(285K)", 13.5, 54.6), snow_pt, (1, "안성 부근", 30, 30)), [("눈길", "서평택 나들목 부근", True), ("제설", "안산에서 서평택 구간", False)]),
              (pt((0, "가 부근", None, None), (1, "나(100K)-다(60K)", 5, 45)), [("눈길", "가 부근", False), ("제설", "나에서 다 구간", False)]),
              (pt(snow_pt, (0, "서평택(285K)-홍성(225K)", 54.6, None)), [("눈길", "서평택 나들목 부근", False), ("눈길", "서평택에서 홍성 구간", False)])]
    # 끝을 모르는 눈길(endUnknown): 그 자리를 지나는 제설(짧은 것도)에 묻지 않고, 같은 곳에서 시작하는 구간이 있을 때만 그 구간으로 말한다
    op = lambda *es: [(h["kind"], h["loc"], h["work"], h["open"]) for h in engine.hazard_items(engine.event_items(
        [{**ev({0: "눈길", 1: "공사", 2: "눈길", 3: "결빙"}[w], p, a), "text": {1: "제설 작업중", 3: "노면 결빙주의"}.get(w, "눈길 주의"), "toKm": b, **({"endUnknown": True} if w > 1 else {})}
         for w, p, a, b in es], now, {}, None))]
    start, seen = (2, "서평택IC 부근", 54.6, 54.6), ("눈길", "서평택 나들목 부근", False, True)
    cases += [(op(start), [seen]),
              (op(start, (1, "서평택(285K)-홍성(225K)", 54.6, 114.5)), [seen, ("제설", "서평택에서 홍성 구간", False, False)]),
              (op((1, "서평택IC 부근", 54.6, 54.6), start), [seen, ("제설", "서평택 나들목 부근", False, False)]),
              (op(start, (0, "서평택(285K)-홍성(225K)", 54.6, 114.5)), [("눈길", "서평택에서 홍성 구간", False, False)]),
              (op(start, (0, "안산(326K)-당진(265K)", 13.5, 74)), [("눈길", "안산에서 당진 구간", False, False), seen]),
              (op(start, (0, "서평택IC 부근", 54.6, 54.6)), [seen]),
              (op(start, (2, "당진IC 부근", 74, 74)), [seen, ("눈길", "당진 나들목 부근", False, True)]),
              (op(start, (3, "당진IC 부근", 74, 74)), [("살얼음", "당진 나들목 부근", False, True), seen]),
              (op((2, "서평택(285K)-홍성(225K)", 54.6, 54.6)), [("눈길", "서평택 부근", False, True)]),
              (op((2, "서평택IC 부근", None, None), (0, "서평택IC(285K)-홍성(225K)", 54.6, 114.5)), [("눈길", "서평택 나들목에서 홍성 구간", False, False)])]
    # 끝을 모르는 제설(4): 눈길 구간에 묻지 않는다. 끝을 모르는 눈길과 함께 시작하면 그 줄에 붙고, 끝을 아는 제설과 함께 시작하면 그 구간으로 말한다
    ow = lambda *es: [(h["kind"], h["loc"], h["work"], h["open"]) for h in engine.hazard_items(engine.event_items(
        [{**ev("공사" if w in (1, 4) else "눈길", p, a), "text": "예비살포 작업중" if w in (1, 4) else "눈길 주의", "toKm": b, **({"endUnknown": True} if w in (2, 4) else {})}
         for w, p, a, b in es], now, {}, None))]
    work = (4, "서평택IC 부근", 54.6, 54.6)
    cases += [(ow(work), [("제설", "서평택 나들목 부근", False, True)]),
              (ow(work, (0, "안산(326K)-홍성(225K)", 13.5, 114.5)), [("눈길", "안산에서 홍성 구간", False, False), ("제설", "서평택 나들목 부근", False, True)]),
              (ow(work, (0, "서평택(285K)-홍성(225K)", 54.6, 114.5)), [("눈길", "서평택에서 홍성 구간", False, False), ("제설", "서평택 나들목 부근", False, True)]),
              (ow(work, start), [("눈길", "서평택 나들목 부근", True, True)]),
              (ow(work, (2, "당진IC 부근", 74, 74)), [("눈길", "당진 나들목 부근", False, True), ("제설", "서평택 나들목 부근", False, True)]),
              (ow(work, (1, "서평택(285K)-홍성(225K)", 54.6, 114.5)), [("제설", "서평택에서 홍성 구간", False, False)]),
              (ow(work, (1, "서평택(285K)-홍성(225K)", 54.6, 114.5), (0, "안산(326K)-홍성(225K)", 13.5, 114.5)), [("눈길", "안산에서 홍성 구간", True, False)]),
              (ow(work, (1, "안산(326K)-당진(265K)", 13.5, 74)), [("제설", "안산에서 당진 구간", False, False), ("제설", "서평택 나들목 부근", False, True)]),
              (ow(work, (4, "당진IC 부근", 74, 74)), [("제설", "서평택 나들목 부근", False, True), ("제설", "당진 나들목 부근", False, True)]),
              (ow(work, (1, "서평택IC 부근", 54.6, 54.6)), [("제설", "서평택 나들목 부근", False, True)]),
              (ow((1, "서평택IC 부근", 54.6, 54.6)), [("제설", "서평택 나들목 부근", False, False)])]
    # 젖은 구간의 절반 넘게 눈길인지는 끝을 모르는 눈길로 판단하지 않는다
    cases += [(len(engine.split_wet(engine.hazard_items(engine.event_items([{**ev("기타", "안성(361K)-판교IC(407K)", 146), "toKm": 192, "text": '"노면습기"주의'},
                                                                            {**ev("눈길", "안성 부근", 146), "toKm": 146, "endUnknown": True, "text": "눈길 주의"}], now, {}, None)), 0)[1]), 1)]
    oh = lambda *ks: [{"key": "a", "road": "A선", "kind": k, "loc": p and p + " 부근", "work": False, "open": True} for k, p in ks]
    cases += [(engine.open_sentence(oh(("살얼음", "가"), ("눈길", "나"))), "A선 가 부근부터 살얼음, 나 부근부터 눈길이고 어디까지인지는 확인되지 않았습니다."),
              (engine.open_sentence(oh(*[("눈길", x) for x in "가나다라"])), "A선 가 부근부터 눈길, 나 부근부터 눈길, 다 부근부터 눈길 등 4곳이고 어디까지인지는 확인되지 않았습니다."),
              (engine.open_sentence(oh(("눈길", ""))), "A선에 눈길이 있고 어디까지인지는 확인되지 않았습니다."), (engine.open_sentence([]), None),
              (all(check_response.OPEN.match(engine.open_sentence(oh(*x))) for x in ([("눈길", "")], [("눈길", "가")], [("눈길", c) for c in "가나다라"])), True)]
    owk = lambda rows: engine.open_sentence(rows, work=True)
    cases += [(owk(oh(("제설", "가"), ("눈길", "나"))), "A선 가 부근부터 제설 작업 구간이고 어디까지인지는 확인되지 않았습니다."), (engine.open_sentence(oh(("제설", "가"))), None),
              (owk(oh(*[("제설", x) for x in "가나다라"])), "A선 가 부근부터 제설 작업 구간, 나 부근부터 제설 작업 구간, 다 부근부터 제설 작업 구간 등 4곳이고 어디까지인지는 확인되지 않았습니다."),
              (owk(oh(("제설", ""))), "A선에 제설 작업 구간이 있고 어디까지인지는 확인되지 않았습니다."),
              (engine.open_sentence([{**oh(("살얼음", "가"))[0], "work": True}]), "A선 가 부근부터 살얼음과 제설 작업 구간이고 어디까지인지는 확인되지 않았습니다."),
              (all(check_response.OPEN_WORK.match(owk(oh(*x))) and not check_response.OPEN.match(owk(oh(*x))) for x in ([("제설", "")], [("제설", "가")], [("제설", c) for c in "가나다라"])), True),
              (bool(check_response.OPEN.match(engine.open_sentence([{**oh(("눈길", "가"))[0], "work": True}]))), True)]
    # 돌발 자료 부족 경고와 다른 경고를 가린다
    lack = lambda *x: engine.events_warning(*x)[0]
    cases += [([lack({"warnings": [w]}, {"checkedAt": "2026-12-27T17:00"}) for w in (
                  "도로공사 또는 국토부의 돌발을 다 받지 못했습니다. events 에 눈길·사고가 빠졌을 수 있으니 '없음'으로 말하지 마세요.",
                  "충전소 정보를 다 받지 못했습니다.", "눈길 구간이 있어 충전을 넉넉히 하세요.")], [True, False, False]),
              ((lack({}, {"dataWarning": "도로공사 문자를 온전히 받지 못하고 있어"}), lack(None, None), lack({"warnings": None}, {"error": "x"})), (True, False, False))]
    # 오래된 자료는 모자란 자료와 다르게 말한다
    OLD126 = "도로 이벤트 자료가 126분 전 것입니다. 지금 상황으로 말하지 마세요."
    note = lambda ws=(), w=None: engine.events_notice(*engine.events_warning({"warnings": list(ws)}, {"dataWarning": w} if w else {"checkedAt": "x"}))
    age = lambda n: engine.events_notice(False, True, n)[len("사고와 눈길 정보가 "):-len(" 자료라 지금과 다를 수 있습니다.")]
    miss = "도로공사 또는 국토부의 돌발을 다 받지 못했습니다."
    old2, both2 = "사고와 눈길 정보가 약 2시간 전 자료라 지금과 다를 수 있습니다.", "사고와 눈길 정보가 약 2시간 전 자료라 지금과 다르거나 빠진 것이 있을 수 있습니다."
    cases += [([note(w=OLD126), note([OLD126]), note([miss], OLD126), note([OLD126], "도로공사 문자를 온전히 받지 못하고 있어"), note([miss]), note(w="모르는 경고"), note()],
               [old2, old2, both2, both2, engine.LACK, engine.LACK, None]),
              ([note(["정체 구간 원천이 멈춰 96분 전 자료입니다."]), note(["출발 30분 전 자료로 만든 충전 계획입니다."])], [None, None]),
              (note(w="사고 자료 수집에 실패했습니다. 마지막 성공 2026-12-12T11:00."), engine.LACK), (note(w="돌발 자료가 2시간 10분 전 자료입니다."), old2),
              (note(w="오래된 자료입니다."), "사고와 눈길 정보가 오래된 자료라 지금과 다를 수 있습니다."),
              ([age(n) for n in (3, 24, 47, 55, 59, 60, 74, 75, 96, 126, 135)],
               ["약 10분 전", "약 20분 전", "약 50분 전", "약 1시간 전", "약 1시간 전", "약 1시간 전", "약 1시간 전", "약 1시간 30분 전", "약 1시간 30분 전", "약 2시간 전", "약 2시간 30분 전"]),
              (all(check_response.OLD.match(engine.events_notice(k, True, n)) for k in (False, True) for n in (None, *range(1, 400))), True)]
    # 공사의 차로
    wk = lambda *ls: [{"road": "A선", "key": "A", "loc": f"{c} 부근", "lane": l} for c, l in zip("가나다", ls)]
    cases += [(engine.work_items(wk("갓길 ", "1차로 ", "")), ["A선 가 부근 갓길", "나 부근 1차로", "다 부근"]), (engine.work_items(wk("갓길 "), False), ["A선 가 부근"]),
              ([engine.work_note(w) for w in wk("갓길 ", "1차로와 2차로 ", "")], ["갓길 작업 중", "1차로와 2차로 작업 중", "작업 중"])]
    for n, want in (("short_work_kept_for_proposal", "천안 나들목 부근 갓길입니다."), ("long_jam_accident_proposal", "칠곡물류 나들목 부근 갓길입니다.")):      # 도로공사 목록으로 말할 때
        b = json.loads((D / f"{n}.json").read_text(encoding="utf-8"))["bundle"]
        b["plan"]["events"] = [{**e, "text": "(갓길) 보수 작업중"} if e.get("type") == "공사" else e for e in b["plan"]["events"]]
        cases.append((want in engine.brief(b)["text"], True))
    # 위치 이름: 갈림목·휴게소·E-pit·'지나 4km'
    place = lambda p: engine.event_location({"point": p})
    cases += [([place(p) for p in ("마장휴게소 지나 4km", "경주 IC 휴게소 E-pit 부근", "안성휴게소 E-pit")], ["마장휴게소 4킬로미터 지난 곳", "경주 나들목 휴게소 부근", "안성 휴게소 부근"]),
              ([engine.loc_phrase(engine.jam_points(s)) for s in ("영동고속도로 갈림목 → 치악휴게소", "중앙고속도로 갈림목", "서해안고속도로 갈림목 → 영동고속도로 갈림목")],
               ["영동고속도로 갈림목에서 치악 휴게소 구간", "중앙고속도로 갈림목 부근", "서해안고속도로 갈림목에서 영동고속도로 갈림목 구간"])]
    # 젖은 노면은 3도 이하일 때만, 눈길·살얼음과 절반 넘게 겹치면 되풀이하지 않는다. 기온을 모르면 말하지 않는다
    wet = lambda t, *es: [(h["loc"]) for h in engine.split_wet(engine.hazard_items(engine.event_items(
        [{**ev("기타", p, km), "text": '"노면습기"주의' if w else "눈길 주의"} for w, p, km in es], now, {}, None)), t)[1]]
    one = (1, "안성(361K)-판교IC(407K)", 146)
    cases += [([wet(t, one) for t in (3, 3.1, -8, None)], [["안성에서 판교 나들목 구간"], [], ["안성에서 판교 나들목 구간"], []]),
              (wet(0, one, (0, "안성(361K)-오산(390K)", 146)), []), (wet(0, one, (0, "안성(361K)-오산(370K)", 146)), ["안성에서 판교 나들목 구간"]),
              (wet(0, (1, "가(10K)-나(20K)", 1), (1, "나(20K)-다(30K)", 11)), ["가에서 다 구간"]),
              (engine.road_temp({"weatherOrigin": {"tempC": 5, "observed": {"tempC": 2.4}}, "weatherDest": {"tempC": 6}}), 2.4),
              (engine.road_temp({"plan": {"weather": {"places": [{"tempC": 4}, {"tempC": -1.5}]}}}), -1.5), (engine.road_temp({}), None),
              (engine.wet_sentence([{"key": "a", "road": "A선", "loc": f"{x} 부근"} for x in "가나다"]), "노면이 젖어 얼 수 있는 구간은 A선 가 부근, 나 부근 등 3곳입니다."),
              (bool(check_response.WET.match(engine.WET_BRIEF)), True), (engine.event_kind({"type": "기타", "text": '"노면습기"주의'}), engine.WET),
              (len(engine.event_items([{"type": "기타", "road": "경부선", "text": '"노면습기"주의', "onRoute": False}], now, {}, None)), 0)]
    # 지나는지 모르는 것(onRoute null)이라도 방향이 반대로 적혀 있으면 반대 차로다
    null = lambda d: len(engine.event_items([{"type": "고장차량", "road": "경부선", "text": "고장", "direction": d, "onRoute": None, "atKm": 9}], now, {}, None, dirs={"경부": "기점"}, unsure=True))
    cases += [((null("서울방향"), null("부산방향"), null(None)), (0, 1, 1))]
    # 막대는 늘 열 칸이고, 정체가 1% 이상이면 보인다
    bar = lambda good, bad, cover: engine.traffic_bar({"route": {"smoothPct": good, "congestedPct": bad}, "trafficCoveragePct": cover})
    cases += [(bar(83, 0, 83.2).split()[0], "🟩" * 8 + "⬜" * 2), (bar(97, 2, 100).split()[0], "🟥" + "🟩" * 9), (bar(None, None, 0), None),
              (bar(50, 4, 54.9), "🟥🟩🟩🟩🟩⬜⬜⬜⬜⬜ 정체·서행 5% · 원활 50% · 정보 없음 45%")]
    # 화면은 글로 묻거나 화면을 달라고 할 때만. 차 안이거나 모르면 음성
    out = triggers.choose_output
    cases += [(out("경로 교통정보 요약해줘"), "voice"), (out("경로 교통정보 요약해줘", "typed"), "screen"), (out("화면으로 경로 교통정보 요약해줘"), "screen"),
              (out("표로 경로 교통정보 요약해줘", "voice"), "voice"), (out("경로 교통정보 음성으로 요약해줘", "typed"), "voice"),
              (out("A역에서 B역까지 교통정보 요약해줘"), "voice"), (out("A역에서 B역까지 교통정보 요약해줘", None, "screen"), "screen"),
              (out("A역에서 B역까지 교통정보 요약해줘", "typed", "voice"), "voice"), (out("화면으로 다시 보여줘", "typed", "voice"), "screen"),
              (out("경로 교통정보 보여줘"), "voice")]
    # "짧게": 소요와 안전만(3-G). 그만·하지 마는 짧은 답이 아니라 취소다
    core = triggers.is_core
    cases += [([core(x) for x in ("교통정보 짧게 요약해줘", "짧게 말해줘", "핵심만", "간단히 다시 말해줘", "길게 말고 짧게", "화면으로 짧게 보여줘")], [True] * 6),
              ([core(x) for x in ("경로 교통정보 요약해줘", "짧게 말고 자세히", "짧게 하지 마", "그만", "가장 짧게 걸리는 길로 교통정보 요약해줘")], [False] * 5),
              (triggers.classify("짧게 말해줘"), None),      # 브리핑이 없으면 혼자서는 발동하지 않는다
              (engine.brief({"mode": "route", "core": True, "now": at17})["text"], engine.NO_SOURCE)]
    # 길 종류: 사용자가 말했을 때만 priority를 넣는다(2-2). 노선 이름에 붙은 '고속도로로'는 고른 것이 아니다
    pick = triggers.choose_priority
    cases += [([pick(x) for x in ("고속도로로 B시청까지 교통정보 요약해줘", "B시청까지 고속도로 우선으로 교통정보 요약해줘", "고속도로 타고 B시청까지 교통정보 요약", "무료도로 말고 고속도로로 알려줘")], ["HIGHWAY"] * 4),
              ([pick(x) for x in ("무료도로로 B시청까지 교통정보 요약해줘", "무료 도로로 다시 알려줘", "통행료 없이 B시청까지 교통정보 요약해줘", "톨비 안 내고 B시청까지 교통정보", "고속도로 말고 무료도로로")], ["FREE"] * 5),
              ([pick(x) for x in ("서현역에서 세종시청까지 교통정보 요약해줘", "고속도로 교통정보 요약해줘", "경부고속도로로 B시청까지 교통정보 요약해줘", "고속도로로 가지 말고 B시청까지 교통정보 요약해줘", "짧게 말해줘", "통행료 얼마야")], [None] * 6),
              (triggers.classify("고속도로로 B시청까지 교통정보 요약해줘"), "route"), (triggers.classify("고속도로로 알려줘"), None)]
    hz = lambda *ks: [{"key": "a", "road": "A선", "kind": k, "loc": p, "work": False, "open": False} for k, p in ks]
    cases += [(engine.hazard_sentence(hz(("눈길", "가 부근"), ("눈길", "나 부근"), ("눈길", "다 부근"))), "눈길 주의 구간은 A선 가 부근, 나 부근, 다 부근입니다."),
              (engine.hazard_sentence(hz(*[("눈길", f"{x} 부근") for x in "가나다라"])), "눈길 주의 구간은 A선 가 부근, 나 부근, 다 부근 등 4곳입니다."),
              (engine.hazard_rest(hz(("살얼음", "가 부근"), ("눈길", "나 부근"), ("안개", "다 부근"), ("제설", "라 부근"))), "그 밖에 안개 주의 구간, 제설 작업 구간도 있습니다."),
              (engine.hazard_rest(hz(("눈길", "가 부근"))), None)]
    ac = [{"key": "a", "road": "A선", "kind": "사고", "loc": f"{p} 부근", "lane": ""} for p in "가나다라"]
    cases += [(engine.accident_sentence(ac), "경로에 A선 가 부근 사고, 나 부근 사고, 다 부근 사고 등 4건이 있습니다."), (bool(check_response.ACCIDENT.match(engine.accident_sentence(ac))), True)]
    for got, want in cases:
        if got != want:
            errs.append(f"unit: {got!r} != {want!r}")
    return errs


def _notice_errors(out):
    """자료 부족, 끝을 모르는 눈길, 싣지 않은 돌발은 보통 답과 짧은 답의 음성에 모두 있어야 한다."""
    dec, sents = out["decisions"], out["sentences"]
    if out["text"] == engine.NO_SOURCE or engine.NO_SOURCE in sents:
        return []
    omitted = [int(m.group(1)) for m in map(check_response.OMITTED.match, sents) if m]
    return [m for bad, m in (
        (out["text"].count("자료라 지금과") > 1 or (out["screen"] or "").count("자료라 지금과") > 1, "오래된 자료 문장을 두 번 말함"),
        (([s for s in sents if s == engine.LACK or check_response.OLD.match(s)] or [None]) != [dec["notice"]] or (dec["notice"] and sents[1] != dec["notice"]), "자료 부족·오래됨을 앞(두 번째 문장)에서 말하지 않음"),
        (any(check_response.OPEN.match(s) for s in sents) != (dec["open"] > dec["openWork"]), "끝을 모르는 눈길이 음성과 다름"),
        (any(check_response.OPEN_WORK.match(s) for s in sents) != bool(dec["openWork"]), "끝을 모르는 제설이 음성과 다름"),
        (omitted != [dec["omitted"]] * bool(dec["omitted"]), "싣지 않은 돌발 건수가 음성과 다름")) if bad]


def _core_errors(bundle, full):
    """짧은 답은 소요가 같고, 안전 정보를 하나도 잃지 않고, 뺀 것을 없다고 하지 않는다."""
    out = engine.brief({**bundle, "core": True})
    text, dec, screen = out["text"], out["decisions"], out["screen"] or ""
    errs = check_response.check_core(text) + (check_response.check_screen(screen, dec) if screen else [])
    if out["format"] != "core" or out["proposal"] or any(c["tool"] == "highway_compare_routes" for c in out["nextCalls"]):
        errs.append("형식이 core가 아니거나 대안을 찾음")
    if dec["M"] != full["decisions"]["M"]:
        errs.append(f"M {dec['M']} != {full['decisions']['M']}")
    if dec["hazard"] and not set(re.findall(r"^\| (?:⚠️|❄️) (\S+) \|", full["screen"] or "", re.M)) <= set(re.findall(r"눈길|살얼음|안개|강풍|빗길|침수|제설", text)):
        errs.append("안전 정보가 빠짐")
    for key, word in (("unsure", "확인이 필요합니다"), ("accident", "경로에 "), ("wet", "노면이 젖어")):
        if dec[key] and word not in text:
            errs.append(f"{key}이 빠짐")
    errs += _notice_errors(out)
    battery = [s for s in full["sentences"] if check_response.BATTERY.match(s)]
    if any(s not in out["sentences"] for s in battery):
        errs.append("배터리 경고가 빠짐")
    if engine.dest_wet({**bundle, "weatherDest": engine.arrival_forecast(bundle, engine.parse_time(bundle.get("now"))[0], dec["N"])}) and "도착 무렵" not in text:
        errs.append("도착지 비·눈이 빠짐")
    if dec["readSecs"] > full["decisions"]["readSecs"] + 3.5:
        errs.append(f"짧은 답이 더 김 ({dec['readSecs']}초 > {full['decisions']['readSecs']}초)")
    return errs


def _fixture(path):
    f = json.loads(path.read_text(encoding="utf-8"))
    exp, name = f["expect"], f["name"]
    out = engine.brief(f["bundle"])
    errs = [f"{name}: 규격 {e}" for e in (check_response.check_core(out["text"]) if out["format"] == "core" else check_response.check(out["text"], out["mode"]))]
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
    for k in ("jam", "slow", "work", "vmsJam", "hazard", "wet", "unsure", "open", "openWork", "lack", "old", "omitted"):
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
        if bool(dec.get("wet")) != ("노면이 젖어" in out["text"]):
            errs.append(f"{name}: 음성의 젖은 노면이 판단과 다름")
        if dec.get("unsure") and "확인이 필요합니다" not in out["text"]:
            errs.append(f"{name}: 음성에 확인 필요 없음")
        if dec.get("accident") and "경로에 " not in out["text"]:
            errs.append(f"{name}: 음성에 사고 없음")
    if out["mode"] == "route":
        errs += [f"{name}: {e}" for e in _notice_errors(out)]
    if out["mode"] == "route":          # 같은 결과로 "짧게"라고 했을 때(3-G)
        errs += [f"{name}: 짧은 답 {e}" for e in _core_errors(f["bundle"], out)]
    if engine.brief(f["bundle"]) != out:
        errs.append(f"{name}: 같은 입력에 다른 결과")
    return errs


SCREEN_EXAMPLE = re.compile(r"```example-screen (\S+)\n(.*?)\n```", re.S)
EXAMPLE = re.compile(r"```example (\S+)\n(.*?)\n```", re.S)
FORMAT_KO = {"3-A": "short", "3-B": "long", "3-C": "alt", "3-G": "core"}
SHEET_KEY = {"N": "N", "지연": "delay", "M": "M", "정체": "jam", "서행": "slow", "공사": "work",
             "전광판": "vmsJam", "정체수": "jamAll", "사고": "accident", "안전": "hazard", "끝모름": "open", "더있음": "omitted", "확인": "unsure", "기준": "baseMin"}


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


def run():
    errs = _unit() + _examples()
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
