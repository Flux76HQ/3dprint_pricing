"""Spoolman's label designs, drawn here: what a design may hold, how its `{placeholders}` are filled in, and the PDF of the labels of some spools.

A design is made in Spoolman (Settings -> Label designs) and kept there as one JSON array, the setting `label_designs`. An administrator imports them here
(`spool_labels.py`); they are kept in the business's shared preferences (`spool_label_designs`), so they are in a backup, and nothing is read from Spoolman
again to draw a label except the spool itself. All geometry is in millimetres, from the top left corner of the label.

A design holds four kinds of element, and no other: a QR code (`qr`), text with `{placeholders}` (`text`), the colour of the filament (`swatch`) and a plain
rectangle (`rect`). A design or an element that is none of these, or has no usable size, is left out on import and counted, so the screen can say so; a label
is never drawn from a part that is not understood. Every value is checked and clamped here, whoever wrote it.

The placeholders follow Spoolman's own (`client_v2/src/lib/labels/template.ts`, version 0.26): `{path}` is the value, or `?` when there is none;
`{prefix{path}suffix}` is dropped as a whole when there is none; `\\n` breaks the line; `**bold**` loses its marks (bold is a property of the whole text element).
Spoolman's REST answer names its fields in snake case; `FIELDS` maps each placeholder to the field that holds it.

Not drawn: the Spoolman logo in the middle of a QR code. The code is always made with the highest error correction, so it scans with or without it.
"""
import json
import math
import re
from io import BytesIO

import segno
from reportlab.lib.colors import Color, HexColor
from reportlab.lib.units import mm
from reportlab.lib.utils import simpleSplit
from reportlab.pdfgen.canvas import Canvas

from . import invoice_docs
from .http import ApiError

MAX_DESIGNS = 30
MAX_ELEMENTS = 40
MAX_NAME = 60
MAX_TEXT = 500
MAX_URL = 200
LABEL_MM = (5.0, 300.0)                  # the smallest and the largest side of a label
SPAN_MM = (-500.0, 500.0)                # where an element may sit
KINDS = ("spool", "filament")
ENCODINGS = ("scheme", "url", "custom")
ALIGNS = ("left", "center", "right")
HEX = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
LINE_HEIGHT = 1.15                       # as Spoolman sets its text
PLACEHOLDER_SWATCH = "#9aa0a6"
MISSING = "?"


# --- what a design may hold ----------------------------------------------------------------------------------------

def _number(value, low, high, default=None):
    """A finite number clamped into [low, high]; `default` (None: no usable value) when it is not a number at all."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return default
    return round(min(max(float(value), low), high), 3)


def _text(value, limit) -> str:
    return re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", value)[:limit] if isinstance(value, str) else ""


def _colour(value, default) -> str:
    return value if isinstance(value, str) and HEX.match(value) else default


def _element(raw):
    """The element as it is kept, or None when it is not one of the four kinds or has no usable position and size."""
    if not isinstance(raw, dict):
        return None
    kind = raw.get("type")
    x, y = _number(raw.get("x"), *SPAN_MM), _number(raw.get("y"), *SPAN_MM)
    if kind not in ("qr", "text", "swatch", "rect") or x is None or y is None:
        return None
    out = {"type": kind, "x": x, "y": y}
    if kind == "qr":
        size = _number(raw.get("size"), 3, LABEL_MM[1])
        encoding = raw.get("encoding") if raw.get("encoding") in ENCODINGS else "scheme"
        template = _text(raw.get("urlTemplate"), MAX_URL)
        if size is None or (encoding == "custom" and "{id}" not in template):
            return None
        out.update(size=size, encoding=encoding, logo=bool(raw.get("logo")))
        if encoding == "custom":
            out["urlTemplate"] = template
    elif kind == "text":
        width, font = _number(raw.get("w"), 1, LABEL_MM[1]), _number(raw.get("fontSize"), 0.5, 50)
        if width is None or font is None:
            return None
        out.update(w=width, fontSize=font, bold=bool(raw.get("bold")), align=raw.get("align") if raw.get("align") in ALIGNS else "left",
                   color=_colour(raw.get("color"), "#000000"), wrap=raw.get("wrap") is not False, template=_text(raw.get("template"), MAX_TEXT))
    else:
        width, height = _number(raw.get("w"), 0, LABEL_MM[1]), _number(raw.get("h"), 0, LABEL_MM[1])
        if width is None or height is None:
            return None
        out.update(w=width, h=height, radius=_number(raw.get("radius"), 0, 50, 0))
        if kind == "rect":
            out.update(fill=_colour(raw.get("fill"), ""), stroke=_colour(raw.get("stroke"), ""), strokeWidth=_number(raw.get("strokeWidth"), 0, 10, 0))
    return out


def normalise_design(raw) -> "tuple[dict, int] | None":
    """(design as it is kept, elements left out) of one design of Spoolman, or None when it cannot be a label (no id, name or usable size)."""
    if not isinstance(raw, dict) or not isinstance(raw.get("id"), str) or not raw["id"].strip() or len(raw["id"]) > 64:
        return None
    label = raw.get("label") if isinstance(raw.get("label"), dict) else {}
    width, height = _number(label.get("w"), -math.inf, math.inf), _number(label.get("h"), -math.inf, math.inf)
    if width is None or height is None or not all(LABEL_MM[0] <= side <= LABEL_MM[1] for side in (width, height)):
        return None                                                                     # a label that is not 5 to 300 mm on a side is not a label, whatever it is clamped to
    name = _text(raw.get("name"), MAX_NAME).strip()
    if width is None or height is None or not name:
        return None
    elements = [_element(e) for e in (raw.get("elements") if isinstance(raw.get("elements"), list) else [])[:MAX_ELEMENTS]]
    kept = [e for e in elements if e]
    return ({"id": raw["id"].strip(), "name": name, "kind": raw.get("kind") if raw.get("kind") in KINDS else "spool",
             "label": {"w": width, "h": height}, "elements": kept}, len(elements) - len(kept))


def validated_designs(value) -> list:
    """The designs of a preferences document (a restored backup, a saved setting), each checked again; ApiError when it is not a list."""
    if not isinstance(value, list) or len(value) > MAX_DESIGNS:
        raise ApiError(400, "spool_label.err_designs")
    found = [normalise_design(d) for d in value]
    return [d for d, _ in (f for f in found if f)]


# --- the placeholders ----------------------------------------------------------------------------------------------

def _num(value):
    """A number the way Spoolman shows it: at most two decimals and no trailing zeros (800.0 is "800", 19.5 is "19.5")."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return f"{round(value, 2):.2f}".rstrip("0").rstrip(".")


def _day(value):
    return value[:10] if isinstance(value, str) and value else None


def _spool_first(binding, key, fallback=None):
    spool, filament = binding.get("spool") or {}, binding.get("filament") or {}
    return spool.get(key) if spool.get(key) is not None else filament.get(fallback or key)


def _used(b):
    spool = b.get("spool")
    if not spool:
        return None
    initial = _spool_first(b, "initial_weight", "weight")
    return None if initial is None or spool.get("remaining_weight") is None else _num(initial - spool["remaining_weight"])


def _colour_of(b):
    colours = colours_of(b.get("filament") or {})
    return colours[0] if colours else None


# placeholder -> what the REST answer holds, for a spool, its filament and the vendor
FIELDS = {
    "spool.id": lambda b: (b.get("spool") or {}).get("id"),
    "spool.location": lambda b: (b.get("spool") or {}).get("location"),
    "spool.lot": lambda b: (b.get("spool") or {}).get("lot_nr"),
    "spool.comment": lambda b: (b.get("spool") or {}).get("comment"),
    "spool.remaining": lambda b: _num((b.get("spool") or {}).get("remaining_weight")),
    "spool.initial": lambda b: _num(_spool_first(b, "initial_weight", "weight") if b.get("spool") else None),
    "spool.used": _used,
    "spool.price": lambda b: _num(_spool_first(b, "price")) if b.get("spool") else None,
    "spool.spoolWeight": lambda b: _num(_spool_first(b, "spool_weight")) if b.get("spool") else None,
    "spool.registered": lambda b: _day((b.get("spool") or {}).get("registered")),
    "spool.firstUsed": lambda b: _day((b.get("spool") or {}).get("first_used")),
    "spool.lastUsed": lambda b: _day((b.get("spool") or {}).get("last_used")),
    "filament.id": lambda b: (b.get("filament") or {}).get("id"),
    "filament.name": lambda b: (b.get("filament") or {}).get("name"),
    "filament.material": lambda b: (b.get("filament") or {}).get("material"),
    "filament.diameter": lambda b: _num((b.get("filament") or {}).get("diameter")),
    "filament.density": lambda b: _num((b.get("filament") or {}).get("density")),
    "filament.weight": lambda b: _num((b.get("filament") or {}).get("weight")),
    "filament.spoolWeight": lambda b: _num((b.get("filament") or {}).get("spool_weight")),
    "filament.price": lambda b: _num((b.get("filament") or {}).get("price")),
    "filament.nozzleTemp": lambda b: _num((b.get("filament") or {}).get("settings_extruder_temp")),
    "filament.bedTemp": lambda b: _num((b.get("filament") or {}).get("settings_bed_temp")),
    "filament.color": _colour_of,
    "filament.articleNumber": lambda b: (b.get("filament") or {}).get("article_number"),
    "filament.comment": lambda b: (b.get("filament") or {}).get("comment"),
    "filament.externalId": lambda b: (b.get("filament") or {}).get("external_id"),
    "filament.registered": lambda b: _day((b.get("filament") or {}).get("registered")),
    "filament.vendor.name": lambda b: (b.get("vendor") or {}).get("name"),
    "vendor.name": lambda b: (b.get("vendor") or {}).get("name"),
    "vendor.emptyWeight": lambda b: _num((b.get("vendor") or {}).get("empty_spool_weight")),
    "vendor.comment": lambda b: (b.get("vendor") or {}).get("comment"),
    "vendor.externalId": lambda b: (b.get("vendor") or {}).get("external_id"),
    "vendor.registered": lambda b: _day((b.get("vendor") or {}).get("registered")),
}
EXTRA = re.compile(r"^(spool|filament|vendor)\.extra\.(.+)$")


def colours_of(filament: dict) -> list:
    """The colours of a filament as `#rrggbb`: every colour of a multi-colour one, else its single colour, else none."""
    found = [c.strip().lower() for c in str(filament.get("multi_color_hexes") or "").split(",") if c.strip()] or [str(filament.get("color_hex") or "").lower()]
    return [f"#{c.lstrip('#')}" for c in found if re.fullmatch(r"#?[0-9a-f]{6}", c)]


def _path(path: str, binding: dict) -> str:
    extra = EXTRA.match(path)
    if extra:
        raw = ((binding.get(extra.group(1)) or {}).get("extra") or {}).get(extra.group(2))
        if raw is None:
            return MISSING
        try:
            parsed = json.loads(raw)
        except (TypeError, ValueError):
            return str(raw) or MISSING
        if parsed is None or parsed == "":
            return MISSING
        return json.dumps(parsed) if isinstance(parsed, (bool, list, dict)) else str(parsed)
    field = FIELDS.get(path)
    value = field(binding) if field else None
    return MISSING if value is None or value == "" else str(value)


def resolve_template(template: str, binding: dict) -> str:
    """The text of a template for one spool (`binding` is `{"spool", "filament", "vendor"}`, the parts of Spoolman's answer; a filament label has no spool)."""
    out = template
    for match in re.finditer(r"\{(?:[^}{]|\{[^}{]*\})*\}", template, re.S):
        text, braces = match.group(0), match.group(0).count("{")
        if braces == 1:
            out = out.replace(text, _path(text.strip("{}"), binding), 1)
        elif braces == 2:
            parts = re.match(r"\{(.*?)\{(.*?)\}(.*?)\}", text, re.S)
            if parts:
                value = _path(parts.group(2), binding)
                out = out.replace(text, "" if value == MISSING else parts.group(1) + value + parts.group(3), 1)
    return re.sub(r"\*\*(.*?)\*\*", r"\1", out, flags=re.S)


# --- the PDF ------------------------------------------------------------------------------------------------------

def qr_content(element: dict, kind: str, subject: int, base_url: str) -> str:
    """What the QR code says: the way Spoolman's own scanner reads (`WEB+SPOOLMAN:S-<id>`, `F-<id>` for a filament), the address of its page, or the design's own address."""
    if element["encoding"] == "custom":
        return element["urlTemplate"].replace("{id}", str(subject))
    if element["encoding"] == "url":
        return f"{base_url.rstrip('/')}/{kind}/show/{subject}"
    return f"WEB+SPOOLMAN:{'F' if kind == 'filament' else 'S'}-{subject}"


class Page:
    """Where a design goes on a page: the page is the label (`page` is None), or a page of another size (the printer's label) that the label is turned onto
    when its long side runs the other way, and made smaller when it does not fit. `rotation` is 90 or 270 degrees: which way up the label ends up."""

    def __init__(self, label: tuple, page: "tuple | None", rotation: int = 90):
        self.w, self.h = label
        self.page = page or label
        self.turn = bool(page) and (label[0] > label[1]) != (page[0] > page[1])
        shown_w, shown_h = (self.h, self.w) if self.turn else (self.w, self.h)
        self.scale = min(1.0, self.page[0] / shown_w, self.page[1] / shown_h)
        self.offset = ((self.page[0] - shown_w * self.scale) / 2, (self.page[1] - shown_h * self.scale) / 2)
        self.rotation = rotation
        self.shown = (shown_w * self.scale, shown_h * self.scale)

    def start(self, canvas: Canvas) -> None:
        """Moves the canvas so that (0, 0) is the bottom left corner of the label as it is drawn, in millimetres."""
        canvas.translate(self.offset[0] * mm, self.offset[1] * mm)
        if self.turn and self.rotation == 90:
            canvas.translate(self.shown[0] * mm, 0)
            canvas.rotate(90)
        elif self.turn:
            canvas.translate(0, self.shown[1] * mm)
            canvas.rotate(-90)
        canvas.scale(self.scale * mm, self.scale * mm)


def _draw_qr(c: Canvas, el: dict, content: str, page_h: float) -> None:
    grid = segno.make(content or " ", error="h", micro=False).matrix
    count = len(grid)
    step = el["size"] / count
    c.setFillColor(HexColor("#000000"))
    for row, line in enumerate(grid):
        col = 0
        while col < count:
            if not line[col]:
                col += 1
                continue
            start = col
            while col < count and line[col]:
                col += 1
            c.rect(el["x"] + start * step, page_h - el["y"] - (row + 1) * step, (col - start) * step, step, stroke=0, fill=1)


def _draw_swatch(c: Canvas, el: dict, colours: list, page_h: float) -> None:
    x, y, w, h = el["x"], page_h - el["y"] - el["h"], el["w"], el["h"]
    c.saveState()
    shape = c.beginPath()
    shape.roundRect(x, y, w, h, min(el["radius"], w / 2, h / 2))
    c.clipPath(shape, stroke=0, fill=0)
    if len(colours) > 1:
        c.linearGradient(x, y, x + w, y, [HexColor(v) for v in colours], [i / (len(colours) - 1) for i in range(len(colours))])
    else:
        c.setFillColor(HexColor(colours[0] if colours else PLACEHOLDER_SWATCH))
        c.rect(x, y, w, h, stroke=0, fill=1)
    c.restoreState()
    c.setStrokeColor(Color(0, 0, 0, alpha=0.35))
    c.setLineWidth(0.12)
    c.roundRect(x, y, w, h, min(el["radius"], w / 2, h / 2), stroke=1, fill=0)


def _draw_text(c: Canvas, el: dict, text: str, page_h: float, fonts: tuple) -> None:
    font = fonts[1] if el["bold"] else fonts[0]
    lines = []                                                                          # the canvas is in millimetres, so sizes and widths are too
    for line in text.split("\n"):
        lines += (simpleSplit(line, font, el["fontSize"], el["w"]) or [""]) if el["wrap"] else [line]
    line_height = el["fontSize"] * LINE_HEIGHT
    c.saveState()
    if not el["wrap"]:
        clip = c.beginPath()
        clip.rect(el["x"], page_h - el["y"] - line_height * len(lines) - el["fontSize"] * 0.3, el["w"], line_height * len(lines) + el["fontSize"] * 0.3)
        c.clipPath(clip, stroke=0, fill=0)
    c.setFillColor(HexColor(el["color"]))
    c.setFont(font, el["fontSize"])                                                     # the canvas is in millimetres, so the font size is too
    for number, line in enumerate(lines):
        baseline = page_h - el["y"] - number * line_height - el["fontSize"] * (LINE_HEIGHT / 2 + 0.32)
        width = c.stringWidth(line, font, el["fontSize"])
        left = el["x"] + {"left": 0, "center": (el["w"] - width) / 2, "right": el["w"] - width}[el["align"]]
        c.drawString(left, baseline, line)
    c.restoreState()


def draw_label(c: Canvas, design: dict, binding: dict, subject: int, base_url: str, placing: Page, fonts: tuple) -> None:
    """One label, on the current page of the canvas."""
    height = design["label"]["h"]
    c.saveState()
    placing.start(c)
    for el in design["elements"]:
        if el["type"] == "qr":
            _draw_qr(c, el, qr_content(el, design["kind"], subject, base_url), height)
        elif el["type"] == "text":
            _draw_text(c, el, resolve_template(el["template"], binding), height, fonts)
        elif el["type"] == "swatch":
            _draw_swatch(c, el, colours_of(binding.get("filament") or {}), height)
        else:
            c.saveState()
            c.setLineWidth(el["strokeWidth"])
            if el["fill"]:
                c.setFillColor(HexColor(el["fill"]))
            if el["stroke"]:
                c.setStrokeColor(HexColor(el["stroke"]))
            c.roundRect(el["x"], height - el["y"] - el["h"], el["w"], el["h"], min(el["radius"], el["w"] / 2, el["h"] / 2),
                        stroke=1 if el["stroke"] and el["strokeWidth"] else 0, fill=1 if el["fill"] else 0)
            c.restoreState()
    c.restoreState()


def render(design: dict, items: list, base_url: str = "", page_mm: "tuple | None" = None, rotation: int = 90) -> bytes:
    """The labels as one PDF, one page each. `items` is a list of `(binding, subject id)` in the order they are printed; the page is the size of the
    label, or `page_mm` (width, height) when the printer's label is another size than the design."""
    placing = Page((design["label"]["w"], design["label"]["h"]), page_mm, rotation)
    out = BytesIO()
    c = Canvas(out, pagesize=(placing.page[0] * mm, placing.page[1] * mm), pageCompression=1)
    c.setTitle(design["name"])
    fonts = invoice_docs._fonts()
    for binding, subject in items:
        draw_label(c, design, binding, subject, base_url, placing, fonts)
        c.showPage()
    c.save()
    return out.getvalue()
