"""Access with a password, for when the application is on a server.

It wraps the application without changing it. Whatever is not allowed here is refused, so a
new address of the application is closed for readers until somebody decides otherwise.
"""

import hashlib
import json
import logging
import re
import secrets
import threading
import time
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from html import escape
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.types import ASGIApp

from mmm.web.users import User, UserStore

log = logging.getLogger("uvicorn.error")
# The browser only accepts this name over HTTPS and for this exact address.
COOKIE = "__Host-mmm"
IDLE, LONGEST = 12 * 3600, 7 * 24 * 3600
TRIES, TRIES_ADDRESS, WINDOW = 5, 30, 15 * 60
MAX_FORM = 4096
CLIENT = re.compile(r"/api/clients/([^/]+)(/.*)?")
# What a reader can look at, and the only question that changes nothing.
READ = re.compile(
    r"(?:|/runs/[^/]+/(?:report|budget|results|tables|period/[^/]+/[^/]+)"
    r"|/plans(?:/[^/]+/progress)?|/zones)"
)
ASK = re.compile(r"/runs/[^/]+/what-if")


@dataclass
class Session:
    """Somebody who has logged in."""

    name: str
    mark: str
    started: float
    seen: float


class Door:
    """Sessions and failed tries. Both are lost when the server restarts."""

    def __init__(self, users: UserStore, now: Callable[[], float] = time.time) -> None:
        """Let in the people of ``users``."""
        self.users = users
        self.now = now
        self._sessions: dict[str, Session] = {}
        self._failed: dict[str, list[float]] = defaultdict(list)
        self._lock = threading.Lock()

    def enter(self, name: str, password: str, address: str) -> str | None:
        """Key of a new session, or nothing. Raises an error after too many failures."""
        name = name.strip().lower()[:80]
        now = self.now()
        limits = {f"{address} {name}": TRIES, address: TRIES_ADDRESS}
        with self._lock:
            for key in [k for k, times in self._failed.items() if times[-1] < now - WINDOW]:
                del self._failed[key]
            for key, most in limits.items():
                recent = [t for t in self._failed.get(key, []) if t > now - WINDOW]
                if len(recent) >= most:
                    raise ValueError("Demasiados intentos. Espera 15 minutos")
            # Counted before checking, so that many tries at once do not get through.
            for key in limits:
                self._failed[key].append(now)
        user = self.users.check(name, password)
        if user is None:
            return None
        key = secrets.token_urlsafe(32)
        with self._lock:
            for limit in limits:
                if self._failed.get(limit):
                    self._failed[limit].pop()
                    if not self._failed[limit]:
                        del self._failed[limit]
            self._sessions = {k: s for k, s in self._sessions.items() if not self._over(s, now)}
            self._sessions[_hidden(key)] = Session(name, user.digest, now, now)
        return key

    @staticmethod
    def _over(session: Session, now: float) -> bool:
        return now - session.seen > IDLE or now - session.started > LONGEST

    def who(self, key: str | None) -> tuple[str, User] | None:
        """Person behind a session, if it is still good."""
        if not key:
            return None
        now = self.now()
        with self._lock:
            session = self._sessions.get(_hidden(key))
            if session is None or self._over(session, now):
                return None
            user = self.users.load().get(session.name)
            # Removed, or with another password since then.
            if user is None or user.digest != session.mark:
                return None
            session.seen = now
        return session.name, user

    def leave(self, key: str | None) -> None:
        """Close a session."""
        with self._lock:
            self._sessions.pop(_hidden(key or ""), None)


def _hidden(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def allowed(user: User, method: str, path: str) -> bool:
    """Whether a person can do something. Editors can do everything."""
    if user.role == "editor" or not path.startswith(("/api/", "/connect/")):
        return True
    reading = method in ("GET", "HEAD")
    if path == "/api/clients":
        return reading
    found = CLIENT.fullmatch(path)
    if not found or (user.clients is not None and found[1] not in user.clients):
        return False
    rest = found[2] or ""
    return bool(READ.fullmatch(rest) if reading else method == "POST" and ASK.fullmatch(rest))


class PasswordOnly(BaseHTTPMiddleware):
    """Asks for a password before anything else."""

    def __init__(self, app: ASGIApp, door: Door) -> None:
        """Protect ``app``."""
        super().__init__(app)
        self.door = door

    async def dispatch(self, request: Request, call_next: Any) -> Response:
        """Let through only who has logged in, and only to what they can see."""
        response = await self._answer(request, call_next)
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    async def _answer(self, request: Request, call_next: Any) -> Response:
        # The same text that the application uses to choose what to do.
        path, method = str(request.scope["path"]), request.method
        key = request.cookies.get(COOKIE)
        if path == "/healthz":
            return Response("ok")
        if method == "POST" and path in ("/entrar", "/salir", "/clave"):
            if not _own_page(request):
                return _page("Petición no permitida", 403)
            if path == "/entrar":
                return await self._enter(request)
        if path == "/entrar":
            return _page()
        # Reading the file is quick, but it must not stop the others.
        found = await run_in_threadpool(self.door.who, key)
        if found is None:
            if path.startswith("/api/"):
                return JSONResponse({"error": "La sesión ha caducado. Vuelve a entrar"}, 401)
            return RedirectResponse("/entrar", 303)
        name, user = found
        if path == "/salir" and method == "POST":
            self.door.leave(key)
            return _without_cookie(RedirectResponse("/entrar", 303))
        if path == "/clave":
            return await self._password(request, name)
        if path == "/api/me":
            return JSONResponse({"name": name, "role": user.role, "clients": user.clients})
        if not allowed(user, method, path):
            return JSONResponse({"error": "Tu usuario no puede hacer esto"}, 403)
        response: Response = await call_next(request)
        if path == "/api/clients" and user.clients is not None and response.status_code == 200:
            return await _only(response, user.clients)
        return response

    async def _enter(self, request: Request) -> Response:
        fields = await _fields(request)
        address = request.client.host if request.client else ""
        try:
            key = await run_in_threadpool(
                self.door.enter, fields.get("usuario", ""), fields.get("clave", ""), address
            )
        except ValueError as error:
            return _page(str(error), 429)
        who = fields.get("usuario", "")[:80]
        if key is None:
            log.warning("No entra %r desde %s", who, address)
            return _page("El usuario o la contraseña no son correctos", 401)
        log.info("Entra %r desde %s", who, address)
        response = RedirectResponse("/", 303)
        response.set_cookie(
            COOKIE, key, max_age=LONGEST, path="/", secure=True, httponly=True, samesite="lax"
        )
        return response

    async def _password(self, request: Request, name: str) -> Response:
        """Change one's own password."""
        if request.method != "POST":
            return _page(form=_CHANGE)
        fields = await _fields(request)
        address = request.client.host if request.client else ""
        try:
            key = await run_in_threadpool(self.door.enter, name, fields.get("clave", ""), address)
            if key is None:
                return _page("La contraseña actual no es correcta", 401, _CHANGE)
            await run_in_threadpool(self.door.users.change_password, name, fields.get("nueva", ""))
        except ValueError as error:
            return _page(str(error), 400, _CHANGE)
        return _without_cookie(_page("Contraseña cambiada. Entra con la nueva"))


def _own_page(request: Request) -> bool:
    """Whether a form was sent from this application and not from another site."""
    origin = request.headers.get("origin")
    return origin is not None and urlparse(origin).netloc == request.headers.get("host")


async def _fields(request: Request) -> dict[str, str]:
    if int(request.headers.get("content-length") or MAX_FORM + 1) > MAX_FORM:
        return {}
    async with request.form(max_files=0) as form:
        return {name: value for name, value in form.items() if isinstance(value, str)}


async def _only(response: Any, clients: Sequence[str]) -> Response:
    """List of clients without those that the person cannot see."""
    body = b"".join([part async for part in response.body_iterator])
    return JSONResponse([item for item in json.loads(body) if item["client"] in clients])


def _without_cookie(response: Response) -> Response:
    response.delete_cookie(COOKIE, path="/", secure=True, httponly=True, samesite="lax")
    return response


_ENTER = """<form method="post" action="/entrar">
<label>Usuario<input name="usuario" autocomplete="username" required autofocus></label>
<label>Contraseña<input name="clave" type="password" autocomplete="current-password"
 required></label>
<button>Entrar</button></form>"""
_CHANGE = """<form method="post" action="/clave">
<label>Contraseña actual<input name="clave" type="password" autocomplete="current-password"
 required autofocus></label>
<label>Contraseña nueva, de 12 caracteres o más<input name="nueva" type="password" minlength="12"
 autocomplete="new-password" required></label>
<button>Cambiar contraseña</button></form>"""
_LOOK = """body{margin:0;min-height:100vh;display:grid;place-items:center;background:#0d0f14;
color:#e8eaf0;font:16px/1.5 system-ui,sans-serif}main{width:min(22rem,calc(100% - 2rem))}
h1{font-size:1.4rem;font-weight:600}label{display:block;margin:1rem 0}input{display:block;
box-sizing:border-box;width:100%;margin-top:.35rem;padding:.7rem;border:1px solid #6b7280;
border-radius:.5rem;background:#171a21;color:inherit;font:inherit}button{width:100%;padding:.75rem;
border:0;border-radius:.5rem;background:#1f6fd0;color:#fff;font:inherit;font-weight:600;
cursor:pointer}p{padding:.7rem;border-radius:.5rem;background:#232733}"""


def _page(message: str = "", status: int = 200, form: str = _ENTER) -> HTMLResponse:
    said = f'<p role="alert">{escape(message)}</p>' if message else ""
    return HTMLResponse(
        '<!doctype html><html lang="es"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width"><title>Marketing Mix</title>'
        f"<style>{_LOOK}</style></head><body><main><h1>Marketing Mix</h1>{said}{form}"
        "</main></body></html>",
        status,
    )


def create_online_app(root: Path, domain: str, door: Door | None = None) -> Starlette:
    """Application for a server, which answers only under its own name and with a password.

    Args:
        root: Folder with the data.
        domain: Name of the server, such as ``mmm.example.com``.
        door: Sessions. By default, those of the people of ``root``.
    """
    from mmm.web.app import create_app

    if not re.fullmatch(r"(?=.{4,253}$)([a-z0-9-]+\.)+[a-z]{2,}", domain):
        raise ValueError("Escribe solo el nombre del servidor, por ejemplo mmm.miagencia.com")
    door = door or Door(UserStore(root))
    if not door.users.load():
        raise ValueError("Crea antes un usuario con «mmm users add»")
    return create_app(root, [domain], [Middleware(PasswordOnly, door=door)])
