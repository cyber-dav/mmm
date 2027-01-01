"""Numbers and names as a Spanish reader expects them."""

NAMES = {
    "meta_ads": "Meta",
    "google_ads": "Google",
    "google_marca": "Google de marca",
    "google_generica": "Google genérico",
    "demand_gen": "Demand Gen",
    "youtube": "YouTube",
    "tiktok": "TikTok",
    "pinterest": "Pinterest",
    "microsoft_ads": "Microsoft Ads",
    "linkedin": "LinkedIn",
    "influencers": "Influencers",
    "amazon_dsp": "Amazon DSP",
    "email": "Email",
    "search_console": "Google Search Console",
    "correos_enviados": "Campañas de email",
    "black_friday": "Black Friday",
    "promocion": "Promoción",
    "sin_stock": "Falta de stock",
    "organico_visitas": "Visitas orgánicas",
    "base": "Sin publicidad de pago",
}
SYMBOLS = {"EUR": "€", "USD": "$", "GBP": "£"}


def channel_name(name: str) -> str:
    """Readable name of a channel or variable."""
    return NAMES.get(name, name.replace("_", " ").capitalize())


def number(value: float, decimals: int = 0) -> str:
    """Number with a dot for thousands and a comma for decimals."""
    text = f"{value:,.{decimals}f}"
    if float(text.replace(",", "")) == 0:
        text = text.lstrip("-")
    return text.translate(str.maketrans(",.", ".,"))


def compact(value: float) -> str:
    """Short number for axes: 1500 becomes 1,5 mil."""
    for size, unit in ((1e6, " M"), (1e3, " mil")):
        if abs(value) >= size:
            digits = 0 if abs(value / size) >= 100 or float(value / size).is_integer() else 1
            return number(value / size, digits) + unit
    return number(value, 0 if float(value).is_integer() else 1)


def money(value: float, currency: str) -> str:
    """Amount rounded to three figures, since the estimates are not more precise."""
    digits = len(str(int(abs(value))))
    rounded = round(value, min(3 - digits, 0))
    return f"{number(rounded)} {SYMBOLS.get(currency, currency)}"


def percent(value: float, decimals: int = 0) -> str:
    """Share as a percentage."""
    return f"{number(100 * value, decimals)} %"


def span(low: str, high: str) -> str:
    """Two formatted ends, with the unit only once: ``22 a 46 %``."""
    if low == high:
        return low
    number_, _, unit = low.rpartition(" ")
    return f"{number_ if number_ and high.endswith(f' {unit}') else low} a {high}"


def brief(mid: str, low: str, high: str) -> str:
    """Best estimate and its range, for tables: ``32 % (22 a 46 %)``."""
    return mid if low == high else f"{mid} ({span(low, high)})"


def estimate(mid: str, low: str, high: str) -> str:
    """Best estimate and its range, for sentences."""
    return mid if low == high else f"{mid}, con un rango de {span(low, high)}"
