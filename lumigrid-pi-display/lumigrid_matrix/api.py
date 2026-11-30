"""Small authenticated local API; the dashboard ships with the Python package."""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timezone
import io
import os
from pathlib import Path
import platform
import subprocess
import threading
import time
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from . import __version__, system_clock, wifi_join
from .access import AccessCredentials, TOKEN_PATTERN, credentials_path
from .config import AppConfig, ConfigConflict, ConfigStore
from .drivers import hub75_pulse_error
from .geometry import panel_layout
from .network import NetworkMonitor
from .panel_apply import ApplyError, PanelApplyCoordinator
from .panel_options import panel_options
from .panel_profiles import MAX_PROFILES, PanelProfileStore, ProfileConflict, ProfileDelete, ProfileError, ProfileNotFound, ProfileWrite
from .render import render_test
from .runtime import MatrixRuntime

class WifiJoinRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    ssid: str = Field(max_length=32)
    password: str = Field(max_length=63, repr=False)
    hidden: bool = False


class NetworkModeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["wifi", "hotspot"]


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


class AccessLogin(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    credential: Annotated[str, Field(min_length=1, max_length=256)]


class AccessChange(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    token: Annotated[str | None, Field(pattern=TOKEN_PATTERN)] = None
    password: Annotated[str | None, Field(min_length=12, max_length=256)] = None


class ClockUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    unix_seconds: Annotated[int, Field(ge=946684800, lt=4102444800)] | None


class ConfigUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    config: AppConfig
    revision: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class PanelDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    config: dict


class PanelApplyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    revision: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class DiagnosticTarget(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    chain: Annotated[int, Field(ge=0, le=2)]
    index: Annotated[int, Field(ge=0, le=254)]


class ControlCommand(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    action: Literal["pause", "resume", "next", "show", "test", "stop_test"]
    scene_id: Annotated[str | None, Field(max_length=48)] = None
    pattern: Literal["grid", "red", "green", "blue", "white", "checkerboard", "rows", "columns", "sequence"] | None = None
    seconds: Annotated[float, Field(ge=1, le=30)] = 10
    panel: DiagnosticTarget | None = None

    @model_validator(mode="after")
    def diagnostic_arguments(self):
        if self.panel is not None and self.action != "test":
            raise ValueError("panel targeting is available only for a diagnostic test")
        if self.action == "test" and self.pattern == "sequence" and self.seconds < 8:
            raise ValueError("a diagnostic sequence needs at least 8 seconds")
        return self


def create_app(runtime: MatrixRuntime, store: ConfigStore, *, token: str | None,
               network_monitor: NetworkMonitor | None = None,
               panel_apply: PanelApplyCoordinator | None = None,
               panel_profiles: PanelProfileStore | None = None,
               default_web_password: bool = False) -> FastAPI:
    """The CLI permits missing auth only on an explicitly loopback listener."""
    configuration_lock = threading.RLock()
    access_lock = threading.RLock()
    access_path = credentials_path(store.path)
    access = AccessCredentials.load(access_path, token or "", default_password=default_web_password)
    next_password_attempt = 0.0
    bearer = HTTPBearer(auto_error=False)
    network = network_monitor if network_monitor is not None else NetworkMonitor()
    hardware_apply = panel_apply if panel_apply is not None else PanelApplyCoordinator(store)
    profiles = panel_profiles if panel_profiles is not None else PanelProfileStore.for_config(store.path)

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

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request: Request, exc: RequestValidationError):
        # Inputs such as 1e999 are valid JSON numbers but become infinity in
        # Python. Echoing them in FastAPI's default error document can itself
        # fail JSON serialization. The UI needs only the field and explanation;
        # omit submitted values and validation context from every error.
        detail = [{key: error[key] for key in ("type", "loc", "msg")}
                  for error in exc.errors()]
        return JSONResponse({"detail": detail}, status_code=422)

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

    def check_write_request(request: Request):
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            origin = request.headers.get("origin")
            expected_origin = f"{request.url.scheme}://{request.headers.get('host', '')}"
            if origin and origin != expected_origin:
                raise HTTPException(403, "Cross-origin changes are not allowed")
            if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
                raise HTTPException(415, "Use application/json")

    def authorize(request: Request, credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
        supplied = credentials.credentials if credentials is not None else ""
        if access.token and not access.authorizes(supplied):
            raise HTTPException(401, "Sign in to the dashboard", headers={"WWW-Authenticate": "Bearer"})
        check_write_request(request)
        return supplied

    @app.post("/api/access/login", dependencies=[Depends(check_write_request)])
    def access_login(change: AccessLogin):
        nonlocal next_password_attempt
        with access_lock:
            if access.matches_token(change.credential):
                return {"session": change.credential}
            if access.password_hash:
                now = time.monotonic()
                if now < next_password_attempt:
                    raise HTTPException(429, "Wait a moment before trying again")
                if access.matches_password(change.credential):
                    next_password_attempt = 0.0
                    return {"session": access.session()}
                next_password_attempt = now + 1.0
        raise HTTPException(401, "The web password or access token was not accepted")

    @app.patch("/api/access")
    def update_access(change: AccessChange, supplied: str = Depends(authorize)):
        nonlocal access
        with access_lock:
            if not access.authorizes(supplied):
                raise HTTPException(401, "Sign in before changing dashboard access")
            if change.token is None and change.password is None:
                raise HTTPException(422, "Enter a new access token or web password")
            updated = access.changed(change.token, change.password)
            try:
                updated.save(access_path)
            except OSError as exc:
                raise HTTPException(503, "Could not save dashboard access settings") from exc
            access = updated
            return {"session": updated.session() if updated.password_hash else updated.token}

    protected = [Depends(authorize)]

    @app.get("/api/health")
    def health():
        state = runtime.status()
        ok = state["output"]["healthy"]
        return JSONResponse({"ok": ok, "auth_required": bool(access.token), "version": __version__,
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

    @app.post("/api/clock", dependencies=protected)
    def update_clock(change: ClockUpdate):
        try:
            system_clock.set_clock(change.unix_seconds)
        except (OSError, subprocess.SubprocessError) as exc:
            raise HTTPException(503, "Could not change the Pi clock or its automatic sync setting.") from exc
        return {"automatic": change.unix_seconds is None}

    @app.get("/api/network", dependencies=protected)
    def network_status():
        # Read-only, bounded and cached. This process cannot provision Wi-Fi or
        # read the root-only hotspot password; display work remains independent.
        return network.status()

    @app.get("/api/network/join", dependencies=protected)
    def wifi_join_status():
        return {"available": wifi_join.available() and network.status()["hotspot"]["configured"],
                **wifi_join.status()}

    @app.post("/api/network/join", dependencies=protected, status_code=202)
    def wifi_join_request(request: WifiJoinRequest):
        if not network.status()["hotspot"]["configured"]:
            raise HTTPException(409, "Configure the managed hotspot before switching Wi-Fi.")
        try:
            wifi_join.queue(request.ssid, request.password, request.hidden)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except ApplyError as exc:
            raise HTTPException(409, str(exc)) from exc
        except OSError as exc:
            raise HTTPException(503, "The Wi-Fi switch could not be queued.") from exc
        return {"state": "queued"}

    @app.post("/api/network/mode", dependencies=protected, status_code=202)
    def switch_network_mode(request: NetworkModeRequest):
        if not network.status()["hotspot"]["configured"]:
            raise HTTPException(409, "Configure the managed hotspot before switching network mode.")
        try:
            wifi_join.queue_mode(request.mode)
        except ApplyError as exc:
            raise HTTPException(409, str(exc)) from exc
        except OSError as exc:
            raise HTTPException(503, "The network switch could not be queued.") from exc
        return {"state": "queued", "mode": request.mode}

    @app.get("/api/panels/options", dependencies=protected)
    def hardware_options():
        return {**panel_options(), "capabilities": hardware_apply.capabilities()}

    @app.get("/api/panels/state", dependencies=protected)
    def hardware_state():
        return {**runtime.hardware_state(), "apply": hardware_apply.status()}

    def profile_response(result):
        collection, revision = result
        return {**collection.model_dump(mode="json"), "revision": revision, "max_profiles": MAX_PROFILES}

    def profile_operation(operation, change=None):
        try:
            return profile_response(operation() if change is None else operation(change))
        except ProfileConflict as exc:
            raise HTTPException(409, {"message": str(exc), "revision": exc.actual_revision}) from exc
        except ProfileNotFound as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValidationError as exc:
            raise HTTPException(422, exc.errors(include_context=False, include_url=False, include_input=False)) from exc
        except ProfileError as exc:
            raise HTTPException(422 if change is not None else 503, str(exc)) from exc
        except (OSError, ValueError) as exc:
            raise HTTPException(503, "Panel profiles are unavailable; the display configuration is unchanged.") from exc

    @app.get("/api/panels/profiles", dependencies=protected)
    def get_panel_profiles():
        return profile_operation(profiles.snapshot)

    @app.post("/api/panels/profiles", dependencies=protected)
    def save_panel_profile(change: ProfileWrite):
        return profile_operation(profiles.save, change)

    @app.post("/api/panels/profiles/delete", dependencies=protected)
    def delete_panel_profile(change: ProfileDelete):
        return profile_operation(profiles.delete, change)

    def validate_draft(draft: PanelDraft):
        try:
            # Preview never opens GPIO or persists settings. All validation
            # except physical wiring confirmation remains mandatory here.
            config = AppConfig.model_validate(draft.config, context={"preview": True})
        except ValidationError as exc:
            raise HTTPException(422, exc.errors(include_context=False, include_url=False, include_input=False)) from exc
        return config, panel_layout(config.panels)

    @app.post("/api/panels/validate", dependencies=protected)
    def hardware_validate(draft: PanelDraft):
        config, layout = validate_draft(draft)
        active = runtime.hardware_state()
        proposed = {"panels": config.panels.model_dump(mode="json"),
                    "sensor_connection": {key: getattr(config.sensor, key)
                                          for key in active["active"]["sensor_connection"]}}
        return {"config": config.model_dump(mode="json"), "layout": layout,
                "warnings": layout["warnings"],
                "apply_blocker": hub75_pulse_error(config.panels) if hardware_apply.capabilities()["apply_available"] else None,
                "confirmation_required": config.panels.backend == "hub75" and not config.panels.confirmed,
                "restart_required": proposed != active["active"], "active_layout": active["layout"]}

    @app.post("/api/panels/preview", dependencies=protected)
    def hardware_preview(draft: PanelDraft):
        config, layout = validate_draft(draft)
        preview = render_test((layout["width"], layout["height"]), "grid",
                              config.panels.cols, config.panels.rows, layout=layout)
        buffer = io.BytesIO()
        preview.save(buffer, format="PNG")
        return Response(buffer.getvalue(), media_type="image/png")

    @app.post("/api/panels/apply", dependencies=protected, status_code=202)
    def hardware_restart(request: PanelApplyRequest):
        # The same lock covers normal saves and request publication; an
        # accepted revision cannot race a save already in this API process.
        with configuration_lock:
            try:
                return hardware_apply.queue(request.revision)
            except ApplyError as exc:
                raise HTTPException(409, str(exc)) from exc
            except (ValueError, ValidationError) as exc:
                raise HTTPException(422, "Saved settings are invalid; reload before applying") from exc
            except OSError as exc:
                raise HTTPException(503, "Could not queue hardware apply; saved settings remain on disk") from exc

    @app.get("/api/diagnostics", dependencies=protected)
    def diagnostics():
        state = runtime.status()
        safe_runtime = {key: state[key] for key in (
            "mode", "running", "power", "paused", "scene_kind", "scene_count",
            "brightness", "width", "height", "panel_cols", "panel_rows", "frame_id",
            "uptime_seconds", "local_time", "restart_required", "output", "diagnostic",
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
            "panels": {**runtime.hardware_state(), "apply": hardware_apply.status()},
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
            if hardware_apply.busy():
                raise HTTPException(409, "Hardware apply is in progress; wait for the controller to reconnect before saving")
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
                                   pattern=command.pattern, seconds=command.seconds,
                                   panel=command.panel.model_dump() if command.panel is not None else None)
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
