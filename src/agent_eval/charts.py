"""Static SVG charts for evaluation reports (no plotting dependency).

Palette: categorical slots 1-2 of the dataviz reference palette (blue #257de0, orange #f47230),
validated for CVD separation; on the white surface orange is below 3:1 contrast, so every mark
carries a visible text label and the report includes the same numbers as tables. Hover: each mark
has an SVG <title>. One y-axis per chart (two measures -> two panels).
"""

from __future__ import annotations

from html import escape

SERIES = ["#257de0", "#f47230"]
INK, INK2, GRID, BG = "#1f1f1f", "#5c5c5c", "#e6e6e6", "#ffffff"
FONT = 'font-family="system-ui,-apple-system,Segoe UI,sans-serif"'


def _text(x, y, s, size=12, color=INK, anchor="start", weight="400"):
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}" {FONT} '
            f'text-anchor="{anchor}" font-weight="{weight}">{escape(str(s))}</text>')


def line_chart(title: str, xs: list[str], series: dict[str, list[float]], y_label: str,
               y_max: float = 1.0, width: int = 560, height: int = 300) -> str:
    """Lines with markers over an ordinal x (e.g. k = 1, 3, 5, 10); values labelled at the end."""
    left, right, top, bottom = 56, 150, 64, 36
    pw, ph = width - left - right, height - top - bottom
    xpos = {x: left + (i * pw / (len(xs) - 1) if len(xs) > 1 else pw / 2) for i, x in enumerate(xs)}

    def ypos(v):
        return top + ph * (1 - v / y_max)

    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
           f'viewBox="0 0 {width} {height}" role="img" aria-label="{escape(title)}">',
           f'<rect width="{width}" height="{height}" fill="{BG}"/>',
           _text(left, 24, title, 14, weight="600")]
    for i in range(5):                                         # recessive grid
        v = y_max * i / 4
        out.append(f'<line x1="{left}" x2="{left + pw}" y1="{ypos(v):.1f}" y2="{ypos(v):.1f}" '
                   f'stroke="{GRID}" stroke-width="1"/>')
        out.append(_text(left - 8, ypos(v) + 4, f"{v:.2f}", 11, INK2, "end"))
    for x in xs:
        out.append(_text(xpos[x], top + ph + 20, x, 12, INK2, "middle"))
    out.append(_text(left - 44, top - 12, y_label, 11, INK2))
    for (name, vals), color in zip(series.items(), SERIES, strict=False):
        pts = [(xpos[x], ypos(v)) for x, v in zip(xs, vals, strict=True)]
        out.append(f'<polyline points="{" ".join(f"{a:.1f},{b:.1f}" for a, b in pts)}" '
                   f'fill="none" stroke="{color}" stroke-width="2"/>')
        for (a, b), x, v in zip(pts, xs, vals, strict=True):
            out.append(f'<circle cx="{a:.1f}" cy="{b:.1f}" r="4.5" fill="{color}" stroke="{BG}" '
                       f'stroke-width="2"><title>{escape(name)}, {escape(x)}: {v:.3f}</title>'
                       "</circle>")
    ends = sorted(ypos(v[-1]) for v in series.values())
    apart = all(b - a > 16 for a, b in zip(ends, ends[1:], strict=False))
    if apart:                       # direct labels only when the line ends are well apart
        for name, vals in series.items():
            out.append(_text(xpos[xs[-1]] + 10, ypos(vals[-1]) + 4,
                             f"{name} {vals[-1]:.2f}", 12, INK))
    legend_y = 46
    for i, (name, color) in enumerate(zip(series, SERIES, strict=False)):
        lx = left + i * 170
        out.append(f'<rect x="{lx}" y="{legend_y - 9}" width="10" height="10" rx="2" '
                   f'fill="{color}"/>')
        out.append(_text(lx + 16, legend_y, name, 12, INK2))
    out.append("</svg>")
    return "\n".join(out)


def bar_panels(title: str, groups: list[str], panels: list[tuple],
               width: int = 620, height: int = 280) -> str:
    """Small multiples: one panel per measure (own y-scale), one bar per group (P1, P2).
    ``panels``: (panel title, values per group, unit[, bar labels]). Without bar labels each
    bar is labelled ``f"{value:g} {unit}"``."""
    left, top, bottom, gap = 24, 56, 40, 40
    pw = (width - left * 2 - gap * (len(panels) - 1)) / len(panels)
    ph = height - top - bottom
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
           f'viewBox="0 0 {width} {height}" role="img" aria-label="{escape(title)}">',
           f'<rect width="{width}" height="{height}" fill="{BG}"/>',
           _text(left, 24, title, 14, weight="600")]
    for p, (ptitle, vals, unit, *rest) in enumerate(panels):
        labels = rest[0] if rest else [f"{v:g} {unit}".strip() for v in vals]
        x0 = left + p * (pw + gap)
        vmax = max(vals) * 1.25 or 1
        out.append(_text(x0, top - 14, ptitle, 12, INK2))
        out.append(f'<line x1="{x0}" x2="{x0 + pw}" y1="{top + ph}" y2="{top + ph}" '
                   f'stroke="{GRID}" stroke-width="1"/>')
        bw = min(56, pw / (len(groups) * 1.8))
        for i, (g, v, lab) in enumerate(zip(groups, vals, labels, strict=True)):
            cx = x0 + pw * (i + 0.5) / len(groups)
            h = ph * v / vmax
            y = top + ph - h
            r = min(4, h / 2)
            # bar anchored to the baseline, 4px rounded data end
            out.append(f'<path d="M{cx - bw / 2:.1f},{top + ph:.1f} V{y + r:.1f} '
                       f'Q{cx - bw / 2:.1f},{y:.1f} {cx - bw / 2 + r:.1f},{y:.1f} '
                       f'H{cx + bw / 2 - r:.1f} Q{cx + bw / 2:.1f},{y:.1f} '
                       f'{cx + bw / 2:.1f},{y + r:.1f} V{top + ph:.1f} Z" '
                       f'fill="{SERIES[i % len(SERIES)]}"><title>{escape(g)}: {escape(lab)}'
                       "</title></path>")
            out.append(_text(cx, y - 6, lab, 12, INK, "middle"))
            out.append(_text(cx, top + ph + 18, g, 12, INK2, "middle"))
    out.append("</svg>")
    return "\n".join(out)
