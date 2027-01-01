"""Calendar of low and high fortnights."""

import datetime as dt
import json

import numpy as np
import pandas as pd
import pytest

from mmm.ingest.schema import DataError
from mmm.optimization.pulses import BLOCK, WEEKS, plan_pulses

CHANNELS = ["meta_ads", "google_ads", "youtube", "tiktok"]


@pytest.fixture
def spend() -> pd.DataFrame:
    rng = np.random.default_rng(3)
    return pd.DataFrame(rng.uniform(500, 1500, (60, 4)), columns=CHANNELS)


def test_each_channel_spends_the_same_as_usual(spend: pd.DataFrame) -> None:
    plan = plan_pulses(spend, dt.date(2026, 1, 4))
    table = pd.DataFrame(plan.rows)[CHANNELS]
    assert len(table) == WEEKS // BLOCK
    for channel in CHANNELS:
        assert table[channel].mean() == pytest.approx(spend[channel].tail(13).mean())
        assert (table[channel] < plan.usual[channel]).sum() == len(table) / 2


def test_channels_do_not_move_together(spend: pd.DataFrame) -> None:
    table = pd.DataFrame(plan_pulses(spend, dt.date(2026, 1, 4)).rows)[CHANNELS]
    shared = table.corr().to_numpy()[np.triu_indices(4, 1)]
    assert np.abs(shared).max() < 0.5


def test_it_avoids_black_friday_and_christmas(spend: pd.DataFrame) -> None:
    plan = plan_pulses(spend, dt.date(2026, 10, 4))
    assert plan.start >= dt.date(2027, 1, 4)
    assert plan.start.weekday() == 0
    assert (plan.end - plan.start).days == WEEKS * 7 - 1


def test_it_can_be_saved_and_rejects_shops_without_spend(spend: pd.DataFrame) -> None:
    json.dumps(plan_pulses(spend, dt.date(2026, 1, 4), low=0.0).to_dict())
    with pytest.raises(DataError):
        plan_pulses(spend * 0, dt.date(2026, 1, 4))
    with pytest.raises(ValueError):
        plan_pulses(spend, dt.date(2026, 1, 4), low=1.0)
