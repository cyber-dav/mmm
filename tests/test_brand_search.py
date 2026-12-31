import pandas as pd
import pytest

from mmm.ingest.validation import validate
from mmm.synthetic.brand_search import BRAND, DISCOVERY, GENERIC, VARIANTS, generate_brand_shop


@pytest.mark.parametrize("variant", list(VARIANTS))
def test_shop_is_valid_and_repeatable(variant: str) -> None:
    shop = generate_brand_shop(variant, 1)
    pd.testing.assert_frame_equal(shop.table, generate_brand_shop(variant, 1).table)
    assert (shop.table["ventas"] > 0).all()
    assert not [i for i in validate(shop.table, shop.config) if i.level == "error"]


def test_searches_add_to_discovery_ads_only_when_there_is_a_halo() -> None:
    halo, plain = generate_brand_shop("halo", 1), generate_brand_shop("no_halo", 1)
    for channel in DISCOVERY:
        # Half of the direct sales through searches, plus what the brand ads get from them.
        assert halo.total[channel.name] > 1.5 * halo.direct[channel.name]
        assert plain.total[channel.name] == pytest.approx(plain.direct[channel.name])
    for name in (BRAND, GENERIC):
        assert halo.total[name] == pytest.approx(halo.direct[name])
