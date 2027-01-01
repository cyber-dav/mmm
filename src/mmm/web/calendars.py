"""Calendar of fortnights in the application: prepare it, keep it and follow it."""

import datetime as dt
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pandas as pd

from mmm.config import ClientConfig, StrictModel
from mmm.ingest.build import load_dataset
from mmm.ingest.schema import DATE, SALES, SPEND, DataError, media_column
from mmm.optimization.pulses import RECENT, WEEKS, plan_pulses
from mmm.reporting.formats import channel_name
from mmm.web.forms import ClientForm, FormError, own_channels, to_config
from mmm.web.workspace import Workspace

# Sales lost in the invented shops during the calendar. See docs/research/total_precision.md.
COST = 0.038


class KeptCalendar(StrictModel):
    """The calendar that the user wants to follow."""

    created: str
    excluded: list[str]
    plan: dict[str, Any]


class Calendars:
    """Answers about the calendar of fortnights. Only a plan: no campaign is touched."""

    def __init__(self, space: Workspace) -> None:
        """Work on the data of a folder."""
        self.space = space

    def routes(self) -> list[tuple[str, str, Callable[..., Any]]]:
        """Method, address and function of each answer."""
        start = "/api/clients/{client}/calendar"
        return [
            ("GET", start, self.show),
            ("POST", start + "/propose", self.propose),
            ("POST", start, self.keep),
            ("DELETE", start, self.drop),
        ]

    def show(self, client: str) -> dict[str, Any]:
        """Channels that can take part, and the calendar kept, if there is one."""
        form = self.space.load(client)
        path = self._path(client)
        kept = None
        if path.is_file():
            kept = KeptCalendar.model_validate_json(path.read_text(encoding="utf-8"))
        weekly = self._weekly(client)
        out: dict[str, Any] = {
            "kept": kept.model_dump() if kept else None,
            "today": dt.date.today().isoformat(),
            "names": {},
            "foreign": {},
            "last": None,
        }
        if weekly is not None:
            table, config, last = weekly
            recent = table.tail(RECENT)
            out["names"] = {
                name: channel_name(name)
                for name in config.channel_names
                if recent[media_column(name, SPEND)].sum() > 0
            }
            out["foreign"] = _foreign(form)
            out["last"] = last.isoformat()
        return out

    def propose(self, client: str, body: dict[str, Any]) -> dict[str, Any]:
        """Calendar for the channels that are not left out. Nothing is saved.

        ``from`` is the first day on which it may start.
        """
        weekly = self._weekly(client)
        if weekly is None:
            raise FormError("Revisa antes los datos, en el apartado Datos")
        table, config, last = weekly
        excluded = {str(name) for name in body.get("excluded", [])}
        names = [name for name in config.channel_names if name not in excluded]
        if not names:
            raise FormError("Deja al menos un canal en la prueba")
        spend = table[[media_column(name, SPEND) for name in names]].set_axis(names, axis=1)
        try:
            first = dt.date.fromisoformat(str(body["from"])) if body.get("from") else None
        except ValueError as error:
            raise FormError("Esa fecha no es válida") from error
        # Nobody can change campaigns in the past.
        start = first - dt.timedelta(days=1) if first else max(last, dt.date.today())
        try:
            plan = plan_pulses(spend, start, config.country, config.commercial_dates)
        except DataError as error:
            raise FormError(str(error)) from error
        sales = float(table[SALES].tail(RECENT).mean()) * WEEKS
        return plan.to_dict() | {"cost": round(COST * sales), "share": COST}

    def keep(self, client: str, body: dict[str, Any]) -> dict[str, Any]:
        """Save the calendar that these choices give."""
        plan = self.propose(client, body)
        kept = KeptCalendar(
            created=dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            excluded=[str(name) for name in body.get("excluded", [])],
            plan=plan,
        )
        path = self._path(client)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(kept.model_dump_json(), encoding="utf-8")
        temporary.replace(path)
        return self.show(client)

    def drop(self, client: str) -> dict[str, Any]:
        """Remove the calendar kept."""
        self.space.load(client)
        self._path(client).unlink(missing_ok=True)
        return self.show(client)

    def _path(self, client: str) -> Path:
        return self.space.plans / f"{client}.calendar.json"

    def _weekly(self, client: str) -> tuple[pd.DataFrame, ClientConfig, dt.date] | None:
        """Sales and spend by whole week of the data last checked, and their last day."""
        form = self.space.load(client)
        folder = self.space.processed / client
        if not (folder / "metadata.json").is_file():
            return None
        try:
            table, config = load_dataset(folder).table, to_config(form)
        except (DataError, FormError):
            return None
        columns = [media_column(name, SPEND) for name in config.channel_names]
        if not {SALES, *columns} <= set(table):
            return None  # the files changed after the last check
        dates = pd.to_datetime(table[DATE])
        last = dates.max() + pd.Timedelta(days=6 if config.frequency == "weekly" else 0)
        week = dates - pd.to_timedelta(dates.dt.day_of_week, unit="D")
        groups = table[[SALES, *columns]].groupby(week)
        weeks = groups.sum()
        if config.frequency == "daily":
            weeks = weeks[groups.size() == 7]
        return weeks, config, last.date()


def _foreign(form: ClientForm) -> dict[str, str]:
    """Channels whose account is in another currency than the shop."""
    return {
        name: source.account_currency
        for platform, source in form.sources.items()
        if source.account_currency not in (None, form.currency)
        for name in own_channels(platform, source)
        if source.account_currency
    }
