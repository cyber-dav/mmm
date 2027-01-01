"""BaseMMM built on PyMC-Marketing. The only package that imports it is mmm.models."""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Self

import arviz as az
import numpy as np
import pandas as pd
import xarray as xr
from pymc_extras.prior import Prior
from pymc_marketing.mmm import MMM, HillSaturation

from mmm.config import ALL_CHANNELS, ClientConfig
from mmm.features.design import AFTER, BEFORE, Design
from mmm.features.transforms import adstock, geometric_weights, weibull_weights
from mmm.ingest.schema import DATE, GEO, SALES, SPEND, DataError, media_column
from mmm.models.adstock import PerChannelAdstock
from mmm.models.base import LEVEL, Array, BaseMMM, interval
from mmm.models.media_cap import CappedMMM, add_total_measure
from mmm.models.priors import DIP_SIGMA, FACTOR_SIGMA, PRIOR_SETS
from mmm.models.saturation import ConcaveHill, HalfLogistic, saturate

BASELINE = "base"


@dataclass(frozen=True)
class SamplerSettings:
    """How long and how carefully the engine explores.

    With a lower ``target_accept`` some synthetic shops showed divergences.
    """

    chains: int = 4
    cores: int = 4
    draws: int = 1000
    tune: int = 1500
    target_accept: float = 0.99


class PyMCMarketingMMM(BaseMMM):
    """Additive Bayesian MMM with Hill saturation and adstock chosen by channel."""

    def __init__(  # noqa: D107 - described in the class
        self,
        config: ClientConfig,
        priors: str | None = None,
        sampler: SamplerSettings | None = None,
        yearly_terms: int = 2,
    ) -> None:
        priors = priors or config.priors
        if priors not in PRIOR_SETS:
            raise ValueError(f"Conjunto de priors desconocido: {priors}")
        self.config = config
        self.priors = priors
        self.sampler = sampler or SamplerSettings()
        self.yearly_terms = yearly_terms
        self._engine: Any = None
        self._limit_media = False
        self._design: Design | None = None
        self._spend: pd.DataFrame | None = None

    @property
    def channels(self) -> list[str]:
        """Paid channels, in configuration order."""
        return self.config.channel_names

    @property
    def idata(self) -> Any:
        """Posterior and diagnostics of the engine."""
        return self._fitted().idata

    def fit(self, table: pd.DataFrame) -> Self:
        """Estimate the model from a canonical table."""
        if GEO in table:
            raise DataError("El modelo todavía no admite datos por zona («geo»)")
        spend = self._spend_of(table)
        if idle := [channel for channel in self.channels if spend[channel].max() <= 0]:
            raise DataError(f"Canales sin gasto, quítalos de la configuración: {', '.join(idle)}")
        self._design = Design.from_table(table, self.config)
        self._spend = spend
        chosen = PRIOR_SETS[self.priors](table, self.config)
        self._limit_media = chosen.limit_media
        self._engine = self._engine_class()(
            date_column=DATE,
            channel_columns=self.channels,
            target_column=SALES,
            control_columns=self._design.columns,
            adstock=PerChannelAdstock(
                kinds=[channel.adstock for channel in self.config.channels],
                l_max=self.config.adstock_window,
                priors=chosen.adstock,
            ),
            saturation=self._curve(chosen.saturation),
            yearly_seasonality=self.yearly_terms,
            model_config=self._with_small_dips(chosen.model) or None,
        )
        inputs, sales = self._inputs(table), table[SALES].reset_index(drop=True)
        self._engine.build_model(inputs, sales)
        if len(tests := self._lift_tests()):
            self._engine.add_lift_test_measurements(tests)
        self._add_total_tests(float(sales.max()))
        self._engine.fit(
            inputs,
            sales,
            chains=self.sampler.chains,
            cores=self.sampler.cores,
            draws=self.sampler.draws,
            tune=self.sampler.tune,
            target_accept=self.sampler.target_accept,
            random_seed=self.config.seed,
            progressbar=False,
        )
        return self

    def predict(self, future: pd.DataFrame, level: float = LEVEL) -> pd.DataFrame:
        """Predict sales for the periods right after training."""
        return self._predictive(future[DATE], self._inputs(future), True, level)

    def fitted_values(self, level: float = LEVEL) -> pd.DataFrame:
        """Sales that the model would have expected in each training period."""
        data = self.idata["constant_data"].to_dataset()
        controls = data["control_data"].transpose("date", "control").to_pandas()
        inputs = pd.concat(
            [
                pd.DataFrame({DATE: pd.to_datetime(data["date"].to_numpy())}),
                self.training_spend(),
                controls.reset_index(drop=True),
            ],
            axis=1,
        )
        return self._predictive(inputs[DATE], inputs, False, level)

    def _predictive(
        self, dates: pd.Series, inputs: pd.DataFrame, after_training: bool, level: float
    ) -> pd.DataFrame:
        draws = self._sales_draws(inputs, after_training)
        rows = [interval(column, level) for column in draws.T]
        out = pd.DataFrame(rows, columns=["media", "minimo", "maximo"])
        out.insert(0, DATE, dates.to_numpy())
        return out

    def predictive_draws(self, future: pd.DataFrame) -> Array:
        """Draws of the sales of the periods right after training, as draws × periods."""
        return self._sales_draws(self._inputs(future), True)

    def _sales_draws(self, inputs: pd.DataFrame, after_training: bool) -> Array:
        samples = self._fitted().sample_posterior_predictive(
            inputs,
            include_last_observations=after_training,
            extend_idata=False,
            random_seed=self.config.seed,
            progressbar=False,
        )
        draws = samples["y"].transpose("date", ...).to_numpy().reshape(len(inputs), -1)
        return np.asarray(draws.T * self._sales_scale(), dtype=float)

    def sampling_quality(self) -> dict[str, float]:
        """Worst ``rhat`` and ``ess`` of the parameters, and number of ``divergences``."""
        posterior = self.idata["posterior"].to_dataset()
        prefixes = ("adstock_", "saturation_", "gamma_control", "gamma_fourier")
        names = [str(v) for v in posterior.data_vars if str(v).startswith(prefixes)]
        chosen = posterior[[*names, "intercept_contribution", "y_sigma"]]
        return {
            "rhat": float(az.rhat(chosen).max().to_dataarray().max()),
            "ess": float(az.ess(chosen).min().to_dataarray().min()),
            "divergences": float(self.idata["sample_stats"]["diverging"].sum()),
        }

    def control_draws(self) -> dict[str, Array]:
        """Draws of the sales per period at the highest value of each non-media variable."""
        draws = self.idata["posterior"]["gamma_control"].transpose("control", ...)
        values = draws.to_numpy().reshape(draws.sizes["control"], -1) * self._sales_scale()
        return dict(zip(map(str, draws["control"].to_numpy()), values, strict=True))

    def control_effects(self, level: float = LEVEL) -> pd.DataFrame:
        """Sales per period at the highest value of each non-media variable."""
        draws = self.control_draws()
        out = pd.DataFrame(
            [interval(row, level) for row in draws.values()],
            columns=["media", "minimo", "maximo"],
        )
        out.insert(0, "variable", list(draws))
        return out

    def media_draws(self, spend: pd.DataFrame | None = None) -> Array:
        """Sales caused by each channel under a spend plan (see ``BaseMMM``)."""
        plan = self.training_spend() if spend is None else spend[self.channels]
        maxima = self.training_spend().max()
        posterior = self._parameters()
        window = self.config.adstock_window
        out = np.empty((len(posterior["beta"]), len(plan), len(self.channels)))
        for j, channel in enumerate(self.config.channels):
            x = plan[channel.name].to_numpy(dtype=float) / maxima[channel.name]
            for i in range(len(out)):
                if channel.adstock == "weibull":
                    weights = weibull_weights(posterior["lam"][i, j], posterior["k"][i, j], window)
                else:
                    weights = geometric_weights(posterior["alpha"][i, j], window)
                out[i, :, j] = adstock(x, weights)
        kappa, slope = posterior["kappa"][:, None, :], posterior["slope"][:, None, :]
        share = saturate(self.config.saturation, out, kappa, slope)
        effect = posterior["beta"][:, None, :] * share
        return np.asarray(effect * self._sales_scale(), dtype=float)

    def steady_draws(self, spend: Array) -> Array:
        """Sales per period of each channel if its spend stays constant (see ``BaseMMM``)."""
        scaled = spend[None] / self.training_spend().max().to_numpy()
        posterior = self._parameters()
        kappa, slope = posterior["kappa"][:, None, :], posterior["slope"][:, None, :]
        share = saturate(self.config.saturation, scaled, kappa, slope)
        return np.asarray(posterior["beta"][:, None, :] * share * self._sales_scale(), dtype=float)

    def carryover_draws(self) -> Array:
        """Share of the effect that arrives in each period, as draws × channels × periods."""
        posterior, window = self._parameters(), self.config.adstock_window
        out = np.empty((len(posterior["beta"]), len(self.channels), window))
        for j, channel in enumerate(self.config.channels):
            for i in range(len(out)):
                if channel.adstock == "weibull":
                    out[i, j] = weibull_weights(
                        posterior["lam"][i, j], posterior["k"][i, j], window
                    )
                else:
                    out[i, j] = geometric_weights(posterior["alpha"][i, j], window)
        return out

    def contributions(self, level: float = LEVEL) -> pd.DataFrame:
        """Sales attributed to each channel and to the baseline in training."""
        by_channel = self.media_draws().sum(axis=1)
        sales = self._total_sales()
        # What the channels do not explain, so that the parts add up to real sales.
        parts = np.column_stack([by_channel, sales - by_channel.sum(axis=1)])
        rows = [interval(column, level) for column in parts.T]
        out = pd.DataFrame(rows, columns=["media", "minimo", "maximo"])
        out.insert(0, "canal", [*self.channels, BASELINE])
        out["porcentaje"] = out["media"] / sales
        return out

    def roas_draws(self, increase: float = 0.01) -> tuple[Array, Array]:
        """Draws of average and marginal ROAS, with one column per channel."""
        spend = self.training_spend()
        total = spend.sum().to_numpy()
        now = self.media_draws().sum(axis=1)
        more = self.media_draws(spend * (1 + increase)).sum(axis=1)
        return now / total, (more - now) / (increase * total)

    def roas(self, level: float = LEVEL) -> pd.DataFrame:
        """Average ROAS and ROAS of an extra 1 % of spend, by channel."""
        frames = []
        for name, draws in zip(("roas", "roas_marginal"), self.roas_draws(), strict=True):
            columns = [name, f"{name}_minimo", f"{name}_maximo"]
            frames.append(pd.DataFrame([interval(d, level) for d in draws.T], columns=columns))
        out = pd.concat(frames, axis=1)
        out.insert(0, "canal", self.channels)
        return out

    def response_curves(
        self, multipliers: Array | None = None, level: float = LEVEL
    ) -> pd.DataFrame:
        """Sales per period as constant spend varies, by channel.

        Args:
            multipliers: Spend as a multiple of the channel's average.
            level: Probability inside the interval.

        Returns:
            Long table. ``observado`` is false beyond the highest spend seen in training,
            where the curve is an extrapolation.
        """
        steps = np.linspace(0, 2, 21) if multipliers is None else multipliers
        spend = self.training_spend()
        amounts = steps[:, None] * spend.mean().to_numpy()
        sales = self.steady_draws(amounts)
        rows = []
        for j, channel in enumerate(self.channels):
            for i, amount in enumerate(amounts[:, j]):
                seen = bool(amount <= spend[channel].max())
                rows.append((channel, float(amount), *interval(sales[:, i, j], level), seen))
        columns = ["canal", "gasto", "ventas", "minimo", "maximo", "observado"]
        return pd.DataFrame(rows, columns=columns)

    def save(self, folder: Path) -> None:
        """Write the fitted model to a folder."""
        engine = self._fitted()
        folder.mkdir(parents=True, exist_ok=True)
        engine.save(str(folder / "model.nc"))
        self.training_spend().to_csv(folder / "spend.csv", index=False)
        assert self._design is not None
        settings = {
            "config": self.config.model_dump(mode="json"),
            "priors": self.priors,
            "limit_media": self._limit_media,
            "yearly_terms": self.yearly_terms,
            "sampler": vars(self.sampler),
            "design": self._design.to_dict(),
        }
        (folder / "model.json").write_text(json.dumps(settings, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, folder: Path) -> Self:
        """Read a model written by ``save``."""
        settings = json.loads((folder / "model.json").read_text(encoding="utf-8"))
        model = cls(
            ClientConfig.model_validate(settings["config"]),
            settings["priors"],
            SamplerSettings(**settings["sampler"]),
            settings["yearly_terms"],
        )
        model._design = Design.from_dict(settings["design"])
        model._spend = pd.read_csv(folder / "spend.csv")
        # Runs saved before the limit existed do not mention it.
        model._limit_media = settings.get("limit_media", False)
        model._engine = model._engine_class().load(str(folder / "model.nc"))
        return model

    def _engine_class(self) -> Any:
        return CappedMMM if self._limit_media else MMM

    def _fitted(self) -> Any:
        if self._engine is None:
            raise RuntimeError("El modelo no está ajustado. Ejecuta antes «fit»")
        return self._engine

    def training_spend(self) -> pd.DataFrame:
        """Spend per period seen in training, with one column per channel."""
        self._fitted()
        assert self._spend is not None
        return self._spend

    def _spend_of(self, table: pd.DataFrame) -> pd.DataFrame:
        columns = {media_column(channel, SPEND): channel for channel in self.channels}
        return table[list(columns)].rename(columns=columns).astype(float).reset_index(drop=True)

    def _inputs(self, table: pd.DataFrame) -> pd.DataFrame:
        assert self._design is not None
        controls = self._design.transform(table).reset_index(drop=True)
        dates = table[DATE].reset_index(drop=True)
        return pd.concat([dates, self._spend_of(table), controls], axis=1)

    def _curve(self, priors: dict[str, Any]) -> Any:
        """Saturation of the engine. The S-shaped Hill is used only if its slope has a prior."""
        if self.config.saturation == "logistic":
            return HalfLogistic(priors={k: v for k, v in priors.items() if k != "slope"})
        if priors and "slope" not in priors:
            return ConcaveHill(priors=priors)
        return HillSaturation(priors=priors)

    def _with_small_dips(self, model: dict[str, Any]) -> dict[str, Any]:
        """Expect the weeks around a promotion to lose little, unless the data insist.

        With the prior of the other factors, a few promotions a year are not enough and the
        dips came out far too deep in the synthetic shops.
        """
        assert self._design is not None
        if not self._design.dips or not model:
            return model
        sides = (f"_{BEFORE}", f"_{AFTER}")
        around = {f"{name}{side}" for name in self._design.dips for side in sides}
        sigma = [DIP_SIGMA if name in around else FACTOR_SIGMA for name in self._design.columns]
        values = xr.DataArray(np.array(sigma), dims=("control",))
        return {**model, "gamma_control": Prior("Normal", mu=0, sigma=values, dims="control")}

    def _lift_tests(self) -> pd.DataFrame:
        """Experiments with the column names of the engine."""
        names = {
            "spend": "x",
            "spend_change": "delta_x",
            "sales_change": "delta_y",
            "sales_error": "sigma",
        }
        rows = [
            experiment.model_dump()
            for experiment in self.config.experiments
            if experiment.channel != ALL_CHANNELS
        ]
        return pd.DataFrame(rows).rename(columns=names)

    def _add_total_tests(self, best: float) -> None:
        """Experiments with all the channels at once, split as the spend of the last quarter."""
        spend = self.training_spend()
        recent = spend.tail(91 if self.config.frequency == "daily" else 13).sum()
        for i, test in enumerate(self.config.experiments):
            if test.channel != ALL_CHANNELS:
                continue
            before = (test.spend * recent / recent.sum() / spend.max()).to_numpy(dtype=float)
            after = before * (1 + test.spend_change / test.spend)
            add_total_measure(
                self._engine,
                f"total_test_{i}",
                before,
                after,
                test.sales_change / best,
                test.sales_error / best,
            )

    def _sales_scale(self) -> float:
        return float(self._fitted().scalers["_target"])

    def _total_sales(self) -> float:
        return float(self.idata["constant_data"]["target_data"].sum())

    def _parameters(self) -> dict[str, Array]:
        """Posterior draws by parameter, with one row per draw and one column per channel."""
        posterior = self.idata["posterior"]
        count = posterior.sizes["chain"] * posterior.sizes["draw"]
        out: dict[str, Array] = {}
        for prefix, names in (
            ("adstock", ("alpha", "lam", "k")),
            ("saturation", ("slope", "kappa", "beta")),
        ):
            for name in names:
                variable = f"{prefix}_{name}"
                if variable not in posterior:  # curves without slope
                    out[name] = np.ones((count, len(self.channels)))
                    continue
                draws = posterior[variable].sel(channel=self.channels)
                out[name] = (
                    draws.transpose("chain", "draw", "channel").to_numpy().reshape(count, -1)
                )
        return out
