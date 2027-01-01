"""The model wrapper. One quick fit is shared: it checks the plumbing, not the accuracy."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from mmm.config import ALL_CHANNELS, ChannelConfig, ClientConfig, ExperimentConfig
from mmm.features.design import SHARED
from mmm.ingest.schema import DataError
from mmm.models.base import interval
from mmm.models.priors import PRIOR_SETS
from mmm.models.pymc_marketing_model import BASELINE, PyMCMarketingMMM, SamplerSettings
from mmm.synthetic import SyntheticData, generate

QUICK = SamplerSettings(chains=2, cores=2, draws=100, tune=200, target_accept=0.8)
TRAIN = 143


@pytest.fixture(scope="module")
def shop() -> SyntheticData:
    return generate("base")


@pytest.fixture(scope="module")
def model(shop: SyntheticData) -> PyMCMarketingMMM:
    return PyMCMarketingMMM(shop.config, sampler=QUICK).fit(shop.table.iloc[:TRAIN])


def test_media_draws_match_the_engine(model: PyMCMarketingMMM) -> None:
    engine = model.idata["posterior"]["channel_contribution"].sel(channel=model.channels)
    ours = model.media_draws()
    theirs = engine.transpose("chain", "draw", "date", "channel").to_numpy().reshape(ours.shape)

    np.testing.assert_allclose(ours, theirs * model._sales_scale(), rtol=1e-6)


def test_contributions_add_up_to_real_sales(model: PyMCMarketingMMM, shop: SyntheticData) -> None:
    parts = model.contributions()

    assert parts["canal"].tolist() == [*model.channels, BASELINE]
    assert parts["media"].sum() == pytest.approx(shop.table["ventas"].iloc[:TRAIN].sum())
    assert parts["porcentaje"].sum() == pytest.approx(1)
    assert (parts["minimo"] <= parts["maximo"]).all()


def test_roas_is_contribution_over_spend(model: PyMCMarketingMMM, shop: SyntheticData) -> None:
    roas = model.roas().set_index("canal")
    parts = model.contributions().set_index("canal")
    spend = shop.table["meta_ads_gasto"].iloc[:TRAIN].sum()

    assert roas.loc["meta_ads", "roas"] == pytest.approx(parts.loc["meta_ads", "media"] / spend)
    assert (roas[["roas", "roas_marginal"]] > 0).all().all()


def test_curves_start_at_zero_and_flag_extrapolation(model: PyMCMarketingMMM) -> None:
    curves = model.response_curves(np.array([0.0, 1.0, 50.0]))

    for _, curve in curves.groupby("canal"):
        assert curve["ventas"].iloc[0] == 0
        assert curve["ventas"].is_monotonic_increasing
        assert curve["observado"].tolist() == [True, True, False]


def test_steady_sales_match_a_long_constant_plan(model: PyMCMarketingMMM) -> None:
    spend = model.training_spend().mean()
    plan = pd.DataFrame([spend] * 20)

    np.testing.assert_allclose(
        model.steady_draws(spend.to_numpy()[None])[:, 0], model.media_draws(plan)[:, -1]
    )


def test_diagnostics_come_from_the_training_period(
    model: PyMCMarketingMMM, shop: SyntheticData
) -> None:
    fitted = model.fitted_values()
    sales = shop.table["ventas"].iloc[:TRAIN]

    assert np.corrcoef(fitted["media"], sales)[0, 1] > 0.9
    assert set(model.sampling_quality()) == {"rhat", "ess", "divergences"}
    effects = model.control_effects().set_index("variable")
    assert effects.loc["black_friday", "minimo"] > 0


def test_prediction_survives_saving(
    model: PyMCMarketingMMM, shop: SyntheticData, tmp_path: Path
) -> None:
    future = shop.table.iloc[TRAIN:]
    predicted = model.predict(future)
    model.save(tmp_path / "run")
    loaded = PyMCMarketingMMM.load(tmp_path / "run")

    assert "media_cap" in loaded._engine.model.named_vars
    assert len(predicted) == len(future)
    np.testing.assert_allclose(loaded.predict(future)["media"], predicted["media"])
    np.testing.assert_allclose(loaded.media_draws(), model.media_draws())
    assert loaded.config == model.config


@pytest.mark.slow
def test_shared_demand_is_a_factor_and_survives_saving(shop: SyntheticData, tmp_path: Path) -> None:
    config = shop.config.model_copy(update={"shared_demand": True})
    model = PyMCMarketingMMM(config, sampler=QUICK).fit(shop.table.iloc[:TRAIN])
    future = shop.table.iloc[TRAIN:]
    model.save(tmp_path / "run")
    loaded = PyMCMarketingMMM.load(tmp_path / "run")

    assert SHARED in set(model.control_effects()["variable"])
    np.testing.assert_allclose(loaded.predict(future)["media"], model.predict(future)["media"])


@pytest.mark.slow
@pytest.mark.parametrize(
    ("saturation", "priors"),
    [("logistic", "roas_halfnormal"), ("hill", "roas_halfnormal"), ("hill", "roas_lognormal")],
)
def test_every_curve_matches_the_engine(
    shop: SyntheticData, saturation: str, priors: str, tmp_path: Path
) -> None:
    config = shop.config.model_copy(update={"saturation": saturation})
    model = PyMCMarketingMMM(config, priors, QUICK).fit(shop.table)

    test_media_draws_match_the_engine(model)
    model.save(tmp_path)
    loaded = PyMCMarketingMMM.load(tmp_path)
    np.testing.assert_allclose(loaded.media_draws(), model.media_draws())


@pytest.mark.slow
def test_an_experiment_pulls_the_estimate_towards_it(shop: SyntheticData) -> None:
    config = shop.config.model_copy(
        update={
            "experiments": [
                ExperimentConfig(
                    channel="tiktok",
                    spend=1800,
                    spend_change=-1800,
                    sales_change=-500,
                    sales_error=100,
                )
            ]
        }
    )
    model = PyMCMarketingMMM(config, sampler=QUICK).fit(shop.table)
    curve = model.response_curves(np.array([1800 / shop.table["tiktok_gasto"].mean()]))

    measured = curve.set_index("canal").loc["tiktok", "ventas"]
    assert measured == pytest.approx(500, abs=200)


@pytest.mark.slow
def test_a_test_of_all_the_channels_pulls_their_total(shop: SyntheticData, tmp_path: Path) -> None:
    spend = float(shop.table[[f"{c}_gasto" for c in shop.config.channel_names]].sum(axis=1).mean())
    test = ExperimentConfig(
        channel=ALL_CHANNELS,
        spend=spend,
        spend_change=-spend,
        sales_change=-10_000,
        sales_error=500,
    )
    config = shop.config.model_copy(update={"experiments": [test]})
    model = PyMCMarketingMMM(config, sampler=QUICK).fit(shop.table)
    usual = model.training_spend().tail(13).sum()
    plan = (usual / usual.sum() * spend).to_numpy(dtype=float)[None]

    assert model.steady_draws(plan).sum(axis=2).mean() == pytest.approx(10_000, abs=1_000)
    model.save(tmp_path)
    loaded = PyMCMarketingMMM.load(tmp_path)
    np.testing.assert_allclose(loaded.media_draws(), model.media_draws())


def test_problems_are_explained_before_fitting(shop: SyntheticData) -> None:
    model = PyMCMarketingMMM(shop.config)

    with pytest.raises(RuntimeError, match="no está ajustado"):
        model.roas()
    with pytest.raises(DataError, match="tiktok"):
        model.fit(shop.table.assign(tiktok_gasto=0.0))
    with pytest.raises(DataError, match="zona"):
        model.fit(shop.table.assign(geo="ES"))
    with pytest.raises(ValueError, match="priors desconocido"):
        PyMCMarketingMMM(shop.config, priors="inventado")


def test_experiments_are_validated() -> None:
    result = {"spend": 100, "spend_change": 50, "sales_change": 80, "sales_error": 20}
    channels = [{"name": "meta_ads"}]

    with pytest.raises(ValueError, match="canal sin definir"):
        ClientConfig.model_validate(
            {"client": "a", "channels": channels, "experiments": [{"channel": "x", **result}]}
        )
    with pytest.raises(ValueError, match="spend_change"):
        ExperimentConfig.model_validate({"channel": "meta_ads", **result, "spend_change": -200})


def test_interval_is_central() -> None:
    mean, low, high = interval(np.arange(101, dtype=float))

    assert (mean, low, high) == pytest.approx((50, 5, 95))


def test_each_channel_starts_from_its_own_roas(shop: SyntheticData) -> None:
    channels = [*shop.config.channels[:-1], ChannelConfig(name="demand_gen")]
    config = shop.config.model_copy(update={"channels": channels})
    table = shop.table.rename(columns={"tiktok_gasto": "demand_gen_gasto"})
    new, wide = (PRIOR_SETS[name](table, config) for name in ("roas_by_channel", "roas_wide"))
    beta, before = (chosen.saturation["beta"].parameters for chosen in (new, wide))

    ratio = np.exp((beta["mu"] - before["mu"]).to_numpy())
    np.testing.assert_allclose(ratio, [1, 2 / 3, 2 / 3, 1])
    # Channels without a published figure keep the previous start.
    np.testing.assert_allclose(beta["sigma"], [1, 1, 1, 1.2])
    assert new.limit_media and not wide.limit_media


def test_the_limit_on_media_is_part_of_the_model(model: PyMCMarketingMMM) -> None:
    assert model.priors == "roas_by_channel"
    assert "media_cap" in model._engine.model.named_vars
