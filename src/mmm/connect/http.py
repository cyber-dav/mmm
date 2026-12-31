"""Requests to the platforms. The transport can be replaced to try it without internet."""

import csv
import datetime as dt
import io
import json
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

Answer = tuple[int, Mapping[str, str], bytes]
Transport = Callable[[str, str, Mapping[str, str], bytes | None], Answer]
TIMEOUT = 120
TRIES = 5


class ConnectError(ValueError):
    """A platform could not be used. The message is meant for the user, without secrets."""


class LoginError(ConnectError):
    """The permission is missing, was withdrawn or has expired."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect would carry the keys to another address."""

    def redirect_request(self, *_: Any, **__: Any) -> None:
        """Follow none."""


def internet(method: str, url: str, headers: Mapping[str, str], body: bytes | None) -> Answer:
    """Send a real request."""
    if not url.startswith("https://"):
        raise ConnectError("Solo se permiten conexiones cifradas")
    request = urllib.request.Request(url, data=body, headers=dict(headers), method=method)
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(request, timeout=TIMEOUT) as answer:
            return answer.status, dict(answer.headers), answer.read()
    except urllib.error.HTTPError as error:
        return error.code, dict(error.headers), error.read()


@dataclass(frozen=True)
class Web:
    """How to send requests, and how to wait."""

    transport: Transport = internet
    sleep: Callable[[float], None] = time.sleep
    now: Callable[[], float] = time.time

    def call(
        self,
        platform: str,
        method: str,
        url: str,
        headers: Mapping[str, str] | None = None,
        data: Any = None,
        form: Mapping[str, str] | None = None,
    ) -> tuple[int, Any]:
        """Send a request and read its JSON. Passing failures are tried again.

        Args:
            platform: Name for the messages.
            method: GET or POST.
            url: Address, without keys in it.
            headers: Headers, where the keys go.
            data: Body to send as JSON.
            form: Body to send as a form, instead of ``data``.

        Returns:
            Status and content. The caller decides what a refusal means.
        """
        send = {"Accept": "application/json", "User-Agent": "mmm-tool", **(headers or {})}
        body = None
        if form is not None:
            body = urlencode(form).encode()
            send["Content-Type"] = "application/x-www-form-urlencoded"
        elif data is not None:
            body = json.dumps(data).encode()
            send["Content-Type"] = "application/json"
        for attempt in range(TRIES):
            last = attempt == TRIES - 1
            try:
                status, _, content = self.transport(method, url, send, body)
            except OSError as error:
                if last:
                    raise ConnectError(
                        f"No se ha podido hablar con {platform}. Revisa internet y prueba de nuevo"
                    ) from error
            else:
                if status < 500 or last:
                    return status, _read(platform, status, content)
            self.sleep(2.0**attempt)
        raise AssertionError("unreachable")


def _read(platform: str, status: int, content: bytes) -> Any:
    try:
        return json.loads(content or b"{}")
    except ValueError as error:
        raise ConnectError(
            f"{platform} ha contestado algo que no se entiende (código {status})"
        ) from error


def windows(start: dt.date, end: dt.date, days: int) -> Iterator[tuple[dt.date, dt.date]]:
    """Consecutive ranges of at most ``days`` days, both ends included."""
    while start <= end:
        last = min(start + dt.timedelta(days=days - 1), end)
        yield start, last
        start = last + dt.timedelta(days=1)


def halves(start: dt.date, end: dt.date) -> list[tuple[dt.date, dt.date]]:
    """The same range in two parts."""
    middle = start + (end - start) // 2
    return [(start, middle), (middle + dt.timedelta(days=1), end)]


def to_csv(header: Sequence[str], rows: Iterable[Sequence[Any]]) -> bytes:
    """File like the ones that a person downloads."""
    text = io.StringIO()
    writer = csv.writer(text, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return text.getvalue().encode()
