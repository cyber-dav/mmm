"""Tests by zone in the application: propose them, keep them and read what they measured."""

import datetime as dt
import json
import math
from collections.abc import Callable
from typing import Any

import pandas as pd
from pydantic import Field

from mmm.config import StrictModel
from mmm.ingest.build import load_dataset
from mmm.ingest.schema import DATE, NO_ZONE, SALES, SPEND, ZONE, media_column
from mmm.optimization.zone_tests import SETTLE, Design, ZoneResult, best_test, measure_test
from mmm.optimization.zone_tests import propose_tests as propose
from mmm.reporting.formats import channel_name
from mmm.web.forms import ExperimentForm, FormError, channels_of, to_config
from mmm.web.workspace import Workspace

RECENT_DAYS = 91


class KeptTest(StrictModel):
    """A test that the user wants to carry out, or did."""

    id: str
    created: str
    channel: str
    design: Design
    changed: list[str] = Field(min_length=1)
    excluded: list[str] = Field(default_factory=list)
    start: dt.date
    end: dt.date
    # What it measured, once its data arrived.
    result: dict[str, Any] | None = None
    # Whether the calculation already uses it.
    used: bool = False


class ZoneTests:
    """Answers about tests by zone."""

    def __init__(self, space: Workspace) -> None:
        """Work on the data of a folder."""
        self.space = space

    def routes(self) -> list[tuple[str, str, Callable[..., Any]]]:
        """Method, address and function of each answer."""
        start = "/api/clients/{client}/zones"
        return [
            ("GET", start, self.show),
            ("POST", start + "/propose", self.propose),
            ("POST", start + "/tests", self.keep),
            ("DELETE", start + "/tests/{test}", self.drop),
            ("POST", start + "/tests/{test}/measure", self.measure),
            ("POST", start + "/tests/{test}/use", self.use),
        ]

    def show(self, client: str) -> dict[str, Any]:
        """Zones with their share of the sales, and the tests kept."""
        form = self.space.load(client)
        zones = self._zones(client)
        out: dict[str, Any] = {
            "zones": [],
            "tests": [test.model_dump(mode="json") for test in self._tests(client)],
            "names": {name: channel_name(name) for name in channels_of(form)},
        }
        if zones is None:
            return out
        dates = pd.to_datetime(zones[DATE])
        recent = zones[dates > dates.max() - pd.Timedelta(days=RECENT_DAYS)]
        sales = recent.groupby(ZONE)[SALES].sum().sort_values(ascending=False)
        out["zones"] = [
            {"zone": str(zone), "share": float(value / sales.sum())}
            for zone, value in sales.items()
            if zone != NO_ZONE
        ]
        out["spend"] = [
            name
            for name in channels_of(form)
            if media_column(name, SPEND) in zones and zones[media_column(name, SPEND)].notna().any()
        ]
        out["last"] = f"{dates.max():%Y-%m-%d}"
        return out

    def propose(self, client: str, body: dict[str, Any]) -> dict[str, Any]:
        """Zones and dates for a test of a channel."""
        zones = self._needed(client)
        config = to_config(self.space.load(client))
        channel = str(body.get("channel"))
        tests = propose(
            zones,
            channel,
            _design(body),
            country=config.country,
            commercial=config.commercial_dates,
            excluded=[str(name) for name in body.get("excluded", [])],
            expected_roas=self._roas(client, str(body.get("run")), channel, _design(body)),
        )
        best = best_test(tests)
        return {
            "best": tests.index(best),
            "tests": [
                vars(test) | {"start": str(test.start), "end": str(test.end)} for test in tests
            ],
        }

    def keep(self, client: str, body: dict[str, Any]) -> dict[str, Any]:
        """Save a test."""
        self.space.load(client)
        now = dt.datetime.now().astimezone()
        test = KeptTest(
            id=f"{now:%Y%m%d%H%M%S%f}",
            created=now.isoformat(timespec="seconds"),
            design=_design(body),
            channel=str(body.get("channel")),
            changed=body.get("changed", []),
            excluded=body.get("excluded", []),
            start=body.get("start"),  # type: ignore[arg-type]
            end=body.get("end"),  # type: ignore[arg-type]
        )
        if (test.end - test.start).days + 1 < 7 * (SETTLE + 1):
            raise FormError(f"La prueba debe durar al menos {SETTLE + 1} semanas")
        self._save(client, [test, *self._tests(client)])
        return self.show(client)

    def drop(self, client: str, test: str) -> dict[str, Any]:
        """Remove a test."""
        self._test(client, test)
        self._save(client, [item for item in self._tests(client) if item.id != test])
        return self.show(client)

    def measure(self, client: str, test: str) -> dict[str, Any]:
        """Calculate what a test measured with the newest data."""
        kept = self._test(client, test)
        result = self._measure(client, kept)
        data = json.loads(json.dumps(result.to_dict(), default=str))
        kept.result = _finite(data)
        self._replace(client, kept)
        return self.show(client)

    def use(self, client: str, test: str) -> dict[str, Any]:
        """Add what a test measured to the questions, so that the calculation uses it."""
        kept = self._test(client, test)
        form = self.space.load(client)
        if kept.channel not in channels_of(form):
            raise FormError("Este cliente ya no tiene ese canal")
        result = self._measure(client, kept)
        found, whole = result.experiment(), result.weeks * result.share
        margin = 1.645 * found.sales_error
        form.experiments.append(
            ExperimentForm(
                channel=kept.channel,
                weeks=result.weeks,
                share=round(100 * result.share, 4),
                usual_spend=result.expected_spend,
                test_spend=result.spend,
                low=(found.sales_change - margin) * whole,
                high=(found.sales_change + margin) * whole,
            )
        )
        self.space.save(form)
        kept.used = True
        self._replace(client, kept)
        return self.show(client)

    def _measure(self, client: str, test: KeptTest) -> ZoneResult:
        zones = self._needed(client)
        last = pd.to_datetime(zones[DATE]).max().date()
        if last < test.end:
            raise FormError(
                f"La prueba acaba el {test.end:%d/%m/%Y} y los datos por zona llegan hasta el "
                f"{last:%d/%m/%Y}. Sube los archivos nuevos en Datos y pulsa Revisar"
            )
        return measure_test(zones, test.channel, test.changed, test.start, test.end, test.excluded)

    def _zones(self, client: str) -> pd.DataFrame | None:
        folder = self.space.processed / client
        return load_dataset(folder).extras.get("zonas") if folder.is_dir() else None

    def _needed(self, client: str) -> pd.DataFrame:
        self.space.load(client)
        zones = self._zones(client)
        if zones is None:
            raise FormError("Faltan las ventas por zona. Súbelas en Datos y pulsa Revisar")
        return zones

    def _roas(self, client: str, run: str, channel: str, design: Design) -> float | None:
        """What the channel sells per euro in an analysis, if its figures are worked out.

        Switching it off loses what an average euro sells; raising and lowering it only
        moves the last ones.
        """
        found = {
            path.parent.name: path for path in (self.space.runs / client).glob("*/results.json")
        }
        if run not in found:
            return None
        data = json.loads(found[run].read_text(encoding="utf-8"))
        key = "roas" if design == "apagar" else "next"
        return next(
            (float(c[key]["mid"]) for c in data["channels"] if c["channel"] == channel), None
        )

    def _tests(self, client: str) -> list[KeptTest]:
        path = self.space.plans / f"{client}.tests.json"
        if not path.is_file():
            return []
        items = json.loads(path.read_text(encoding="utf-8"))
        return [KeptTest.model_validate(item) for item in items]

    def _test(self, client: str, test: str) -> KeptTest:
        self.space.load(client)
        for item in self._tests(client):
            if item.id == test:
                return item
        raise FormError("Esa prueba ya no existe")

    def _replace(self, client: str, test: KeptTest) -> None:
        self._save(client, [test if t.id == test.id else t for t in self._tests(client)])

    def _save(self, client: str, tests: list[KeptTest]) -> None:
        self.space.plans.mkdir(parents=True, exist_ok=True)
        text = json.dumps([test.model_dump(mode="json") for test in tests], ensure_ascii=False)
        temporary = self.space.plans / f"{client}.tests.tmp"
        temporary.write_text(text, encoding="utf-8")
        temporary.replace(self.space.plans / f"{client}.tests.json")


def _design(body: dict[str, Any]) -> Design:
    return "subir_y_bajar" if body.get("design") == "subir_y_bajar" else "apagar"


def _finite(value: Any) -> Any:
    """Numbers that do not exist cannot travel to the page."""
    if isinstance(value, dict):
        return {key: _finite(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_finite(item) for item in value]
    return None if isinstance(value, float) and not math.isfinite(value) else value
