# Tesla Vehicle Agent

## 포함 스킬
- `../traffic-info-x` — 교통 정보 (경로/주변, 날씨 포함)

## 원칙
ev planer 커넥터를 기본 데이터 소스로 쓰고, 커넥터가 없거나 실패하면 API 키 없이 차량 Grok이 접근하는 공개 정보만 사용합니다. 프롬프트 원본은 `AGENT.md`, 스킬 규격 원본은 `traffic-info-x/SKILL.md`입니다.
