# Unified Refine Chat Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Feedback Chat 탭과 Upscale 탭을 하나의 "✨ Refine" 탭으로 통합해, ChatGPT처럼 한 대화 안에서 편집과 보존 업스케일을 주고받을 수 있게 한다.

**Architecture:** UI만 재배치한다. 백엔드(`refine_image_with_nanoviz`, `compute_preservation_diff`, `PRESERVE_UPSCALE_PROMPT`)는 변경하지 않는다. 채팅 히스토리의 각 어시스턴트 turn에 `kind="edit"|"upscale"`과 `source_image`를 기록해, 일반 편집 응답에는 [되돌리기/🔍업스케일/다운로드] 액션을, 업스케일 응답에는 inline diff 오버레이와 [되돌리기/다운로드] 액션을 렌더한다.

**Tech Stack:** Streamlit 1.57 (`st.chat_message`, `st.chat_input(accept_file=True)`), Pillow, numpy.

**Confirmed design decisions (from spec):**
- 업스케일은 버튼 전용(자연어 트리거 없음), 항상 4K + locked PRESERVE_UPSCALE_PROMPT.
- 편집 결과 → active로 자동 채택. 업스케일 결과 → 자동 채택 안 함(사용자가 ↩️로 명시 채택할 때만).
- Tab1 candidate 진입 버튼: `💬 피드백` + `🔍 업스케일` 둘을 `✨ Refine` 하나로 통합.
- Tab3는 폐기.

---

## File Structure

- `demo.py` — (수정)
  - 라인 ~395-401: candidate 액션 버튼 2개 → 1개로 축소.
  - 라인 456: `st.tabs(...)` 3개 → 2개로 축소.
  - 라인 931-1011 (현재 Tab2 Feedback Chat 블록 전체) → 새 통합 Refine 채팅으로 교체.
  - 라인 1013-1091 (현재 Tab3 Upscale 블록 전체) → 삭제.
- `SETUP.md` — (수정) 사용 흐름 1줄 갱신.

기타 파일(`utils/image_utils.py`, `tests/test_preservation_diff.py`)은 변경 없음. 따라서 기존 unit test는 그대로 유효하다(회귀 방지용으로 마지막에 재실행).

---

## Task 1: Tab 정의 축소 (3 → 2) + 기존 Tab3 블록 삭제

**Files:**
- Modify: `demo.py:456` (tabs 정의), `demo.py:1013-1091` (Tab3 블록 전체 삭제)

- [ ] **Step 1: tabs 정의 교체**

`demo.py:456` 한 줄 교체:

기존:
```python
    tab1, tab2, tab3 = st.tabs(["📊 Generate Candidates", "💬 Feedback Chat", "🔍 Upscale"])
```

신규:
```python
    tab1, tab2 = st.tabs(["📊 Generate Candidates", "✨ Refine"])
```

- [ ] **Step 2: Tab3 Upscale 블록 전체 삭제**

`demo.py`에서 다음 두 줄로 시작하는 블록 전체(line 1013부터 함수 끝의 마지막 `)` 닫힘까지)를 **삭제**한다:

```python
    # ==================== TAB 3: Upscale (preserve) ====================
    with tab3:
```

이 블록 다음 줄은 `if __name__ == "__main__":` (현재 1094)이다. 따라서 정확히 1013-1091을 들어내면 된다. 삭제 후 함수 본문 마지막은 우리가 Task 2에서 다시 쓸 `with tab2:` 블록의 끝이 되어야 한다.

(주의: Tab2 블록도 곧 Task 2에서 통째로 교체할 예정이지만, 본 task는 "삭제만" 수행한다. Tab2 블록은 일단 그대로 둔다.)

- [ ] **Step 3: 구문 검증**

Run: `.venv/bin/python -c "import ast; ast.parse(open('demo.py').read()); print('syntax OK')"`
Expected: `syntax OK`

- [ ] **Step 4: 임포트 스모크**

Run: `.venv/bin/python -c "import demo; print('demo import OK')" 2>&1 | tail -1`
Expected: `demo import OK`

- [ ] **Step 5: Commit**

```bash
git add demo.py
git commit -m "refactor: drop Upscale tab, prepare unified Refine tab"
```

---

## Task 2: Tab2 Feedback Chat 블록을 통합 Refine 채팅으로 교체

**Files:**
- Modify: `demo.py:931-1011` (현재 Tab2 Feedback Chat 블록 전체 교체)

- [ ] **Step 1: 기존 Tab2 블록 위치 재확인**

Run: `grep -n "TAB 2:\|TAB 3:\|if __name__" demo.py`
Expected: `TAB 2: Feedback Chat`이 나오고, `TAB 3`은 안 나와야 함(Task 1에서 삭제됨), `if __name__`이 그 직후.

- [ ] **Step 2: 기존 Tab2 블록 전체를 통합 Refine 채팅으로 교체**

`demo.py`에서 다음으로 시작하는 블록 전체:
```python
    # ==================== TAB 2: Feedback Chat ====================
    with tab2:
```
부터 그 블록의 끝(다음 함수/`if __name__` 직전까지)을 아래로 교체한다:

```python
    # ==================== TAB 2: Refine (unified chat) ====================
    with tab2:
        st.markdown("### ✨ Refine — 한 채팅에서 편집과 보존 업스케일을 모두")
        st.caption("Generate 탭에서 candidate를 보내거나 이미지를 업로드한 뒤, ChatGPT처럼 수정 지시를 주거나 🔍 버튼으로 보존 업스케일을 실행하세요.")

        # ---- adopt an image sent from the Generate tab (resets the conversation) ----
        if st.session_state.get("chat_seed_image") is not None:
            st.session_state["chat_active_image"] = st.session_state.pop("chat_seed_image")
            st.session_state["chat_history"] = []
            st.toast("✨ Candidate를 Refine 채팅으로 불러왔습니다.")

        # ---- first-entry fallback uploader (hidden once active is set) ----
        if "chat_active_image" not in st.session_state:
            chat_uploaded = st.file_uploader(
                "또는 이미지 업로드로 시작", type=["png", "jpg", "jpeg"], key="chat_uploader"
            )
            if chat_uploaded is not None and st.button("업로드한 이미지로 시작", key="chat_use_upload"):
                _img = Image.open(chat_uploaded).convert("RGB")
                _buf = BytesIO()
                _img.save(_buf, format="JPEG", quality=95)
                st.session_state["chat_active_image"] = _buf.getvalue()
                st.session_state["chat_history"] = []
                st.rerun()
            st.info("Generate 탭에서 candidate의 '✨ Refine' 버튼을 누르거나, 위에서 이미지를 업로드하세요.")
        else:
            # ---- sticky header: current active image + global upscale + reset ----
            head_col1, head_col2, head_col3 = st.columns([3, 1, 1])
            with head_col1:
                st.markdown("**현재 이미지 (편집은 이 이미지에 적용됩니다):**")
                st.image(Image.open(BytesIO(st.session_state["chat_active_image"])), width=320)
            with head_col2:
                if st.button("🔍 보존 업스케일", key="chat_upscale_active", use_container_width=True,
                             help="현재 이미지를 4K로, 내용은 그대로 유지. 결과에 변화 픽셀 오버레이가 함께 표시됨."):
                    _run_upscale_turn(st.session_state["chat_active_image"])
                    st.rerun()
            with head_col3:
                if st.button("🗑 새 대화", key="chat_reset", use_container_width=True,
                             help="현재 이미지와 히스토리를 초기화"):
                    st.session_state.pop("chat_active_image", None)
                    st.session_state["chat_history"] = []
                    st.rerun()

            # ---- history rendering ----
            st.session_state.setdefault("chat_history", [])
            for i, turn in enumerate(st.session_state["chat_history"]):
                with st.chat_message(turn["role"]):
                    if turn["role"] == "user":
                        if turn.get("text"):
                            st.write(turn["text"])
                        if turn.get("ref_image"):
                            st.image(
                                Image.open(BytesIO(turn["ref_image"])),
                                width=160,
                                caption="첨부 참조 이미지",
                            )
                    else:  # assistant
                        kind = turn.get("kind", "edit")
                        img_bytes = turn.get("image")
                        if img_bytes:
                            st.image(
                                Image.open(BytesIO(img_bytes)),
                                use_container_width=True,
                                caption=("🔍 보존 업스케일" if kind == "upscale" else None),
                            )
                            # inline diff overlay for upscale turns
                            if kind == "upscale" and turn.get("source_image"):
                                src_img = Image.open(BytesIO(turn["source_image"])).convert("RGB")
                                out_img = Image.open(BytesIO(img_bytes)).convert("RGB")
                                diff = compute_preservation_diff(src_img, out_img)
                                st.image(
                                    Image.open(BytesIO(diff["overlay_png_bytes"])),
                                    use_container_width=True,
                                    caption=f"🧪 변화 픽셀 {diff['changed_ratio']*100:.2f}% (빨강=달라진 픽셀)",
                                )

                            # action row
                            act_cols = st.columns(3 if kind == "edit" else 2)
                            with act_cols[0]:
                                if st.button("↩️ 이 버전으로", key=f"revert_{i}", use_container_width=True):
                                    st.session_state["chat_active_image"] = img_bytes
                                    st.toast("이 버전을 active로 설정했습니다.")
                                    st.rerun()
                            if kind == "edit":
                                with act_cols[1]:
                                    if st.button("🔍 보존 업스케일", key=f"upscale_turn_{i}", use_container_width=True):
                                        _run_upscale_turn(img_bytes)
                                        st.rerun()
                                with act_cols[2]:
                                    st.download_button(
                                        "⬇️ Download",
                                        data=img_bytes,
                                        file_name=f"refine_turn_{i}.png",
                                        mime="image/png",
                                        key=f"dl_{i}",
                                        use_container_width=True,
                                    )
                            else:  # upscale row: revert + download
                                with act_cols[1]:
                                    st.download_button(
                                        "⬇️ Download",
                                        data=img_bytes,
                                        file_name=f"upscaled_turn_{i}.png",
                                        mime="image/png",
                                        key=f"dl_{i}",
                                        use_container_width=True,
                                    )
                        if turn.get("text") and not img_bytes:
                            st.error(turn["text"])
                        elif turn.get("text") and img_bytes and kind == "upscale":
                            st.caption(turn["text"])

            # ---- chat input ----
            user_msg = st.chat_input(
                "수정할 내용을 입력하세요 (이미지 첨부 가능). 업스케일은 위의 🔍 버튼을 사용하세요.",
                accept_file=True,
                file_type=["png", "jpg", "jpeg"],
            )
            if user_msg:
                instruction = getattr(user_msg, "text", "") or ""
                files = getattr(user_msg, "files", None) or []
                ref_bytes = None
                if files:
                    _ref = Image.open(files[0]).convert("RGB")
                    _rbuf = BytesIO()
                    _ref.save(_rbuf, format="JPEG", quality=95)
                    ref_bytes = _rbuf.getvalue()

                if not instruction.strip() and ref_bytes is None:
                    st.warning("수정 지시를 입력하세요.")
                else:
                    st.session_state["chat_history"].append(
                        {
                            "role": "user",
                            "text": instruction,
                            "ref_image": ref_bytes,
                            "image": None,
                            "kind": None,
                            "source_image": None,
                        }
                    )
                    with st.spinner("편집 중..."):
                        edited, msg = asyncio.run(
                            refine_image_with_nanoviz(
                                image_bytes=st.session_state["chat_active_image"],
                                edit_prompt=instruction
                                or "Apply the change shown in the reference image.",
                                aspect_ratio=st.session_state.get("chat_aspect_ratio", "16:9"),
                                image_size="2K",
                                reference_image_bytes=ref_bytes,
                            )
                        )
                    if edited:
                        st.session_state["chat_active_image"] = edited
                        st.session_state["chat_history"].append(
                            {
                                "role": "assistant",
                                "text": msg,
                                "ref_image": None,
                                "image": edited,
                                "kind": "edit",
                                "source_image": None,
                            }
                        )
                    else:
                        st.session_state["chat_history"].append(
                            {
                                "role": "assistant",
                                "text": msg,
                                "ref_image": None,
                                "image": None,
                                "kind": "edit",
                                "source_image": None,
                            }
                        )
                    st.rerun()
```

> 참고: 위 블록은 모듈 함수 `_run_upscale_turn(base_image_bytes)`을 호출한다. 이 함수는 Task 3에서 추가한다. Task 2를 먼저 끝낸 후 Task 3에서 추가하므로, Step 4의 구문/임포트 검증은 `NameError` 없이 통과해야 함 — *하지만* 실제 채팅 사용은 Task 3 이후에 가능. 본 task의 Step 4 임포트 검증은 모듈 로드만 확인하며 함수 미정의는 호출 시점에서만 터지므로 import는 정상 동작한다(Python의 lazy name resolution).

- [ ] **Step 3: 구문 검증**

Run: `.venv/bin/python -c "import ast; ast.parse(open('demo.py').read()); print('syntax OK')"`
Expected: `syntax OK`

- [ ] **Step 4: 임포트 스모크**

Run: `.venv/bin/python -c "import demo; print('demo import OK')" 2>&1 | tail -1`
Expected: `demo import OK`

- [ ] **Step 5: Commit**

```bash
git add demo.py
git commit -m "feat: unified Refine chat (edit + upscale in one thread)"
```

---

## Task 3: `_run_upscale_turn` 헬퍼 추가

**Files:**
- Modify: `demo.py` (`refine_image_with_nanoviz` 함수 정의 바로 **앞**에 모듈 함수 추가)

- [ ] **Step 1: 헬퍼 함수 추가**

`demo.py`에서 `async def refine_image_with_nanoviz(`로 시작하는 줄 바로 앞에 다음 함수를 삽입한다 (그 직전 줄은 `PRESERVE_UPSCALE_PROMPT = (` 블록의 닫는 `)` 다음이다):

```python
def _run_upscale_turn(base_image_bytes: bytes) -> None:
    """Run a preserve-upscale call and append an 'upscale' turn to chat history.

    Always uses PRESERVE_UPSCALE_PROMPT, 4K, 16:9. Result is NOT adopted as
    chat_active_image; the user adopts it explicitly via the revert button.
    """
    import streamlit as st
    st.session_state.setdefault("chat_history", [])
    st.session_state["chat_history"].append(
        {
            "role": "user",
            "text": "[🔍 보존 업스케일 실행]",
            "ref_image": None,
            "image": None,
            "kind": None,
            "source_image": None,
        }
    )
    with st.spinner("4K로 업스케일 중 (내용 보존)..."):
        out, msg = asyncio.run(
            refine_image_with_nanoviz(
                image_bytes=base_image_bytes,
                edit_prompt=PRESERVE_UPSCALE_PROMPT,
                aspect_ratio="16:9",
                image_size="4K",
            )
        )
    st.session_state["chat_history"].append(
        {
            "role": "assistant",
            "text": msg,
            "ref_image": None,
            "image": out,
            "kind": "upscale",
            "source_image": base_image_bytes,
        }
    )
```

- [ ] **Step 2: 구문 검증**

Run: `.venv/bin/python -c "import ast; ast.parse(open('demo.py').read()); print('syntax OK')"`
Expected: `syntax OK`

- [ ] **Step 3: 임포트 스모크**

Run: `.venv/bin/python -c "import demo; print(callable(demo._run_upscale_turn))"`
Expected: `True`

- [ ] **Step 4: Commit**

```bash
git add demo.py
git commit -m "feat: add _run_upscale_turn helper for chat-driven preserve upscale"
```

---

## Task 4: Tab1 candidate 액션 버튼 2개 → 1개로 통합

**Files:**
- Modify: `demo.py:~390-401` (display_candidate_result 안 action 버튼 블록)

- [ ] **Step 1: 두 버튼 블록을 단일 ✨ Refine 버튼으로 교체**

`demo.py`에서 다음 블록(현재 line 약 390-401)을 정확히 찾아 교체한다:

기존:
```python
            # Action buttons: send this candidate to the Feedback Chat or Upscale tab
            jpg_bytes = base64.b64decode(result[final_image_key])
            act1, act2 = st.columns(2)
            with act1:
                if st.button("💬 피드백", key=f"feedback_candidate_{candidate_id}", use_container_width=True):
                    st.session_state["chat_base_image"] = jpg_bytes
                    st.toast("💬 'Feedback Chat' 탭으로 보냈습니다. 상단 탭을 클릭하세요.")
            with act2:
                if st.button("🔍 업스케일", key=f"upscale_candidate_{candidate_id}", use_container_width=True):
                    st.session_state["upscale_source_image"] = jpg_bytes
                    st.toast("🔍 'Upscale' 탭으로 보냈습니다. 상단 탭을 클릭하세요.")
```

신규:
```python
            # Action button: send this candidate to the unified Refine chat
            jpg_bytes = base64.b64decode(result[final_image_key])
            if st.button("✨ Refine", key=f"refine_candidate_{candidate_id}", use_container_width=True,
                         help="이 candidate를 Refine 채팅으로 보내 편집·보존 업스케일을 이어서 진행"):
                st.session_state["chat_seed_image"] = jpg_bytes
                st.toast("✨ 'Refine' 탭으로 보냈습니다. 상단 탭을 클릭하세요.")
```

> session_state 키 이름 통일: 기존 `chat_base_image`/`upscale_source_image` → 신규 `chat_seed_image`. Tab2 블록(Task 2)은 이미 `chat_seed_image`를 읽는다.

- [ ] **Step 2: 구문 검증**

Run: `.venv/bin/python -c "import ast; ast.parse(open('demo.py').read()); print('syntax OK')"`
Expected: `syntax OK`

- [ ] **Step 3: 임포트 + 단위 테스트 회귀**

Run:
```bash
.venv/bin/python -c "import demo; print('demo import OK')" 2>&1 | tail -1
.venv/bin/python tests/test_preservation_diff.py 2>&1 | tail -1
```
Expected: `demo import OK` 그리고 `ALL PASS`

- [ ] **Step 4: Commit**

```bash
git add demo.py
git commit -m "feat: collapse candidate action buttons into single Refine entry"
```

---

## Task 5: SETUP.md 갱신 + Streamlit 기동 스모크

**Files:**
- Modify: `SETUP.md` (옵션 A의 사용 흐름 6/7번 항목)

- [ ] **Step 1: 사용 흐름 항목 수정**

`SETUP.md`에서 다음 줄을 찾아:

기존:
```markdown
6. 검토 후 **🚀 Generate Candidates** 클릭 → 1~5분 후 다이어그램 후보들 표시 (기본 후보 3개)
7. 각 candidate 카드의 **💬 피드백** / **🔍 업스케일** 버튼으로 *Feedback Chat* 탭(이미지+텍스트 반복 편집)·*Upscale* 탭(보존 업스케일 + 시각 diff 검증)으로 보낼 수 있음
```

신규:
```markdown
6. 검토 후 **🚀 Generate Candidates** 클릭 → 1~5분 후 다이어그램 후보들 표시 (기본 후보 3개)
7. 각 candidate 카드의 **✨ Refine** 버튼으로 *Refine* 탭으로 보내, 한 채팅 안에서 텍스트/이미지 첨부로 반복 편집하고 🔍 버튼으로 보존 업스케일 + 시각 diff 검증까지 수행
```

- [ ] **Step 2: Streamlit 헤드리스 기동 스모크**

Run:
```bash
.venv/bin/streamlit run demo.py --server.headless true --server.port 8599 --browser.gatherUsageStats false >/tmp/st_smoke.log 2>&1 &
ST_PID=$!
for i in $(seq 1 20); do
  CODE=$(curl -s -o /dev/null -w "%{http_code}" http://localhost:8599 2>/dev/null)
  if [ "$CODE" = "200" ]; then break; fi
  sleep 1
done
echo "HTTP: $CODE"
kill $ST_PID 2>/dev/null
echo "--- log tail ---"; tail -10 /tmp/st_smoke.log
```
Expected: `HTTP: 200` 그리고 로그 끝부분에 `Traceback`/`ScriptRunError`가 없어야 한다.

- [ ] **Step 3: 단위 테스트 회귀 마지막 확인**

Run: `.venv/bin/python tests/test_preservation_diff.py 2>&1 | tail -1`
Expected: `ALL PASS`

- [ ] **Step 4: Commit**

```bash
git add SETUP.md
git commit -m "docs: document unified Refine flow"
```

---

## Self-Review

**1. Spec coverage:**
- §3 Tab 구조 (Tab1 그대로, Tab2 통합, Tab3 폐기) → Task 1 + Task 2. ✓
- §4.1 sticky 상단(active + 🔍 + 🗑 새 대화) → Task 2 헤더 영역. ✓
- §4.2 turn 스키마(`role,text,ref_image,image,kind,source_image`) + 분기 렌더(edit vs upscale) → Task 2 history rendering 블록. ✓
- §4.3 입력란 `st.chat_input(accept_file=True)` → Task 2 입력란. ✓
- §5 트리거 매트릭스 (텍스트만 / 텍스트+첨부 / 첨부만 / 상단 🔍 / 메시지 🔍) → Task 2 입력 처리 + Task 3 `_run_upscale_turn`. 다섯 경로 모두 커버. ✓
- §6 active 채택 규칙(edit 자동 / upscale 명시) → Task 2: edit 분기에서 `chat_active_image = edited`, upscale 분기에서는 채택 없이 history append만(Task 3 헬퍼). ✓
- §7 candidate 진입 버튼 2→1 → Task 4. ✓
- §8 session_state 키(`chat_seed_image`, `chat_active_image`, `chat_history`, `chat_aspect_ratio`) → 생산/소비 일치. ✓
- §9 에러/엣지(이미지 없음, 빈 입력, 업스케일 결과 크기 불일치) → Task 2의 if-not-edited 분기 + warning + `compute_preservation_diff`의 내부 Lanczos. ✓
- §10 YAGNI 항목은 작업에 포함되지 않음. ✓
- §11 Files touched: demo.py + SETUP.md → Task 1-5 모두 이 두 파일만 건드림. ✓

**2. Placeholder scan:** 모든 step에 실제 코드/명령 포함. "appropriate", "TBD", "TODO", "similar to" 패턴 없음. ✓

**3. Type consistency:**
- turn dict 키(`role, text, ref_image, image, kind, source_image`)는 Task 2(append/render)와 Task 3(append) 모두 동일하게 사용. ✓
- session_state 키 `chat_seed_image` — Task 4(set)와 Task 2(get/pop) 일치. `chat_active_image`, `chat_history` 일치. ✓
- `_run_upscale_turn(base_image_bytes)` 시그니처 — Task 3 정의와 Task 2의 두 호출 지점(`st.session_state["chat_active_image"]` 인자, `img_bytes` 인자) 일치. ✓
- `compute_preservation_diff` 반환 키(`overlay_png_bytes`, `changed_ratio`) — Task 2 사용처가 직전 구현과 일치. ✓
