"""Tables of a run as an Excel workbook, with the same figures as the screens."""

from collections.abc import Sequence
from io import BytesIO
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

from mmm.reporting.formats import number, percent

Cell = str | float | int | None
MONEY, RATIO, SHARE = "#,##0", "0.0", "0%"


def workbook(data: dict[str, Any]) -> bytes:
    """Write the tables of ``reporting.results``."""
    book = Workbook()
    del book[book.sheetnames[0]]
    currency, unit = data["currency"], data["unit"]
    _notes(book, data)
    channels = data["channels"]
    advised = [c for c in channels if c["advice"]]
    if advised:
        _sheet(
            book,
            "Qué hacer",
            [
                "Canal",
                "Consejo",
                f"Gasto por {unit} ({currency})",
                "Primer paso",
                "Hasta",
                "Seguridad",
                "Por qué",
            ],
            [
                [
                    c["name"],
                    c["advice"]["title"],
                    c["usual"],
                    c["advice"]["step"],
                    c["advice"]["target"],
                    c["advice"]["certainty"],
                    c["advice"]["why"],
                ]
                for c in advised
            ],
            [None, None, MONEY, MONEY, MONEY],
        )
    ranges = (("total", MONEY), ("share", SHARE), ("roas", RATIO), ("next", RATIO))
    titles = (f"Ventas ({currency})", "Parte de las ventas", "ROAS medio", "El siguiente euro")
    _sheet(
        book,
        "Canales",
        ["Canal", f"Gasto total ({currency})"]
        + [f"{title}, {end}" for title in titles for end in ("estimación", "mínimo", "máximo")]
        + ["ROAS según la plataforma"],
        [
            [c["name"], sum(c["spend"])]
            + [c[key][end] for key, _ in ranges for end in ("mid", "low", "high")]
            + [c["claimed"]]
            for c in channels
        ],
        [None, MONEY, *(kind for _, kind in ranges for _ in range(3)), RATIO],
    )
    parts = [(c["channel"], c["name"]) for c in channels]
    _sheet(
        book,
        "Por mes",
        [
            "Mes",
            "Ventas",
            "Sin publicidad, estimación",
            "Sin publicidad, mínimo",
            "Sin publicidad, máximo",
        ]
        + [
            f"{name}: {what}"
            for _, name in parts
            for what in ("gasto", "estimación", "mínimo", "máximo")
        ],
        [
            [m["month"], m["sales"], m["base"]["mid"], m["base"]["low"], m["base"]["high"]]
            + [
                m["channels"][key][what]
                for key, _ in parts
                for what in ("spend", "mid", "low", "high")
            ]
            for m in data["months"]
        ],
        [None, *[MONEY] * (4 + 4 * len(parts))],
    )
    _sheet(
        book,
        f"Por {unit}",
        [
            "Fecha",
            "Ventas",
            "Ventas esperadas, estimación",
            "Ventas esperadas, mínimo",
            "Ventas esperadas, máximo",
        ]
        + [
            f"{name}: {what}"
            for _, name in parts
            for what in ("gasto", "estimación", "mínimo", "máximo")
        ],
        [
            [
                date,
                data["sales"][i],
                data["expected"]["mid"][i],
                data["expected"]["low"][i],
                data["expected"]["high"][i],
            ]
            + [
                value
                for c in channels
                for value in (
                    c["spend"][i],
                    *(c["sales"][end][i] for end in ("mid", "low", "high")),
                )
            ]
            for i, date in enumerate(data["dates"])
        ],
        [None, *[MONEY] * (4 + 4 * len(parts))],
    )
    _sheet(
        book,
        "Curvas",
        [
            "Canal",
            f"Gasto por {unit}",
            "Ventas, estimación",
            "Ventas, mínimo",
            "Ventas, máximo",
            "Gasto ya probado",
        ],
        [
            [
                c["name"],
                spend,
                c["curve"]["mid"][i],
                c["curve"]["low"][i],
                c["curve"]["high"][i],
                "Sí" if spend <= c["highest"] else "No",
            ]
            for c in channels
            for i, spend in enumerate(c["curve"]["spend"])
        ],
        [None, MONEY, MONEY, MONEY, MONEY],
    )
    _shop(book, data)
    _sheet(
        book,
        "Comprobaciones",
        ["Resultado", "Comprobación"],
        [[check["status"], check["message"]] for check in data["checks"]],
        [],
    )
    out = BytesIO()
    book.save(out)
    return out.getvalue()


def _shop(book: Workbook, data: dict[str, Any]) -> None:
    """Sheets that exist only when the client gave the data for them."""
    shop, currency = data["shop"], data["currency"]
    names = {c["channel"]: c["name"] for c in data["channels"]} | {"total": "Todos"}
    ends = (("", "estimación"), ("_minimo", "mínimo"), ("_maximo", "máximo"))
    if shop["budget"]:
        metrics = (
            ("ventas", "Ventas de la publicidad"),
            ("beneficio", "Beneficio"),
            ("mejora", "Beneficio respecto a hoy"),
        )
        _sheet(
            book,
            "Presupuesto total",
            [f"Gasto por {data['unit']} ({currency})"]
            + [f"{title}, {end}" for _, title in metrics for _, end in ends]
            + ["Probabilidad de ganar más que hoy"],
            [
                [row["gasto"]]
                + [row[f"{key}{end}"] for key, _ in metrics for end, _ in ends]
                + [None if row["nivel"] == 1 else row["probabilidad"]]
                for row in shop["budget"]["levels"]
            ],
            [*[MONEY] * 10, SHARE],
        )
    if shop["profit"]:
        _sheet(
            book,
            "Beneficio",
            [
                "Canal",
                f"Gasto ({currency})",
                "Ventas que trajo",
                "Beneficio, estimación",
                "Beneficio, mínimo",
                "Beneficio, máximo",
                "Probabilidad de haber ganado dinero",
            ],
            [
                [
                    names[row["canal"]],
                    row["gasto"],
                    row["ventas"],
                    row["beneficio"],
                    row["beneficio_minimo"],
                    row["beneficio_maximo"],
                    row["probabilidad"],
                ]
                for row in shop["profit"]
            ],
            [None, *[MONEY] * 5, SHARE],
        )
    if email := shop["email"]:
        _sheet(
            book,
            "Campañas de email",
            [
                f"Ventas ({currency}), estimación",
                "Ventas, mínimo",
                "Ventas, máximo",
                "Parte de las ventas, estimación",
                "Parte, mínimo",
                "Parte, máximo",
                "Ventas según la herramienta de correos",
                "Se puede medir",
            ],
            [
                [email[f"{key}{end}"] for key in ("ventas", "porcentaje") for end, _ in ends]
                + [email["atribuidas"], "Sí" if email["fiable"] else "No"]
            ],
            [*[MONEY] * 3, *[SHARE] * 3, MONEY],
        )
    if shop["customers"]:
        _sheet(
            book,
            "Clientes nuevos",
            [
                "Canal",
                "Parte de sus ventas a clientes nuevos, estimación",
                "Parte, mínimo",
                "Parte, máximo",
                "Coste de cada cliente nuevo, estimación",
                "Coste, mínimo",
                "Coste, máximo",
            ],
            [
                [
                    names[row["canal"]],
                    row["parte_nuevos"],
                    row["parte_nuevos_minimo"],
                    row["parte_nuevos_maximo"],
                    row.get("coste_cliente"),
                    row.get("coste_cliente_minimo"),
                    row.get("coste_cliente_maximo"),
                ]
                for row in shop["customers"]["channels"]
                if row["fiable"]
            ],
            [None, *[SHARE] * 3, *[MONEY] * 3],
        )


def _notes(book: Workbook, data: dict[str, Any]) -> None:
    lines = [
        f"Análisis del {data['created'][:10]}, con datos del {data['dates'][0]} al "
        f"{data['dates'][-1]}.",
        " ".join(data["headline"]),
        data["caution"],
        "La estimación es la mejor cifra que da el cálculo, no un dato seguro. El mínimo "
        "y el máximo dejan fuera el 5 % más bajo y el 5 % "
        "más alto de los resultados posibles.",
        "Las estimaciones se pueden sumar. Los mínimos y los máximos de "
        "varios meses o canales no se pueden sumar entre sí.",
        "«El siguiente euro» es lo que se vendería de más al gastar un poco más desde el nivel "
        "actual. Es el dato para decidir.",
    ]
    if data["needed"]:
        lines.append(
            f"Con un margen del {percent(data['margin'])}, un canal tiene que traer al menos "
            f"{number(data['needed'], 1)} por cada {data['coin']} para no perder dinero."
        )
    if not data["passes"]:
        lines.insert(0, "PROVISIONAL: hay comprobaciones sin superar. No sirve para decidir.")
    sheet = book.create_sheet("Léeme")
    for i, line in enumerate(filter(None, lines), 1):
        _write(sheet, i, 1, line)
        sheet.cell(i, 1).alignment = Alignment(wrap_text=True, vertical="top")
    sheet.column_dimensions["A"].width = 100


def _sheet(
    book: Workbook,
    title: str,
    header: Sequence[str],
    rows: Sequence[Sequence[Cell]],
    formats: Sequence[str | None],
) -> None:
    sheet = book.create_sheet(title)
    for i, row in enumerate([header, *rows], 1):
        for j, value in enumerate(row, 1):
            _write(sheet, i, j, value)
            if i > 1 and j <= len(formats) and formats[j - 1]:
                sheet.cell(i, j).number_format = formats[j - 1]
    for j, text in enumerate(header, 1):
        cell = sheet.cell(1, j)
        cell.font = Font(bold=True)
        cell.alignment = Alignment(wrap_text=True, vertical="top")
        longest = max((len(str(row[j - 1])) for row in rows), default=0)
        width = min(max(12, longest + 2, len(text) // 2 + 2), 70)
        sheet.column_dimensions[get_column_letter(j)].width = width
    sheet.freeze_panes = "B2"


def _write(sheet: Any, row: int, column: int, value: Cell) -> None:
    cell = sheet.cell(row, column, value)
    if isinstance(value, str):
        cell.data_type = "s"  # a name that starts with «=» is not a formula
