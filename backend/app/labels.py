"""Order labels: a shipping label for one order, as a PDF with one label on it.

Two things are chosen, and both are a list that grows by one entry (never by a change of the code around it):

* a **sheet** (`FORMATS`): the paper the labels are printed on and where each label sits on it. Today one, an A4 sheet of sticker paper with two
  A5 labels; a sheet of four A6 labels, or a single A6, is one more `Sheet` here. The PDF is always a whole sheet with **one** label on it, in
  the place the person picks (`slot`, counted from 1 in the order the sheet lists them), so a half-used sheet can go through the printer again.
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

The names of sheets, places and layouts are texts of the server (`label.format_<id>`, `label.slot_<id>_<n>`, `label.layout_<id>`), looked up
in the language of the request by `options`; `tests/test_labels.py` fails for an entry that has none.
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


@dataclass(frozen=True)
class Box:
    """Where a layout may draw: the label's rectangle in points, from the bottom left corner of the page (what reportlab counts in)."""
    x: float
    y: float
    width: float
    height: float


FORMATS = {sheet.id: sheet for sheet in (
    Sheet("a4_2xa5", (210, 297), ((0, 0, 210, 148.5), (0, 148.5, 210, 148.5))),      # A4, two A5 labels above one another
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
    once the long lines are wrapped. At `smallest` it is returned as it is, so an address that cannot fit is clipped, never drawn outside the label."""
    size = start
    while True:
        wrapped = [(line, font) for text, font in block for line in _wrap(text, font, size, width)]
        if len(wrapped) * size * LEADING <= height or size <= smallest:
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


@layout("verzendlabel")
def shipping_label(canvas: Canvas, box: Box, data: LabelData) -> None:
    """The customer's address large in the middle, the sender small at the top left (and the logo at the top right), and at the bottom what
    to find the order by: its number, the customer number and the subject. What is not there (a field the template leaves out) leaves no gap: with
    nothing above or below, the address is centred on the whole label."""
    regular, bold = invoice_docs._fonts()
    t = lambda key, **params: translate(data.lang, key, **params)       # noqa: E731
    pad, gap = 11 * mm, 7
    left, right = box.x + pad, box.x + box.width - pad
    top, bottom = box.y + box.height - pad, box.y + pad
    width = right - left

    def caption(key: str, y: float) -> float:
        canvas.setFillColor(GREY)
        below = _draw_lines(canvas, [(t(key).upper(), regular)], CAPTION, left, y)
        canvas.setFillColor(colors.black)
        return below

    def rule(y: float) -> None:
        canvas.setLineWidth(0.6)
        canvas.line(left, y, right, y)

    # the top: the sender on the left, the logo on the right, a rule under both
    header = 0.0
    if data.sender:
        sender = [(data.sender[0], bold)] + [(text, regular) for text in data.sender[1:]]
        size, lines = _fit(sender, width * 0.6, 62, 9.5, 7)
        header = top - _draw_lines(canvas, lines, size, left, caption("label.from", top))
    if data.logo:
        scale = min(LOGO_MAX[0] / data.logo["width_px"], LOGO_MAX[1] / data.logo["height_px"])
        w, h = data.logo["width_px"] * scale, data.logo["height_px"] * scale
        canvas.drawImage(ImageReader(BytesIO(data.logo["content"])), right - w, top - h, width=w, height=h, mask="auto")
        header = max(header, h)
    middle_top = top
    if header:
        rule(top - header - gap)
        middle_top = top - header - 2 * gap

    # the bottom, when there is anything for it: the number of the order and of the customer, with the subject under them, and a rule above
    facts = ([t("label.order_number", n=data.number)] if data.number else []) + ([t("label.customer_number", number=data.customer_number)] if data.customer_number else [])
    subject = _wrap(data.subject, regular, 9, width, max_lines=2) if data.subject else []
    middle_bottom = bottom
    if facts or subject:
        facts_h = 11 * LEADING if facts else 0
        footer = facts_h + len(subject) * 9 * LEADING
        y = bottom + footer
        if facts:
            _draw_lines(canvas, [(facts[0], bold)], 11, left, y)
        if len(facts) > 1:
            _draw_lines(canvas, [(facts[1], bold)], 11, right, y, align="right")
        _draw_lines(canvas, [(line, regular) for line in subject], 9, left, y - facts_h)
        rule(bottom + footer + gap)
        middle_bottom = bottom + footer + 2 * gap

    # the middle: who it goes to, as large as it fits, with the phone number under it for the courier; centred between the two rules
    if not data.recipient:
        return
    caption_h = CAPTION * LEADING + 3
    phone = t("label.phone", phone=data.phone) if data.phone else ""
    phone_h = 11 * LEADING + 6 if phone else 0
    block = [(data.recipient[0], bold)] + [(text, regular) for text in data.recipient[1:]]
    size, lines = _fit(block, width, max(middle_top - middle_bottom - caption_h - phone_h, 30), 28, 10)
    total = caption_h + len(lines) * size * LEADING + phone_h
    y = middle_top - max((middle_top - middle_bottom - total) / 2, 0)
    y = _draw_lines(canvas, lines, size, left, caption("label.to", y) - 3)
    if phone:
        _draw_lines(canvas, [(phone, regular)], 11, left, y - 6)


# --- making the PDF ------------------------------------------------------------------------------------------------

def render(order: dict, business: dict, logo: "dict | None", template: dict, slot: int) -> bytes:
    """One page the size of the template's sheet with the label of this order in place number `slot`; the rest of the sheet stays empty."""
    sheet, draw = FORMATS.get(template["format"]), LAYOUTS.get(template["layout"])
    if sheet is None or draw is None:                                       # a sheet or layout that a later release no longer has
        raise ApiError(404, "label.err_no_template")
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
        page = PdfReader(BytesIO(content)).pages[0]
        left, bottom = float(page.mediabox.left), float(page.mediabox.bottom)
        width, height = float(page.mediabox.width), float(page.mediabox.height)
        margin = min(CARRIER_MARGIN, min(box.width, box.height) / 10)
        scale = min((box.width - 2 * margin) / width, (box.height - 2 * margin) / height)
        writer = PdfWriter()
        sheet_page = writer.add_blank_page(width=sheet.page_mm[0] * mm, height=sheet.page_mm[1] * mm)
        sheet_page.merge_transformed_page(page, Transformation().translate(-left, -bottom).scale(scale, scale).translate(
            box.x + (box.width - width * scale) / 2, box.y + (box.height - height * scale) / 2))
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


def options(lang: str) -> dict:
    """What a template can be made of, with the names in `lang`: the screens draw their pull-downs from this and know no sheet or layout of their own."""
    return {
        "formats": [{"id": sheet.id, "name": translate(lang, f"label.format_{sheet.id}"),
                     "slots": [{"id": n, "name": translate(lang, f"label.slot_{sheet.id}_{n}")} for n in range(1, len(sheet.slots) + 1)]}
                    for sheet in FORMATS.values()],
        "layouts": [{"id": name, "name": translate(lang, f"label.layout_{name}")} for name in LAYOUTS],
        "fields": [{"id": field, "name": translate(lang, f"label.field_{field}")} for field in FIELDS],
        "max_templates": MAX_TEMPLATES, "max_name": MAX_NAME}


@bp.get("/options")
def get_options():
    return jsonify(options(request_language()))
