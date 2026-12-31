"""Connections of each client: permission, account, and refreshing the data.

What is downloaded is kept as if the user had uploaded it, so the rest of the tool does not
know where a file came from. Files uploaded by hand are only replaced if the user says so.
"""

import datetime as dt
import threading
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Literal, get_args

from pydantic import Field

from mmm.config import ExtraKind, StrictModel
from mmm.connect import google_ads, meta_ads, shopify
from mmm.connect.http import ConnectError, LoginError, Web
from mmm.connect.secrets import AGENCY, SecretStore
from mmm.ingest.schema import DataError
from mmm.web.forms import ClientForm, FormError, Platform, SourceForm, suggest_rules, tidy
from mmm.web.workspace import Workspace

Service = Literal["shopify", "google_ads", "meta_ads"]
NAMES: dict[Service, str] = {
    "shopify": shopify.NAME, "google_ads": google_ads.NAME, "meta_ads": meta_ads.NAME,
}  # fmt: skip
REPORTS: dict[str, str] = {
    "sales": "ventas",
    "customers": "clientes nuevos",
    "profit": "coste y beneficio",
    "regions": "ventas por zona",
    "sales_channels": "ventas por canal de venta",
}
YEARS = 3
PENDING = "pendiente"
MINUTES = 15
_renewing = threading.Lock()


class Connection(StrictModel):
    """What is connected for a client. It has no keys."""

    account: dict[str, str] = Field(default_factory=dict)
    start: dt.date
    # Regions make the download much longer, and only the tests by region need them.
    regions: bool = False
    # Whether to replace files that the user uploaded by hand.
    replace: bool = False
    # Last file of each kind that came from here.
    files: dict[str, str] = Field(default_factory=dict)
    last: dt.datetime | None = None
    ok: bool | None = None
    messages: list[str] = Field(default_factory=list)


class Connections(StrictModel):
    """Connections of one client."""

    services: dict[Service, Connection] = Field(default_factory=dict)


class Connector:
    """Everything that the page or the command line need to connect and refresh."""

    def __init__(
        self,
        space: Workspace,
        web: Web | None = None,
        today: Callable[[], dt.date] = dt.date.today,
    ) -> None:
        """Work on the clients of ``space``."""
        self.space = space
        self.web = web or Web()
        self.today = today
        # Inside the folder of the clients' settings, which is never versioned.
        self.folder = space.configs / "_conexiones"
        self.keys = SecretStore(self.folder / "claves")
        self._busy: set[str] = set()
        self._lock = threading.Lock()

    # What is connected

    def _path(self, client: str) -> Path:
        return self.folder / f"{client}.json"

    def load(self, client: str) -> Connections:
        """Connections of a client that exists."""
        self.space.load(client)
        path = self._path(client)
        if not path.is_file():
            return Connections()
        return Connections.model_validate_json(path.read_text(encoding="utf-8"))

    def _save(self, client: str, connections: Connections) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self._path(client)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(connections.model_dump_json(indent=2), encoding="utf-8")
        temporary.replace(path)

    def status(self, client: str) -> dict[str, Any]:
        """State of each platform, without any key."""
        connections = self.load(client)
        out: dict[str, Any] = {"running": client in self._busy, "services": {}}
        for service, name in NAMES.items():
            has_keys, allowed = False, False
            problem = None
            try:
                keys = self.keys.load(_owner(service, client), service)
                has_keys = bool(keys)
                allowed = bool(keys.get("access_token") or keys.get("refresh_token"))
                allowed = allowed or bool(keys.get("token"))
            except LoginError as error:
                problem = str(error)
            found = connections.services.get(service)
            out["services"][service] = {
                "name": name,
                "has_keys": has_keys,
                "allowed": allowed,
                "problem": problem,
                "connected": found is not None and allowed,
                **(found.model_dump(mode="json", exclude={"files"}) if found else {}),
            }
        return out

    # Permission

    def save_keys(self, client: str, service: str, body: Mapping[str, Any]) -> None:
        """Keep the keys that the user has copied from the platform."""
        self.space.load(client)
        service = _service(service)
        if service == "meta_ads":
            keys: dict[str, Any] = {"token": _text(body, "token")}
            meta_ads.accounts(self.web, keys)  # so that a wrong key is known now
        else:
            keys = {
                "client_id": _text(body, "client_id"),
                "client_secret": _text(body, "client_secret"),
            }
        if service == "shopify":
            keys |= {
                "shop": shopify.shop_address(_text(body, "shop")),
                "own": bool(body.get("own")),
            }
            if keys["own"]:
                keys = shopify.fresh(self.web, keys)
        self.keys.save(_owner(service, client), service, keys)
        if service == "shopify" and keys["own"]:
            self.choose(client, service)

    def login(self, client: str, service: str, redirect: str) -> str:
        """Page of the platform where the user gives permission.

        Args:
            client: Client that is being connected.
            service: ``shopify`` or ``google_ads``.
            redirect: Address of this application that the platform returns to.
        """
        self.space.load(client)
        service = _service(service)
        keys = self.keys.load(_owner(service, client), service)
        if service == "meta_ads" or not keys:
            raise FormError("Guarda antes las claves de la plataforma")
        ask = shopify.login_address if service == "shopify" else google_ads.login_address
        address, remember = ask(keys, redirect)
        now = self.web.now()
        with _renewing:
            waiting = self._waiting()
            waiting[remember["state"]] = {
                **remember, "client": client, "service": service, "redirect": redirect,
                "until": now + 60 * MINUTES,
            }  # fmt: skip
            self.keys.save(AGENCY, PENDING, waiting)
        return address

    def _waiting(self) -> dict[str, Any]:
        """Permissions asked for and not answered yet."""
        now = self.web.now()
        waiting = self.keys.load(AGENCY, PENDING)
        return {state: item for state, item in waiting.items() if item["until"] > now}

    def finish(self, answer: Mapping[str, str]) -> tuple[str, Service]:
        """Complete the permission with what the platform sent back. Each answer works once."""
        with _renewing:
            waiting = self._waiting()
            pending = waiting.pop(answer.get("state", ""), None)
            if pending is None:
                raise LoginError("Este permiso ha caducado o ya se usó. Empieza otra vez")
            self.keys.save(AGENCY, PENDING, waiting)
        client, service = str(pending["client"]), _service(pending["service"])
        owner = _owner(service, client)
        keys = self.keys.load(owner, service)
        if service == "shopify":
            shopify.check_return(keys, answer)
        if answer.get("error") or not answer.get("code"):
            raise LoginError(f"No has dado permiso en {NAMES[service]}")
        if service == "shopify":
            keys = shopify.exchange(self.web, keys, answer["code"])
        else:
            keys = google_ads.exchange(self.web, keys, answer["code"], pending)
        self.keys.save(owner, service, keys)
        if service == "shopify":
            self.choose(client, service)
        return client, service

    def _fresh(self, client: str, service: Service) -> dict[str, Any]:
        """Keys ready to use. Shopify changes them each time, so they are saved at once."""
        with _renewing:
            owner = _owner(service, client)
            keys = self.keys.load(owner, service)
            if not keys:
                raise LoginError(f"{NAMES[service]} no está conectado")
            if service == "meta_ads":
                return keys
            renew = shopify.fresh if service == "shopify" else google_ads.fresh
            new = renew(self.web, keys)
            if new != keys:
                self.keys.save(owner, service, new)
            return new

    def accounts(self, client: str, service: str) -> list[dict[str, str]]:
        """Advertising accounts to choose from."""
        self.space.load(client)
        service = _service(service)
        if service == "shopify":
            raise FormError("Shopify tiene una sola tienda")
        read = google_ads.accounts if service == "google_ads" else meta_ads.accounts
        return read(self.web, self._fresh(client, service))

    def choose(
        self,
        client: str,
        service: str,
        account: str | None = None,
        start: dt.date | None = None,
        regions: bool | None = None,
        replace: bool | None = None,
    ) -> None:
        """Decide which account feeds the client and since when. What is not given stays."""
        service = _service(service)
        connections = self.load(client)
        before = connections.services.get(service)
        found = before or Connection(start=_years_before(self.today(), YEARS))
        if service == "shopify":
            shop = str(self.keys.load(client, service).get("shop", ""))
            found.account = {"id": shop, "name": shop}
        elif account is not None:
            options = {item["id"]: item for item in self.accounts(client, service)}
            if account not in options:
                raise FormError("Esa cuenta no está entre las que puedes leer")
            found.account = options[account]
        if not found.account:
            raise FormError("Elige una cuenta")
        if start is not None:
            if start >= self.today():
                raise FormError("La fecha de inicio debe ser anterior a hoy")
            found.start = start
        found.regions = found.regions if regions is None else regions
        found.replace = found.replace if replace is None else replace
        connections.services[service] = found
        self._save(client, connections)

    def disconnect(self, client: str, service: str, forget: bool = False) -> None:
        """Stop refreshing. The files already downloaded stay.

        Args:
            client: Client to disconnect.
            service: Platform.
            forget: Whether to delete the keys too. Those of Google and Meta serve all clients.
        """
        service = _service(service)
        connections = self.load(client)
        connections.services.pop(service, None)
        self._save(client, connections)
        if forget or service == "shopify":
            self.keys.delete(_owner(service, client), service)

    # Data

    def start(self, client: str) -> None:
        """Refresh without making the user wait. See ``status``."""
        if not self.load(client).services:
            raise FormError("No hay ninguna plataforma conectada")
        self._claim(client)
        threading.Thread(target=self._refresh, args=(client,), daemon=True).start()

    def refresh(self, client: str) -> dict[str, Any]:
        """Download everything again, since platforms correct past days, and tell how it went."""
        self._claim(client)
        self._refresh(client)
        return self.status(client)

    def _claim(self, client: str) -> None:
        with self._lock:
            if client in self._busy:
                raise FormError("Ya se están actualizando los datos de este cliente")
            self._busy.add(client)

    def _refresh(self, client: str) -> None:
        try:
            for service in self.load(client).services:
                messages: list[str] = []
                files: dict[str, str] = {}
                try:
                    ok = self._refresh_one(client, service, messages, files)
                except (ConnectError, FormError, DataError) as error:
                    ok = False
                    messages.append(str(error))
                except Exception:  # the page must not wait for ever, and keys must not leak
                    ok = False
                    messages.append(f"Error inesperado al leer {NAMES[service]}")
                # The user may have changed something in the meantime.
                connections = self.load(client)
                if found := connections.services.get(service):
                    found.files |= files
                    found.last, found.ok = dt.datetime.now(dt.UTC), ok
                    found.messages = messages
                    self._save(client, connections)
        finally:
            self._busy.discard(client)

    def _refresh_one(
        self, client: str, service: Service, messages: list[str], files: dict[str, str]
    ) -> bool:
        found = self.load(client).services[service]
        end = self.today() - dt.timedelta(days=1)
        start = found.start
        if service == "meta_ads" and start < (first := meta_ads.earliest(self.today())):
            start = first
            messages.append(f"Meta solo guarda datos desde el {first:%d/%m/%Y}")
        kinds = list(REPORTS) if service == "shopify" else ["spend", "regions"]
        if not found.regions:
            kinds.remove("regions")
        ok = True
        for kind in kinds:
            label = REPORTS.get(kind, "gasto") if service == "shopify" else (
                "gasto por zona" if kind == "regions" else "gasto"
            )  # fmt: skip
            try:
                # Long downloads can outlive a key, so it is looked at before each one.
                keys = self._fresh(client, service)
                content = self._download(service, keys, found, kind, start, end, messages)
                if content is None:
                    messages.append(f"No hay datos de {label} en {NAMES[service]}")
                    ok = ok and kind not in ("sales", "spend")
                    continue
                name = f"{NAMES[service]}, {label}, hasta el {end:%d-%m-%Y}.csv"
                kept = self._keep(client, service, kind, name, content, found)
            except LoginError:
                raise
            except (ConnectError, FormError, DataError) as error:
                ok = False
                messages.append(f"No se han actualizado los datos de {label}: {error}")
                continue
            if kept is None:
                messages.append(
                    f"Los datos de {label} que subiste a mano se han quedado como estaban"
                )
            else:
                files[kind] = kept
        return ok

    def _download(
        self,
        service: Service,
        keys: dict[str, Any],
        found: Connection,
        kind: str,
        start: dt.date,
        end: dt.date,
        messages: list[str],
    ) -> bytes | None:
        if service == "shopify":
            return shopify.download(self.web, keys, kind, start, end)
        by_region = kind == "regions"
        if service == "google_ads":
            return google_ads.download(self.web, keys, found.account, start, end, by_region)
        return meta_ads.download(self.web, keys, found.account, start, end, by_region, messages)

    def _keep(
        self,
        client: str,
        service: Service,
        kind: str,
        name: str,
        content: bytes,
        found: Connection,
    ) -> str | None:
        """Put a download in the place of the previous one, and return the name of its file.

        Returns nothing if there is a file uploaded by hand that must stay.
        """
        form = self.space.load(client)
        current = _current(form, service, kind)
        if current and current != found.files.get(kind) and not found.replace:
            return None
        if current and (self.space.raw / client / current).read_bytes() == content:
            return current
        if service == "shopify" and kind == "sales":
            sales = self.space.add_sales(client, name, content)
            if form.sales and current == found.files.get(kind):
                roles = {role.column: role for role in form.sales.columns}
                sales.columns = [roles.get(role.column, role) for role in sales.columns]
            sales.decimal = "."
            form.sales = sales
            file = sales.file
        elif service == "shopify":
            extra_kind: ExtraKind = kind  # type: ignore[assignment]
            extra = self.space.add_extra(client, extra_kind, name, content)
            extra.decimal = "."
            form.extras[extra_kind] = extra
            file = extra.file
        elif kind == "regions":
            part = self.space.add_region_report(form, service, name, content)
            form.sources[service].regions = [part]
            file = part.file
        else:
            form.sources[service] = self._source(form, service, name, content)
            file = form.sources[service].file
        tidy(form)
        self.space.save(form)
        return file

    def _source(self, form: ClientForm, service: Platform, name: str, content: bytes) -> SourceForm:
        new = self.space.add_source(form.client, service, name, content)
        new.decimal = "."
        if before := form.sources.get(service):
            fields = {"file", "original", "account_currency", "campaigns", "more", "decimal"}
            new = before.model_copy(
                update={**{field: getattr(new, field) for field in fields}, "date_format": None}
            )
        if service == "google_ads" and not new.rules:
            new.rules = suggest_rules(new.campaigns)
        return new


def _current(form: ClientForm, service: Service, kind: str) -> str | None:
    """File that is being used now for something."""
    if service == "shopify":
        item = form.sales if kind == "sales" else form.extras.get(kind)  # type: ignore[call-overload]
        return item.file if item else None
    source = form.sources.get(service)
    if source is None:
        return None
    if kind == "regions":
        return source.regions[0].file if source.regions else None
    return source.file


def _owner(service: str, client: str) -> str:
    """A shop has its own keys. One permission of Google or Meta reads many accounts."""
    return client if service == "shopify" else AGENCY


def _service(name: str) -> Service:
    if name not in get_args(Service):
        raise FormError("Plataforma desconocida")
    return name  # type: ignore[return-value]


def _text(body: Mapping[str, Any], name: str) -> str:
    value = str(body.get(name) or "").strip()
    if not value or not value.isascii() or any(c.isspace() for c in value):
        raise FormError("Falta una clave o no está bien copiada")
    return value


def _years_before(day: dt.date, years: int) -> dt.date:
    return dt.date(day.year - years, day.month, 1)
