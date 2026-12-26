#!/usr/bin/env python3
"""브리핑 형식 시뮬레이션: 가상 시나리오 × 후보 형식을 같은 기준으로 점수화한다.
실제 TTS·운전자 이해도를 측정하지 않는다. 낭독 시간 추정과 정보 가중치는 가정값이다(아래 상수)."""
import re
import sys

import check_response as cr

SYL_PER_SEC = 5.5      # 가정: 음성 안내의 낭독 속도(음절/초)
PAUSE = 0.4            # 문장 사이 쉼(초)
BUDGET = {"short": 15, "long": 35}   # 가정: 운전 중 한 번에 들을 수 있는 상한(초)
W = {"eta": 3, "jam": 3, "work": 2, "cause": 2, "alt": 3, "weather": 1, "dest_weather": 1,
     "overview": 1, "charge": 1}

SC = [  # 가상 데이터. 값은 이미 음성 표기다.
 dict(name="단거리 원활", mode="route", N=42, M=44, dur="42분", dur_m="44분", w="맑음 섭씨 14도", jams=[], slows=[], works=[], causes=[], road="경부고속도로"),
 dict(name="단거리 정체+사고", mode="route", N=42, M=50, dur="42분", dur_m="50분", w="맑음 섭씨 14도", jams=["경부고속도로 판교 분기점 부근"], slows=[], works=[], causes=["경부고속도로 판교 분기점 부근의 사고"], road="경부고속도로"),
 dict(name="장거리 원활", mode="route", N=260, M=262, dur="4시간 20분", dur_m="4시간 22분", w="맑음 섭씨 11도", dw="맑음 섭씨 15도", dest="부산", jams=[], slows=[], works=[], causes=[], road="경부고속도로", dist=390, toll=24000, arrive="오후 2시 10분"),
 dict(name="장거리 정체1+공사1", mode="route", N=310, M=318, dur="5시간 10분", dur_m="5시간 18분", w="흐림 섭씨 6도", dw="흐림 섭씨 13도", dest="해운대", jams=["경부선 신탄진 나들목에서 남청주 나들목 구간"], slows=[], works=["경부선 대전 나들목 부근"], causes=["경부선 신탄진 나들목 부근의 공사"], road="경부선", dist=412, toll=24500, arrive="오전 5시 20분", charge=("안성 슈퍼차저", 68)),
 dict(name="장거리 정체2+서행1+사고(대안有)", mode="route", N=297, M=312, dur="4시간 57분", dur_m="5시간 12분", w="흐림 섭씨 6도", dw="맑음 섭씨 9도", dest="해운대", jams=["경부고속도로 신탄진 나들목에서 남청주 나들목 구간", "중부내륙고속도로 칠곡 나들목 부근"], slows=["경부고속도로 대구 부근"], works=[], causes=["경부고속도로 신탄진 나들목 부근의 사고"], road="경부고속도로", dist=412, toll=24500, arrive="오후 3시 20분", alt=("중앙고속도로", "30분")),
 dict(name="장거리 공사만", mode="route", N=300, M=303, dur="5시간", dur_m="5시간 3분", w="맑음 섭씨 11도", dw="맑음 섭씨 15도", dest="부산", jams=[], slows=[], works=["경부고속도로 천안 나들목 부근"], causes=["경부고속도로 천안 나들목 부근의 공사"], road="경부고속도로", dist=390, toll=24000, arrive="오후 5시 30분"),
 dict(name="주변 정체", mode="nearby", w="비 섭씨 9도", jams=["서울외곽순환고속도로"], slows=[], works=[], causes=[], road="서울외곽순환고속도로"),
 dict(name="정보 수집 실패", mode="route", N=None, w=None, jams=[], slows=[], works=[], causes=[], road="경부고속도로", fail=True),
]


def josa(w):
    c = ord(w[-1]) - 0xAC00
    return w + ("는" if 0 <= c < 11172 and c % 28 == 0 else "은")


def syll(t):
    n = len(re.findall(r"[가-힣]", t))
    n += 2 * len(re.findall(r"\d+", t))
    return n


def secs(t):
    return syll(t) / SYL_PER_SEC + PAUSE * len(cr._split(t))


def _seg(s):
    parts = []
    if s["jams"]:
        parts.append("정체 구간은 " + ", ".join(s["jams"]))
    if s["slows"]:
        parts.append(("서행 구간은 " if s["jams"] else "서행 구간은 ") + ", ".join(s["slows"]))
    if s["works"]:
        parts.append("공사 구간은 " + ", ".join(s["works"]))
    return "이고 ".join(parts) + "입니다." if parts else f"{s['road']}은 원활합니다."


def _head(s):
    it = [f"{k} {len(v)}곳" for k, v in (("정체", s["jams"]), ("서행", s["slows"]), ("공사", s["works"])) if v]
    if not it:
        return "고속도로에 확인된 정체나 서행 구간은 없습니다."
    return "경로에 " + (it[0] if len(it) == 1 else ", ".join(it[:-1]) + "과 " + it[-1]) + "이 있습니다." if len(it) > 1 else f"경로에 {it[0]}이 있습니다."


def _seg_any(s):
    return bool(s["jams"] or s["slows"] or s["works"])


def _prop(s):
    return f" 경로 비교 결과 {s['alt'][0]}로 가면 약 {s['alt'][1]} 빨라지는데 경로를 바꿀까요?" if s.get("alt") else ""


def fmt_compact3(s):
    if s["mode"] == "nearby":
        return f"날씨는 {s['w']}입니다. {_seg(s)} 주변 5킬로미터 안의 정보입니다."
    if s.get("fail"):
        return "날씨는 확인되지 않았습니다. 정체 정보는 확인되지 않았습니다. 예상 소요는 확인되지 않았습니다."
    return f"날씨는 {s['w']}입니다. {_seg(s)} 예상 {s['dur']}에서 {s['dur_m']} 걸립니다."


def fmt_five(s):  # 이전 장거리 5문장
    if s["mode"] == "nearby" or s.get("fail") or s["N"] < 90 or "dw" not in s:
        return fmt_compact3(s)
    t = f"날씨는 {s['w']}이고 {josa(s['dest'])} {s['dw']}입니다. {_head(s)} {_seg(s)} "
    t += ("원인은 " + ", ".join(s["causes"]) + "입니다." if s["causes"] else "확인된 사고나 공사는 없습니다.")
    return t + f" 예상 {s['dur']}에서 {s['dur_m']} 걸리고 도착은 {s['arrive']} 무렵입니다." + _prop(s)


def fmt_rich(s):  # 현행 6~7문장
    if s["mode"] == "nearby" or s.get("fail") or s["N"] < 90 or "dw" not in s:
        return fmt_compact3(s) + _prop(s)
    ov = f"경로는 {s['road']}를 지나고 거리는 약 {s['dist']}킬로미터이고 통행료는 약 {s['toll']:,}원입니다."
    t = f"날씨는 {s['w']}이고 {josa(s['dest'])} {s['dw']}입니다. {ov} {_head(s)} {_seg(s)} "
    t += ("원인은 " + ", ".join(s["causes"]) + "입니다." if s["causes"] else "확인된 사고나 공사는 없습니다.")
    if s.get("charge"):
        t += f" 충전 권장 정류장은 {s['charge'][0]}이고 현재 위치에서 약 {s['charge'][1]}킬로미터입니다."
    return t + f" 예상 {s['dur']}에서 {s['dur_m']} 걸리고 도착은 {s['arrive']} 무렵입니다." + _prop(s)


def fmt_priority(s):
    """채택안: 90분 미만은 3문장 그대로, 장거리는 소요를 먼저, 위험도순으로, 같은 구간은 한 번만 말하고
    낭독 예산(BUDGET)을 넘으면 경로 개요 → 도착지 날씨 → 충전 권장 순으로 뺀다."""
    if s["mode"] == "nearby" or s.get("fail") or s["N"] < 90 or "dw" not in s:
        return fmt_compact3(s) + _prop(s)
    head = f"예상 {s['dur']}에서 {s['dur_m']} 걸리고 도착은 {s['arrive']} 무렵입니다. " + (_seg(s) if _seg_any(s) else _head(s))
    accidents = [re.sub(r"의 (사고|고장차|낙하물)$", r" \1", c) for c in s["causes"] if not c.endswith("공사")]
    head += f" 경로에 {', '.join(accidents)}가 있습니다." if accidents else "" if s["works"] else " 확인된 사고나 공사는 없습니다."
    parts = {"w2": f"날씨는 {s['w']}이고 {josa(s['dest'])} {s['dw']}입니다.", "w1": f"날씨는 {s['w']}입니다.",
             "ov": f"거리는 약 {s['dist']}킬로미터이고 통행료는 약 {s['toll']:,}원입니다.",
             "ch": f"출발 잔량 60퍼센트 기준 충전 권장 정류장은 {s['charge'][0]}이고 현재 위치에서 약 {s['charge'][1]}킬로미터입니다." if s.get("charge") else ""}
    keep = ["ov", "w2", "ch"]
    while True:
        w = "w2" if "w2" in keep else "w1"
        body = head + " " + parts[w] + "".join(" " + parts[k] for k in ("ov", "ch") if k in keep and parts[k])
        t = body + _prop(s)
        if secs(t) <= BUDGET["long"] or not keep:
            return t
        keep.remove(next(k for k in ("ov", "w2", "ch") if k in keep))


FORMATS = {"A 3문장 고정": fmt_compact3, "B 5문장(이전)": fmt_five, "C 6~7문장(현행안)": fmt_rich, "D 결론 먼저(채택)": fmt_priority}


def facts(s):
    f = {}
    if s.get("fail"):
        return f
    if s["mode"] == "route":
        f["eta"] = ("소요",)
    f["weather"] = ("날씨",)
    for j in s["jams"] + s["slows"]:
        f.setdefault("jam", []).append(j)
    for w in s["works"]:
        f.setdefault("work", []).append(w)
    if s["causes"]:
        f["cause"] = [re.sub("의 (사고|공사)$", "", c) for c in s["causes"]]
    if s.get("dw"):
        f["dest_weather"] = (s["dest"],)
    if s.get("dist"):
        f["overview"] = ("거리",)
    if s.get("charge"):
        f["charge"] = (s["charge"][0],)
    if s.get("alt"):
        f["alt"] = (s["alt"][0],)
    return f


def present(key, items, t):
    if key == "eta":
        return "예상" in t and "걸" in t
    if key == "weather":
        return "날씨는" in t
    if key == "dest_weather":
        return all(i in t for i in items) and t.count("섭씨") >= 2
    if key == "overview":
        return "킬로미터이고" in t or "통행료" in t
    return all(i in t for i in items)


def score(s, fn):
    t = fn(s)
    fs = facts(s)
    got = sum(W[k] for k, v in fs.items() if present(k, v, t))
    tot = sum(W[k] for k in fs) or 1
    cov = got / tot
    d = secs(t)
    bud = BUDGET["long" if (s.get("N") or 0) >= 90 else "short"]
    over = max(0.0, d - bud)
    # 중요 정보(소요·정체) 첫 등장까지의 시간
    first = None
    for sent in cr._split(t):
        if any(k in sent for k in ("정체 구간", "서행 구간", "공사 구간", "예상")):
            first = secs(t[:t.index(sent) + len(sent)])
            break
    u = 100 * cov - 3 * over - (0 if first is None else max(0.0, first - 12))
    ok = not cr.check(t, s["mode"]) if fn is not fmt_five else None
    return dict(text=t, cov=cov, dur=d, over=over, first=first, util=u, ok=ok)


def main():
    tot = {k: 0.0 for k in FORMATS}
    for s in SC:
        print(f"\n[{s['name']}]")
        for k, fn in FORMATS.items():
            r = score(s, fn)
            tot[k] += r["util"]
            ok = {True: "규격통과", False: "규격위반", None: "규격미적용"}[r["ok"]]
            print(f"  {k:<14} 정보 {r['cov']*100:3.0f}%  {r['dur']:4.1f}초  중요정보까지 {('-' if r['first'] is None else f'{r['first']:.1f}초'):>6}  점수 {r['util']:5.1f}  {ok}")
    print("\n== 합계 점수 (높을수록 좋음)")
    for k, v in sorted(tot.items(), key=lambda x: -x[1]):
        print(f"  {k:<14} {v:6.1f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
