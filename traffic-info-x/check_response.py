"""SKILL.md 3~6절 출력 규격 검사기. 금지 표현은 SKILL.md의 ```forbidden 블록에서 읽는다."""
import re
from pathlib import Path

_SKILL = Path(__file__).with_name("SKILL.md")


def _block(name):
    text = _SKILL.read_text(encoding="utf-8").replace("\r\n", "\n")
    m = re.search(rf"```{name}\n(.*?)```", text, re.S)
    if not m:
        raise ValueError(f"SKILL.md에 ```{name} 블록 없음")
    return [x.strip() for x in m.group(1).splitlines() if x.strip()]


FORBIDDEN = _block("forbidden")
MODES = ("route", "nearby")
LONG_MIN = 90                      # 분. 이상이고 정체·서행이 있으면 5문장
FALLBACK_WEATHER = "날씨는 확인되지 않았습니다."
FALLBACK_SEG = {"route": "네비 색상은 확인되지 않았습니다.",
                "nearby": "주변 구간 정보는 확인되지 않았습니다."}
FALLBACK_ETA = "예상 소요는 확인되지 않았습니다."
NEARBY_S3 = "주변 15킬로미터 안의 정보입니다."
NO_CAUSE = "확인된 사고나 공사는 없습니다."
MARKUP = re.compile(r"[*#`•\U0001F300-\U0001FAFF☀-➿]|^\s*(-|\d+[.)])\s", re.M)
BAD_SPOKEN = re.compile(r"\b(IC|JC|km|KM)\b|[A-Za-z]{2,}IC|[-~()（）]")
ROAD_SUFFIX = r"(고속도로|대로|순환로|로|길|대교|교|터널|IC|JC|나들목|분기점|선)"
NOT_ROAD = re.compile(r"^(도로|경로|대체로|별로|주로|새로|서로|바로|따로|우선|비교)$|(으로|므로|적으로)$")
DUR = r"(?:\d+시간(?: \d+분)?|\d+분)"
TEMP = r"섭씨 (?:영하 )?\d+도"
WEATHER = re.compile(rf"^날씨는 \S+( \S+)* {TEMP}입니다\.$")
WEATHER2 = re.compile(rf"^날씨는 .+ {TEMP}이고 \S+는 .+ {TEMP}입니다\.$")
ETA3 = re.compile(rf"^예상 ({DUR})에서 ({DUR}) 걸립니다\.$")
ETA5 = re.compile(rf"^예상 ({DUR})에서 ({DUR}) 걸리고 도착은 (?:오전|오후) \d{{1,2}}시(?: \d{{1,2}}분)? 무렵입니다\.$")
HEAD = re.compile(r"^경로에 (?:정체 (\d+)곳(?:과 서행 (\d+)곳)?|서행 (\d+)곳)이 있습니다\.$")
GOOD_ROAD = re.compile(r"^[가-힣A-Za-z0-9]+(은|는) 원활합니다\.$")
SENT = r"(?:[^.]|(?<=\d)\.(?=\d))+\."


def to_min(s):
    h = re.search(r"(\d+)시간", s)
    m = re.search(r"(\d+)분", s)
    return (int(h.group(1)) * 60 if h else 0) + (int(m.group(1)) if m else 0)


def _roads(s):
    out = []
    for w in re.findall(r"[가-힣A-Za-z0-9]+", s):
        w2 = re.sub(r"(은|는|이|가|에서|이고|이며|입니다|와|과)$", "", w)
        if len(w2) >= 2 and re.search(ROAD_SUFFIX + "$", w2) and not NOT_ROAD.search(w2):
            out.append(w2)
    return out


def _segments(s):
    """구간 문장에서 (정체 항목 수, 서행 항목 수)."""
    jam = re.search(r"정체 구간은 (.+?)(?:이고 서행 구간은 |이며 |입니다\.)", s)
    slow = re.search(r"서행 구간은 (.+?)입니다\.", s)
    n = lambda m: len(m.group(1).split(", ")) if m else 0
    return n(jam), n(slow)


def _need_gap(jam, slow, plain):
    if jam >= 2:
        return 15
    if jam == 1:
        return 8
    if slow:
        return 3
    return 2 if plain else 0


def _seg_errors(s, mode):
    errs = []
    if s == FALLBACK_SEG[mode]:
        return errs
    if s in FALLBACK_SEG.values():
        return ["다른 모드의 폴백 문장"]
    if not any(k in s for k in ("정체", "서행", "원활")):
        errs.append("구간 문장에 정체/서행/원활 없음")
    elif not _roads(s):
        errs.append("구간 문장에 도로명 없음")
    elif "원활" in s and "정체" not in s and "서행" not in s and not GOOD_ROAD.match(s):
        errs.append("원활 문장은 '[도로명]은/는 원활합니다.' 형식")
    return errs


def check(text: str, mode: str) -> list:
    """위반 목록(빈 리스트면 통과). mode: route | nearby."""
    if mode not in MODES:
        raise ValueError(f"mode는 {MODES} 중 하나: {mode!r}")
    errs = []
    s = text.strip()
    if MARKUP.search(s):
        errs.append("마크다운/이모지/목록 사용")
    if BAD_SPOKEN.search(s):
        errs.append("음성에 부적합한 표기 (IC/JC/km/하이픈/괄호)")
    if re.search(r"\d\.\d", s):
        errs.append("소수점 숫자 (정수로 반올림)")
    for m in re.finditer(r"(?<!시간 )(\d+)분", s):
        if int(m.group(1)) >= 60:
            errs.append(f"60분 이상은 'N시간 M분'으로 말해야 함: {m.group(0)}")
            break
    sents = [x.strip() for x in re.findall(SENT, s)]
    if re.sub(SENT, "", s).strip():
        errs.append("마침표로 끝나지 않는 문장")
    for f in FORBIDDEN:
        if f in s:
            errs.append(f"금지 표현: {f}")
    if len(sents) not in (3, 5):
        errs.append(f"문장 수 {len(sents)} (3 또는 5 필요)")
        return errs

    s1 = sents[0]
    w_ok = s1 == FALLBACK_WEATHER or WEATHER.match(s1) or (len(sents) == 5 and WEATHER2.match(s1))
    if not w_ok:
        errs.append("1문장 형식 위반 (날씨는 [상태] 섭씨 [영하 ]N도입니다.)")

    if len(sents) == 3:
        seg = sents[1]
        errs += _seg_errors(seg, mode)
        if mode == "nearby":
            if sents[2] != NEARBY_S3:
                errs.append(f"nearby 3문장은 '{NEARBY_S3}'")
            return errs
        m = ETA3.match(sents[2])
        if sents[2] != FALLBACK_ETA and not m:
            errs.append("3문장이 ETA 형식 아님")
        if m:
            n, mm = to_min(m.group(1)), to_min(m.group(2))
            jam, slow = _segments(seg)
            if mm < n:
                errs.append("ETA 범위 N > M")
            elif seg != FALLBACK_SEG["route"]:
                need = _need_gap(jam, slow, "원활" in seg)
                if mm - n < need:
                    errs.append(f"ETA 지연 부족: 구간 문장 기준 M-N ≥ {need}분 필요 (현재 {mm - n})")
                if mm - n > 30:
                    errs.append("ETA 지연 30분 초과")
                if n >= LONG_MIN and (jam or slow):
                    errs.append(f"예상 {LONG_MIN}분 이상이고 정체·서행이 있으면 5문장 형식 필요")
        return errs

    # 5문장 (장거리, route 전용)
    if mode != "route":
        errs.append("nearby는 5문장을 쓰지 않음")
        return errs
    h = HEAD.match(sents[1])
    if not h:
        errs.append("2문장 총평 형식 위반 (경로에 정체 N곳과 서행 M곳이 있습니다.)")
    seg = sents[2]
    if not re.search(r"(정체|서행) 구간은", seg) or not _roads(seg):
        errs.append("3문장 구간 형식 위반")
    jam, slow = _segments(seg)
    if h:
        k = int(h.group(1) or 0)
        l = int(h.group(2) or h.group(3) or 0)
        if k < jam or l < slow:
            errs.append("총평의 곳 수가 구간 문장의 항목 수보다 적음")
    if jam > 5 or slow > 3:
        errs.append("구간 개수 한도 초과 (정체 5, 서행 3)")
    if sents[3] != NO_CAUSE and not (sents[3].startswith("원인은 ") and sents[3].endswith("입니다.")):
        errs.append("4문장은 '원인은 …입니다.' 또는 확인된 사고나 공사는 없습니다.")
    m = ETA5.match(sents[4]) or ETA3.match(sents[4])
    if not m:
        errs.append("5문장이 소요·도착 형식 아님")
    else:
        n, mm = to_min(m.group(1)), to_min(m.group(2))
        if mm < n:
            errs.append("ETA 범위 N > M")
        need = _need_gap(jam, slow, False)
        if mm - n < need:
            errs.append(f"ETA 지연 부족: 구간 문장 기준 M-N ≥ {need}분 필요 (현재 {mm - n})")
        if mm - n > 30:
            errs.append("ETA 지연 30분 초과")
        if n < LONG_MIN:
            errs.append(f"5문장은 예상 {LONG_MIN}분 이상일 때만 사용")
    return errs
