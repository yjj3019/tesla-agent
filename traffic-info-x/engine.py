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
실제 응답(2026-12-27 이후 형식)을 따른다.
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
BUDGET_SEC = {"short": 15, "long": 35, "core": 20}      # core: "짧게"라고 했을 때(3-G)
LIMITS = {"short": 3, "long_jam": 5, "long_slow": 3, "long_work": 3, "cause": 3, "vms": 3, "hazard": 2, "spots": 3, "unsure": 2}
TMAP_JOIN_KM = 2               # 티맵 정체 조각: 같은 도로·등급이고 사이가 이 안이면 한 곳으로 본다
TMAP_MIN_KM = 1               # 합친 길이가 이보다 짧은 조각은 말하지 않는다
TMAP_COVER_PCT = 50           # 티맵 자료가 경로의 이만큼은 있어야 '없습니다'라고 말한다
STOP_NEAR_KM = 30             # 지명 없는 사고·고장차는 이 안에 있는 휴게소를 기준으로 말한다
ARRIVAL_NEAR_MIN = 60         # 도착지 예보 시각이 도착 예상 시각에서 이만큼 안이어야 쓴다
GAP_KM = 20                   # 티맵 자료가 없는 고속도로가 이만큼 길면 자료가 없다고 밝힌다
ACCIDENT_KO = {"고장차량": "고장차"}      # 도구의 type → 말할 이름. 여기 없으면 type을 그대로 쓴다(사고, 낙하물, 통제, 보행자, 지반침하 …)
INCIDENT_LATER = ("고장차", "낙하물")      # 줄여 말할 때 뒤로 보내는 것
INCIDENT_SKIP = r"정체|지체|차량증가|홍보|안내|과속"      # 정체는 tmapJams·signJams로 말하고, 홍보·안내는 돌발이 아니다
INCIDENT_TEXT = r"보행자|역주행|낙하물|화재|지반침하"      # type이 기타일 때 문구에서 찾는 돌발. 기타는 대부분 휴게소 안내문이라 나머지는 말하지 않는다
INCIDENT_FIRST = ("사고", "고장차량", "낙하물", "통제")
INCIDENT_ETC = "돌발 상황"        # type을 우리말 이름으로 읽을 수 없을 때
# 노면·기상 위험. 공사·사고가 아니라 안전 정보로 따로 말한다(문구에서 찾고, 위에서부터 먼저 맞는 것)
HAZARDS = (("살얼음", r"살얼음|결빙|빙판|블랙\s*아이스"), ("눈길", r"눈길|적설|강설|대설|폭설"), ("안개", r"안개"),
           ("강풍", r"강풍|돌풍"), ("빗길", r"빗길|강우|호우|폭우"), ("침수", r"침수"))
WET = "젖은 노면"              # '노면습기 주의'. 기온이 WET_MAX_C 이하라 얼 수 있을 때만 말한다
WET_RX = r"노면\s*(?:습기|젖)|젖은\s*노면"
WET_MAX_C = 3                 # 도로제설업무 수행요령의 예비살포 기준은 대기 4도 이하·노면 2도 이하. 기온 3도에서도 노면은 얼 수 있다
# 도로가 아니라 시설 안내인 문구. '화장실 이용불가 (배관결빙)'의 결빙은 살얼음이 아니다. 도로 이야기가 조금이라도 섞이면 위험으로 남긴다
PIPE_RX = r"(?:배관|수도관|급수관|배수관|상수도|하수도|물탱크)\s*[이의]?\s*(?:결빙|동결|침수)"
FACILITY_RX = r"화장실|주유소|충전소|충전기|편의점|매장|식당|샤워실|수유실|라운지"
CLOSED_RX = r"(?:이용|사용)\s*(?:불가|중지)|중단|폐쇄|단수|휴업|고장"
ROAD_RX = r"노면|도로|본선|차로|갓길|진입|진출|램프|터널|교량|구간|주의|감속|서행|운행|주행|통행"
SNOW_WORK_KM = 5              # 눈길에 바로 이어진 제설이 이보다 짧으면 따로 적지 않는다
SNOW_WORK = r"제설|예비\s*살포|제빙|염화칼슘"      # type은 공사로 오지만 도로 공사가 아니다
WORK_TYPE = "공사"
PROVIDER_KO = {"kakao": "카카오", "tmap": "티맵", "osrm": "추정"}
END_COORDS = {"부산": (35.18, 129.08), "서울": (37.57, 126.98), "인천": (37.46, 126.71), "강릉": (37.75, 128.90),
              "목포": (34.81, 126.39), "춘천": (37.88, 127.73), "창원": (35.23, 128.68), "양평": (37.49, 127.49)}
CONGESTION_PAGE = 50          # highway_get_congestion 한 번에 받을 최대 건수(도구 상한). 기본값 20은 전국 결과가 잘린다
# 노선의 기점·종점 도시. 정체 항목의 '기점 방향/종점 방향'을 휴게소 진행 방향(예: 부산)과 맞추는 데 쓴다.
# 노선명에 '(순천-부산)'처럼 구간이 적혀 있으면 그 값을 먼저 쓴다. 표에 없는 노선은 방향으로 거르지 않는다.
ROAD_ENDS = {"경부": ("부산", "서울"), "영동": ("인천", "강릉"), "서해안": ("목포", "서울"),
             "중앙": ("부산", "춘천"), "중부내륙": ("창원", "양평")}

JAM_UNKNOWN = "정체 정보는 확인되지 않았고 "       # 정체 목록을 쓸 수 없을 때 공사·전광판 문장 앞에 붙인다

FALLBACK_WEATHER = "날씨는 확인되지 않았습니다."
FALLBACK_SEG = {"route": "정체 정보는 확인되지 않았습니다.", "nearby": "주변 구간 정보는 확인되지 않았습니다."}
FALLBACK_ETA = "예상 소요는 확인되지 않았습니다."
ALT_NONE = "경로 비교 결과 10분 이상 빨라지는 길은 없습니다."      # 비교는 됐고 모든 대안이 단축 부족(C)일 때만
ALT_UNKNOWN = "더 빠른 대안 경로는 확인되지 않았습니다."          # 비교 결과가 없거나 근거가 부족할 때
NEARBY_S3 = f"주변 {NEARBY_KM}킬로미터 안의 정보입니다."
NO_CAUSE = "확인된 사고나 공사는 없습니다."
CAUSE_UNKNOWN = "사고 정보는 확인되지 않았습니다."
WET_BRIEF = "노면이 젖어 얼 수 있는 구간도 있습니다."
LACK = "사고나 눈길 정보를 다 받지 못해 빠진 것이 있을 수 있습니다."      # 돌발 자료가 모자람. 답 앞에서 말하고 '없습니다'는 하지 않는다
OLD_RX = r"(?:(\d+)\s*시간\s*)?(?:(\d+)\s*분\s*)?전\s*(?:것|자료)|오래된"      # '도로 이벤트 자료가 126분 전 것입니다'. 모자란 것이 아니라 오래된 것이다
CORE_NONE = "확인된 사고나 눈길은 없습니다."             # 짧은 답(3-G). 공사와 정체는 뺀 것이지 없는 것이 아니므로 말하지 않는다
NO_SOURCE = "경로 교통정보를 받지 못해 정체 구간과 예상 소요를 확인하지 못했습니다."
TMAP_CLEAR = "자료가 있는 구간에는 정체나 서행이 없습니다."
TMAP_SHORT = "자료가 있는 구간에는 1킬로미터 이상 이어진 정체나 서행이 없습니다."      # 짧은 것은 있다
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


def events_warning(plan, events):
    """돌발 자료 경고 → (모자란지, 오래됐는지, 몇 분 전 자료인지). 계획의 warnings 가운데 돌발 이야기와 이벤트 목록의 dataWarning을 본다.
    '126분 전 것입니다'처럼 오래됐다고만 하면 빠진 것이 아니다. 뜻을 모르는 dataWarning은 모자란 것으로 본다."""
    told = [str(w) for w in (plan or {}).get("warnings") or [] if re.search(r"돌발|사고|눈길|이벤트", str(w))]
    own = [str(events["dataWarning"])] if _ok(events) and events.get("dataWarning") else []
    old = [m for m in (re.search(OLD_RX, w) for w in told + own) if m]
    lack = any(re.search(r"못했|못하고|못해|빠졌|빠진", w) for w in told + own) or any(not re.search(OLD_RX, w) for w in own)
    ages = [int(m.group(1) or 0) * 60 + int(m.group(2) or 0) for m in old]
    return lack, bool(old), max(ages, default=0) or None


def events_notice(lack, old, age):
    """답 앞에서 말할 문장. 둘 다면 한 문장으로 줄인다. 나이는 60분 미만이면 10분, 넘으면 30분 단위로 반올림한다."""
    if not old:
        return LACK if lack else None
    step = 10 if (age or 0) < 60 else 30
    when = f"약 {fmt_dur(max(step, int(age / step + 0.5) * step))} 전" if age else "오래된"
    return f"사고와 눈길 정보가 {when} 자료라 지금과 {'다르거나 빠진 것이 있을' if lack else '다를'} 수 있습니다."


# ── 수집 결과 해석 ─────────────────────────────────────────────────────────────────────────
def weather_phrase(w):
    """weather_get_forecast 결과(tempC, sky) → '맑음 섭씨 14도'. null이면 '모름'이라 쓰지 않는다."""
    if not _ok(w) or w.get("tempC") is None:
        return None
    label = spoken(w.get("sky") or "") or None
    if not label or not w.get("issuedAt"):   # 발표 시각을 모르면 언제 값인지 알 수 없다
        return None
    seen = (w.get("observed") or {}).get("tempC")        # 지금 기온은 관측값이 있으면 그것을 쓴다(도착 시각 예보에는 관측이 없다)
    t = int(round(float(w["tempC"] if seen is None else seen)))
    temp = f"섭씨 영하 {abs(t)}도" if t < 0 else f"섭씨 {t}도"
    return f"{label} {temp}"


def weather_pair(bundle, w1):
    """'날씨는 맑음 섭씨 2도이고 도착 무렵 수원시청은 눈 섭씨 영하 2도입니다.' 도착지나 그 예보를 모르면 None."""
    w2 = arrival_weather(bundle)
    return f"날씨는 {w1}이고 {w2}입니다." if (w1 and w2) else None


def arrival_weather(bundle):
    """'도착 무렵 수원시청은 눈 섭씨 영하 2도'"""
    dest = spoken(bundle.get("destName") or "").replace(" ", "")
    w2 = weather_phrase(bundle.get("weatherDest"))
    return f"도착 무렵 {dest}{josa(dest)} {w2}" if (w2 and dest) else None


def arrival_forecast(bundle, now, n_min):
    """도착 시각의 예보일 때만 weatherDest를 돌려준다. 지금 날씨를 도착 때 날씨처럼 말하지 않는다."""
    w = bundle.get("weatherDest")
    at = parse_time(w.get("forecastFor"))[0] if _ok(w) else None
    if at is None or now is None or n_min is None:
        return None
    return w if abs(at - (now + timedelta(minutes=n_min))) <= timedelta(minutes=ARRIVAL_NEAR_MIN) else None


def dest_wet(bundle):
    """도착 무렵 도착지에 비나 눈이 오는지. 차에서는 소리로만 들으므로 이때는 도착지 날씨를 빼지 않는다."""
    return bool(weather_phrase(bundle.get("weatherDest")) and re.search(r"비|눈|소나기|빗방울", bundle["weatherDest"]["sky"]))


def _expressway(name):
    n = re.sub(r"\([^)]*\)|\s", "", str(name or ""))
    return bool(re.search(r"(고속도로|고속국도|선|지선)$", n)) or bool(re.match(r"^\d+번", n))


def _cameras(plan):
    """경로상 단속 카메라 중 반대 방향 의심이 아닌 것(출발점부터). detail=full로 부른 계획에만 items가 있다."""
    items = ((plan or {}).get("cameras") or {}).get("items") or []
    cams = [c for c in items if c.get("road") and not c.get("maybeOpposite")]
    return sorted(cams, key=lambda c: c.get("km") or 0)


def route_roads(bundle):
    """경로가 지나는 노선 {키: 부를 이름}과 주요 도로(도로공사 목록을 쓸 때만 필요하다). 번들의 routeRoads(내비 경로), 단속 카메라의 road,
    충전 정류장의 route를 합친다. 지나는 휴게소(stops)의 route는 옆으로 스치는 노선이 섞이므로
    카메라에서 노선을 못 얻었거나 카메라 목록이 잘렸을 때만 쓴다."""
    plan = bundle.get("plan") or {}
    cams = [c for c in _cameras(plan) if _expressway(c["road"])]
    camera_info = plan.get("cameras") or {}
    cut = (camera_info.get("total") or 0) > len(camera_info.get("items") or [])
    names = list(bundle.get("routeRoads") or []) + [c["road"] for c in cams]
    names += [s["route"] for s in plan.get("chargingStops") or [] if s.get("route")]
    names += [e["road"] for e in plan.get("events") or [] if e.get("onRoute") is True and _expressway(e.get("road"))]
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


def _place(text):
    """'신갈분기점부근' → '신갈 분기점'. '부근'은 loc_phrase가 필요할 때만 붙인다."""
    t = re.sub(r"\s*부근$", "", spoken(re.sub(r"휴게소\s*E-?pit", "휴게소", str(text or ""), flags=re.I)))
    t = re.sub(r"\s*지나\s*(\d+)(?:\.\d+)?\s*km$", r" \1킬로미터 지난 곳", t)       # '마장휴게소 지나 4km'(국토부 지점 어림)
    return re.sub(r"(?<=[가-힣])\s*(분기점|나들목|휴게소|요금소|터널)$", r" \1", t).strip()


def zone_location(conzone):
    """'신탄진IC-남청주IC' → ('신탄진 나들목', '남청주 나들목')."""
    parts = [_place(p) for p in re.split(r"\s*(?:-(?!pit)|[~→])\s*", str(conzone or "")) if p.strip()]
    parts = [p for p in parts if p]
    return tuple(parts[:2]) if parts else ()


def loc_phrase(points):
    # '괴산 나들목에서 괴산 구간'처럼 두 끝이 같은 곳이면 한 지점으로 말한다
    ends = sorted({points[0], points[-1]}, key=len) if points else []
    if len(ends) == 2 and re.fullmatch(re.escape(ends[0]) + r" (나들목|분기점|요금소|휴게소)", ends[1]):
        points = ends[1:]
    if len(points) >= 2 and points[0] != points[-1]:
        return f"{points[0]}에서 {points[-1]} 구간"
    if points:
        p = points[0]
        return p if re.search(r"부근|구간|방향|지난 곳", p) else f"{p} 부근"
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
    dropped = {"stale": 0, "offRoute": 0, "closure": 0, "opposite": 0, "noPlace": 0}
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
            dropped["noPlace"] += 1     # 어디인지 모르는 정체. 말하지는 못해도 '없습니다'라고 하지 않는다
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


# ── 경로 정체 (계획의 tmapJams·signJams. 서버가 경로와 방향에 맞춰 고른 것이라 다시 거르지 않는다) ─────────────
def sign_jams(plan, now):
    """전광판 정체(지나는 순서). 20분 이내에 받았고 방향이 적힌 것만."""
    res = (plan or {}).get("signJams")
    if not isinstance(res, dict) or not age_ok(res.get("collectedAt"), now, FRESH_WARNED_MIN):
        return []
    out = []
    for it in sorted(res.get("items") or [], key=lambda x: x.get("fromKm") if x.get("fromKm") is not None else 1e9):
        pts = jam_points(it.get("section"))
        if not pts or not it.get("direction"):      # 방향이 없으면 반대 차로일 수 있다(2026-12-27 상행 경로에 하행 '신갈(분) → 기흥'이 왔다)
            continue
        # '구간 거리'는 두 지명 사이의 거리지 전광판이 알린 정체 길이가 아니다
        km = it.get("lengthKm") if it.get("lengthBasis") != "구간 거리" else None
        out.append({"key": road_key(it.get("road")), "road": spoken(it.get("road")), "points": pts, "loc": loc_phrase(pts),
                    "km": int(round(km)) if km and km >= 1 else None, "cause": it.get("cause") == "교통량 증가",
                    "from": it.get("fromKm"), "to": it.get("toKm"), "size": it.get("lengthKm") or 0, "at": len(out)})
    for rank, f in enumerate(sorted(out, key=lambda x: (-x["size"], x["at"]))):
        f["rank"] = rank
    return out


def jam_points(section):
    """'논산JC → 연무IC' → ['논산 분기점', '연무 나들목'], '남양주TG 지나서'·'둔내터널까지' → 한 지점."""
    return list(zone_location(re.sub(r"\s*(까지|지나서|부근)$", "", str(section or "").strip())))


def tmap_jams(plan, now):
    """티맵 정체 → {at, jams, slows, signs, gaps, clear, short} 또는 None(칸이 없거나 30분을 넘음).
    한 정체가 여러 조각으로 오므로 이어진 조각을 합친다. 합치지 않으면 정체 수가 부풀어 지연과 대안 조건이 틀린다.
    signs는 티맵 조각과 겹치지 않는 전광판 정체, gaps는 티맵 자료가 없는 긴 고속도로다.
    clear는 말할 정체가 없음, short는 1킬로미터 미만이라 말하지 않은 정체가 있음(그냥 '없습니다'라고 하면 틀린다)."""
    res = (plan or {}).get("tmapJams")
    if not isinstance(res, dict) or not age_ok(res.get("observedAt"), now, FRESH_SEGMENT_MIN):
        return None
    every = res.get("items") or []
    items = sorted((x for x in every if x.get("fromKm") is not None and x.get("toKm") is not None), key=lambda x: x["fromKm"])
    rows = []
    for it in items:
        pts, grade = jam_points(it.get("section")), "정체" if it.get("level") == "정체" else "서행"
        # 도로 이름이 없는 조각은 '경로'라고 한다. 앞 항목의 도로로 들리지 않게 한다
        k, road, size = road_key(it.get("road")), spoken(it.get("road")) or "경로", it.get("lengthKm") or it["toKm"] - it["fromKm"]
        last = next((r for r in reversed(rows) if r["grade"] == grade), None)
        if last and last["key"] == k and it["fromKm"] - last["to"] <= TMAP_JOIN_KM:
            last.update(ends=(last["ends"][0], pts[-1:]), to=it["toKm"], size=last["size"] + size)
            continue
        rows.append({"key": k, "road": road, "grade": grade, "ends": (pts[:1], pts[-1:]), "from": it["fromKm"], "to": it["toKm"], "size": size})
    short, rows = any(r["size"] < TMAP_MIN_KM for r in rows), [r for r in rows if r["size"] >= TMAP_MIN_KM]
    for r in rows:
        r["named"] = all(r["ends"])                 # 한쪽 끝이라도 이름이 없으면 시작 자리와 길이로 말한다
        r["loc"] = loc_phrase(r["ends"][0] + r["ends"][1]) if r["named"] else km_location(r["from"], rest_stops(plan))
        r["km"] = int(r["size"] + 0.5)
    lap = lambda x: any(None not in (x["from"], x["to"]) and r["from"] <= x["to"] and x["from"] <= r["to"] or
                        x["from"] is None and r["key"] == x["key"] for r in rows)
    gaps = {}
    for u in res.get("unknown") or []:
        if u.get("road"):
            gaps[spoken(u["road"])] = gaps.get(spoken(u["road"]), 0) + (u.get("lengthKm") or 0)
    return {"at": parse_time(res["observedAt"])[0], "jams": [r for r in rows if r["grade"] == "정체"],
            "slows": [r for r in rows if r["grade"] == "서행"], "signs": [x for x in sign_jams(plan, now) if not lap(x)],
            "gaps": [r for r, km in gaps.items() if km >= GAP_KM], "short": short and not rows,
            "clear": not rows and len(items) == len(every) and ((plan or {}).get("trafficCoveragePct") or 0) >= TMAP_COVER_PCT}


def tmap_sentences(tm, jams, slows, signs, works, gaps=True, size=True, lanes=True):
    """티맵 정체를 쓸 때의 구간 문장들. 어디 자료이고 몇 시 것인지 밝힌다. 공사는 티맵 자료가 아니라 따로 말한다."""
    tail = lambda x: f"{'' if x['named'] else '부터'} {x['km']}킬로미터" if size else ""
    say = lambda rows, before=None: spoken_items(rows, tail, before)
    seg = seg_sentence(say(jams), say(slows, jams[-1]["key"] if jams else None), [])
    first = f"{fmt_clock(tm['at'])} 티맵 " + (f"기준 {seg}" if seg else TMAP_SHORT if tm["short"] else TMAP_CLEAR)
    vms = vms_clause(signs) + "습니다." if signs else None
    if vms and not seg:                 # '없습니다'로 끊으면 정체가 없는 줄 안다. 전광판 정체까지 한 문장으로 잇는다
        first, vms = f"{fmt_clock(tm['at'])} 티맵 자료에는 {'1킬로미터 이상 이어진 ' if tm['short'] else ''}정체가 없지만 {vms}", None
    names = tm["gaps"][:2]
    return [first, vms,
            f"공사 구간은 {', '.join(work_items(works, lanes))}입니다." if works else None,
            f"{(josa(names[0], ('과 ', '와 '))).join(names)}{josa(names[-1])} 정체 자료가 없습니다." if names and gaps else None]


def top_signs(signs, n):
    """우선순위가 높은 n개를 지나는 순서대로."""
    return [x for x in signs if x["rank"] in sorted(y["rank"] for y in signs)[:n]]


def clip_names(point):
    """'(5K)-남원분기점(58.3K)' → '진입 지점(5K)-남원분기점(58.3K)'. 서버는 경로가 그 도로를 타거나 빠지는 곳에서 구간을 자르고 이름을 비운다.
    그대로 두면 '남원 분기점 부근'이 되어 앞쪽 53킬로미터가 사라진다."""
    p = str(point or "").strip()
    return re.sub(r"-\s*\((?=\d)", "-나가는 지점(", re.sub(r"^\((?=\d[^)]*\)\s*-)", "진입 지점(", p))


def rest_stops(plan):
    """계획이 지나는 휴게소 [(이름, km)]. '오수 휴게소'는 붙여 쓰고 '안성휴게소 E-pit'의 뒤는 뗀다. '휴게소'가 없는 이름은 버린다."""
    plan, out = plan or {}, []
    for s in (plan.get("stops") or []) + (plan.get("chargingStops") or []):
        m = re.match(r"([가-힣]+)\s*휴게소", str(s.get("name") or "").strip())
        if m and s.get("km") is not None:
            out.append((m.group(1) + "휴게소", s["km"]))
    return out


NOT_PLACE = r"방향|(?<!교)차로"      # 지명 자리에 온 방향·차로. '옥산교차로'는 지명이다


def event_location(e, stops=()):
    """이벤트 위치 문구. point(이전 이름 location)가 없으면 text의 '::도로::A::B::'에서 구간을, 그것도 없으면
    fromKm(옆에서 만나는 것은 atKm)에 가까운 휴게소를 기준으로 말한다. 휴게소도 없으면 '약 N킬로미터 앞'. 모르면 빈 문자열."""
    pts = zone_location(clip_names(e.get("point") or e.get("location")))
    if pts:
        return loc_phrase(pts)
    parts = [x.strip() for x in str(e.get("text") or "").split("::")]
    if len(parts) >= 4 and parts[2]:
        a, b = spoken(parts[2]), spoken(parts[3])
        if a and b and a != b and not re.search(NOT_PLACE, b):
            return f"{a}에서 {b} 구간"
        if a and not re.search(NOT_PLACE, a):
            return loc_phrase([a])
    km = e.get("fromKm") if e.get("fromKm") is not None else e.get("atKm")
    return km_location(km, stops) if km else ""


def short_stop(text):
    """낭독 예산을 넘으면 휴게소까지의 거리를 뺀다."""
    return re.sub(r"(휴게소) \d+킬로미터 (전|지난 곳)", r"\1 \2", text)


def km_location(km, stops=()):
    """지명 없이 km만 온 자리 → '오수휴게소 8킬로미터 전'. 가까운 휴게소가 없으면 '약 N킬로미터 앞 부근'."""
    if km < 1:
        return "출발지 부근"
    name, at = min(stops, key=lambda s: abs(s[1] - km), default=(None, None))
    if name is None or abs(at - km) > STOP_NEAR_KM:
        return f"약 {int(km + 0.5)}킬로미터 앞 부근"
    gap = 0 if abs(at - km) <= 1 else int(abs(at - km) + 0.5)
    return f"{name} " + (f"{gap}킬로미터 " + ("전" if at > km else "지난 곳") if gap else "부근")


def road_text(text):
    """안내 문구에서 시설 이야기를 뺀 나머지. 배관 결빙은 어디서든 빼고, '/'나 '::'로 나뉜 조각 가운데 시설을 못 쓴다는 말만 있는 것을 버린다."""
    parts = re.split(r"/|::", re.sub(PIPE_RX, "", text))
    return " / ".join(p for p in parts if not (re.search(FACILITY_RX, p) and re.search(CLOSED_RX, p) and not re.search(ROAD_RX, p)))


def incident_name(etype, text=""):
    """돌발 이름: '터널내보행자' → '보행자'. 문구가 '(갓길)보행자 처리중'이어도 type에는 '터널내'가 붙어 오므로 터널 안이라고 하지 않는다.
    처음 보는 type도 이름을 그대로 돌려줘 조용히 빠지지 않게 한다. 돌발이 아니면 None."""
    raw = str(etype or "").strip()
    if re.search(INCIDENT_SKIP, raw):
        return None
    name = re.sub(r"^(?:기타)?(?:터널\s*내)?\s*", "", raw)
    if name in ("", "돌발"):              # type이 '기타'거나 없다
        m = re.search(INCIDENT_TEXT, text)
        return m.group(0) if m else None
    return ACCIDENT_KO.get(name) or (name if re.fullmatch(r"[가-힣]{2,8}", name) else INCIDENT_ETC)


def is_incident(kind):
    """사고 자리에서 말할 종류인가(공사·제설·눈길·젖은 노면이 아닌 것)."""
    return kind not in (WORK_TYPE, "제설", WET, *(name for name, _ in HAZARDS))


def event_kind(e):
    """이벤트 → 말할 종류. 제설 작업은 type이 공사로 오고, 눈길·강풍은 기타나 기상 이름으로 온다. 도로 이야기가 아니면 None."""
    etype, text = e.get("type"), f"{e.get('type') or ''} {e.get('text') or ''}"
    if etype in INCIDENT_FIRST:            # 문구에 '공사'나 '빗길'이 있어도 종류는 type이 정한다
        return incident_name(etype)
    if etype == WORK_TYPE:
        return "제설" if re.search(SNOW_WORK, text) else WORK_TYPE
    body = road_text(e.get("text") or "")
    text = f"{etype or ''} {body}"      # type이 눈길·강풍이면 문구가 무엇이든 도로 위험이다
    return next((name for name, rx in HAZARDS + ((WET, WET_RX),) if re.search(rx, text)), None) or incident_name(etype, body)


def _lane(e):
    """'2차로 ', '1차로와 2차로 ', '갓길 '. 모르면 빈 문자열."""
    lanes = [n for n in e.get("blockedLanes") or [] if isinstance(n, int)]
    if lanes:
        return "와 ".join(f"{n}차로" for n in lanes[:2]) + " " if len(lanes) < 3 else f"{len(lanes)}개 차로 "
    text = str(e.get("text") or "")
    if e.get("type") == "통제":             # '<통제>::도로::A::B::1차로::…'. 한 차로만 막은 것을 전면 통제로 듣지 않게 한다
        m = re.search(r"::\s*(양방향 )?(\d(?:\s*,\s*\d)*)\s*차로\s*(?:::|$)", text)
        if m:
            nums = re.findall(r"\d", m.group(2))
            return (m.group(1) or "") + ("와 ".join(f"{n}차로" for n in nums) if len(nums) < 3 else f"{len(nums)}개 차로") + " "
    return "갓길 " if "갓길" in text else ""


def km_posts(point):
    """'영광(59.7K)-군산(146K)' → [('영광', 59.7), ('군산', 146.0)]. 이정이 없으면 빈 목록."""
    return [(_place(n), float(k)) for n, k in re.findall(r"([^()\-~]+)\((\d+(?:\.\d+)?)K\)", str(point or ""))][:2]


def _length(row):
    """그 줄의 길이(km). 이정이 없으면 경로 위 길이, 그것도 모르면 0."""
    return row["hi"] - row["lo"] if row["lo"] is not None else row["to"] - row["at"] if row["to"] is not None else 0


def _overlap(a, b, slack=0):
    """같은 도로의 두 줄이 겹치는 길이(km). 떨어져 있으면 None. 둘 다 이정이 있으면 이정으로, 하나라도 없으면('서평택IC 부근') 경로 위 km로 견준다.
    둘 다 안 되면 위치 이름이 같거나 짧은 제설일 때만 겹친 것으로 본다. 모른다고 겹쳤다고 하면 긴 제설 구간이 눈길 한 점에 묻힌다."""
    if None not in (a["lo"], b["lo"]):
        x, y, z, w = a["lo"], a["hi"], b["lo"], b["hi"]
    elif None not in (a["to"], b["to"]):
        x, y, z, w = a["at"], a["to"], b["at"], b["to"]
    else:
        return float("inf") if a["loc"] == b["loc"] or (a["kind"] == "제설" and _length(a) <= SNOW_WORK_KM) else None
    point = x == y or z == w            # 한 지점은 구간의 끝에 닿아도 그 구간 안이다
    near = x <= w + slack and z <= y + slack if point else x < w + slack and z < y + slack
    return max(0, min(y, w) - max(x, z)) if near else None


def _within(a, b):
    """이정이 없는 줄이 끼어 있을 때, 경로 위 km로 a가 b 안에 있는지. 이정이 둘 다 있으면 이어 붙이는 쪽에서 다룬다."""
    return None in (a["lo"], b["lo"]) and None not in (a["to"], b["to"]) and b["at"] <= a["at"] and a["to"] <= b["to"]


def _same_start(a, b):
    """두 줄이 같은 곳에서 시작하는지(3킬로미터 안). 경로 위 km를 모르면 시작 지점의 이름으로 본다."""
    if float("inf") not in (a["at"], b["at"]):
        return abs(a["at"] - b["at"]) <= 3
    name = lambda x: re.sub(r"(에서 .+ 구간| 부근)$", "", x["loc"])
    return name(a) == name(b)


def hazard_items(events):
    """눈길·살얼음·강풍 등과 제설 작업 → [{key, road, kind, loc, work}]. 같은 도로에서 이어진 구간은 하나로 합친다
    (일로-영광, 영광-군산, 군산-홍성 → 일로에서 홍성). work는 그 구간에서 제설도 하고 있는지."""
    merged, known = [], []              # known: 끝을 아는 제설(눈길 줄에 묻은 것도)
    # 눈길을 먼저 합치고, 제설은 작업마다 눈길과 겹치는지 본다. 제설끼리 먼저 합치면 눈길 밖으로 이어진 작업 구간이 눈길 한 줄에 묻혀 사라진다
    for e in sorted(events, key=lambda e: (e["kind"] == "제설", e["open"])):
        if e["kind"] != "제설" and e["kind"] not in dict(HAZARDS) and e["kind"] != WET:
            continue
        ks = [k for _, k in e["posts"]]
        row = {**{x: e[x] for x in ("key", "road", "kind", "loc", "at", "to")}, "posts": e["posts"], "work": False, "open": e["open"],
               "lo": min(ks) if ks else None, "hi": max(ks) if ks else None}
        if row["kind"] == "제설" and not row["open"] and _length(row):
            known.append(dict(row))
        # 눈길과 겹치거나, 눈길에 바로 이어진 짧은 작업(익산장수선 1킬로미터)은 그 눈길 줄에 붙인다
        size = _length(row)
        hit = [(m, _overlap(row, m, 3 if size <= SNOW_WORK_KM else 0)) for m in merged
               if e["kind"] == "제설" and m["kind"] in ("눈길", "살얼음") and m["key"] == row["key"] and not m["open"] and not row["open"]]
        hit = [(m, km) for m, km in hit if km is not None]
        for m, _ in hit:
            m["work"] = True
        # 작업 구간의 절반 넘게 눈길 밖이면 따로도 적는다. 1킬로미터 겹친다고 묻으면 나머지 14킬로미터가 사라진다(괴산-연풍)
        if hit and (size <= SNOW_WORK_KM or 2 * sum(km for _, km in hit) >= size):
            continue
        same = [m for m in merged if (m["key"], m["kind"]) == (row["key"], row["kind"])]
        if row["open"]:                 # 끝을 모르는 눈길·제설. 같은 곳에서 시작하는 구간이 있으면 그 구간이 끝을 알려 준다. 나머지는 길이를 모르므로 어디에도 묻지 않는다
            both = [m for m in merged if row["kind"] == "제설" and m["open"] and m["kind"] in ("눈길", "살얼음") and m["key"] == row["key"] and _same_start(row, m)]
            if both or any(row["kind"] == "제설" and _same_start(row, k) for k in known if k["key"] == row["key"]):
                for m in both:          # 같은 곳에서 시작하고 둘 다 끝을 모르면 한 줄이다
                    m["work"] = True
                continue
            twin = [m for m in same if _same_start(row, m)]
            if all(not m["open"] and not _length(m) for m in twin):
                merged = [m for m in merged if m not in twin] + [row]
            continue
        if any(m["loc"] == row["loc"] or _within(row, m) for m in same) or not (row["loc"] or row["kind"] != "제설"):
            continue
        for m in [m for m in same if _within(m, row)]:      # 앞에 적은 한 지점이 이 구간 안이면 구간만 남긴다
            merged.remove(m)
            same.remove(m)
        near = [m for m in same if None not in (m["lo"], row["lo"]) and row["lo"] <= m["hi"] + 3 and m["lo"] <= row["hi"] + 3]
        for m in near:                  # 3킬로미터 안에서 이어지면 합친다
            merged.remove(m)
            row["posts"], row["lo"], row["hi"] = row["posts"] + m["posts"], min(row["lo"], m["lo"]), max(row["hi"], m["hi"])
            row["at"], row["to"] = min(row["at"], m["at"]), None if None in (row["to"], m["to"]) else max(row["to"], m["to"])
        if near:
            down = e["posts"][0][1] > e["posts"][-1][1]        # 이정이 줄어드는 방향으로 가는지
            ends = sorted(row["posts"], key=lambda x: x[1], reverse=down)
            row["loc"] = loc_phrase([ends[0][0], ends[-1][0]])
        merged.append(row)
    rank = [name for name, _ in HAZARDS] + ["제설", WET]
    return sorted(merged, key=lambda m: (rank.index(m["kind"]), m["at"]))           # 종류마다 먼저 지나는 순서


def hazard_sentence(hazards, spots=LIMITS["spots"]):
    """'눈길 주의 구간은 서해안선 일로에서 홍성 구간이고 제설 작업 중입니다.' 종류는 둘까지, 종류마다 세 곳까지(먼저 지나는 순서).
    차에서는 음성이 전부라, 줄인 것은 수로 밝힌다('… 등 4곳', 셋째 종류부터는 hazard_rest). 끝을 모르는 것은 open_sentence에서 말한다."""
    hazards = [h for h in hazards if not h["open"]]
    kinds = list(dict.fromkeys(h["kind"] for h in hazards))[:LIMITS["hazard"]]
    parts, before = [], None
    for i, k in enumerate(kinds):
        every = [h for h in hazards if h["kind"] == k]
        items = [h for h in every if h["loc"]][:spots]
        rows = spoken_items(items, "", before) or [next(h["road"] for h in hazards if h["kind"] == k)]
        before = items[-1].get("key") if items else None
        parts.append((("그 밖의 " if "제설 작업 중" in parts else "") + "제설 작업 구간은 " if k == "제설" else f"{k} 주의 구간은 ") + ", ".join(rows) + (f" 등 {len(every)}곳" if len(every) > len(rows) else ""))
        # 제설은 그 작업을 하는 구간 바로 뒤에 붙인다. 뒤에 다른 위험(강풍 등)이 이어지면 그쪽 이야기로 들린다
        if any(h["work"] for h in hazards if h["kind"] == k) and not any(h["work"] for h in hazards if h["kind"] in kinds[i + 1:]):
            parts.append("제설 작업 중")
    text = ""
    for i, x in enumerate(parts):
        text += x + ("입니다." if i == len(parts) - 1 else "이며 " if x == "제설 작업 중" else "이고 ")
    return text or None


def open_sentence(hazards, spots=LIMITS["spots"], work=False):
    """'서해안선 서평택 부근부터 눈길이고 어디까지인지는 확인되지 않았습니다.' 국토부에서만 온 눈길·살얼음·제설은 시작점만 안다(endUnknown).
    fromKm과 toKm이 같아도 짧은 구간이 아니다. work=True면 제설만 말한다(안전 문장 뒤에 둔다). 눈길과 같은 곳에서 시작하는 제설은 눈길에 붙어 있다."""
    every = [h for h in hazards if h["open"] and (h["kind"] == "제설") == work]
    name = lambda h: "제설 작업 구간" if work else h["kind"] + (josa(h["kind"], ("과", "와")) + " 제설 작업 구간" if h["work"] else "")
    items = [h for h in every if h["loc"]][:spots]
    if not every:
        return None
    if not items:
        return f"{every[0]['road']}에 {name(every[0])}{josa(name(every[0]), ('이', '가'))} 있고 어디까지인지는 확인되지 않았습니다."
    return (", ".join(spoken_items(items, lambda h: f"부터 {name(h)}")) + (f" 등 {len(every)}곳" if len(every) > len(items) else "") +
            "이고 어디까지인지는 확인되지 않았습니다.")


def omitted_sentence(n):
    """서버가 많아서 싣지 않은 돌발(eventsOmitted). 내용을 모르므로 종류를 말하지 않는다."""
    return f"그 밖에 돌발 정보 {n}건이 더 있습니다." if n else None


def road_temp(bundle):
    """노면이 얼 만한지 볼 기온: 출발지의 지금 기온과 도착 무렵 예보 가운데 낮은 쪽. 둘 다 없으면 계획에 든 두 곳의 관측값. 모르면 None.
    길 중간의 기온은 받지 않으므로(호출을 늘리지 않는다) 한쪽이라도 낮으면 얼 수 있다고 본다."""
    pick = lambda w: None if not _ok(w) else (w.get("observed") or {}).get("tempC") if (w.get("observed") or {}).get("tempC") is not None else w.get("tempC")
    got = [t for t in (pick(bundle.get("weatherOrigin")), pick(bundle.get("weatherDest"))) if t is not None]
    if not got and _ok(bundle.get("plan")):
        got = [p["tempC"] for p in (bundle["plan"].get("weather") or {}).get("places") or [] if p.get("tempC") is not None]
    return min(got) if got else None


def split_wet(rows, temp):
    """안전 정보 → (눈길·제설 등, 말할 젖은 노면). 얼 만큼 춥지 않거나, 절반 넘게 눈길·살얼음·빗길·침수와 겹치면 젖은 노면은 뺀다."""
    rest = [r for r in rows if r["kind"] != WET]
    if temp is None or temp > WET_MAX_C:
        return rest, []

    def told(w):
        near = [_overlap(w, r) for r in rest if r["kind"] in ("눈길", "살얼음", "빗길", "침수") and r["key"] == w["key"]]
        near = [km for km in near if km is not None]
        return bool(near) and 2 * sum(near) >= _length(w)
    return rest, [w for w in rows if w["kind"] == WET and not told(w)]


def wet_sentence(wet, full=True):
    """'노면이 젖어 얼 수 있는 구간은 경부선 안성에서 판교 나들목 구간입니다.' 얼었다고 하지 않는다. 두 곳까지, 줄이면 있다는 말만 한다."""
    items = [w for w in wet if w["loc"]][:2]
    if not wet or not full or not items:
        return WET_BRIEF if wet else None
    return f"노면이 젖어 얼 수 있는 구간은 {', '.join(spoken_items(items))}" + (f" 등 {len(wet)}곳" if len(wet) > len(items) else "") + "입니다."


def hazard_rest(hazards):
    """안전 문장에 넣지 못한 셋째 종류부터: '그 밖에 안개 주의 구간도 있습니다.'"""
    kinds = list(dict.fromkeys(h["kind"] for h in hazards if not h["open"]))[LIMITS["hazard"]:]
    return f"그 밖에 {', '.join('제설 작업 구간' if k == '제설' else f'{k} 주의 구간' for k in kinds)}도 있습니다." if kinds else None


def unsure_sentence(rows):
    """'경로 부근 광주외곽순환선과 무안광주선의 눈길도 확인이 필요합니다.' 이름은 둘까지, 더 있으면 수를 밝힌다.
    종류가 섞이면 함께 말한다(제설만 있는 노선을 눈길이라고 하지 않는다)."""
    if not rows:
        return None
    names = list(dict.fromkeys(x["road"] for x in rows))
    text = ""
    for k in dict.fromkeys("제설 작업" if x["kind"] == "제설" else (x["lane"] if x["kind"] == "통제" else "") + x["kind"] for x in rows):
        text += (josa(text, ("이나 ", "나 ")) if text else "") + k
    return (f"경로 부근 {josa(names[0], ('과 ', '와 ')).join(names[:LIMITS['unsure']])}" +
            (f" 등 노선 {len(names)}개" if len(names) > LIMITS["unsure"] else "") + f"의 {text}도 확인이 필요합니다.")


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


def event_items(events, now, roads, observed_at, dirs=None, unsure=False, stops=()):
    """사고·공사 이벤트 → 현재 유효하고 경로 위인 것. observed_at은 수집 시각.
    onRoute(서버 판정)가 true면 쓰고 false면 버린다. null이면 지나는지 모르는 것이라 unsure=True로 부를 때만 돌려준다.
    onRoute 칸이 없는 이전 형식이면 도로 이름과 direction을 roads와 맞춘다.
    제설·눈길 같은 안전 정보는 kind로 구분해 함께 돌려준다."""
    if observed_at is not None and not age_ok(observed_at, now, FRESH_CAUSE_MIN):
        return []
    out = []
    for e in events or []:
        kind, posts = event_kind(e), km_posts(clip_names(e.get("point") or e.get("location")))
        if not kind:
            continue
        end, _ = parse_time(e.get("expectedEnd"))
        if end is not None and now is not None and end < now:
            continue
        start, _ = parse_time(e.get("startedAt"))
        if start is not None and now is not None and start > now + timedelta(minutes=5):
            continue                    # 예정 공사
        k = road_key(e.get("road"))
        on = e["onRoute"] if "onRoute" in e else True if k in roads else None if _expressway(e.get("road")) else False
        if on is False or (on is None) != unsure:
            continue
        if unsure and (not k or kind == WORK_TYPE):
            continue                    # 지나는지 모르는 공사는 말하지 않는다(대개 몇 달짜리 도로 공사다)
        got, want = _dir_of(e.get("direction"), road_ends(e.get("road"))), (dirs or {}).get(k)
        if e.get("onRoute") is None and got and want and got != want:
            continue                    # 반대 차로
        open_end, loc = e.get("endUnknown") is True, event_location(e, stops)      # 시작점만 알고 끝을 모른다
        if open_end:
            posts, loc = posts[:1], re.sub(r"^(.+?)에서 .+ 구간$", lambda m: loc_phrase([m.group(1)]), loc)
        out.append({"key": k, "road": roads.get(k) or spoken(e.get("road")), "kind": kind, "loc": loc, "lane": _lane(e),
                    "posts": posts, "open": open_end,
                    "at": next((e[x] for x in ("fromKm", "atKm") if e.get(x) is not None), float("inf")),
                    # 두 지점 사이인데 toKm이 없으면 어디까지인지 모른다. 한 지점으로 보면 긴 구간이 사라진다
                    "to": next((e[x] for x in (("fromKm", "atKm") if open_end else ("toKm",) if len(posts) > 1 else ("toKm", "fromKm", "atKm")) if e.get(x) is not None), None), "highway": _expressway(e.get("road"))})
    # 원인은 앞에서부터 고른다. 갓길 고장차가 실제 사고를 밀어내지 않게 고장차·낙하물을 뒤로 보낸다
    # 그 안에서는 먼저 지나는 순서다. 서버는 시작 시각 순으로 주므로 그대로 쓰면 줄여 말할 때 가장 가까운 곳이 빠진다
    return sorted(out, key=lambda e: (e["kind"] in INCIDENT_LATER, e["at"]))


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
    route = (bundle.get("plan") or {}).get("route") or {}
    provider, dist = route.get("provider"), route.get("distanceKm")
    same = [a for a in alts if a.get("provider") == provider] or alts
    base = min(same, key=lambda a: abs(a["driveMin"] - n_min)) if n_min else same[0]
    # 고속도로 우선은 비교 결과에 없다. 거리가 다르면 다른 길이므로 계획 값을 기준으로 삼고 같은 제공자의 대안만 견준다
    if n_min and dist and all(abs(a["distanceKm"] - dist) > max(3, dist * 0.03) for a in same):
        base = {**route, "min": n_min, "idx": None}
        alts = [{**a, "min": a["driveMin"], "other": a.get("provider") != provider} for a in alts]
    res["compared"], res["baseMin"] = True, base["min"]
    n_ref = n_min or base["min"]
    best, only_slower = None, True
    for a in alts:
        if a is base:
            continue
        why = []
        live = _live(a) and not a.get("other")
        if not live:
            why.append("제공자가 달라 견줄 수 없음" if a.get("other") else "교통 반영 부족")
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


def spoken_items(items, suffix="", before=None):
    """[{road, loc}] → 말할 항목. 같은 도로는 처음 나온 자리에 모으고 두 번째부터 도로명을 빼서
    '경부선 회덕 분기점에서 남청주 나들목 구간, 구미 나들목 부근'처럼 짧게 말한다(순서는 도로별 첫 등장 순).
    before는 바로 앞에서 말한 도로다. 첫 항목이 같은 도로면 도로명을 되풀이하지 않는다."""
    groups = {}
    for it in items:
        groups.setdefault(it.get("key") or it["road"], []).append(it)
    tail = suffix if callable(suffix) else (lambda _it: suffix)
    return [(f"{it['road']} " if i == 0 and (n or it.get("key") != before or before is None) else "") + it["loc"] + tail(it)
            for n, grp in enumerate(groups.values()) for i, it in enumerate(grp)]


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


def unknown_seg_sentence(signs, works, lead=JAM_UNKNOWN, lanes=True):
    """정체 목록을 쓸 수 없을 때의 구간 문장. 공사만 말하면 길이 뚫린 것으로 들리므로 모른다는 사실을 앞에 둔다."""
    parts = [vms_clause(signs)] if signs else []
    if works:
        parts.append("공사 구간은 " + ", ".join(work_items(works, lanes)))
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
    bundle = {**bundle, "weatherDest": arrival_forecast(bundle, now, n_min)}
    if n_min is None:
        fallback.append("eta")

    tm = tmap_jams(plan, now)
    if tm:                              # 계획에 정체가 있으면 도로공사 목록은 보지 않는다
        cong, dropped, covered, missing = tm["jams"] + tm["slows"], {}, tm["clear"], []
        seg_known = tm["clear"] or bool(cong)
    else:
        cong, dropped = congestion_items(bundle, now, roads)
        covered, missing = coverage(bundle, roads)
        seg_known = cong is not None and now is not None and covered and (bool(cong) or not dropped["noPlace"])
        cong = cong or []
    ev_res = bundle.get("events")
    warned = events_warning(plan, ev_res)
    lack = events_notice(*warned)       # 자료가 모자라거나 오래됐다는 문장. 있으면 '없습니다'라고 하지 않는다
    ev_status_ok = now is not None and _collection_ok(ev_res) and not lack
    omitted = (plan or {}).get("eventsOmitted")
    omitted = omitted if type(omitted) is int and omitted > 0 else 0
    observed = bundle.get("planAt") or (ev_res.get("checkedAt") if _ok(ev_res) else None)
    names = {**city_roads(plan), **roads}
    events = event_items(plan.get("events"), now, names, observed, dirs=route_dirs(bundle), stops=rest_stops(plan)) if plan else []
    hazards, wet = split_wet(hazard_items(events), road_temp(bundle))
    maybe = event_items(plan.get("events"), now, names, observed, unsure=True, stops=rest_stops(plan)) if plan else []
    maybe = [e for e in maybe if e["kind"] != WET]      # 젖은 노면은 지나는 길일 때만. 지나는 길인지 모르는 것
    unsure = hazard_items(maybe) + [e for e in maybe if is_incident(e["kind"])]

    jams = [c for c in cong if c["grade"] == "정체"]
    slows = [c for c in cong if c["grade"] == "서행"]
    works = [e for e in events if e["kind"] == "공사" and e["loc"]]
    accidents = [e for e in events if is_incident(e["kind"])]
    jam_unknown = not seg_known and not jams and not slows      # 받은 목록이 낡았거나 없거나 다 오지 않음
    every_sign = (tm["signs"] if tm else sign_jams(plan, now)) if tm or jam_unknown else []
    signs = top_signs(every_sign, LIMITS["vms"])
    has_seg_info = bool(jams or slows or works or signs or hazards or wet or unsure or accidents) or (seg_known and (tm is not None or main is not None))

    long_form = n_min is not None and n_min >= LONG_MIN and has_seg_info
    delay = delay_for(len(jams) + len(signs), len(slows), len(works) + len(hazards))
    delay_src = "table"
    tf = (bundle.get("travelForecast") or {}).get("matched") or {}
    if n_min and tf.get("carMinutes") and tf["carMinutes"] - n_min > delay:
        delay, delay_src = min(MAX_DELAY_MIN, tf["carMinutes"] - n_min), "travel_forecast"
    m_min = n_min + delay if n_min is not None else None
    battery = battery_sentence(plan, bundle.get("vehicleSoc"))

    core = bool(bundle.get("core"))     # "짧게": 소요와 안전만. 대안도 권하지 않는다
    if core:
        sents = _core(bundle, now, n_min, m_min, accidents, hazards, wet, unsure, seg_known or bool(jams or slows), ev_status_ok, plan, battery, lack, omitted)
        fmt = "core"
    elif long_form:
        sents, spoken_counts = _long(bundle, now, w1, n_min, m_min, jams, slows, works, accidents, hazards, wet, unsure,
                                     seg_known, ev_status_ok, plan, battery, jam_unknown, signs, tm, lack, omitted)
        fmt = "long"
    else:
        sents, spoken_counts = _short(bundle, w1, n_min, m_min, jams, slows, works, accidents, hazards, wet, unsure,
                                      seg_known, main, roads, battery, jam_unknown, signs, tm, lack, omitted)
        fmt = "short"
    if FALLBACK_SEG["route"] in sents:
        fallback.append("segments")

    # A(필요성)는 말에서 줄인 개수가 아니라 작업표 전체 개수로 본다(3-D).
    need = len(jams) + len(signs) >= 2 or any(w.get("highway", True) for w in works) or \
        (len(jams + signs) == 1 and any(e["key"] == (jams + signs)[0]["key"] for e in accidents))
    chosen = bundle.get("priority")     # 사용자가 고른 길(고속도로로, 무료도로로)이면 다른 길을 먼저 권하지 않는다
    need = need and not core and not chosen
    proposal, alt_reasons = (None, ["짧은 답"]) if core else (None, ["ETA 없음"]) if n_min is None else decide_alternative(bundle, now, n_min, need)
    next_calls = []
    if any(_truncated(res) and (not res.get("dataWarning") or _measured_ok(res, now)) for _, res in congestion_sources(bundle)):
        for k in missing[:3]:           # 잘린 정체 목록: 경로 노선별로 다시 받는다(쿼터 없음)
            next_calls.append({"tool": "highway_get_congestion", "args": {"road": k, "limit": CONGESTION_PAGE},
                               "why": "정체 목록이 잘려 이 노선의 정체를 모두 받지 못함"})
    if plan and not tm and now is not None and not congestion_sources(bundle):
        next_calls.append({"tool": "highway_get_congestion", "args": {"limit": CONGESTION_PAGE},
                           "why": "계획에 티맵 정체가 없거나 30분을 넘음"})
    if need and n_min is not None and bundle.get("compare") is None:
        next_calls.append({"tool": "highway_compare_routes", "args": {},
                           "why": "대안 제안 조건 A 성립, 경로 비교 결과 없음"})
    evidence = None
    screen = screen_view(bundle, now, n_min, m_min, jams, every_sign, slows, works, accidents, hazards, wet, unsure,
                         seg_known, ev_status_ok, proposal, tm, core, lack, omitted)
    if proposal:
        sents.append(proposal_sentence(proposal))
        at, _ = parse_time(bundle.get("compareAt"))
        evidence = " ".join(evidence_sentences(proposal, at or now)) if (at or now) else None
    return {
        "mode": "route", "format": fmt, "sentences": sents, "text": " ".join(sents), "screen": screen,
        "proposal": proposal, "evidence": evidence, "fallbackNeeded": fallback, "nextCalls": next_calls,
        "decisions": {"N": n_min, "M": m_min, "delay": delay, "delaySource": delay_src, "core": core,
                      "routeRoads": sorted(roads), "mainRoad": main,
                      "jam": len(jams), "slow": len(slows), "work": len(works), "accident": len(accidents),
                      "vmsJam": len(signs), "jamAll": len(jams) + len(signs), "hazard": len(hazards), "wet": len(wet), "unsure": len({x["key"] for x in unsure}),
                      "open": sum(h["open"] for h in hazards), "openWork": sum(h["open"] and h["kind"] == "제설" for h in hazards), "lack": warned[0], "old": warned[1], "notice": lack, "omitted": omitted,
                      "clear": "✅" in (screen or ""), "distanceKm": ((plan or {}).get("route") or {}).get("distanceKm"),
                      "incidentRows": [[_screen_loc(x["road"], x["loc"]), x["kind"], x["lane"].strip()] for x in accidents if x["loc"]],
                      "unsureRows": [[_screen_loc(x["road"], x["loc"]), x["kind"], x.get("lane", "").strip()] for x in unsure if x["loc"]],
                      "workRows": [[_screen_loc(w["road"], w["loc"]), work_note(w)] for w in works],
                      "source": "tmap" if tm else "list", "tmapAt": fmt_clock(tm["at"]) if tm else None, "gaps": tm["gaps"] if tm else [],
                      "hazardRoads": list(dict.fromkeys(h["road"] for h in hazards)), "unsureRoads": list(dict.fromkeys(x["road"] for x in unsure)),
                      "dropped": dropped, "segmentsKnown": seg_known,
                      "segmentsComplete": covered, "routeDirections": route_dirs(bundle), "alternative": alt_reasons,
                      "readSecs": round(read_secs([x for x in sents if not x.endswith("?")]), 1)},
    }


def work_note(w):
    """화면 내용 칸: '갓길 작업 중', '1차로 작업 중', 차로를 모르면 '작업 중'."""
    return (w["lane"] + "작업 중").strip()


def work_items(works, lanes=True):
    """말할 공사 항목. '서상에서 산청3터널 구간 갓길'처럼 차로를 뒤에 붙인다."""
    return spoken_items(works, lambda w: f" {w['lane'].strip()}" if lanes and w["lane"] else "")


def _short(bundle, w1, n_min, m_min, jams, slows, works, accidents, hazards, wet, unsure, seg_known, main, roads, battery, jam_unknown, signs, tm, lack, omitted):
    s1 = dest_wet(bundle) and weather_pair(bundle, w1) or (f"날씨는 {w1}입니다." if w1 else FALLBACK_WEATHER)
    room = LIMITS["short"]
    j = jams[:room]
    s = slows[:max(0, room - len(j))]
    wk = works[:max(0, room - len(j) - len(s))]
    if works and not wk and s:          # 공사는 대안 제안 조건이므로 서행 하나를 빼고서라도 말한다
        s, wk = s[:-1], works[:1]
    cause = None
    if len(j) == 1 and jams and not s and not wk and not tm:
        hit = next((e for e in accidents if e["key"] == jams[0]["key"]), None)
        cause = hit["kind"] if hit else None
    if tm and not jam_unknown:
        segs = tmap_sentences(tm, j, s, signs[:max(0, room - len(j) - len(s))], wk)
    else:
        if signs and works:             # 합쳐서 3개까지, 공사 한 곳은 남긴다
            signs = top_signs(signs, room - 1)
        seg = (unknown_seg_sentence(signs, works[:room - len(signs)]) if jam_unknown else
               seg_sentence(spoken_items(j), spoken_items(s), work_items(wk), cause))
        segs = [seg or (f"{roads[main]}{josa(roads[main])} 원활합니다." if (seg_known and main) else FALLBACK_SEG["route"])]
    s3 = f"예상 {fmt_dur(n_min)}에서 {fmt_dur(m_min)} 걸립니다." if n_min is not None else FALLBACK_ETA
    acc = accident_sentence(accidents) if not cause else None
    sents = [x for x in (s1, lack, open_sentence(hazards), hazard_sentence(hazards), open_sentence(hazards, work=True), hazard_rest(hazards), wet_sentence(wet), unsure_sentence(unsure),
                         *segs, acc, omitted_sentence(omitted), s3, battery) if x]
    return sents, (len(j), len(wk))


def arrival(now, n_min):
    """도착 시각. 5분 단위로 반올림한다."""
    at = (now + timedelta(minutes=n_min)).replace(second=0, microsecond=0)
    r = at.minute % 5
    return at + timedelta(minutes=(5 - r) if r >= 3 else -r)


def _core(bundle, now, n_min, m_min, accidents, hazards, wet, unsure, seg_known, ev_ok, plan, battery, lack, omitted):
    """짧은 답(3-G): 소요와 안전만. 정체·서행·공사·거리는 빼되 없다고 하지 않는다. 확인하지 못한 것은 밝힌다."""
    if n_min is None and plan is None:
        return [NO_SOURCE]
    s1 = (FALLBACK_ETA if n_min is None else f"예상 {fmt_dur(n_min)}에서 {fmt_dur(m_min)} 걸립니다." if now is None or n_min < LONG_MIN else
          f"예상 {fmt_dur(n_min)}에서 {fmt_dur(m_min)} 걸리고 도착은 {fmt_clock(arrival(now, n_min))} 무렵입니다.")
    rain = dest_wet(bundle) and arrival_weather(bundle)
    known = ev_ok and plan is not None
    acc = accident_sentence(accidents) or (None if lack else CAUSE_UNKNOWN if not known else None if hazards or unsure or omitted else CORE_NONE)

    def build(spots, full=True):
        return [x for x in (s1, lack, open_sentence(hazards, spots), hazard_sentence(hazards, spots), open_sentence(hazards, spots, True), hazard_rest(hazards), wet_sentence(wet, full),
                            unsure_sentence(unsure), short_stop(acc or ""), omitted_sentence(omitted),
                            None if seg_known else FALLBACK_SEG["route"], rain and rain + "입니다.", battery) if x]
    # 넘으면 젖은 노면의 위치, 다음으로 셋째 위험 구간의 이름을 뺀다. 있다는 말과 곳 수(등 3곳)는 남는다
    tries = [build(LIMITS["spots"]), build(LIMITS["spots"], False), build(2, False)]
    return next((x for x in tries if read_secs(x) <= BUDGET_SEC["core"]), tries[-1])


def charge_stop(bundle, plan):
    """첫 충전 권장 정류장. 정류장은 출발 잔량으로 정해지므로 잔량을 넣어 부른 계획에서만 돌려준다."""
    stop = next((x for x in (plan or {}).get("chargingStops") or [] if _named(x.get("name"))), None)
    return stop if stop and stop.get("km") is not None and bundle.get("vehicleSoc") is not None else None


def _long(bundle, now, w1, n_min, m_min, jams, slows, works, accidents, hazards, wet, unsure, seg_known, ev_ok, plan, battery,
          jam_unknown, signs, tm, lack, omitted):
    if now:
        s1 = f"예상 {fmt_dur(n_min)}에서 {fmt_dur(m_min)} 걸리고 도착은 {fmt_clock(arrival(now, n_min))} 무렵입니다."
    else:
        s1 = f"예상 {fmt_dur(n_min)}에서 {fmt_dur(m_min)} 걸립니다."
    j = list(jams[:LIMITS["long_jam"]])
    s = list(slows[:LIMITS["long_slow"]])
    wk = list(works[:LIMITS["long_work"]])
    # 공사는 구간 문장에서 이미 말했으므로 여기서는 사고만. 없으면 '없다'는 말은 아무 일도 없을 때 한 번만 한다
    acc = accident_sentence(accidents) or (None if lack else CAUSE_UNKNOWN if not ev_ok else None if works or hazards or unsure or omitted else NO_CAUSE)
    w_both = weather_pair(bundle, w1)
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
    keep = {"ov": overview, "w2": w_both, "tail": tail, "gap": True, "size": True, "lane": True, "head": True, "wet": True, "spots": LIMITS["spots"]}
    order = ["ov"] + ([] if dest_wet(bundle) else ["w2"]) + ([] if battery else ["tail"]) + (["gap"] if tm else []) + ["size"] + (["lane"] if any(w["lane"] for w in works) else []) + (["wet"] if wet else [])   # 낭독 예산을 넘으면 이 순서로 뺀다

    def build():
        s4 = acc if keep["size"] or not acc else short_stop(acc)
        s3 = (tmap_sentences(tm, j, s, signs, wk, keep["gap"], keep["size"], keep["lane"]) if tm and not jam_unknown else
              [(unknown_seg_sentence(signs, wk, lanes=keep["lane"]) or FALLBACK_SEG["route"]) if jam_unknown else
               seg_sentence(spoken_items(j), spoken_items(s), work_items(wk, keep["lane"])) or HEAD_NONE])
        cut = (len(j), len(s), len(wk)) != (len(jams), len(slows), len(works))
        head = head_sentence(len(jams), len(slows), len(works)) if cut and keep["head"] else None      # 전광판 정체는 곳 수로 세지 않는다
        if cut and not head and 0 < len(s) < len(slows):         # 총평 없이 서행 일부만 말하면 그것뿐인 줄 안다
            s3 = [x and re.sub(r"(서행 구간은 [^.]*?)입니다\.$", rf"\1 등 {len(slows)}곳입니다.", x) for x in s3]
        return [x for x in (s1, lack, open_sentence(hazards, keep["spots"]), hazard_sentence(hazards, keep["spots"]), open_sentence(hazards, keep["spots"], True),
                            hazard_rest(hazards),
                            wet_sentence(wet, keep["wet"]), unsure_sentence(unsure), head, *s3, s4, omitted_sentence(omitted), keep["w2"] or w_one, keep["ov"], keep["tail"]) if x]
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
        elif keep["head"] and s != slows and len(j) == len(jams) and len(wk) == len(works):
            keep["head"] = False                     # 뺀 것이 서행뿐이면 서행 곳 수도 뺀다. 정체와 공사가 빠졌으면 총평을 남긴다
        elif keep["spots"] > 2 and any(say(hazards, 2) != say(hazards) for say in (hazard_sentence, open_sentence, lambda *x: open_sentence(*x, work=True))):
            keep["spots"] = 2                        # 셋째 위험 구간의 이름을 줄인다. 곳 수(등 3곳)는 남는다
        elif wk and len(works) > 1:
            wk.pop()                                 # 마지막으로 남긴 공사 한 곳의 이름도 뺀다. 총평의 공사 곳 수는 남는다
        else:
            break
        body = build()
    return body, (len(j), len(wk))


# ── 화면 형식 (SKILL.md 3-F) ─────────────────────────────────────────────────────────────────
REUSE_NOTE_MIN = 5            # 조회한 지 이만큼 지나면 도착 시각의 기준을 따로 적는다
UNSURE_NOTE = "지나는 길인지 확인 필요"
OPEN_NOTE = "끝 확인 안 됨"
SCREEN_ROWS = 8               # 표의 최대 줄 수
SCREEN_ICON = {"정체": "🔴", "서행": "🟠", "공사": "🚧", "제설": "❄️", "사고": "💥", "고장차": "🚙", "낙하물": "📦", "통제": "⛔", "보행자": "🚶"}     # 그 밖의 돌발은 ❗, 눈길·강풍 등은 ⚠️


def traffic_bar(plan):
    """경로의 소통 비율 → 네모 10개와 글. 비율은 경로 전체에 대한 값이고, 반영되지 않은 만큼은 '정보 없음'이다."""
    route = (plan or {}).get("route") or {}
    good, bad, cover = route.get("smoothPct"), route.get("congestedPct"), (plan or {}).get("trafficCoveragePct")
    if good is None or bad is None or cover is None:
        return None
    # congestedPct는 tmapJams의 정체와 지체를 더한 값이다(2026-12-27 세 경로에서 확인). 지체는 서행이라고 말하므로 막대도 둘을 묶는다
    none = max(0, 100 - max(cover, good + bad))
    parts = [("🟥", "정체·서행", 100 - good - none), ("🟩", "원활", good), ("⬜", "정보 없음", none)]
    cells = [int(v // 10) for _, _, v in parts]
    for i in sorted(range(3), key=lambda i: -(parts[i][2] % 10))[:10 - sum(cells)]:
        cells[i] += 1
    if 1 <= parts[0][2] and not cells[0]:       # 정체가 조금이라도 있으면 한 칸은 보인다
        cells[cells.index(max(cells))] -= 1
        cells[0] = 1
    share = [f"{name} {int(round(v))}%" for _, name, v in parts if round(v) >= 1 or name == "정체·서행"]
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


def screen_view(bundle, now, n_min, m_min, jams, signs, slows, works, accidents, hazards, wet, unsure, seg_known, ev_ok, proposal, tm, core=False, lack=None, omitted=0):
    """앱 화면용 Markdown. 음성 문장과 같은 값을 쓴다. 표는 세 칸까지만 쓴다(휴대폰에서 칸이 많으면 글자가 끊긴다).
    core면 소요와 안전만 싣고, 뺀 정체·서행·공사는 곳 수를 한 줄로 밝힌다(3-G)."""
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

    row = lambda kind, x, *note: (f"{SCREEN_ICON.get(kind) or ('❗' if is_incident(kind) else '⚠️')} {kind}", _screen_loc(x["road"], x["loc"]), " · ".join(n for n in note if n))
    km = lambda x: f"{x['km']}km" if x.get("km") else ""
    jam_row = lambda kind, x: row(kind, x if x.get("named", True) else {**x, "loc": x["loc"] + "부터"}, km(x))
    plain = lambda kind: "작업 중" if kind == "제설" else "차로 미확인" if is_incident(kind) else "주의"     # 빈 칸은 자료가 빠진 것처럼 보인다
    since = lambda x: {**x, "loc": x["loc"] + "부터"} if x["open"] and x["loc"] else x        # 끝을 모르는 눈길·제설
    note = lambda x: " · ".join(n for n in ("제설 작업 중" if x.get("work") else "", OPEN_NOTE if x["open"] else "") if n)
    rows = [row(h["kind"], since(h), note(h) or plain(h["kind"])) for h in hazards]
    rows += [row(WET, w, "얼 수 있음") for w in wet]
    rows += [row(x["kind"], since(x), note(x), x.get("lane", "").strip(), UNSURE_NOTE) for x in unsure]
    rows += [row(e["kind"], e, e["lane"].strip() or plain(e["kind"])) for e in accidents]       # 사고가 줄 수 제한에 밀리지 않게 정체보다 먼저
    if not core:
        rows += [jam_row("정체", x) for x in jams]
        rows += [row("정체", x, km(x), "교통량 증가" if x["cause"] else "", "전광판") for x in signs]
        rows += [jam_row("서행", x) for x in slows] + [row("공사", e, work_note(e)) for e in works]
    more, rows = len(rows) - SCREEN_ROWS, rows[:SCREEN_ROWS]
    wide = 3 if any(x[2] for x in rows) else 2          # 내용 칸이 모두 비면 두 칸으로 줄인다
    table = "\n".join("| " + " | ".join(x[:wide]) + " |" for x in [("구분", "위치", "내용"), ("---",) * 3] + rows)
    if not rows and core:
        table = "✅ 확인된 사고나 눈길이 없습니다." if ev_ok and plan and not omitted else None
    elif not rows:
        table = ("✅ 확인된 사고, 눈길, 공사가 없습니다. 1km 이상 이어진 정체도 없습니다." if tm and tm["short"] else
                 "✅ 확인된 정체, 사고, 눈길, 공사가 없습니다.") if seg_known and ev_ok and not omitted else None

    weather = [f"{k} {_screen_text(v)}" for k, v in (("출발", weather_phrase(bundle.get("weatherOrigin"))),
                                                    ("도착 무렵", weather_phrase(bundle.get("weatherDest")))) if v]
    if weather and dest and not weather_phrase(bundle.get("weatherDest")):
        weather.append("도착 무렵 예보 확인 안 됨")
    if core:                    # 도착지에 비나 눈이 올 때만
        weather = [f"도착 무렵 {_screen_text(weather_phrase(bundle.get('weatherDest')))}"] if dest_wet(bundle) else []
    battery, stop = battery_sentence(plan, bundle.get("vehicleSoc")), charge_stop(bundle, plan)
    unknown = [] if seg_known else ["정체 정보는 확인되지 않아 전광판 안내를 썼습니다." if signs and not core else FALLBACK_SEG["route"]]
    if not ev_ok and not accidents and not lack:
        unknown.append(CAUSE_UNKNOWN)
    jam_line = None                       # 정체를 어디 자료로, 언제 것으로 보았는지 밝힌다
    if core:
        left = [f"{k} {n}곳" for k, n in (("정체", len(jams) + len(signs)), ("서행", len(slows)), ("공사", len(works))) if n]
        jam_line = "➕ 그 밖에 " + " · ".join(left) if left else None
    elif seg_known:
        at = tm["at"] if tm else min((t for t in (parse_time(r.get("measuredAt"))[0] for _, r in congestion_sources(bundle) if _ok(r)) if t), default=None)
        source = f"{'티맵' if tm else '도로공사'} {fmt_clock(at) if at else '시각 미확인'} 자료"
        if signs and not jams and not slows:            # 전광판에만 있는 정체. '없음'은 티맵에 대한 말이라고 밝힌다
            seen, _ = parse_time(plan["signJams"].get("collectedAt"))
            jam_line = f"🚦 정체·서행: 전광판 {fmt_clock(seen)} 자료 · {source}에는 {'1km 이상은 ' if tm['short'] else ''}없음"
        else:
            jam_line = "🚦 정체·서행: " + ("" if jams or slows else "1km 이상은 없음 · " if tm and tm["short"] else "없음 · ") + source
        if tm and tm["gaps"]:
            jam_line += f" · {', '.join(tm['gaps'])}{josa(tm['gaps'][-1])} 자료 없음"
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
    if core:
        info, stop = [], None
    blocks = [head, "⚠️ " + lack if lack else None, " · ".join(info), None if core else traffic_bar(plan), table, f"그 밖에 {more}곳" if more > 0 else None,
              f"➕ 그 밖에 돌발 정보 {omitted}건 (내용은 받지 못함)" if omitted else None,
              "🌡️ " + (" · ".join(weather) or FALLBACK_WEATHER) if weather or not core else None,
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
