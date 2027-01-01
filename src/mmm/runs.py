"""Folder of each analysis, with what is needed to understand and repeat it."""

import json
import subprocess
from dataclasses import dataclass
from datetime import datetime
from importlib.metadata import version
from pathlib import Path
from typing import Any, Self

import pandas as pd

from mmm.config import ClientConfig, load_config, save_config
from mmm.evaluation.checks import Check
from mmm.ingest.build import Dataset, load_dataset
from mmm.models.base import BaseMMM
from mmm.models.pymc_marketing_model import PyMCMarketingMMM

PACKAGE = "mmm-tool"
FIT, BACKTEST, SENSITIVITY = "fit", "backtest", "sensitivity"
GOOGLE = "google.json"
TOTAL = "total.json"
CUSTOMERS = "customers.json"
EMAIL = "email.json"
ZONE_PANEL = "zones.json"
# Second calculation of the same shop, with the ups and downs that channels share as demand.
OTHER_WAY = "model_demand"


MISSING = {
    FIT: "el cálculo",
    BACKTEST: "si predice bien",
    SENSITIVITY: "si la conclusión depende de los supuestos",
}


class RunError(ValueError):
    """The requested run does not exist or is not complete."""


def code_version() -> str:
    """Package version and commit, marking changes not yet committed."""
    folder = Path(__file__).parent
    try:
        commit = _git(folder, "rev-parse", "--short=12", "HEAD")
        changed = _git(folder, "status", "--porcelain", "--", ".")
    except (OSError, subprocess.CalledProcessError):
        return version(PACKAGE)
    return f"{version(PACKAGE)}+{commit}{'-modificado' if changed else ''}"


def _git(folder: Path, *arguments: str) -> str:
    done = subprocess.run(
        ["git", *arguments], cwd=folder, check=True, capture_output=True, text=True
    )
    return done.stdout.strip()


@dataclass(frozen=True)
class Run:
    """One analysis of one client."""

    folder: Path

    @property
    def id(self) -> str:
        """Identifier used in the commands."""
        return self.folder.name

    @classmethod
    def create(
        cls,
        base: Path,
        config: ClientConfig,
        dataset: Dataset,
        model: PyMCMarketingMMM,
        draft: bool,
    ) -> Self:
        """Save a fitted model with its configuration, data and versions."""
        now = datetime.now().astimezone()
        name = f"{config.client}-{now:%Y%m%d-%H%M%S}-{dataset.data_hash[:6]}"
        run = cls(base / config.client / name)
        run.folder.mkdir(parents=True)
        save_config(config, run.folder / "config.yaml")
        dataset.save(run.folder / "data")
        model.save(run.folder / "model")
        run.write_json(
            "metadata.json",
            {
                "id": name,
                "client": config.client,
                "created": now.isoformat(timespec="seconds"),
                "data_hash": dataset.data_hash,
                "code_version": code_version(),
                "engine": f"pymc-marketing {version('pymc-marketing')}, pymc {version('pymc')}",
                "seed": config.seed,
                "draft": draft,
            },
        )
        return run

    @classmethod
    def find(cls, base: Path, run_id: str | None) -> Self:
        """Locate a run by its identifier, or the latest one if there is a single client."""
        found = {path.parent.name: path.parent for path in base.glob("*/*/metadata.json")}
        if run_id is not None:
            if run_id not in found:
                raise RunError(f"No existe el análisis {run_id} en {base}")
            return cls(found[run_id])
        clients = {path.parent.name for path in found.values()}
        if not clients:
            raise RunError(f"No hay ningún análisis en {base}. Ejecuta antes «mmm fit»")
        if len(clients) > 1:
            raise RunError("Hay análisis de varios clientes. Indica cuál con «--run»")
        return cls(max(found.values(), key=lambda path: path.name))

    @property
    def metadata(self) -> dict[str, Any]:
        """Identifier, dates, versions and hashes."""
        return dict(self.read_json("metadata.json"))

    def config(self) -> ClientConfig:
        """Configuration used in the fit."""
        return load_config(self.folder / "config.yaml")

    def dataset(self) -> Dataset:
        """Data used in the fit."""
        return load_dataset(self.folder / "data")

    def model(self) -> PyMCMarketingMMM:
        """Fitted model."""
        return PyMCMarketingMMM.load(self.folder / "model")

    def ways(self, model: BaseMMM | None = None) -> list[BaseMMM]:
        """All the calculations of this shop: the main one and, if there is a doubt, another."""
        other = self.folder / OTHER_WAY
        found: list[BaseMMM] = [model or self.model()]
        if (other / "model.json").is_file():
            found.append(PyMCMarketingMMM.load(other))
        return found

    def zone_ranges(self) -> dict[str, tuple[float, float]]:
        """Range of the next euro of each channel, according to the zones, where it is useful."""
        if not (self.folder / ZONE_PANEL).is_file():
            return {}
        return {
            row["canal"]: (row["roas_marginal_minimo"], row["roas_marginal_maximo"])
            for row in self.read_json(ZONE_PANEL)["channels"]
            if row["util"]
        }

    def total(self) -> dict[str, Any] | None:
        """Advice on the total budget, if it has been worked out."""
        return dict(self.read_json(TOTAL)) if (self.folder / TOTAL).is_file() else None

    def save_checks(self, stage: str, checks: list[Check]) -> None:
        """Write the checks of a stage, replacing earlier ones of the same stage."""
        self.write_json(f"checks_{stage}.json", [check.to_dict() for check in checks])

    def checks(self) -> list[Check]:
        """Checks done so far. Those still missing count as failures."""
        done: list[Check] = []
        for stage in (FIT, BACKTEST, SENSITIVITY):
            if (self.folder / f"checks_{stage}.json").is_file():
                done += [Check(**check) for check in self.read_json(f"checks_{stage}.json")]
            else:
                message = f"Falta comprobar {MISSING[stage]}"
                done.append(Check(stage, "fallo", message))
        if self.metadata["draft"]:
            done.append(Check("draft", "fallo", "Cálculo rápido de prueba, sin validez"))
        return done

    def blockers(self) -> list[str]:
        """Reasons not to recommend any budget."""
        issues = [i.message for i in self.dataset().issues if i.blocks_recommendations]
        failed = [check.message for check in self.checks() if check.status == "fallo"]
        return list(dict.fromkeys([*issues, *failed]))

    def write_json(self, name: str, content: Any) -> None:
        """Write a JSON file in the run."""
        text = json.dumps(content, ensure_ascii=False, indent=2)
        (self.folder / name).write_text(text, encoding="utf-8")

    def read_json(self, name: str) -> Any:
        """Read a JSON file of the run."""
        return json.loads((self.folder / name).read_text(encoding="utf-8"))

    def read_table(self, name: str) -> pd.DataFrame | None:
        """Read a CSV file of the run, if it exists."""
        path = self.folder / name
        return pd.read_csv(path) if path.is_file() else None
