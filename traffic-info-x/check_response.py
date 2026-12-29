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
MODES = ("route", "nearby", "alt")
LONG_MIN = 90                      # 분. 이상이고 구간 정보가 있으면 장거리 형식(소요 먼저)
FALLBACK_WEATHER = "날씨는 확인되지 않았습니다."
FALLBACK_SEG = {"route": "정체 정보는 확인되지 않았습니다.",
                "nearby": "주변 구간 정보는 확인되지 않았습니다."}
FALLBACK_ETA = "예상 소요는 확인되지 않았습니다."
NO_SOURCE = "경로 교통정보를 받지 못해 정체 구간과 예상 소요를 확인하지 못했습니다."  # 경로 정보원이 하나도 없을 때(2문장)
MIN_SAVE_MIN = 10                  # 대안 제안: 최소 단축 시간(분)
MIN_SAVE_RATIO = 0.05              # 대안 제안: 최소 단축 비율
NEARBY_S3 = "주변 5킬로미터 안의 정보입니다."
NO_CAUSE = "확인된 사고나 공사는 없습니다."
CORE_NONE = "확인된 사고나 눈길은 없습니다."      # 짧은 답(3-G)
ARRIVAL_WET = re.compile(r"^도착 무렵 \S+(?:은|는) (?=.*(?:비|눈|소나기|빗방울)).+ 섭씨 (?:영하 )?\d+도입니다\.$")
ACCIDENT = re.compile(r"^경로에 (?!(?:정체|서행|공사) \d+곳)(.+)(?:이|가) 있(?:습니다|으나 위치는 확인되지 않았습니다)\.$")      # 사고 문장. 총평(HEAD)과 구별한다
ACCIDENT_KIND = r"(사고|고장차|낙하물|통제|보행자)"
HAZARD_KIND = r"(?:눈길|살얼음|안개|강풍|빗길|침수) 주의 구간은|(?:그 밖의 )?제설 작업 구간은"
_UKIND = r"(?:제설 작업|돌발 상황|(?:(?:양방향 )?\d차로(?:와 \d차로)? )?통제|(?!공사|정체|서행)[가-힣]{2,8}?)"      # 처음 보는 돌발은 이름 그대로 말한다
UNSURE = re.compile(rf"^경로 부근 \S+(?: \S+)?(?: 등 노선 \d+개)?의 {_UKIND}(?:이?나 {_UKIND})*도 확인이 필요합니다\.$")
HAZARD_REST = re.compile(r"^그 밖에 (?:(?:눈길|살얼음|안개|강풍|빗길|침수) 주의 구간|제설 작업 구간)(?:, .+)?도 있습니다\.$")
WET = re.compile(r"^노면이 젖어 얼 수 있는 구간(?:은 .*(?:구간|부근|곳)입니다|도 있습니다)\.$")      # 얼었다고 단정하지 않는다
HAZARD = re.compile(rf"^(?:{HAZARD_KIND}) .+입니다\.$")      # 안전 문장. 공사와 섞지 않는다
LACK = "사고나 눈길 정보를 다 받지 못해 빠진 것이 있을 수 있습니다."      # 돌발 자료가 모자랄 때 답 앞에서 말한다
OLD = re.compile(rf"^사고와 눈길 정보가 (?:약 (?:\d+시간(?: 30분)?|[1-5]0분) 전|오래된) 자료라 지금과 (?:다를|다르거나 빠진 것이 있을) 수 있습니다\.$")      # 자료가 오래됐을 때
OPEN = re.compile(r"^.+(?:부터 (?:눈길|살얼음|안개|강풍|빗길|침수)(?:[과와] 제설 작업 구간)?(?: 등 \d+곳)?이|에 (?:눈길|살얼음)(?:과 제설 작업 구간)?이 있)고 어디까지인지는 확인되지 않았습니다\.$")      # 시작점만 아는 눈길
OPEN_WORK = re.compile(r"^.+(?:부터 제설 작업 구간(?: 등 \d+곳)?이|에 제설 작업 구간이 있)고 어디까지인지는 확인되지 않았습니다\.$")      # 시작점만 아는 제설
OMITTED = re.compile(r"^그 밖에 돌발 정보 (\d+)건이 더 있습니다\.$")
ALT_NONE = "경로 비교 결과 10분 이상 빨라지는 길은 없습니다."
ALT_UNKNOWN = "더 빠른 대안 경로는 확인되지 않았습니다."
MARKUP = re.compile(r"[*#`•\U0001F300-\U0001FAFF☀-➿]|^\s*(-|\d+[.)])\s", re.M)
BAD_SPOKEN = re.compile(r"\b(IC|JC|km|KM)\b|\d\s?(?:km|KM|㎞)|/h\b|[A-Za-z]{2,}IC|[-~()（）]")
ROAD_SUFFIX = r"(고속도로|대로|순환로|로|길|대교|교|터널|IC|JC|나들목|분기점|선)"
NOT_ROAD = re.compile(r"^(도로|경로|대체로|별로|주로|새로|서로|바로|따로|우선|비교)$|(으로|므로|적으로)$")
DUR = r"(?:\d+시간(?: \d+분)?|\d+분)"
TEMP = r"섭씨 (?:영하 )?\d+도"
WEATHER = re.compile(rf"^날씨는 (?!.*도이고)\S+( \S+)* {TEMP}입니다\.$")
WEATHER2 = re.compile(rf"^날씨는 .+ {TEMP}이고 도착 무렵 \S+(?:은|는) .+ {TEMP}입니다\.$")
ETA3 = re.compile(rf"^예상 ({DUR})에서 ({DUR}) 걸립니다\.$")
ETA5 = re.compile(rf"^예상 ({DUR})에서 ({DUR}) 걸리고 도착은 (?:오전|오후) \d{{1,2}}시(?: \d{{1,2}}분)? 무렵입니다\.$")
HEAD = re.compile(r"^경로에 ((?:정체|서행|공사) \d+곳(?:(?:, |과 )(?:정체|서행|공사) \d+곳)*)이 있습니다\.$")
JAM_UNKNOWN = "정체 정보는 확인되지 않았"      # 정체 목록을 쓸 수 없을 때(낡음·실패·노선 모름)
VMS = re.compile(r"전광판에는 (.+?) 정체가 안내되어 있(?:고 |습니다\.)")   # 전광판 문구로 확인한 정체
_TM = r"(?:오전|오후) \d{1,2}시(?: \d{1,2}분)? 티맵 "
TMAP_CLEAR = "자료가 있는 구간에는 정체나 서행이 없습니다."
TMAP_SHORT = "자료가 있는 구간에는 1킬로미터 이상 이어진 정체나 서행이 없습니다."      # 1킬로미터 미만인 것만 있음
TMAP_VMS = re.compile(rf"^{_TM}자료에는 (?:1킬로미터 이상 이어진 )?정체가 없지만 전광판에는 .+ 정체가 안내되어 있습니다\.")      # 전광판에만 있는 정체
TMAP = re.compile(rf"^{_TM}(?:기준 (?:정체|서행) 구간은 .+입니다\.|{re.escape(TMAP_CLEAR)}|{re.escape(TMAP_SHORT)}|자료에는 .+없지만 전광판에는 )")      # 티맵 정체. 언제 자료인지 함께 말한다
GAP = re.compile(r"^\S+(?: \S+)?(?:은|는) 정체 자료가 없습니다\.$")
HEAD_NONE = "고속도로에 확인된 정체나 서행 구간은 없습니다."
OVERVIEW = re.compile(r"^(?:경로는 .+|거리는 .+|통행료는 .+)입니다\.$")
OVERVIEW_NONE = "경로 거리와 통행료는 확인되지 않았습니다."
CAUSE_NONE2 = "사고 정보는 확인되지 않았습니다."
BATTERY = re.compile(r"^(?:현재 잔량으로는 목적지까지 갈 수 (?:없어 .+에서 충전이 필요합니다|없습니다)|"
                     r"도착 예상 잔량이 \d+퍼센트로 낮아 .+에서 충전을 권장합니다)\.$")
CHARGE = re.compile(r"^출발 잔량 \d+퍼센트 기준 충전 권장 정류장은 .+이고 현재 위치에서 약 \d+킬로미터입니다\.$")
LOC = re.compile(r"휴게소|나들목|분기점|부근|터널|대교|구간|방향")
PROPOSAL = re.compile(rf"^경로 비교 결과 (.+)로 가면 약 ({DUR}) 빨라(?:지고 통행료는 약 ([\d,]+)원 더 드는데|지는데) 경로를 바꿀까요\?$")
EV1 = re.compile(r"^근거는 ev planer 경로 비교 결과이고 (?:오전|오후) \d{1,2}시(?: \d{1,2}분)? 기준입니다\.$")
EV2 = re.compile(rf"^현재 경로는 ({DUR})이고 대안은 ({DUR})이라 ({DUR}) 단축됩니다\.$")
EV3 = re.compile(r"^거리는 (?:약 \d+킬로미터 (?:늘고|줄고)|비슷하고) 통행료는 (?:약 [\d,]+원 (?:늘어납니다|줄어듭니다)|비슷합니다)\.$")
EV4 = "경로를 바꿀까요?"
ALT_ETA = re.compile(rf"^지금 경로로는 약 ({DUR}) 걸립니다\.$")
GOOD_ROAD = re.compile(r"^[가-힣A-Za-z0-9]+(은|는) 원활합니다\.$")
SENT = r"(?:[^.?]|(?<=\d)\.(?=\d))+[.?]"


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


def _items(s):
    """구간 문장에서 (정체 항목, 서행 항목, 공사 항목) 목록."""
    vms = VMS.search(s)
    s = VMS.sub("", s)
    jam = re.search(r"정체 구간은 (.+?)(?:이고 (?:서행|공사) 구간은 |이며 |입니다\.)", s)
    slow = re.search(r"서행 구간은 (.+?)(?:이고 공사 구간은 |입니다\.)", s)
    cons = re.search(r"공사 구간은 (.+?)입니다\.", s)
    it = lambda m: m.group(1).split(", ") if m else []
    return it(jam) + (vms.group(1).split(" 정체, ") if vms else []), it(slow), it(cons)


def _segments(s):
    """구간 문장에서 (정체 항목 수, 서행 항목 수, 공사 항목 수)."""
    return tuple(len(x) for x in _items(s))


def _need_gap(jam, slow, cons, plain):
    if jam >= 2:
        return 15
    if jam == 1:
        return 8
    if slow or cons:
        return 3
    return 2 if plain else 0


def _seg_errors(s, mode):
    errs = []
    if s == FALLBACK_SEG[mode] or (mode == "route" and s == HEAD_NONE):
        return errs
    if s in FALLBACK_SEG.values():
        return ["다른 모드의 폴백 문장"]
    if TMAP.match(s) and (TMAP_CLEAR in s or TMAP_SHORT in s):
        return ["전광판에 정체가 있는데 '정체나 서행이 없습니다'로 끊음 ('정체가 없지만 전광판에는 …'으로 이음)"] if VMS.search(s) else errs
    if "없지만 전광판" in s and not TMAP_VMS.match(s):
        errs.append("전광판에만 있는 정체는 '[시각] 티맵 자료에는 정체가 없지만 전광판에는 …'")
    if "티맵" in s and not TMAP.match(s):
        errs.append("티맵 정체는 '[시각] 티맵 기준 정체 구간은 …'으로 언제 자료인지 말해야 함")
    if not any(k in s for k in ("정체", "서행", "원활", "공사 구간은")):
        errs.append("구간 문장에 정체/서행/공사/원활 없음")
    elif not _roads(s):
        errs.append("구간 문장에 도로명 없음")
    elif VMS.search(s) and not s.startswith(JAM_UNKNOWN) and not TMAP.match(s):
        errs.append("전광판 문구를 쓰면 정체 정보를 확인하지 못했다고 먼저 말해야 함")
    elif "원활" in s and not any(k in s for k in ("정체", "서행", "공사 구간은")) and not GOOD_ROAD.match(s):
        errs.append("원활 문장은 '[도로명]은/는 원활합니다.' 형식")
    return errs


def _common(s):
    """모든 응답에 공통인 표기 검사."""
    errs = []
    if MARKUP.search(s):
        errs.append("마크다운/이모지/목록 사용")
    if BAD_SPOKEN.search(s):
        errs.append("음성에 부적합한 표기 (IC/JC/km/하이픈/괄호)")
    if re.search(r"영하 0도", s):
        errs.append("영하 0도가 아니라 0도")
    if re.search(r"\d\.\d", s):
        errs.append("소수점 숫자 (정수로 반올림)")
    for m in re.finditer(r"(?<!시간 )(\d+)분", s):
        if int(m.group(1)) >= 60:
            errs.append(f"60분 이상은 'N시간 M분'으로 말해야 함: {m.group(0)}")
            break
    if re.sub(SENT, "", s).strip():
        errs.append("마침표/물음표로 끝나지 않는 문장")
    for f in FORBIDDEN:
        if f in s:
            errs.append(f"금지 표현: {f}")
    return errs


def _split(s):
    return [x.strip() for x in re.findall(SENT, s)]


def _is_weather(x):
    return x == FALLBACK_WEATHER or bool(WEATHER.match(x))


def _is_accident(x):
    return x in (NO_CAUSE, CAUSE_NONE2) or bool(ACCIDENT.match(x) and not re.search(r"공사|제설|정체|서행", x))


def _is_seg(x):
    return x in (HEAD_NONE, *FALLBACK_SEG.values()) or bool(GOOD_ROAD.match(x) or VMS.search(x)) or (
        not HAZARD.match(x) and bool(re.search(r"(정체|서행|공사) 구간은|정체|서행|원활", x)) and not HEAD.match(x))


# (이름, 필수 여부, 판별). 이 순서로만 말한다(SKILL.md 3-A, 3-B)
_HAZ = ("안전", False, lambda x: bool(HAZARD.match(x)))
_ACC = ("사고", False, _is_accident)
_BAT = ("배터리", False, lambda x: bool(BATTERY.match(x)))
_CHK = ("확인 필요", False, lambda x: bool(UNSURE.match(x)))
_LACK = ("자료 부족", False, lambda x: x == LACK or bool(OLD.match(x)))      # 모자라거나 오래됨
_OPEN = ("끝 모름", False, lambda x: bool(OPEN.match(x)))
_OPENW = ("끝 모르는 제설", False, lambda x: bool(OPEN_WORK.match(x)))
_LEFT = ("더 있음", False, lambda x: bool(OMITTED.match(x)))
_REST = ("그 밖의 안전", False, lambda x: bool(HAZARD_REST.match(x)))
_WET = ("젖은 노면", False, lambda x: bool(WET.match(x)))
# 티맵 정체 뒤에만 붙는 문장
_MORE = [("전광판", False, lambda x: x.startswith("전광판에는 ") and bool(VMS.search(x))), ("공사", False, lambda x: x.startswith("공사 구간은 ")),
         ("자료 없음", False, lambda x: bool(GAP.match(x)))]
SHORT_ORDER = [("날씨", True, lambda x: _is_weather(x) or bool(WEATHER2.match(x))), _LACK, _OPEN, _HAZ, _OPENW, _REST, _WET, _CHK, ("구간", True, _is_seg), *_MORE, _ACC, _LEFT,
               ("소요", True, lambda x: x == FALLBACK_ETA or bool(ETA3.match(x))), _BAT]
NEARBY_ORDER = [("날씨", True, _is_weather), ("구간", True, _is_seg), ("범위", True, lambda x: x == NEARBY_S3)]
LONG_ORDER = [("소요", True, lambda x: bool(ETA5.match(x) or ETA3.match(x))), _LACK, _OPEN, _HAZ, _OPENW, _REST, _WET, _CHK, ("총평", False, lambda x: bool(HEAD.match(x))),
              ("구간", True, _is_seg), *_MORE, _ACC, _LEFT, ("날씨", True, lambda x: _is_weather(x) or bool(WEATHER2.match(x))),
              ("개요", False, lambda x: x == OVERVIEW_NONE or bool(OVERVIEW.match(x) and re.search(r"킬로미터|원", x))),
              ("충전", False, lambda x: bool(CHARGE.match(x) or BATTERY.match(x)))]


CORE_ORDER = [("소요", True, lambda x: x == FALLBACK_ETA or bool(ETA5.match(x) or ETA3.match(x))), _LACK, _OPEN, _HAZ, _OPENW, _REST, _WET, _CHK,
              ("사고", False, lambda x: x in (CORE_NONE, CAUSE_NONE2) or (not HEAD.match(x) and bool(ACCIDENT.match(x)))), _LEFT,
              ("정체 미확인", False, lambda x: x == FALLBACK_SEG["route"]), ("도착지 비·눈", False, lambda x: bool(ARRIVAL_WET.match(x))), _BAT]


def _slots(sents, order):
    """문장을 순서대로 자리에 넣는다. (자리 → 문장, 넣지 못한 첫 문장)."""
    got, i = {}, 0
    for x in sents:
        while i < len(order) and not order[i][2](x):
            i += 1
        if i == len(order):
            return got, x
        got[order[i][0]] = x
        i += 1
    return got, None


def check(text: str, mode: str) -> list:
    """브리핑 검사. 위반 목록(빈 리스트면 통과). mode: route | nearby | alt."""
    if mode not in MODES:
        raise ValueError(f"mode는 {MODES} 중 하나: {mode!r}")
    s = text.strip()
    errs = _common(s)
    sents = _split(s)
    if mode == "alt":
        return errs + _alt_errors(sents)

    # 대안 제안 문장은 마지막 문장(물음표)
    proposal = None
    if sents and sents[-1].endswith("?"):
        proposal = sents[-1]
        sents = sents[:-1]
        if any(x.endswith("?") for x in sents):
            errs.append("물음표 문장은 마지막 제안 문장 1개뿐이어야 함")
    if NO_SOURCE in sents:
        if mode != "route" or proposal or len(sents) != 2 or sents[1] != NO_SOURCE:
            errs.append(f"정보원 없음 형식은 route 2문장(날씨 문장 + '{NO_SOURCE}')만 가능")
        elif not (sents[0] == FALLBACK_WEATHER or WEATHER.match(sents[0])):
            errs.append("1문장 형식 위반 (날씨는 [상태] 섭씨 [영하 ]N도입니다.)")
        return errs
    long_form = bool(sents) and sents[0].startswith("예상")
    if long_form and mode != "route":
        errs.append("nearby는 장거리 형식을 쓰지 않음")
        return errs
    order = LONG_ORDER if long_form else NEARBY_ORDER if mode == "nearby" else SHORT_ORDER
    got, extra = _slots(sents, order)
    if extra:
        errs.append(f"문장 순서나 형식 위반: {extra[:30]} (순서: {', '.join(x[0] for x in order)})")
    missing = [name for name, need, _ in order if need and name not in got]
    if missing:
        errs.append(f"빠진 문장: {', '.join(missing)}")
    if extra or missing:
        return errs

    seg, head = " ".join(got[x] for x in ("구간", "전광판", "공사") if x in got), HEAD.match(got.get("총평", ""))
    if any(x in got for x in ("전광판", "공사", "자료 없음")) and not TMAP.match(seg):
        errs.append("전광판, 공사, 자료 없음 문장을 따로 쓰는 것은 티맵 정체 뒤에서만")
    errs += _seg_errors(seg, mode)
    ji, si, ci = _items(seg)
    jam, slow, cons = len(ji), len(si), len(ci)
    if long_form:
        if jam > 5 or slow > 3 or cons > 3:
            errs.append("구간 개수 한도 초과 (정체 5, 서행 3, 공사 3)")
        for it in ji + si + ci:
            if not LOC.search(it):
                errs.append(f"구간 항목에 위치(나들목·분기점·부근 등) 없음: {it}")
    if re.search(r"제설|눈길|살얼음|결빙", ", ".join(ci)):
        errs.append("제설·눈길은 공사가 아니라 안전 문장에서 말함")
    if head:
        cnt = {"정체": 0, "서행": 0, "공사": 0}
        for k, v in re.findall(r"(정체|서행|공사) (\d+)곳", head.group(1)):
            cnt[k] = int(v)
        if (cnt["정체"] < jam and not VMS.search(seg)) or cnt["서행"] < slow or cnt["공사"] < cons:
            errs.append("총평의 곳 수가 구간 문장의 항목 수보다 적음")
        elif not VMS.search(seg) and (cnt["정체"], cnt["서행"], cnt["공사"]) == (jam, slow, cons):
            errs.append("총평이 구간 문장을 되풀이함 (빠진 항목이 있을 때만 말함)")
        # 지연과 대안 제안 조건 A는 말에서 줄인 개수가 아니라 총평의 전체 개수로 본다(SKILL.md 3-D)
        jam, slow, cons = max(jam, cnt["정체"]), max(slow, cnt["서행"]), max(cons, cnt["공사"])
    if got.get("사고") == NO_CAUSE and (cons or any(k in got for k in ("안전", "끝 모름", "끝 모르는 제설", "확인 필요"))):
        errs.append("공사나 안전 정보를 말한 뒤에 '확인된 사고나 공사는 없습니다'라고 함")
    errs += _none_errors(got)

    n_min = None
    arrive = re.search(r"도착은 (?:오전|오후) (\d{1,2})시(?: (\d{1,2})분)? 무렵", got.get("소요", ""))
    if arrive and (not 1 <= int(arrive.group(1)) <= 12 or int(arrive.group(2) or 0) % 5):
        errs.append("도착 시각은 12시간제이고 분은 5분 단위 (SKILL.md 3-D)")
    m = ETA5.match(got.get("소요", "")) or ETA3.match(got.get("소요", ""))
    if m:
        n_min, mm = to_min(m.group(1)), to_min(m.group(2))
        known = seg != FALLBACK_SEG["route"]
        need = _need_gap(jam, slow, cons + any(k in got for k in ("안전", "끝 모름", "끝 모르는 제설")), "원활" in seg or seg == HEAD_NONE or TMAP_CLEAR in seg or TMAP_SHORT in seg)
        if mm < n_min:
            errs.append("ETA 범위 N > M")
        elif known and mm - n_min < need:
            errs.append(f"ETA 지연 부족: 구간 문장 기준 M-N ≥ {need}분 필요 (현재 {mm - n_min})")
        if mm - n_min > 30:
            errs.append("ETA 지연 30분 초과")
        if long_form and n_min < LONG_MIN:
            errs.append(f"장거리 형식은 예상 {LONG_MIN}분 이상일 때만 사용")
        if not long_form and n_min >= LONG_MIN and (known or any(k in got for k in ("안전", "끝 모름", "끝 모르는 제설", "확인 필요", "사고"))):
            errs.append(f"예상 {LONG_MIN}분 이상이고 구간 정보가 있으면 장거리 형식(소요 먼저) 필요")
    base_text = " ".join(sents)

    if proposal is not None:
        errs += _proposal_errors(proposal, mode, jam, cons, base_text, n_min)
    return errs


def _none_errors(got):
    """자료가 모자라거나 싣지 않은 돌발이 있으면 '없습니다'라고 하지 않는다."""
    acc, errs = got.get("사고"), []
    if acc in (NO_CAUSE, CORE_NONE) and ("자료 부족" in got or "더 있음" in got):
        errs.append("자료가 모자라거나 오래됐거나 돌발이 더 있는데 '없습니다'라고 함")
    if acc == CAUSE_NONE2 and "자료 부족" in got:
        errs.append("자료 부족을 말했으면 '사고 정보는 확인되지 않았습니다'를 되풀이하지 않음")
    return errs


def check_core(text: str) -> list:
    """짧은 답(SKILL.md 3-G) 검사: 소요와 안전만 있고, 뺀 것을 없다고 하지 않는다."""
    s = text.strip()
    errs, sents = _common(s), _split(s)
    if sents == [NO_SOURCE]:
        return errs
    got, extra = _slots(sents, CORE_ORDER)
    if extra:
        errs.append(f"짧은 답에 없는 문장이나 순서 위반: {extra[:30]} (순서: {', '.join(x[0] for x in CORE_ORDER)})")
    if "소요" not in got:
        errs.append("짧은 답의 첫 문장은 예상 소요")
    errs += _none_errors(got)
    if got.get("사고") == CORE_NONE and any(k in got for k in ("안전", "끝 모름", "끝 모르는 제설", "확인 필요")):
        errs.append("안전 정보를 말한 뒤에 '확인된 사고나 눈길은 없습니다'라고 함")
    if not extra and not any(k in got for k in ("안전", "끝 모름", "끝 모르는 제설", "확인 필요", "사고", "자료 부족", "더 있음")):
        errs.append("안전 정보가 없으면 없다거나 확인하지 못했다고 말해야 함")
    m = ETA5.match(got.get("소요", "")) or ETA3.match(got.get("소요", ""))
    if m and not 2 <= to_min(m.group(2)) - to_min(m.group(1)) <= 30:
        errs.append("ETA 범위는 N보다 2~30분 큼 (3-D)")
    return errs


def _alt_errors(sents):
    """대안 경로 직접 요청(alt): 소요 1문장 + 제안 또는 없음 1문장."""
    if len(sents) != 2:
        return [f"대안 요청 응답은 2문장 (현재 {len(sents)})"]
    errs = []
    m = ALT_ETA.match(sents[0])
    if not m and sents[0] != FALLBACK_ETA:
        errs.append("1문장은 '지금 경로로는 약 [소요] 걸립니다.' 또는 소요 폴백")
    base = to_min(m.group(1)) if m else None
    s2 = sents[1]
    if s2 == ALT_NONE:
        if base is None:
            errs.append("비교 소요 없이 '10분 이상 빨라지는 길은 없습니다'라고 단정할 수 없음")
        return errs
    if s2 == ALT_UNKNOWN:
        return errs
    p = PROPOSAL.match(s2)
    if not p:
        errs.append(f"2문장은 제안 문장, '{ALT_NONE}', '{ALT_UNKNOWN}' 중 하나")
        return errs
    save = to_min(p.group(2))
    if base is None:
        errs.append("제안 조건 C 확인 불가: 같은 비교 결과의 현재 경로 소요가 없음")
        return errs
    if save < MIN_SAVE_MIN or save < base * MIN_SAVE_RATIO:
        errs.append(f"제안 조건 C 미충족: 단축 {save}분")
    if save >= base:
        errs.append("단축 시간이 현재 소요 이상 (불가능한 수치)")
    return errs


def _proposal_errors(p, mode, jam, cons, base_text, n_min):
    errs = []
    if mode != "route":
        errs.append("대안 제안은 route 모드에서만 가능")
    m = PROPOSAL.match(p)
    if not m:
        errs.append("제안 문장 형식 위반 (경로 비교 결과 [대안]로 가면 약 [소요] 빨라지는데 경로를 바꿀까요?)")
        return errs
    # 7-1 A. 필요성
    needed = jam >= 2 or cons >= 1 or (jam == 1 and re.search(rf"(원인은|경로에) [^.]*{ACCIDENT_KIND}", base_text.replace(NO_CAUSE, "")))
    if not needed:
        errs.append("제안 조건 A 미충족: 정체 2곳 이상, 정체 1곳+사고(고장차·낙하물 포함), 또는 공사 구간이 필요")
    # 7-1 C. 효과 (10분 이상, 5% 이상)
    save = to_min(m.group(2))
    if save < MIN_SAVE_MIN:
        errs.append(f"제안 조건 C 미충족: 단축 {save}분 < {MIN_SAVE_MIN}분")
    if n_min is None:
        errs.append("제안 조건 C 확인 불가: 현재 경로 소요(ETA)가 없음")
    else:
        if save < n_min * MIN_SAVE_RATIO:
            errs.append(f"제안 조건 C 미충족: 단축 {save}분 < 소요의 {int(MIN_SAVE_RATIO * 100)}%")
        if save >= n_min:
            errs.append("단축 시간이 현재 소요 이상 (불가능한 수치)")
    return errs


TIME_BAR = "🟥🟩⬜"


_AT = r"(?:(?:오전|오후) \d{1,2}시(?: \d{1,2}분)?|정오|자정|시각 미확인)"
SCREEN_JAM = re.compile(rf"^🚦 정체·서행: (?:((?:1km 이상은 )?없음 · )?(?:티맵|도로공사) {_AT} 자료|전광판 {_AT} 자료 · 티맵 {_AT} 자료에는 (?:1km 이상은 )?없음)(?: · .+(?:은|는) 자료 없음)?$")
SCREEN_VMS = "🚦 정체·서행: 전광판 "       # 정체가 전광판에만 있을 때
UNSURE_NOTE = "지나는 길인지 확인 필요"
OPEN_NOTE = "끝 확인 안 됨"
SCREEN_OMITTED = re.compile(r"^➕ 그 밖에 돌발 정보 (\d+)건 \(내용은 받지 못함\)$")


CORE_LEFT = re.compile(r"^➕ 그 밖에 (?:정체|서행|공사) \d+곳(?: · (?:서행|공사) \d+곳)*$")


def check_screen(md: str, decisions: dict = None) -> list:
    """앱 화면 형식(SKILL.md 3-F) 검사: 결론이 첫 줄, 표는 세 칸·여덟 줄까지, 막대는 네모 10개.
    decisions(엔진 판단)를 주면 안전 정보의 도로와 정체가 표에 빠짐없이 있는지도 본다."""
    errs = []
    blocks = md.strip().split("\n\n")
    if not re.match(rf"^\*\*🚗 {DUR} ~ {DUR}(?: · (?:오전|오후) \d{{1,2}}시(?: \d{{1,2}}분)? 무렵 도착)?\*\*$", blocks[0]):
        errs.append("첫 줄은 굵은 글씨의 소요와 도착")
    rows = [x for x in md.splitlines() if x.startswith("|")]
    if rows and len({x.count("|") for x in rows}) != 1:
        errs.append("표의 칸 수가 줄마다 다름")
    if rows and (rows[0].count("|") > 4 or len(rows) > 10):
        errs.append("표는 세 칸, 여덟 줄까지")
    for x in rows[2:]:
        if re.search(r"공사", x.split("|")[1]) and re.search(r"제설|눈길|살얼음", x):
            errs.append("제설·눈길을 공사로 적음")
        if re.search(r"눈길|살얼음", x.split("|")[1]) and x.split("|")[3:4] and x.split("|")[3].strip() == "작업 중":
            errs.append("눈길과 겹치지 않는 제설은 눈길이 아니라 제설로 적음")
    for b in blocks:
        n = sum(b.count(c) for c in TIME_BAR)
        if n and n != 10:
            errs.append(f"막대는 네모 10개 (현재 {n})")
        if not b.startswith("|") and "\n" in b:
            errs.append("줄 사이에 빈 줄이 없으면 붙어 보임")
    place = lambda rx: {x.split("|")[2].strip() for x in rows[2:] if re.search(rx, x.split("|")[1])}
    if place("눈길|살얼음") & place("제설"):
        errs.append("같은 구간을 눈길과 제설로 두 번 적음")
    kinds = [x.split("|")[1] for x in rows[2:]]
    # 종류가 먼저다. 지나는 순서는 같은 종류 안에서만 쓴다(3-F)
    rank = lambda x, k: (1 if UNSURE_NOTE in x else 0 if re.search("눈길|살얼음|안개|강풍|빗길|침수|제설|젖은 노면", k) else
                         4 if "정체" in k else 5 if "서행" in k else 6 if "공사" in k else 3 if re.search("고장차|낙하물", k) else 2)
    order = [rank(x, x.split("|")[1]) for x in rows[2:]]
    if order != sorted(order):
        errs.append("표가 종류 순서가 아님 (안전, 확인 필요, 사고, 고장차·낙하물, 정체, 서행, 공사 순. 지나는 순서는 같은 종류 안에서만)")
    if any(re.search("젖은 노면", x.split("|")[1]) and x.split("|")[3:4] != [" 얼 수 있음 "] for x in rows[2:]):
        errs.append("젖은 노면의 내용은 '얼 수 있음' (얼었다고 하지 않음)")
    if decisions and any("젖은 노면" in k for k in kinds) != bool(decisions.get("wet")):
        errs.append("젖은 노면은 얼 만큼 추울 때만, 눈길과 겹치지 않을 때만 적음")
    opens = [x for x in rows[2:] if OPEN_NOTE in x]
    if any(not x.split("|")[2].strip().endswith("부터") for x in opens):
        errs.append("끝을 모르는 눈길·제설의 위치는 '○○ 부근부터'")
    if any(re.search("눈길|살얼음|제설", x.split("|")[1]) and x.split("|")[2].strip().endswith("부터") and x not in opens for x in rows[2:]):
        errs.append(f"'부터'라고 적은 눈길·제설의 내용은 '{OPEN_NOTE}'")
    more = next((m for m in map(SCREEN_OMITTED.match, blocks) if m), None)
    told = [b[3:] for b in blocks if b.startswith("⚠️ ")]       # 자료가 모자라거나 오래됐다는 줄
    if any(x != LACK and not OLD.match(x) for x in told):
        errs.append("⚠️ 줄은 정해진 자료 부족·오래된 자료 문장만")
    if "✅" in md and (told or more):
        errs.append("자료가 모자라거나 오래됐거나 돌발이 더 있는데 '없습니다' 줄(✅)을 씀")
    if told and (len(told) > 1 or not blocks[1].startswith("⚠️ ")):
        errs.append("자료 부족은 첫 줄 바로 아래에 적음")
    if told and CAUSE_NONE2 in md:
        errs.append("자료 부족을 적었으면 '사고 정보는 확인되지 않았습니다'를 되풀이하지 않음")
    if any(x.count("|") == 4 and not x.split("|")[3].strip() and not re.search("정체|서행", x.split("|")[1]) for x in rows[2:]):
        errs.append("내용 칸이 비어 있음")
    if re.search(r"°C · 도착 (?!무렵)", md):
        errs.append("도착지 날씨는 '도착 무렵'이라고 밝힘")
    if "-0°C" in md:
        errs.append("-0°C가 아니라 0°C")
    if "✅" in md and rows:
        errs.append("표가 있는데 '없습니다' 줄(✅)을 씀")
    jam_rows = [x for x in rows if x.startswith(("| 🔴", "| 🟠"))]
    line = next((b for b in blocks if b.startswith("🚦")), None)
    if line and not SCREEN_JAM.match(line):
        errs.append("🚦 줄 형식이 다름 (어디 자료이고 몇 시 것인지)")
    if line and bool(re.match(r"🚦 정체·서행: (?:1km 이상은 )?없음 ·", line)) == bool(jam_rows):
        errs.append("🚦 줄이 표의 정체·서행과 어긋남")
    if line and line.startswith(SCREEN_VMS) and not any("전광판" in x for x in jam_rows):
        errs.append("🚦 줄에 전광판이라고 했는데 표에 전광판 정체가 없음")
    if line and "❔ 정체" in md:
        errs.append("정체를 확인하지 못했다면서 🚦 줄을 씀")
    if decisions:
        span = re.match(rf"^\*\*🚗 ({DUR}) ~ ({DUR})", blocks[0])
        if span and to_min(span.group(2)) - to_min(span.group(1)) != decisions.get("delay"):
            errs.append(f"소요의 폭이 지연표와 다름: {decisions.get('delay')}분이어야 함 (정체수 {decisions.get('jamAll')}, 전광판 정체 포함)")
        stem = lambda r: re.sub(r"(?:고속도로|선)$", "", r)          # 호남선, 호남고속도로 어느 쪽으로 적어도 같은 도로다
        has = lambda r, note: any(stem(r) in x and (note or re.search(r"눈길|살얼음|안개|강풍|빗길|침수|제설|사고|고장차|낙하물", x)) and
                                  (UNSURE_NOTE in x) == note for x in rows)
        errs += [f"표에 {r} 안전 정보 없음" for r in decisions.get("hazardRoads", []) if not has(r, False)]
        errs += [f"표에 {r} '확인 필요' 없음" for r in decisions.get("unsureRoads", []) if not has(r, True)]
        safe, want = sum(bool(re.search("눈길|살얼음|안개|강풍|빗길|침수|제설", x.split("|")[1])) and UNSURE_NOTE not in x for x in rows[2:]), decisions.get("hazard", 0)
        if safe < want and len(rows) < 10:
            errs.append(f"표에 빠진 안전 정보: {want}곳 가운데 {safe}곳만 있음")
        # 사고 자리의 돌발(보행자, 통제, 처음 보는 종류 포함)은 종류마다 수가 맞아야 한다
        named = lambda k: sum(x.split("|")[1].split()[-1:] == k.split()[-1:] and UNSURE_NOTE not in x for x in rows[2:])
        want_kinds = [k for _, k, _ in decisions.get("incidentRows", [])]
        if len(rows) < 10:
            errs += [f"표에 빠진 돌발: {k} {want_kinds.count(k)}곳 가운데 {named(k)}곳만 있음" for k in dict.fromkeys(want_kinds) if named(k) < want_kinds.count(k)]
        if safe and not want:
            errs.append("결과에 없는 눈길·살얼음 등을 적음")
        if (told or [None])[0] != decisions.get("notice"):
            errs.append("경고가 없는데 자료가 모자라거나 오래됐다고 함" if told and not decisions.get("notice") else
                        f"돌발 자료 경고와 다름: '{decisions['notice']}'이어야 함" if told else "돌발 자료가 모자라거나 오래됐다는 말이 없음")
        # 공사는 먼저 지나는 순서로, 알고 있는 차로와 함께. '부근'을 붙이고 안 붙인 것은 같은 곳으로 본다
        flat = lambda t: re.sub(r"부근|\s", "", t)
        want_work = [flat(loc) for loc, _ in decisions.get("workRows", [])]
        got_work = [(want_work.index(flat(x.split("|")[2])), x) for x in rows[2:] if "공사" in x.split("|")[1] and flat(x.split("|")[2]) in want_work]
        if [i for i, _ in got_work] != sorted(i for i, _ in got_work):
            errs.append("공사가 먼저 지나는 순서(fromKm)가 아님")
        if any(decisions["workRows"][i][1].removesuffix("작업 중").strip() not in x.split("|")[3] for i, x in got_work if x.count("|") > 3):
            errs.append("공사의 차로(갓길, 1차로)가 빠짐")
        if int(more.group(1) if more else 0) != decisions.get("omitted", 0):
            errs.append("싣지 않은 돌발 건수(eventsOmitted)가 다름")
        told = sum(UNSURE_NOTE not in x for x in opens)
        if told > decisions.get("open", 0) or (told < decisions.get("open", 0) and len(rows) < 10):
            errs.append(f"끝을 모르는 눈길·제설: {decisions.get('open', 0)}곳 가운데 {told}곳만 '{OPEN_NOTE}'")
        if any(UNSURE_NOTE in x for x in rows) and not decisions.get("unsureRoads"):
            errs.append("확인 필요 항목이 없는데 씀")
        known, want = decisions.get("segmentsKnown"), decisions.get("jam", 0) + decisions.get("slow", 0) + decisions.get("vmsJam", 0)
        if decisions.get("clear") and "✅" not in md:
            errs.append("표에 옮길 것이 없는데 '✅ 확인된 … 없습니다' 줄이 없음 (➕ 줄은 이 줄을 대신하지 않음)")
        km, dist = next((re.search(r"(?:^| · )(\d+)km(?: · |$)", b) for b in blocks[1:3] if "→" in b and "|" not in b or "까지" in b), None), decisions.get("distanceKm")
        if km and dist and abs(int(km.group(1)) - dist) > max(3, dist * 0.03):
            errs.append(f"거리가 계획과 다름: {dist}km여야 함 (다른 길로 조회했는지, 사용자가 말하지 않은 priority를 넣었는지 볼 것)")
        if decisions.get("core"):         # 짧은 답(3-G): 소요와 안전만, 뺀 것은 곳 수로 밝힌다
            left = next((b for b in blocks if b.startswith("➕") and not SCREEN_OMITTED.match(b)), None)
            if jam_rows or line or any(c in md for c in TIME_BAR) or any("공사" in k for k in kinds):
                errs.append("짧은 답에 정체·서행·공사 줄이나 막대를 씀")
            if (left is not None) != bool(want + decisions.get("work", 0)) or (left and not CORE_LEFT.match(left)):
                errs.append("짧은 답에서 뺀 정체·서행·공사를 곳 수로 밝히지 않음")
            hidden = {k for k, n in (("정체", decisions.get("jam", 0) + decisions.get("vmsJam", 0)), ("서행", decisions.get("slow", 0)), ("공사", decisions.get("work", 0))) if n}
            if left and set(re.findall(r"정체|서행|공사", left)) != hidden:
                errs.append(f"짧은 답에서 뺀 것의 종류가 다름: {', '.join(sorted(hidden))} (전광판에만 있는 정체도 센다)")
            if "없습니다" in "".join(x for x in blocks if x.startswith("✅")).replace("✅ 확인된 사고나 눈길이 없습니다.", ""):
                errs.append("짧은 답에서 뺀 것을 없다고 함")
            known, want, line = False, 0, None
        if line and decisions.get("vmsJam") and not decisions.get("jam", 0) + decisions.get("slow", 0) and not line.startswith(SCREEN_VMS):
            errs.append("전광판에만 정체가 있으면 🚦 줄은 '전광판 [시각] 자료 · 티맵 [시각] 자료에는 없음'")
        if len(jam_rows) < want and len(rows) < 10:
            errs.append(f"표에 빠진 정체·서행: {want}곳 가운데 {len(jam_rows)}곳만 있음")
        if bool(line) != bool(known):
            errs.append("정체를 확인하지 못했는데 🚦 줄을 씀" if line else "정체를 확인했는데 🚦 줄이 없음")
        elif known and (decisions.get("source") == "tmap") != ("티맵" in line):
            errs.append("🚦 줄의 출처가 다름")
    if re.search(r"^#|<[a-z]", md, re.M):
        errs.append("제목(#)이나 HTML 사용")
    if not re.match(r"(?:(?:오전|오후) \d{1,2}시(?: \d{1,2}분)? 조회|조회 시각 미확인)", blocks[-1]):
        errs.append("조회 시각 줄 뒤에 글이 더 있음" if any(re.match(r"(?:오전|오후) \d{1,2}시(?: \d{1,2}분)? 조회", b) for b in blocks) else "마지막 줄에 자료를 조회한 시각 없음")
    return errs + [f"금지 표현: {f}" for f in FORBIDDEN if f in md]


def check_evidence(text: str, proposal: str = None) -> list:
    """근거 안내(7-4) 검사. proposal을 주면 제안 문장의 단축 시간과 일치하는지도 본다."""
    s = text.strip()
    errs = _common(s)
    sents = _split(s)
    if len(sents) != 4:
        errs.append(f"근거 안내는 4문장 (현재 {len(sents)})")
        return errs
    if not EV1.match(sents[0]):
        errs.append("1문장: 근거 출처(ev planer 경로 비교 결과)와 기준 시각 필요")
    m = EV2.match(sents[1])
    if not m:
        errs.append("2문장 형식 위반 (현재 경로는 …이고 대안은 …이라 … 단축됩니다.)")
    else:
        cur, alt, diff = to_min(m.group(1)), to_min(m.group(2)), to_min(m.group(3))
        if cur - alt != diff:
            errs.append(f"2문장 수치 불일치: {cur}-{alt}≠{diff}")
        if proposal:
            pm = PROPOSAL.match(proposal.strip())
            if pm and to_min(pm.group(2)) != diff:
                errs.append("제안 문장의 단축 시간과 근거 안내가 다름")
    if not EV3.match(sents[2]):
        errs.append("3문장 형식 위반 (거리·통행료 차이)")
    if sents[3] != EV4:
        errs.append(f"4문장은 '{EV4}'")
    return errs


def check_followup(text: str) -> list:
    """후속 질문 답변(8절) 검사: 최대 3문장, 음성 표기·금지 표현, 미확인 상태를 사용 가능으로 말하지 않기."""
    s = text.strip()
    errs = _common(s)
    n = len(_split(s))
    if not 1 <= n <= 3:
        errs.append(f"후속 답변은 1~3문장 (현재 {n})")
    if "UNKNOWN" in s:
        errs.append("UNKNOWN을 그대로 말함 (상태는 확인되지 않았습니다.)")
    if re.search(r"(사용|이용) 가능", s) and "확인되지 않" in s:
        errs.append("미확인 상태를 사용 가능으로 안내함")
    return errs
