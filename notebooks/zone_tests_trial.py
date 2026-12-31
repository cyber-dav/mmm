"""Whether the choice of zones and the reading of a test are right, on synthetic shops.

Usage: python notebooks/zone_tests_trial.py OUTPUT.csv
In each shop the tool chooses the zones with two years of data, the test is carried out, and
what it measures is compared with what the channel really stopped selling.
"""

import sys
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd

from mmm.ingest.schema import DATE
from mmm.optimization.zone_tests import SETTLE, measure_test, propose_tests
from mmm.synthetic.zones import SpendChange, generate_zones

SCENARIOS = ("base", "hidden_demand", "demand_driven")
CHANNELS = ("meta_ads", "google_ads", "tiktok")
SEEDS = range(701, 713)
SIZES = (0.12, 0.4, 1.0)
TEST_WEEK = 110


def one(job: tuple[str, int, float, str, str]) -> list[dict[str, object]]:
    """All the durations for one shop, channel and design."""
    scenario, seed, size, channel, design = job
    plain = generate_zones(scenario, seed, size)
    first = pd.Timestamp(plain.weekly[DATE].min()) + pd.Timedelta(weeks=TEST_WEEK)
    past = plain.daily[plain.daily[DATE] < first]
    expected = plain.roas if design == "apagar" else plain.marginal_roas
    rows = []
    for test in propose_tests(
        past, channel, design, excluded=["zona_00"], expected_roas=expected[channel]
    ):
        length = test.weeks + SETTLE
        low, high = (0.0, 1.0) if design == "apagar" else (0.5, 1.5)
        changes = [
            SpendChange(channel, test.changed, low, TEST_WEEK, length),
            SpendChange(channel, test.compared, high, TEST_WEEK, length),
        ]
        shop = generate_zones(scenario, seed, size, changes=changes)
        reference = generate_zones(
            scenario,
            seed,
            size,
            changes=[
                SpendChange(channel, [*test.changed, *test.compared], high, TEST_WEEK, length)
            ],
        )
        zones = sorted(plain.weekly["zona"].unique())
        inside = [zones.index(name) for name in test.changed]
        counted = slice(TEST_WEEK + SETTLE, TEST_WEEK + length)
        truth = float((shop.sold[channel] - reference.sold[channel])[inside][:, counted].sum())
        start = first.date()
        found = measure_test(
            shop.daily,
            channel,
            test.changed,
            start,
            (first + pd.Timedelta(weeks=length, days=-1)).date(),
            excluded=["zona_00"],
        )
        rows.append(
            {
                "scenario": scenario,
                "seed": seed,
                "size": size,
                "channel": channel,
                "design": design,
                "weeks": test.weeks,
                "truth": truth,
                "measured": found.change[0],
                "low": found.change[1],
                "high": found.change[2],
                "promised": test.relative_error,
                "roas_error": found.roas[0] / (truth / (found.spend - found.expected_spend)) - 1,
                "share": test.share,
            }
        )
    return rows


if __name__ == "__main__":
    jobs = list(product(SCENARIOS, SEEDS, SIZES, CHANNELS, ("apagar", "subir_y_bajar")))
    if len(sys.argv) > 2:
        jobs = jobs[:: int(sys.argv[2])]
    with ProcessPoolExecutor(2) as pool:
        table = pd.DataFrame([row for rows in pool.map(one, jobs) for row in rows])
    table.to_csv(Path(sys.argv[1]), index=False)
    table["inside"] = table["truth"].between(table["low"], table["high"])
    table["error"] = (table["measured"] / table["truth"] - 1).abs()
    table["bias"] = table["measured"] / table["truth"] - 1
    table["half_width"] = (table["high"] - table["low"]) / 2 / table["truth"].abs()
    print(
        table.groupby(["design", "size", "channel", "weeks"])[
            ["inside", "error", "bias", "half_width", "promised", "share"]
        ]
        .mean()
        .round(2)
        .to_string()
    )
    print(np.round(table["inside"].mean(), 3), len(table))
