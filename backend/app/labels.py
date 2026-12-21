"""Order labels: a shipping label for one order, as a PDF with one label on it.

Two things are chosen, and both are a list that grows by one entry (never by a change of the code around it):

* a **sheet** (`FORMATS`): the paper the labels are printed on and where each label sits on it. A4 and Letter, each with 1, 2, 4, 6 or 8 labels (`_grid`);
  another is one more `Sheet` here. The PDF of **one** order is a whole sheet with one label on it, in the place the person picks (`slot`, counted
  from 1 in the order the sheet lists them), so a half-used sheet can go through the printer again. `render_batch` makes the labels of **several**
  orders (and their carrier's labels) in one PDF: they fill the places one after another from the one the person picks, and a new page starts when the sheet is full.
* a **layout** (`LAYOUTS`): what is drawn inside one label. A layout is a function that draws into the box it is given (`Box`, in points) and never
  knows which sheet it is on, so every layout works on every sheet, whatever the size of its labels.

* the **fields** (`FIELDS`): what goes on the label besides the customer's address, which is always there: the sender's address (the business details),
  the logo, the customer's country and phone number, the order number, the customer number and the subject. A template says per field whether it is
  printed; with everything off the label holds the customer's address and nothing else. A layout never sees the switches: `label_data` leaves out what is
  off, so a layout only has to draw what it is given and to cope with a part that is missing. A new field is one entry in `FIELDS`, one line in
  `label_data` and a text (`label.field_<id>`).

Besides its own label an order can hold **the carrier's label**: the PDF PostNL sends for a parcel (through Marktplaats, for instance), uploaded on the order (dropped,
pasted or picked) and kept with it (`order_carrier_labels`). It is printed on the same sheets, in the place the person picks: `render_carrier` puts its page into
that place, as large as fits and centred (a label that comes on an A4 page with white round it is first cut down to the label: `carrier_clean`), so the sheet, the places and the way a half-used sheet moves on are the ones above; the template's layout and fields
are not used, the carrier's label says what it says. It is never drawn again from the order, only placed.

A **label template** is a name for one such choice: `{id, name, format, layout, fields}`. The templates are kept in the business's shared preferences
(`preferences.SHARED`, so the backup, restoring one and the factory reset carry them without a table of their own), validated here
(`validated_templates`, used by `api.validated_preferences`) and chosen on an order. The label says what the order says now: it is never kept.

The names of sheets and layouts are texts of the server (`label.format_<id>`, `label.layout_<id>`), looked up in the language of the request by `options`;
`tests/test_labels.py` fails for an entry that has none. A place is named by where it is (`label.slot_grid`: "Label 3 (row 2, column 1)") unless there is a text of
its own (`label.slot_<id>_<n>`, as the A4 sheet with two A5 labels has: "Top", "Bottom").
"""
import os
import re
import uuid
from dataclasses import dataclass
from io import BytesIO

from flask import Blueprint, jsonify
from pypdf import PdfReader, PdfWriter, Transformation
from pypdf.generic import NameObject, RectangleObject
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas

from . import invoice_docs
from .http import ApiError, login_required
from .i18n import request_language, translate

bp = Blueprint("labels", __name__, url_prefix="/api/labels")
MAX_TEMPLATES = 20
MAX_NAME = 60


@bp.before_request
@login_required
def _guard():
    """Every route here needs a session."""


# --- the sheets ----------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Sheet:
    """A sheet of label paper: its size and, in the order they are numbered, the labels on it, each as (x, y, width, height) in millimetres
    from the top left corner of the page."""
    id: str
    page_mm: tuple
    slots: tuple
    cols: int = 1               # how many labels sit next to one another (only to name a place: "row 2, column 1"); the slots say where they really are


@dataclass(frozen=True)
class Box:
    """Where a layout may draw: the label's rectangle in points, from the bottom left corner of the page (what reportlab counts in)."""
    x: float
    y: float
    width: float
    height: float


A4_MM, LETTER_MM = (210, 297), (215.9, 279.4)


def _grid(sheet_id: str, page_mm: tuple, cols: int, rows: int) -> Sheet:
    """A sheet cut into `cols` x `rows` equal labels, numbered from the top left, row by row. There is no margin or gap: the same as the A5 sheet of
    before, and the layouts keep their own margin inside the label."""
    width, height = page_mm[0] / cols, page_mm[1] / rows
    slots = tuple((round(column * width, 2), round(row * height, 2), round(width, 2), round(height, 2)) for row in range(rows) for column in range(cols))
    return Sheet(sheet_id, page_mm, slots, cols)


FORMATS = {sheet.id: sheet for sheet in (
    _grid("a4_1up", A4_MM, 1, 1),                                                     # A4, one label
    Sheet("a4_2xa5", A4_MM, ((0, 0, 210, 148.5), (0, 148.5, 210, 148.5))),            # A4, two A5 labels above one another (the id of the first sheet there was)
    _grid("a4_4up", A4_MM, 2, 2),                                                     # A4, four A6 labels
    _grid("a4_6up", A4_MM, 2, 3),                                                     # A4, six labels of 105 x 99 mm
    _grid("a4_8up", A4_MM, 2, 4),                                                     # A4, eight A7 labels
    _grid("letter_1up", LETTER_MM, 1, 1),                                             # US Letter, one label
    _grid("letter_2up", LETTER_MM, 1, 2),                                             # Letter, two labels of 8.5 x 5.5 in
    _grid("letter_4up", LETTER_MM, 2, 2),                                             # Letter, four labels of 4.25 x 5.5 in
    _grid("letter_6up", LETTER_MM, 2, 3),                                             # Letter, six labels of 4.25 x 3.67 in
    _grid("letter_8up", LETTER_MM, 2, 4),                                             # Letter, eight labels of 4.25 x 2.75 in
)}


def _box(sheet: Sheet, slot: int) -> Box:
    x, y, width, height = sheet.slots[slot - 1]
    return Box(x * mm, (sheet.page_mm[1] - y - height) * mm, width * mm, height * mm)


# --- what a label says ---------------------------------------------------------------------------------------------

FIELDS = ("sender", "logo", "country", "phone", "order_number", "customer_number", "subject")     # every one is on unless the template says otherwise

@dataclass(frozen=True)
class LabelData:
    """Everything a layout needs, already in words: layouts never read an order, the preferences or the database."""
    lang: str
    sender: tuple               # the lines of the sender's address (the first is the name); empty when the business has none filled in, or the template leaves it out
    recipient: tuple            # the lines of the customer's address (the first is the name)
    phone: str                  # the rest are empty when the template leaves them out (or the order has none): a layout draws what is there
    number: str                 # the order number
    customer_number: str
    subject: str
    logo: "dict | None"         # as `invoice_logo.load` gives it: content, width_px, height_px


def _place(postal_code, city) -> str:
    return " ".join(part for part in (postal_code, city) if part)


def _one_line(value) -> str:
    return " ".join(str(value or "").split())


def label_data(order: dict, business: dict, logo: "dict | None", fields: "dict | None" = None) -> LabelData:
    """What the label says. `fields` is the template's choice, {field: on}; a field it does not mention is on (a template made before the field existed)."""
    def on(name: str) -> bool:
        return (fields or {}).get(name, True)

    def lines(*values) -> tuple:
        return tuple(text for text in (_one_line(value) for value in values) if text)

    return LabelData(
        lang=invoice_docs.invoice_language(business),                        # the label follows the language of the invoice
        sender=lines(business.get("name"), business.get("address"), _place(business.get("postal_code"), business.get("city")), business.get("country")) if on("sender") else (),
        recipient=lines(order["customer_name"], order["address"], _place(order["postal_code"], order["city"]), order["country"] if on("country") else ""),
        phone=_one_line(order["phone"]) if on("phone") else "", number=str(order["number"]) if on("order_number") else "",
        customer_number=_one_line(order["customer_number"]) if on("customer_number") else "", subject=_one_line(order["subject"]) if on("subject") else "",
        logo=logo if on("logo") else None)


# --- fitting text into a box ---------------------------------------------------------------------------------------

LEADING = 1.22
GREY = colors.Color(0.38, 0.38, 0.38)


def _clip(text: str, font: str, size: float, width: float) -> str:
    """The text, cut with an ellipsis when it is wider than `width` (one word that is longer than the label is wide)."""
    if stringWidth(text, font, size) <= width:
        return text
    while text and stringWidth(text + "…", font, size) > width:
        text = text[:-1]
    return text.rstrip() + "…"


def _wrap(text: str, font: str, size: float, width: float, max_lines: "int | None" = None) -> list:
    lines = [_clip(line, font, size, width) for line in simpleSplit(text, font, size, width)] or [""]
    if max_lines is not None and len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = _clip(lines[-1].rstrip("…") + "…", font, size, width)
    return lines


def _fit(block: list, width: float, height: float, start: float, smallest: float) -> tuple:
    """(size, [(line, font)]) for the block, a list of (text, font): the largest size from `start` down to `smallest` at which it fits `height`
    once the long lines are wrapped. At `smallest` what still does not fit is cut off after the last line that does (with an ellipsis), so an address that
    cannot fit is clipped, never drawn outside the label."""
    size = start
    while True:
        wrapped = [(line, font) for text, font in block for line in _wrap(text, font, size, width)]
        if len(wrapped) * size * LEADING <= height or size <= smallest:
            room = max(int(height // (size * LEADING)), 1)
            if len(wrapped) > room:
                wrapped = wrapped[:room]
                text, font = wrapped[-1]
                wrapped[-1] = (_clip(text.rstrip("…") + "…", font, size, width), font)
            return size, wrapped
        size -= 0.5


def _draw_lines(canvas: Canvas, lines: list, size: float, x: float, top: float, *, align: str = "left") -> float:
    """Draw the lines one under the other, the first hanging from `top`; returns where the last one ends (every line is `size * LEADING` high)."""
    y = top
    for text, font in lines:
        canvas.setFont(font, size)
        (canvas.drawRightString if align == "right" else canvas.drawString)(x, y - size, text)
        y -= size * LEADING
    return y


# --- the layouts ---------------------------------------------------------------------------------------------------

LAYOUTS = {}


def layout(name: str):
    """Register a layout under `name`; it needs a text `label.layout_<name>` in both languages of the server."""
    def register(function):
        LAYOUTS[name] = function
        return function
    return register


LOGO_MAX = (46 * mm, 16 * mm)
CAPTION = 7                    # the small grey words "VAN" and "AAN"
FULL = 148.5 * mm              # the smaller side of an A5 label: the size the shipping label's type sizes and margins are made for


def _scale(box: Box) -> float:
    """1 for a label as small as an A5 or larger, less for a smaller one (an A6 is 0.71, an A7 0.5): the type sizes, margins and logo of a layout follow it,
    so the same layout fills a small label as well as it fills a large one. Never above 1: a whole A4 label is not given larger type than an A5 has."""
    return min(1.0, min(box.width, box.height) / FULL)


def _type(size: float, k: float, floor: float) -> float:
    """A type size made for an A5 label, for a label scaled by `k`: in proportion, but never below `floor` points, which is the smallest a printer still makes legible."""
    return max(floor, size * k)


@layout("verzendlabel")
def shipping_label(canvas: Canvas, box: Box, data: LabelData) -> None:
    """The customer's address large in the middle, the sender small at the top left (and the logo at the top right), and at the bottom what
    to find the order by: its number, the customer number and the subject. What is not there (a field the template leaves out) leaves no gap: with
    nothing above or below, the address is centred on the whole label. On a label smaller than an A5 everything is made smaller in proportion (`_scale`)."""
    regular, bold = invoice_docs._fonts()
    t = lambda key, **params: translate(data.lang, key, **params)       # noqa: E731
    k = _scale(box)
    pad, gap = 11 * mm * k, 7 * k
    caption_size, small, medium = _type(CAPTION, k, 5.5), _type(9, k, 7), _type(11, k, 8)
    left, right = box.x + pad, box.x + box.width - pad
    top, bottom = box.y + box.height - pad, box.y + pad
    width = right - left

    def caption(key: str, y: float) -> float:
        canvas.setFillColor(GREY)
        below = _draw_lines(canvas, [(t(key).upper(), regular)], caption_size, left, y)
        canvas.setFillColor(colors.black)
        return below

    def rule(y: float) -> None:
        canvas.setLineWidth(0.6)
        canvas.line(left, y, right, y)

    # the top: the sender on the left, the logo on the right, a rule under both
    header = 0.0
    if data.sender:
        sender = [(data.sender[0], bold)] + [(text, regular) for text in data.sender[1:]]
        size, lines = _fit(sender, width * 0.6, 62 * k, _type(9.5, k, 7), _type(7, k, 6.5))
        header = top - _draw_lines(canvas, lines, size, left, caption("label.from", top))
    if data.logo:
        scale = min(LOGO_MAX[0] * k / data.logo["width_px"], LOGO_MAX[1] * k / data.logo["height_px"])
        w, h = data.logo["width_px"] * scale, data.logo["height_px"] * scale
        canvas.drawImage(ImageReader(BytesIO(data.logo["content"])), right - w, top - h, width=w, height=h, mask="auto")
        header = max(header, h)
    middle_top = top
    if header:
        rule(top - header - gap)
        middle_top = top - header - 2 * gap

    # the bottom, when there is anything for it: the number of the order and of the customer, with the subject under them, and a rule above
    facts = ([t("label.order_number", n=data.number)] if data.number else []) + ([t("label.customer_number", number=data.customer_number)] if data.customer_number else [])
    subject = _wrap(data.subject, regular, small, width, max_lines=2) if data.subject else []
    middle_bottom = bottom
    if facts or subject:
        facts_h = medium * LEADING if facts else 0
        footer = facts_h + len(subject) * small * LEADING
        y = bottom + footer
        if facts:
            _draw_lines(canvas, [(facts[0], bold)], medium, left, y)
        if len(facts) > 1:
            _draw_lines(canvas, [(facts[1], bold)], medium, right, y, align="right")
        _draw_lines(canvas, [(line, regular) for line in subject], small, left, y - facts_h)
        rule(bottom + footer + gap)
        middle_bottom = bottom + footer + 2 * gap

    # the middle: who it goes to, as large as it fits, with the phone number under it for the courier; centred between the two rules
    if not data.recipient:
        return
    caption_h = caption_size * LEADING + 3 * k
    phone = t("label.phone", phone=data.phone) if data.phone else ""
    phone_h = medium * LEADING + 6 * k if phone else 0
    block = [(data.recipient[0], bold)] + [(text, regular) for text in data.recipient[1:]]
    size, lines = _fit(block, width, max(middle_top - middle_bottom - caption_h - phone_h, 30 * k), 28, _type(10, k, 7))
    total = caption_h + len(lines) * size * LEADING + phone_h
    y = middle_top - max((middle_top - middle_bottom - total) / 2, 0)
    y = _draw_lines(canvas, lines, size, left, caption("label.to", y) - 3 * k)
    if phone:
        _draw_lines(canvas, [(phone, regular)], medium, left, y - 6 * k)


@layout("compact")
def compact_label(canvas: Canvas, box: Box, data: LabelData) -> None:
    """For small labels (or a lot of them on a sheet): no rules, no big header. The sender is one small line at the top (name, then the rest of the address after
    it, cut where the label ends), the recipient takes the space under it as large as it fits, and what to find the order by is one line at the bottom: the
    order number, the customer number and the subject, separated by dots. The logo is left out: there is no room for it on a label this small and a logo
    printed at the size of a stamp helps nobody. What is not there leaves no gap."""
    regular, bold = invoice_docs._fonts()
    t = lambda key, **params: translate(data.lang, key, **params)       # noqa: E731
    k = _scale(box)
    pad, gap = 8 * mm * k, 5 * k
    left, right = box.x + pad, box.x + box.width - pad
    top, bottom = box.y + box.height - pad, box.y + pad
    width = right - left
    small, phone_size = _type(8, k, 6.5), _type(10, k, 7)

    middle_top, middle_bottom = top, bottom
    if data.sender:
        line = _clip(" · ".join(data.sender), regular, small, width)
        canvas.setFillColor(GREY)
        _draw_lines(canvas, [(line, regular)], small, left, top)
        canvas.setFillColor(colors.black)
        middle_top = top - small * LEADING - gap
    facts = [part for part in (t("label.order_number", n=data.number) if data.number else "", t("label.customer_number", number=data.customer_number) if data.customer_number else "", data.subject) if part]
    if facts:
        _draw_lines(canvas, [(_clip(" · ".join(facts), regular, small, width), regular)], small, left, bottom + small * LEADING)
        middle_bottom = bottom + small * LEADING + gap
    if not data.recipient:
        return
    phone = t("label.phone", phone=data.phone) if data.phone else ""
    phone_h = phone_size * LEADING + 4 * k if phone else 0
    block = [(data.recipient[0], bold)] + [(text, regular) for text in data.recipient[1:]]
    size, lines = _fit(block, width, max(middle_top - middle_bottom - phone_h, 24 * k), 24, _type(9, k, 7))
    total = len(lines) * size * LEADING + phone_h
    y = middle_top - max((middle_top - middle_bottom - total) / 2, 0)
    y = _draw_lines(canvas, lines, size, left, y)
    if phone:
        _draw_lines(canvas, [(phone, regular)], phone_size, left, y - 4 * k)


# --- making the PDF ------------------------------------------------------------------------------------------------

def _sheet_and_layout(template: dict) -> tuple:
    sheet, draw = FORMATS.get(template["format"]), LAYOUTS.get(template["layout"])
    if sheet is None or draw is None:                                       # a sheet or layout that a later release no longer has
        raise ApiError(404, "label.err_no_template")
    return sheet, draw


def render(order: dict, business: dict, logo: "dict | None", template: dict, slot: int) -> bytes:
    """One page the size of the template's sheet with the label of this order in place number `slot`; the rest of the sheet stays empty."""
    sheet, draw = _sheet_and_layout(template)
    if not 1 <= slot <= len(sheet.slots):
        raise ApiError(400, "label.err_slot", max=len(sheet.slots))
    data = label_data(order, business, logo, template.get("fields"))
    buffer = BytesIO()
    canvas = Canvas(buffer, pagesize=(sheet.page_mm[0] * mm, sheet.page_mm[1] * mm), pageCompression=1)
    canvas.setTitle(translate(data.lang, "label.title", n=data.number))
    canvas.setAuthor(_one_line(business.get("name")))
    draw(canvas, _box(sheet, slot), data)
    canvas.showPage()
    canvas.save()
    return buffer.getvalue()


MAX_BATCH = 200                # the most labels in one PDF: an order is one row, so this is only a guard against a request that would take the server minutes


def render_batch(items: list, business: dict, logo: "dict | None", template: dict, first_slot: int) -> bytes:
    """The labels of all these items, in this order, in one PDF with as many pages of the template's sheet as it takes. An item is `(order, carrier)`:
    `carrier` None makes the order's own label, drawn as `render` draws it, and a carrier's label (bytes, as `carrier_clean` keeps it) is placed as
    `render_carrier` places it; an order that wants both is two items. The first label goes in place `first_slot` of the first page (a half-used sheet), the
    next ones in the places after it, and a new page starts when the places of the sheet are used up; the places before `first_slot` stay empty, on the first
    page only. A label is the same whether it comes alone or in a batch."""
    sheet, draw = _sheet_and_layout(template)
    if not 1 <= first_slot <= len(sheet.slots):
        raise ApiError(400, "label.err_slot", max=len(sheet.slots))
    if not items:
        raise ApiError(404, "label.err_batch_none")
    if len(items) > MAX_BATCH:
        raise ApiError(400, "label.err_batch_max", max=MAX_BATCH)
    buffer = BytesIO()
    canvas = Canvas(buffer, pagesize=(sheet.page_mm[0] * mm, sheet.page_mm[1] * mm), pageCompression=1)
    lang = invoice_docs.invoice_language(business)
    canvas.setTitle(translate(lang, "label.title_batch", count=len(items)))
    canvas.setAuthor(_one_line(business.get("name")))
    carriers = []                                                           # (page, place, content): put on the pages once those are made
    for index, (order, carrier) in enumerate(items, start=first_slot - 1):
        page, place = divmod(index, len(sheet.slots))
        if place == 0 and index:                                            # the places are used up: the next label starts a new sheet
            canvas.showPage()
        if carrier is None:
            draw(canvas, _box(sheet, place + 1), label_data(order, business, logo, template.get("fields")))
        else:
            carriers.append((page, place + 1, carrier))
    canvas.showPage()
    canvas.save()
    if not carriers:
        return buffer.getvalue()
    try:
        writer = PdfWriter(clone_from=PdfReader(BytesIO(buffer.getvalue())))
        for page, place, content in carriers:
            _merge_carrier(writer.pages[page], _box(sheet, place), content)
        writer.add_metadata({"/Title": translate(lang, "label.title_batch", count=len(items)), "/Author": _one_line(business.get("name"))})
        out = BytesIO()
        writer.write(out)
    except ApiError:
        raise
    except Exception:                                                       # what is kept was checked when it was kept: a row that cannot be read is damaged
        raise ApiError(422, "label.err_carrier_pdf") from None
    return out.getvalue()


def next_slot(sheet_id: str, first_slot: int, count: int) -> int:
    """The place that comes after `count` labels were made from place `first_slot` of the sheet: where the next label of a half-used sheet goes."""
    places = len(FORMATS[sheet_id].slots)
    return (first_slot - 1 + count) % places + 1


# --- the carrier's own label ---------------------------------------------------------------------------------------

MAX_CARRIER_BYTES = 2 * 1024 * 1024
CARRIER_MARGIN = 4 * mm        # kept clear round the carrier's label inside its place: sticker paper is cut there and a printer cannot reach the edge of a sheet
DROPPED = ("/Annots", "/AA", "/Metadata", "/PieceInfo", "/Thumb")        # what a page can carry that a label does not need: links, actions, scripts, metadata


def carrier_filename(name) -> str:
    """What the upload was called, only to show it: no folder, no control characters, at most 200 characters."""
    cleaned = re.sub(r"[\\/\x00-\x1f]", "_", os.path.basename(str(name or "").replace("\\", "/")))[:200]
    return cleaned or "label.pdf"


def _matrix_times(m: tuple, n: tuple) -> tuple:
    """The matrix that does `m` first and then `n` (PDF writes a transformation as (a, b, c, d, e, f); a point is a row)."""
    a, b, c, d, e, f = m
    p, q, r, s, t, u = n
    return (a * p + b * r, a * q + b * s, c * p + d * r, c * q + d * s, e * p + f * r + t, e * q + f * s + u)


def _content_box(page) -> "tuple | None":
    """(left, bottom, right, top) of everything the page draws, in the page's own coordinates, or None when that cannot be told (nothing drawn, or something this
    does not follow). It follows the content stream: the matrix (`q`, `Q`, `cm`), paths that are painted (a path that ends in `n` is only a clip and draws nothing),
    images and forms placed with `Do`, and text, whose width is only estimated (0.6 of the size per character: the box is an upper bound, never a measurement, and
    cutting too wide only leaves a little white)."""
    ink, stack, ctm, path = [], [], (1.0, 0.0, 0.0, 1.0, 0.0, 0.0), []
    tm = tlm = ctm
    size = leading = 0.0
    resources = page.get("/Resources")
    xobjects = resources.get_object().get("/XObject") if resources is not None else None

    def at(matrix, x, y):
        return (x * matrix[0] + y * matrix[2] + matrix[4], x * matrix[1] + y * matrix[3] + matrix[5])

    def corners(matrix, x, y, w, h):
        return [at(matrix, x, y), at(matrix, x + w, y), at(matrix, x, y + h), at(matrix, x + w, y + h)]

    def show(count):
        nonlocal tm
        width = count * size * 0.6
        ink.extend(corners(_matrix_times(tm, ctm), 0, -0.25 * size, width, 1.25 * size))
        tm = _matrix_times((1.0, 0.0, 0.0, 1.0, width, 0.0), tm)

    def next_line():
        nonlocal tm, tlm
        tm = tlm = _matrix_times((1.0, 0.0, 0.0, 1.0, 0.0, -leading), tlm)

    for operands, operator in page.get_contents().operations:
        v = [float(x) for x in operands] if operator in (b"cm", b"re", b"m", b"l", b"c", b"v", b"y", b"Td", b"TD", b"Tm", b"TL") else operands
        if operator == b"q":
            stack.append((ctm, size, leading))
        elif operator == b"Q":
            ctm, size, leading = stack.pop() if stack else (ctm, size, leading)
        elif operator == b"cm":
            ctm = _matrix_times(tuple(v), ctm)
        elif operator == b"re":
            path += corners(ctm, *v)
        elif operator in (b"m", b"l", b"c", b"v", b"y"):
            path += [at(ctm, v[i], v[i + 1]) for i in range(0, len(v), 2)]
        elif operator in (b"S", b"s", b"f", b"F", b"f*", b"B", b"B*", b"b", b"b*"):
            ink, path = ink + path, []
        elif operator == b"n":
            path = []
        elif operator == b"Do":
            xobject = xobjects[operands[0]].get_object() if xobjects is not None and operands[0] in xobjects else None
            if xobject is None:
                return None                                                 # a thing placed that cannot be found: the whole page may be it
            if xobject.get("/Subtype") == "/Form":
                form = [float(x) for x in xobject.get("/BBox", [0, 0, 1, 1])]
                inner = tuple(float(x) for x in xobject.get("/Matrix", [1, 0, 0, 1, 0, 0]))
                ink += corners(_matrix_times(inner, ctm), form[0], form[1], form[2] - form[0], form[3] - form[1])
            else:
                ink += corners(ctm, 0, 0, 1, 1)                             # an image is the unit square, put in place by the matrix
        elif operator == b"BT":
            tm = tlm = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
        elif operator == b"Tf":
            size = abs(float(operands[1]))
        elif operator == b"TL":
            leading = v[0]
        elif operator in (b"Td", b"TD"):
            tm = tlm = _matrix_times((1.0, 0.0, 0.0, 1.0, v[0], v[1]), tlm)
            leading = -v[1] if operator == b"TD" else leading
        elif operator == b"Tm":
            tm = tlm = tuple(v)
        elif operator == b"T*":
            next_line()
        elif operator == b"Tj":
            show(len(operands[0]))
        elif operator == b"TJ":
            show(sum(len(part) for part in operands[0] if isinstance(part, (bytes, str))))
        elif operator in (b"'", b'"'):
            next_line()
            show(len(operands[-1]))
    if not ink:
        return None
    xs, ys = [x for x, _ in ink], [y for _, y in ink]
    return min(xs), min(ys), max(xs), max(ys)


CROP_BELOW = 0.85              # a page whose drawing is narrower or lower than this much of the page is cut down to its drawing (see `_crop_to_content`)
CROP_PAD = 2.0                 # points kept clear round the drawing when it is cut out: the width of a line is not in the coordinates of its path


def _crop_to_content(page) -> None:
    """PostNL's label does not always come as a page of its own: the one printed from Marktplaats is an A4 page with the 10 x 15 cm label, in its frame, in the
    upper part and nothing else, so the page as a whole would be placed in a place of a sheet and the label would come out half the size it can be. When the
    drawing fills less than `CROP_BELOW` of the page in either direction, the box of the page (media and crop box, which is what a viewer shows and what
    merging clips to) is made the drawing's, so the label is what is placed. A label that is a page of its own (its drawing fills the page) is left alone, and
    so is a page whose drawing cannot be followed: cutting is only ever an improvement, never a reason to refuse a label. Cutting a page that was cut gives the
    same page (what is left fills it), which restoring a backup needs."""
    try:
        found = _content_box(page)
    except Exception:
        return
    if found is None:
        return
    media = page.mediabox
    left, bottom = max(found[0] - CROP_PAD, float(media.left)), max(found[1] - CROP_PAD, float(media.bottom))
    right, top = min(found[2] + CROP_PAD, float(media.right)), min(found[3] + CROP_PAD, float(media.top))
    if right - left < 1 or top - bottom < 1:
        return
    if right - left >= CROP_BELOW * float(media.width) and top - bottom >= CROP_BELOW * float(media.height):
        return
    page.mediabox = page.cropbox = RectangleObject((left, bottom, right, top))
    for key in ("/TrimBox", "/BleedBox", "/ArtBox"):
        if key in page:
            del page[NameObject(key)]
    parent = page.raw_get("/Parent")                                        # written last, as a page that is read and copied again has it: the same bytes come out
    del page[NameObject("/Parent")]
    page[NameObject("/Parent")] = parent


def carrier_clean(content: bytes) -> bytes:
    """A carrier's label as it is kept: a new one-page PDF made from the page of an upload. The upload is untrusted (like a print file or an invoice template):
    it is read by pypdf only, capped in size, and it must be exactly one page, because a PDF of two would silently lose a label (a parcel of two collo has
    two). Only the page is kept: no outline, no action to run when it opens, no annotation, no metadata, and the page is turned upright (`/Rotate` 0), so
    what is stored is always something `render_carrier` can place. Raises `ApiError` for anything else; used by the order's upload and by restoring a backup,
    so both accept exactly the same things."""
    if len(content) > MAX_CARRIER_BYTES:
        raise ApiError(400, "label.err_carrier_big", max=MAX_CARRIER_BYTES // (1024 * 1024))
    if not content.startswith(b"%PDF"):
        raise ApiError(400, "label.err_carrier_pdf")
    try:
        reader = PdfReader(BytesIO(content))
        if reader.is_encrypted:
            raise ApiError(400, "label.err_carrier_encrypted")
        if len(reader.pages) != 1:
            raise ApiError(400, "label.err_carrier_pages", n=len(reader.pages))
        source = reader.pages[0]
        for key in DROPPED:                                                 # taken off before the page is copied, or the copy would take the objects they point at along
            if key in source:
                del source[NameObject(key)]
        writer = PdfWriter()
        page = writer.add_page(source)
        if page.rotation % 360:                                             # only a page that is turned: the transfer wraps the content again every time it is done,
            page.transfer_rotation_to_content()                             # and what is kept must come out the same when it is cleaned again (restoring a backup does)
        if not (float(page.mediabox.width) > 0 and float(page.mediabox.height) > 0):
            raise ApiError(400, "label.err_carrier_pdf")
        _crop_to_content(page)
        out = BytesIO()
        writer.write(out)
    except ApiError:
        raise
    except Exception:                                                       # a damaged file can fail in many ways: all of them are "not a usable PDF"
        raise ApiError(400, "label.err_carrier_pdf") from None
    return out.getvalue()


def _merge_carrier(sheet_page, box: Box, content: bytes) -> None:
    """Put the page of a carrier's label on `sheet_page`, as large as fits in `box` with `CARRIER_MARGIN` round it, never stretched, and centred."""
    page = PdfReader(BytesIO(content)).pages[0]
    left, bottom = float(page.mediabox.left), float(page.mediabox.bottom)
    width, height = float(page.mediabox.width), float(page.mediabox.height)
    margin = min(CARRIER_MARGIN, min(box.width, box.height) / 10)
    scale = min((box.width - 2 * margin) / width, (box.height - 2 * margin) / height)
    sheet_page.merge_transformed_page(page, Transformation().translate(-left, -bottom).scale(scale, scale).translate(
        box.x + (box.width - width * scale) / 2, box.y + (box.height - height * scale) / 2))


def render_carrier(order: dict, business: dict, content: bytes, template: dict, slot: int) -> bytes:
    """One page the size of the template's sheet with the carrier's label (as `carrier_clean` keeps it) in place number `slot`, as large as fits in the place
    with `CARRIER_MARGIN` round it, never stretched, and centred; the rest of the sheet stays empty. Only the template's sheet counts: its layout and fields
    belong to the label that is drawn from the order. Any sheet works, whatever the size of its labels, because the label is fitted to the `Box` it is given."""
    sheet = FORMATS.get(template["format"])
    if sheet is None:                                                       # a sheet that a later release no longer has
        raise ApiError(404, "label.err_no_template")
    if not 1 <= slot <= len(sheet.slots):
        raise ApiError(400, "label.err_slot", max=len(sheet.slots))
    box = _box(sheet, slot)
    try:
        writer = PdfWriter()
        _merge_carrier(writer.add_blank_page(width=sheet.page_mm[0] * mm, height=sheet.page_mm[1] * mm), box, content)
        lang = invoice_docs.invoice_language(business)
        writer.add_metadata({"/Title": translate(lang, "label.title", n=order["number"]), "/Author": _one_line(business.get("name"))})
        out = BytesIO()
        writer.write(out)
    except ApiError:
        raise
    except Exception:                                                       # what is kept was checked when it was kept: a row that cannot be read is damaged
        raise ApiError(422, "label.err_carrier_pdf") from None
    return out.getvalue()


# --- the templates -------------------------------------------------------------------------------------------------

def validated_templates(value) -> list:
    """The templates as they are stored: a list of `{id, name, format, layout, fields}`, in the order given (`fields` is every field with whether it is
    printed; one that is not mentioned is on). A template that comes without an `id` is given one (the screens never invent one: `crypto.randomUUID` does not exist where the app is opened over plain http). Used by the
    settings and by restoring a backup, so both accept exactly the same things."""
    if not isinstance(value, list):
        raise ApiError(400, "label.err_templates")
    if len(value) > MAX_TEMPLATES:
        raise ApiError(400, "label.err_templates_max", max=MAX_TEMPLATES)
    out, seen = [], set()
    for raw in value:
        if not isinstance(raw, dict):
            raise ApiError(400, "label.err_templates")
        name = raw.get("name")
        name = name.strip() if isinstance(name, str) else ""
        if not name or len(name) > MAX_NAME:
            raise ApiError(400, "label.err_name", max=MAX_NAME)
        if raw.get("format") not in FORMATS:
            raise ApiError(400, "label.err_format")
        if raw.get("layout") not in LAYOUTS:
            raise ApiError(400, "label.err_layout")
        fields = raw.get("fields", {})
        if not isinstance(fields, dict) or any(name not in FIELDS or not isinstance(on, bool) for name, on in fields.items()):
            raise ApiError(400, "label.err_fields")
        ident = raw.get("id")
        if ident in (None, ""):
            ident = str(uuid.uuid4())
        else:
            try:
                ident = str(uuid.UUID(str(ident)))
            except ValueError:
                raise ApiError(400, "label.err_id") from None
        if ident in seen:
            raise ApiError(400, "label.err_id")
        seen.add(ident)
        out.append({"id": ident, "name": name, "format": raw["format"], "layout": raw["layout"], "fields": {field: fields.get(field, True) for field in FIELDS}})
    return out


def _slot_name(sheet: Sheet, number: int, lang: str) -> str:
    """The name of a place: the text of its own (`label.slot_<sheet>_<n>`: "Top", "Bottom") when there is one, else it is said by where it is, so a sheet of
    eight places is not eight texts in two languages."""
    key = f"label.slot_{sheet.id}_{number}"
    name = translate(lang, key)
    if name != key:
        return name
    return translate(lang, "label.slot_grid", place=number, row=(number - 1) // sheet.cols + 1, col=(number - 1) % sheet.cols + 1)


def options(lang: str) -> dict:
    """What a template can be made of, with the names in `lang`: the screens draw their pull-downs from this and know no sheet or layout of their own."""
    return {
        "formats": [{"id": sheet.id, "name": translate(lang, f"label.format_{sheet.id}"),
                     "slots": [{"id": n, "name": _slot_name(sheet, n, lang)} for n in range(1, len(sheet.slots) + 1)]}
                    for sheet in FORMATS.values()],
        "layouts": [{"id": name, "name": translate(lang, f"label.layout_{name}")} for name in LAYOUTS],
        "fields": [{"id": field, "name": translate(lang, f"label.field_{field}")} for field in FIELDS],
        "max_templates": MAX_TEMPLATES, "max_name": MAX_NAME, "max_batch": MAX_BATCH}


@bp.get("/options")
def get_options():
    return jsonify(options(request_language()))
