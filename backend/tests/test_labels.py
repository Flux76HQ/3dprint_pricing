"""Order labels: the sheets and layouts that can be chosen, the templates an administrator makes of them, and the PDF of one order's label."""
import io
import re
import uuid
from itertools import combinations

import pytest
from pypdf import PdfReader
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth

from app import i18n, labels
from tests import carrier_labels as carrier_fixtures
from tests.test_auth_api import H, post
from tests.test_domain_api import owner                      # noqa: F401  (fixture)
from tests.test_orders import business, new_order, pdf_images, picture, upload_logo
from tests.test_users import join_with_passkey

A4 = (210 * mm, 297 * mm)
TEMPLATE = {"name": "Verzendlabel A5", "format": "a4_2xa5", "layout": "verzendlabel"}


def templates(owner, *items):
    """Save these as the label templates (without ids, as the screen does) and return them as stored, with their ids."""
    res = owner.put("/api/preferences", json={"label_templates": list(items) or [TEMPLATE]}, headers=H)
    assert res.status_code == 200, res.get_json()
    return res.get_json()["label_templates"]


def label(owner, order, template, slot=None, **headers):
    query = f"template={template['id']}" + (f"&slot={slot}" if slot is not None else "")
    return owner.get(f"/api/orders/{order['id']}/label?{query}", headers=headers)


def texts(pdf: bytes) -> list:
    """[(x, y, text)] of everything written on the first page, in points from the bottom left corner."""
    found = []

    def visit(text, cm, tm, _font, _size):
        if text.strip():
            found.append((tm[4] * cm[0] + tm[5] * cm[2] + cm[4], tm[4] * cm[1] + tm[5] * cm[3] + cm[5], text.strip()))
    PdfReader(io.BytesIO(pdf)).pages[0].extract_text(visitor_text=visit)
    return found


def extents(pdf: bytes) -> list:
    """[(x, y, right edge, text)] of everything written on the first page: where each piece starts and where it ends (its width in the font it is set in)."""
    regular, bold = labels.invoice_docs._fonts()
    found = []

    def visit(text, cm, tm, font, size):
        if text.strip():
            name = bold if "Bold" in str((font or {}).get("/BaseFont", "")) else regular
            x = tm[4] * cm[0] + tm[5] * cm[2] + cm[4]
            found.append((x, tm[4] * cm[1] + tm[5] * cm[3] + cm[5], x + stringWidth(text.rstrip("\n"), name, size * (tm[0] or 1)), text.strip()))
    PdfReader(io.BytesIO(pdf)).pages[0].extract_text(visitor_text=visit)
    return found


# --- what can be chosen ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("lang", i18n.LANGUAGES)
def test_every_sheet_place_and_layout_has_a_name_in_every_language(lang):
    """A new sheet or layout is one entry in `labels.py` and its texts; without the texts the pull-down would show a key."""
    found = labels.options(lang)
    names = [sheet["name"] for sheet in found["formats"]] + [slot["name"] for sheet in found["formats"] for slot in sheet["slots"]] \
        + [layout["name"] for layout in found["layouts"]] + [field["name"] for field in found["fields"]]
    assert names and not [name for name in names if name.startswith("label.")], names
    assert [sheet["id"] for sheet in found["formats"]] == list(labels.FORMATS) and [layout["id"] for layout in found["layouts"]] == list(labels.LAYOUTS)
    assert [field["id"] for field in found["fields"]] == list(labels.FIELDS)


@pytest.mark.parametrize("sheet", labels.FORMATS.values(), ids=list(labels.FORMATS))
def test_the_places_of_a_sheet_lie_on_the_page_and_not_on_each_other(sheet):
    width, height = sheet.page_mm
    assert sheet.slots
    for x, y, w, h in sheet.slots:
        assert x >= 0 and y >= 0 and w > 0 and h > 0 and x + w <= width and y + h <= height, (x, y, w, h)
    for (ax, ay, aw, ah), (bx, by, bw, bh) in combinations(sheet.slots, 2):
        assert ax + aw <= bx or bx + bw <= ax or ay + ah <= by or by + bh <= ay, "two labels on one another"


def test_the_sheet_of_today_is_an_a4_with_two_a5_labels_above_one_another():
    sheet = labels.FORMATS["a4_2xa5"]
    assert sheet.page_mm == (210, 297) and sheet.slots == ((0, 0, 210, 148.5), (0, 148.5, 210, 148.5))


CHOICES = {"all on": {}, "all off": {field: False for field in labels.FIELDS},
           **{f"only {field}": {other: other == field for other in labels.FIELDS} for field in labels.FIELDS}}


@pytest.mark.parametrize("sheet", labels.FORMATS.values(), ids=list(labels.FORMATS))
@pytest.mark.parametrize("layout", labels.LAYOUTS)
@pytest.mark.parametrize("fields", CHOICES.values(), ids=list(CHOICES))
def test_every_layout_stays_inside_its_label_on_every_sheet_however_long_the_address_is(sheet, layout, fields):
    """A layout is drawn into the box it is given and never knows the sheet: a long name, address and subject are wrapped, made smaller and in the end
    cut, never drawn over the next label or off the paper."""
    long = "Stichting Vrienden van het Historisch Museum en Archief Utrecht-Oost " * 3
    order = {"number": 7, "customer_name": long, "customer_number": "K" * 30, "address": long, "postal_code": "1234 AB", "city": long, "country": long,
             "phone": "06 12345678", "subject": long, "email": "", "notes": ""}
    shop = {"name": long, "address": long, "postal_code": "3500 AA", "city": long, "country": long}
    for slot in range(1, len(sheet.slots) + 1):
        logo = {"content": picture(), "width_px": 600, "height_px": 200}
        pdf = labels.render(order, shop, logo, {"format": sheet.id, "layout": layout, "fields": fields}, slot)
        box = labels._box(sheet, slot)
        written = extents(pdf)
        assert written
        for x, y, end, text in written:
            assert box.x <= x and end <= box.x + box.width + 0.5 and box.y <= y <= box.y + box.height, (slot, text, x, end, y)


def test_a_long_line_is_cut_with_an_ellipsis_and_a_long_text_is_wrapped():
    regular, _ = labels.invoice_docs._fonts()
    clipped = labels._clip("Doorgaanwegmetdeheleverrelangestraatnaamenhuisnummer", regular, 20, 100)
    assert clipped.endswith("…") and stringWidth(clipped, regular, 20) <= 100
    assert labels._clip("Kort", regular, 20, 100) == "Kort"
    lines = labels._wrap("een tekst die over meerdere regels loopt en nog veel langer is dan dat", regular, 10, 120, max_lines=2)
    assert len(lines) == 2 and lines[-1].endswith("…") and all(stringWidth(line, regular, 10) <= 120 for line in lines)


# --- the templates -----------------------------------------------------------------------------------------------

def test_templates_are_kept_with_an_id_and_the_screen_does_not_have_to_make_one(owner):
    (first, second) = templates(owner, TEMPLATE, {**TEMPLATE, "name": "  Tweede  ", "colour": "red"})
    assert first["name"] == "Verzendlabel A5" and second["name"] == "Tweede" and first["id"] != second["id"]
    assert set(first) == {"id", "name", "format", "layout", "fields"} and set(second) == set(first)    # what is not a template's is dropped
    assert first["fields"] == {field: True for field in labels.FIELDS}                                 # nothing said: everything is printed
    assert owner.get("/api/preferences").get_json()["label_templates"] == [first, second]
    again = owner.put("/api/preferences", json={"label_templates": [second, first]}, headers=H).get_json()["label_templates"]
    assert again == [second, first]                                                                     # the ids stay, the order is the one given
    assert owner.put("/api/preferences", json={"theme": "dark"}, headers=H).get_json()["label_templates"] == [second, first]    # other changes leave them alone
    assert owner.put("/api/preferences", json={"label_templates": []}, headers=H).get_json()["label_templates"] == []


@pytest.mark.parametrize("bad", [
    "een sjabloon", {"name": "x"}, ["tekst"], [None],
    [{**TEMPLATE, "name": ""}], [{**TEMPLATE, "name": "   "}], [{**TEMPLATE, "name": "x" * (labels.MAX_NAME + 1)}], [{**TEMPLATE, "name": 5}], [{k: v for k, v in TEMPLATE.items() if k != "name"}],
    [{**TEMPLATE, "format": "a3"}], [{**TEMPLATE, "format": ""}], [{k: v for k, v in TEMPLATE.items() if k != "format"}],
    [{**TEMPLATE, "layout": "fraai"}], [{**TEMPLATE, "layout": None}],
    [{**TEMPLATE, "id": "geen-uuid"}], [{**TEMPLATE, "id": 12}],
    [{**TEMPLATE, "fields": "alles"}], [{**TEMPLATE, "fields": None}], [{**TEMPLATE, "fields": ["sender"]}], [{**TEMPLATE, "fields": {"kleur": True}}],
    [{**TEMPLATE, "fields": {"sender": "ja"}}], [{**TEMPLATE, "fields": {"sender": 0}}], [{**TEMPLATE, "fields": {"sender": None}}],
    [{**TEMPLATE, "id": "11111111-1111-4111-8111-111111111111"}, {**TEMPLATE, "id": "11111111-1111-4111-8111-111111111111"}],
    [TEMPLATE] * (labels.MAX_TEMPLATES + 1),
])
def test_a_template_that_makes_no_sense_is_refused_and_nothing_is_kept(owner, bad):
    kept = templates(owner)
    res = owner.put("/api/preferences", json={"label_templates": bad}, headers=H)
    assert res.status_code == 400 and res.get_json()["error"], bad
    assert owner.get("/api/preferences").get_json()["label_templates"] == kept


def test_the_most_templates_that_are_allowed_can_be_kept(owner):
    assert len(templates(owner, *[TEMPLATE] * labels.MAX_TEMPLATES)) == labels.MAX_TEMPLATES


def test_the_refusal_is_in_the_language_asked_for(owner):
    body = {"label_templates": [{**TEMPLATE, "format": "a3"}]}
    assert owner.put("/api/preferences", json=body, headers={**H, "X-Lang": "en"}).get_json()["error"] == "Unknown sheet format for a label template."
    assert owner.put("/api/preferences", json=body, headers={**H, "X-Lang": "nl"}).get_json()["error"] == "Onbekend vel-formaat voor een labelsjabloon."


def test_only_an_administrator_changes_the_templates_and_everybody_sees_and_uses_them(owner, app):
    (kept,) = templates(owner)
    order = new_order(owner)
    anna = join_with_passkey(app, owner, "Anna")
    res = anna.put("/api/preferences", json={"label_templates": []}, headers=H)
    assert res.status_code == 403
    assert anna.get("/api/preferences").get_json()["label_templates"] == [kept]
    assert label(anna, order, kept, 1).status_code == 200
    options = anna.get("/api/labels/options").get_json()
    assert [sheet["id"] for sheet in options["formats"]] == list(labels.FORMATS) and options["max_templates"] == labels.MAX_TEMPLATES


def test_the_options_come_in_the_language_asked_for(owner):
    nl = owner.get("/api/labels/options", headers={"X-Lang": "nl"}).get_json()
    en = owner.get("/api/labels/options", headers={"X-Lang": "en"}).get_json()
    a5 = lambda found: next(sheet for sheet in found["formats"] if sheet["id"] == "a4_2xa5")                    # noqa: E731
    assert a5(nl)["slots"] == [{"id": 1, "name": "Boven (label 1)"}, {"id": 2, "name": "Onder (label 2)"}]
    assert a5(en)["slots"] == [{"id": 1, "name": "Top (label 1)"}, {"id": 2, "name": "Bottom (label 2)"}]
    assert nl["layouts"] == [{"id": "verzendlabel", "name": "Verzendlabel"}, {"id": "compact", "name": "Compact (voor kleine labels)"}]
    assert en["layouts"] == [{"id": "verzendlabel", "name": "Shipping label"}, {"id": "compact", "name": "Compact (for small labels)"}]


def test_the_label_routes_need_a_session(client):
    assert client.get("/api/labels/options", headers=H).status_code == 401
    assert client.get("/api/orders/" + "0" * 8 + "-0000-0000-0000-" + "0" * 12 + "/label?template=x", headers=H).status_code == 401


# --- the label itself --------------------------------------------------------------------------------------------

def test_the_label_is_one_a4_page_with_one_label_on_the_place_asked_for(owner):
    business(owner)
    (template,) = templates(owner)
    order = new_order(owner, subject="Rack-houders voor oktober")
    page_height = A4[1]
    half = page_height / 2
    for slot, upper in ((None, True), (1, True), (2, False)):
        res = label(owner, order, template, slot)
        assert res.status_code == 200 and res.mimetype == "application/pdf" and res.data.startswith(b"%PDF")
        assert res.headers["Content-Disposition"] == f'attachment; filename="Label-{order["number"]}.pdf"'
        reader = PdfReader(io.BytesIO(res.data))
        assert len(reader.pages) == 1 and abs(float(reader.pages[0].mediabox.width) - A4[0]) < 0.5 and abs(float(reader.pages[0].mediabox.height) - page_height) < 0.5
        written = texts(res.data)
        assert written and all((y > half) == upper for _, y, _ in written), (slot, written)            # the other half of the sheet stays empty
        everything = " ".join(text for _, _, text in written)
        for word in ("Jan Jansen", "Kerkstraat 1", "1234 AB Utrecht", "Nederland", "Flux76 Prints", "Industrieweg 5", "3500 AA Utrecht",
                     f"Bestelling {order['number']}", "Klantnummer K9999", "Rack-houders voor oktober"):
            assert word in everything, (word, everything)


def test_the_label_says_what_the_order_says_now_and_is_not_kept(owner):
    business(owner)
    (template,) = templates(owner)
    order = new_order(owner, subject="Eerst")
    assert "Eerst" in " ".join(t for _, _, t in texts(label(owner, order, template).data))
    owner.put(f"/api/orders/{order['id']}", json={**order, "subject": "Daarna"}, headers=H)
    now = " ".join(t for _, _, t in texts(label(owner, order, template).data))
    assert "Daarna" in now and "Eerst" not in now


def test_the_label_follows_the_language_of_the_invoice(owner):
    (template,) = templates(owner)
    order = new_order(owner)
    business(owner, invoice_language="en")
    english = " ".join(t for _, _, t in texts(label(owner, order, template).data))
    assert "FROM" in english and "TO" in english and f"Order {order['number']}" in english and "Customer number K9999" in english
    business(owner, invoice_language="nl")
    dutch = " ".join(t for _, _, t in texts(label(owner, order, template).data))
    assert "VAN" in dutch and "AAN" in dutch and f"Bestelling {order['number']}" in dutch


def test_without_company_details_there_is_no_sender_but_there_is_a_label(owner):
    (template,) = templates(owner)
    order = new_order(owner)
    written = " ".join(t for _, _, t in texts(label(owner, order, template).data))
    assert "VAN" not in written and "Jan Jansen" in written


def test_the_logo_is_on_the_label_when_there_is_one(owner):
    business(owner)
    (template,) = templates(owner)
    order = new_order(owner)
    assert pdf_images(label(owner, order, template).data) == 0
    assert upload_logo(owner, "logo.png", picture()).status_code == 201
    assert pdf_images(label(owner, order, template).data) == 1


def test_an_order_without_lines_still_gets_a_label(owner):
    (template,) = templates(owner)
    assert label(owner, new_order(owner, []), template).status_code == 200


@pytest.mark.parametrize("slot", ["0", "3", "-1", "x", "1.5", ""])
def test_a_place_that_is_not_on_the_sheet_is_refused_with_the_number_of_places(owner, slot):
    (template,) = templates(owner)
    res = owner.get(f"/api/orders/{new_order(owner)['id']}/label?template={template['id']}&slot={slot}", headers={**H, "X-Lang": "en"})
    assert res.status_code == 400 and res.get_json()["error"] == "That position is not on the sheet: choose a position from 1 to 2."


def test_an_unknown_template_or_order_is_not_found(owner):
    (template,) = templates(owner)
    order = new_order(owner)
    assert owner.get(f"/api/orders/{order['id']}/label", headers=H).status_code == 404                       # no template named
    assert owner.get(f"/api/orders/{order['id']}/label?template=11111111-1111-4111-8111-111111111111", headers=H).status_code == 404
    assert owner.get(f"/api/orders/{order['id']}/label?template=niet-een-id", headers=H).status_code == 404
    assert owner.get(f"/api/orders/11111111-1111-4111-8111-111111111111/label?template={template['id']}", headers=H).status_code == 404
    assert label(owner, order, {"id": template["id"].upper()}).status_code == 200                              # the id is the same however it is written


def test_a_template_of_a_sheet_or_layout_a_later_release_no_longer_has_is_not_found(owner, monkeypatch):
    (template,) = templates(owner)
    order = new_order(owner)
    monkeypatch.delitem(labels.FORMATS, "a4_2xa5")
    assert label(owner, order, template).status_code == 404
    monkeypatch.undo()
    monkeypatch.delitem(labels.LAYOUTS, "verzendlabel")
    assert label(owner, order, template).status_code == 404


def test_a_new_sheet_and_a_new_layout_are_one_entry_each(owner, monkeypatch):
    """The point of the registries: another sheet (four A6 labels) and another layout work without a change anywhere else."""
    business(owner)
    monkeypatch.setitem(labels.FORMATS, "a4_4xa6", labels.Sheet("a4_4xa6", (210, 297), ((0, 0, 105, 148.5), (105, 0, 105, 148.5), (0, 148.5, 105, 148.5), (105, 148.5, 105, 148.5))))

    @labels.layout("alleen_naam")
    def only_the_name(canvas, box, data):
        canvas.drawString(box.x + 10, box.y + box.height - 20, data.recipient[0])
    monkeypatch.setitem(i18n._CATALOGS["nl"], "label.format_a4_4xa6", "A4 met 4 labels (A6)")
    monkeypatch.setitem(i18n._CATALOGS["nl"], "label.slot_a4_4xa6_3", "Linksonder")
    monkeypatch.setitem(i18n._CATALOGS["nl"], "label.layout_alleen_naam", "Alleen de naam")
    try:
        (template,) = templates(owner, {"name": "Klein", "format": "a4_4xa6", "layout": "alleen_naam"})
        order = new_order(owner)
        (x, y, text) = texts(label(owner, order, template, 3).data)[0]
        assert text == "Jan Jansen" and x < A4[0] / 2 and y < A4[1] / 2                                  # the third place: bottom left
        assert label(owner, order, template, 5).status_code == 400
        options = owner.get("/api/labels/options", headers={"X-Lang": "nl"}).get_json()
        assert [f["id"] for f in options["formats"]] == [*labels.FORMATS] and options["formats"][-1]["id"] == "a4_4xa6"
        assert options["formats"][-1]["slots"][2]["name"] == "Linksonder"                                  # a text of its own wins over the generic name of a place
        assert options["formats"][-1]["slots"][3]["name"] == "Label 4 (rij 4, kolom 1)"          # this hand-made sheet says nothing of columns: one
    finally:
        labels.LAYOUTS.pop("alleen_naam", None)


# --- the sheets: A4 and Letter -----------------------------------------------------------------------------------

GRID = {"a4_1up": (1, 1), "a4_2xa5": (1, 2), "a4_4up": (2, 2), "a4_6up": (2, 3), "a4_8up": (2, 4),
        "letter_1up": (1, 1), "letter_2up": (1, 2), "letter_4up": (2, 2), "letter_6up": (2, 3), "letter_8up": (2, 4)}


def test_there_are_sheets_of_1_2_4_6_and_8_labels_on_both_a4_and_letter():
    assert set(labels.FORMATS) == set(GRID)
    for sheet_id, (cols, rows) in GRID.items():
        sheet = labels.FORMATS[sheet_id]
        assert len(sheet.slots) == cols * rows and sheet.cols == cols
        assert sheet.page_mm == ((210, 297) if sheet_id.startswith("a4") else (215.9, 279.4))
        total = sum(w * h for _, _, w, h in sheet.slots)                                         # the labels together are the whole sheet: no margin, no gap
        assert abs(total / (sheet.page_mm[0] * sheet.page_mm[1]) - 1) < 0.0001, sheet_id
        assert all(abs(w - sheet.slots[0][2]) < 0.01 and abs(h - sheet.slots[0][3]) < 0.01 for _, _, w, h in sheet.slots)       # every label is as large as the first


def test_letter_is_8_5_by_11_inch_and_its_labels_are_the_inches_they_say():
    inch = 25.4
    sheet = labels.FORMATS["letter_8up"]
    assert abs(sheet.page_mm[0] / inch - 8.5) < 0.01 and abs(sheet.page_mm[1] / inch - 11) < 0.01
    _, _, width, height = sheet.slots[0]
    assert abs(width / inch - 4.25) < 0.01 and abs(height / inch - 2.75) < 0.01


def test_the_places_are_numbered_row_by_row_from_the_top_left_and_called_that():
    sheet = labels.FORMATS["a4_8up"]
    assert [(x, y) for x, y, _, _ in sheet.slots][:4] == [(0, 0), (105, 0), (0, 74.25), (105, 74.25)]
    nl = {s["id"]: s for s in labels.options("nl")["formats"]}
    en = {s["id"]: s for s in labels.options("en")["formats"]}
    assert nl["a4_8up"]["slots"][3]["name"] == "Label 4 (rij 2, kolom 2)" and en["a4_8up"]["slots"][3]["name"] == "Label 4 (row 2, column 2)"
    assert nl["letter_1up"]["slots"] == [{"id": 1, "name": "Label 1 (rij 1, kolom 1)"}]
    assert nl["a4_2xa5"]["slots"][0]["name"] == "Boven (label 1)"                              # a name of its own is kept


@pytest.mark.parametrize("sheet_id", list(GRID))
def test_the_label_comes_out_on_a_page_of_the_size_of_the_sheet_on_every_sheet(owner, sheet_id):
    business(owner)
    (template,) = templates(owner, {**TEMPLATE, "format": sheet_id})
    order = new_order(owner)
    sheet = labels.FORMATS[sheet_id]
    for slot in (1, len(sheet.slots)):
        res = label(owner, order, template, slot)
        assert res.status_code == 200
        page = PdfReader(io.BytesIO(res.data)).pages[0]
        assert abs(float(page.mediabox.width) - sheet.page_mm[0] * mm) < 0.5 and abs(float(page.mediabox.height) - sheet.page_mm[1] * mm) < 0.5
        box = labels._box(sheet, slot)
        written = extents(res.data)
        assert any("Jan Jansen" in text for _, _, _, text in written)
        assert all(box.x <= x and end <= box.x + box.width + 0.5 and box.y <= y <= box.y + box.height for x, y, end, _ in written)


def test_a_small_label_has_smaller_type_than_a_large_one_but_never_too_small_and_a_large_one_is_what_it_was():
    order = {"number": 7, "customer_name": "Jan Jansen", "customer_number": "K1", "address": "Kerkstraat 1", "postal_code": "1234 AB", "city": "Utrecht", "country": "Nederland",
             "phone": "06 12345678", "subject": "Rack-houders", "email": "", "notes": ""}
    shop = {"name": "Flux76 Prints"}

    def size_of(sheet_id, word, layout="verzendlabel"):
        pdf = labels.render(order, shop, None, {"format": sheet_id, "layout": layout}, 1)
        sizes = []
        PdfReader(io.BytesIO(pdf)).pages[0].extract_text(visitor_text=lambda text, cm, tm, font, size: sizes.append(size * (tm[0] or 1)) if word in text else None)
        return sizes[0]

    def smallest(sheet_id, layout):
        pdf = labels.render(order, shop, None, {"format": sheet_id, "layout": layout}, 1)
        sizes = []
        PdfReader(io.BytesIO(pdf)).pages[0].extract_text(visitor_text=lambda text, cm, tm, font, size: sizes.append(size * (tm[0] or 1)) if text.strip() else None)
        return min(sizes)
    assert size_of("a4_2xa5", "Jan Jansen") == 28 and size_of("a4_1up", "Jan Jansen") == 28           # a label of an A5 or larger: the sizes it always had
    assert size_of("a4_2xa5", "Flux76 Prints") == 9.5 and size_of("a4_1up", "Flux76 Prints") == 9.5
    assert size_of("a4_8up", "Jan Jansen") < 28                                                       # the address takes what fits
    assert size_of("a4_4up", "Flux76 Prints") < 9.5 and size_of("a4_8up", "Flux76 Prints") <= size_of("a4_4up", "Flux76 Prints")
    for sheet_id in labels.FORMATS:                                                                   # but nothing is set smaller than a printer makes legible
        for layout in labels.LAYOUTS:
            assert smallest(sheet_id, layout) >= 5.5, (sheet_id, layout)
    assert labels._scale(labels.Box(0, 0, 600, 500)) == 1 and labels._scale(labels.Box(0, 0, 100, 400)) < 1


def test_the_compact_layout_has_everything_on_one_small_label_and_leaves_out_the_logo(owner):
    business(owner)
    upload_logo(owner, "logo.png", picture())
    (template,) = templates(owner, {**TEMPLATE, "format": "a4_8up", "layout": "compact"})
    order = new_order(owner, subject="Rack-houders voor oktober", phone="06 12345678")
    pdf = label(owner, order, template, 2).data
    said = " ".join(text for _, _, text in texts(pdf))
    for word in ("Flux76 Prints", "Jan Jansen", "Kerkstraat 1", "1234 AB Utrecht", "Nederland", "Tel. 06 12345678", f"Bestelling {order['number']}", f"Klantnummer {order['customer_number']}", "Rack-houders"):
        assert word in said, (word, said)
    assert pdf_images(pdf) == 0
    assert all(y > A4[1] / 2 and x > 105 * mm - 1 for x, y, _ in texts(pdf))                 # the second place: top right


# --- the labels of several orders in one PDF ---------------------------------------------------------------------

def pages_of(pdf: bytes) -> list:
    """For every page of the PDF the text on it, as (x, y, text) in points from the bottom left corner."""
    out = []
    for page in PdfReader(io.BytesIO(pdf)).pages:
        found = []
        page.extract_text(visitor_text=lambda text, cm, tm, _font, _size, found=found: found.append((tm[4] * cm[0] + tm[5] * cm[2] + cm[4], tm[4] * cm[1] + tm[5] * cm[3] + cm[5], text.strip())) if text.strip() else None)
        out.append(found)
    return out


def many(owner, n, **template):
    """n orders for n customers (Klant 1 ... Klant n, in the order made), and the template (on a4_4up unless told otherwise)."""
    business(owner)
    (made,) = templates(owner, {**TEMPLATE, "format": "a4_4up", **template})
    orders = [new_order(owner, customer_name=f"Klant {i}", address=f"Straat {i}") for i in range(1, n + 1)]
    return made, orders


def batch(owner, template, orders=None, slot=None, **body):
    """The labels of these orders (their own labels, in this order) in one PDF; `items=[...]` says it per label, `body` the rest of the request."""
    items = body.pop("items") if "items" in body else [{"order_id": order["id"], "kind": "own"} for order in orders or []]
    return owner.post("/api/orders/labels", json={"template": template["id"], "items": items, **({"slot": slot} if slot is not None else {}), **body}, headers=H)


def carrier_on(owner, order):
    """Keep a made-up PostNL label on the order (its recipient is Pieter Testman)."""
    res = owner.put(f"/api/orders/{order['id']}/carrier-label", data={"file": (io.BytesIO(carrier_fixtures.label()), "PostNL.pdf")}, headers=H, content_type="multipart/form-data")
    assert res.status_code == 200, res.get_json()


def who(page) -> list:
    """The customers on a page, in the order of the places on the sheet: top left, top right, bottom left, bottom right."""
    named = sorted((found for found in page if re.fullmatch(r"Klant \d+", found[2])), key=lambda found: (found[1] < A4[1] / 2, found[0]))
    return [text for _, _, text in named]


def test_every_order_asked_for_gets_its_label_on_the_places_of_a_sheet_one_after_the_other(owner):
    template, orders = many(owner, 6)
    res = batch(owner, template, orders)
    assert res.status_code == 200 and res.mimetype == "application/pdf" and res.data.startswith(b"%PDF")
    assert res.headers["X-Label-Count"] == "6" and re.fullmatch(r'attachment; filename="Labels-\d{4}-\d{2}-\d{2}\.pdf"', res.headers["Content-Disposition"])
    pages = pages_of(res.data)
    assert len(pages) == 2                                                                          # four places on a sheet: 4 and then 2
    assert who(pages[0]) == ["Klant 1", "Klant 2", "Klant 3", "Klant 4"] and who(pages[1]) == ["Klant 5", "Klant 6"]
    assert abs(float(PdfReader(io.BytesIO(res.data)).pages[1].mediabox.width) - A4[0]) < 0.5


def test_only_the_orders_picked_get_a_label_in_the_order_they_are_given(owner):
    template, orders = many(owner, 4)
    res = batch(owner, template, [orders[2], orders[0]])
    assert res.headers["X-Label-Count"] == "2" and who(pages_of(res.data)[0]) == ["Klant 3", "Klant 1"]
    assert who(pages_of(batch(owner, template, [orders[1], orders[1]]).data)[0]) == ["Klant 2", "Klant 2"]          # an order can have two (a label for each parcel)


def test_the_first_label_goes_in_the_place_asked_for_and_the_places_before_it_stay_empty(owner):
    template, orders = many(owner, 3)
    pages = pages_of(batch(owner, template, orders, slot=3).data)
    assert len(pages) == 2
    assert who(pages[0]) == ["Klant 1", "Klant 2"] and all(y < A4[1] / 2 for _, y, _ in pages[0])                    # places 3 and 4: the bottom half
    assert who(pages[1]) == ["Klant 3"] and all(y > A4[1] / 2 and x < A4[0] / 2 for x, y, _ in pages[1])         # a new sheet starts at place 1: top left


def test_exactly_a_full_sheet_makes_one_page_and_not_an_empty_second(owner):
    template, orders = many(owner, 4)
    assert len(PdfReader(io.BytesIO(batch(owner, template, orders).data)).pages) == 1
    assert len(PdfReader(io.BytesIO(batch(owner, template, orders, slot=2).data)).pages) == 2


def test_a_label_in_a_batch_is_the_label_of_the_order_alone(owner):
    template, orders = many(owner, 2)
    alone = texts(label(owner, orders[1], template, 1).data)
    together = [found for found in pages_of(batch(owner, template, [orders[0], orders[1]]).data)[0] if found[0] > A4[0] / 2 - 1 and found[1] > A4[1] / 2]       # place 2: top right
    assert [text for _, _, text in together] == [text for _, _, text in alone]                      # the same words in the same order, drawn by the same layout
    assert all(abs((x - A4[0] / 2) - ax) < 0.01 and abs(y - ay) < 0.01 for (x, y, _), (ax, ay, _) in zip(together, alone))      # on place 2 instead of place 1: half a sheet to the right


def test_the_carrier_label_of_an_order_takes_part_and_takes_a_place_of_its_own(owner):
    template, orders = many(owner, 3)
    carrier_on(owner, orders[1])
    items = [{"order_id": orders[0]["id"], "kind": "own"}, {"order_id": orders[1]["id"], "kind": "carrier"}, {"order_id": orders[1]["id"], "kind": "own"},
             {"order_id": orders[2]["id"], "kind": "own"}, {"order_id": orders[1]["id"], "kind": "carrier"}]
    res = batch(owner, template, items=items)
    assert res.status_code == 200 and res.headers["X-Label-Count"] == "5"
    pages = pages_of(res.data)
    assert len(pages) == 2
    half_x, half_y = A4[0] / 2, A4[1] / 2
    first = pages[0]
    assert who(first) == ["Klant 1", "Klant 2", "Klant 3"]                                          # own labels, with a hole where the carrier's label is: place 2 (top right)
    carrier_text = [(x, y) for x, y, text in first if text == carrier_fixtures.RECIPIENT[0]]
    assert carrier_text and all(x > half_x and y > half_y for x, y in carrier_text)                   # on the second place, as large as it fits there
    assert not [1 for x, y, text in first if x > half_x and y > half_y and text.startswith("Klant")]  # and nothing of an own label on that place
    assert [text for _, _, text in pages[1] if text == carrier_fixtures.RECIPIENT[0]] and not who(pages[1])       # the fifth: a carrier's label on a new sheet, top left
    assert all(x < half_x and y > half_y for x, y, _ in pages[1])
    assert abs(float(PdfReader(io.BytesIO(res.data)).pages[0].mediabox.width) - A4[0]) < 0.5


def test_a_carrier_label_the_order_does_not_have_is_refused_and_nothing_is_made(owner):
    template, orders = many(owner, 1)
    res = batch(owner, template, items=[{"order_id": orders[0]["id"], "kind": "carrier"}])
    assert res.status_code == 404 and "label" in res.get_json()["error"].lower()


def test_the_order_list_says_which_orders_have_a_carrier_label(owner):
    _, orders = many(owner, 2)
    carrier_on(owner, orders[1])
    listed = {o["id"]: o["has_carrier_label"] for o in owner.get("/api/orders").get_json()}
    assert listed == {orders[0]["id"]: False, orders[1]["id"]: True}


def test_a_batch_that_cannot_be_made_says_why_and_makes_nothing(owner):
    template, orders = many(owner, 1)
    assert batch(owner, template, orders, slot=5).status_code == 400 and "4" in batch(owner, template, orders, slot=5).get_json()["error"]
    assert batch(owner, template, orders, slot="x").status_code == 400
    assert batch(owner, {"id": "nope"}, orders).status_code == 404
    assert batch(owner, template, []).status_code == 404 and batch(owner, template, []).get_json()["error"] == "Er zijn geen bestellingen om labels voor te maken."
    for bad in (None, "x", [1], [{"order_id": orders[0]["id"]}], [{"order_id": "nope", "kind": "own"}], [{"order_id": orders[0]["id"], "kind": "other"}]):
        assert batch(owner, template, items=bad).status_code == 400, bad
    assert batch(owner, template, items=[{"order_id": str(uuid.uuid4()), "kind": "own"}]).status_code == 404


def test_a_batch_is_capped_and_the_cap_is_in_the_options(owner, monkeypatch):
    template, orders = many(owner, 3)
    monkeypatch.setattr(labels, "MAX_BATCH", 2)
    assert batch(owner, template, orders).status_code == 400
    assert owner.get("/api/labels/options", headers=H).get_json()["max_batch"] == 2
    monkeypatch.setattr(labels, "MAX_BATCH", 3)
    assert batch(owner, template, orders).status_code == 200


def test_the_batch_route_needs_a_session(client):
    assert client.post("/api/orders/labels", json={"template": "x", "items": []}, headers=H).status_code == 401


def test_the_batch_follows_the_language_of_the_invoice_and_uses_the_fields_of_the_template(owner):
    business(owner, invoice_language="en")
    (template,) = templates(owner, {**TEMPLATE, "format": "a4_4up", "fields": {"order_number": False, "sender": False}})
    order = new_order(owner)
    said = " ".join(text for page in pages_of(batch(owner, template, [order]).data) for _, _, text in page)
    assert "Jan Jansen" in said and "Flux76 Prints" not in said and "Order " not in said and "Customer number K9999" in said


def test_the_place_after_a_batch_is_where_the_next_label_of_the_sheet_goes():
    assert labels.next_slot("a4_4up", 1, 2) == 3 and labels.next_slot("a4_4up", 3, 2) == 1 and labels.next_slot("a4_4up", 1, 4) == 1
    assert labels.next_slot("a4_4up", 2, 7) == 1 and labels.next_slot("a4_1up", 1, 5) == 1


# --- the fields ------------------------------------------------------------------------------------------------

MARKERS = {"sender": "Flux76 Prints", "country": "Nederland", "phone": "Tel. 06 12345678", "order_number": "Bestelling ", "customer_number": "Klantnummer ",
           "subject": "Rack-houders voor oktober", "logo": None}                  # the logo is a picture: it is counted, not read


def everything(owner, **fields):
    """An order with everything filled in, its label with these fields on or off (the rest on), and the text and the number of pictures on it."""
    business(owner)
    upload_logo(owner, "logo.png", picture())
    (template,) = templates(owner, {**TEMPLATE, "fields": fields})
    order = new_order(owner, subject="Rack-houders voor oktober", phone="06 12345678")
    pdf = label(owner, order, template).data
    return " ".join(text for _, _, text in texts(pdf)), pdf_images(pdf)


def test_every_field_is_there_when_it_is_on_and_gone_when_it_is_off_and_the_rest_stays(owner):
    """A field in `FIELDS` that `label_data` does not honour would be a switch that does nothing: each one is switched off alone."""
    assert set(MARKERS) == set(labels.FIELDS), "a new field needs a marker here"
    full, pictures = everything(owner)
    assert pictures == 1 and all(marker in full for marker in MARKERS.values() if marker)
    for field, marker in MARKERS.items():
        written, pictures = everything(owner, **{field: False})
        if marker:
            assert marker not in written, field
            assert pictures == 1
        else:
            assert pictures == 0, field
        for other, other_marker in MARKERS.items():
            if other != field and other_marker:
                assert other_marker in written, (field, other)                                  # the rest is untouched
        assert "Jan Jansen" in written and "Kerkstraat 1" in written and "1234 AB Utrecht" in written      # the customer's address is always there


def test_with_everything_off_the_label_holds_only_the_address_of_the_recipient_in_the_middle(owner):
    written, pictures = everything(owner, **{field: False for field in labels.FIELDS})
    assert pictures == 0
    assert written == "AAN Jan Jansen Kerkstraat 1 1234 AB Utrecht"
    (template,) = templates(owner, {**TEMPLATE, "fields": {field: False for field in labels.FIELDS}})
    pdf = label(owner, new_order(owner), template).data
    found = texts(pdf)
    box = labels._box(labels.FORMATS["a4_2xa5"], 1)
    middle = (max(y for _, y, _ in found) + min(y for _, y, _ in found)) / 2
    assert abs(middle - (box.y + box.height / 2)) < 3, (middle, box)                                 # centred on the label: no gap is kept for what is not there
    assert not re.search(rb"\sl\s", PdfReader(io.BytesIO(pdf)).pages[0].get_contents().get_data())      # and no rule: there is nothing above or below to separate it from
    full = label(owner, new_order(owner), templates(owner)[0]).data
    assert len(re.findall(rb"\sl\s", PdfReader(io.BytesIO(full)).pages[0].get_contents().get_data())) == 2        # (with everything on there are two)


def test_the_sender_can_be_left_off_while_the_logo_stays_and_the_other_way_round(owner):
    written, pictures = everything(owner, sender=False)
    assert "Flux76 Prints" not in written and "VAN" not in written and pictures == 1
    written, pictures = everything(owner, logo=False)
    assert "Flux76 Prints" in written and "VAN" in written and pictures == 0


def test_a_template_from_before_the_fields_prints_everything(owner, app):
    """A template stored by the release that had no fields has no `fields`: it prints what it always did."""
    from tests.conftest import connect
    business(owner)
    (template,) = templates(owner)
    with connect(app.config["APP_CONFIG"].database_path) as conn:
        import json
        row = conn.execute("SELECT preferences FROM shared_preferences").fetchone()[0]                    # already a dict
        row["label_templates"] = [{k: v for k, v in row["label_templates"][0].items() if k != "fields"}]
        conn.execute("UPDATE shared_preferences SET preferences = %s", (json.dumps(row),))
    assert "fields" not in owner.get("/api/preferences").get_json()["label_templates"][0]
    written = " ".join(text for _, _, text in texts(label(owner, new_order(owner, subject="Eerst"), template).data))
    assert "Flux76 Prints" in written and "Eerst" in written and "Klantnummer" in written


def test_the_fields_are_in_the_options_in_the_language_asked_for(owner):
    en = owner.get("/api/labels/options", headers={"X-Lang": "en"}).get_json()["fields"]
    nl = owner.get("/api/labels/options", headers={"X-Lang": "nl"}).get_json()["fields"]
    assert [f["id"] for f in en] == list(labels.FIELDS) == [f["id"] for f in nl]
    assert {f["id"]: f["name"] for f in nl}["sender"] == "Afzendadres (je bedrijfsgegevens)" and {f["id"]: f["name"] for f in en}["sender"] == "Sender address (your business details)"


# --- backup ----------------------------------------------------------------------------------------------------

def test_the_templates_are_in_a_backup_and_come_back_with_it(owner):
    kept = templates(owner, TEMPLATE, {**TEMPLATE, "name": "Tweede", "fields": {"sender": False, "phone": False}})
    assert kept[1]["fields"]["sender"] is False and kept[1]["fields"]["subject"] is True
    doc = owner.get("/api/backup", headers=H).get_json()
    assert doc["preferences"]["label_templates"] == kept
    owner.put("/api/preferences", json={"label_templates": []}, headers=H)
    assert post(owner, "/api/backup/restore", doc).status_code == 200
    assert owner.get("/api/preferences").get_json()["label_templates"] == kept
    order = new_order(owner)
    assert label(owner, order, kept[1], 2).status_code == 200                                              # the same ids, so a remembered choice still works


def test_a_backup_from_before_the_templates_restores_and_a_broken_one_is_refused(owner):
    doc = owner.get("/api/backup", headers=H).get_json()
    assert "label_templates" not in doc["preferences"]
    assert post(owner, "/api/backup/restore", doc).status_code == 200
    assert "label_templates" not in owner.get("/api/preferences").get_json()
    kept = templates(owner)
    doc["preferences"]["label_templates"] = [{**TEMPLATE, "format": "a3"}]
    assert post(owner, "/api/backup/restore", doc).status_code == 400
    assert owner.get("/api/preferences").get_json()["label_templates"] == kept
