"""What the campaigns by email sold, for the screens and the report."""

from typing import Any

from mmm.evaluation.email import email_reading
from mmm.models.pymc_marketing_model import PyMCMarketingMMM
from mmm.runs import EMAIL, Run


def email_facts(run: Run, model: PyMCMarketingMMM) -> dict[str, Any] | None:
    """What the campaigns by email sold. Worked out if the run is from before this existed."""
    if (run.folder / EMAIL).is_file():
        return dict(run.read_json(EMAIL))
    return email_reading(model, run.dataset().table)
