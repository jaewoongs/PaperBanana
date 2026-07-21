# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""
FastAPI wrapper for PaperBanana.

Exposes an async HTTP API so an external backend (rndcircle-be) can trigger
diagram/plot generation:

    POST /generate   -> starts a background job, returns { "jobId": ... } (202)
    GET  /health     -> liveness probe

When a job finishes, the server POSTs the result back to the caller-provided
`callbackUrl` (base64-encoded PNGs), so the backend never has to hold an open
connection for the multi-minute generation.

Run with:
    uvicorn server:app --host 0.0.0.0 --port 8080
"""

import asyncio
import base64
import logging
import os
import sys
from io import BytesIO
from pathlib import Path
from typing import Literal, Optional

import httpx
from fastapi import BackgroundTasks, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field, field_validator

# Ensure project root is on sys.path (mirrors skill/run.py)
PROJECT_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_ROOT))

from skill.run import ensure_dataset, ensure_model_config, extract_final_image_b64  # noqa: E402

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("paperbanana.server")

# Shared secret. The backend sends it as the `x-api-key` header; we send the
# same header back on the callback so the backend's internal-api-key guard
# accepts it.
INTERNAL_API_KEY = os.environ.get("INTERNAL_API_KEY", "")

# Global ceiling on how many generation jobs run at once. Excess jobs queue on
# the semaphore instead of hammering the image-gen API (rate limits) or blowing
# up process memory. Note the real concurrent LLM-call count is roughly
# MAX_CONCURRENT_JOBS * numCandidates, so keep this modest.
MAX_CONCURRENT_JOBS = int(os.environ.get("MAX_CONCURRENT_JOBS", "3"))
_job_semaphore = asyncio.Semaphore(MAX_CONCURRENT_JOBS)

# Per-request model selection is allow-listed so a caller can't trigger an
# arbitrary (or expensive) model. Which models are actually usable depends on
# the API keys configured on THIS server, so the allow-list is operator-owned:
# override via the ALLOWED_MAIN_MODELS / ALLOWED_IMAGE_GEN_MODELS env vars
# (comma-separated) as new keys/models are enabled. Defaults match the
# model_config.yaml defaults so a fresh deploy accepts the same models it runs.
_DEFAULT_ALLOWED_MAIN = "gemini-3.1-pro-preview"
_DEFAULT_ALLOWED_IMAGE_GEN = "gemini-3.1-flash-image-preview"


def _parse_allowlist(env_var: str, default: str) -> frozenset:
    raw = os.environ.get(env_var) or default
    return frozenset(m.strip() for m in raw.split(",") if m.strip())


ALLOWED_MAIN_MODELS = _parse_allowlist("ALLOWED_MAIN_MODELS", _DEFAULT_ALLOWED_MAIN)
ALLOWED_IMAGE_GEN_MODELS = _parse_allowlist("ALLOWED_IMAGE_GEN_MODELS", _DEFAULT_ALLOWED_IMAGE_GEN)

app = FastAPI(title="PaperBanana", version="1.0.0")


class GenerateRequest(BaseModel):
    jobId: str
    content: str = Field(..., min_length=1)
    caption: str = Field(..., min_length=1)
    task: Literal["diagram", "plot"] = "diagram"
    aspectRatio: str = "21:9"
    numCandidates: int = Field(3, ge=1, le=20)
    maxCriticRounds: int = Field(3, ge=1, le=5)
    callbackUrl: str
    # Optional per-request model overrides. When omitted, the server falls back
    # to its MAIN_MODEL_NAME / IMAGE_GEN_MODEL_NAME env vars, then to the
    # model_config.yaml defaults. Values are validated against the allow-list.
    mainModel: Optional[str] = None
    imageGenModel: Optional[str] = None

    @field_validator("mainModel")
    @classmethod
    def _check_main_model(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and v not in ALLOWED_MAIN_MODELS:
            raise ValueError(
                f"mainModel '{v}' is not allowed. Allowed: {sorted(ALLOWED_MAIN_MODELS)}"
            )
        return v

    @field_validator("imageGenModel")
    @classmethod
    def _check_image_gen_model(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and v not in ALLOWED_IMAGE_GEN_MODELS:
            raise ValueError(
                f"imageGenModel '{v}' is not allowed. Allowed: {sorted(ALLOWED_IMAGE_GEN_MODELS)}"
            )
        return v


class GenerateResponse(BaseModel):
    jobId: str


def _require_api_key(x_api_key: Optional[str]) -> None:
    if not INTERNAL_API_KEY:
        # Fail closed: never run unauthenticated in a deployed environment.
        raise HTTPException(status_code=500, detail="INTERNAL_API_KEY is not configured")
    if x_api_key != INTERNAL_API_KEY:
        raise HTTPException(status_code=401, detail="invalid x-api-key")


async def _generate_images(req: GenerateRequest) -> list[str]:
    """Run the PaperBanana pipeline and return base64-encoded PNG strings."""
    ensure_model_config()
    ensure_dataset(req.task)

    # Late imports so env/config are ready (same pattern as skill/run.py).
    from agents.critic_agent import CriticAgent
    from agents.planner_agent import PlannerAgent
    from agents.polish_agent import PolishAgent
    from agents.retriever_agent import RetrieverAgent
    from agents.stylist_agent import StylistAgent
    from agents.vanilla_agent import VanillaAgent
    from agents.visualizer_agent import VisualizerAgent
    from PIL import Image
    from utils import config
    from utils.paperviz_processor import PaperVizProcessor

    exp_mode = "demo_full"
    exp_config = config.ExpConfig(
        dataset_name="Demo",
        split_name="demo",
        exp_mode=exp_mode,
        retrieval_setting="auto",
        # priority: per-request override -> env var -> model_config.yaml defaults
        main_model_name=req.mainModel or os.environ.get("MAIN_MODEL_NAME", ""),
        image_gen_model_name=req.imageGenModel or os.environ.get("IMAGE_GEN_MODEL_NAME", ""),
        work_dir=PROJECT_ROOT,
    )

    processor = PaperVizProcessor(
        exp_config=exp_config,
        vanilla_agent=VanillaAgent(exp_config=exp_config),
        planner_agent=PlannerAgent(exp_config=exp_config),
        visualizer_agent=VisualizerAgent(exp_config=exp_config),
        stylist_agent=StylistAgent(exp_config=exp_config),
        critic_agent=CriticAgent(exp_config=exp_config),
        retriever_agent=RetrieverAgent(exp_config=exp_config),
        polish_agent=PolishAgent(exp_config=exp_config),
    )

    data_list = [
        {
            "filename": f"job_{req.jobId}_candidate_{i}",
            "caption": req.caption,
            "content": req.content,
            "visual_intent": req.caption,
            "additional_info": {"rounded_ratio": req.aspectRatio},
            "max_critic_rounds": req.maxCriticRounds,
        }
        for i in range(req.numCandidates)
    ]

    results = []
    async for result_data in processor.process_queries_batch(
        data_list, max_concurrent=req.numCandidates, do_eval=False
    ):
        results.append(result_data)

    images_b64_png: list[str] = []
    for idx, result in enumerate(results):
        b64 = extract_final_image_b64(result, exp_mode)
        if not b64:
            logger.warning("No image produced for candidate %s (job %s)", idx, req.jobId)
            continue
        if "," in b64:
            b64 = b64.split(",")[1]
        img = Image.open(BytesIO(base64.b64decode(b64)))
        buf = BytesIO()
        img.save(buf, format="PNG")
        images_b64_png.append(base64.b64encode(buf.getvalue()).decode("ascii"))

    return images_b64_png


async def _post_callback(url: str, payload: dict) -> None:
    headers = {"Content-Type": "application/json", "x-api-key": INTERNAL_API_KEY}
    async with httpx.AsyncClient(timeout=60.0) as client:
        resp = await client.post(url, json=payload, headers=headers)
        resp.raise_for_status()


async def _notify_started(req: GenerateRequest) -> None:
    """Tell the backend rendering has actually begun (QUEUED -> PROCESSING).

    Best-effort: a failure here must not abort the job."""
    try:
        await _post_callback(
            req.callbackUrl,
            {"jobId": req.jobId, "status": "PROCESSING"},
        )
    except Exception:  # noqa: BLE001
        logger.exception("Failed to deliver 'started' callback for job %s", req.jobId)


async def _run_job(req: GenerateRequest) -> None:
    try:
        if _job_semaphore.locked():
            logger.info("Job %s queued (concurrency limit %d reached)", req.jobId, MAX_CONCURRENT_JOBS)
        async with _job_semaphore:
            # Slot acquired -> generation is starting now.
            await _notify_started(req)
            images = await _generate_images(req)
        if not images:
            await _post_callback(
                req.callbackUrl,
                {"jobId": req.jobId, "status": "FAILED", "error": "생성된 이미지가 없습니다."},
            )
            return
        await _post_callback(
            req.callbackUrl,
            {"jobId": req.jobId, "status": "DONE", "images": images},
        )
        logger.info("Job %s done (%d images)", req.jobId, len(images))
    except Exception as exc:  # noqa: BLE001 - report any failure back to the caller
        logger.exception("Job %s failed", req.jobId)
        try:
            await _post_callback(
                req.callbackUrl,
                {"jobId": req.jobId, "status": "FAILED", "error": str(exc)},
            )
        except Exception:  # noqa: BLE001
            logger.exception("Failed to deliver failure callback for job %s", req.jobId)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}


@app.get("/models")
async def models() -> dict:
    """Expose the allow-listed model choices so callers can populate a picker."""
    return {
        "mainModels": sorted(ALLOWED_MAIN_MODELS),
        "imageGenModels": sorted(ALLOWED_IMAGE_GEN_MODELS),
    }


@app.post("/generate", response_model=GenerateResponse, status_code=202)
async def generate(
    req: GenerateRequest,
    background_tasks: BackgroundTasks,
    x_api_key: Optional[str] = Header(default=None),
) -> GenerateResponse:
    _require_api_key(x_api_key)
    # Kick off generation in the background; return immediately with the jobId.
    background_tasks.add_task(_run_job, req)
    return GenerateResponse(jobId=req.jobId)
