"""FastAPI control endpoint for the fog node.

Provides endpoints to query status and toggle rolling filter and Supabase upload at runtime.
"""
from fastapi import FastAPI, HTTPException, Header, Depends
from pydantic import BaseModel
import threading
import uvicorn
from pathlib import Path
import os
from fastapi.middleware.cors import CORSMiddleware

# Use absolute import so the module can be executed when scripts are run as top-level
from controller import CONTROLLER

app = FastAPI(title="Fog Control API")

# CORS: allow only if CONTROL_ALLOWED_ORIGINS is set (comma-separated)
allowed = os.environ.get("CONTROL_ALLOWED_ORIGINS")
if allowed:
    origins = [o.strip() for o in allowed.split(",") if o.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"]
    )

# API key: if CONTROL_API_KEY is set, require header 'X-API-Key' matching it
CONTROL_API_KEY = os.environ.get("CONTROL_API_KEY")


def require_api_key(x_api_key: str | None = Header(default=None)):
    if CONTROL_API_KEY:
        if not x_api_key or x_api_key != CONTROL_API_KEY:
            raise HTTPException(status_code=401, detail="Invalid or missing API key")
    return True


class ToggleRequest(BaseModel):
    enabled: bool


class SetWindowRequest(BaseModel):
    window: int


class SetThresholdRequest(BaseModel):
    threshold: float


@app.get("/status")
def status(dep=Depends(require_api_key)):
    return {
        "enable_filter": CONTROLLER.enable_filter,
        "enable_supabase": CONTROLLER.enable_supabase,
        "rolling_window": CONTROLLER.rolling_window,
        "threshold": CONTROLLER.threshold,
    }


@app.post("/filter")
def set_filter(req: ToggleRequest, dep=Depends(require_api_key)):
    CONTROLLER.set_filter(req.enabled)
    return {"enable_filter": CONTROLLER.enable_filter}


@app.post("/supabase")
def set_supabase(req: ToggleRequest, dep=Depends(require_api_key)):
    CONTROLLER.set_supabase(req.enabled)
    return {"enable_supabase": CONTROLLER.enable_supabase}


@app.post("/rolling_window")
def set_window(req: SetWindowRequest, dep=Depends(require_api_key)):
    if req.window < 1:
        raise HTTPException(status_code=400, detail="window must be >= 1")
    CONTROLLER.set_rolling_window(req.window)
    return {"rolling_window": CONTROLLER.rolling_window}


@app.post("/threshold")
def set_threshold(req: SetThresholdRequest, dep=Depends(require_api_key)):
    if req.threshold <= 0:
        raise HTTPException(status_code=400, detail="threshold must be > 0")
    CONTROLLER.set_threshold(req.threshold)
    return {"threshold": CONTROLLER.threshold}


def run_api(host: str = "127.0.0.1", port: int = 8000):
    """Run uvicorn in this thread (blocking)."""
    uvicorn.run(app, host=host, port=port, log_level="info")


def start_in_thread(host: str = "127.0.0.1", port: int = 8000):
    t = threading.Thread(target=run_api, args=(host, port), daemon=True)
    t.start()
    return t


if __name__ == "__main__":
    start_in_thread()
    print("Control API started. Press Ctrl-C to stop.")
    import time
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("Exiting")
