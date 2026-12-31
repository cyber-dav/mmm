"""Region names, which every platform writes in its own way."""

import re
import unicodedata

from mmm.ingest.schema import NO_ZONE

UNKNOWN = {
    "", "unknown", "desconocido", "desconocida", "not_set", "none", "null", "otros", "other",
    "sin_especificar", "unspecified", "no_disponible", "n_a", "sin_zona",
}  # fmt: skip
# Words that say what kind of place it is, not which one.
KIND = re.compile(
    r"^(?:(?:departamento|provincia|department|province|state|estado) (?:del|de|of)? ?)"
    r"|(?: (?:department|province|state|departamento))$"
)
# Names that do not end up the same after removing accents and kinds of place.
SAME = {
    "bogota_d_c": "bogota",
    "bogota_dc": "bogota",
    "bogota_distrito_capital": "bogota",
    "distrito_capital_de_bogota": "bogota",
    "distrito_capital": "bogota",
    "capital_district": "bogota",
    "norte_de_santander_department": "norte_de_santander",
    "san_andres_providencia_y_santa_catalina": "san_andres_y_providencia",
    "san_andres": "san_andres_y_providencia",
    "archipelago_of_san_andres_providencia_and_santa_catalina": "san_andres_y_providencia",
    "san_andres_and_providencia": "san_andres_y_providencia",
}


def zone_key(name: str) -> str:
    """Same identifier for a region however the source writes it.

    ``Antioquia``, ``Antioquia Department`` and ``Antioquia, Colombia`` give ``antioquia``.
    Rows without a known region give ``sin_zona``.
    """
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower().strip()
    if _joined(plain) in SAME:
        return SAME[_joined(plain)]
    # Google adds the country at the end, as in "Bogota, Colombia".
    head = plain.split(",")[0].strip()
    place = _joined(KIND.sub("", head).strip())
    if place in UNKNOWN:
        return NO_ZONE
    return SAME.get(place, place)


def _joined(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text).strip("_")
