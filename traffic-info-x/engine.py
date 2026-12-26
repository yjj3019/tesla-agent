#!/usr/bin/env python3
"""교통 브리핑 엔진: ev planer 도구 결과(JSON)를 받아 판단과 음성 브리핑을 결정적으로 만든다.

SKILL.md 2~7절의 규칙(경로 필터, 신선도, 등급, 소요 범위, 형식 선택, 대안 제안 조건)을 코드로 옮긴 것이다.
같은 입력이면 항상 같은 결과가 나오므로 LLM이 규칙을 놓치는 일을 줄이고, 평가의 기준값(oracle)으로도 쓴다.
표준 라이브러리만 쓰며 네트워크 호출을 하지 않는다. 도구 호출은 에이전트(Grok)가 하고, 이 엔진은 결과만 읽는다.

사용:
    python3 engine.py bundle.json            # 브리핑 문장만
    python3 engine.py bundle.json --screen   # 앱 화면용 Markdown(route)
    python3 engine.py bundle.json --json     # 판단 근거를 포함한 JSON
    cat bundle.json | python3 engine.py -     # 표준 입력

번들(bundle) 형식은 references/engine.md 참고. 필드 이름은 highway_ev_mcp 서버의
실제 응답(2026-12-24 이후 형식)을 따른다. highway_plan_route는 detail=full로 부른 결과를 넣는다.
"""
import json
import re
import sys
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))

# ── 임계값 (SKILL.md·details.md와 같은 값. 바꾸면 문서도 함께 바꾼다) ─────────────────────────
LONG_MIN = 90                 # 분. 이상이고 구간 정보가 있으면 장거리 형식
FRESH_SEGMENT_MIN = 30        # 정체·서행 등급의 신선도
FRESH_WARNED_MIN = 20         # 정체 결과에 dataWarning이 붙었을 때의 신선도(서버가 원천 멈춤으로 보는 기준과 같다)
FRESH_CAUSE_MIN = 60          # 사고·공사 원인의 신선도(수집 시각 기준)
JAM_SPEED_KMH = 30            # 도로공사 정체 콘존: 이 속도 이하면 정체, 넘으면 서행
CLOSURE_SPEED_KMH = 5         # 이 속도 이하이고 교통량 0이면 통제 의심(원인 불명)
DELAY_TABLE = {"plain": 2, "slow_or_work": 3, "jam1": 8, "jam2": 15}
MAX_DELAY_MIN = 30
MIN_SAVE_MIN = 10             # 대안 제안 최소 단축(분)
MIN_SAVE_RATIO = 0.05         # 대안 제안 최소 단축 비율
NEARBY_KM = 5                 # highway_get_local_traffic 반경 상한(킬로미터)
LOW_SOC_PCT = 15              # 도착 예상 잔량 경고 기준(%)
SYL_PER_SEC = 5.5             # 낭독 시간 추정(simulate.py와 같은 가정)
PAUSE_SEC = 0.4
BUDGET_SEC = {"short": 15, "long": 35}
LIMITS = {"short": 3, "long_jam": 5, "long_slow": 3, "long_work": 3, "cause": 3, "vms": 3, "hazard": 2, "unsure": 2}
UNSURE_KM = 10                # 지나는지 모르는 노선의 눈길: 경로 기준점에서 이보다 멀면 자리를 말하지 않는다
ACCIDENT_KO = {"사고": "사고", "고장차량": "고장차", "낙하물": "낙하물", "통제": "통제"}      # 도구의 type → 말할 이름
# 노면·기상 위험. 공사·사고가 아니라 안전 정보로 따로 말한다(문구에서 찾고, 위에서부터 먼저 맞는 것)
HAZARDS = (("살얼음", r"살얼음|결빙|빙판|블랙\s*아이스"), ("눈길", r"눈길|적설|강설|대설|폭설"), ("안개", r"안개"),
           ("강풍", r"강풍|돌풍"), ("빗길", r"빗길|강우|호우|폭우"), ("침수", r"침수"))
SNOW_WORK = r"제설|예비\s*살포|제빙|염화칼슘"      # type은 공사로 오지만 도로 공사가 아니다
WORK_TYPE = "공사"
PROVIDER_KO = {"kakao": "카카오", "tmap": "티맵", "osrm": "추정"}
END_COORDS = {"부산": (35.18, 129.08), "서울": (37.57, 126.98), "인천": (37.46, 126.71), "강릉": (37.75, 128.90),
              "목포": (34.81, 126.39), "춘천": (37.88, 127.73), "창원": (35.23, 128.68), "양평": (37.49, 127.49)}
VMS_ROADS = 4                 # 전광판 문구를 조회할 노선 수 상한
CONGESTION_PAGE = 50          # highway_get_congestion 한 번에 받을 최대 건수(도구 상한). 기본값 20은 전국 결과가 잘린다
# 노선의 기점·종점 도시. 정체 항목의 '기점 방향/종점 방향'을 휴게소 진행 방향(예: 부산)과 맞추는 데 쓴다.
# 노선명에 '(순천-부산)'처럼 구간이 적혀 있으면 그 값을 먼저 쓴다. 표에 없는 노선은 방향으로 거르지 않는다.
ROAD_ENDS = {"경부": ("부산", "서울"), "영동": ("인천", "강릉"), "서해안": ("목포", "서울"),
             "중앙": ("부산", "춘천"), "중부내륙": ("창원", "양평")}

# 두 노선이 만나는 분기점. 경로가 한 노선에서 다른 노선으로 이어지면 이 분기점을 지난다(전광판 지명 확인용)
JUNCTIONS = {("경부", "영동"): "신갈", ("영동", "중부내륙"): "여주", ("영동", "중부"): "호법", ("영동", "중앙"): "만종",
             ("경부", "상주영천"): "영천", ("경부", "중부"): "남이", ("경부", "호남지선"): "회덕", ("경부", "평택제천"): "안성",
             ("경부", "중부내륙"): "김천", ("영동", "서해안"): "안산", ("경부", "수도권제1순환"): "판교",
             ("중부내륙", "상주영천"): "상주", ("경부", "신대구부산"): "동대구", ("경부", "중앙"): "금호"}
# 주요 노선의 지명을 기점 쪽부터 늘어놓은 순서. references/vms-fallback.md의 places 표와 같아야 한다(engine_test.py가 대조). 거리는 없고 '두 지명 사이에 있는가'만 본다(전광판 지명 확인용)
ROAD_ORDER = {
    "경부": ("구서", "노포", "양산", "통도사", "서울산", "언양", "활천", "경주", "건천", "영천", "경산", "동대구", "북대구", "금호", "칠곡물류",
             "왜관", "남구미", "구미", "김천", "추풍령", "황간", "영동", "금강", "옥천", "비룡", "대전", "회덕", "신탄진", "죽암", "남이", "청주",
             "옥산", "목천", "독립기념관", "천안", "북천안", "입장", "안성", "오산", "기흥", "수원", "신갈", "죽전", "판교", "달래내", "서울만남",
             "양재", "서초", "반포"),
    "영동": ("월곶", "군자", "서안산", "안산", "둔대", "군포", "부곡", "북수원", "동수원", "신갈", "마성", "용인", "양지", "덕평", "호법", "이천",
             "여주", "문막", "만종", "원주", "새말", "둔내", "면온", "평창", "속사", "진부", "대관령", "강릉"),
    "중부내륙": ("내서", "칠원", "칠서", "남지", "영산", "창녕", "현풍", "고령", "성주", "남김천", "김천", "선산", "상주", "북상주", "점촌함창", "문경",
                 "문경새재", "연풍", "괴산", "충주", "북충주", "중앙탑", "노은", "감곡", "여주", "서여주", "양평"),
    "서해안": ("목포", "무안", "함평", "영광", "고창", "줄포", "부안", "서김제", "군산", "서천", "춘장대", "무창포", "대천", "광천", "홍성", "해미",
               "서산", "당진", "송악", "행담도", "서평택", "발안", "비봉", "매송", "안산", "조남", "목감", "일직", "금천"),
    "중앙": ("금호", "다부", "가산", "군위", "의성", "남안동", "서안동", "예천", "영주", "풍기", "단양", "북단양", "남제천", "제천", "신림",
             "남원주", "만종", "북원주", "횡성", "홍천", "춘천"),
}
JAM_UNKNOWN = "정체 정보는 확인되지 않았고 "       # 정체 목록을 쓸 수 없을 때 공사·전광판 문장 앞에 붙인다

FALLBACK_WEATHER = "날씨는 확인되지 않았습니다."
FALLBACK_SEG = {"route": "정체 정보는 확인되지 않았습니다.", "nearby": "주변 구간 정보는 확인되지 않았습니다."}
FALLBACK_ETA = "예상 소요는 확인되지 않았습니다."
ALT_NONE = "경로 비교 결과 10분 이상 빨라지는 길은 없습니다."      # 비교는 됐고 모든 대안이 단축 부족(C)일 때만
ALT_UNKNOWN = "더 빠른 대안 경로는 확인되지 않았습니다."          # 비교 결과가 없거나 근거가 부족할 때
NEARBY_S3 = f"주변 {NEARBY_KM}킬로미터 안의 정보입니다."
NO_CAUSE = "확인된 사고나 공사는 없습니다."
CAUSE_UNKNOWN = "사고 정보는 확인되지 않았습니다."
HEAD_NONE = "고속도로에 확인된 정체나 서행 구간은 없습니다."      # 정체 목록은 고속도로 콘존만 담는다


# ── 공통 유틸 ─────────────────────────────────────────────────────────────────────────────
def josa(word, pair=("은", "는")):
    """받침 여부로 조사를 고른다. pair=(받침 있음, 없음)."""
    if not word:
        return pair[0]
    c = ord(word[-1]) - 0xAC00
    if 0 <= c < 11172:
        return pair[1] if c % 28 == 0 else pair[0]
    return pair[0] if word[-1].isdigit() else pair[1]


def josa_ro(word):
    """'로/으로': 받침이 없거나 ㄹ 받침이면 '로'."""
    c = ord(word[-1]) - 0xAC00 if word else -1
    if 0 <= c < 11172 and c % 28 not in (0, 8):
        return "으로"
    return "로"


def spoken(text):
    """음성에 맞게 표기를 바꾼다: 괄호 내용 제거, IC·JC·TG를 우리말로, 기호 제거."""
    t = str(text or "")
    for mark, word in (("(휴)", " 휴게소 "), ("(분)", " 분기점 "), ("(요)", " 요금소 ")):   # 도로공사 문자의 줄임 표기
        t = t.replace(mark, word)
    t = re.sub(r"\([^)]*\)|（[^）]*）|\[[^]]*\]", "", t)
    t = re.sub(r"\s*IC\b|IC(?=\s|$|-)", " 나들목", t)
    t = re.sub(r"\s*JC\b|JC(?=\s|$|-)", " 분기점", t)
    t = re.sub(r"\s*TG\b|TG(?=\s|$|-)", " 요금소", t)
    t = re.sub(r"[-~/·]", " ", t)
    t = re.sub(r"[^\w\s가-힣,]", "", t)
    return re.sub(r"\s+", " ", t).strip()


ROAD_NUMBERS = {"1": "경부", "15": "서해안", "45": "중부내륙", "50": "영동", "55": "중앙"}


def road_key(name):
    """도로명 비교용 키: '경부고속도로'와 '경부선', '45번 고속도로'와 '중부내륙선'을 같은 노선으로 본다."""
    n = re.sub(r"\([^)]*\)|\s", "", str(name or ""))
    m = re.match(r"^(\d+)번(.*)$", n)
    if m:                               # 단속 카메라 자료의 '45번 고속도로', '45번 중부내륙고속도로'
        rest = re.sub(r"(고속도로|고속국도|고속)$", "", m.group(2))
        n = rest or ROAD_NUMBERS.get(m.group(1), "")
    n = re.sub(r"(고속도로|고속국도|고속)(?=지선$|$)", "", n)
    return n if n.endswith("지선") else re.sub(r"선$", "", n)     # 중부내륙지선은 중부내륙선과 다른 길이다


def fmt_dur(minutes):
    minutes = int(round(minutes))
    if minutes < 60:
        return f"{minutes}분"
    h, m = divmod(minutes, 60)
    return f"{h}시간 {m}분" if m else f"{h}시간"


def fmt_clock(dt):
    h, m = dt.hour, dt.minute
    ampm = "오전" if h < 12 else "오후"
    h12 = h % 12 or 12
    return f"{ampm} {h12}시 {m}분" if m else f"{ampm} {h12}시"


def parse_time(value):
    """시각 문자열 → (datetime KST, 정밀도 분). 모르면 (None, None).
    서버는 'YYYY-MM-DDTHH:MM'(한국 시각)으로 준다. 시 단위 값(YYYYMMDDHH)도 읽을 수 있게 정밀도를 함께 돌려준다."""
    if value in (None, ""):
        return None, None
    s = str(value).strip()
    if re.match(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}", s):
        try:
            dt = datetime.fromisoformat(s.replace("Z", "+00:00").replace(" ", "T"))
        except ValueError:
            return None, None
        return (dt.replace(tzinfo=KST) if dt.tzinfo is None else dt.astimezone(KST)), 1
    d = re.sub(r"\D", "", s)
    fmts = {14: ("%Y%m%d%H%M%S", 1), 12: ("%Y%m%d%H%M", 1), 10: ("%Y%m%d%H", 60)}
    if len(d) not in fmts:
        return None, None
    fmt, prec = fmts[len(d)]
    try:
        return datetime.strptime(d, fmt).replace(tzinfo=KST), prec
    except ValueError:
        return None, None


def age_ok(value, now, limit_min):
    """관측 시각이 limit 안이면 True. 시 단위 값은 그 시간대 끝을 관측 시각으로 본다. 시각을 모르면 False."""
    dt, prec = parse_time(value)
    if dt is None or now is None:
        return False
    observed_end = dt + timedelta(minutes=prec if prec and prec > 1 else 0)
    age = (now - observed_end).total_seconds() / 60
    return -5 <= age <= limit_min or (prec == 60 and dt <= now <= observed_end)


def syllables(text):
    return len(re.findall(r"[가-힣]", text)) + 2 * len(re.findall(r"\d+", text))


def read_secs(sentences):
    return sum(syllables(s) for s in sentences) / SYL_PER_SEC + PAUSE_SEC * len(sentences)


def _ok(result):
    """도구 결과가 실제로 받은 값인지(실패·빈 값이 아닌지). 도구 오류는 글로 오므로 dict가 아니다."""
    return isinstance(result, dict) and not result.get("error")


def _collection_ok(result):
    """수집이 정상인지. 서버는 정상일 때만 checkedAt을, 실패·지연이면 dataWarning을 준다."""
    return _ok(result) and not result.get("dataWarning") and bool(result.get("checkedAt"))


# ── 수집 결과 해석 ─────────────────────────────────────────────────────────────────────────
def weather_phrase(w):
    """weather_get_forecast 결과(tempC, sky) → '맑음 섭씨 14도'. null이면 '모름'이라 쓰지 않는다."""
    if not _ok(w) or w.get("tempC") is None:
        return None
    label = spoken(w.get("sky") or "") or None
    if not label or not w.get("issuedAt"):   # 발표 시각을 모르면 언제 값인지 알 수 없다
        return None
    t = int(round(float(w["tempC"])))
    temp = f"섭씨 영하 {abs(t)}도" if t < 0 else f"섭씨 {t}도"
    return f"{label} {temp}"


def _expressway(name):
    n = re.sub(r"\([^)]*\)|\s", "", str(name or ""))
    return bool(re.search(r"(고속도로|고속국도|선|지선)$", n)) or bool(re.match(r"^\d+번", n))


def _cameras(plan):
    """경로상 단속 카메라 중 반대 방향 의심이 아닌 것(출발점부터). detail=full로 부른 계획에만 items가 있다."""
    items = ((plan or {}).get("cameras") or {}).get("items") or []
    cams = [c for c in items if c.get("road") and not c.get("maybeOpposite")]
    return sorted(cams, key=lambda c: c.get("km") or 0)


def route_roads(bundle):
    """경로가 지나는 노선 {키: 부를 이름}과 주요 도로. 번들의 routeRoads(내비 경로), 단속 카메라의 road,
    충전 정류장의 route를 합친다. 지나는 휴게소(stops)의 route는 옆으로 스치는 노선이 섞이므로
    카메라에서 노선을 못 얻었거나 카메라 목록이 잘렸을 때만 쓴다."""
    plan = bundle.get("plan") or {}
    cams = [c for c in _cameras(plan) if _expressway(c["road"])]
    camera_info = plan.get("cameras") or {}
    cut = (camera_info.get("total") or 0) > len(camera_info.get("items") or [])
    names = list(bundle.get("routeRoads") or []) + [c["road"] for c in cams]
    names += [s["route"] for s in plan.get("chargingStops") or [] if s.get("route")]
    if not cams or cut:
        names += [s["route"] for s in plan.get("stops") or [] if s.get("route")]
    keys, order = {}, []
    for n in names:
        k = road_key(n)
        if not k:
            continue
        if k not in keys or re.match(r"^\d", keys[k]):   # '45번 고속도로'보다 이름 있는 표기를 쓴다
            keys[k] = spoken(re.sub(r"^\d+번\s*", "", str(n))) or spoken(n)
        if k not in order:
            order.append(k)
    # 주요 도로: 정류장 또는 카메라가 가장 많이 걸친 노선
    counts = {}
    for k in [road_key(s.get("route")) for s in plan.get("stops") or []] + [road_key(c["road"]) for c in cams]:
        if k in keys:
            counts[k] = counts.get(k, 0) + 1
    main = max(counts, key=counts.get) if counts else (order[0] if order else None)
    return keys, main


def city_roads(plan):
    """경로가 지나는 도시 도로 {키: 이름}(카메라 기준). 올림픽대로 같은 도로의 공사·사고를 거르는 데만 쓴다."""
    return {road_key(c["road"]): spoken(c["road"]) for c in _cameras(plan) if not _expressway(c["road"])}


def _km(a, b):
    """두 (위도, 경도) 사이 거리(킬로미터, 평면 근사)."""
    dy = (a[0] - b[0]) * 111.0
    dx = (a[1] - b[1]) * 111.0 * 0.82
    return (dx * dx + dy * dy) ** 0.5


def along_km(plan, lat, lng, max_km=5):
    """좌표에서 가장 가까운 경로상 기준점(카메라·정류장)의 출발점부터 거리(킬로미터). 멀면 None."""
    if lat is None or lng is None:
        return None
    pts = sorted(((c["km"], c["lat"], c["lng"]) for c in _cameras(plan) + ((plan or {}).get("chargingStops") or [])
                  if None not in (c.get("km"), c.get("lat"), c.get("lng"))), key=lambda p: p[0])
    here = (lat, lng)
    near = min(((_km(here, p[1:]), p[0]) for p in pts), default=None)
    if near and near[0] <= max_km:
        return int(round(near[1]))
    # 기준점이 드물면 이웃한 두 기준점 사이(60킬로미터 이내)에 있을 때만 거리 비율로 어림한다
    best = None
    for a, b in zip(pts, pts[1:]):
        da, db, ab = _km(here, a[1:]), _km(here, b[1:]), _km(a[1:], b[1:])
        off = da + db - ab
        if 0 < b[0] - a[0] <= 60 and off <= max_km and (best is None or off < best[0]):
            best = (off, a[0] + (b[0] - a[0]) * da / (da + db))
    return int(round(best[1])) if best else None


def _place(text):
    """'신갈분기점부근' → '신갈 분기점'. '부근'은 loc_phrase가 필요할 때만 붙인다."""
    t = re.sub(r"\s*부근$", "", spoken(text))
    return re.sub(r"(?<=[가-힣])\s*(분기점|나들목|휴게소|요금소|터널)$", r" \1", t).strip()


def zone_location(conzone):
    """'신탄진IC-남청주IC' → ('신탄진 나들목', '남청주 나들목')."""
    parts = [_place(p) for p in re.split(r"\s*[-~→]\s*", str(conzone or "")) if p.strip()]
    parts = [p for p in parts if p]
    return tuple(parts[:2]) if parts else ()


def loc_phrase(points):
    if len(points) >= 2 and points[0] != points[-1]:
        return f"{points[0]}에서 {points[-1]} 구간"
    if points:
        p = points[0]
        return p if re.search(r"부근|구간|방향", p) else f"{p} 부근"
    return ""


def road_ends(name):
    """노선명 → (기점 도시, 종점 도시) 또는 None."""
    m = re.search(r"\(([가-힣]+)\s*[-~]\s*([가-힣]+)\)", str(name or ""))
    if m:
        return m.group(1), m.group(2)
    return ROAD_ENDS.get(road_key(name))


def _dir_of(direction, ends):
    """'기점 방향'·'종점 방향'·'부산방향'·'부산' → '기점' 또는 '종점'. 모르면 None."""
    d = re.sub(r"\s", "", str(direction or ""))
    if "기점" in d:
        return "기점"
    if "종점" in d:
        return "종점"
    city = d.replace("방향", "")
    if ends and city:
        if city == ends[0]:
            return "기점"
        if city == ends[1]:
            return "종점"
    return None


def route_dirs(bundle):
    """노선 키 → 진행 방향('기점'/'종점'). 계획의 휴게소·충전 정류장 direction(예: 부산)에서 얻는다.
    한 노선에서 두 방향이 섞이거나 모르면 그 노선은 빼서 방향으로 거르지 않는다."""
    plan = bundle.get("plan") or {}
    seen = {}
    for key in ("stops", "chargingStops"):
        for st in plan.get(key) or []:
            d = _dir_of(st.get("direction"), road_ends(st.get("route")))
            k = road_key(st.get("route"))
            if k and d:
                seen.setdefault(k, set()).add(d)
    # 카메라 순서(출발점부터)로 노선별 진행 방향을 본다: 기점 도시에 가까워지면 기점 방향
    by_road = {}
    for c in _cameras(plan):
        k = road_key(c["road"])
        if k in ROAD_ENDS and c.get("lat") is not None:
            by_road.setdefault(k, []).append(c)
    for k, cs in by_road.items():
        if k in seen or len(cs) < 2 or (cs[-1].get("km") or 0) - (cs[0].get("km") or 0) < 5:
            continue
        start = END_COORDS.get(ROAD_ENDS[k][0])
        if not start:
            continue
        d0 = _km((cs[0]["lat"], cs[0]["lng"]), start)
        d1 = _km((cs[-1]["lat"], cs[-1]["lng"]), start)
        if abs(d1 - d0) >= 3:
            seen[k] = {"기점" if d1 < d0 else "종점"}
    return {k: next(iter(v)) for k, v in seen.items() if len(v) == 1}


def _complete(res):
    """한 번의 정체 조회 결과가 잘리지 않았는지(수집 ok, 다음 쪽 없음)."""
    if not (_ok(res) and _collection_ok(res)):
        return False
    return not _truncated(res)


def _truncated(res):
    """목록이 다음 쪽으로 이어지는지. 수집 실패와 달리 노선별로 다시 부르면 채울 수 있다."""
    return _ok(res) and res.get("nextOffset") is not None


def _measured_ok(res, now):
    """정체 목록의 관측 시각이 쓸 만큼 최근인지. 원천이 멈춰 있으면 노선별로 다시 불러도 같은 값이다."""
    return age_ok(res.get("measuredAt"), now, FRESH_WARNED_MIN if res.get("dataWarning") else FRESH_SEGMENT_MIN)


def congestion_sources(bundle):
    """[(노선 키 또는 None=전국, 결과)]. congestion은 전국, congestionByRoad는 {노선명: 결과}."""
    out = [(None, bundle.get("congestion"))] if bundle.get("congestion") is not None else []
    for name, res in (bundle.get("congestionByRoad") or {}).items():
        out.append((road_key(name), res))
    return out


def coverage(bundle, roads):
    """경로 노선마다 정체 목록이 빠짐없이 왔는지. 반환: (모두 덮였는지, 덮이지 않은 노선 키 목록)."""
    srcs = congestion_sources(bundle)
    # 전국 결과가 0건이고 measuredAt도 없으면 확인하지 못한 것으로 본다(2026-12-27 전광판에 정체가 떠 있는데도 경고 없이 0건이 왔다)
    national = any(k is None and _complete(r) and (r.get("items") or r.get("measuredAt")) for k, r in srcs)
    missing = [k for k in roads
               if not national and not any(sk and (k.startswith(sk) or sk.startswith(k)) and _complete(r)
                                           for sk, r in srcs)]
    return (bool(roads) and not missing), missing


def congestion_items(bundle, now, roads):
    """highway_get_congestion → 경로 위·진행 방향·신선한 정체/서행 항목. 이어진 콘존은 하나로 합친다."""
    srcs = [r for _, r in congestion_sources(bundle) if _ok(r)]
    dropped = {"stale": 0, "offRoute": 0, "closure": 0, "opposite": 0}
    if not srcs:
        return None, dropped
    if not roads:                       # 경로 노선을 모르면 경로 위인지 판단할 수 없다
        return None, dropped
    dirs = route_dirs(bundle)
    raw, seen = [], set()
    for res, it in ((r, x) for r in srcs for x in r.get("items") or []):
        uid = (it.get("road"), it.get("section"), it.get("direction"))
        if uid in seen:                 # 전국 조회와 노선별 재조회에 같은 항목이 겹친다
            continue
        seen.add(uid)
        k = road_key(it.get("road"))
        if k not in roads:
            dropped["offRoute"] += 1
            continue
        want = dirs.get(k)
        got = _dir_of(it.get("direction"), road_ends(it.get("road")))
        if want and got and want != got:
            dropped["opposite"] += 1    # 반대 차로의 정체는 이 경로와 관계없다
            continue
        if not _measured_ok(res, now):
            dropped["stale"] += 1
            continue
        speed = it.get("speedKmh")
        if speed is None:
            continue
        if speed <= CLOSURE_SPEED_KMH and not it.get("trafficAmount"):
            dropped["closure"] += 1     # 통제·공사일 수 있으나 원인을 알 수 없다 → 이벤트로만 말한다
            continue
        pts = zone_location(it.get("section"))
        if not pts:
            continue
        raw.append({"key": k, "road": roads[k], "dir": it.get("direction") or "", "points": list(pts),
                    "speed": int(speed), "grade": "정체" if speed <= JAM_SPEED_KMH else "서행"})
    merged = []
    for it in raw:                      # 같은 노선·방향·등급에서 끝점과 시작점이 이어지면 합친다
        for m in merged:
            if (m["key"], m["dir"], m["grade"]) == (it["key"], it["dir"], it["grade"]):
                if m["points"][-1] == it["points"][0]:
                    m["points"] = m["points"] + it["points"][1:]
                    m["speed"] = min(m["speed"], it["speed"])
                    break
                if it["points"][-1] == m["points"][0]:
                    m["points"] = it["points"] + m["points"][1:]
                    m["speed"] = min(m["speed"], it["speed"])
                    break
        else:
            merged.append(dict(it))
    kept = []                           # 반대 방향 같은 구간(지점이 이미 말한 구간 안에 있음)은 한 번만 말한다
    for m in sorted(merged, key=lambda x: -len(x["points"])):
        if any(k["key"] == m["key"] and set(m["points"]) <= set(k["points"]) for k in kept):
            continue
        kept.append(m)
    out = [{**m, "loc": loc_phrase(m["points"]), "text": f"{m['road']} {loc_phrase(m['points'])}"}
           for m in sorted(kept, key=lambda x: x["speed"])]
    return out, dropped


# ── 전광판 문구 (정체 목록을 쓸 수 없을 때만) ─────────────────────────────────────────────────
def vms_fresh(res, now):
    """전광판 결과를 받은 때가 최근인지. 항목마다 시각이 없으므로 checkedAt, 수집이 실패했으면 dataWarning에 적힌
    마지막 성공 시각을 본다. 둘 다 없으면 언제 떠 있던 문구인지 몰라 쓰지 않는다."""
    if not _ok(res):
        return False
    m = re.search(r"마지막 성공 (\d{4}-\d{2}-\d{2}T\d{2}:\d{2})", str(res.get("dataWarning") or ""))
    return age_ok(m.group(1) if m else res.get("checkedAt"), now, FRESH_WARNED_MIN)


def _core(name):
    """지명 비교용: 시설을 뜻하는 꼬리와 '부근'을 뗀다."""
    n = re.sub(r"\s|부근$", "", spoken(name))
    return re.sub(r"(하이패스)?(나들목|분기점|휴게소|졸음쉼터|영업소|요금소|만남의광장|터널)+(영업소)?$", "", n)


def _near_city(point, city, max_km=20):
    return bool(city in END_COORDS and point and point.get("lat") and _km((point["lat"], point["lng"]), END_COORDS[city]) <= max_km)


def route_segments(plan, roads, dirs, ends_named=(None, None)):
    """경로를 한 노선으로 이어 달리는 구간으로 나눠 [{key, dir, places}]를 돌려준다. places는 그 구간에서 지나는 지명(지나는 순서).
    전광판 문구에는 좌표가 없어, 경로가 그 노선의 일부만 지날 때(서울에서 신갈까지만 경부선) 천안 정체를 거르려면 필요하다.
    구간의 끝은 노선이 바뀌는 분기점(JUNCTIONS), 출발지·도착지가 노선 끝 도시면 그쪽 끝, 이름(ends_named)이
    지명으로 시작하면(대전역 → 대전) 그 지명, 모두 모르면 카메라 위치 설명과
    지나는 휴게소 이름으로 잡는다. ROAD_ORDER에 없는 노선과 끝이나 방향을 모르는 구간은 뺀다."""
    cams = sorted((c for c in ((plan or {}).get("cameras") or {}).get("items") or [] if c.get("km") is not None),
                  key=lambda c: c["km"])
    runs = []
    for c in cams:
        k = road_key(c.get("road"))
        if k not in roads:
            continue
        if not runs or runs[-1]["key"] != k:
            runs.append({"key": k, "from": c["km"], "to": c["km"], "names": set()})
        runs[-1]["to"] = c["km"]
        for n in re.findall(r"([가-힣]{2,})\s*(?:IC|ic|JC|jc|나들목|분기점|휴게소|졸음쉼터|영업소)", str(c.get("place") or "")):
            runs[-1]["names"].add(_core(n))
    for st in ((plan or {}).get("stops") or []) + ((plan or {}).get("chargingStops") or []):
        km, own = st.get("km"), road_key(st.get("route")) if st.get("route") else None
        for r in runs:                  # 노선이 적힌 정류장은 넓게, 안 적힌 정류장은 그 구간 카메라에서 10킬로미터 안만
            pad = 30 if own == r["key"] else 10
            if km is not None and own in (None, r["key"]) and r["from"] - pad <= km <= r["to"] + pad:
                r["names"].add(_core(st.get("name")))
    out = []
    for i, r in enumerate(runs):
        order = ROAD_ORDER.get(r["key"])
        if not order:
            continue
        ends = []                       # [들어간 곳, 나온 곳]의 order 안 위치
        for j, point, called in ((i - 1, cams[0], ends_named[0]), (i + 1, cams[-1], ends_named[1])):
            if 0 <= j < len(runs):
                pair = (r["key"], runs[j]["key"])
                name = JUNCTIONS.get(pair) or JUNCTIONS.get(pair[::-1])
                ends.append(order.index(name) if name in order else None)
            else:
                first, last = ROAD_ENDS.get(r["key"], (None, None))
                first = None if r["key"] == "중앙" else first       # 지명표가 부산이 아니라 금호에서 시작한다
                ends.append(0 if _near_city(point, first) else len(order) - 1 if _near_city(point, last) else
                            next((n for n, x in enumerate(order) if str(called or "").startswith(x)), None))
        want = dirs.get(r["key"])
        at = [n for n, x in enumerate(order) if any(len(y) >= 2 and (y == x or y.startswith(x)) for y in r["names"])]
        if None in ends:
            at += [e for e in ends if e is not None]
            if not at or not want:
                continue
            ends = [max(at), min(at)] if want == "기점" else [min(at), max(at)]
        got = "종점" if ends[1] > ends[0] else "기점"
        if ends[0] == ends[1] or (want and want != got):
            continue
        lo, hi = sorted(ends)
        places = order[lo:hi + 1]
        out.append({"key": r["key"], "dir": got, "places": places if got == "종점" else places[::-1]})
    return out


def _segments(bundle, roads):
    return route_segments(bundle.get("plan"), roads, route_dirs(bundle), (bundle.get("originName"), bundle.get("destName")))


def _spot(point, places):
    """지명이 구간의 몇 번째인지. 없으면 None."""
    c = _core(point)
    if len(c) < 2:
        return None
    if c in places:
        return places.index(c)
    return next((n for n, x in enumerate(places) if c.startswith(x)), None)     # '양산쉼터' → 양산. '서울'은 서울산이 아니다


VMS_JAM = re.compile(r"(?:([가-힣\d()]+?)\s*[-~→]\s*)?([가-힣\d()]+)\s*(?:(\d+)\s*km)?\s*정체(?!\s*시)(?:\s*,?\s*(교통량\s*증가))?")
VMS_ROAD = re.compile(r"^((?:제\d)?[가-힣\d]+선)\s*(?:\(\s*([가-힣]+)\s*\))?\s*:?\s*(?=\S)")


def sign_jams(bundle, now, roads):
    """전광판 정체. 계획에 signJams가 있으면 서버가 경로와 방향을 이미 맞춘 것이라 그대로 쓴다(지나는 순서).
    없는 이전 서버면 highway_get_vms_messages 문구를 지명표로 고른다."""
    res = (bundle.get("plan") or {}).get("signJams") if _ok(bundle.get("plan")) else None
    if not isinstance(res, dict):
        return vms_jams(bundle, now, roads)
    if not age_ok(res.get("collectedAt"), now, FRESH_WARNED_MIN):
        return []
    out = []
    for it in sorted(res.get("items") or [], key=lambda x: x.get("fromKm") if x.get("fromKm") is not None else 1e9):
        upto = re.match(r"^(.+?)까지$", str(it.get("section") or "").strip())
        pts = list(zone_location(upto.group(1) if upto else it.get("section")))
        if not pts:
            continue
        # '구간 거리'는 두 지명 사이의 거리지 전광판이 알린 정체 길이가 아니다
        km = it.get("lengthKm") if it.get("lengthBasis") != "구간 거리" else None
        out.append({"key": road_key(it.get("road")), "road": spoken(it.get("road")), "points": pts, "loc": loc_phrase(pts),
                    "km": int(round(km)) if km and km >= 1 else None, "cause": it.get("cause") == "교통량 증가",
                    "size": it.get("lengthKm") or 0, "at": len(out)})
    for rank, f in enumerate(sorted(out, key=lambda x: (-x["size"], x["at"]))):
        f["rank"] = rank
    return out


def vms_jams(bundle, now, roads):
    """highway_get_vms_messages 문구 → 경로 위·진행 방향의 정체. 문구는 자료일 뿐이라 정해진 꼴(지명, 길이, 교통량 증가)만 뽑는다.
    지명이 구간의 통과 지명에 없으면 버린다. 지나는 순서로 돌려주고, rank는 말에 넣을 우선순위다: 한 노선이 자리를 다 쓰지 않게
    구간마다 가장 긴 것 하나씩 먼저, 그다음 남은 것 중 긴 것."""
    segs = _segments(bundle, roads)
    found = []
    for res in (bundle.get("vms") or {}).values():
        if not vms_fresh(res, now):
            continue
        for it in res.get("items") or []:
            for line in re.split(r"\s+/\s+", str(it.get("text") or "")):
                k, got = road_key(it.get("road")), _dir_of(it.get("direction"), None)
                m = VMS_ROAD.match(line)
                if m:                   # '중부내륙선(창원) 여주분기점 정체': 다른 노선을 안내하는 문구
                    k, got = road_key(m.group(1)), _dir_of(m.group(2), road_ends(m.group(1)))
                    line = line[m.end():]
                for a, b, km, cause in VMS_JAM.findall(line):
                    pts = [_place(x) for x in (a, b) if x and _core(x) not in ("전방", "진출로", "진입로", "")]
                    for n, seg in enumerate(segs):
                        spots = [x for x in (_spot(p, seg["places"]) for p in pts) if x is not None]
                        if (k, got) == (seg["key"], seg["dir"]) and spots:
                            found.append({"key": k, "road": roads[k], "points": pts, "km": int(km) if km else None,
                                          "cause": bool(cause), "at": (n, min(spots))})
                            break
    out = []
    for f in sorted(found, key=lambda x: (-(x["km"] or 0), -len(x["points"]))):   # 같은 곳을 알리는 문구는 가장 긴 것 하나로
        cores = [_core(x) for x in f["points"]]
        same = next((o for o in out if o["at"][0] == f["at"][0] and
                     any(x.startswith(y) or y.startswith(x) for x in cores for y in map(_core, o["points"]))), None)
        if same:
            same["cause"] = same["cause"] or f["cause"]
            continue
        out.append({**f, "loc": loc_phrase(f["points"])})
    out.sort(key=lambda x: (-(x["km"] or 0), x["at"]))             # 긴 것부터, 같으면 먼저 지나는 곳
    first = [next(x for x in out if x["at"][0] == n) for n in dict.fromkeys(x["at"][0] for x in out)]
    for rank, f in enumerate(first + [x for x in out if not any(x is y for y in first)]):
        f["rank"] = rank
    return sorted(out, key=lambda x: x["at"])


def top_signs(signs, n):
    """우선순위가 높은 n개를 지나는 순서대로."""
    return [x for x in signs if x["rank"] in sorted(y["rank"] for y in signs)[:n]]


def event_location(e, plan=None):
    """이벤트 위치 문구. point(이전 이름 location)가 없으면 text의 '::도로::A::B::'에서 구간을, 그것도 없으면
    경로상 가장 가까운 기준점으로 '약 N킬로미터 앞'을 만든다. 모르면 빈 문자열."""
    pts = zone_location(e.get("point") or e.get("location"))
    if pts:
        return loc_phrase(pts)
    parts = [x.strip() for x in str(e.get("text") or "").split("::")]
    if len(parts) >= 4 and parts[2]:
        a, b = spoken(parts[2]), spoken(parts[3])
        if a and b and a != b and not re.search(r"방향|차로", b):
            return f"{a}에서 {b} 구간"
        if a and not re.search(r"방향|차로", a):
            return loc_phrase([a])
    km = along_km(plan, e.get("lat"), e.get("lng")) if plan else None
    return f"약 {km}킬로미터 앞 부근" if km else ""


def with_coords(plan_events, feed):
    """계획의 이벤트에는 좌표가 없다. 같은 이벤트(도로·종류·시작 시각·문구)를 highway_get_events 목록에서 찾아 좌표를 붙인다."""
    key = lambda e: tuple(e.get(k) for k in ("road", "type", "startedAt", "text"))
    rows = {}
    for e in (feed or {}).get("items") or [] if _ok(feed) else []:
        rows.setdefault(key(e), []).append(e)
    out = []
    for e in plan_events or []:
        hit = rows.get(key(e)) or []
        out.append({**{k: hit[0][k] for k in ("lat", "lng", "point") if hit[0].get(k) is not None}, **e} if len(hit) == 1 else e)
    return out


def event_kind(e):
    """이벤트 → 말할 종류. 제설 작업은 type이 공사로 오고, 눈길·강풍은 기타나 기상 이름으로 온다. 모르면 None."""
    etype, text = e.get("type"), f"{e.get('type') or ''} {e.get('text') or ''}"
    if etype in ACCIDENT_KO:
        return ACCIDENT_KO[etype]
    if etype == WORK_TYPE:
        return "제설" if re.search(SNOW_WORK, text) else WORK_TYPE
    return next((name for name, rx in HAZARDS if re.search(rx, text)), None)


def _lane(e):
    """'2차로 ', '1차로와 2차로 ', '갓길 '. 모르면 빈 문자열."""
    lanes = [n for n in e.get("blockedLanes") or [] if isinstance(n, int)]
    if lanes:
        return "와 ".join(f"{n}차로" for n in lanes[:2]) + " " if len(lanes) < 3 else f"{len(lanes)}개 차로 "
    return "갓길 " if "갓길" in str(e.get("text") or "") else ""


def km_posts(point):
    """'영광(59.7K)-군산(146K)' → [('영광', 59.7), ('군산', 146.0)]. 이정이 없으면 빈 목록."""
    return [(_place(n), float(k)) for n, k in re.findall(r"([^()\-~]+)\((\d+(?:\.\d+)?)K\)", str(point or ""))][:2]


def hazard_items(events):
    """눈길·살얼음·강풍 등과 제설 작업 → [{key, road, kind, loc, work}]. 같은 도로에서 이어진 구간은 하나로 합친다
    (일로-영광, 영광-군산, 군산-홍성 → 일로에서 홍성). work는 그 구간에서 제설도 하고 있는지."""
    merged = []
    for e in events:
        if e["kind"] != "제설" and e["kind"] not in dict(HAZARDS):
            continue
        ks = [k for _, k in e["posts"]]
        row = {**{x: e[x] for x in ("key", "road", "kind", "loc")}, "posts": e["posts"], "work": False,
               "lo": min(ks) if ks else None, "hi": max(ks) if ks else None}
        same = [m for m in merged if (m["key"], m["kind"]) == (row["key"], row["kind"])]
        if any(m["loc"] == row["loc"] for m in same) or not (row["loc"] or row["kind"] != "제설"):
            continue
        near = [m for m in same if None not in (m["lo"], row["lo"]) and row["lo"] <= m["hi"] + 3 and m["lo"] <= row["hi"] + 3]
        for m in near:                  # 3킬로미터 안에서 이어지면 합친다
            merged.remove(m)
            row["posts"], row["lo"], row["hi"] = row["posts"] + m["posts"], min(row["lo"], m["lo"]), max(row["hi"], m["hi"])
        if near:
            down = e["posts"][0][1] > e["posts"][-1][1]        # 이정이 줄어드는 방향으로 가는지
            ends = sorted(row["posts"], key=lambda x: x[1], reverse=down)
            row["loc"] = loc_phrase([ends[0][0], ends[-1][0]])
        merged.append(row)
    snow = [m for m in merged if m["kind"] in ("눈길", "살얼음")]
    out = [m for m in merged if m["kind"] != "제설"]
    for w in (m for m in merged if m["kind"] == "제설"):
        hit = [m for m in snow if m["key"] == w["key"] and (None in (m["lo"], w["lo"]) or (w["lo"] < m["hi"] and m["lo"] < w["hi"]))]
        for m in hit:
            m["work"] = True
        if not hit:
            out.append(w)
    rank = [name for name, _ in HAZARDS] + ["제설"]
    return sorted(out, key=lambda m: rank.index(m["kind"]))


def hazard_sentence(hazards):
    """'눈길 주의 구간은 서해안선 일로에서 홍성 구간이고 제설 작업 중입니다.' 종류는 둘까지, 종류마다 두 곳까지.
    차에서는 음성이 전부라, 줄인 것은 수로 밝힌다('… 등 3곳', 셋째 종류부터는 hazard_rest)."""
    kinds = list(dict.fromkeys(h["kind"] for h in hazards))[:LIMITS["hazard"]]
    parts = []
    for i, k in enumerate(kinds):
        every = [h for h in hazards if h["kind"] == k]
        items = [h for h in every if h["loc"]][:LIMITS["hazard"]]
        rows = spoken_items(items) or [next(h["road"] for h in hazards if h["kind"] == k)]
        parts.append(("제설 작업 구간은 " if k == "제설" else f"{k} 주의 구간은 ") + ", ".join(rows) + (f" 등 {len(every)}곳" if len(every) > len(rows) else ""))
        # 제설은 그 작업을 하는 구간 바로 뒤에 붙인다. 뒤에 다른 위험(강풍 등)이 이어지면 그쪽 이야기로 들린다
        if any(h["work"] for h in hazards if h["kind"] == k) and not any(h["work"] for h in hazards if h["kind"] in kinds[i + 1:]):
            parts.append("제설 작업 중")
    text = ""
    for i, x in enumerate(parts):
        text += x + ("입니다." if i == len(parts) - 1 else "이며 " if x == "제설 작업 중" else "이고 ")
    return text or None


def hazard_rest(hazards):
    """안전 문장에 넣지 못한 셋째 종류부터: '그 밖에 안개 주의 구간도 있습니다.'"""
    kinds = list(dict.fromkeys(h["kind"] for h in hazards))[LIMITS["hazard"]:]
    return f"그 밖에 {', '.join('제설 작업 구간' if k == '제설' else f'{k} 주의 구간' for k in kinds)}도 있습니다." if kinds else None


NEAR_ROUTE = "경로 부근"       # 서버가 경로 옆이라고 했으나 어디쯤인지는 모르는 자리


def gap_zone(plan, roads, lat, lng):
    """경로가 어느 고속도로를 타는지 모르는 자리인지. (말할 자리, 출발점부터 킬로미터) 또는 None(관계없음이 확인됨).
    좌표가 없거나 기준점에서 멀어 자리를 모르면 관계없다고 볼 수 없으므로 '경로 부근'이다.
    모르는 자리는 출발지~첫 고속도로, 마지막 고속도로~도착지, 서로 다른 고속도로로 바뀌는 사이다.
    앞뒤가 같은 고속도로면 그 길을 계속 달리는 것이라, 그 옆에서 만나는 노선은 관계없다."""
    if lat is None or lng is None:
        return NEAR_ROUTE, None
    cams = ((plan or {}).get("cameras") or {}).get("items") or []        # 반대 방향 의심 카메라도 어느 도로인지는 알려 준다
    rest = (plan or {}).get("chargingStops") or []
    known = sorted((x["km"], road_key(x.get("road") or x.get("route"))) for x in cams + rest
                   if x.get("km") is not None and road_key(x.get("road") or x.get("route")) in roads)
    near = min(((_km((lat, lng), (x["lat"], x["lng"])), x["km"]) for x in cams + rest
                if None not in (x.get("km"), x.get("lat"), x.get("lng"))), default=None)
    if not known or not near:
        return NEAR_ROUTE, None
    at = near[1]
    change = [f"{roads[ka]}에서 {roads[kb]}{josa_ro(roads[kb])} 갈아타는 곳 부근"
              for (a, ka), (b, kb) in zip(known, known[1:]) if ka != kb and a <= at <= b]
    zone = "출발지 부근" if at <= known[0][0] else "도착지 부근" if at >= known[-1][0] else change[0] if change else None
    if zone and near[0] > UNSURE_KM:          # 관계없다고는 못 하지만 어디쯤인지 말하기에는 멀다
        return NEAR_ROUTE, None
    return zone and (zone, at)


def unsure_hazards(plan, events, now, roads, observed_at):
    """서버가 경로 옆이라고 준 눈길·살얼음·제설 중, 지나는 노선인지 확인되지 않은 고속도로의 것 → [{road, kind, work, zone}].
    적힌 방향은 믿지 않는다(양방향 일을 한 방향으로만 적는 일이 있다). 앞뒤가 같은 고속도로라 관계없음이 확인된 것만 버린다."""
    names = {road_key(e.get("road")): spoken(e.get("road")) for e in events
             if _expressway(e.get("road")) and road_key(e.get("road")) not in roads}
    out = {}
    for h in event_items(events, now, names, observed_at, plan=plan):
        if h["kind"] == "제설" or h["kind"] in dict(HAZARDS):
            out.setdefault(h["key"], set()).add(h["kind"])
    rows = []
    for k, kinds in out.items():
        spots = [gap_zone(plan, roads, e.get("lat"), e.get("lng")) for e in events if road_key(e.get("road")) == k]
        spots = [z for z in spots if z is None or z[1] is not None] or [(NEAR_ROUTE, None)]     # 자리를 아는 항목이 하나라도 있으면 그것으로 본다
        spots = [z for z in spots if z]
        if spots:
            zone, at = min(spots, key=lambda z: (z[1] is None, z[1]))
            rows.append({"road": names[k], "kind": next((n for n, _ in HAZARDS if n in kinds), "제설"), "work": "제설" in kinds,
                         "zone": zone, "at": at})
    return sorted(rows, key=lambda x: (x["kind"] == "제설", x["at"] is None, x["at"] or 0))     # 눈길이 있는 노선 먼저, 그다음 지나는 순서


def unsure_sentence(rows):
    """'출발지 부근 광주외곽순환선과 무안광주선의 눈길도 확인이 필요합니다.' 이름은 둘까지, 더 있으면 수를 밝힌다.
    종류가 섞이면 함께 말한다(제설만 있는 노선을 눈길이라고 하지 않는다)."""
    if not rows:
        return None
    a, b = rows[0], rows[1] if len(rows) > 1 else None
    names = f"{a['zone']} {a['road']}"
    if b:
        names += f"{josa(a['road'], ('과', '와'))} " + (f"{b['zone']} " if b["zone"] != a["zone"] else "") + b["road"]
    if len(rows) > 2:
        names += f" 등 노선 {len(rows)}개"
    text = ""
    for k in dict.fromkeys("제설 작업" if x["kind"] == "제설" else x["kind"] for x in rows):
        text += (josa(text, ("이나 ", "나 ")) if text else "") + k
    return f"{names}의 {text}도 확인이 필요합니다."


def accident_sentence(accidents):
    """'경로에 서해안선 줄포 부근 2차로 사고가 있습니다.' 정체의 원인인지는 모르므로 원인이라고 하지 않는다."""
    items = [e for e in accidents if e["loc"]][:LIMITS["cause"]]
    if items:
        rows = spoken_items(items, lambda e: f" {e['lane']}{e['kind']}")
        if len(accidents) > len(rows):          # 줄인 것과 위치를 모르는 것도 수로 밝힌다
            return f"경로에 {', '.join(rows)} 등 {len(accidents)}건이 있습니다."
        return f"경로에 {', '.join(rows)}{josa(rows[-1], ('이', '가'))} 있습니다."
    if accidents:
        return f"경로에 {accidents[0]['kind']}{josa(accidents[0]['kind'], ('이', '가'))} 있으나 위치는 확인되지 않았습니다."
    return None


def event_items(events, now, roads, observed_at, plan=None, dirs=None):
    """사고·공사 이벤트 → 현재 유효하고 roads 위인 것. observed_at은 수집 시각.
    계획의 events는 서버가 경로 1킬로미터 안, 진행 방향만 추린 것이지만, 도로 이름과 direction을 한 번 더 맞춘다.
    제설·눈길 같은 안전 정보는 kind로 구분해 함께 돌려준다."""
    if observed_at is not None and not age_ok(observed_at, now, FRESH_CAUSE_MIN):
        return []
    out = []
    for e in events or []:
        kind = event_kind(e)
        if not kind:
            continue
        end, _ = parse_time(e.get("expectedEnd"))
        if end is not None and now is not None and end < now:
            continue
        start, _ = parse_time(e.get("startedAt"))
        if start is not None and now is not None and start > now + timedelta(minutes=5):
            continue                    # 예정 공사
        k = road_key(e.get("road"))
        if k not in roads:
            continue
        got, want = _dir_of(e.get("direction"), road_ends(e.get("road"))), (dirs or {}).get(k)
        if got and want and got != want:
            continue                    # 반대 차로
        out.append({"key": k, "road": roads[k], "kind": kind, "loc": event_location(e, plan), "lane": _lane(e),
                    "posts": km_posts(e.get("point") or e.get("location")), "highway": _expressway(e.get("road"))})
    # 원인은 앞에서부터 고른다. 갓길 고장차가 실제 사고를 밀어내지 않게 고장차·낙하물을 뒤로 보낸다
    return sorted(out, key=lambda e: e["kind"] in ("고장차", "낙하물"))


def delay_for(jam, slow, work):
    if jam >= 2:
        return DELAY_TABLE["jam2"]
    if jam == 1:
        return DELAY_TABLE["jam1"]
    if slow or work:
        return DELAY_TABLE["slow_or_work"]
    return DELAY_TABLE["plain"]


def _named(name):
    """말할 수 있는 충전소 이름인지. 'OSM 충전소'처럼 출처만 적힌 이름과 영문 이름은 운전자가 찾을 수 없다."""
    n = spoken(name)
    return bool(n) and not re.search(r"[A-Za-z]", n) and n not in ("휴게소", "충전소")


def battery_sentence(plan, vehicle_soc=None):
    """도착 불가·낮은 도착 잔량이면 경고 문장. highway_plan_route 값만 쓴다.
    도구는 잔량을 넣지 않으면 기본값(80%)으로 계산하므로, 차량 잔량을 넣어 부른 경우(vehicleSoc)에만 말한다."""
    if not _ok(plan) or vehicle_soc is None:
        return None
    stop = next((s for s in plan.get("chargingStops") or [] if _named(s.get("name"))), None)
    name = spoken(stop["name"]) if stop else None
    if plan.get("feasible") is False:
        if name:
            return f"현재 잔량으로는 목적지까지 갈 수 없어 {name}에서 충전이 필요합니다."
        return "현재 잔량으로는 목적지까지 갈 수 없습니다."
    soc = plan.get("arrivalSoc")
    if soc is not None and soc < LOW_SOC_PCT and name:
        return f"도착 예상 잔량이 {int(round(soc))}퍼센트로 낮아 {name}에서 충전을 권장합니다."
    return None


# ── 대안 경로 판단 (SKILL.md 7-1) ───────────────────────────────────────────────────────────
def _live(a):
    """구간 교통 정보가 있는 경로인지. 서버는 정보가 없으면 congestedPct를 null로 준다('막힘 0%'가 아니다)."""
    return a.get("provider") != "osrm" and a.get("congestedPct") is not None


def compare_routes(bundle, now, n_min):
    """highway_compare_routes 결과를 7-1 B~E로 판정한다.
    반환: dict(proposal, reasons, compared, onlySlower, baseMin). compared는 비교 결과 자체가 쓸 만했는지(B의
    출처·신선도·대안 2개), onlySlower는 기준 경로를 뺀 모든 대안이 실시간 교통을 반영하고도 단축이 부족(C)한지다.
    교통 반영이 부족한 대안은 소요를 믿을 수 없으므로 '빠른 길이 없다'고 단정하는 근거가 되지 못한다."""
    res = {"proposal": None, "reasons": [], "compared": False, "onlySlower": False, "baseMin": None}
    cmp_ = bundle.get("compare")
    if not _ok(cmp_):
        res["reasons"] = ["B 경로 비교 결과 없음"]
        return res
    if bundle.get("compareAt") and not age_ok(bundle["compareAt"], now, FRESH_SEGMENT_MIN):
        res["reasons"] = ["B 경로 비교 결과가 30분 넘게 지남"]
        return res
    alts = []
    for i, a in enumerate(cmp_.get("alternatives") or []):
        if any(a.get(k) is None for k in ("label", "provider", "driveMin", "distanceKm")):
            continue
        # 두 회사는 같은 길도 시간을 다르게 말한다. 견줄 때는 같은 기준으로 맞춘 sameBasisMin을 쓴다
        alts.append({**a, "idx": i, "min": a["driveMin"] if a.get("sameBasisMin") is None else a["sameBasisMin"]})
    if len(alts) < 2:
        res["reasons"] = ["B 비교할 대안이 2개 미만"]
        return res
    # E 같은 호출 기준: 현재 경로는 같은 비교 결과 안에서 계획 경로와 가장 비슷한 대안으로 잡는다
    provider = ((bundle.get("plan") or {}).get("route") or {}).get("provider")
    same = [a for a in alts if a.get("provider") == provider] or alts
    base = min(same, key=lambda a: abs(a["driveMin"] - n_min)) if n_min else same[0]
    res["compared"], res["baseMin"] = True, base["min"]
    n_ref = n_min or base["min"]
    best, only_slower = None, True
    for a in alts:
        if a is base:
            continue
        why = []
        live = _live(a)
        if not live:
            why.append("교통 반영 부족")
        if a.get("tollWon") is None:
            why.append("통행료 없음")
        if (a.get("congestedPct") or 0) > (base.get("congestedPct") or 0):
            why.append("D 정체 비율이 현재보다 높음")
        save = base["min"] - a["min"]
        short = save < MIN_SAVE_MIN or save < base["min"] * MIN_SAVE_RATIO or save < n_ref * MIN_SAVE_RATIO
        if short:
            why.append(f"C 단축 {save}분 부족")
        if save >= n_ref:
            why.append("단축이 현재 소요 이상")
        only_slower = only_slower and live and short
        if why:
            res["reasons"].append(f"{a['idx']}번 대안 제외: " + ", ".join(why))
            continue
        if best is None or save > best[1]:
            best = (a, save)
    base_live = _live(base)
    res["onlySlower"] = only_slower and base_live and best is None
    if not best:
        res["reasons"] = res["reasons"] or ["조건을 충족하는 대안 없음"]
        return res
    a, save = best
    name = f"{PROVIDER_KO.get(a['provider'], spoken(a['provider']))} {spoken(a['label'])} 경로"
    toll_diff = (a.get("tollWon") or 0) - (base.get("tollWon") or 0)
    res["proposal"] = {"name": name, "saveMin": save, "baseMin": base["min"], "altMin": a["min"],
                       "tollDiff": toll_diff,
                       "distDiffKm": int(round(a["distanceKm"] - base["distanceKm"])),
                       "baseIdx": base["idx"], "altIdx": a["idx"]}
    res["reasons"].append("D 대안 경로 위 사고·공사는 도구로 확인 불가(정체 비율로만 판단)")
    return res


def decide_alternative(bundle, now, n_min, need):
    """브리핑 끝에 붙일 제안. A(필요성)를 먼저 보고 B~E는 compare_routes로 판정한다."""
    if not need:
        return None, ["A 필요성 미충족"]
    r = compare_routes(bundle, now, n_min)
    return r["proposal"], r["reasons"]


def proposal_sentence(p):
    head = f"경로 비교 결과 {p['name']}{josa_ro(p['name'])} 가면 약 {fmt_dur(p['saveMin'])} 빨라"
    if p["tollDiff"] > 0:
        return head + f"지고 통행료는 약 {p['tollDiff']:,}원 더 드는데 경로를 바꿀까요?"
    return head + "지는데 경로를 바꿀까요?"


def evidence_sentences(p, at):
    s1 = f"근거는 ev planer 경로 비교 결과이고 {fmt_clock(at)} 기준입니다."
    s2 = f"현재 경로는 {fmt_dur(p['baseMin'])}이고 대안은 {fmt_dur(p['altMin'])}이라 {fmt_dur(p['saveMin'])} 단축됩니다."
    d, t = p["distDiffKm"], p["tollDiff"]
    dist = "거리는 비슷하고" if d == 0 else f"거리는 약 {abs(d)}킬로미터 {'늘고' if d > 0 else '줄고'}"
    toll = "통행료는 비슷합니다." if t == 0 else f"통행료는 약 {abs(t):,}원 {'늘어납니다' if t > 0 else '줄어듭니다'}."
    return [s1, s2, f"{dist} {toll}", "경로를 바꿀까요?"]


def spoken_items(items, suffix=""):
    """[{road, loc}] → 말할 항목. 같은 도로는 처음 나온 자리에 모으고 두 번째부터 도로명을 빼서
    '경부선 회덕 분기점에서 남청주 나들목 구간, 구미 나들목 부근'처럼 짧게 말한다(순서는 도로별 첫 등장 순)."""
    groups = {}
    for it in items:
        groups.setdefault(it.get("key") or it["road"], []).append(it)
    tail = suffix if callable(suffix) else (lambda _it: suffix)
    return [(f"{it['road']} " if i == 0 else "") + it["loc"] + tail(it)
            for grp in groups.values() for i, it in enumerate(grp)]


# ── 구간 문장 ─────────────────────────────────────────────────────────────────────────────
def seg_sentence(jams, slows, works, cause=None):
    parts = []
    if jams:
        parts.append("정체 구간은 " + ", ".join(jams))
    if slows:
        parts.append("서행 구간은 " + ", ".join(slows))
    if works:
        parts.append("공사 구간은 " + ", ".join(works))
    if not parts:
        return None
    if cause and jams and not slows and not works:
        return f"정체 구간은 {', '.join(jams)}이며 원인은 {cause}입니다."
    return "이고 ".join(parts) + "입니다."


def vms_clause(signs):
    """전광판 정체 문구. 관측값이 아니라 안내 문구임을 밝힌다."""
    every = all(x["cause"] for x in signs)
    items = [("" if i and signs[i - 1]["key"] == x["key"] else x["road"] + " ") + x["loc"] +     # 지나는 순서, 도로가 바뀔 때만 도로명
             (f" {x['km']}킬로미터" if x["km"] else "") + (" 교통량 증가" if x["cause"] and not every else "") + " 정체"
             for i, x in enumerate(signs)]
    return "전광판에는 " + ("교통량 증가로 " if every else "") + ", ".join(items) + "가 안내되어 있"


def unknown_seg_sentence(signs, works, lead=JAM_UNKNOWN):
    """정체 목록을 쓸 수 없을 때의 구간 문장. 공사만 말하면 길이 뚫린 것으로 들리므로 모른다는 사실을 앞에 둔다."""
    parts = [vms_clause(signs)] if signs else []
    if works:
        parts.append("공사 구간은 " + ", ".join(spoken_items(works)))
        return lead + "고 ".join(parts) + "입니다."
    return lead + parts[0] + "습니다." if parts else None


def head_sentence(j, s, w):
    """전체 곳 수. 구간 문장에서 빠진 항목이 있을 때만 말한다(모두 말했으면 같은 말을 되풀이하게 된다)."""
    items = [f"{k} {v}곳" for k, v in (("정체", j), ("서행", s), ("공사", w)) if v]
    return f"경로에 {items[0] if len(items) == 1 else ', '.join(items[:-1]) + '과 ' + items[-1]}이 있습니다."


# ── 브리핑 ───────────────────────────────────────────────────────────────────────────────
def brief(bundle):
    """번들 → 결과 dict(text, sentences, format, proposal, evidence, fallbackNeeded, decisions)."""
    mode = bundle.get("mode", "route")
    if mode not in ("route", "nearby", "alt"):
        raise ValueError("mode는 route, nearby, alt 중 하나")
    now, _ = parse_time(bundle.get("now"))
    if mode == "alt":
        return _brief_alt(bundle, now)
    fallback = []
    w1 = weather_phrase(bundle.get("weatherOrigin"))
    if not w1:
        fallback.append("weather")
    if mode == "nearby":
        return _brief_nearby(bundle, now, w1, fallback)
    return _brief_route(bundle, now, w1, fallback)


def _brief_alt(bundle, now):
    """'다른 길 없어?' 같은 직접 요청: 소요 1문장 + 제안 또는 없음 1문장. A(필요성)는 묻지 않는다(사용자가 요청함).
    소요와 단축은 같은 비교 결과(E)에서 가져와 두 문장의 수치 기준을 맞춘다."""
    plan = bundle.get("plan") if _ok(bundle.get("plan")) else None
    route = (plan or {}).get("route") or {}
    n_min = route.get("driveMin") or bundle.get("navEtaMin")
    r = compare_routes(bundle, now, n_min) if now is not None else \
        {"proposal": None, "reasons": ["현재 시각 없음: 비교 결과 신선도 판단 불가"], "compared": False,
         "onlySlower": False, "baseMin": None}
    fallback = []
    base = r["baseMin"] if r["compared"] else None
    if base is None:
        fallback.append("eta")
    s1 = f"지금 경로로는 약 {fmt_dur(base)} 걸립니다." if base is not None else FALLBACK_ETA
    p = r["proposal"]
    if p:
        s2 = proposal_sentence(p)
    elif r["onlySlower"]:
        s2 = ALT_NONE
    else:
        s2 = ALT_UNKNOWN
    sents = [s1, s2]
    evidence = None
    if p:
        at, _ = parse_time(bundle.get("compareAt"))
        evidence = " ".join(evidence_sentences(p, at or now))
    return {
        "mode": "alt", "format": "alt", "sentences": sents, "text": " ".join(sents),
        "proposal": p, "evidence": evidence, "fallbackNeeded": fallback,
        "decisions": {"N": n_min, "baseMin": base, "compared": r["compared"], "onlySlower": r["onlySlower"],
                      "alternative": r["reasons"], "readSecs": round(read_secs([s1]), 1)},
    }


def _brief_nearby(bundle, now, w1, fallback):
    local = bundle.get("local")
    s1 = f"날씨는 {w1}입니다." if w1 else FALLBACK_WEATHER
    seg = None
    if _ok(local) and local.get("items"):
        jams, slows, plain = [], [], []
        for it in local["items"]:
            name = spoken(it.get("road"))
            if not name or re.search(r"이름 없는|길$", name):   # 골목(○○번길)과 이름 없는 도로는 운전자가 알아듣지 못한다
                continue
            lvl = it.get("level")
            # level은 가장 나쁜 조각의 값이다. 막힌 조각이 절반이 안 되면 도로 전체를 정체라고 하지 않는다
            if lvl == "congested" and (it.get("congestedSections") or 0) * 2 < (it.get("sections") or 0):
                lvl = "slow"
            bucket = {"congested": jams, "slow": slows, "smooth": plain}.get(lvl)
            if bucket is not None and name not in jams + slows + plain:
                bucket.append(name)
        ev = bundle.get("events")
        cause = None
        if jams and _ok(ev):
            observed = ev.get("checkedAt")
            roads = {road_key(j): j for j in jams}
            hits = event_items(ev.get("items"), now, roads, observed)
            cause = hits[0]["kind"] if hits else None
        seg = seg_sentence(jams[:LIMITS["short"]], slows[:max(0, LIMITS["short"] - len(jams))], [], cause)
        if not seg and plain:
            seg = f"{plain[0]}{josa(plain[0])} 원활합니다."
    if not seg:
        seg = FALLBACK_SEG["nearby"]
        fallback.append("segments")
    sents = [s1, seg, NEARBY_S3]
    return {"mode": "nearby", "format": "short", "sentences": sents, "text": " ".join(sents),
            "proposal": None, "evidence": None, "fallbackNeeded": fallback, "decisions": {}}


def _brief_route(bundle, now, w1, fallback):
    plan = bundle.get("plan") if _ok(bundle.get("plan")) else None
    roads, main = route_roads(bundle)
    route = (plan or {}).get("route") or {}
    n_min = route.get("driveMin") or bundle.get("navEtaMin")
    if n_min is None:
        fallback.append("eta")

    cong, dropped = congestion_items(bundle, now, roads)
    covered, missing = coverage(bundle, roads)
    seg_known = cong is not None and now is not None and covered
    cong = cong or []
    ev_res = bundle.get("events")
    ev_status_ok = now is not None and _collection_ok(ev_res)
    observed = bundle.get("planAt") or (ev_res.get("checkedAt") if _ok(ev_res) else None)
    events = event_items(with_coords(plan.get("events"), ev_res), now, {**city_roads(plan), **roads}, observed,
                         plan=plan, dirs=route_dirs(bundle)) if plan else []
    hazards = hazard_items(events)
    unsure = unsure_hazards(plan, with_coords(plan.get("events"), ev_res), now, roads, observed) if plan and roads else []

    jams = [c for c in cong if c["grade"] == "정체"]
    slows = [c for c in cong if c["grade"] == "서행"]
    works = [e for e in events if e["kind"] == "공사" and e["loc"]]
    accidents = [e for e in events if e["kind"] in ACCIDENT_KO.values()]
    jam_unknown = not seg_known and not jams and not slows      # 받은 목록이 낡았거나 없거나 다 오지 않음
    signs = top_signs(sign_jams(bundle, now, roads), LIMITS["vms"]) if jam_unknown and now is not None else []
    has_seg_info = bool(jams or slows or works or signs or hazards or unsure or accidents) or (seg_known and main is not None)

    long_form = n_min is not None and n_min >= LONG_MIN and has_seg_info
    delay = delay_for(len(jams) + len(signs), len(slows), len(works) + len(hazards))
    delay_src = "table"
    tf = (bundle.get("travelForecast") or {}).get("matched") or {}
    if n_min and tf.get("carMinutes") and tf["carMinutes"] - n_min > delay:
        delay, delay_src = min(MAX_DELAY_MIN, tf["carMinutes"] - n_min), "travel_forecast"
    m_min = n_min + delay if n_min is not None else None
    battery = battery_sentence(plan, bundle.get("vehicleSoc"))

    if long_form:
        sents, spoken_counts = _long(bundle, now, w1, n_min, m_min, jams, slows, works, accidents, hazards, unsure,
                                     seg_known, ev_status_ok, plan, battery, jam_unknown, signs)
        fmt = "long"
    else:
        sents, spoken_counts = _short(w1, n_min, m_min, jams, slows, works, accidents, hazards, unsure,
                                      seg_known, main, roads, battery, jam_unknown, signs)
        fmt = "short"
    if FALLBACK_SEG["route"] in sents:
        fallback.append("segments")

    # A(필요성)는 말에서 줄인 개수가 아니라 작업표 전체 개수로 본다(3-D).
    need = len(jams) + len(signs) >= 2 or any(w.get("highway", True) for w in works) or \
        (len(jams + signs) == 1 and any(e["key"] == (jams + signs)[0]["key"] for e in accidents))
    proposal, alt_reasons = (None, ["ETA 없음"]) if n_min is None else decide_alternative(bundle, now, n_min, need)
    next_calls = []
    if any(_truncated(res) and (not res.get("dataWarning") or _measured_ok(res, now)) for _, res in congestion_sources(bundle)):
        for k in missing[:3]:           # 잘린 정체 목록: 경로 노선별로 다시 받는다(쿼터 없음)
            next_calls.append({"tool": "highway_get_congestion", "args": {"road": k, "limit": CONGESTION_PAGE},
                               "why": "정체 목록이 잘려 이 노선의 정체를 모두 받지 못함"})
    if jam_unknown and not next_calls and roads and now is not None and bundle.get("vms") is None and \
            not (plan or {}).get("signJams"):
        # 정체 목록을 못 쓰면 전광판 문구로 채운다(쿼터 없음, 지나는 순서로). 통과 지명을 아는 노선만 부른다
        for k in list(dict.fromkeys(g["key"] for g in _segments(bundle, roads)))[:VMS_ROADS]:
            next_calls.append({"tool": "highway_get_vms_messages", "args": {"road": k, "limit": CONGESTION_PAGE},
                               "why": "정체 목록을 쓸 수 없어 전광판 문구로 확인"})
    if need and n_min is not None and bundle.get("compare") is None:
        next_calls.append({"tool": "highway_compare_routes", "args": {},
                           "why": "대안 제안 조건 A 성립, 경로 비교 결과 없음"})
    evidence = None
    every_sign = sign_jams(bundle, now, roads) if signs else []
    screen = screen_view(bundle, now, n_min, m_min, jams, sorted(every_sign, key=lambda x: x["at"]), slows, works, accidents, hazards, unsure,
                         seg_known, ev_status_ok, proposal)
    if proposal:
        sents.append(proposal_sentence(proposal))
        at, _ = parse_time(bundle.get("compareAt"))
        evidence = " ".join(evidence_sentences(proposal, at or now)) if (at or now) else None
    return {
        "mode": "route", "format": fmt, "sentences": sents, "text": " ".join(sents), "screen": screen,
        "proposal": proposal, "evidence": evidence, "fallbackNeeded": fallback, "nextCalls": next_calls,
        "decisions": {"N": n_min, "M": m_min, "delay": delay, "delaySource": delay_src,
                      "routeRoads": sorted(roads), "mainRoad": main,
                      "jam": len(jams), "slow": len(slows), "work": len(works), "accident": len(accidents),
                      "vmsJam": len(signs), "hazard": len(hazards), "unsure": len(unsure),
                      "hazardRoads": list(dict.fromkeys(h["road"] for h in hazards)), "unsureRoads": [x["road"] for x in unsure],
                      "dropped": dropped, "segmentsKnown": seg_known,
                      "segmentsComplete": covered, "routeDirections": route_dirs(bundle), "alternative": alt_reasons,
                      "readSecs": round(read_secs([x for x in sents if not x.endswith("?")]), 1)},
    }


def _short(w1, n_min, m_min, jams, slows, works, accidents, hazards, unsure, seg_known, main, roads, battery, jam_unknown, signs):
    s1 = f"날씨는 {w1}입니다." if w1 else FALLBACK_WEATHER
    room = LIMITS["short"]
    j = jams[:room]
    s = slows[:max(0, room - len(j))]
    wk = works[:max(0, room - len(j) - len(s))]
    if works and not wk and s:          # 공사는 대안 제안 조건이므로 서행 하나를 빼고서라도 말한다
        s, wk = s[:-1], works[:1]
    cause = None
    if len(j) == 1 and jams and not s and not wk:
        hit = next((e for e in accidents if e["key"] == jams[0]["key"]), None)
        cause = hit["kind"] if hit else None
    if signs and works:                 # 합쳐서 3개까지, 공사 한 곳은 남긴다
        signs = top_signs(signs, room - 1)
    seg = (unknown_seg_sentence(signs, works[:room - len(signs)]) if jam_unknown else
           seg_sentence(spoken_items(j), spoken_items(s), spoken_items(wk), cause))
    if not seg:
        seg = f"{roads[main]}{josa(roads[main])} 원활합니다." if (seg_known and main) else FALLBACK_SEG["route"]
    s3 = f"예상 {fmt_dur(n_min)}에서 {fmt_dur(m_min)} 걸립니다." if n_min is not None else FALLBACK_ETA
    acc = accident_sentence(accidents) if not cause else None
    sents = [x for x in (s1, hazard_sentence(hazards), hazard_rest(hazards), unsure_sentence(unsure), seg, acc, s3, battery) if x]
    return sents, (len(j), len(wk))


def arrival(now, n_min):
    """도착 시각. 5분 단위로 반올림한다."""
    at = (now + timedelta(minutes=n_min)).replace(second=0, microsecond=0)
    r = at.minute % 5
    return at + timedelta(minutes=(5 - r) if r >= 3 else -r)


def charge_stop(bundle, plan):
    """첫 충전 권장 정류장. 정류장은 출발 잔량으로 정해지므로 잔량을 넣어 부른 계획에서만 돌려준다."""
    stop = next((x for x in (plan or {}).get("chargingStops") or [] if _named(x.get("name"))), None)
    return stop if stop and stop.get("km") is not None and bundle.get("vehicleSoc") is not None else None


def _long(bundle, now, w1, n_min, m_min, jams, slows, works, accidents, hazards, unsure, seg_known, ev_ok, plan, battery,
          jam_unknown, signs):
    if now:
        s1 = f"예상 {fmt_dur(n_min)}에서 {fmt_dur(m_min)} 걸리고 도착은 {fmt_clock(arrival(now, n_min))} 무렵입니다."
    else:
        s1 = f"예상 {fmt_dur(n_min)}에서 {fmt_dur(m_min)} 걸립니다."
    j = list(jams[:LIMITS["long_jam"]])
    s = list(slows[:LIMITS["long_slow"]])
    wk = list(works[:LIMITS["long_work"]])
    # 공사는 구간 문장에서 이미 말했으므로 여기서는 사고만. 없으면 '없다'는 말은 아무 일도 없을 때 한 번만 한다
    s4 = accident_sentence(accidents) or (CAUSE_UNKNOWN if not ev_ok else None if works or hazards or unsure else NO_CAUSE)
    dest = spoken(bundle.get("destName") or "").replace(" ", "")
    w2 = weather_phrase(bundle.get("weatherDest"))
    w_both = f"날씨는 {w1}이고 {dest}{josa(dest)} {w2}입니다." if (w1 and w2 and dest) else None
    w_one = f"날씨는 {w1}입니다." if w1 else FALLBACK_WEATHER
    route = (plan or {}).get("route") or {}
    ov_parts = []
    if route.get("distanceKm"):
        ov_parts.append(f"거리는 약 {int(route['distanceKm'] + 0.5)}킬로미터")
    if route.get("tollWon"):
        ov_parts.append(f"통행료는 약 {int(route['tollWon']):,}원")
    overview = ("이고 ".join(ov_parts) + "입니다.") if ov_parts else None
    stop = charge_stop(bundle, plan)
    charge = stop and (f"출발 잔량 {int(round(bundle['vehicleSoc']))}퍼센트 기준 충전 권장 정류장은 {spoken(stop['name'])}이고 "
                       f"현재 위치에서 약 {int(round(stop['km']))}킬로미터입니다.")
    tail = battery or charge          # 배터리 경고가 있으면 충전 권장 자리를 대신하고 빼지 않는다
    keep = {"ov": overview, "w2": w_both, "tail": tail}
    order = ["ov", "w2"] + ([] if battery else ["tail"])   # 낭독 예산을 넘으면 이 순서로 뺀다

    def build():
        s3 = ((unknown_seg_sentence(signs, wk) or FALLBACK_SEG["route"]) if jam_unknown else
              seg_sentence(spoken_items(j), spoken_items(s), spoken_items(wk)) or HEAD_NONE)
        cut = (len(j), len(s), len(wk)) != (len(jams), len(slows), len(works))
        head = head_sentence(len(jams), len(slows), len(works)) if cut else None      # 전광판 정체는 곳 수로 세지 않는다
        return [x for x in (s1, hazard_sentence(hazards), hazard_rest(hazards), unsure_sentence(unsure), head, s3, s4, keep["w2"] or w_one, keep["ov"], keep["tail"]) if x]
    body = build()
    while read_secs(body) > BUDGET_SEC["long"] and order:
        keep[order.pop(0)] = None
        body = build()
    # 그래도 넘으면 구간 항목을 줄인다(공사, 다음 서행, 정체와 전광판은 2곳까지 남김). 줄이면 전체 곳 수를 말한다.
    # 안전 정보, 확인 필요, 사고는 빼지 않는다. 차에서는 화면이 없어 여기서 빠지면 운전자가 알 길이 없다.
    while read_secs(body) > BUDGET_SEC["long"]:
        if len(wk) > 1 or (wk and (j or s)):         # 전광판만 있을 때는 공사 한 곳을 남긴다. 곳 수만 말하면 짧아지지도 않는다
            wk.pop()
        elif len(s) > 1 or (s and j):
            s.pop()
        elif len(j) > 2:
            j.pop()
        elif len(signs) > 2:
            signs = top_signs(signs, len(signs) - 1)
        else:
            break
        body = build()
    return body, (len(j), len(wk))


# ── 화면 형식 (SKILL.md 3-F) ─────────────────────────────────────────────────────────────────
REUSE_NOTE_MIN = 5            # 조회한 지 이만큼 지나면 도착 시각의 기준을 따로 적는다
SCREEN_ROWS = 8               # 표의 최대 줄 수
SCREEN_ICON = {"정체": "🔴", "서행": "🟠", "공사": "🚧", "제설": "❄️", "사고": "💥", "고장차": "🚙", "낙하물": "📦", "통제": "⛔"}


def traffic_bar(plan):
    """경로의 소통 비율 → 네모 10개와 글. 비율은 경로 전체에 대한 값이고, 반영되지 않은 만큼은 '정보 없음'이다."""
    route = (plan or {}).get("route") or {}
    good, bad, cover = route.get("smoothPct"), route.get("congestedPct"), (plan or {}).get("trafficCoveragePct")
    if good is None or bad is None or cover is None:
        return None
    none = max(0, 100 - max(cover, good + bad))
    parts = [("🟥", "정체", bad), ("🟨", "서행", max(0, 100 - good - bad - none)), ("🟩", "원활", good), ("⬜", "정보 없음", none)]
    cells = [int(v // 10) for _, _, v in parts]
    for i in sorted(range(4), key=lambda i: -(parts[i][2] % 10))[:10 - sum(cells)]:
        cells[i] += 1
    if 1 <= bad and not cells[0]:       # 정체가 조금이라도 있으면 한 칸은 보인다
        cells[cells.index(max(cells))] -= 1
        cells[0] = 1
    share = [f"{name} {int(round(v))}%" for _, name, v in parts if round(v) >= 1 or name == "정체"]
    who = PROVIDER_KO.get(route.get("provider"))
    return "".join(c[0] * n for c, n in zip(parts, cells)) + " " + (f"{who} 기준 " if who else "") + " · ".join(share)


def _screen_text(t):
    """음성 표기 → 화면 표기(킬로미터 → km, 퍼센트 → %, 섭씨 영하 6도 → -6°C)."""
    t = re.sub(r"섭씨 (영하 )?(\d+)도", lambda m: f"{'-' if m.group(1) else ''}{m.group(2)}°C", t or "")
    t = re.sub(r"약 (\d+)킬로미터 앞 부근", r"\1km 앞", t)
    return t.replace("킬로미터", "km").replace("퍼센트", "%")


def _screen_loc(road, loc):
    m = re.match(r"^(.+?)에서 (.+) 구간$", loc or "")
    return _screen_text(f"{road} {m.group(1)} → {m.group(2)}" if m else f"{road} {loc or '위치 미확인'}")


def screen_view(bundle, now, n_min, m_min, jams, signs, slows, works, accidents, hazards, unsure, seg_known, ev_ok, proposal):
    """앱 화면용 Markdown. 음성 문장과 같은 값을 쓴다. 표는 세 칸까지만 쓴다(휴대폰에서 칸이 많으면 글자가 끊긴다)."""
    if n_min is None:
        return None
    plan = bundle.get("plan") if _ok(bundle.get("plan")) else {}
    route, dest, origin = plan.get("route") or {}, bundle.get("destName"), bundle.get("originName")
    head = f"**🚗 {fmt_dur(n_min)} ~ {fmt_dur(m_min)}" + (f" · {fmt_clock(arrival(now, n_min))} 무렵 도착" if now else "") + "**"
    info = [f"{origin} → {dest}" if origin else f"{dest}까지"] if dest else []
    if route.get("distanceKm"):
        info.append(f"{int(route['distanceKm'] + 0.5)}km")
    if route.get("tollWon"):
        info.append(f"통행료 {int(route['tollWon']):,}원")

    row = lambda kind, x, *note: (f"{SCREEN_ICON.get(kind, '⚠️')} {kind}", _screen_loc(x["road"], x["loc"]), " · ".join(n for n in note if n))
    rows = [row(h["kind"], h, "제설 작업 중" if h["work"] else "") for h in hazards]
    rows += [row("정체", x) for x in jams]
    rows += [row("정체", x, f"{x['km']}km" if x["km"] else "", "교통량 증가" if x["cause"] else "", "전광판") for x in signs]
    rows += [row(e["kind"], e, e["lane"].strip()) for e in accidents]
    rows += [row("서행", x) for x in slows] + [row("공사", e, e["lane"].strip()) for e in works]
    more, rows = len(rows) - SCREEN_ROWS, rows[:SCREEN_ROWS]
    wide = 3 if any(x[2] for x in rows) else 2          # 내용 칸이 모두 비면 두 칸으로 줄인다
    table = "\n".join("| " + " | ".join(x[:wide]) + " |" for x in [("구분", "위치", "내용"), ("---",) * 3] + rows)
    # '없습니다' 줄은 눈길이나 확인 필요가 하나라도 있으면 쓰지 않는다. 안전하다는 말로 들린다(2026-12-27 실제 답변)
    clear = seg_known and not rows and not unsure
    if not rows:
        table = f"✅ 고속도로에 확인된 {'정체, 사고, 공사가' if ev_ok else '정체가'} 없습니다." if clear else None

    check = "🔎 확인 필요: 없음"          # 늘 쓰는 줄이다. 빼먹은 것과 없는 것을 구별한다
    if unsure:
        shown, rest = unsure[:LIMITS["unsure"]], len(unsure) - LIMITS["unsure"]
        zones = list(dict.fromkeys(x["zone"] for x in shown))
        named = [f"{z}의 " + ", ".join(f"{x['road']} {x['kind']}{'·제설' if x['work'] and x['kind'] != '제설' else ''}" for x in shown if x["zone"] == z)
                 for z in zones]
        check = f"🔎 확인 필요: {', '.join(named)}{f' 외 {rest}개 노선' if rest > 0 else ''}. 지나는 길인지는 확인되지 않았습니다."

    weather = [f"{k} {_screen_text(v)}" for k, v in (("출발", weather_phrase(bundle.get("weatherOrigin"))),
                                                    ("도착", weather_phrase(bundle.get("weatherDest")))) if v]
    battery, stop = battery_sentence(plan, bundle.get("vehicleSoc")), charge_stop(bundle, plan)
    unknown = [] if seg_known else ["정체 구간 목록은 확인되지 않아 전광판 안내를 썼습니다." if signs else "정체 구간 목록은 확인되지 않았습니다."]
    if not ev_ok and not accidents:
        unknown.append(CAUSE_UNKNOWN)
    jam_line = None                       # 표에 정체가 없는데 목록은 정상이면, 언제 자료로 없다고 하는지 밝힌다
    if seg_known and not clear and not jams and not slows:
        at = min((t for t in (parse_time(r.get("measuredAt"))[0] for _, r in congestion_sources(bundle) if _ok(r)) if t), default=None)
        jam_line = "🚦 고속도로 정체·서행: 확인된 구간 없음" + (f" ({fmt_clock(at)} 자료)" if at else "")
    offer = None
    if proposal:
        toll = f" · 통행료 +{proposal['tollDiff']:,}원" if proposal["tollDiff"] > 0 else ""
        offer = f"🔀 {proposal['name']}: 약 {fmt_dur(proposal['saveMin'])} 빠름{toll}. 경로를 바꿀까요?"
    # 기준 시각은 답하는 시각이 아니라 자료를 조회한 시각이다. 앞 결과를 다시 쓰면 그대로 두고, 도착만 지금 출발로 다시 센다
    asked, _ = parse_time(bundle.get("planAt") or (bundle.get("events") or {}).get("checkedAt"))
    foot = [f"{fmt_clock(asked)} 조회" if asked else "조회 시각 미확인"]
    if asked and now and now - asked >= timedelta(minutes=REUSE_NOTE_MIN):
        foot.append(f"도착은 {fmt_clock(now)} 출발 기준")
    foot += (["출처: " + ", ".join(x.split()[0] for x in str(plan["attribution"]).split(";") if x.strip())]    # 기관 이름만
                                                          if plan.get("attribution") else [])
    blocks = [head, " · ".join(info), traffic_bar(plan), table, f"그 밖에 {more}곳" if more > 0 else None, check,
              "🌡️ " + (" · ".join(weather) or FALLBACK_WEATHER),
              "🪫 " + _screen_text(battery) if battery else
              f"🔋 충전 권장: {spoken(stop['name'])} · {int(round(stop['km']))}km 앞 (출발 잔량 {int(round(bundle['vehicleSoc']))}% 기준)" if stop else None,
              jam_line, "❔ " + " ".join(unknown) if unknown else None, offer, " · ".join(foot)]
    return "\n\n".join(x for x in blocks if x)         # 빈 줄이 없으면 한 줄로 붙어 보인다


def main(argv):
    args = [a for a in argv if not a.startswith("--")]
    src = sys.stdin if not args or args[0] == "-" else open(args[0], encoding="utf-8")
    with src:
        bundle = json.load(src)
    if isinstance(bundle.get("bundle"), dict):   # 테스트 시나리오 파일도 그대로 받는다
        bundle = bundle["bundle"]
    out = brief(bundle)
    if "--json" in argv:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    elif "--screen" in argv and out.get("screen"):      # 앱 화면용(route). 없으면 음성 문장
        print(out["screen"])
    else:
        print(out["text"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
