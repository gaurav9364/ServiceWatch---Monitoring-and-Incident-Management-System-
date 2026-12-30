"""Local-only synthetic service to reproduce healthy, slow, and failing endpoints."""
import asyncio
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from typing import Literal

app = FastAPI(title="ServiceWatch Demo Target")
mode = "healthy"

@app.get("/ready")
def ready():
    return {"status":"ready"}

@app.get("/health")
async def health():
    if mode == "down":
        return JSONResponse({"status":"unavailable"}, status_code=503)
    if mode == "slow":
        await asyncio.sleep(1.5)
    return {"status":mode}

@app.get("/stable")
def stable():
    return {"status":"healthy"}

@app.get("/mode")
def get_mode():
    return {"mode":mode}

@app.post("/mode/{new_mode}")
def set_mode(new_mode: Literal["healthy","slow","down"]):
    global mode
    mode = new_mode
    return {"mode":mode}
