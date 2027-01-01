"""Reading of the campaigns by email."""

import numpy as np
import pandas as pd
import pytest

from mmm.evaluation.email import email_reading
from mmm.ingest.schema import EMAIL_VALUE, EMAILS, SALES


class OnlyControls:
    """What the reading needs from a model."""

    def __init__(self, draws: dict[str, np.ndarray]) -> None:
        self.draws = draws

    def control_draws(self) -> dict[str, np.ndarray]:
        return self.draws


@pytest.fixture
def table() -> pd.DataFrame:
    rng = np.random.default_rng(5)
    promotion = np.where(rng.random(80) < 0.2, 0.2, 0.0)
    sent = rng.integers(1, 4, 80) * 1000.0
    return pd.DataFrame({SALES: 10_000.0, EMAILS: sent, "promocion": promotion})


def test_sales_add_up_over_the_period(table: pd.DataFrame) -> None:
    found = email_reading(OnlyControls({EMAILS: np.full(50, 300.0)}), table)  # type: ignore[arg-type]
    assert found is not None
    assert found["ventas"] == pytest.approx(300 * table[EMAILS].sum() / table[EMAILS].max())
    assert found["porcentaje"] == pytest.approx(found["ventas"] / 800_000)
    assert found["fiable"] and found["atribuidas"] is None


def test_emails_sent_only_in_promotions_are_not_reliable(table: pd.DataFrame) -> None:
    together = table.assign(
        **{EMAILS: 5000.0 * (table["promocion"] > 0), EMAIL_VALUE: 10.0},
    )
    found = email_reading(OnlyControls({EMAILS: np.full(50, 300.0)}), together)  # type: ignore[arg-type]
    assert found is not None
    assert not found["fiable"]
    assert found["atribuidas"] == 800


def test_no_reading_without_emails(table: pd.DataFrame) -> None:
    assert email_reading(OnlyControls({}), table) is None  # type: ignore[arg-type]
