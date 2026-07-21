# PaperBanana ↔ rndcircle-be 연동

rndcircle-be(NestJS)의 API 호출 시 PaperBanana 이미지 생성을 트리거하는 비동기 연동 문서.

## 아키텍처 (비동기 + 콜백)

생성이 3~30분 걸리므로 동기 응답은 불가능하다. `POST /generate`는 즉시 `jobId`만
반환하고, 완료되면 PaperBanana가 rndcircle-be의 콜백 엔드포인트로 결과를 push한다.
클라이언트는 rndcircle-be의 `GET /paper-banana/jobs/:jobId`를 폴링해 결과를 받는다.

```
Client → BE POST /paper-banana/generate → (BE) job=PENDING, Redis 저장
      ← 202 { jobId }                     BE → PaperBanana POST /generate → { jobId }
                                          (PaperBanana 백그라운드 생성 3~30분)
                                          PaperBanana → BE POST /paper-banana/internal/callback
                                                        { jobId, status, images(base64 png) }
                                          (BE) storage 업로드 → job=DONE(imageUrls)
Client → BE GET /paper-banana/jobs/:jobId → { status, imageUrls }
```

## PaperBanana API

FastAPI 서버(`server.py`).

### `POST /generate`  (헤더 `x-api-key: <INTERNAL_API_KEY>` 필수)
```json
{
  "jobId": "uuid",
  "content": "논문 method 텍스트",
  "caption": "그림 caption",
  "task": "diagram",          // or "plot"
  "aspectRatio": "21:9",
  "numCandidates": 3,
  "maxCriticRounds": 3,
  "callbackUrl": "https://be.example.com/paper-banana/internal/callback",
  "mainModel": "gemini-3.1-pro-preview",            // (선택) 없으면 서버 기본값
  "imageGenModel": "gemini-3.1-flash-image-preview" // (선택) 없으면 서버 기본값
}
```
→ `202 { "jobId": "uuid" }` (생성은 백그라운드에서 진행)

`mainModel`/`imageGenModel`은 **선택 필드**다. 생략하면 `MAIN_MODEL_NAME`/
`IMAGE_GEN_MODEL_NAME` env → `model_config.yaml` 기본값 순으로 fallback한다.
값을 주면 **화이트리스트 검증**을 거치며, 허용되지 않은 모델은 `422`로 거부된다.
허용 목록은 `GET /models`로 조회한다.

### `GET /models` → 화이트리스트 조회 (인증 불필요)
```json
{
  "mainModels": ["gemini-3.1-pro-preview"],
  "imageGenModels": ["gemini-3.1-flash-image-preview"]
}
```
허용 목록은 서버 env로 확장한다(콤마 구분):
`ALLOWED_MAIN_MODELS`, `ALLOWED_IMAGE_GEN_MODELS`. 기본값은 `model_config.yaml`
기본 모델과 동일. **주의**: 모델을 허용 목록에 넣어도 해당 provider의 API 키
(예: `OPENROUTER_API_KEY`)가 서버에 없으면 그 job은 `FAILED`로 떨어진다.

완료 시 PaperBanana가 `callbackUrl`로 아래를 POST (헤더 `x-api-key` 포함):
```json
{ "jobId": "uuid", "status": "DONE", "images": ["<base64 png>", ...] }
// 실패 시
{ "jobId": "uuid", "status": "FAILED", "error": "..." }
```

### `GET /health` → `{ "status": "ok" }`

## 실행

```bash
pip install -r requirements.txt
export INTERNAL_API_KEY=...          # rndcircle-be와 동일한 공유 시크릿
export OPENROUTER_API_KEY=...        # 또는 GOOGLE_API_KEY
uvicorn server:app --host 0.0.0.0 --port 8080
```

Docker:
```bash
docker build -f Dockerfile.api -t paperbanana-api .
docker run -p 8080:8080 \
  -e INTERNAL_API_KEY=... -e OPENROUTER_API_KEY=... \
  paperbanana-api
```

## rndcircle-be 환경변수 (v2 `.env`)

```
PAPER_BANANA_BASE_URL=http://paperbanana-api:8080        # PaperBanana 서버 주소
PAPER_BANANA_CALLBACK_BASE_URL=https://be.example.com    # BE 자신의 공개 주소 (콜백 수신)
INTERNAL_API_KEY=...                                     # 공유 시크릿 (이미 존재)
```

## 운영 참고

- `POST /generate`는 FastAPI `BackgroundTasks`로 생성을 처리한다. 트래픽이 많거나
  동시 job이 많아지면 Celery/arq 같은 전용 워커 큐로 교체 권장.
- 스케일은 `--workers` 대신 **레플리카 수**로 조정 (job이 프로세스 메모리에 상주).
- 콜백 전달 실패 시 현재는 로그만 남긴다. 필요하면 재시도/DLQ 추가.
