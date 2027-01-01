"""Joins the page of the application and its recorded answers in one file, to publish it.

python tools/build_demo.py OUT.html
"""

import base64
import json
import re
import sys
from pathlib import Path

DEMO = Path(__file__).parent / "demo"
STATIC = Path(__file__).parents[1] / "src" / "mmm" / "web" / "static"
# In the order in which they need each other.
MODULES = ("core", "charts", "screens", "calendar", "shop", "guides", "sources", "app")
ABOUT = (
    "Versión de prueba de una aplicación de Marketing Mix Model: mide cuánto vende cada canal "
    "de publicidad y prueba repartos de presupuesto. Se recorren las pantallas de clientes, "
    "datos, cálculo, resultados y presupuesto con una tienda inventada. Fondo oscuro, paneles "
    "redondeados y un color por canal."
)


def styles(name: str) -> str:
    """Style sheet with everything that it loads inside."""

    def font(match: re.Match[str]) -> str:
        data = base64.b64encode((STATIC / match[1]).read_bytes()).decode()
        return f'url("data:font/woff2;base64,{data}")'

    text = (STATIC / name).read_text(encoding="utf-8")
    text = re.sub(r'@import url\("/static/(.+?)"\);', lambda match: styles(match[1]), text)
    return re.sub(r'url\("/static/(.+?\.woff2)"\)', font, text)


def build() -> str:
    """Whole page."""
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    # One module: what one file asks of another is already there.
    app = "\n".join((STATIC / f"{name}.js").read_text(encoding="utf-8") for name in MODULES)
    app = re.sub(r"^import .*?;\n", "", app, flags=re.M)
    app = re.sub(r"^export ", "", app, flags=re.M)
    icons = (STATIC / "icons.svg").read_text(encoding="utf-8")
    banner = (DEMO / "banner.html").read_text(encoding="utf-8")
    server = (DEMO / "server.js").read_text(encoding="utf-8")
    data = json.dumps(json.loads((DEMO / "data.json").read_text("utf-8")), ensure_ascii=False)
    css = styles("style.css") + (DEMO / "banner.css").read_text(encoding="utf-8")
    code = server + app.replace("/static/icons.svg#", "#icon-")
    parts = {
        r'<link rel="preload".*?>\n': "",
        r"</title>": f'</title>\n<meta name="claude:search" content="{ABOUT}">',
        r'<link rel="stylesheet".*?>': f"<style>\n{css}</style>",
        r'<header class="nav">': (
            f"{icons.replace('<svg ', '<svg hidden ').replace('id="', 'id="icon-')}\n"
            f'{banner}<header class="nav">'
        ),
        r'<script type="module".*?></script>': (
            f'<script type="application/json" id="data">{data.replace("<", "\\u003c")}</script>\n'
            f'<script type="text/plain" id="look">{styles("report.css")}</script>\n'
            f'<script type="module">\n{code}</script>'
        ),
    }
    for pattern, new in parts.items():
        page, times = re.subn(pattern, lambda _, new=new: new, page, count=1)
        assert times == 1, pattern
    assert "/static/" not in page.replace("/static/report.css", "")
    return page


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.write_text(build(), encoding="utf-8")
    print(f"{out}: {out.stat().st_size // 1000} KB")
