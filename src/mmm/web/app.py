"""Local web application. It only answers to this computer."""

import datetime as dt
import json
import threading
from collections.abc import Awaitable, Callable, Sequence
from functools import lru_cache
from pathlib import Path
from typing import Any

import pandas as pd
from pydantic import ValidationError
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from mmm.connect.service import Connector
from mmm.ingest.build import Dataset
from mmm.ingest.extras import KINDS
from mmm.ingest.schema import DATE, SALES, SPEND, media_column
from mmm.reporting.charts import fit_lines, slots
from mmm.reporting.formats import channel_name, compact, money, percent
from mmm.web.calendars import Calendars
from mmm.web.connections import connection_routes
from mmm.web.forms import (
    REPORTS,
    ClientForm,
    FormError,
    PartForm,
    Plan,
    channels_of,
    events,
    extra_roles,
    suggest_rules,
    takes_file,
    tidy,
    uploaded_files,
)
from mmm.web.jobs import CANCEL, read_job, start_job
from mmm.web.workspace import Workspace, fingerprint, readable
from mmm.web.zone_tests import ZoneTests

STATIC = Path(__file__).with_name("static")
MAX_UPLOAD = 50 * 1024 * 1024
HOSTS = ["localhost", "127.0.0.1"]
# A page from another site cannot send this header without permission.
HEADER = "x-mmm"
Handler = Callable[[Request], Awaitable[Response]]


@lru_cache(maxsize=2)
def _model(folder: str) -> Any:
    from mmm.runs import Run

    return Run(Path(folder)).model()


class OwnPageOnly(BaseHTTPMiddleware):
    """Rejects changes that do not come from the application's own page."""

    async def dispatch(self, request: Request, call_next: Any) -> Response:
        """Check the header and forbid caching."""
        if request.method not in ("GET", "HEAD") and HEADER not in request.headers:
            return JSONResponse({"error": "Petición no permitida"}, 403)
        response: Response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response


class Api:
    """Answers of the application."""

    def __init__(self, root: Path) -> None:
        """Work on the data of a folder."""
        self.space = Workspace(root)
        self.starting = threading.Lock()
        self.zones = ZoneTests(self.space)
        self.calendars = Calendars(self.space)

    def routes(self) -> list[Route]:
        """Addresses of the application."""
        client = "/api/clients/{client}"
        table: list[tuple[str, str, Callable[..., Any]]] = [
            ("GET", "/api/me", dict),  # the version with users answers this by itself
            ("GET", "/api/clients", self.clients),
            ("POST", "/api/clients", self.create),
            ("POST", "/api/demo", self.demo),
            ("GET", client, self.show),
            ("PUT", client, self.update),
            ("POST", client + "/check", self.check),
            ("POST", client + "/job", self.start),
            ("DELETE", client + "/job", self.cancel),
            ("GET", client + "/runs/{run}/results", self.results),
            ("GET", client + "/runs/{run}/period/{start}/{end}", self.period),
            ("GET", client + "/plans", self.plans),
            ("POST", client + "/plans", self.keep_plan),
            ("PUT", client + "/plans/{plan}", self.start_plan),
            ("DELETE", client + "/plans/{plan}", self.drop_plan),
            ("GET", client + "/plans/{plan}/progress", self.progress),
            ("GET", client + "/runs/{run}/budget", self.budget_options),
            ("POST", client + "/runs/{run}/budget", self.budget),
            ("POST", client + "/runs/{run}/what-if", self.what_if),
            *self.zones.routes(),
            *self.calendars.routes(),
        ]
        plain = [Route(path, self._json(call), methods=[method]) for method, path, call in table]
        return [
            *plain,
            Route(client + "/files/{kind}", self.upload, methods=["POST"]),
            Route(client + "/runs/{run}/report", self.report, methods=["GET"]),
            Route(client + "/runs/{run}/tables", self.tables, methods=["GET"]),
        ]

    @staticmethod
    def _json(call: Callable[..., Any]) -> Handler:
        """Run a function outside the event loop with the parameters and the body."""

        async def handler(request: Request) -> Response:
            arguments = dict(request.path_params)
            if request.method in ("POST", "PUT") and (body := await request.body()):
                arguments["body"] = json.loads(body)
            return JSONResponse(await run_in_threadpool(call, **arguments))

        return handler

    # Clients and data

    def clients(self) -> list[dict[str, Any]]:
        """List of clients with their state."""
        return [
            {
                "client": form.client,
                "name": form.name,
                "color": form.color,
                "checked": form.checked == fingerprint(form),
                "job": read_job(self.space.runs / form.client),
                "runs": (runs := self._runs(form.client)),
                "summary": self._summary(form.client, runs),
            }
            for form in self.space.clients()
        ]

    def create(self, body: dict[str, Any]) -> dict[str, Any]:
        """New client."""
        form = self.space.create(
            str(body.get("name", "")),
            str(body.get("country")),
            str(body.get("currency")),
            body.get("channels"),
        )
        return self.show(form.client)

    def demo(self) -> dict[str, Any]:
        """Invented shop."""
        return self.show(self.space.create_demo().client)

    def show(self, client: str) -> dict[str, Any]:
        """Everything the page needs about a client."""
        form = self.space.load(client)
        return {
            "form": form.model_dump(mode="json", exclude={"checked", "logo"}),
            "suggested": self._suggested(form),
            "measured": {name: channel_name(name) for name in channels_of(form)},
            "extra_kinds": {kind: extra_roles(kind) for kind in KINDS},
            "has_logo": form.logo is not None,
            "checked": form.checked == fingerprint(form),
            "job": read_job(self.space.runs / client),
            "runs": self._runs(client),
        }

    @staticmethod
    def _suggested(form: ClientForm) -> list[dict[str, Any]]:
        source = form.sources.get("google_ads")
        rules = suggest_rules(source.campaigns) if source and not source.rules else []
        return [rule.model_dump() for rule in rules]

    def update(self, client: str, body: dict[str, Any]) -> dict[str, Any]:
        """Save what the user changed. Uploaded files cannot be renamed from the page."""
        current = self.space.load(client)
        form = ClientForm.model_validate(
            body | {"client": client, "checked": current.checked, "logo": current.logo}
        )
        if not uploaded_files(form) <= uploaded_files(current):
            raise FormError("Ese archivo no se ha subido desde la aplicación")
        self.space.save(form)
        return self.show(client)

    async def upload(self, request: Request) -> Response:
        """Receive a file."""
        client, kind = request.path_params["client"], request.path_params["kind"]
        if int(request.headers.get("content-length", 0)) > MAX_UPLOAD:
            raise FormError("El archivo pesa más de 50 MB")
        async with request.form(max_files=1) as fields:
            file = fields.get("file")
            if not isinstance(file, UploadFile):
                raise FormError("No ha llegado ningún archivo")
            content, name = await file.read(), file.filename or "archivo.csv"
        await run_in_threadpool(self._receive, client, kind, name, content)
        return JSONResponse(await run_in_threadpool(self.show, client))

    def _receive(self, client: str, kind: str, name: str, content: bytes) -> None:
        form = self.space.load(client)
        if kind == "sales":
            form.sales = self.space.add_sales(client, name, content)
        elif kind in REPORTS:
            source = self.space.add_source(client, kind, name, content)  # type: ignore[arg-type]
            if before := form.sources.get(kind):
                new = {"file", "original", "account_currency", "campaigns", "more"}
                source = before.model_copy(update=source.model_dump(include=new))
            else:
                source.rules = suggest_rules(source.campaigns) if kind == "google_ads" else []
            form.sources[kind] = source
        elif kind.startswith("spend-") and takes_file(form, kind[6:]):
            source = self.space.add_spend(client, kind[6:], name, content)
            if before := form.sources.get(kind[6:]):
                new = {"file", "original", "titles", "more"}
                if before.titles != source.titles:  # otherwise, what the user chose stays
                    new |= {"columns"}
                if source.account_currency:
                    new |= {"account_currency"}
                source = before.model_copy(update=source.model_dump(include=new))
            form.sources[kind[6:]] = source
        elif kind.startswith("more-") and takes_file(form, kind[5:]) and kind[5:] in form.sources:
            source = form.sources[kind[5:]]
            part = self.space.add_spend(client, kind[5:], name, content)
            if not set(source.columns.values()) <= set(part.titles):
                raise FormError("Este archivo no tiene los mismos títulos que el primero")
            if part.account_currency not in (None, source.account_currency or form.currency):
                raise FormError("Este archivo está en otra moneda que el primero")
            source.more.append(PartForm(file=part.file, original=part.original))
        elif kind.startswith("more-") and kind[5:] in form.sources:
            source = form.sources[kind[5:]]
            part = self.space.add_source(client, kind[5:], name, content)  # type: ignore[arg-type]
            if part.account_currency not in (None, source.account_currency):
                raise FormError("Este archivo está en otra moneda que el primero")
            source.more.append(PartForm(file=part.file, original=part.original))
            source.campaigns = sorted({*source.campaigns, *part.campaigns})
            if kind[5:] == "google_ads" and not source.rules:
                source.rules = suggest_rules(source.campaigns)
        elif kind.startswith("extra-") and kind[6:] in KINDS:
            form.extras[kind[6:]] = self.space.add_extra(client, kind[6:], name, content)  # type: ignore[arg-type, index]
        elif kind.startswith("part-") and kind[5:] in form.extras:
            extra = self.space.add_extra(client, kind[5:], name, content)  # type: ignore[arg-type]
            piece = PartForm(file=extra.file, original=extra.original)
            form.extras[kind[5:]].more.append(piece)  # type: ignore[index]
        elif kind.startswith("regions-") and kind[8:] in REPORTS:
            piece = self.space.add_region_report(form, kind[8:], name, content)  # type: ignore[arg-type]
            form.sources[kind[8:]].regions.append(piece)
        elif kind == "logo":
            form.logo = self.space.add_logo(client, name, content)
        elif kind.startswith("rate-") and kind[5:] in form.sources:
            source = form.sources[kind[5:]]
            source.exchange_rate_file = self.space.store(client, "cambio", content)
            source.exchange_rate_original = name
        else:
            raise FormError("Tipo de archivo desconocido")
        if (
            kind.removeprefix("more-") in ("sales", *REPORTS)
            or "extra-" in kind
            or kind.startswith("spend-")
        ):
            tidy(form)
        self.space.save(form)

    def check(self, client: str) -> dict[str, Any]:
        """Read every file and tell what is wrong."""
        form = self.space.load(client)
        dataset = self.space.prepare(form)
        return {
            "ok": not dataset.has_errors,
            "issues": [
                {
                    "level": i.level,
                    "message": readable(form, i.message),
                    "blocks": i.blocks_recommendations,
                }
                for i in dataset.issues
            ]
            + [
                {"level": "warning", "message": message, "blocks": False}
                for message in _unused_dates(form, dataset)
            ],
            **self._preview(form, dataset),
        }

    @staticmethod
    def _preview(form: ClientForm, dataset: Dataset) -> dict[str, Any]:
        from mmm.web.forms import to_config

        config, table = to_config(form), dataset.table
        dates = [f"{date:%d/%m/%y}" for date in table[DATE]]
        charts = []
        columns: list[tuple[str, str, str]] = [(SALES, "Ventas", "ventas")]
        columns += [
            (media_column(name, SPEND), f"Gasto en {channel_name(name)}", "gasto")
            for name in config.channel_names
        ]
        colors = slots([media_column(name, SPEND) for name in config.channel_names])
        for column, title, label in columns:
            look = (720, None) if column == SALES else (440, colors[column])
            if column in table and table[column].notna().all() and len(table) > 1:
                values = table[column].to_numpy(dtype=float)
                svg = fit_lines(
                    dates,
                    values,
                    None,
                    None,
                    compact,
                    title,
                    label,
                    *look,
                )
                total = money(float(values.sum()), form.currency)
                charts.append({"title": title, "total": total, "svg": svg})
        return {
            "charts": charts,
            "first": dates[0],
            "last": dates[-1],
            "rows": len(table),
        }

    # Calculation

    def start(self, client: str, body: dict[str, Any]) -> dict[str, Any]:
        """Launch the calculation, one at a time since each uses the whole computer."""
        form = self.space.load(client)
        if form.checked != fingerprint(form):
            raise FormError("Revisa los datos antes de calcular")
        with self.starting:
            for other in self.space.clients():
                job = read_job(self.space.runs / other.client)
                if job and job["state"] == "running":
                    raise FormError(f"Ya hay un cálculo en marcha: {other.name}")
            # Name, colour and logo may have changed after the last check.
            from mmm.config import save_config
            from mmm.web.forms import to_config

            save_config(to_config(form), self.space.config_path(client))
            return start_job(
                self.space.root, self.space.runs / client, client, bool(body.get("quick"))
            )

    def cancel(self, client: str) -> dict[str, Any]:
        """Ask the calculation to stop."""
        self.space.load(client)
        folder = self.space.runs / client
        if (job := read_job(folder)) and job["state"] == "running":
            (folder / CANCEL).touch()
        return {}

    # Results

    def _runs(self, client: str) -> list[dict[str, Any]]:
        out = []
        for path in sorted((self.space.runs / client).glob("*/metadata.json"), reverse=True):
            data = json.loads(path.read_text(encoding="utf-8"))
            if (path.parent / "report.html").is_file():
                out.append({"id": data["id"], "created": data["created"], "draft": data["draft"]})
        return out

    def _run(self, client: str, run: str) -> Any:
        from mmm.runs import Run

        self.space.load(client)
        if run not in {item["id"] for item in self._runs(client)}:
            raise FormError("No existe ese análisis")
        return Run(self.space.runs / client / run)

    def _summary(self, client: str, runs: list[dict[str, Any]]) -> dict[str, Any] | None:
        """Decision of the last useful run, if its figures are already worked out."""
        from mmm.reporting.results import RESULTS

        for item in runs:
            path = self.space.runs / client / item["id"] / RESULTS
            if item["draft"] or not path.is_file():
                continue
            data = json.loads(path.read_text(encoding="utf-8"))
            advised = [c for c in data["channels"] if c["advice"]]
            return {
                "headline": data["headline"][0],
                "last": data["dates"][-1],
                "doubts": sum(c["advice"]["action"] == "probar" for c in advised),
                "blocked": bool(data["blockers"]),
            }
        return None

    def results(self, client: str, run: str) -> dict[str, Any]:
        """Every figure of a run, with the cards that explain them."""
        from mmm.reporting.results import results

        return results(self._run(client, run), _model(str(self._run(client, run).folder)))

    def period(self, client: str, run: str, start: str, end: str) -> dict[str, Any]:
        """Where the sales between two dates came from."""
        from mmm.reporting.results import period

        found = self._run(client, run)
        return period(found, _model(str(found.folder)), start, end)

    async def tables(self, request: Request) -> Response:
        """Tables of a run, to open in Excel."""
        from mmm.reporting.excel import workbook

        client, run = request.path_params["client"], request.path_params["run"]
        data = await run_in_threadpool(self.results, client, run)
        content = await run_in_threadpool(workbook, data)
        name = f"tablas-{client}-{data['created'][:10]}.xlsx"
        kind = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        headers = {"Content-Disposition": f'attachment; filename="{name}"'}
        return Response(content, media_type=kind, headers=headers)

    # Plans

    def plans(self, client: str) -> list[dict[str, Any]]:
        """Saved plans, newest first."""
        self.space.load(client)
        return [plan.model_dump(mode="json") for plan in self.space.load_plans(client)]

    def keep_plan(self, client: str, body: dict[str, Any]) -> list[dict[str, Any]]:
        """Save a plan to compare it with others or to carry it out."""
        run, name = str(body.get("run")), str(body.get("name", "")).strip()
        if not name:
            raise FormError("Pon un nombre al plan")
        result = self._try(client, run, body.get("plan", {}))
        if result.verdict == "bloqueado":
            raise FormError("Este análisis no permite decidir un reparto")
        rows, found = result.channels, self._run(client, run)
        usual = dict(zip(rows["canal"], map(float, rows["gasto_actual"]), strict=True))
        spend = dict(zip(rows["canal"], map(float, rows["gasto_nuevo"]), strict=True))
        now = dt.datetime.now().astimezone()
        plan = Plan(
            id=f"{now:%Y%m%d%H%M%S%f}",
            name=name[:80],
            created=now.isoformat(timespec="seconds"),
            run=run,
            spend=spend,
            usual=usual,
            sales=(*result.gain[1:], result.gain[0]),
            profit=_profit(result, found.config().margin),
        )
        self.space.save_plans(client, [plan, *self.space.load_plans(client)])
        return self.plans(client)

    def _plan(self, client: str, plan: str) -> Plan:
        self.space.load(client)
        for item in self.space.load_plans(client):
            if item.id == plan:
                return item
        raise FormError("Ese plan ya no existe")

    def start_plan(self, client: str, plan: str, body: dict[str, Any]) -> list[dict[str, Any]]:
        """Say from which day a plan is carried out, or that it is not."""
        chosen = self._plan(client, plan)
        start = body.get("start")
        changed = Plan.model_validate(chosen.model_dump() | {"start": start or None})
        kept = [changed if p.id == plan else p for p in self.space.load_plans(client)]
        self.space.save_plans(client, kept)
        return self.plans(client)

    def drop_plan(self, client: str, plan: str) -> list[dict[str, Any]]:
        """Remove a plan."""
        self._plan(client, plan)
        self.space.save_plans(client, [p for p in self.space.load_plans(client) if p.id != plan])
        return self.plans(client)

    def progress(self, client: str, plan: str) -> dict[str, Any]:
        """A plan against the data that arrived later."""
        from mmm.ingest.build import load_dataset
        from mmm.optimization.tracking import progress

        chosen = self._plan(client, plan)
        if chosen.start is None:
            raise FormError("Este plan no tiene fecha de inicio")
        run = self._run(client, chosen.run)
        folder = self.space.processed / client
        if not folder.is_dir():
            raise FormError("Revisa los datos antes de ver el seguimiento")
        last = pd.Timestamp(run.dataset().table[DATE].max())
        table = load_dataset(folder).table
        try:
            found = progress(
                _model(str(run.folder)),
                table,
                last,
                pd.Timestamp(chosen.start),
                chosen.spend,
                chosen.usual,
            )
        except KeyError as error:
            raise FormError(
                "Los datos nuevos no tienen los mismos canales o columnas que cuando se decidió "
                f"el plan. Falta {error.args[0]}"
            ) from error
        config = run.config()
        return {
            "state": found.state,
            "currency": config.currency,
            "unit": "semana" if config.frequency == "weekly" else "día",
            "last": f"{pd.Timestamp(table[DATE].max()):%Y-%m-%d}",
            "seen": f"{last:%Y-%m-%d}",
            "dates": [f"{date:%Y-%m-%d}" for date in found.dates],
            "sales": [round(value) for value in found.sales],
            "expected": [[round(value) for value in ends] for ends in found.expected],
            "total": found.total and [round(value) for value in found.total],
            "effect": found.effect and [round(value) for value in found.effect],
            "visible": found.visible,
            "channels": [
                {
                    "channel": name,
                    "name": channel_name(name),
                    "slot": i + 1 if i < 8 else 0,
                    "usual": round(chosen.usual[name]),
                    "plan": round(chosen.spend[name]),
                    "real": [round(float(value)) for value in found.spend[name]],
                    "away": name in found.away,
                }
                for i, name in enumerate(found.spend.columns)
            ],
        }

    async def report(self, request: Request) -> Response:
        """Report, to look at or to download."""
        client = request.path_params["client"]
        run = await run_in_threadpool(self._run, client, request.path_params["run"])
        path = run.folder / "report.html"
        if "download" in request.query_params:
            day = run.metadata["created"][:10]
            return FileResponse(path, filename=f"informe-{client}-{day}.html")
        # The client's report is light, to print or send. Here it wears the look of the page.
        text = path.read_text(encoding="utf-8")
        look = '<link rel="stylesheet" href="/static/report.css"></head>'
        return HTMLResponse(text.replace("</head>", look, 1))

    def budget_options(self, client: str, run: str) -> dict[str, Any]:
        """Usual spend of each channel, to fill in the form."""
        from mmm.optimization.budget import usual_plan

        found = self._run(client, run)
        model = _model(str(found.folder))
        usual, highest = usual_plan(model), model.training_spend().max()
        return {
            "blockers": found.blockers(),
            "currency": found.config().currency,
            "unit": "semana" if found.config().frequency == "weekly" else "día",
            "channels": [
                {
                    "channel": name,
                    "name": channel_name(str(name)),
                    "usual": round(float(amount)),
                    "highest": round(float(highest[name])),
                }
                for name, amount in usual.items()
            ],
        }

    def budget(self, client: str, run: str, body: dict[str, Any]) -> dict[str, Any]:
        """Best split of a budget, which is also added to the report."""
        from mmm.optimization.budget import Limits
        from mmm.pipeline import optimize_run, write_report

        found = self._run(client, run)
        limits = {
            str(name): Limits(_amount(low), _amount(high))
            for name, (low, high) in body.get("limits", {}).items()
            if low is not None or high is not None
        }
        total = _amount(body.get("budget"))
        if total is None:
            raise FormError("Escribe el presupuesto")
        result = optimize_run(found, total, 1, limits, _model(str(found.folder)))
        write_report(found)
        return self._comparison(result, found.config().currency, found.config().margin)

    def what_if(self, client: str, run: str, body: dict[str, Any]) -> dict[str, Any]:
        """Effect of a plan written by the user."""
        found = self._run(client, run)
        config = found.config()
        return self._comparison(
            self._try(client, run, body.get("plan", {})), config.currency, config.margin
        )

    def _try(self, client: str, run: str, amounts: dict[str, Any]) -> Any:
        from mmm.optimization.budget import compare, usual_plan
        from mmm.pipeline import google_warning

        found = self._run(client, run)
        model = _model(str(found.folder))
        usual = usual_plan(model)
        plan = usual.copy()
        for name, amount in amounts.items():
            value = _amount(amount)
            if name not in plan.index or value is None:
                raise FormError("Escribe el gasto de cada canal")
            # The page shows whole amounts: the same figure means no change.
            plan[name] = usual[name] if value == round(usual[name]) else value
        result = compare(model, plan, usual, found.blockers())
        result.reasons.extend(google_warning(found, result))
        return result

    @staticmethod
    def _comparison(result: Any, currency: str, margin: float | None) -> dict[str, Any]:
        from mmm.optimization.budget import UNSURE, WORSE

        out = {"verdict": result.verdict, "reasons": result.reasons}
        if result.verdict == "bloqueado":  # numbers would be read as advice
            return out
        mid, low, high = result.gain
        profit = _profit(result, margin)
        if profit is not None:  # selling less can earn more, so profit decides
            out["reasons"] = [text for text in result.reasons if text not in (WORSE, UNSURE)]
            good, bad = profit[0] > 0, profit[1] < 0
            out["verdict"] = "recomendado" if good else "desaconsejado" if bad else "no concluyente"
        rows = [
            {
                "name": channel_name(row["canal"]),
                "before": money(row["gasto_actual"], currency),
                "after": money(row["gasto_nuevo"], currency),
                "mid": money(row["cambio"], currency),
                "low": money(row["cambio_minimo"], currency),
                "high": money(row["cambio_maximo"], currency),
                "slot": i + 1 if i < 8 else 0,
                "amounts": [row["gasto_actual"], row["gasto_nuevo"]],
                "channel": row["canal"],
                "change": [row["cambio_minimo"], row["cambio_maximo"], row["cambio"]],
            }
            for i, row in enumerate(result.channels.to_dict("records"))
        ]
        return out | {
            "low": money(low, currency),
            "high": money(high, currency),
            "probability": percent(result.probability),
            "chance": result.probability,
            "sales": [low, high, mid],
            "profit": profit,
            "channels": rows,
        }


def _unused_dates(form: ClientForm, dataset: Dataset) -> list[str]:
    """Commercial dates that the calculation cannot learn from."""
    days = 7 if form.frequency == "weekly" else 1
    first = dataset.table[DATE].min().date()
    last = dataset.table[DATE].max().date() + dt.timedelta(days=days - 1)
    return [
        f"«{channel_name(date.name)}» no tiene ningún día dentro del histórico, así que no cuenta"
        for date in events(form)
        if not any(p.start and p.end and p.start <= last and p.end >= first for p in date.periods)
    ]


def _profit(result: Any, margin: float | None) -> tuple[float, float, float] | None:
    """Ends and best estimate of the change in profit, once the extra spend is paid."""
    if margin is None:
        return None
    extra = float((result.channels["gasto_nuevo"] - result.channels["gasto_actual"]).sum())
    mid, low, high = (value * margin - extra for value in result.gain)
    return low, high, mid


def _amount(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float) or not 0 <= value < 1e15:
        raise FormError("Las cantidades deben ser números de cero o más")
    return float(value)


async def _known_error(_: Request, error: Exception) -> Response:
    if isinstance(error, ValidationError):
        fields = ", ".join(sorted({str(item["loc"][0]) for item in error.errors() if item["loc"]}))
        return JSONResponse({"error": f"Hay datos que no son válidos: {fields}"}, 400)
    return JSONResponse({"error": str(error)}, 400)


async def _http_error(_: Request, error: Exception) -> Response:
    code = error.status_code if isinstance(error, HTTPException) else 500
    return JSONResponse({"error": "No encontrado" if code == 404 else "Petición no válida"}, code)


async def _unexpected(_: Request, __: Exception) -> Response:
    return JSONResponse({"error": "Error inesperado. Mira la ventana negra de la aplicación"}, 500)


async def _index(_: Request) -> Response:
    return FileResponse(STATIC / "index.html")


def create_app(
    root: Path,
    hosts: Sequence[str] = HOSTS,
    middleware: Sequence[Middleware] = (),
    address: str | None = None,
) -> Starlette:
    """Application over a folder with the data of every client.

    Args:
        root: Folder with the data.
        hosts: Names under which it answers. By default, only this computer.
        middleware: More layers, before the application's own ones.
        address: Public address, if it is not the one that the browser uses.
    """
    return Starlette(
        routes=[
            Route("/", _index),
            *Api(root).routes(),
            *connection_routes(Connector(Workspace(root)), address),
            Mount("/static", StaticFiles(directory=STATIC)),
        ],
        middleware=[
            Middleware(TrustedHostMiddleware, allowed_hosts=list(hosts)),
            *middleware,
            Middleware(OwnPageOnly),
        ],
        exception_handlers={
            ValueError: _known_error,
            HTTPException: _http_error,
            Exception: _unexpected,
        },
    )
