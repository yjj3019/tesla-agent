# 판단 엔진 (`engine.py`)

수집한 ev planer 결과를 하나의 JSON 번들로 묶어 넣으면 브리핑 문장과 판단 근거를 돌려준다. 표준 라이브러리만 쓰고 네트워크를 쓰지 않는다. 같은 입력이면 같은 결과가 나온다.

```
python3 engine.py bundle.json          # 말할 문장
python3 engine.py bundle.json --screen # 앱 화면용 Markdown (route)
python3 engine.py bundle.json --json   # 판단 근거 포함
```

## 번들
값은 도구 응답을 가공하지 않고 그대로 넣는다. 없는 항목은 빼거나 `null`로 둔다. 실패한 호출은 `{"error": "..."}`로 넣는다(도구가 글로 준 오류를 그대로 넣어도 실패로 본다).

| 키 | 값 |
|----|----|
| `mode` | `route`, `nearby`, `alt`(대안 경로 직접 요청. `now`, `plan`, `compare`, `compareAt`만 쓴다) |
| `now` | 현재 시각 ISO 8601 (예: `2026-12-12T14:20:00+09:00`). 없으면 신선한 값이 없다고 보고 구간·대안을 쓰지 않는다 |
| `core` | 짧은 답을 원하면 `true`(route). 소요와 안전만 만든다(SKILL.md 3-G). 브리핑 뒤에 줄일 때는 앞 번들을 `now`까지 그대로 쓰고 이 값만 더한다 |
| `destName`, `originName` | 목적지 이름(장거리 날씨 문장), 출발지 이름(화면 형식의 경로 줄, 선택) |
| `weatherOrigin`, `weatherDest` | `weather_get_forecast` 결과. `weatherDest`는 `at`에 도착 예상 시각을 넣어 받은 것이고, `forecastFor`가 도착 예상 시각에서 1시간을 넘게 벗어나면 쓰지 않는다 |
| `plan`, `planAt` | `highway_plan_route` 결과와 도구를 부른 시각(결과에는 시각이 없다). 앞 결과를 다시 쓰면 처음 부른 시각을 그대로 둔다. 화면 형식의 `조회` 시각이 된다. `planAt`이 없으면 `events.checkedAt`을 쓴다 |
| `congestion` | `highway_get_congestion` 결과. 계획에 `tmapJams`가 있고 30분 이내면 넣어도 보지 않는다 |
| `events` | `highway_get_events` 결과 (route는 수집 상태만, nearby는 항목도 쓴다) |
| `local` | `highway_get_local_traffic` 결과 (nearby) |
| `compare`, `compareAt` | `highway_compare_routes` 결과와 받은 시각 |
| `travelForecast` | `highway_get_travel_forecast` 결과 |
| `congestionByRoad` | `{노선명: highway_get_congestion(road=노선명) 결과}`. 전국 목록이 잘렸을 때(`nextOffset`) 다시 받은 노선별 결과 |
| `priority` | 사용자가 길 종류를 말해서 `highway_plan_route`에 넣은 값(`HIGHWAY`, `FREE`). 말하지 않았으면 넣지 않는다(추천 경로). 있으면 대안을 먼저 권하지 않는다 |
| `vehicleSoc` | 사용자가 이 대화에서 말했거나 차량이 준 잔량(%)으로, `highway_plan_route`의 `soc`에 넣은 값. 모르면 넣지 않는다. 80 같은 도구 기본값을 넣지 않는다. 없으면 충전·배터리 줄을 만들지 않는다 |
| `navEtaMin` | 계획 소요가 없을 때 쓸 네비 ETA(분) |
| `routeRoads` | 네비 경로가 지나는 도로명 목록(선택). 계획의 정류장 노선에 더해진다 |

## 결과
- `text`, `sentences`: 그대로 말한다. 마지막 문장이 `?`로 끝나면 대안 제안이다.
- `screen`: 앱 화면용 Markdown(route). 음성 문장과 같은 값으로 만든다(SKILL.md 3-F).
- `format`: `short`(3-A), `long`(3-B), `alt`(3-C), `core`(3-G).
- `fallbackNeeded`: `weather`, `segments`, `eta` 중 엔진이 폴백 문장을 쓴 항목. 이 항목만 SKILL.md 2-4절로 보완해 같은 문장 자리를 바꾼다. `segments`를 공개 사이트·X(2-4a)로 채워 정체·서행·공사가 생기면 소요 문장의 M도 3-D 지연표대로 다시 맞춘다.
- `nextCalls`: 더 불러야 할 도구와 인수(route). 계획에 티맵 정체가 없거나 30분을 넘었을 때와 그 목록이 잘렸을 때 `highway_get_congestion`, 조건 A가 성립했는데 비교 결과가 없을 때 `highway_compare_routes`. 불러서 번들에 넣고 엔진을 한 번 더 돌린다. 빈 목록이면 그대로 말한다.
- `proposal`, `evidence`: 대안 제안의 이름·단축 분·통행료 차이와 근거 안내 4문장(7-4).
- `decisions`: alt는 비교 기준 소요(`baseMin`), 비교 사용 여부(`compared`), 모든 대안이 느린지(`onlySlower`)와 대안 판단 사유. route는 N, M, 지연과 그 출처, 합친 뒤의 정체·서행·공사·사고 수, 티맵과 겹치지 않아 더한 전광판 정체 수(`vmsJam`), 둘을 더한 수(`jamAll`), 정체 출처(`source`: `tmap`, `list`)와 티맵 시각(`tmapAt`), 자료 없는 도로(`gaps`), 안전 정보 수(`hazard`)와 그 가운데 끝을 모르는 수(`open`, 그중 제설은 `openWork`), 돌발 자료가 모자란지(`lack`)와 오래됐는지(`old`), 그래서 말한 문장(`notice`), 화면에 적을 공사의 위치와 차로(`workRows`, 지나는 순서), 사고 칸과 확인 칸의 위치·종류·차로(`incidentRows`, `unsureRows`), 싣지 않은 돌발 수(`omitted`), 말하는 젖은 노면 수(`wet`), 지나는지 모르는 도로 수(`unsure`)와 도로 이름(`hazardRoads`, `unsureRoads`. 화면 답변 검사에 쓴다), 도로공사 목록에서 버린 항목 수, 대안 판단 사유, 낭독 시간.

## 음성 길이 줄이기
같은 도로의 구간이 여러 개면 처음 나온 자리에 모으고 두 번째부터 도로명을 뺀다.
예: `정체 구간은 경부선 회덕 분기점에서 남청주 나들목 구간, 구미 나들목에서 칠곡물류 나들목 구간이고`. 사고 문장도 같다.

## 한계
- 티맵 자료가 없는 구간의 정체는 모른다. 20킬로미터가 넘는 고속도로만 자료가 없다고 밝힌다.
- 티맵 `section`의 앞 지명은 마지막으로 지난 분기점이라 실제 정체 시작보다 앞일 수 있다. 그래서 길이를 함께 말한다.
- 티맵과 전광판은 km가 겹치면 같은 정체로 본다. 전광판이 더 길게 안내해도 티맵 길이를 쓴다.
- 처음 보는 `type`은 이름 그대로 사고 자리에서 말한다. 무엇인지 설명하지 못하고, 우리말 이름이 아니면 `돌발 상황`이라고만 한다. `type`이 `기타`인 것은 대부분 휴게소 안내문이라 눈길·보행자처럼 아는 낱말이 있을 때만 말한다.
- `차량증가/정체` 이벤트(`3km 정체`)는 쓰지 않는다. 시작 시각만 있고 끝났는지 알 수 없다. 티맵과 전광판에 모두 없으면 빠진다.
- `onRoute`가 false인데 실제로 지나는 경우는 걸러 내지 못한다. 서버 판정을 그대로 믿는다.
- `endUnknown`인 눈길과 제설은 시작 위치만 말한다. 얼마나 긴지, 그 뒤의 제설 구간이 그 눈길 위인지는 모른다. 시작점이 경로에 들어서기 전이면 서버가 계획에 싣지 않을 수 있고, 그때는 엔진도 알 수 없다.
- `eventsOmitted`의 내용은 알 수 없어 건수만 말한다. 지연 계산에도 넣지 않는다.
- 시설 안내는 `화장실`·`주유소` 같은 시설 이름과 `이용불가`·`중단` 같은 말이 함께 있고 `노면`·`진입`·`주의` 같은 도로 이야기가 없을 때만 버린다. 목록에 없는 시설이거나 애매하면 위험으로 남으므로, 도로가 멀쩡한데 위험이라고 할 수는 있어도 도로 위험을 버리지는 않는 쪽이다.
- 젖은 노면이 얼 만한지는 출발·도착 기온으로만 본다. 길 중간의 기온과 노면 온도는 모른다. 두 곳이 모두 3도를 넘으면 중간의 산길이 더 추워도 말하지 않는다.
- 이벤트 위치를 경로상 거리(`약 N킬로미터 앞`)로 말할 때는 출발 지점 기준이다.
- 도로공사 목록(예비)은 좌표가 없어 노선 단위로만 경로 위를 판단한다. 경로가 노선의 일부만 지나면 경로 밖 구간이 섞일 수 있고, 노선명이 맞지 않아도 0건으로 온다. 기점·종점은 노선명 괄호나 `ROAD_ENDS` 표에서 얻고, 없는 노선은 양방향을 모두 쓴다.
- 비교 결과에 교통 반영률이 더는 없어 `congestedPct`가 null인지로만 소통 정보 유무를 안다.
- 대안 경로의 도로명과 사고·공사는 도구가 주지 않아 정체 비율로만 안전성을 본다.

## 검사
`engine_test.py`는 SKILL.md 3-E와 `references/examples.md`의 `example` 블록(작업표 칸과 낭독 문장)도 같은 시나리오의 엔진 결과와 대조한다. 규칙을 바꾸면 예시도 함께 고친다.
`python3 engine_test.py`(또는 `eval_pipeline.py`)가 `evals/fixtures/*.json` 시나리오를 돌린다. 각 시나리오는 `bundle`과 `expect`(형식, 문장, 포함·제외 문구, 제안 여부, 폴백 항목)로 되어 있고, 결과 문장은 `check_response.py` 규격도 통과해야 한다.
