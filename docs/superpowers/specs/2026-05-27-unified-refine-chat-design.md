# Unified Refine Chat — Design

**Date:** 2026-05-27
**Status:** Approved
**Scope:** `demo.py` (Streamlit UI). Backend untouched.

## 1. Goal

탭 전환 없이 한 채팅 쓰레드 안에서 이미지를 반복 편집하고 보존 업스케일까지 수행한다. ChatGPT처럼 "한 곳에서 계속 주고받는" UX.

## 2. Background — 직전 설계의 한계

직전 설계(2026-05-26)는 *기능 분리*(편집 = "바꿔라" vs 업스케일 = "바꾸지 마라")에 충실하느라 두 탭으로 나눴다. 그 결과 사용자는 *작업 흐름*을 두 탭 사이에서 끊어야 했다 — "편집 → 업스케일 → 또 편집"이 자연스럽지 않다. 이번 설계는 같은 백엔드(`refine_image_with_nanoviz`, `compute_preservation_diff`, `PRESERVE_UPSCALE_PROMPT`)를 그대로 두고 UI만 단일 채팅으로 통합한다.

## 3. Tab 구조

```
Tab1: 📊 Generate Candidates   (변경 없음)
Tab2: ✨ Refine                (편집 + 업스케일 통합 채팅)
```

Tab3는 폐기. Tab1 candidate 카드의 진입 버튼은 `💬 피드백` + `🔍 업스케일` 둘에서 `✨ Refine`이라는 하나로 통합한다.

## 4. Tab2 — 통합 채팅 레이아웃

### 4.1 상단(sticky) — 현재 active 이미지 영역
- active 이미지 썸네일 (모든 편집의 베이스).
- 우측 액션 버튼: **🔍 보존 업스케일** (4K 기본). active 이미지에 즉시 작용.
- file_uploader는 active가 비어있을 때만 표시(첫 진입 fallback). active가 정해지면 숨김.
- "🗑 새 대화 시작" 버튼: active와 히스토리 초기화.

### 4.2 메시지 영역 — `st.chat_message` 리스트

각 턴 항목 `{role, text, ref_image, image, kind, source_image}`:

- `role`: `"user"` | `"assistant"`
- `text`: 사용자 지시 또는 어시스턴트 상태 메시지
- `ref_image`: user 턴의 첨부 참조 이미지 bytes 또는 None
- `image`: assistant 턴의 결과 이미지 bytes 또는 None
- `kind`: `"edit"` | `"upscale"` (assistant 턴에만 의미, 렌더링 분기용)
- `source_image`: 이 어시스턴트 응답이 어떤 이미지를 base로 만들어졌는지 — diff 계산과 "되돌리기" 의미에 사용

**렌더링 분기:**

| kind | 본문 | 액션 바 |
|---|---|---|
| edit | 결과 이미지 1장 | `↩️ 이 버전으로` / `🔍 보존 업스케일` / `⬇️ Download` |
| upscale | 결과 이미지 + 빨간 diff 오버레이(인라인) + "변화 픽셀 N.NN%" | `↩️ 이 버전으로` / `⬇️ Download` |

### 4.3 입력란(하단 sticky) — `st.chat_input(accept_file=True)`
한 줄 텍스트 + 선택적 이미지 첨부. 자연어는 **편집 전용**으로 처리. 보존 업스케일은 텍스트로 트리거하지 않는다(아래 5절 참조).

## 5. 트리거 매트릭스

| 트리거 | base 이미지 | 모델 호출 | 결과 turn `kind` |
|---|---|---|---|
| 입력란 텍스트만 | `chat_active_image` | `refine(active, text, ref=None)` | `edit` |
| 입력란 텍스트+첨부 | `chat_active_image` | `refine(active, text, ref=attached)` | `edit` |
| 입력란 첨부만 | `chat_active_image` | `refine(active, "Apply the change shown in the reference image.", ref=attached)` | `edit` |
| 상단 🔍 버튼 | `chat_active_image` | `refine(active, PRESERVE_UPSCALE_PROMPT, ref=None)` 4K | `upscale` |
| 메시지의 🔍 버튼 | 그 메시지의 결과 이미지 | 같은 호출 | `upscale` |

**왜 텍스트로 업스케일을 트리거하지 않는가:** 보존 프롬프트는 매우 구체적인 문장과 4K 옵션이 묶여 있다. 자연어 의도 분류는 (a) 불안정하고 (b) preserve 성공률이 입증된 *정확한* 프롬프트가 아닌 사용자 의역을 모델에 던지면 보존이 깨질 수 있다. 버튼은 정확하고 ChatGPT의 "Regenerate"처럼 자연스럽다.

## 6. active 이미지 채택 규칙

- 편집 응답(edit): **자동으로 active로 채택**(다음 편집은 최신 결과 위에서 — 직전 설계와 동일).
- 업스케일 응답(upscale): **자동 채택하지 않음**. 고해상도가 active가 되면 후속 편집이 더 비싸고, 사용자는 보통 "원본 보존을 확인"하려고 업스케일한 것. 사용자가 명시적으로 `↩️ 이 버전으로`를 눌렀을 때만 채택.

## 7. Tab1 candidate 진입 버튼 — 2개 → 1개

기존:
```
[💬 피드백]  [🔍 업스케일]
```
신규:
```
[✨ Refine]
```

클릭 동작: candidate jpg bytes를 `session_state["chat_seed_image"]`에 적재 → Tab2 첫 진입 시 active로 흡수 + 히스토리 초기화 + 토스트 안내.

## 8. session_state 키

- `chat_seed_image` (bytes|None) — 직전 Tab1 진입 버튼이 넘긴 시드. Tab2 진입 시 active로 흡수 후 pop.
- `chat_active_image` (bytes) — 현재 편집 베이스.
- `chat_history` (list[dict]) — 4.2 참조.
- `chat_aspect_ratio` (str) — 편집 호출용 비율 (기본 "16:9", 향후 변경 가능).

## 9. 에러 / 엣지

- 모델 응답이 이미지 없음 → assistant 턴에 `image=None`, `text=에러 메시지`. active 불변.
- 빈 입력(텍스트도 첨부도 없음) → 호출 안 함, 안내 토스트.
- active 없이 🔍 버튼 → 가능하지 않음(버튼 비활성).
- 업스케일 결과 크기가 원본과 다른 경우 → `compute_preservation_diff`가 내부에서 Lanczos 다운스케일로 정합.

## 10. Out of scope (YAGNI)

- 자연어 의도 분류로 업스케일 자동 라우팅.
- 업스케일 결과를 active로 자동 채택.
- 채팅 히스토리 디스크 영속화.
- 멀티 active(여러 이미지 동시 편집).

## 11. Files touched

- `demo.py` — Tab 정의 3→2, Tab2 통합 채팅 구현, Tab3 블록 삭제, candidate 액션 버튼 2→1.
- `SETUP.md` — 사용 흐름 1줄 갱신.
