"""Charts as SVG text, so the report is one file that opens anywhere."""

from collections.abc import Callable, Sequence
from html import escape

import numpy as np
from numpy.typing import NDArray

from mmm.features.transforms import Array
from mmm.reporting.formats import estimate

Format = Callable[[float], str]
Row = tuple[str, float, float, float, str]


def nice_ticks(top: float, count: int = 5) -> list[float]:
    """Round axis values from zero to at least ``top``."""
    if top <= 0:
        return [0.0, 1.0]
    raw = top / count
    size = 10 ** np.floor(np.log10(raw))
    step = float(next(m * size for m in (1, 2, 2.5, 5, 10) if m * size >= raw * 0.999))
    return [i * step for i in range(int(np.ceil(top / step - 1e-9)) + 1)]


def _open(width: int, height: int, title: str) -> str:
    return (
        f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{escape(title)}" '
        'xmlns="http://www.w3.org/2000/svg">'
    )


def _tip(shape: str, text: str) -> str:
    """Attach the text that appears on hover or focus."""
    return shape.replace("/>", f' class="hit" tabindex="0" data-tip="{escape(text)}"/>', 1)


def slots(names: Sequence[str]) -> dict[str, int]:
    """Colour of each channel, always the same one. Beyond eight they share a neutral one."""
    return {name: i + 1 if i < 8 else 0 for i, name in enumerate(names)}


def ranges(
    rows: Sequence[Row],
    fmt: Format,
    title: str,
    reference: float | None = None,
    colors: dict[str, int] | None = None,
) -> str:
    """Horizontal ranges, each with a dot in the most likely value.

    Args:
        rows: Label, value, low end, high end and range in words.
        fmt: Format of the axis values.
        title: Description for screen readers.
        reference: Position of a dashed line.
        colors: Colour slot of each label.
    """
    width, left, right, band, top = 720, 170, 150, 44, 10
    ticks = nice_ticks(max(*(row[3] for row in rows), reference or 0.0))
    plot = width - left - right
    bottom = top + band * len(rows)

    def x(value: float) -> float:
        return left + plot * value / ticks[-1]

    out = [_open(width, bottom + 28, title)]
    for tick in ticks:
        out.append(
            f'<line class="grid" x1="{x(tick):.1f}" x2="{x(tick):.1f}" y1="{top}" y2="{bottom}"/>'
        )
        out.append(
            f'<text class="axis" x="{x(tick):.1f}" y="{bottom + 18}" text-anchor="middle">'
            f"{fmt(tick)}</text>"
        )
    if reference is not None:
        out.append(
            f'<line class="reference" x1="{x(reference):.1f}" x2="{x(reference):.1f}" '
            f'y1="{top}" y2="{bottom}"/>'
        )
    for i, (label, value, low, high, words) in enumerate(rows):
        y = top + band * i + band / 2
        out.append(f'<text class="label" x="{left - 14}" y="{y + 5}" text-anchor="end">')
        out.append(f"{escape(label)}</text>")
        out.append(f'<g class="s{(colors or {}).get(label, "")}">')
        out.append(f'<line class="range" x1="{x(low):.1f}" x2="{x(high):.1f}" y1="{y}" y2="{y}"/>')
        out.append(f'<circle class="dot" cx="{x(value):.1f}" cy="{y}" r="5"/></g>')
        out.append(f'<text class="value" x="{x(high) + 12:.1f}" y="{y + 5}">{escape(words)}</text>')
        area = f'<rect x="{left}" y="{y - band / 2}" width="{plot}" height="{band}"/>'
        out.append(_tip(area, f"{label}: {words}"))
    return "".join([*out, "</svg>"])


def curve(
    spend: Array,
    sales: Array,
    low: Array,
    high: Array,
    now: float,
    seen: float,
    top: float,
    fmt: Format,
    title: str,
    slot: int | None = None,
) -> str:
    """Response curve with its range, fading where the spend was never seen."""
    width, height, left, right, above, below = 340, 230, 58, 16, 14, 40
    xs, ys = nice_ticks(float(spend.max()), 3), nice_ticks(top, 4)

    def x(value: float) -> float:
        return left + (width - left - right) * value / xs[-1]

    def y(value: float) -> float:
        return height - below - (height - above - below) * value / ys[-1]

    def path(values: Array, keep: NDArray[np.bool_]) -> str:
        return " ".join(
            f"{x(a):.1f},{y(b):.1f}" for a, b in zip(spend[keep], values[keep], strict=True)
        )

    out = [_open(width, height, title)]
    for tick in ys:
        out.append(
            f'<line class="grid" x1="{left}" x2="{width - right}" y1="{y(tick):.1f}" '
            f'y2="{y(tick):.1f}"/><text class="axis" x="{left - 8}" y="{y(tick) + 4:.1f}" '
            f'text-anchor="end">{fmt(tick)}</text>'
        )
    for tick in xs:
        out.append(
            f'<text class="axis" x="{x(tick):.1f}" y="{height - below + 18}" '
            f'text-anchor="middle">{fmt(tick)}</text>'
        )
    everything = np.ones(len(spend), dtype=bool)
    back = " ".join(reversed(path(low, everything).split(" ")))
    out.append(f'<g class="s{"" if slot is None else slot}">')
    out.append(f'<polygon class="band" points="{path(high, everything)} {back}"/>')
    known = spend <= seen
    out.append(f'<polyline class="line" points="{path(sales, known)}"/>')
    if not known.all():
        beyond = ~known
        beyond[max(int(known.sum()) - 1, 0)] = True
        out.append(f'<polyline class="line unseen" points="{path(sales, beyond)}"/>')
    out.append(
        f'<circle class="dot" cx="{x(now):.1f}" '
        f'cy="{y(float(np.interp(now, spend, sales))):.1f}" r="5"/></g>'
    )
    half = (x(spend[1]) - x(spend[0])) / 2
    for i, amount in enumerate(spend):
        area = (
            f'<rect x="{x(amount) - half:.1f}" y="{above}" width="{2 * half:.1f}" '
            f'height="{height - above - below}"/>'
        )
        out.append(
            _tip(
                area,
                f"Gasto {fmt(amount)}: ventas "
                + estimate(*(fmt(line[i]) for line in (sales, low, high))),
            )
        )
    out.append(
        f'<text class="axis" x="{(left + width - right) / 2}" y="{height - 4}" '
        'text-anchor="middle">Gasto por periodo</text>'
    )
    return "".join([*out, "</svg>"])


def fit_lines(
    dates: Sequence[str],
    real: Array,
    low: Array | None,
    high: Array | None,
    fmt: Format,
    title: str,
    label: str = "ventas",
    width: int = 720,
    slot: int | None = None,
) -> str:
    """Values over time, on top of the range that the model expected if there is one."""
    height, left, right, above, below = 260 if width > 500 else 200, 64, 16, 14, 28
    ys = nice_ticks(float(real.max() if high is None else max(real.max(), high.max())))

    def x(i: int) -> float:
        return left + (width - left - right) * i / max(len(dates) - 1, 1)

    def y(value: float) -> float:
        return height - below - (height - above - below) * value / ys[-1]

    out = [_open(width, height, title)]
    for tick in ys:
        out.append(
            f'<line class="grid" x1="{left}" x2="{width - right}" y1="{y(tick):.1f}" '
            f'y2="{y(tick):.1f}"/><text class="axis" x="{left - 8}" y="{y(tick) + 4:.1f}" '
            f'text-anchor="end">{fmt(tick)}</text>'
        )
    if low is not None and high is not None:
        upper = [f"{x(i):.1f},{y(v):.1f}" for i, v in enumerate(high)]
        lower = [f"{x(i):.1f},{y(v):.1f}" for i, v in enumerate(low)]
        out.append(f'<polygon class="band" points="{" ".join(upper + lower[::-1])}"/>')
    points = " ".join(f"{x(i):.1f},{y(v):.1f}" for i, v in enumerate(real))
    out.append(
        f'<g class="s{"" if slot is None else slot}">'
        f'<polyline class="line ink" points="{points}"/></g>'
    )
    half = (x(1) - x(0)) / 2
    for i, date in enumerate(dates):
        area = (
            f'<rect x="{x(i) - half:.1f}" y="{above}" width="{2 * half:.1f}" '
            f'height="{height - above - below}"/>'
        )
        text = f"{date}: {label} {fmt(real[i])}"
        if low is not None and high is not None:
            text += f", esperado entre {fmt(low[i])} y {fmt(high[i])}"
        # Too many stops for the keyboard: here the tooltip is only for the pointer.
        out.append(_tip(area, text).replace(' tabindex="0"', ""))
    for i in np.linspace(0, len(dates) - 1, 6 if width > 500 else 4).astype(int):
        anchor = "end" if i == len(dates) - 1 else "middle"
        out.append(
            f'<text class="axis" x="{x(i):.1f}" y="{height - 6}" text-anchor="{anchor}">'
            f"{dates[i]}</text>"
        )
    return "".join([*out, "</svg>"])
