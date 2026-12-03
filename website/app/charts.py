"""Server-side SVG line charts (no JavaScript, no CDN)."""
from html import escape

import names as N
from data import IST


def line_chart(points, title, unit="", bands=False, width=640, height=220, colour="#1f6feb"):
    """points: [(datetime, value)] oldest first. Returns an <svg> string."""
    if not points:
        return f'<p class="muted">No {escape(title)} values in the last 24 hours.</p>'
    left, right, top, bottom = 46, 12, 12, 30
    pw, ph = width - left - right, height - top - bottom
    t0, t1 = points[0][0], points[-1][0]
    span = max((t1 - t0).total_seconds(), 1)
    vmax = max(v for _, v in points)
    if bands:
        vmax = max(vmax, 100)
    ymax = vmax * 1.1 if vmax > 0 else 1

    def x(t):
        return left + (pw / 2 if t0 == t1 else pw * (t - t0).total_seconds() / span)

    def y(v):
        return top + ph - ph * v / ymax

    parts = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{escape(title)}" class="chart">']
    if bands:
        lo = 0
        for name, hi, col in N.CATEGORIES:
            if lo >= ymax:
                break
            top_v = min(hi, ymax)
            parts.append(f'<rect x="{left}" y="{y(top_v):.1f}" width="{pw}" height="{y(lo) - y(top_v):.1f}" '
                         f'fill="{col}" opacity="0.15"><title>{name}</title></rect>')
            lo = hi
    for i in range(5):
        v = ymax * i / 4
        parts.append(f'<line x1="{left}" x2="{left + pw}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="#ddd"/>')
        parts.append(f'<text x="{left - 6}" y="{y(v) + 4:.1f}" text-anchor="end" class="ax">{v:.0f}</text>')
    ticks = points if len(points) <= 6 else [points[round(i * (len(points) - 1) / 5)] for i in range(6)]
    for t, _ in ticks:
        parts.append(f'<text x="{x(t):.1f}" y="{height - 10}" text-anchor="middle" class="ax">'
                     f'{t.astimezone(IST):%H:%M}</text>')
    path = " ".join(f"{x(t):.1f},{y(v):.1f}" for t, v in points)
    parts.append(f'<polyline points="{path}" fill="none" stroke="{colour}" stroke-width="2"/>')
    for t, v in points:
        parts.append(f'<circle cx="{x(t):.1f}" cy="{y(v):.1f}" r="3" fill="{colour}">'
                     f'<title>{t.astimezone(IST):%d %b %H:%M} IST: {v:.1f} {escape(unit)}</title></circle>')
    parts.append("</svg>")
    return "".join(parts)
