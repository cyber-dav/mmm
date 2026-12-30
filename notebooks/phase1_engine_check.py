"""Phase 1 check: toy data through the whole engine. Exploration, not product code."""

import sys
import tempfile
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import xarray as xr
from pymc_extras.prior import Prior
from pymc_marketing.mmm import MMM, HillSaturation

from mmm.models.adstock import PerChannelAdstock

warnings.filterwarnings("ignore", category=FutureWarning)
CHANNELS = ["meta", "youtube", "google"]  # deliberately not alphabetical
KINDS = ["geometric", "weibull", "geometric"]
L_MAX, N = 8, 130

# Prior sets taken from published sources, not tuned to this data.
PRIORS = {
    "library": {},  # PyMC-Marketing defaults
    "jin2017": {  # Jin et al. (2017), table 3
        "kappa": Prior("Beta", alpha=2, beta=2),
        "slope": Prior("Gamma", alpha=3, beta=1),
        "beta": Prior("HalfNormal", sigma=1),
    },
    "meridian": {  # Meridian: concave curve; its ROI prior is not reproduced
        "kappa": Prior("TruncatedNormal", mu=0.8, sigma=0.8, lower=0.1, upper=10),
        "slope": 1.0,
        "beta": Prior("HalfNormal", sigma=1.5),
    },
}
prior_set = sys.argv[1] if len(sys.argv) > 1 else "library"
print("prior set:", prior_set)


def kernel(kind: str) -> np.ndarray:
    lag = np.arange(L_MAX)
    if kind == "geometric":
        w = 0.4**lag
    else:
        t = lag + 1
        d = (t / 3.0) ** 2.0 * np.exp(-((t / 3.0) ** 3.0))
        w = (d - d.min()) / (d.max() - d.min())
    return w / w.sum()


rng = np.random.default_rng(42)
spend = rng.gamma(2.0, 1.0, size=(N, 3)) * np.array([3000, 2000, 2500])
beta = np.array([0.35, 0.30, 0.25]) * 100_000
truth = np.zeros((N, 3))
for j, kind in enumerate(KINDS):
    x = np.convolve(spend[:, j] / spend[:, j].max(), kernel(kind))[:N]
    truth[:, j] = beta[j] * x**1.2 / (x**1.2 + 0.4**1.2)
dates = pd.date_range("2024-01-01", periods=N, freq="W-MON")
season = 8_000 * np.sin(2 * np.pi * np.asarray(dates.day_of_year) / 365.25)
y = pd.Series(60_000 + season + truth.sum(1) + rng.normal(0, 3_000, N), name="y")
X = pd.DataFrame(spend, columns=CHANNELS).assign(date=dates)

model = MMM(
    date_column="date",
    channel_columns=CHANNELS,
    target_column="y",
    adstock=PerChannelAdstock(kinds=KINDS, l_max=L_MAX),
    saturation=HillSaturation(priors=PRIORS[prior_set]),
    yearly_seasonality=2,
)
start = time.time()
idata = model.fit(
    X,
    y,
    chains=4,
    cores=2,
    draws=500,
    tune=1000,
    target_accept=0.95,
    random_seed=42,
    progressbar=False,
)
print(f"fit seconds: {time.time() - start:.0f}")
print("divergences:", int(idata["sample_stats"]["diverging"].sum()))

import arviz as az  # noqa: E402

names = [v for v in idata["posterior"].data_vars if v.startswith(("adstock", "saturation"))]
table = az.summary(idata, var_names=names, round_to="none")
print("worst r_hat:", float(table["r_hat"].max()), "min ess_bulk:", float(table["ess_bulk"].min()))

scale = float(np.abs(y).max())
post = idata["posterior"]["channel_contribution"].sum("date") * scale
for j, channel in enumerate(CHANNELS):
    draws = post.sel(channel=channel).values.ravel()
    low, high = np.quantile(draws, [0.05, 0.95])
    true = truth[:, j].sum()
    print(
        f"{channel}: true {true:,.0f} mean {draws.mean():,.0f} "
        f"({draws.mean() / true - 1:+.1%}) 90% [{low:,.0f}, {high:,.0f}] in={low <= true <= high}"
    )

curve = model.adstock.sample_curve(idata["posterior"].dataset.isel(draw=slice(0, 100)))
print("adstock curve dims", dict(curve.sizes))
for j, channel in enumerate(CHANNELS):
    dims = [d for d in curve.dims if d not in ("channel", "time since exposure")]
    print(
        channel,
        "est",
        curve.sel(channel=channel).mean(dims).values.round(2),
        "true",
        kernel(KINDS[j]).round(2),
    )

with tempfile.TemporaryDirectory() as folder:
    path = str(Path(folder) / "model.nc")
    model.save(path)
    loaded = MMM.load(path)
    future = pd.DataFrame({c: [3000.0] * 8 for c in CHANNELS}).assign(
        date=pd.date_range(dates[-1] + pd.Timedelta(weeks=1), periods=8, freq="W-MON")
    )
    kw = dict(include_last_observations=True, random_seed=1, progressbar=False)
    a = model.sample_posterior_predictive(future, **kw)
    b = loaded.sample_posterior_predictive(future, **kw)
    print("kinds after load:", loaded.adstock.kinds)
    print("same predictions after load:", bool(np.allclose(a["y"].values, b["y"].values)))

try:
    opt = model.budget_optimizer("2026-06-29", "2026-08-17")
    bounds = xr.DataArray(
        [[1000.0, 6000.0]] * 3,
        dims=("channel", "bound"),
        coords={"channel": CHANNELS, "bound": ["lower", "upper"]},
    )
    result = opt.allocate_budget(total_budget=9000, budget_bounds=bounds)
    print("optimizer:", result.budgets.to_series().round(0).to_dict())
except Exception as error:
    print("OPTIMIZER FAILED", type(error).__name__, str(error)[:800])
