# tesla-agent

[English](README.md) | **한국어**

**테슬라 차량 Grok**용 프롬프트와 스킬 모음입니다. Grok 전용이며 Claude, ChatGPT 등 다른 에이전트는 지원 대상이 아닙니다.

| 경로 | 내용 |
|------|------|
| [`traffic-info-x/`](traffic-info-x/README.ko.md) | 교통 브리핑 스킬. `ev planer` 커넥터로 날씨·경로·정체·사고·충전 계획을 수집해 차에서는 짧은 음성 문장(장거리는 소요 먼저), Grok 앱에서는 표가 있는 화면 형식으로 답합니다. 판단 규칙은 `engine.py`로도 구현되어 있습니다. |
| [`tesla-agent/`](tesla-agent/) | 교통 요청을 스킬로 연결하는 시스템 프롬프트(`AGENT.md`). |

## 설치

```bash
git clone https://github.com/yjj3019/tesla-agent.git
cd tesla-agent/traffic-info-x
./install.sh
```

설치 후 Grok을 재시작하세요. 다른 방법(GitHub 주소로 Grok에 설치 요청, 수동 복사)과 제거 방법은 [`traffic-info-x/README.ko.md`](traffic-info-x/README.ko.md#설치)를 보세요. Grok에 마켓플레이스 형태의 설치 방식이 있는지는 확인하지 못했습니다.

## 사용

| 말하기 | 모드 |
|--------|------|
| **경로 교통정보 요약** | route (권장) |
| **교통정보 요약** | 목적지가 있으면 route, 없으면 nearby |
| **주변 교통정보** | nearby (반경 5km) |
| **다른 길 없어?**, **더 빠른 길 있어?** | alt (대안 경로를 비교해 2문장으로 답함) |

`교통정보를 요약해줘`처럼 띄어쓰기·조사 변형도 인식하고, `교통정보` 단독은 실행되지 않습니다. 출력 형식과 폴백 등 자세한 내용은 [`traffic-info-x/README.ko.md`](traffic-info-x/README.ko.md)를 보세요.

## 검증

```bash
cd traffic-info-x && python3 eval_pipeline.py
```

## 현재 상태
구조, 트리거, 응답 형식, 판단 엔진 시나리오(커넥터 서버 소스 기준 필드)는 자동 검사로 확인했습니다. 실차 테스트는 아직 하지 않았습니다. 2026-12-24에 바뀐 `ev planer` 결과 형식은 날씨·경로·정체·이벤트·경로 비교·주변 교통을 실제로 호출해 확인했습니다. 다만 그때 도로공사 정체 원천이 멈춰 있어, 정상 상태의 정체 결과는 멈추기 직전 값으로만 확인했습니다. 차량 Grok에서 사용자 커넥터와 스킬이 어떻게 쓰이는지는 공식 문서로 확인되지 않아 [`references/grok-integration.md`](traffic-info-x/references/grok-integration.md)에 확인된 것과 아닌 것을 나눠 적었습니다.

## 라이선스
[MIT](LICENSE)
