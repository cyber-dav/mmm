"""The engine runs end to end with mixed adstocks. It does not judge accuracy."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from pymc_marketing.mmm import MMM, HillSaturation

from mmm.models.adstock import PerChannelAdstock

CHANNELS = ["youtube", "meta"]  # not alphabetical, to catch channel reordering
KINDS = ["weibull", "geometric"]


@pytest.mark.slow
def test_fit_save_load(tmp_path: Path) -> None:
    rng = np.random.default_rng(0)
    n = 60
    data = pd.DataFrame(rng.gamma(2.0, 1000.0, size=(n, 2)), columns=CHANNELS)
    data["date"] = pd.date_range("2024-01-01", periods=n, freq="W-MON")
    target = pd.Series(50_000 + 5 * data["meta"] + rng.normal(0, 1000, n), name="y")
    model = MMM(
        date_column="date",
        channel_columns=CHANNELS,
        target_column="y",
        adstock=PerChannelAdstock(kinds=KINDS, l_max=4),
        saturation=HillSaturation(priors={"slope": 1.0}),
    )
    idata = model.fit(
        data, target, chains=1, cores=1, draws=20, tune=50, random_seed=0, progressbar=False
    )
    contribution = idata["posterior"]["channel_contribution"]
    assert list(contribution["channel"].values) == CHANNELS
    assert np.isfinite(contribution.values).all()

    path = tmp_path / "model.nc"
    model.save(str(path))
    loaded = MMM.load(str(path))
    assert loaded.adstock == model.adstock
