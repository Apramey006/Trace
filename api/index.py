"""Vercel serverless entry for the TRACE RCA backend.

Runs the same FastAPI app as `uvicorn trace_agent.api:app`, imported from the
bundled agent/ source. Writable paths are redirected to /tmp because the
function filesystem is read-only.
"""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agent"))
os.environ.setdefault("TRACE_UPLOAD_DIR", "/tmp/trace_uploads")
os.environ.setdefault("TRACE_EXAMPLES_DIR", str(ROOT / "data_generation" / "examples"))
os.chdir("/tmp")  # pause/resume checkpoints write relative paths

from trace_agent.api import app  # noqa: E402,F401
