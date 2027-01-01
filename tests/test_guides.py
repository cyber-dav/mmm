"""The sample files of the upload screen must be files that the application understands."""

import re
from pathlib import Path

import pytest

from mmm.config import SourceConfig
from mmm.ingest.extras import KINDS, complete, recognise
from mmm.ingest.platforms import describe_spend, read_export
from mmm.web.forms import guess_roles

TEXT = (Path(__file__).parents[1] / "src/mmm/web/static/guides.js").read_text(encoding="utf-8")
SAMPLES = dict(re.findall(r'^  (\w+): \{$.*?^    sample: "(.*?)",$', TEXT, re.M | re.S))


def test_every_file_has_a_guide() -> None:
    assert set(SAMPLES) == {"sales", "meta_ads", "google_ads", "spend", *KINDS}


def test_the_sales_sample_is_recognised() -> None:
    kinds = {role.kind for role in guess_roles(SAMPLES["sales"].split("\\n")[0].split(","))}
    assert {"fecha", "ventas", "bruto", "descuento"} <= kinds


@pytest.mark.parametrize("kind", KINDS)
def test_the_samples_of_additional_files_are_recognised(kind: str) -> None:
    header = SAMPLES[kind].split("\\n")[0].split(",")
    assert complete(kind, set(recognise(kind, header).values()))  # type: ignore[arg-type]


@pytest.mark.parametrize("platform", ["meta_ads", "google_ads"])
def test_the_samples_of_the_platforms_are_read(tmp_path: Path, platform: str) -> None:
    path = tmp_path / "sample.csv"
    path.write_text(SAMPLES[platform].replace("\\n", "\n"), encoding="utf-8")
    source = SourceConfig(platform=platform, file=path.name, channel="a")  # type: ignore[arg-type]
    assert len(read_export(path, source, "EUR", weekly=False)) > 0


def test_the_sample_of_the_other_channels_is_read(tmp_path: Path) -> None:
    path = tmp_path / "sample.csv"
    path.write_text(SAMPLES["spend"].replace("\\n", "\n"), encoding="utf-8")
    _, columns, currency = describe_spend(path)
    source = SourceConfig(platform="other", file=path.name, channel="tiktok", columns=columns)
    assert currency == "EUR"
    assert read_export(path, source, "EUR", weekly=False)["gasto"].tolist() == [42.30, 39.85]
