"""How often the zones are right when they say that a channel earns or loses money.

Usage: python notebooks/zone_advice_trial.py [FOLDER_OF_ZONE_PANEL_FITS]
Without a folder, the zones on their own in 180 shops. With it, together with the national fits
saved by zone_panel_trial.py.
"""

import json
import sys
from itertools import product
from pathlib import Path

import pandas as pd
from scipy.stats import t as student  # type: ignore[import-untyped]

from mmm.evaluation.zone_panel import read_zones
from mmm.synthetic.zones import generate_zones

MARGINS = (0.3, 0.4, 0.5, 0.7)
KINDS = {"usual": (0.1, 0.0), "varied": (0.3, 0.0), "follows": (0.3, 0.6)}


def alone() -> pd.DataFrame:
    """Verdicts of the zones, clear with a probability of 90 %."""
    rows = []
    scenarios = ("base", "hidden_demand", "demand_driven", "correlated")
    for scenario, seed, kind in product(scenarios, range(900, 915), KINDS):
        differences, follows = KINDS[kind]
        shop = generate_zones(scenario, seed, spend_differences=differences, follows_zone=follows)
        for found in read_zones(shop.weekly, shop.shop.config.channel_names):
            if not found.usable:
                continue
            mean, _, high = found.roas_marginal
            error = (high - mean) / student.ppf(0.95, 19)
            for margin in MARGINS:
                chance = 1 - student.cdf((1 / margin - mean) / error, 19)
                verdict = "gana" if chance >= 0.9 else "pierde" if chance <= 0.1 else "dudoso"
                earns = shop.marginal_roas[found.channel] > 1 / margin
                rows.append((kind, verdict, (verdict == "gana") == earns))
    return pd.DataFrame(rows, columns=["kind", "verdict", "right"])


def together(folder: Path) -> pd.DataFrame:
    """Verdicts of the national fit, alone and corrected by the zones, from their ranges."""
    rows = []
    for path in sorted(folder.glob("*-now.json")):
        scenario, seed, kind, _ = path.stem.split("-")
        shop = generate_zones(scenario, int(seed), spend_differences=KINDS[kind][0])
        found = read_zones(shop.weekly, shop.shop.config.channel_names)
        zones = {r.channel: r.roas_marginal[1:] for r in found if r.usable}
        for row in json.loads(path.read_text())["roas"]:
            nation = (row["roas_marginal_minimo"], row["roas_marginal_maximo"])
            zone = zones.get(row["canal"])
            for margin in MARGINS:
                needed = 1 / margin
                first = second = _verdict(nation, needed)
                if zone and first == "gana" and zone[0] <= needed:
                    second = "dudoso"
                if zone and first == "dudoso" and zone[1] < needed:
                    second = "pierde"
                earns = row["marginal_real"] > needed
                for way, verdict in (("national", first), ("with zones", second)):
                    rows.append((f"{kind}, {way}", verdict, (verdict == "gana") == earns))
    return pd.DataFrame(rows, columns=["kind", "verdict", "right"])


def _verdict(limits: tuple[float, float], needed: float) -> str:
    return "gana" if limits[0] > needed else "pierde" if limits[1] < needed else "dudoso"


if __name__ == "__main__":
    table = together(Path(sys.argv[1])) if len(sys.argv) > 1 else alone()
    print(table.groupby(["kind", "verdict"])["right"].agg(["sum", "size"]).to_string())
