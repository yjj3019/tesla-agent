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
| `destName`, `originName` | 목적지 이름(장거리 날씨 문장, 전광판 구간의 끝), 출발지 이름(화면 형식의 경로 줄, 전광판 구간의 끝, 선택) |
| `weatherOrigin`, `weatherDest` | `weather_get_forecast` 결과 |
| `plan`, `planAt` | `highway_plan_route`(`detail`=`full`) 결과와 도구를 부른 시각(결과에는 시각이 없다). 앞 결과를 다시 쓰면 처음 부른 시각을 그대로 둔다. 화면 형식의 `조회` 시각이 된다. `planAt`이 없으면 `events.checkedAt`을 쓴다 |
| `congestion` | `highway_get_congestion` 결과 |
| `events` | `highway_get_events` 결과 (route는 수집 상태와 좌표, nearby는 항목도 쓴다) |
| `local` | `highway_get_local_traffic` 결과 (nearby) |
| `compare`, `compareAt` | `highway_compare_routes` 결과와 받은 시각 |
| `travelForecast` | `highway_get_travel_forecast` 결과 |
| `congestionByRoad` | `{노선명: highway_get_congestion(road=노선명) 결과}`. 1단계 전국 목록이 잘렸을 때(`nextOffset`) 다시 받은 노선별 결과 |
| `vms` | `{노선명: highway_get_vms_messages(road=노선명, limit=50) 결과}`. 계획에 `signJams`가 없는 이전 서버에서 정체 목록을 쓸 수 없을 때만 쓴다 |
| `vehicleSoc` | 사용자가 이 대화에서 말했거나 차량이 준 잔량(%)으로, `highway_plan_route`의 `soc`에 넣은 값. 모르면 넣지 않는다. 80 같은 도구 기본값을 넣지 않는다. 없으면 충전·배터리 줄을 만들지 않는다 |
| `navEtaMin` | 계획 소요가 없을 때 쓸 네비 ETA(분) |
| `routeRoads` | 네비 경로가 지나는 도로명 목록(선택). 계획의 정류장 노선에 더해진다 |

## 결과
- `text`, `sentences`: 그대로 말한다. 마지막 문장이 `?`로 끝나면 대안 제안이다.
- `screen`: 앱 화면용 Markdown(route). 음성 문장과 같은 값으로 만든다(SKILL.md 3-F).
- `format`: `short`(3-A), `long`(3-B), `alt`(3-C).
- `fallbackNeeded`: `weather`, `segments`, `eta` 중 엔진이 폴백 문장을 쓴 항목. 이 항목만 SKILL.md 2-4절로 보완해 같은 문장 자리를 바꾼다. `segments`를 공개 사이트·X(2-4a)로 채워 정체·서행·공사가 생기면 소요 문장의 M도 3-D 지연표대로 다시 맞춘다.
- `nextCalls`: 더 불러야 할 도구와 인수(route). 정체 목록이 잘려 덮이지 않은 노선의 `highway_get_congestion(road, limit 50)`, 조건 A가 성립했는데 비교 결과가 없을 때 `highway_compare_routes`. 정체 목록이 낡았거나 실패했고 계획에 `signJams`가 없으면 통과 지명을 아는 노선의 `highway_get_vms_messages(road, limit 50)`(최대 4개). 불러서 번들에 넣고 엔진을 한 번 더 돌린다. 빈 목록이면 그대로 말한다.
- `proposal`, `evidence`: 대안 제안의 이름·단축 분·통행료 차이와 근거 안내 4문장(7-4).
- `decisions`: alt는 비교 기준 소요(`baseMin`), 비교 사용 여부(`compared`), 모든 대안이 느린지(`onlySlower`)와 대안 판단 사유. route는 N, M, 지연과 그 출처, 경로 노선, 정체·서행·공사·사고 수, 전광판 정체 수(`vmsJam`), 안전 정보 수(`hazard`), 지나는지 확인되지 않은 노선 수(`unsure`)와 그 도로 이름(`hazardRoads`, `unsureRoads`. 화면 답변 검사에 쓴다), 버린 항목 수(`stale`, `offRoute`, `closure`), 대안 판단 사유, 낭독 시간.

## 음성 길이 줄이기
같은 도로의 구간이 여러 개면 처음 나온 자리에 모으고 두 번째부터 도로명을 뺀다.
예: `정체 구간은 경부선 회덕 분기점에서 남청주 나들목 구간, 구미 나들목에서 칠곡물류 나들목 구간이고`. 사고 문장도 같다.

## 한계
- 정체 목록에 좌표가 없어 노선 단위로만 경로 위를 판단한다. 경로가 노선의 일부만 지나면 경로 밖 구간이 섞일 수 있다.
- 전광판 정체는 계획의 `signJams`를 그대로 쓴다. 서버가 빠뜨린 정체는 엔진도 모른다.
- 눈길·제설 구간은 원문 전체를 말한다. 경로가 중간에 다른 고속도로로 빠져도 자르지 않는다.
- 지나는지 모르는 노선의 눈길·제설은 `highway_get_events` 앞 50건에 좌표가 있을 때만 자리를 정할 수 있다. 좌표가 없으면 화면에 `경로 부근`으로만 쓰고 음성에서는 말하지 않는다. 카메라가 드문 자리에서는 실제로 지나지 않는 노선이 `확인 필요`로 나올 수 있다.
- `signJams`가 없는 이전 서버면 전광판 문구를 `vms-fallback.md`와 같은 순서로 고른다. 경로를 노선별 구간으로 나누고, 갈아타는 분기점(`JUNCTIONS`)이나 노선 끝 도시로 양 끝을 잡고, 그 사이 지명(`ROAD_ORDER`. 주요 5개 노선, 지명 순서만 있고 거리는 없다)과 맞는 문구만 쓴다. 두 표는 그 문서의 places·junctions 블록과 같아야 하며 `engine_test.py`가 대조한다. 근거가 없으면 실제로 경로 위여도 말하지 않는다. 5개 노선 밖의 전광판 정체는 말하지 않는다. 지명 순서는 공식 표와 대조하지 못했다.
- 진행 방향은 휴게소 방향 도시와 노선의 기점·종점으로 판단한다. 기점·종점은 노선명 괄호나 `ROAD_ENDS` 표(경부·영동·서해안·중앙·중부내륙, 실차 확인 전 가정)에서 얻고, 없는 노선은 양방향을 모두 쓴다.
- `highway_get_congestion(road=…)`는 노선명이 맞지 않아도 0건·수집 ok로 답한다(`신대구부산`으로 확인). 그래서 노선별 재조회가 0건이면 '그 노선 정체 없음'과 '이름이 안 맞음'을 구별할 수 없다.
- 계획의 이벤트에는 좌표가 없어 `highway_get_events`(최대 50건)에서 같은 항목을 찾아 쓴다. 거기에 없으면 위치를 말하지 못한다. 가까운 기준점이 5킬로미터 안에 없으면 이웃한 두 기준점 사이에서 거리 비율로 어림하므로 몇 킬로미터 어긋날 수 있다.
- 이벤트 위치를 경로상 거리(`약 N킬로미터 앞`)로 말할 때는 출발 지점 기준이다. 주행 중 다시 계획을 받으면 그 시점 기준이 된다.
- 노선명 괄호(`남해선(순천-부산)`)는 같은 노선 키로 합쳐지므로, 이름이 같은 다른 구간의 정체가 섞일 수 있다.
- 원천이 멈춰 `dataWarning`이 붙고 관측이 20분을 넘으면 정체 목록을 통째로 버린다. 이때는 노선별 재조회도 요청하지 않는다.
- 비교 결과에 교통 반영률이 더는 없어 `congestedPct`가 null인지로만 소통 정보 유무를 안다.
- 대안 경로의 도로명과 사고·공사는 도구가 주지 않아 정체 비율로만 안전성을 본다.

## 검사
`engine_test.py`는 SKILL.md 3-E와 `references/examples.md`의 `example` 블록(작업표 칸과 낭독 문장)도 같은 시나리오의 엔진 결과와 대조한다. 규칙을 바꾸면 예시도 함께 고친다.
`python3 engine_test.py`(또는 `eval_pipeline.py`)가 `evals/fixtures/*.json` 시나리오를 돌린다. 각 시나리오는 `bundle`과 `expect`(형식, 문장, 포함·제외 문구, 제안 여부, 폴백 항목)로 되어 있고, 결과 문장은 `check_response.py` 규격도 통과해야 한다.
