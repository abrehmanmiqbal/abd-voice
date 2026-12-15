from __future__ import annotations

import logging
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import __version__, routes_agent, routes_patients, telephony
from .config import get_settings
from .db import init_engine, session_factory
from .logging_utils import setup_logging
from .security import SECURITY_HEADERS

STATIC = Path(__file__).resolve().parent.parent / "static"
log = logging.getLogger("abd")


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    setup_logging(s.log_level)
    init_engine()
    if s.seed_demo:
        from .seed import seed

        seed(session_factory()())
    log.info("startup brand=%s llm=%s auth=%s", s.brand_name, bool(s.llm_api_key), bool(s.api_key))
    yield


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title=f"{s.brand_name} API", version=__version__, lifespan=lifespan)

    if s.cors_origins:
        app.add_middleware(CORSMiddleware, allow_origins=list(s.cors_origins), allow_methods=["*"], allow_headers=["*"])

    @app.middleware("http")
    async def hardening(request: Request, call_next):
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
        response = await call_next(request)
        response.headers["X-Request-ID"] = rid
        for k, v in SECURITY_HEADERS.items():
            response.headers.setdefault(k, v)
        if request.url.path.startswith(("/patients", "/api")):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request, exc):
        return JSONResponse({"data": None, "error": exc.detail}, status_code=exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        errors = {str(e["loc"][-1]): e["msg"] for e in exc.errors()}
        return JSONResponse({"data": None, "error": errors}, status_code=422)

    app.include_router(routes_patients.router)
    app.include_router(routes_agent.router)
    app.include_router(telephony.router)
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/dashboard", include_in_schema=False)
    def dashboard():
        return FileResponse(STATIC / "dashboard.html")

    return app


app = create_app()
