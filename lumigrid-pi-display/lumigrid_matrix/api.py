"""Small authenticated local API; the dashboard ships with the Python package."""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timezone
import hmac
import os
from pathlib import Path
import platform
import threading
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import __version__
from .config import AppConfig, ConfigConflict, ConfigStore
from .network import NetworkMonitor
from .runtime import MatrixRuntime

MAX_REQUEST_BYTES = 64 * 1024
WEB = Path(__file__).with_name("web")


class RequestSizeLimit:
    """Bound streamed JSON bodies too, rather than trusting Content-Length."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] not in {"POST", "PUT", "PATCH"}:
            return await self.app(scope, receive, send)
        chunks, size = [], 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            size += len(chunk)
            if size > MAX_REQUEST_BYTES:
                return await JSONResponse({"detail": "Request exceeds 64 KiB"}, status_code=413)(scope, receive, send)
            chunks.append(chunk)
            if not message.get("more_body", False):
                break
        delivered = False

        async def bounded_receive():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": b"".join(chunks), "more_body": False}
            return await receive()

        await self.app(scope, bounded_receive, send)


class ConfigUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    config: AppConfig
    revision: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class ControlCommand(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    action: Literal["pause", "resume", "next", "show", "test", "stop_test"]
    scene_id: Annotated[str | None, Field(max_length=48)] = None
    pattern: Literal["grid", "red", "green", "blue", "white"] | None = None
    seconds: Annotated[float, Field(ge=1, le=30)] = 10


def create_app(runtime: MatrixRuntime, store: ConfigStore, *, token: str | None,
               network_monitor: NetworkMonitor | None = None) -> FastAPI:
    """The CLI permits missing auth only on an explicitly loopback listener."""
    configuration_lock = threading.RLock()
    bearer = HTTPBearer(auto_error=False)
    network = network_monitor if network_monitor is not None else NetworkMonitor()

    @asynccontextmanager
    async def lifespan(_app):
        if os.geteuid() == 0:
            raise RuntimeError("Refusing to run the web application as root")
        try:
            runtime.start()
            yield
        finally:
            runtime.close()

    app = FastAPI(title="LumiGrid Matrix", version=__version__, lifespan=lifespan,
                  docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(RequestSizeLimit)

    @app.middleware("http")
    async def response_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "img-src 'self' blob: data:; connect-src 'self'; "
            "object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        )
        response.headers["Cache-Control"] = "no-store" if request.url.path.startswith(("/api/", "/healthz")) else "no-cache"
        return response

    def authorize(request: Request, credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
        if token:
            supplied = credentials.credentials if credentials is not None else ""
            if not hmac.compare_digest(supplied.encode("utf-8"), token.encode("utf-8")):
                raise HTTPException(401, "Enter the controller access key", headers={"WWW-Authenticate": "Bearer"})
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            origin = request.headers.get("origin")
            expected_origin = f"{request.url.scheme}://{request.headers.get('host', '')}"
            if origin and origin != expected_origin:
                raise HTTPException(403, "Cross-origin changes are not allowed")
            if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
                raise HTTPException(415, "Use application/json")

    protected = [Depends(authorize)]

    @app.get("/api/health")
    def health():
        state = runtime.status()
        ok = state["output"]["healthy"]
        return JSONResponse({"ok": ok, "auth_required": bool(token), "version": __version__,
                             "output_state": state["output"]["state"]},
                            status_code=200 if ok else 503)

    @app.get("/healthz")
    def readiness():
        state = runtime.status()
        ok = state["output"]["healthy"]
        return JSONResponse({"ok": ok}, status_code=200 if ok else 503)

    @app.get("/api/status", dependencies=protected)
    def status():
        return runtime.status()

    @app.get("/api/network", dependencies=protected)
    def network_status():
        # Read-only, bounded and cached. This process cannot provision Wi-Fi or
        # read the root-only hotspot password; display work remains independent.
        return network.status()

    @app.get("/api/diagnostics", dependencies=protected)
    def diagnostics():
        state = runtime.status()
        safe_runtime = {key: state[key] for key in (
            "mode", "running", "power", "paused", "scene_kind", "scene_count",
            "brightness", "width", "height", "panel_cols", "panel_rows", "frame_id",
            "uptime_seconds", "local_time", "restart_required", "output",
        )}
        safe_runtime["output_error_present"] = bool(state["output_error"])
        safe_runtime["sensor"] = {key: state["sensor"][key] for key in ("backend", "state", "age_seconds")}
        safe_runtime["sensor"]["error_present"] = bool(state["sensor"]["error"])
        report = {
            "schema_version": 1, "version": __version__,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "system": {"os": platform.system(), "kernel": platform.release(),
                       "architecture": platform.machine(), "python": platform.python_version()},
            "runtime": safe_runtime, "network": network.status(),
            "contents": "Includes device addresses and Wi-Fi name. Excludes passwords, control keys, saved scenes and raw error logs.",
        }
        return JSONResponse(report, headers={"Content-Disposition": 'attachment; filename="lumigrid-diagnostics.json"'})

    def config_response(config: AppConfig, revision: str):
        return {"config": config.model_dump(mode="json"), "revision": revision,
                "restart_required": runtime.restart_required}

    @app.get("/api/config", dependencies=protected)
    def get_config():
        with configuration_lock:
            try:
                config, revision = store.snapshot()
            except (OSError, ValueError, ValidationError) as exc:
                raise HTTPException(503, "Saved configuration cannot be read; inspect the service log") from exc
            runtime.apply_config(config)
            return config_response(config, revision)

    @app.put("/api/config", dependencies=protected)
    def put_config(update: ConfigUpdate):
        with configuration_lock:
            try:
                config, revision = store.save(update.config, update.revision)
            except ConfigConflict as exc:
                raise HTTPException(409, {"message": str(exc), "revision": exc.actual_revision}) from exc
            except OSError as exc:
                raise HTTPException(503, "Could not save settings; previous settings remain active") from exc
            except (ValueError, ValidationError) as exc:
                raise HTTPException(422, "Saved settings are invalid; repair the config file before saving") from exc
            runtime.apply_config(config)
            return config_response(config, revision)

    @app.post("/api/control", dependencies=protected)
    def control(command: ControlCommand):
        try:
            return runtime.control(command.action, scene_id=command.scene_id,
                                   pattern=command.pattern, seconds=command.seconds)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get("/api/frame.png", dependencies=protected)
    def preview():
        return Response(runtime.preview_png(), media_type="image/png")

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(WEB / "index.html")

    app.mount("/assets", StaticFiles(directory=WEB), name="assets")
    return app
