"""The exam: fails if the final model does not recover the truth of the reference shop."""

import pytest

from mmm.evaluation.checks import passes, sampling_checks
from mmm.evaluation.recovery import recovery, recovery_failures
from mmm.models.pymc_marketing_model import PyMCMarketingMMM
from mmm.synthetic import generate


@pytest.mark.slow
def test_synthetic_truth_is_recovered() -> None:
    shop = generate("base", seed=42)
    model = PyMCMarketingMMM(shop.config).fit(shop.table)

    assert passes(sampling_checks(model))
    assert recovery_failures(recovery(model, shop)) == []
