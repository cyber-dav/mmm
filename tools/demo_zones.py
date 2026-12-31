"""Zones of the invented shop, with a test that has already been carried out."""

import datetime as dt

import numpy as np
import pandas as pd

from mmm.ingest.zones import zone_key
from mmm.synthetic.zones import SpendChange, generate_zones

NAMES = [
    *("Madrid", "Barcelona", "Valencia", "Sevilla", "Málaga", "Alicante", "Vizcaya"),
    *("Zaragoza", "Murcia", "A Coruña", "Asturias", "Cádiz", "Baleares", "Granada"),
    *("Las Palmas", "Tenerife", "Pontevedra", "Valladolid", "Navarra", "Toledo"),
]
CHANNELS = {"meta_ads": "Meta", "youtube": "YouTube", "tiktok": "TikTok"}
# Meta was switched off in some zones from the week 142.
OFF = (3, 5, 7, 9, 12, 14, 17)
FIRST, WEEKS = 142, 7
START = dt.date(2023, 1, 2) + dt.timedelta(weeks=FIRST)
TEST = {
    "channel": "meta_ads",
    "design": "apagar",
    "changed": [zone_key(NAMES[i]) for i in OFF],
    "start": str(START),
    "end": str(START + dt.timedelta(weeks=WEEKS, days=-1)),
}


def zone_files() -> dict[str, bytes]:
    """Sales by zone and spend by zone of the invented shop, as files to upload."""
    change = SpendChange("meta_ads", [f"zona_{i:02d}" for i in OFF], 0.0, FIRST, WEEKS)
    daily = generate_zones("base", 42, changes=[change]).daily
    zone = daily["zona"].map(dict(zip(sorted(daily["zona"].unique()), NAMES, strict=True)))
    day = daily["fecha"].dt.strftime("%Y-%m-%d")
    sales = pd.DataFrame({"fecha": day, "zona": zone, "ventas": np.round(daily["ventas"], 2)})
    spend = pd.concat(
        pd.DataFrame(
            {
                "fecha": day,
                "zona": zone,
                "canal": name,
                "gasto": np.round(daily[f"{channel}_gasto"], 2),
            }
        )
        for channel, name in CHANNELS.items()
    )
    return {
        "regions": sales.to_csv(index=False).encode(),
        "region_spend": spend.to_csv(index=False).encode(),
    }
