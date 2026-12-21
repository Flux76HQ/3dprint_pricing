"""Synthetic carrier labels for the tests.

A real one (the PDF PostNL sends through Marktplaats) holds a buyer's name and address, the seller's address and a parcel number, so a real one is never
committed, the same rule as for a Bambu Lab invoice (`bambu_invoices.py`). These are made here, with made-up people, in the shape of the real one: an A6 page
lying on its side (148 x 105 mm = 419.53 x 297.64 points), the sender small at the top left, the recipient in a box, "1 Collo" under it and a Code 128 barcode
with its digits at the bottom. Every piece of text is different, so a test can find where one of them ended up on a sheet.
"""
from io import BytesIO

from pypdf import PdfReader, PdfWriter, Transformation
from pypdf.actions import JavaScript
from pypdf.annotations import Link
from pypdf.generic import RectangleObject
from reportlab.graphics.barcode import code128
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas

A6_LANDSCAPE = (419.53, 297.64)                       # the size of the real label, in points
CODE = "3STEST000000001"
SENDER = ("Testmarkt B.V.", "Afzender:", "Anna Voorbeeld", "Proefstraat 1", "1234AB TESTSTAD")
RECIPIENT = ("Pieter Testman", "Oefenlaan 18", "5678CD PROEFDORP")


def label(*, pages: int = 1, size: tuple = A6_LANDSCAPE, code: str = CODE) -> bytes:
    """A carrier's label as a PDF: `pages` pages of it, each `size` points large (see `turned` for a page that is stored turned)."""
    buffer = BytesIO()
    canvas = Canvas(buffer, pagesize=size)
    width, height = size
    for _ in range(pages):
        canvas.setFont("Helvetica", 7)
        top = height - 14
        for line in SENDER:
            canvas.drawString(14, top, line)
            top -= 9
        canvas.setFont("Helvetica", 8)
        canvas.drawString(width * 0.5, height * 0.74, "TESTPOST")
        canvas.rect(width * 0.5, height * 0.35, width * 0.46, height * 0.38)
        canvas.setFont("Helvetica-Bold", 13)
        top = height * 0.69
        for line in RECIPIENT:
            canvas.drawString(width * 0.52, top, line)
            top -= 17
        canvas.setFont("Helvetica", 8)
        canvas.drawString(width * 0.84, height * 0.31, "1 Collo")
        code128.Code128(code, barHeight=38, barWidth=1.1, quiet=False).drawOn(canvas, width * 0.2, height * 0.1)
        canvas.drawCentredString(width * 0.5, height * 0.05, code)
        canvas.showPage()
    canvas.save()
    return buffer.getvalue()


A4_PORTRAIT = (595.28, 841.89)
FRAME = (85.04, 510.24, 425.2, 283.46)               # the 150 x 100 mm label on the A4 page, in points: x, y, width, height (from the bottom left corner)


def on_a4(*, code: str = CODE) -> bytes:
    """The label as the PostNL label printed from Marktplaats comes: not a page of its own but a framed 150 x 100 mm label in the upper part of an A4 page, with
    the rest of the page empty. Besides what `label` has it holds the price and "Franco" in two boxes at the top, "AVP" and the letter P, and the barcode runs the
    whole width of the label at the bottom. Made-up people, and every piece of text different, as in `label`."""
    buffer = BytesIO()
    canvas = Canvas(buffer, pagesize=A4_PORTRAIT)
    x, y, width, height = FRAME
    canvas.setLineWidth(0.283)
    canvas.rect(x, y, width, height)
    canvas.rect(x + 280, y + height - 25, 76, 20)
    canvas.rect(x + 363, y + height - 25, 57, 20)
    canvas.setFont("Helvetica-Bold", 10)
    canvas.drawString(x + 292, y + height - 19, "€ 1,23")
    canvas.setFont("Helvetica", 10)
    canvas.drawString(x + 372, y + height - 19, "Franco")
    canvas.drawString(x + 345, y + height - 55, "TESTPOST")
    canvas.drawString(x + 385, y + height - 70, "AVP")
    canvas.setFont("Helvetica", 7)
    top = y + height - 14
    for line in SENDER[1:]:
        canvas.drawString(x + 14, top, line)
        top -= 9
    canvas.rect(x + 207, y + 90, 209, 122)
    canvas.setFont("Helvetica", 11.5)
    canvas.drawString(x + 212, y + 195, RECIPIENT[0])
    canvas.drawString(x + 212, y + 180, RECIPIENT[1])
    canvas.setFont("Helvetica-Bold", 13)
    canvas.drawString(x + 212, y + 164, RECIPIENT[2])
    canvas.setFont("Helvetica", 8)
    canvas.drawString(x + 340, y + 78, "1 Collo")
    canvas.drawString(x + 400, y + 78, "Q")
    code128.Code128(code, barHeight=48, barWidth=1.1, quiet=False).drawOn(canvas, x + 14, y + 20)
    canvas.setFont("Helvetica", 12)
    canvas.drawCentredString(x + width / 2, y + 6, code)
    canvas.showPage()
    canvas.save()
    return buffer.getvalue()


# What a hostile or merely careless PDF can carry besides its page: a script that runs on opening, a link, an outline, a title.
SCRIPT = "app.alert('dit hoort niet op een label');"
TITLE = "Geheime titel van de afzender"


def with_extras(content: bytes) -> bytes:
    """The same PDF with a script to run on opening, a link, an outline entry and a title: none of it is a label, and none of it may be kept."""
    writer = PdfWriter(clone_from=BytesIO(content))
    writer.add_open_action(JavaScript(SCRIPT))
    writer.add_annotation(page_number=0, annotation=Link(rect=(0, 0, 100, 100), url="https://example.invalid/volg-mij"))
    writer.add_outline_item(title="Hoofdstuk", page_number=0)
    writer.add_metadata({"/Title": TITLE, "/Author": "Anna Voorbeeld"})
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


def turned(content: bytes, degrees: int) -> bytes:
    """The same PDF with `/Rotate` set to `degrees` (a multiple of 90, clockwise) and its box and content left as they were: a viewer shows the page turned, as with a
    page of a scan or of a program that stores its pages that way."""
    writer = PdfWriter(clone_from=BytesIO(content))
    writer.pages[0].rotate(degrees)
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


def moved(content: bytes, dx: float, dy: float) -> bytes:
    """The same PDF drawn on a page whose box starts at (dx, dy) and not at the corner (0, 0), the content moved with it: a viewer shows exactly the same label,
    because it shows only what is inside the box (some programs write their pages like that)."""
    writer = PdfWriter(clone_from=BytesIO(content))
    page = writer.pages[0]
    width, height = float(page.mediabox.width), float(page.mediabox.height)
    page.add_transformation(Transformation().translate(dx, dy))
    page.mediabox = RectangleObject((dx, dy, dx + width, dy + height))
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


def carried(content: bytes) -> dict:
    """What a PDF carries besides its page, read the way a viewer would: a script, an outline, a link on the page, a title. (Not found by looking for the text in
    the bytes: how a PDF writes a string down is the writer's business.)"""
    reader = PdfReader(BytesIO(content))
    root = reader.trailer["/Root"]
    return {"script": "/Names" in root and "/JavaScript" in root["/Names"], "outline": "/Outlines" in root,
            "link": "/Annots" in reader.pages[0], "title": bool((reader.metadata or {}).get("/Title"))}


def protected(content: bytes) -> bytes:
    """The same PDF with a password on it."""
    writer = PdfWriter(clone_from=PdfReader(BytesIO(content)))
    writer.encrypt("geheim", algorithm="RC4-128")
    out = BytesIO()
    writer.write(out)
    return out.getvalue()
