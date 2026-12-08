"""SKILL.md 3~5절 출력 규격 검사기. 금지 표현은 SKILL.md의 ```forbidden 블록에서 읽는다."""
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
FALLBACK_WEATHER = "날씨는 확인되지 않았습니다."
FALLBACK_SEG = {"route": "네비 색상은 확인되지 않았습니다.",
                "nearby": "주변 구간 정보는 확인되지 않았습니다."}
FALLBACK_ETA = "예상 소요는 확인되지 않았습니다."
NEARBY_S3 = "주변 15킬로미터 안의 정보입니다."
MARKUP = re.compile(r"[*#`•\U0001F300-\U0001FAFF☀-➿]|^\s*(-|\d+[.)])\s", re.M)
ROAD_SUFFIX = r"(고속도로|대로|순환로|로|길|대교|교|터널|IC|JC|나들목|분기점|선)"
NOT_ROAD = re.compile(r"^(도로|경로|대체로|별로|주로|새로|서로|바로|따로|우선|비교)$|(으로|므로|적으로)$")
WEATHER = re.compile(r"^날씨는 \S+( \S+)* 섭씨 (영하 )?\d+도입니다\.$")
ETA = re.compile(r"^예상 (\d+)분에서 (\d+)분 걸립니다\.$")
GOOD_ROAD = re.compile(r"^[가-힣A-Za-z0-9]+(은|는) 원활합니다\.$")


def _roads(s):
    out = []
    for w in re.findall(r"[가-힣A-Za-z0-9]+", s):
        w2 = re.sub(r"(은|는|이|가|에서|이고|이며|입니다|와|과)$", "", w)
        if len(w2) >= 2 and re.search(ROAD_SUFFIX + "$", w2) and not NOT_ROAD.search(w2):
            out.append(w2)
    return out


def check(text: str, mode: str) -> list:
    """위반 목록(빈 리스트면 통과). mode: route | nearby."""
    if mode not in MODES:
        raise ValueError(f"mode는 {MODES} 중 하나: {mode!r}")
    errs = []
    s = text.strip()
    if MARKUP.search(s):
        errs.append("마크다운/이모지/목록 사용")
    if re.search(r"\d\.\d", s):
        errs.append("소수점 숫자 (정수로 반올림)")
    sents = [x.strip() for x in re.findall(r"(?:[^.]|(?<=\d)\.(?=\d))+\.", s)]
    if re.sub(r"(?:[^.]|(?<=\d)\.(?=\d))+\.", "", s).strip():
        errs.append("마침표로 끝나지 않는 문장")
    for f in FORBIDDEN:
        if f in s:
            errs.append(f"금지 표현: {f}")
    if len(sents) != 3:
        errs.append(f"문장 수 {len(sents)} (3 필요)")
        return errs
    s1, s2, s3 = sents
    if s1 != FALLBACK_WEATHER and not WEATHER.match(s1):
        errs.append("1문장 형식 위반 (날씨는 [상태] 섭씨 [영하 ]N도입니다.)")
    if s2 != FALLBACK_SEG[mode]:
        if s2 in FALLBACK_SEG.values():
            errs.append("다른 모드의 폴백 문장")
        elif not any(k in s2 for k in ("정체", "서행", "원활")):
            errs.append("2문장에 정체/서행/원활 없음")
        elif not _roads(s2):
            errs.append("2문장에 도로명 없음")
        elif "원활" in s2 and not any(k in s2 for k in ("정체", "서행")) and not GOOD_ROAD.match(s2):
            errs.append("원활 문장은 '[도로명]은/는 원활합니다.' 형식")
    if mode == "route":
        m = ETA.match(s3)
        if s3 != FALLBACK_ETA and not m:
            errs.append("3문장이 ETA 형식 아님")
        elif m and int(m.group(1)) > int(m.group(2)):
            errs.append("ETA 범위 N > M")
    elif s3 != NEARBY_S3:
        errs.append(f"nearby 3문장은 '{NEARBY_S3}'")
    return errs
