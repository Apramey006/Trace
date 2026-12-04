"""FastAPI backend: accept episode logs, run the pipeline, serve frontend-shaped runs.

Start it from agent/ with:

    uvicorn trace_agent.api:app --reload --port 8000

Endpoints:
  GET  /health            liveness
  GET  /episodes          example episodes available on this machine
  POST /investigate       {"episode": name-or-path, "model"?, "judge_model"?, "margin"?}
                          runs the full pipeline on every truth incident
  POST /upload            multipart JSONL stream files (plus optional faults.json truth);
                          returns an episode id usable with /investigate
  POST /alert             {"episode": ..., "alert": {...}, "model"?}
                          opens one incident from a detection alert and investigates it

Without a model id the server uses the scripted demo investigator, which only knows
the committed example faults; pass a LiteLLM model id (for example
bedrock/us.anthropic.claude-sonnet-5-5) for real investigations.
"""

from __future__ import annotations

import json
import os
import uuid
from pathlib import Path
from typing import Any, Callable

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from evals.export_frontend import SCRIPTS, _timeline
from evals.run_eval import NO_USER_ANSWER

from .episode import episode_base_ts, incident_from_alert, incidents_from_truth, load_episode
from .llm import LLM
from .pipeline import PausedRun, resume_incident, run_incident
from .schema import Incident

REPO_ROOT = Path(__file__).resolve().parents[2]
EXAMPLES_DIR = Path(os.environ.get("TRACE_EXAMPLES_DIR", str(REPO_ROOT / "data_generation" / "examples")))
UPLOAD_DIR = Path(os.environ.get("TRACE_UPLOAD_DIR", str(Path(__file__).resolve().parents[1] / "runs_uploads")))

# factory(incident, model, cause_id) -> LLM. cause_id is the truth cause when known.
InvestigatorFactory = Callable[[Incident, str | None, str | None], LLM]


def _check_model(model: str) -> str:
    # TRACE_ALLOWED_MODELS caps which model ids a public deployment will pay to run.
    allowed = {m.strip() for m in os.environ.get("TRACE_ALLOWED_MODELS", "").split(",") if m.strip()}
    if allowed and model not in allowed:
        raise HTTPException(
            status_code=400,
            detail=f"model not allowed on this server; allowed: {sorted(allowed)}",
        )
    return model


def _default_factory(incident: Incident, model: str | None, cause_id: str | None) -> LLM:
    if model:
        from .llm import LiteLLMClient

        return LiteLLMClient(_check_model(model))
    if cause_id in SCRIPTS:
        return SCRIPTS[cause_id](incident)
    raise HTTPException(
        status_code=400,
        detail="No scripted investigator covers this incident; pass a LiteLLM model id in 'model'.",
    )


def _resolve_episode(episode: str) -> Path:
    for candidate in (Path(episode), EXAMPLES_DIR / episode, UPLOAD_DIR / episode):
        if (candidate / "obs").is_dir():
            return candidate
    raise HTTPException(status_code=404, detail=f"episode not found: {episode}")


class InvestigateRequest(BaseModel):
    episode: str
    model: str | None = None
    judge_model: str | None = None
    margin: float = 60.0


class AlertRequest(BaseModel):
    episode: str
    alert: dict[str, Any]
    model: str | None = None
    judge_model: str | None = None


def create_app(investigator_factory: InvestigatorFactory = _default_factory) -> FastAPI:
    # Native telemetry off: when opentelemetry-api happens to be installed (litellm
    # pulls it in), FastAPI's telemetry layer can hit version-mismatched signatures
    # and 500 every request. We do not use OTel here.
    app = FastAPI(title="TRACE RCA backend",
                  telemetry={"tracing": False, "metrics": False, "logs": False, "operation_spans": False})
    app.add_middleware(
        CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"]
    )

    @app.exception_handler(Exception)
    async def _unhandled_error(request, exc):  # noqa: ANN001
        from fastapi.responses import JSONResponse

        return JSONResponse(
            status_code=500,
            content={"detail": f"investigation failed: {type(exc).__name__}: {exc}"},
            headers={"Access-Control-Allow-Origin": "*"},
        )

    def _judge(judge_model: str | None) -> LLM | None:
        if not judge_model:
            return None
        from .llm import LiteLLMClient

        return LiteLLMClient(_check_model(judge_model))

    def _run(incident: Incident, store, investigator: LLM, judge: LLM | None,
             episode_name: str, truth_cause: str | None) -> dict[str, Any]:
        outcome = run_incident(incident, store, investigator, judge=judge, save_dir=None)
        if isinstance(outcome, PausedRun):
            outcome = resume_incident(outcome.checkpoint_path, NO_USER_ANSWER, store,
                                      investigator, judge=judge, save_dir=None)
        report, traj = outcome
        return {
            "episode": episode_name,
            "incident": incident.model_dump(mode="json"),
            "truth_cause": truth_cause,
            "report": report.model_dump(mode="json"),
            "trajectory": traj.records,
            "timeline": _timeline(store, incident, report),
        }

    @app.get("/health")
    def health() -> dict[str, bool]:
        return {"ok": True}

    @app.get("/episodes")
    def episodes() -> list[dict[str, Any]]:
        out = []
        for base in (EXAMPLES_DIR, UPLOAD_DIR):
            if not base.is_dir():
                continue
            for p in sorted(base.iterdir()):
                if (p / "obs").is_dir():
                    truth = p / "truth" / "faults.json"
                    faults = json.loads(truth.read_text()) if truth.exists() else []
                    out.append({"name": p.name, "uploaded": base == UPLOAD_DIR,
                                "faults": [f.get("kind") for f in faults]})
        return out

    @app.post("/investigate")
    def investigate(req: InvestigateRequest) -> dict[str, Any]:
        path = _resolve_episode(req.episode)
        store = load_episode(str(path))
        pairs = incidents_from_truth(str(path), margin_s=req.margin)
        if not pairs:
            return {"runs": [], "note": "fault-free episode, nothing to investigate"}
        judge = _judge(req.judge_model)
        runs = []
        for incident, truth in pairs:
            investigator = investigator_factory(incident, req.model, truth.cause_id)
            runs.append(_run(incident, store, investigator, judge, path.name, truth.cause_id))
        return {"runs": runs}

    @app.post("/upload")
    async def upload(files: list[UploadFile] = File(...),
                     truth: UploadFile | None = File(None)) -> dict[str, Any]:
        episode_id = f"upload_{uuid.uuid4().hex[:8]}"
        obs = UPLOAD_DIR / episode_id / "obs"
        obs.mkdir(parents=True, exist_ok=True)
        names = []
        for f in files:
            name = Path(f.filename or "stream.jsonl").name  # strip any client path
            if not name.endswith((".jsonl", ".jsonl.gz", ".json")):
                raise HTTPException(status_code=400, detail=f"unsupported file type: {name}")
            (obs / name).write_bytes(await f.read())
            names.append(name)
        if truth is not None:
            tdir = UPLOAD_DIR / episode_id / "truth"
            tdir.mkdir(parents=True, exist_ok=True)
            (tdir / "faults.json").write_bytes(await truth.read())
        return {"episode": episode_id, "streams": names, "has_truth": truth is not None}

    @app.post("/investigate_files")
    async def investigate_files(files: list[UploadFile] = File(...),
                                truth: UploadFile | None = File(None),
                                model: str | None = None,
                                judge_model: str | None = None) -> dict[str, Any]:
        """Upload and investigate in one request, so it works on stateless hosts too."""
        import tempfile

        root = Path(tempfile.mkdtemp(prefix="trace_ep_"))
        obs = root / "obs"
        obs.mkdir()
        for f in files:
            name = Path(f.filename or "stream.jsonl").name
            if not name.endswith((".jsonl", ".jsonl.gz", ".json")):
                raise HTTPException(status_code=400, detail=f"unsupported file type: {name}")
            (obs / name).write_bytes(await f.read())
        if truth is not None:
            (root / "truth").mkdir()
            (root / "truth" / "faults.json").write_bytes(await truth.read())
        if not (root / "truth" / "faults.json").exists():
            return {"runs": [], "note": "no truth/faults.json uploaded; without truth, pass a model id and use /alert"}
        store = load_episode(str(root))
        pairs = incidents_from_truth(str(root))
        if not pairs:
            return {"runs": [], "note": "fault-free episode, nothing to investigate"}
        judge = _judge(judge_model)
        runs = [
            _run(incident, store, investigator_factory(incident, model, t.cause_id), judge, root.name, t.cause_id)
            for incident, t in pairs
        ]
        return {"runs": runs}

    @app.post("/alert")
    def alert(req: AlertRequest) -> dict[str, Any]:
        path = _resolve_episode(req.episode)
        store = load_episode(str(path))
        base = episode_base_ts(str(path))
        incident = incident_from_alert(req.alert, base, episode_id=path.name)
        investigator = investigator_factory(incident, req.model, None)
        return _run(incident, store, investigator, _judge(req.judge_model), path.name, None)

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
