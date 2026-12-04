"""Generate the Dar Al Chail logo as pure-vector SVG files (text outlined to paths).

Dev-only tool. It needs fonttools, brotli and uharfbuzz, which are NOT app
dependencies:  pip install --target /tmp/fontlib fonttools brotli uharfbuzz
               PYTHONPATH=/tmp/fontlib python tools/brand/gen_logo.py

The Arabic name is set in El Messiri Bold (OFL, static/fonts/ElMessiri-OFL.txt)
and the Latin name in Inter ExtraBold (OFL). The letter چ is drawn as ح plus
three round dots in a triangle (two above, one below), as approved by the owner.
Output: static/img/brand/*.svg
"""
import io
from pathlib import Path

import uharfbuzz as hb
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parents[2]
FONTS = ROOT / "static" / "fonts"
OUT = ROOT / "static" / "img" / "brand"

BLUE, NAVY, ORANGE, LIGHT_BLUE, WHITE = "#1F5FA8", "#0F2A4A", "#F28C28", "#8DB8EE", "#FFFFFF"
AR_TEXT, AR_CHAR_INDEX = "دار الحيل", 6  # index of ح in AR_TEXT
EN_TEXT = "DAR AL CHAIL"


class Face:
    def __init__(self, woff2):
        tt = TTFont(str(woff2))
        tt.flavor = None
        buf = io.BytesIO()
        tt.save(buf)
        self.tt, self.data = tt, buf.getvalue()
        self.upem = tt["head"].unitsPerEm
        self.glyphs = tt.getGlyphSet()
        self.order = tt.getGlyphOrder()

    def shape(self, text, rtl=False):
        font = hb.Font(hb.Face(self.data))
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        if rtl:
            buf.direction = "rtl"
        hb.shape(font, buf, {})
        return buf.glyph_infos, buf.glyph_positions

    def path(self, name, scale, dx, dy):
        """SVG path of one glyph, font units -> SVG (y down), baseline at dy."""
        pen = SVGPathPen(self.glyphs)
        self.glyphs[name].draw(TransformPen(pen, (scale, 0, 0, -scale, dx, dy)))
        return pen.getCommands()

    def bounds(self, name):
        bp = BoundsPen(self.glyphs)
        self.glyphs[name].draw(bp)
        return bp.bounds


def set_line(face, text, size, x0, baseline, rtl=False, tracking=0.0):
    """Lay out text starting at x0; returns (path_d, width, glyph records)."""
    s = size / face.upem
    infos, poss = face.shape(text, rtl)
    x, parts, recs = x0, [], []
    for info, pos in zip(infos, poss):
        name = face.order[info.codepoint]
        gx, gy = x + pos.x_offset * s, baseline - pos.y_offset * s
        d = face.path(name, s, gx, gy)
        if d:
            parts.append(d)
        recs.append((info.cluster, name, gx, s))
        x += pos.x_advance * s + tracking * size
    width = x - x0 - (tracking * size if tracking else 0)
    return " ".join(parts), width, recs


def emblem(x, y, size, bg, fg, acc):
    k = size / 100
    t = f'transform="translate({x:.2f} {y:.2f}) scale({k:.4f})"'
    return (f'<g {t}><rect width="100" height="100" rx="24" fill="{bg}"/>'
            f'<path d="M24 78V46a26 26 0 0 1 52 0v32" fill="none" stroke="{fg}" stroke-width="8" stroke-linecap="round"/>'
            f'<path d="M16 82h68" stroke="{acc}" stroke-width="7" stroke-linecap="round"/>'
            f'<circle cx="42" cy="49" r="6" fill="{acc}"/><circle cx="58" cy="49" r="6" fill="{acc}"/>'
            f'<circle cx="50" cy="63" r="6" fill="{acc}"/></g>')


def names_block(ar_face, en_face, fs, colors, center=False):
    """Arabic + English names (right-aligned, or centred), origin at top-left. Returns (svg, w, h)."""
    ar_col, en_col, dot_col = colors
    asc = 1.0 * fs
    d_ar, w_ar, recs = set_line(ar_face, AR_TEXT, fs, 0, asc, rtl=True)
    # dots under ح: centre of its ink box
    cl, name, gx, s = next(r for r in recs if r[0] == AR_CHAR_INDEX)
    b = ar_face.bounds(name)
    cx = gx + (b[0] + b[2]) / 2 * s
    r = fs * 0.13 / 2
    gap = 2 * r * 0.38
    top = asc + fs * 0.07
    dots = [(cx - (2 * r + gap) / 2, top + r), (cx + (2 * r + gap) / 2, top + r), (cx, top + r + 2 * r * 1.12)]
    dots_bottom = top + 2 * r + 2 * r * 1.12
    en_size = fs * 0.22
    en_base = dots_bottom + fs * 0.16 + en_size * 0.73
    d_en, w_en, _ = set_line(en_face, EN_TEXT, en_size, 0, en_base, tracking=0.46)
    w = max(w_ar, w_en)
    # right-align (or centre) both lines within w
    k = 0.5 if center else 1.0
    xa, xe = (w - w_ar) * k, (w - w_en) * k
    svg = (f'<path transform="translate({xa:.2f} 0)" fill="{ar_col}" d="{d_ar}"/>'
           + "".join(f'<circle cx="{x + xa:.2f}" cy="{y:.2f}" r="{r:.2f}" fill="{dot_col}"/>' for x, y in dots)
           + f'<path transform="translate({xe:.2f} 0)" fill="{en_col}" d="{d_en}"/>')
    return svg, w, en_base + en_size * 0.05


def ink_top(ar_face, fs):
    """Top of the tallest Arabic glyph (alef/lam) below the line top, for tight boxes."""
    _, _, recs = set_line(ar_face, AR_TEXT, fs, 0, fs, rtl=True)
    tops = [ar_face.bounds(n)[3] * s for _, n, _, s in recs if ar_face.bounds(n)]
    return fs - max(tops)


def build(kind, variant, ar_face, en_face):
    fs = 100
    palette = {
        "color": ((BLUE, ORANGE, ORANGE), (BLUE, WHITE, ORANGE)),
        "white": ((WHITE, LIGHT_BLUE, ORANGE), (ORANGE, NAVY, WHITE)),
        "navy": ((NAVY, BLUE, ORANGE), (BLUE, WHITE, ORANGE)),
    }[variant]
    names, nw, nh = names_block(ar_face, en_face, fs, palette[0], center=(kind == "vertical"))
    top = ink_top(ar_face, fs)
    nh_ink = nh - top
    pad = fs * 0.12
    if kind == "wordmark":
        w, h = nw + 2 * pad, nh_ink + 2 * pad
        body = f'<g transform="translate({pad:.2f} {pad - top:.2f})">{names}</g>'
    elif kind == "horizontal":
        e = fs * 1.55
        gap = fs * 0.27
        h = max(e, nh_ink) + 2 * pad
        w = nw + gap + e + 2 * pad
        ny = pad + (h - 2 * pad - nh_ink) / 2 - top
        ey = pad + (h - 2 * pad - e) / 2
        body = (f'<g transform="translate({pad:.2f} {ny:.2f})">{names}</g>'
                + emblem(pad + nw + gap, ey, e, *palette[1]))
    else:  # vertical
        e = fs * 1.55
        gap = fs * 0.2
        w = max(nw, e) + 2 * pad
        h = e + gap + nh_ink + 2 * pad
        body = (emblem((w - e) / 2, pad, e, *palette[1])
                + f'<g transform="translate({(w - nw) / 2:.2f} {pad + e + gap - top:.2f})">{names}</g>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.1f} {h:.1f}" width="{w:.0f}" height="{h:.0f}" '
            f'role="img" aria-label="Dar Al Chail — دار الچيل"><title>Dar Al Chail — دار الچيل</title>{body}</svg>\n')


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    ar = Face(FONTS / "el-messiri-arabic-700-normal.woff2")
    en = Face(FONTS / "inter-latin-800-normal.woff2")
    for kind in ("horizontal", "vertical", "wordmark"):
        for variant in ("color", "white", "navy"):
            (OUT / f"logo-{kind}-{variant}.svg").write_text(build(kind, variant, ar, en), encoding="utf-8")
    marks = {"blue": (BLUE, WHITE, ORANGE), "orange": (ORANGE, NAVY, WHITE), "navy": (NAVY, WHITE, ORANGE)}
    for k, c in marks.items():
        (OUT / f"mark-{k}.svg").write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" width="100" height="100">'
            + emblem(0, 0, 100, *c) + "</svg>\n", encoding="utf-8")
    print("written to", OUT)


if __name__ == "__main__":
    main()
