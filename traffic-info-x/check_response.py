"""SKILL.md 출력 규격 검사기. 응답 문자열이 3문장 규칙을 지키는지 판정한다."""
import re

FORBIDDEN = ["전 구간 원활", "전구간 원활", "모든 구간", "이상 없", "이상 징후",
             "문제없", "확인 중", "우회"]
FALLBACK_NAV = "네비 색상은 확인되지 않았습니다"
FALLBACK_ETA = "예상 소요는 확인되지 않았습니다"
FALLBACK_WEATHER = "날씨는 확인되지 않았습니다"
MARKUP = re.compile(r"[*#`•\U0001F300-\U0001FAFF☀-➿]|^\s*[-\d]+[.)]\s", re.M)


def check(text: str, mode: str) -> list:
    """위반 목록(빈 리스트면 통과). mode: route | nearby."""
    errs = []
    s = text.strip()
    if MARKUP.search(s):
        errs.append("마크다운/이모지/목록 사용")
    sents = re.findall(r"[^.]+\.", s)
    if re.sub(r"[^.]+\.", "", s).strip():
        errs.append("마침표로 끝나지 않는 문장")
    sents = [x.strip() for x in sents]
    if len(sents) != 3:
        errs.append(f"문장 수 {len(sents)} (3 필요)")
        return errs
    s1, s2, s3 = sents
    if not s1.startswith("날씨는"):
        errs.append("1문장이 '날씨는'으로 시작하지 않음")
    elif FALLBACK_WEATHER not in s1 and not re.search(r"섭씨 -?\d+도입니다", s1):
        errs.append("1문장에 '섭씨 N도입니다' 없음")
    if FALLBACK_NAV not in s2 and not any(k in s2 for k in ("정체", "서행", "원활")):
        errs.append("2문장에 정체/서행/원활 없음")
    if FALLBACK_NAV not in s2 and not re.search(r"[가-힣0-9]+(로|길|선|대교|고속도로|도로|터널|IC|JC)", s2):
        errs.append("2문장에 도로명 없음")
    if mode == "route":
        if FALLBACK_ETA not in s3 and not re.search(r"예상 \d+분에서 \d+분 걸립니다", s3):
            errs.append("3문장이 ETA 형식 아님")
    elif "주변" not in s3:
        errs.append("nearby 3문장에 '주변' 없음")
    for f in FORBIDDEN:
        if f in s:
            errs.append(f"금지 표현: {f}")
    return errs
