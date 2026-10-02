# WEATHER STUDIO — MVP SPEC (v0.1)

> 목적: Claude Code가 이 문서만 보고 "무엇을, 어떤 순서로, 어떤 데이터 구조로" 만들지 판단할 수 있도록 하는 개발 명세서.
> 범위: POC 01 (도시 1개 입력 → 소스 자동 준비) + MVP (도쿄 주말 여행 날씨 영상 1편 자동 생성 → 웹 검수)
> 범위 밖(다음 버전): 유튜브 자동 업로드, 다도시 배치 처리, AI 간 자동 협업(에이전트 체인)

---

## 1. 프로젝트 개요

- **제품명(가칭):** Weather Studio
- **한 줄 정의:** 도시를 입력하면 날씨 데이터 + 영상 소스를 자동으로 매칭해 45~60초 여행 날씨 콘텐츠를 만들고, PD가 웹에서 승인하는 자동 제작 파이프라인
- **첫 콘텐츠 예시:** 「이번 주말 도쿄 여행, 날씨 괜찮을까?」
- **성공 기준(MVP):** 도시 하나를 입력했을 때, 사람 개입 없이 영상 초안(mp4) + 검수 화면까지 자동 생성되는가

## 2. AI 팀 역할 분담

| 역할 | 담당 | 책임 |
|---|---|---|
| 총괄 PD / 기획 / 전략 / 코드 리뷰 | ChatGPT | 콘텐츠 전략, AI_DIRECTOR 규칙 설계, Claude Code 산출물 리뷰 |
| 실제 개발 / 아키텍처 / 테스트 | Claude Code | 전체 코드베이스, API 연동, 자동화 파이프라인, 유닛/통합 테스트 |
| Google 생태계 / 영상 분석 / 멀티모달 | Gemini | Flow·Veo 프롬프트 최적화, Envato 자산 분석·태깅, 영상 적합도 판단 |
| 최종 승인권자 | PD(사용자) | 콘텐츠 방향 확정, 매 버전 최종 승인 |

의사결정 충돌 시: AI가 임의로 결정하지 않고 `PRODUCT_SPEC.md`(본 문서)에 기준을 기록 → PD 승인.

## 3. 기술 스택 (제안, Claude Code가 확정)

- **Backend:** Python (FastAPI) 또는 TypeScript (Node.js) — 영상 처리 라이브러리 성숙도 기준으로 Claude Code가 선택
- **DB:** SQLite(초기) → PostgreSQL(확장 시)
- **작업 큐:** 파일 기반 큐 또는 Redis(추후)
- **영상 렌더링:** FFmpeg 기반 자동 편집
- **음성(TTS):** 추후 확정 (OpenAI TTS / ElevenLabs 등 후보)
- **자막:** 자동 생성 + 스타일 템플릿 적용

## 4. 데이터 구조 (POC 01 출력 기준)

입력: `city = "Tokyo"`

출력 디렉토리 구조 (2026-10-02 기준 실제 구현):
```
/output/{city}/{date}/
  weather.json      # 날씨 원본 데이터 (근시일 48h + daily[15일] + periods)
  script.txt        # 생성된 원고 (이번주/다음주/하이라이트 + 문장뱅크 기반 팁)
  shotlist.json     # 장면별 소스 계획 (원본 4씬 + 이번주/다음주/하이라이트 씬)
  narration.wav     # TTS 나레이션 (+ 단어별 타임스탬프, Typecast 제공 시)
  captions.srt       # 자막 (단어 타임스탬프 있으면 그걸로, 없으면 비례 추정)
  windy/
    shot01.mp4
    capture_status.json
  stock/            # Envato 등 스톡 소스 (PD가 직접 추가)
    stock_assets.db
  ai/               # AI 생성 소스 - Higgsfield 1순위, Veo 보조
    {scene_id}.mp4
    higgsfield_manifest.json          # 미충족 씬용 1순위 매니페스트
    manual_intervention_manifest.json # Veo 미충족 씬용 보조 매니페스트
  final/
    output.mp4          # 자동 편집 완료본
    assembly_status.json
```

`weather.json` 근시일 필드: `city, forecast_range, temperature, precipitation, wind,
condition_summary` (기존 유지) + 확장 필드 `daily`(15일 일별 배열), `periods`
(`this_week`/`next_week`/`highlights` - 이번주·다음주·주말/공휴일 하이라이트 요약).

`shotlist.json` 예시 필드(장면 1개당): `scene_id, description, location, weather_condition, time_of_day, source_type(windy|stock|ai|map), travel_score`

## 5. AI 역할 분담 로직 — AI_DIRECTOR (소스 선택 규칙)

| 소스 | 사용 조건 |
|---|---|
| **Windy** | 실시간 기온/강수/바람/기압/예보/날씨 흐름을 보여줘야 할 때 |
| **Envato(스톡)** | 실제 장소·관광지·도시·사람·공항·풍경을 보여줘야 할 때 |
| **Flow/Veo(AI 생성)** | 시네마틱 연출, 특이 기상, 스톡에서 구할 수 없는 장면, 설명용 시각화가 필요할 때 |
| **Map** | 지리적 정확도, 태풍 경로, 이동 경로, 거리 표현이 필요할 때 |

> 스톡 라이브러리에 적합한 소스가 없을 경우 처리 규칙: **(미정 — PD 확인 필요, 옵션: ① Flow로 대체 생성 ② 해당 장면 스킵 ③ 유사 장면으로 대체)**

## 6. 콘텐츠 선정 규칙 (1차)

MVP 단계 콘텐츠 후보:
- 특정 도시 주말 여행 날씨 (예: 도쿄, 오사카, 방콕)
- 확장 후보(2차): 오늘의 이상기후 TOP 5, 세계 극한 날씨, 여행하기 좋은 도시 TOP 5

콘텐츠 선정 기준(초안, PD 확정 필요): 화제성 / 날씨 변화폭 / 여행 성수기 여부

## 7. 원고 생성 규칙 (초안)

- 길이: 45~60초 분량 (약 120~160자 내외 한국어 원고 기준, Claude Code가 TTS 테스트로 조정)
- 톤: 여행 정보 + 가벼운 캐주얼 톤
- 필수 포함 요소: 도시명, 기간(예: 이번 주말), 핵심 날씨 요약, 여행 팁 한 줄
- 출력 형식: `script.txt` (섹션 구분 없이 낭독용 텍스트)

## 8. Shot List 규격

각 장면(scene)은 다음을 포함:
```json
{
  "scene_id": "scene_01",
  "description": "도쿄 시부야 거리, 비 내리는 저녁",
  "duration_sec": 5,
  "source_type": "stock",
  "location": "Tokyo, Shibuya",
  "weather_condition": "rain",
  "time_of_day": "night",
  "travel_score": 92
}
```

## 9. Windy 연동 방법 (검증 필요 — POC 01 핵심 과제)

검증할 질문:
- 특정 도시 + 48시간 + 강수 레이어 화면을 프로그램에서 **자동으로** 캡처/생성할 수 있는가?
- 임베드/스크린샷 방식인가, 공식 API 데이터로 직접 그래픽을 그리는 방식인가?
- 상업적 이용약관상 자동 캡처가 허용되는지 확인 필요 (**PD 확인 필요 항목**)

## 10. Flow/Veo 연동 방법 (검증 필요)

검증할 질문:
- "Tokyo rainy street, cinematic travel footage..." 같은 프롬프트로 **자동 호출 → 영상 파일 획득**이 API/배치로 가능한가, 수동 개입이 필요한가?
- 가능하다면 Gemini가 프롬프트 최적화(Prompt → Reference → Camera → Motion → Duration)를 전담

## 11. Envato Asset Library 구조 (자동 다운로드 없음)

- PD가 사전에 다운로드한 영상 → Gemini가 분석 → 메타데이터 자동 태깅 → DB 저장 → 프로그램이 검색/매칭

Gemini 분석 메타데이터 예시:
```
LOCATION: Tokyo
WEATHER: Rain
TIME: Night
SHOT: Street
MOOD: Dramatic
PEOPLE: Yes
TRAVEL_SCORE: 92
```

## 12. 자동 편집 구조

파이프라인 순서:
```
날씨 데이터 수집 → 콘텐츠 선정 → 원고 생성 → Shot List 생성
→ 영상 소스 선택(Windy/Envato/Flow) → 음성 생성 → 자막 생성
→ 자동 편집(FFmpeg) → mp4 출력 → 웹 검수 화면
```

## 13. 검수 화면 (PD용 UI)

요구사항: "PD가 5분 안에 승인할 수 있는가"가 기준

화면 구성(초안):
- 오늘 생성된 콘텐츠 목록 (제목 + 진행률/완료 상태)
- 개별 콘텐츠 미리보기(영상 재생)
- 전체 미리보기 / 전체 승인 버튼
- 반려 시 사유 입력(선택)

## 14. 유튜브 업로드 (2차 버전, MVP 범위 아님)

- 승인된 영상의 자동 업로드, 썸네일 생성, 제목/설명/태그 자동화는 MVP 이후 별도 스펙에서 다룸

## 15. 공통 문서 체계 (Source of Truth)

레포지토리 내 문서:
```
/weather-studio/
  README.md
  PRODUCT_SPEC.md        # 본 문서
  ARCHITECTURE.md        # Claude Code 작성
  CONTENT_RULES.md
  SHOT_RULES.md
  AI_DIRECTOR.md         # 섹션 5 확장
  API_SPEC.md
  ASSET_RULES.md
  VIDEO_TEMPLATE.md
  TEST_PLAN.md
  CHANGELOG.md
```

기획 변경 시 이 문서들을 먼저 갱신 → 각 AI가 이를 기준으로 반영.

## 16. 미확정 항목 (PD 확인 필요 목록)

1. ~~스톡 소스 없을 때 대체 규칙 (섹션 5)~~ → **확정 (2026-08-31, phase 1 구현 중 결정)**:
   실제 파일이 없으면 스킵하지 않고 "소스 준비 필요: {description}" 플레이스홀더 카드로
   대체(옵션 ③에 가까움, 다만 유사 장면 대체가 아니라 명시적 placeholder). 상세는
   `CHANGELOG.md` "Phase 1" 항목 참고.
2. Windy 자동 캡처의 이용약관 허용 여부 (섹션 9)
3. ~~Flow/Veo 자동 호출 가능 여부(API/배치) (섹션 10)~~ → **부분 확정 (2026-10-02, GPT/PD
   검토)**: Veo API는 여전히 라이브 미검증 상태라 보류하고, 대신 **Higgsfield**
   (`seedance_2_5` 모델)를 실제 생성+`editor.py` 호환까지 라이브 검증한 뒤 AI 씬(시네마틱
   분위기 B-roll 한정)의 **1순위 공급원**으로 채택. Veo는 폐기하지 않고 보조/폴백 경로로
   유지. 둘 다 이 파이프라인에서 직접 호출은 불가(Veo는 키 미설정, Higgsfield는 공개 REST
   API가 없어 MCP 연결 세션에서만 호출 가능) — 둘 다 매니페스트만 작성하고 실제 생성은
   사람 또는 MCP 세션이 수행. 상세는 `higgsfield_shots.py`/`CHANGELOG.md` 참고.
4. ~~TTS 서비스 최종 선택~~ → **확정 (2026-08-31)**: **Typecast**(`typecast.ai`, 한국어
   특화). 로컬 개발/테스트용 폴백으로 macOS `say` 사용(프로덕션 경로 아님, 자세한 근거는
   `narration.py`/`CHANGELOG.md` 참고).
5. 콘텐츠 선정 기준 확정 (섹션 6)
6. 백엔드 언어(Python vs TypeScript) 최종 확정 — Claude Code 판단 후 기록

---

*본 문서는 v0.1 초안이며, POC 01 검증 결과에 따라 섹션 9~11이 갱신될 예정입니다.*
