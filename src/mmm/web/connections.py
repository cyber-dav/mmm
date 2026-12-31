"""Addresses of the application to connect the platforms of a client."""

import datetime as dt
import json
from collections.abc import Awaitable, Callable
from html import escape
from typing import Any

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.routing import Route

from mmm.connect.service import Connector
from mmm.web.forms import FormError

RETURN = "/connect/return"


def connection_routes(connector: Connector, address: str | None = None) -> list[Route]:
    """Routes to add to the application.

    Args:
        connector: Connections of the clients.
        address: Public address of the application, such as ``https://mmm.example.com``. By
            default, the one that the browser is using.
    """

    def back(request: Request) -> str:
        return (address or str(request.base_url)).rstrip("/") + RETURN

    def answer(call: Callable[..., Any]) -> Callable[[Request], Awaitable[Response]]:
        async def handler(request: Request) -> Response:
            raw = await request.body() if request.method != "GET" else b""
            body = json.loads(raw) if raw else {}
            if not isinstance(body, dict):
                raise FormError("Petición no válida")
            client = request.path_params["client"]
            service = request.path_params.get("service", "")
            result = await run_in_threadpool(call, request, client, service, body)
            return JSONResponse(result or await run_in_threadpool(connector.status, client))

        return handler

    def save(_: Request, client: str, service: str, body: dict[str, Any]) -> None:
        connector.save_keys(client, service, body)

    def login(request: Request, client: str, service: str, _: dict[str, Any]) -> dict[str, str]:
        return {"address": connector.login(client, service, back(request))}

    def accounts(_: Request, client: str, service: str, __: dict[str, Any]) -> dict[str, Any]:
        return {"accounts": connector.accounts(client, service)}

    def choose(_: Request, client: str, service: str, body: dict[str, Any]) -> None:
        start = body.get("start")
        try:
            day = dt.date.fromisoformat(start) if start else None
        except (TypeError, ValueError) as error:
            raise FormError("La fecha de inicio no es válida") from error
        flags = {name: body.get(name) for name in ("regions", "replace")}
        if any(value not in (None, True, False) for value in flags.values()):
            raise FormError("Petición no válida")
        account = body.get("account")
        connector.choose(client, service, None if account is None else str(account), day, **flags)

    def disconnect(_: Request, client: str, service: str, body: dict[str, Any]) -> None:
        connector.disconnect(client, service, body.get("forget") is True)

    def refresh(_: Request, client: str, __: str, ___: dict[str, Any]) -> None:
        connector.start(client)

    def show(_: Request, client: str, __: str, ___: dict[str, Any]) -> None:
        """Only the state."""

    async def returned(request: Request) -> Response:
        """Where the platform sends the browser after giving permission."""
        try:
            client, _ = await run_in_threadpool(connector.finish, dict(request.query_params))
        except ValueError as error:
            return HTMLResponse(
                "<!doctype html><html lang='es'><meta charset='utf-8'><title>Conexión</title>"
                f"<p>{escape(str(error))}</p><p><a href='/'>Volver a la aplicación</a></p>",
                400,
            )
        return RedirectResponse(f"/?conectado={client}", 303)

    base = "/api/clients/{client}/connections"
    one = base + "/{service}"
    return [
        Route(base, answer(show), methods=["GET"]),
        Route(base + "/refresh", answer(refresh), methods=["POST"]),
        Route(one + "/keys", answer(save), methods=["POST"]),
        Route(one + "/login", answer(login), methods=["POST"]),
        Route(one + "/accounts", answer(accounts), methods=["GET"]),
        Route(one, answer(choose), methods=["PUT"]),
        Route(one, answer(disconnect), methods=["DELETE"]),
        Route(RETURN, returned, methods=["GET"]),
    ]
