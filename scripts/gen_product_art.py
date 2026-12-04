#!/usr/bin/env python3
"""Generate the storefront's placeholder artwork (demo only, not licensed product photos).

Writes static/img/p/<type>-<brand>.svg (one illustration per product type and brand), static/img/cat-<slug>.svg
(category icons), static/img/hero.svg (old-Kuwait scene), static/img/sadu.svg (Sadu band) and static/img/logo-mark.svg. Deterministic: re-running gives the same files.
Real product photos replace these through ProductMedia once the owner supplies licensed images (spec §2).

    python scripts/gen_product_art.py
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IMG = ROOT / "static" / "img"

# Brand palette (spec §2) plus supporting tones chosen to sit with it.
GREEN, BROWN, BEIGE, IVORY, GOLD, INK = "#234D3C", "#795638", "#E8D8BF", "#FAF8F4", "#C49A52", "#1F1A14"

# Demo brands: each gets its own pack colour so two brands of the same product look different.
BRANDS = {
    "daralbait": {"name": "DarAlBait", "main": "#234D3C", "alt": "#2F6A52", "cap": "#C49A52"},
    "naqaa": {"name": "Naqaa", "main": "#2C6E8F", "alt": "#3B86AB", "cap": "#E9EEF2"},
    "khaleej": {"name": "Khaleej", "main": "#8A5A2B", "alt": "#A8723D", "cap": "#F2E4CC"},
    "sana": {"name": "Sana", "main": "#8E3B5C", "alt": "#AB5276", "cap": "#F5DDE6"},
}

# product type -> (shape, accent colour of the contents/label stripe, background tint)
TYPES = {
    "car-air-freshener": ("hanger", "#3E9C6B", "#E6F2EA"),
    "car-shampoo": ("jug", "#2E7FB8", "#E3EEF7"),
    "adult-diapers-medium": ("softpack", "#5B8DB8", "#E8EFF6"),
    "disposable-underpads": ("softpack", "#7A9CC0", "#EAF0F6"),
    "air-freshener-spray": ("aerosol", "#9A7BC8", "#EFEAF7"),
    "bathroom-cleaner": ("spray", "#2FA3B5", "#E2F3F5"),
    "toilet-cleaner": ("ducknose", "#2B78C2", "#E3EDF8"),
    "kitchen-degreaser": ("spray", "#E0A030", "#FBF1DE"),
    "multi-purpose-disinfectant": ("bottle", "#3AA070", "#E4F3EB"),
    "lavender-floor-cleaner": ("jug", "#8E6CC0", "#EFEAF7"),
    "pine-floor-cleaner": ("jug", "#3F8F4F", "#E5F2E7"),
    "glass-cleaner": ("spray", "#3FA0D8", "#E3F1FA"),
    "rubber-gloves": ("gloves", "#F2C230", "#FBF4DC"),
    "cleaning-sponges": ("sponges", "#F2C230", "#FBF4DC"),
    "sleeping-pillow": ("pillow", "#D8C8B0", "#F3EEE6"),
    "cotton-hand-towel": ("towels", "#C9A27A", "#F4ECE2"),
    "freezer-bags": ("longbox", "#4FA3D8", "#E5F1F9"),
    "large-garbage-bags": ("bagroll", "#3A3A3A", "#ECECEC"),
    "zip-storage-bags": ("longbox", "#58B07A", "#E6F3EB"),
    "food-containers": ("containers", "#58A6D6", "#E6F1F8"),
    "paper-cups": ("cups", "#C49A52", "#F6EEDF"),
    "dishwasher-tablets": ("box", "#3D8FD1", "#E4EEF8"),
    "dishwashing-liquid": ("bottle", "#7DBA3C", "#EEF5E2"),
    "aluminium-foil": ("longbox", "#A9B1B8", "#EEF0F2"),
    "baking-paper": ("longbox", "#D9B98A", "#F6EFE3"),
    "cling-film": ("longbox", "#7FC4D9", "#E7F4F8"),
    "bleach": ("jug", "#4C8ED6", "#E5EEF8"),
    "laundry-capsules": ("tub", "#3C7FD0", "#E4EDF8"),
    "liquid-detergent": ("jug", "#2E68B8", "#E3EBF7"),
    "automatic-washing-powder": ("box", "#E25C3B", "#FBE9E3"),
    "fabric-softener": ("bottle", "#E07AA8", "#FAE8F0"),
    "stain-remover": ("spray", "#E86A3A", "#FBEAE2"),
    "baby-shampoo": ("bottle", "#F2B84B", "#FCF3DF"),
    "baby-wipes": ("wipes", "#7EC3E6", "#E8F4FA"),
    "baby-diapers-size-3": ("softpack", "#7EC3E6", "#E8F4FA"),
    "baby-diapers-size-4": ("softpack", "#9CCB6A", "#EEF6E5"),
    "cotton-buds": ("buds", "#7EB6E0", "#E8F2FA"),
    "deodorant-spray": ("aerosol", "#3A5B8C", "#E6ECF4"),
    "fluoride-toothpaste": ("tube", "#3B9AD9", "#E4F1FA"),
    "medium-toothbrush": ("toothbrush", "#3B9AD9", "#E4F1FA"),
    "mouthwash": ("bottle", "#2BB3A3", "#E1F5F2"),
    "sanitary-pads-regular": ("softpack", "#D97AA6", "#F9E8F0"),
    "anti-dandruff-shampoo": ("bottle", "#3E7CB1", "#E5EDF6"),
    "moisturising-conditioner": ("bottle", "#D9A15A", "#F8EEE0"),
    "shampoo-for-normal-hair": ("bottle", "#5DB07A", "#E7F4EC"),
    "disposable-razors": ("razors", "#4D7FB8", "#E6EDF6"),
    "shaving-gel": ("aerosol", "#3C6FA8", "#E5ECF5"),
    "bath-soap-bars": ("soaps", "#E9B9C8", "#FAEEF2"),
    "liquid-hand-soap": ("pump", "#7CC3A8", "#E7F4EF"),
    "mixed-bird-seed": ("sack", "#D9A441", "#F8EFDC"),
    "cat-litter": ("tub", "#9C8A74", "#F1ECE5"),
    "facial-tissues": ("tissuebox", "#B9A2D6", "#F1ECF7"),
    "kitchen-towels": ("rolls", "#E6D3B3", "#F6F0E6"),
    "pocket-tissues": ("pocket", "#8CC6E0", "#E9F4F9"),
    "toilet-rolls": ("rolls", "#FFFFFF", "#ECF1F4"),
    "wet-wipes": ("wipes", "#5EC1B0", "#E4F5F2"),
}


def svg(view, body, label=None):
    attrs = f'role="img" aria-label="{label}"' if label else 'aria-hidden="true"'
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{view}" {attrs}>{body}</svg>'


def shade(uid, color):
    """Vertical light-to-shadow gradient over a body colour, for a soft 3-D look."""
    return (f'<linearGradient id="g{uid}" x1="0" x2="1"><stop offset="0" stop-color="#000" stop-opacity=".18"/>'
            f'<stop offset=".35" stop-color="#fff" stop-opacity=".22"/><stop offset=".6" stop-color="#fff" stop-opacity="0"/>'
            f'<stop offset="1" stop-color="#000" stop-opacity=".22"/></linearGradient>')


def label(x, y, w, h, b, accent, r=8):
    """Front label: ivory card, accent band, brand word and a small leaf mark."""
    cx = x + w / 2
    fs = max(min(w / 6.2, 15), 8)
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{IVORY}"/>'
            f'<rect x="{x}" y="{y + h * .62}" width="{w}" height="{h * .38}" rx="{r}" fill="{accent}"/>'
            f'<rect x="{x}" y="{y + h * .62}" width="{w}" height="{min(r, h * .38)}" fill="{accent}"/>'
            f'<text x="{cx}" y="{y + h * .45}" text-anchor="middle" font-family="Segoe UI,Arial,sans-serif" '
            f'font-weight="700" font-size="{fs:.1f}" fill="{b["main"]}">{b["name"]}</text>'
            f'<path d="M{cx - 5} {y + h * .82}q5 -9 10 0q-5 5 -10 0z" fill="#fff" opacity=".9"/>')


def body_with_shade(uid, shape_d, fill):
    return f'<path d="{shape_d}" fill="{fill}"/><path d="{shape_d}" fill="url(#g{uid})"/>'


# ---------- shapes: each returns SVG drawn around x=120, standing on y=200 ----------

def bottle(u, b, a):
    d = "M88 88q0-14 16-20v-12h32v12q16 6 16 20v104q0 8-8 8H96q-8 0-8-8z"
    return (body_with_shade(u, d, b["main"]) + f'<rect x="100" y="38" width="40" height="22" rx="6" fill="{b["cap"]}"/>'
            f'<rect x="100" y="38" width="40" height="7" rx="3" fill="#000" opacity=".08"/>' + label(94, 112, 52, 62, b, a))


def pump(u, b, a):
    d = "M84 100q0-16 18-18h36q18 2 18 18v92q0 8-8 8H92q-8 0-8-8z"
    return (f'<path d="M114 82V54h12v28" fill="{b["cap"]}"/><path d="M104 54h40v-10h-40z" fill="{b["cap"]}"/>'
            f'<rect x="140" y="44" width="16" height="7" rx="3" fill="{b["cap"]}"/>'
            + body_with_shade(u, d, a) + f'<path d="{d}" fill="#fff" opacity=".18"/>' + label(92, 118, 56, 58, b, b["main"]))


def jug(u, b, a):
    d = "M74 92q0-18 22-22h18v-12h26v12h8q18 4 18 24v96q0 10-10 10H84q-10 0-10-10z"
    hole = "M134 84h14q6 0 6 6v28q0 6-6 6h-14z"
    return (body_with_shade(u, d, b["main"]) + f'<path d="{hole}" fill="#fff" opacity=".55"/>'
            f'<rect x="112" y="46" width="30" height="16" rx="5" fill="{b["cap"]}"/>' + label(82, 116, 60, 64, b, a))


def spray(u, b, a):
    d = "M92 104q0-12 12-16h32q12 4 12 16v88q0 8-8 8h-40q-8 0-8-8z"
    trig = (f'<path d="M108 88V70h26l22 6v12l-10 2-4-6h-14v4z" fill="{b["cap"]}"/>'
            f'<path d="M118 84q-4 14-12 16" stroke="{b["cap"]}" stroke-width="5" fill="none" stroke-linecap="round"/>'
            f'<rect x="104" y="64" width="34" height="8" rx="3" fill="{b["cap"]}"/>')
    return body_with_shade(u, d, a) + f'<path d="{d}" fill="#fff" opacity=".12"/>' + trig + label(98, 122, 44, 56, b, b["main"])


def ducknose(u, b, a):
    d = "M90 110q0-14 14-18h32q14 4 14 18v82q0 8-8 8H98q-8 0-8-8z"
    return (body_with_shade(u, d, b["main"]) +
            f'<path d="M108 92V74q0-10 12-14l30-10 4 8-26 12v22z" fill="{b["cap"]}"/>' + label(96, 120, 48, 60, b, a))


def aerosol(u, b, a):
    d = "M96 78q0-10 10-12h28q10 2 10 12v116q0 6-6 6h-36q-6 0-6-6z"
    return (body_with_shade(u, d, b["main"]) + f'<path d="M100 66q0-22 20-26q20 4 20 26z" fill="{b["cap"]}"/>'
            f'<rect x="96" y="78" width="48" height="6" fill="#fff" opacity=".25"/>' + label(100, 112, 40, 64, b, a, 6))


def tube(u, b, a):
    d = "M80 76h80l-8 112q0 6-6 6h-52q-6 0-6-6z"
    return (body_with_shade(u, d, "#fff") + f'<path d="{d}" fill="{b["main"]}" opacity=".08"/>'
            f'<path d="M80 70h80v10H80z" fill="{b["alt"]}"/><rect x="104" y="192" width="32" height="10" rx="3" fill="{b["main"]}"/>'
            f'<path d="M90 96h60l-3 48h-54z" fill="{a}"/><text x="120" y="126" text-anchor="middle" '
            f'font-family="Segoe UI,Arial,sans-serif" font-weight="700" font-size="12" fill="#fff">{b["name"]}</text>'
            f'<path d="M95 150h50" stroke="{b["main"]}" stroke-width="3" opacity=".5"/>')


def toothbrush(u, b, a):
    card = "M72 46h96q8 0 8 8v138q0 8-8 8H72q-8 0-8-8V54q0-8 8-8z"
    brush = lambda x, c: (f'<rect x="{x}" y="70" width="14" height="112" rx="7" fill="{c}"/>'
                          f'<rect x="{x + 2}" y="72" width="10" height="26" rx="2" fill="#fff"/>'
                          f'<path d="M{x + 3} 78h8M{x + 3} 84h8M{x + 3} 90h8" stroke="{a}" stroke-width="2"/>')
    return (f'<path d="{card}" fill="{IVORY}" stroke="{b["main"]}" stroke-width="3"/>'
            f'<rect x="64" y="46" width="112" height="22" rx="8" fill="{b["main"]}"/>'
            f'<text x="120" y="62" text-anchor="middle" font-family="Segoe UI,Arial,sans-serif" font-weight="700" font-size="12" fill="#fff">{b["name"]}</text>'
            + brush(98, a) + brush(128, b["alt"]))


def razors(u, b, a):
    card = "M66 50h108q8 0 8 8v134q0 8-8 8H66q-8 0-8-8V58q0-8 8-8z"
    rz = lambda x: (f'<rect x="{x}" y="96" width="10" height="90" rx="5" fill="{b["main"]}"/>'
                    f'<rect x="{x - 10}" y="80" width="30" height="16" rx="4" fill="{a}"/><rect x="{x - 8}" y="84" width="26" height="3" fill="#fff"/>')
    return (f'<path d="{card}" fill="{IVORY}" stroke="{b["main"]}" stroke-width="3"/>'
            f'<rect x="58" y="50" width="124" height="22" rx="8" fill="{b["main"]}"/>'
            f'<text x="120" y="66" text-anchor="middle" font-family="Segoe UI,Arial,sans-serif" font-weight="700" font-size="12" fill="#fff">{b["name"]}</text>'
            + rz(86) + rz(115) + rz(144))


def box(u, b, a):
    front, top, side = "M72 82h76v118H72z", "M72 82l18-16h76l-18 16z", "M148 82l18-16v118l-18 16z"
    return (f'<path d="{front}" fill="{b["main"]}"/><path d="{top}" fill="{b["alt"]}"/><path d="{side}" fill="#000" opacity=".22"/>'
            f'<path d="{side}" fill="{b["main"]}" opacity=".7"/><circle cx="110" cy="150" r="26" fill="{a}"/>'
            f'<circle cx="110" cy="150" r="16" fill="#fff" opacity=".35"/>'
            f'<rect x="80" y="92" width="60" height="22" rx="5" fill="{IVORY}"/><text x="110" y="108" text-anchor="middle" '
            f'font-family="Segoe UI,Arial,sans-serif" font-weight="700" font-size="11" fill="{b["main"]}">{b["name"]}</text>')


def longbox(u, b, a):
    front, top, side = "M50 120h126v48H50z", "M50 120l14-12h126l-14 12z", "M176 120l14-12v48l-14 12z"
    roll = f'<ellipse cx="196" cy="100" rx="9" ry="9" fill="{a}"/><path d="M64 108h126l-4 -6H62z" fill="{a}" opacity=".7"/>'
    return (roll + f'<path d="{front}" fill="{b["main"]}"/><path d="{top}" fill="{b["alt"]}"/><path d="{side}" fill="#000" opacity=".2"/>'
            f'<path d="{side}" fill="{b["main"]}" opacity=".7"/><path d="M50 156h126v12H50z" fill="{a}"/>'
            f'<path d="M54 128l6 -2v26l-6 2z" fill="#fff" opacity=".2"/>'
            f'<text x="113" y="146" text-anchor="middle" font-family="Segoe UI,Arial,sans-serif" font-weight="700" font-size="14" fill="#fff">{b["name"]}</text>')


def softpack(u, b, a):
    d = "M64 76q0-14 14-16h84q14 2 14 16v108q0 14-14 16H78q-14-2-14-16z"
    return (body_with_shade(u, d, b["main"]) + f'<path d="M64 84h112v10H64z" fill="#fff" opacity=".18"/>'
            f'<circle cx="120" cy="140" r="34" fill="{a}"/><path d="M104 146q16-26 32 0q-16 14-32 0z" fill="#fff"/>'
            f'<rect x="84" y="100" width="72" height="18" rx="9" fill="{IVORY}"/><text x="120" y="113" text-anchor="middle" '
            f'font-family="Segoe UI,Arial,sans-serif" font-weight="700" font-size="11" fill="{b["main"]}">{b["name"]}</text>')


def wipes(u, b, a):
    d = "M54 108q0-14 14-14h104q14 0 14 14v74q0 14-14 14H68q-14 0-14-14z"
    return (body_with_shade(u, d, a) + f'<path d="{d}" fill="#fff" opacity=".1"/>'
            f'<rect x="92" y="86" width="56" height="24" rx="10" fill="{b["main"]}"/><rect x="100" y="92" width="40" height="8" rx="4" fill="#fff" opacity=".4"/>'
            f'<rect x="76" y="132" width="88" height="22" rx="11" fill="{IVORY}"/><text x="120" y="147" text-anchor="middle" '
            f'font-family="Segoe UI,Arial,sans-serif" font-weight="700" font-size="11" fill="{b["main"]}">{b["name"]}</text>'
            f'<path d="M80 170h80" stroke="#fff" stroke-width="4" stroke-linecap="round" opacity=".6"/>')


def pocket(u, b, a):
    one = lambda x, y, c: (f'<rect x="{x}" y="{y}" width="64" height="40" rx="8" fill="{c}"/>'
                           f'<path d="M{x + 14} {y + 10}h36" stroke="#fff" stroke-width="5" stroke-linecap="round" opacity=".7"/>')
    return (one(60, 152, a) + one(116, 152, b["main"]) + one(88, 112, b["alt"]) + one(88, 72, a)
            + f'<text x="120" y="98" text-anchor="middle" font-family="Segoe UI,Arial,sans-serif" font-weight="700" font-size="10" fill="#fff">{b["name"]}</text>')


def tissuebox(u, b, a):
    front, top, side = "M66 104h92v96H66z", "M66 104l20-16h92l-20 16z", "M158 104l20-16v96l-20 16z"
    tissue = "M108 96q-6-26 8-34q14 6 18 22q-8 10-26 12z"
    return (f'<path d="{front}" fill="{b["main"]}"/><path d="{top}" fill="{b["alt"]}"/><path d="{side}" fill="{a}"/>'
            f'<path d="{side}" fill="#000" opacity=".12"/><ellipse cx="122" cy="96" rx="22" ry="5" fill="#000" opacity=".25"/>'
            f'<path d="{tissue}" fill="#fff"/><path d="M66 172h92v10H66z" fill="{a}"/>'
            f'<path d="M80 124q12-12 24 0t24 0t24 0" stroke="{a}" stroke-width="4" fill="none"/>'
            f'<text x="112" y="160" text-anchor="middle" font-family="Segoe UI,Arial,sans-serif" font-weight="700" font-size="13" fill="#fff">{b["name"]}</text>')


def rolls(u, b, a):
    pack = "M56 70q0-8 8-8h112q8 0 8 8v124q0 8-8 8H64q-8 0-8-8z"
    roll = lambda x, y: (f'<rect x="{x}" y="{y}" width="56" height="58" rx="6" fill="{a}"/>'
                         f'<rect x="{x}" y="{y}" width="56" height="58" rx="6" fill="url(#g{u})"/>'
                         f'<ellipse cx="{x + 28}" cy="{y + 4}" rx="10" ry="3" fill="#000" opacity=".15"/>')
    return (roll(62, 72) + roll(122, 72) + roll(62, 136) + roll(122, 136)
            + f'<path d="{pack}" fill="{b["main"]}" opacity=".18"/><path d="{pack}" fill="none" stroke="{b["main"]}" stroke-width="2" opacity=".5"/>'
            f'<rect x="82" y="120" width="76" height="22" rx="11" fill="{b["main"]}"/><text x="120" y="135" text-anchor="middle" '
            f'font-family="Segoe UI,Arial,sans-serif" font-weight="700" font-size="11" fill="#fff">{b["name"]}</text>')


def tub(u, b, a):
    d = "M70 90h100l-8 102q-1 8-9 8H87q-8 0-9-8z"
    return (f'<path d="M78 90q42-46 84 0" stroke="{b["main"]}" stroke-width="5" fill="none"/>'
            + body_with_shade(u, d, a) + f'<rect x="66" y="80" width="108" height="16" rx="6" fill="{b["main"]}"/>'
            f'<rect x="86" y="118" width="68" height="44" rx="8" fill="{IVORY}"/><text x="120" y="138" text-anchor="middle" '
            f'font-family="Segoe UI,Arial,sans-serif" font-weight="700" font-size="11" fill="{b["main"]}">{b["name"]}</text>'
            f'<circle cx="110" cy="150" r="5" fill="{a}"/><circle cx="122" cy="150" r="5" fill="{b["main"]}"/><circle cx="134" cy="150" r="5" fill="{a}"/>')


def sack(u, b, a):
    d = "M78 72q42-10 84 0l10 120q0 8-8 8H76q-8 0-8-8z"
    seeds = "".join(f'<ellipse cx="{x}" cy="{y}" rx="4" ry="2.6" fill="{c}"/>' for x, y, c in
                    [(102, 150, "#8a5a2b"), (114, 156, "#e2b453"), (126, 150, "#6b4a2b"), (138, 157, "#e2b453"), (108, 166, "#b07a3a"),
                     (122, 168, "#6b4a2b"), (134, 168, "#b07a3a")])
    return (body_with_shade(u, d, a) + f'<path d="M78 72q42-10 84 0l-2 12q-40-8-80 0z" fill="{b["main"]}"/>'
            f'<rect x="88" y="98" width="64" height="20" rx="10" fill="{b["main"]}"/><text x="120" y="112" text-anchor="middle" '
            f'font-family="Segoe UI,Arial,sans-serif" font-weight="700" font-size="11" fill="#fff">{b["name"]}</text>'
            f'<ellipse cx="120" cy="158" rx="30" ry="20" fill="#fff" opacity=".6"/>' + seeds)


def bagroll(u, b, a):
    return (f'<path d="M150 112q30 4 30 40v40" stroke="{a}" stroke-width="16" fill="none" opacity=".9"/>'
            f'<rect x="62" y="96" width="96" height="104" rx="12" fill="{a}"/><rect x="62" y="96" width="96" height="104" rx="12" fill="url(#g{u})"/>'
            f'<ellipse cx="110" cy="96" rx="48" ry="10" fill="#555"/><ellipse cx="110" cy="96" rx="14" ry="4" fill="#222"/>'
            f'<rect x="74" y="132" width="72" height="34" rx="8" fill="{b["main"]}"/><text x="110" y="154" text-anchor="middle" '
            f'font-family="Segoe UI,Arial,sans-serif" font-weight="700" font-size="11" fill="#fff">{b["name"]}</text>')


def containers(u, b, a):
    one = lambda y, w: (f'<rect x="{120 - w / 2}" y="{y}" width="{w}" height="34" rx="6" fill="{a}" opacity=".35"/>'
                        f'<rect x="{120 - w / 2}" y="{y}" width="{w}" height="34" rx="6" fill="none" stroke="{a}" stroke-width="2"/>'
                        f'<rect x="{120 - w / 2 - 4}" y="{y - 6}" width="{w + 8}" height="9" rx="4" fill="{b["main"]}"/>')
    return (one(160, 112) + one(116, 100) + one(72, 88)
            + f'<rect x="90" y="166" width="60" height="18" rx="9" fill="{IVORY}"/><text x="120" y="179" text-anchor="middle" '
            f'font-family="Segoe UI,Arial,sans-serif" font-weight="700" font-size="10" fill="{b["main"]}">{b["name"]}</text>')


def cups(u, b, a):
    cup = lambda y: f'<path d="M84 {y}h72l-10 58H94z" fill="{IVORY}" stroke="{a}" stroke-width="2"/><rect x="80" y="{y - 5}" width="80" height="8" rx="4" fill="{a}"/>'
    return (cup(64) + cup(80) + cup(96) + cup(112) + f'<path d="M94 170h52l-2 30h-48z" fill="{b["main"]}"/>'
            f'<path d="M87 122h66l-9 48H96z" fill="{b["main"]}"/><text x="120" y="150" text-anchor="middle" '
            f'font-family="Segoe UI,Arial,sans-serif" font-weight="700" font-size="11" fill="#fff">{b["name"]}</text>')


def buds(u, b, a):
    d = "M76 104h88v88q0 8-8 8H84q-8 0-8-8z"
    sticks = "".join(f'<path d="M{x} 104V{t}" stroke="#D9CFC2" stroke-width="3"/><ellipse cx="{x}" cy="{t}" rx="5.5" ry="7.5" fill="#fff" stroke="#CFC4B5" stroke-width="1.5"/>'
                     for x, t in [(92, 70), (104, 62), (116, 72), (128, 60), (140, 68), (150, 76)])
    return (sticks + f'<path d="{d}" fill="{a}" opacity=".45"/><path d="{d}" fill="none" stroke="{a}" stroke-width="2"/>'
            f'<rect x="72" y="98" width="96" height="12" rx="5" fill="{b["main"]}"/>'
            f'<rect x="86" y="134" width="68" height="26" rx="8" fill="{b["main"]}"/><text x="120" y="151" text-anchor="middle" '
            f'font-family="Segoe UI,Arial,sans-serif" font-weight="700" font-size="11" fill="#fff">{b["name"]}</text>')


def soaps(u, b, a):
    bar = lambda x, y, c: (f'<rect x="{x}" y="{y}" width="78" height="34" rx="14" fill="{c}"/>'
                           f'<rect x="{x}" y="{y}" width="78" height="12" rx="6" fill="#fff" opacity=".3"/>')
    return (bar(52, 166, a) + bar(110, 166, b["alt"]) + bar(80, 130, b["main"]) + bar(66, 94, a)
            + f'<text x="119" y="152" text-anchor="middle" font-family="Segoe UI,Arial,sans-serif" font-weight="700" font-size="12" fill="#fff">{b["name"]}</text>'
            f'<circle cx="160" cy="80" r="8" fill="#fff" stroke="{a}" stroke-width="2"/><circle cx="174" cy="96" r="5" fill="#fff" stroke="{a}" stroke-width="2"/>')


def gloves(u, b, a):
    g = ("M0 0v-46q0-6 6-6t6 6v30h2v-42q0-6 6-6t6 6v42h2v-38q0-6 6-6t6 6v38h2v-30q0-6 6-6t6 6v58q0 26-26 30v30h-38v-30q-10-8-12-20l-8-22q-2-6 4-8t9 4z")
    return (f'<g transform="translate(66 120)"><path d="{g}" fill="{a}"/><path d="M8 66h38v12H8z" fill="{b["main"]}"/></g>'
            f'<g transform="translate(116 130) rotate(8)"><path d="{g}" fill="{a}" opacity=".85"/><path d="M8 66h38v12H8z" fill="{b["alt"]}"/></g>'
            f'<text x="120" y="226" text-anchor="middle" font-family="Segoe UI,Arial,sans-serif" font-weight="700" font-size="11" fill="{b["main"]}"></text>')


def sponges(u, b, a):
    sp = lambda y: (f'<rect x="64" y="{y}" width="112" height="30" rx="8" fill="{a}"/>'
                    f'<rect x="64" y="{y}" width="112" height="10" rx="5" fill="{b["main"]}"/>'
                    + "".join(f'<circle cx="{x}" cy="{y + 20}" r="2.4" fill="#000" opacity=".12"/>' for x in range(76, 170, 12)))
    return (sp(166) + sp(128) + sp(90) + f'<rect x="88" y="66" width="64" height="20" rx="10" fill="{b["main"]}"/>'
            f'<text x="120" y="80" text-anchor="middle" font-family="Segoe UI,Arial,sans-serif" font-weight="700" font-size="10" fill="#fff">{b["name"]}</text>')


def pillow(u, b, a):
    d = "M50 110q4-26 30-28q40 6 80 0q26 2 30 28q-6 22 0 44q-4 26-30 28q-40-6-80 0q-26-2-30-28q6-22 0-44z"
    return (body_with_shade(u, d, "#FFFFFF") + f'<path d="{d}" fill="{a}" opacity=".25"/>'
            f'<path d="M62 132q58 6 116 0" stroke="{a}" stroke-width="2" fill="none" stroke-dasharray="5 5"/>'
            f'<rect x="150" y="150" width="34" height="22" rx="4" fill="{b["main"]}"/><text x="167" y="165" text-anchor="middle" '
            f'font-family="Segoe UI,Arial,sans-serif" font-weight="700" font-size="7" fill="#fff">{b["name"]}</text>')


def towels(u, b, a):
    t = lambda y, c: (f'<rect x="60" y="{y}" width="120" height="32" rx="10" fill="{c}"/>'
                      f'<path d="M60 {y + 22}h120" stroke="#fff" stroke-width="3" opacity=".5"/>')
    return (t(168, b["main"]) + t(134, a) + t(100, b["alt"]) + t(66, a)
            + f'<rect x="150" y="62" width="30" height="16" rx="3" fill="{IVORY}"/><text x="165" y="73" text-anchor="middle" '
            f'font-family="Segoe UI,Arial,sans-serif" font-weight="700" font-size="6" fill="{b["main"]}">{b["name"]}</text>')


def hanger(u, b, a):
    return (f'<path d="M120 40v34" stroke="{b["main"]}" stroke-width="3"/><circle cx="120" cy="38" r="6" fill="none" stroke="{b["main"]}" stroke-width="3"/>'
            f'<circle cx="120" cy="132" r="58" fill="{a}"/><circle cx="120" cy="132" r="58" fill="url(#g{u})"/>'
            f'<circle cx="120" cy="132" r="42" fill="none" stroke="#fff" stroke-width="3" opacity=".6"/>'
            f'<path d="M104 140q16-34 32 0q-16 14-32 0z" fill="#fff"/><rect x="88" y="150" width="64" height="18" rx="9" fill="{b["main"]}"/>'
            f'<text x="120" y="163" text-anchor="middle" font-family="Segoe UI,Arial,sans-serif" font-weight="700" font-size="10" fill="#fff">{b["name"]}</text>')


SHAPES = {f.__name__: f for f in (bottle, pump, jug, spray, ducknose, aerosol, tube, toothbrush, razors, box, longbox, softpack,
                                  wipes, pocket, tissuebox, rolls, tub, sack, bagroll, containers, cups, buds, soaps, gloves,
                                  sponges, pillow, towels, hanger)}


def product_art(ptype, brand_key, uid="p"):
    shape, accent, tint = TYPES[ptype]
    b = BRANDS[brand_key]
    art = SHAPES[shape](uid, b, accent)
    return (f'<defs>{shade(uid, b["main"])}<radialGradient id="bg{uid}" cx=".5" cy=".38" r=".7">'
            f'<stop offset="0" stop-color="#fff"/><stop offset="1" stop-color="{tint}"/></radialGradient></defs>'
            f'<rect width="240" height="240" fill="url(#bg{uid})"/>'
            f'<ellipse cx="120" cy="204" rx="66" ry="8" fill="{INK}" opacity=".10"/>{art}')


def product_cut(ptype, brand_key, uid="c"):
    """The same pack with no backdrop, for the 3D hero stage."""
    shape, accent, _ = TYPES[ptype]
    b = BRANDS[brand_key]
    return f'<defs>{shade(uid, b["main"])}</defs>{SHAPES[shape](uid, b, accent)}'


HERO_CUTS = [("liquid-detergent", "naqaa"), ("facial-tissues", "sana"), ("dishwashing-liquid", "daralbait"),
             ("shampoo-for-normal-hair", "khaleej")]


# ---------- category icons (64x64 line icons on a tinted disc) ----------

CATS = {
    "personal-care": ("#E7F1EC", "M24 18h16v6l4 4v24q0 4-4 4H24q-4 0-4-4V28l4-4z M28 12h8v6h-8z M24 36h16"),
    "home-cleaning": ("#E3EFF7", "M22 26h14l8 4v4l-6 1-2-3h-6v3 M24 32v20q0 3 3 3h12q3 0 3-3V36 M27 40h12"),
    "laundry": ("#E8EEF8", "M16 14h32v38H16z M16 22h32 M22 18h2 M28 18h2 M32 38m-10 0a10 10 0 1 0 20 0a10 10 0 1 0-20 0 M26 38q6-4 12 0"),
    "kitchen": ("#F6EFE3", "M18 30h28v4q0 14-14 14t-14-14z M14 30h36 M26 22q2-4 0-8 M32 22q2-4 0-8 M38 22q2-4 0-8"),
    "tissues": ("#F1ECF7", "M14 30h36v20H14z M14 30l6-6h24l6 6 M26 26q-2-10 6-14q8 4 6 14"),
    "mother-baby": ("#FCF1E4", "M32 20a8 8 0 1 0 0.1 0 M20 52q0-16 12-16t12 16z M28 16q4-6 8 0"),
    "elderly-care": ("#EAF0F6", "M28 18a6 6 0 1 0 0.1 0 M24 26h8l4 12h8 M28 26l-4 26 M36 38l-2 14 M44 38v16"),
    "pets": ("#F8EFDC", "M22 24a4 5 0 1 0 0.1 0 M42 24a4 5 0 1 0 0.1 0 M16 34a4 5 0 1 0 0.1 0 M48 34a4 5 0 1 0 0.1 0 M32 34q10 0 12 12q0 6-6 6q-3 0-6-2q-3 2-6 2q-6 0-6-6q2-12 12-12z"),
    "car-care": ("#E6F2EA", "M14 40v-8l6-10h24l6 10v8 M14 40h36v6H14z M20 46v4 M44 46v4 M20 32h24 M22 38h2 M40 38h2"),
    "home-essentials": ("#F4ECE2", "M14 32 32 16l18 16 M18 30v22h28V30 M28 52V40h8v12"),
}


def cat_icon(tint, d):
    return (f'<circle cx="32" cy="32" r="32" fill="{tint}"/>'
            f'<path d="{d}" fill="none" stroke="{GREEN}" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>')


# ---------- hero and logo ----------

def logo():
    """Brand mark (approved by the owner): a white doorway arch ("dar", home) on a blue tile, an orange threshold
    and the three dots of the letter چ. Same drawing as static/img/brand/mark-blue.svg (tools/brand/gen_logo.py)."""
    return ('<g transform="scale(.64)"><rect width="100" height="100" rx="24" fill="#1F5FA8"/>'
            '<path d="M24 78V46a26 26 0 0 1 52 0v32" fill="none" stroke="#FFFFFF" stroke-width="8" stroke-linecap="round"/>'
            '<path d="M16 82h68" stroke="#F28C28" stroke-width="7" stroke-linecap="round"/>'
            '<circle cx="42" cy="49" r="6" fill="#F28C28"/><circle cx="58" cy="49" r="6" fill="#F28C28"/>'
            '<circle cx="50" cy="63" r="6" fill="#F28C28"/></g>')


def main():
    out = IMG / "p"
    out.mkdir(parents=True, exist_ok=True)
    n = 0
    for t in TYPES:
        for bk in BRANDS:
            (out / f"{t}-{bk}.svg").write_text(svg("0 0 240 240", product_art(t, bk)), encoding="utf-8")
            n += 1
    (out / "cut").mkdir(exist_ok=True)
    for t, bk in HERO_CUTS:
        (out / "cut" / f"{t}-{bk}.svg").write_text(svg("40 30 160 190", product_cut(t, bk)), encoding="utf-8")
    for slug, (tint, d) in CATS.items():
        (IMG / f"cat-{slug}.svg").write_text(svg("0 0 64 64", cat_icon(tint, d)), encoding="utf-8")
    items = [("liquid-detergent", "naqaa", 96, .58), ("facial-tissues", "sana", 172, .54), ("dishwashing-liquid", "daralbait", 244, .6),
             ("toilet-rolls", "khaleej", 314, .54)]
    (IMG / "hero.svg").write_text(svg("0 0 640 360", hero_scene(items)), encoding="utf-8")
    (IMG / "sadu.svg").write_text(sadu_svg(), encoding="utf-8")
    (IMG / "logo-mark.svg").write_text(svg("0 0 64 64", logo()), encoding="utf-8")
    print(f"{n} product illustrations, {len(CATS)} category icons, hero and logo written to {IMG}")


SADU_RED, SADU_BLACK = "#8E2B22", "#2A211B"


def sadu_tile():
    """One repeat of a Sadu-style band (the Bedouin weaving of old Kuwait): zigzag teeth, a diamond, edge stripes."""
    return (f'<rect width="48" height="16" fill="{SADU_RED}"/><rect width="48" height="2" fill="{SADU_BLACK}"/>'
            f'<rect y="14" width="48" height="2" fill="{SADU_BLACK}"/>'
            f'<path d="M0 2l6 5 6-5 6 5 6-5 6 5 6-5 6 5 6-5" fill="none" stroke="{IVORY}" stroke-width="1.4"/>'
            f'<path d="M0 14l6-5 6 5 6-5 6 5 6-5 6 5 6-5 6 5" fill="none" stroke="{GOLD}" stroke-width="1.4"/>'
            f'<path d="M24 4l4 4-4 4-4-4z" fill="{IVORY}"/><path d="M24 6l2 2-2 2-2-2z" fill="{SADU_BLACK}"/>'
            f'<path d="M0 4l4 4-4 4M48 4l-4 4 4 4" fill="{IVORY}"/>')


def dhow(x, y, s):
    """A boom (traditional Kuwaiti dhow) under sail."""
    return (f'<g transform="translate({x} {y}) scale({s})">'
            f'<path d="M0 40q60 22 150 0l-14 18q-60 10-120 0z" fill="#6B4528"/>'
            f'<path d="M4 42q70 16 142 -1" stroke="{GOLD}" stroke-width="2" fill="none"/>'
            f'<path d="M58 42V-44M98 40V-20" stroke="#4A3020" stroke-width="3"/>'
            f'<path d="M58 -44q-44 40-46 78l46-2z" fill="{IVORY}"/><path d="M58 -44q-20 40-18 76" stroke="{BEIGE}" stroke-width="2" fill="none"/>'
            f'<path d="M98 -20q-30 28-32 58l32-1z" fill="#F3E9D8"/>'
            f'<path d="M58 -44l-6-6M98 -20l-5-5" stroke="#4A3020" stroke-width="2"/>'
            f'<path d="M150 40l22-12" stroke="#4A3020" stroke-width="3"/></g>')


def kuwaiti_house(x, y):
    """Old Kuwaiti mud-brick house: crenellated parapet, rain spouts, shuttered windows and a studded wooden door."""
    studs = "".join(f'<circle cx="{x + 96 + cx}" cy="{y + 104 + cy}" r="1.8" fill="{GOLD}"/>'
                    for cx in (8, 20, 32, 44) for cy in (10, 26, 42, 58, 74))
    teeth = "".join(f'<path d="M{x + i} {y}h12v-10h-12z" fill="#D2AE7C"/>' for i in range(4, 230, 22))
    return (f'<rect x="{x}" y="{y}" width="236" height="190" fill="#DDBB8A"/>'
            f'<rect x="{x}" y="{y}" width="236" height="190" fill="url(#mud)"/>' + teeth +
            f'<rect x="{x}" y="{y}" width="236" height="8" fill="#C9A26E"/>'
            f'<path d="M{x + 30} {y + 12}h-14v6h14zM{x + 206} {y + 12}h14v6h-14z" fill="#6B4528"/>'
            f'<path d="M{x + 84} {y + 190}V{y + 104}q0-34 44-34t44 34v86z" fill="#C9A26E"/>'
            f'<path d="M{x + 94} {y + 190}V{y + 108}q0-26 34-26t34 26v82z" fill="#7A4E2C"/>'
            f'<path d="M{x + 128} {y + 84}V{y + 190}" stroke="#5A3820" stroke-width="2"/>' + studs +
            f'<circle cx="{x + 122}" cy="{y + 150}" r="3" fill="{GOLD}"/><circle cx="{x + 134}" cy="{y + 150}" r="3" fill="{GOLD}"/>'
            f'<rect x="{x + 22}" y="{y + 60}" width="40" height="46" rx="3" fill="#7A4E2C"/>'
            f'<path d="M{x + 42} {y + 60}v46M{x + 22} {y + 83}h40" stroke="#C9A26E" stroke-width="3"/>'
            f'<rect x="{x + 194}" y="{y + 60}" width="30" height="46" rx="3" fill="#7A4E2C"/>'
            f'<path d="M{x + 209} {y + 60}v46" stroke="#C9A26E" stroke-width="3"/>'
            f'<path d="M{x} {y + 30}h236" stroke="#C9A26E" stroke-width="2" opacity=".6"/>')


def palm(x, y):
    fronds = "".join(f'<path d="M{x} {y}q{dx * .5} {dy - 14} {dx} {dy}" stroke="#3F6B3A" stroke-width="7" fill="none" stroke-linecap="round"/>'
                     for dx, dy in ((-46, 10), (-36, -14), (40, 12), (34, -16), (-6, -30), (14, 22), (-20, 26)))
    return (f'<path d="M{x + 8} {y + 150}q-14-70 -8-150" stroke="#8A6A45" stroke-width="10" fill="none" stroke-linecap="round"/>'
            + "".join(f'<path d="M{x - 2} {y + 20 + i * 18}l12 -4" stroke="#6E5235" stroke-width="2"/>' for i in range(7))
            + fronds + f'<circle cx="{x - 4}" cy="{y + 8}" r="5" fill="#B5652B"/><circle cx="{x + 6}" cy="{y + 10}" r="5" fill="#9C5524"/>')


def hero_scene(items):
    """Old Kuwait at sunset: a boom under sail, a mud-brick house with a studded door, a palm, and the shop's shelf."""
    shelf = ""
    for i, (t, br, x, s) in enumerate(items):
        shape, accent, _tint = TYPES[t]
        art = SHAPES[shape](f"h{i}", BRANDS[br], accent)
        shelf += (f'<g transform="translate({x} {300 - 200 * s}) scale({s})">'
                  f'<ellipse cx="120" cy="201" rx="58" ry="6" fill="{INK}" opacity=".18"/>{art}</g>')
    defs = "".join(shade(f"h{i}", "#000") for i in range(len(items)))
    gulls = "".join(f'<path d="M{x} {y}q5-5 10 0q5-5 10 0" stroke="#5E412A" stroke-width="1.8" fill="none" opacity=".7"/>'
                    for x, y in ((150, 70), (178, 58), (204, 76)))
    waves = "".join(f'<path d="M{x} {y}q10-4 20 0" stroke="#fff" stroke-width="1.5" fill="none" opacity=".35"/>'
                    for x, y in ((30, 214), (120, 224), (210, 212), (70, 236), (260, 240), (160, 246)))
    return (f'<defs>{defs}<linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#F6D9A0"/>'
            f'<stop offset=".55" stop-color="#F8E7C8"/><stop offset="1" stop-color="#F4E9D8"/></linearGradient>'
            f'<linearGradient id="sea" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#3F7F86"/><stop offset="1" stop-color="#25555E"/></linearGradient>'
            f'<linearGradient id="mud" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".18"/>'
            f'<stop offset="1" stop-color="#000" stop-opacity=".12"/></linearGradient>'
            f'<linearGradient id="wood" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="#94694A"/><stop offset="1" stop-color="{BROWN}"/></linearGradient>'
            f'<pattern id="sadu" width="48" height="16" patternUnits="userSpaceOnUse">{sadu_tile()}</pattern>'
            f'<clipPath id="frame"><rect width="640" height="360" rx="28"/></clipPath></defs>'
            f'<g clip-path="url(#frame)"><rect width="640" height="360" fill="url(#sky)"/>'
            f'<circle cx="240" cy="168" r="58" fill="#F2B45A" opacity=".55"/><circle cx="240" cy="168" r="36" fill="#EE9F45" opacity=".75"/>'
            + gulls +
            '<path d="M0 196h640v164H0z" fill="url(#sea)"/><path d="M0 196h640" stroke="#fff" stroke-width="2" opacity=".35"/>'
            '<ellipse cx="240" cy="202" rx="70" ry="4" fill="#F7C77A" opacity=".55"/>' + waves + dhow(36, 150, .78) +
            '<path d="M360 300V190h280v110z" fill="#D9C29C"/>' + kuwaiti_house(386, 110) + palm(352, 150) +
            '<path d="M0 300h640v60H0z" fill="#E7D4B4"/><rect x="0" y="296" width="640" height="14" fill="url(#wood)"/>'
            '<rect x="0" y="338" width="640" height="16" fill="url(#sadu)"/>' + shelf + '</g>')


def sadu_svg():
    return svg("0 0 48 16", sadu_tile())


if __name__ == "__main__":
    main()
