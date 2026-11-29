"""The carrier's label on an order: the PDF PostNL sends (through Marktplaats) kept on the order, and printed on the sheets of the own labels.

Only synthetic labels (`carrier_labels.py`): a real one holds a name and an address."""
import base64
import io
import uuid

import pytest
from pypdf import PdfReader
from reportlab.lib.units import mm

from app import labels
from tests import carrier_labels as fixtures
from tests.test_auth_api import H
from tests.test_backup import NL, backup
from tests.test_domain_api import owner                      # noqa: F401  (fixture)
from tests.test_labels import LABELS, PREVIEW, dark, pictures, several, templates, texts, three, written
from tests.test_orders import new_order
from tests.test_users import join_with_passkey

LABEL = fixtures.label()
MARGIN = 4 * mm                                              # kept clear round the label inside its place (a decision of the design: a change of it is a change here too)


def put_label(client, order, content, name="PostNL_Label.pdf", headers=None):
    return client.put(f"/api/orders/{order['id']}/carrier-label", data={"file": (io.BytesIO(content), name)}, headers=headers or NL, content_type="multipart/form-data")


def carrier(client, order):
    return client.get(f"/api/orders/{order['id']}").get_json()["carrier_label"]


def print_label(client, order, template=None, slot=None, headers=None):
    query = [f"template={template['id']}" if template else "", f"slot={slot}" if slot is not None else ""]
    return client.get(f"/api/orders/{order['id']}/carrier-label?{'&'.join(q for q in query if q)}", headers=headers or NL)


def kept(app, order):
    """The row as it is in the database, or None."""
    with app.extensions["pool"].connection() as conn:
        return conn.execute("SELECT filename, content, size_bytes FROM order_carrier_labels WHERE order_id = %s", (order["id"],)).fetchone()


def count(app) -> int:
    with app.extensions["pool"].connection() as conn:
        return conn.execute("SELECT count(*) AS n FROM order_carrier_labels").fetchone()["n"]


def size_of(pdf: bytes) -> tuple:
    box = PdfReader(io.BytesIO(pdf)).pages[0].mediabox
    return float(box.width), float(box.height)


def assert_placed(sheet_pdf: bytes, source_pdf: bytes, sheet: "labels.Sheet", slot: int) -> None:
    """The label in `source_pdf` is on the sheet in place `slot`: every piece of its text where a label as large as fits with `MARGIN` round it, centred in that
    place, would have it, and nothing else is on the sheet. (The source's own coordinates, so this does not depend on how the code works it out.)"""
    assert size_of(sheet_pdf) == pytest.approx((sheet.page_mm[0] * mm, sheet.page_mm[1] * mm), abs=0.01)
    assert len(PdfReader(io.BytesIO(sheet_pdf)).pages) == 1
    x, top, width, height = sheet.slots[slot - 1]                                        # in mm from the top left corner of the page
    box_x, box_y, box_w, box_h = x * mm, (sheet.page_mm[1] - top - height) * mm, width * mm, height * mm
    w, h = size_of(source_pdf)
    scale = min((box_w - 2 * MARGIN) / w, (box_h - 2 * MARGIN) / h)
    left, bottom = box_x + (box_w - w * scale) / 2, box_y + (box_h - h * scale) / 2
    assert left >= box_x + MARGIN - 0.01 and bottom >= box_y + MARGIN - 0.01                         # inside the place, with the margin
    assert left + w * scale <= box_x + box_w - MARGIN + 0.01 and bottom + h * scale <= box_y + box_h - MARGIN + 0.01
    source, found = {t: (x, y) for x, y, t in texts(source_pdf)}, {t: (x, y) for x, y, t in texts(sheet_pdf)}
    assert source and set(found) == set(source)                                               # all of it is there, and nothing else
    for text, (x, y) in found.items():
        assert x == pytest.approx(left + source[text][0] * scale, abs=0.5) and y == pytest.approx(bottom + source[text][1] * scale, abs=0.5), text


# --- keeping it on the order -------------------------------------------------------------------------------------

def test_a_carrier_label_is_kept_on_the_order_replaced_and_removed(owner, app):
    template = templates(owner)[0]
    order = new_order(owner)
    assert carrier(owner, order) is None and print_label(owner, order, template).status_code == 404
    res = put_label(owner, order, LABEL, "PostNL_Label.pdf")
    assert res.status_code == 200, res.get_json()
    label = res.get_json()["carrier_label"]
    assert label["filename"] == "PostNL_Label.pdf" and label["size_bytes"] > 0 and label["created_at"]
    assert carrier(owner, order) == label and kept(app, order)["size_bytes"] == label["size_bytes"] == len(bytes(kept(app, order)["content"]))

    other = fixtures.label(code="3STEST000000002")                                           # a new upload replaces it: one per order
    assert put_label(owner, order, other, "tweede.pdf").get_json()["carrier_label"]["filename"] == "tweede.pdf"
    assert count(app) == 1
    printed = [t for _, _, t in texts(print_label(owner, order, template).data)]
    assert "3STEST000000002" in printed and fixtures.CODE not in printed

    assert owner.delete(f"/api/orders/{order['id']}/carrier-label", headers=H).get_json() == {"ok": True}
    assert carrier(owner, order) is None and count(app) == 0
    assert owner.delete(f"/api/orders/{order['id']}/carrier-label", headers=H).status_code == 200      # already gone: not an error
    assert print_label(owner, order, template).status_code == 404


def test_only_the_page_is_kept_nothing_that_runs_links_or_says_who_made_it(owner, app):
    """An upload is untrusted. What is kept is a new one-page PDF made from its page: no script, link, outline or title comes along."""
    order = new_order(owner)
    hostile = fixtures.with_extras(LABEL)
    assert all(fixtures.carried(hostile).values())                                            # the file has what this test says it has
    assert put_label(owner, order, hostile).status_code == 200
    content = bytes(kept(app, order)["content"])
    assert not any(fixtures.carried(content).values())
    reader = PdfReader(io.BytesIO(content))
    assert len(reader.pages) == 1 and set(reader.trailer["/Root"].keys()) == {"/Type", "/Pages"}
    assert content == labels.carrier_clean(LABEL)                                             # the same as the bare label gives: not even an unreachable object is left of them
    assert [t for _, _, t in texts(content)] == [t for _, _, t in texts(LABEL)]               # and it still says what it said


@pytest.mark.parametrize("degrees,upright_size,where", [
    (90, lambda w, h: (h, w), lambda x, y, w, h: (y, w - x)),            # a quarter clockwise: the top left goes to the top right, and the page stands up
    (180, lambda w, h: (w, h), lambda x, y, w, h: (w - x, h - y)),       # upside down
    (270, lambda w, h: (h, w), lambda x, y, w, h: (h - y, x)),           # three quarters: the top left goes to the bottom left
], ids=["a-quarter", "upside-down", "three-quarters"])
def test_a_page_that_is_stored_turned_is_kept_upright_with_its_content_turned_with_it(owner, app, degrees, upright_size, where):
    """`/Rotate` is only an instruction to the viewer. Dropping it would leave the content lying as it was drawn, so it is turned into the content (and the box):
    every piece of text ends up where a viewer shows it."""
    w, h = fixtures.A6_LANDSCAPE
    flat = {t: (x, y) for x, y, t in texts(LABEL)}
    turned = fixtures.turned(LABEL, degrees)
    assert PdfReader(io.BytesIO(turned)).pages[0].rotation == degrees and size_of(turned) == pytest.approx((w, h))      # the box is as it was: only the instruction is new
    order = new_order(owner)
    assert put_label(owner, order, turned).status_code == 200
    content = bytes(kept(app, order)["content"])
    assert PdfReader(io.BytesIO(content)).pages[0].rotation == 0 and size_of(content) == pytest.approx(upright_size(w, h))
    found = {t: (x, y) for x, y, t in texts(content)}
    assert set(found) == set(flat)
    for text, place in found.items():
        assert place == pytest.approx(where(*flat[text], w, h), abs=0.01), text


@pytest.mark.parametrize("content", [LABEL, fixtures.turned(LABEL, 90), fixtures.turned(LABEL, 270), fixtures.with_extras(LABEL)], ids=["plain", "a-quarter", "three-quarters", "extras"])
def test_what_is_kept_comes_out_the_same_when_it_is_cleaned_again(content):
    """Restoring a backup cleans every label again: the label in the file must come back as it was, not changed a little each time."""
    once = labels.carrier_clean(content)
    assert labels.carrier_clean(once) == once


BAD = [
    ("not-a-pdf", b"Dit is geen PDF.", "geen bruikbaar PDF-bestand"),
    ("damaged", b"%PDF-1.4\n" + b"\x00\x01\x02" * 50, "geen bruikbaar PDF-bestand"),
    ("two-pages", fixtures.label(pages=2), "één pagina"),
    ("protected", fixtures.protected(LABEL), "beveiligd"),
    ("too-big", b"%PDF-1.4\n" + b"0" * (labels.MAX_CARRIER_BYTES + 1), "te groot"),
]


@pytest.mark.parametrize("content,fragment", [pytest.param(c, f, id=i) for i, c, f in BAD])
def test_a_file_that_is_not_a_single_page_label_is_refused_and_the_old_label_stays(owner, app, content, fragment):
    order, empty = new_order(owner), new_order(owner)
    put_label(owner, order, LABEL)
    before = bytes(kept(app, order)["content"])
    res = put_label(owner, order, content)
    assert res.status_code == 400 and fragment in res.get_json()["error"], res.get_json()
    assert bytes(kept(app, order)["content"]) == before                                       # the label that was there is still there
    assert put_label(owner, empty, content).status_code == 400 and carrier(owner, empty) is None and count(app) == 1      # and nothing was made of it


def test_a_request_without_a_file_or_for_an_order_that_is_not_there_keeps_nothing(owner, app):
    order = new_order(owner)
    assert owner.put(f"/api/orders/{order['id']}/carrier-label", data={}, headers=H, content_type="multipart/form-data").status_code == 400
    gone = {"id": str(uuid.uuid4())}
    assert put_label(owner, gone, LABEL).status_code == 404 and owner.delete(f"/api/orders/{gone['id']}/carrier-label", headers=H).status_code == 404
    assert print_label(owner, gone, templates(owner)[0]).status_code == 404 and count(app) == 0


def test_the_name_it_is_shown_by_is_only_a_name():
    assert labels.carrier_filename("C:\\Users\\Anna\\Downloads\\PostNL Label.pdf") == "PostNL Label.pdf"
    assert labels.carrier_filename("../../etc/passwd") == "passwd" and labels.carrier_filename("") == "label.pdf" and labels.carrier_filename(None) == "label.pdf"
    assert labels.carrier_filename("a\x00b\nc.pdf") == "a_b_c.pdf" and len(labels.carrier_filename("x" * 300 + ".pdf")) == 200


# --- printing it ------------------------------------------------------------------------------------------------------

def test_the_label_is_printed_in_the_chosen_place_as_large_as_it_fits(owner):
    template = templates(owner)[0]
    sheet = labels.FORMATS[template["format"]]
    order = new_order(owner)
    put_label(owner, order, LABEL)
    for slot in (1, 2):
        res = print_label(owner, order, template, slot)
        assert res.status_code == 200 and res.mimetype == "application/pdf" and f"Vervoerderslabel-{order['number']}.pdf" in res.headers["Content-Disposition"]
        assert_placed(res.data, LABEL, sheet, slot)
    assert [t for _, _, t in texts(print_label(owner, order, template).data)] == [t for _, _, t in texts(print_label(owner, order, template, 1).data)]      # no place: the first
    assert PdfReader(io.BytesIO(print_label(owner, order, template, 2).data)).metadata.title == f"Label bestelling {order['number']}"


def test_a_label_that_stands_up_is_fitted_to_a_place_that_lies_down_not_stretched(owner, app):
    template = templates(owner)[0]
    order = new_order(owner)
    put_label(owner, order, fixtures.turned(LABEL, 90))
    upright = bytes(kept(app, order)["content"])                                              # what is kept is upright (see above); portrait does not fill a place that lies down
    w, h = size_of(upright)
    by_height = (148.5 * mm - 2 * MARGIN) / h
    assert w < h and by_height < 1 and by_height < (210 * mm - 2 * MARGIN) / w                # the height is what limits it, and it has to shrink to fit
    for slot in (1, 2):
        assert_placed(print_label(owner, order, template, slot).data, upright, labels.FORMATS[template["format"]], slot)


def test_a_page_whose_box_does_not_start_at_the_corner_is_placed_by_its_box(owner):
    """What a viewer shows is what is inside the box, wherever the box lies on the page's own grid: the label comes out where the plain one does."""
    template = templates(owner)[0]
    order = new_order(owner)
    moved = fixtures.moved(LABEL, 30, 50)
    assert [round(float(v)) for v in PdfReader(io.BytesIO(moved)).pages[0].mediabox] == [30, 50, 30 + 420, 50 + 298]         # the box does not start at the corner
    put_label(owner, order, moved)
    for slot in (1, 2):
        assert_placed(print_label(owner, order, template, slot).data, LABEL, labels.FORMATS[template["format"]], slot)       # and it comes out as the label that was not moved


@pytest.mark.parametrize("sheet_id", list(labels.FORMATS))
def test_the_label_fits_every_place_of_every_sheet(sheet_id):
    """A new sheet is one entry in `FORMATS`; the label has to fit its places whatever their size, with no change of the code that places it."""
    sheet, content = labels.FORMATS[sheet_id], labels.carrier_clean(LABEL)
    for slot in range(1, len(sheet.slots) + 1):
        assert_placed(labels.render_carrier({"number": 7}, {}, content, {"format": sheet_id}, slot), content, sheet, slot)


def test_a_choice_that_is_not_on_offer_is_refused(owner):
    template = templates(owner)[0]
    order, spare = new_order(owner), new_order(owner)
    put_label(owner, order, LABEL)
    assert print_label(owner, order, template, 3).status_code == 400 and print_label(owner, order, template, 0).status_code == 400
    assert owner.get(f"/api/orders/{order['id']}/carrier-label?template={template['id']}&slot=x", headers=NL).status_code == 400
    refused = print_label(owner, order, {"id": str(uuid.uuid4())}, 1)
    assert refused.status_code == 404 and "sjabloon" in refused.get_json()["error"]
    assert print_label(owner, order).status_code == 404                                       # no template at all
    nothing = print_label(owner, spare, template, 1)
    assert nothing.status_code == 404 and "nog geen label" in nothing.get_json()["error"]


# --- whose it is ------------------------------------------------------------------------------------------------------

def test_the_label_belongs_to_the_order_it_goes_with_it_and_a_copy_has_none(owner, app):
    order = new_order(owner)
    same_customer = new_order(owner, customer_id=order["customer_id"])
    put_label(owner, order, LABEL)
    assert carrier(owner, same_customer) is None                                              # the customer's other order has none: it is not the customer's
    copy = owner.post(f"/api/orders/{order['id']}/duplicate", headers=H).get_json()
    assert carrier(owner, copy) is None and carrier(owner, order)["filename"] == "PostNL_Label.pdf" and count(app) == 1
    assert owner.delete(f"/api/orders/{copy['id']}", headers=H).status_code == 200 and count(app) == 1
    assert owner.delete(f"/api/orders/{order['id']}", headers=H).status_code == 200
    assert count(app) == 0                                                                    # gone with its order


def test_everybody_who_works_on_orders_can_keep_and_print_a_label_but_a_session_is_needed(owner, app):
    template = templates(owner)[0]
    order = new_order(owner)
    anna = join_with_passkey(app, owner)
    assert put_label(anna, order, LABEL).status_code == 200 and print_label(anna, order, template).status_code == 200
    assert anna.delete(f"/api/orders/{order['id']}/carrier-label", headers=H).status_code == 200
    anonymous = app.test_client()
    assert put_label(anonymous, order, LABEL).status_code == 401 and print_label(anonymous, order, template).status_code == 401
    assert anonymous.delete(f"/api/orders/{order['id']}/carrier-label", headers=H).status_code == 401


# --- the backup -------------------------------------------------------------------------------------------------------

def test_the_label_comes_back_with_its_order_from_a_backup(owner, app):
    template = templates(owner)[0]
    order = new_order(owner)
    put_label(owner, order, fixtures.with_extras(LABEL), "PostNL_Label.pdf")
    before, printed = bytes(kept(app, order)["content"]), texts(print_label(owner, order, template).data)
    doc = backup(owner).get_json()
    [entry] = doc["order_carrier_labels"]
    assert entry["order_id"] == order["id"] and entry["filename"] == "PostNL_Label.pdf" and base64.b64decode(entry["content_b64"]) == before
    assert owner.delete(f"/api/orders/{order['id']}", headers=H).status_code == 200 and count(app) == 0
    assert owner.post("/api/backup/restore", json=doc, headers=H).status_code == 200
    assert carrier(owner, order)["filename"] == "PostNL_Label.pdf" and bytes(kept(app, order)["content"]) == before
    assert texts(print_label(owner, order, template).data) == printed


def b64(content: bytes) -> str:
    return base64.b64encode(content).decode("ascii")


@pytest.mark.parametrize("change,fragment", [
    (lambda d: d["order_carrier_labels"][0].update(content_b64="!!geen base64!!"), "geen bruikbaar PDF-bestand"),
    (lambda d: d["order_carrier_labels"][0].update(content_b64=b64(b"geen pdf")), "geen bruikbaar PDF-bestand"),
    (lambda d: d["order_carrier_labels"][0].update(content_b64=b64(fixtures.label(pages=2))), "één pagina"),
    (lambda d: d["order_carrier_labels"][0].update(content_b64=b64(fixtures.protected(LABEL))), "beveiligd"),
    (lambda d: d["order_carrier_labels"][0].update(order_id="geen-uuid"), "id"),
    (lambda d: d.update(order_carrier_labels="geen lijst"), "regel 1"),
], ids=["no-base64", "no-pdf", "two-pages", "protected", "no-uuid", "no-list"])
def test_a_backup_with_a_label_a_screen_would_refuse_is_refused_whole(owner, app, change, fragment):
    """The file's labels go through the rule of the upload, so a file written by hand cannot bring in what the order's own screen would refuse."""
    order = new_order(owner)
    put_label(owner, order, LABEL)
    before, doc = bytes(kept(app, order)["content"]), backup(owner).get_json()
    change(doc)
    res = owner.post("/api/backup/restore", json=doc, headers=NL)
    assert res.status_code == 400 and "Labels van de vervoerder" in res.get_json()["error"] and fragment in res.get_json()["error"], res.get_json()
    assert bytes(kept(app, order)["content"]) == before                                       # all or nothing


def test_a_label_of_an_order_that_is_not_in_the_file_is_let_go_and_an_older_file_has_none(owner, app):
    order = new_order(owner)
    put_label(owner, order, LABEL)
    doc = backup(owner).get_json()
    doc["order_carrier_labels"].append({**doc["order_carrier_labels"][0], "order_id": str(uuid.uuid4())})      # nobody's: the file has no such order
    doc["order_carrier_labels"].append(doc["order_carrier_labels"][0])                                         # twice for the same order: one is kept
    assert owner.post("/api/backup/restore", json=doc, headers=H).status_code == 200 and count(app) == 1 and carrier(owner, order)
    old = backup(owner).get_json()
    del old["order_carrier_labels"]
    old["format_version"] = 10                                                                # a file from before there were labels
    assert owner.post("/api/backup/restore", json=old, headers=H).status_code == 200 and count(app) == 0 and carrier(owner, order) is None


# --- in a batch of labels --------------------------------------------------------------------------------------

def test_in_a_batch_an_order_with_a_carrier_label_gets_that_label_and_the_others_get_the_template(owner):
    (template,) = templates(owner)
    anna, bram, cees = three(owner)
    assert put_label(owner, bram, LABEL).status_code == 200
    pdf = several(owner, [anna, bram, cees], template).data
    assert len(PdfReader(io.BytesIO(pdf)).pages) == 2
    everything = " ".join(t for page in (0, 1) for _, _, t in texts(pdf, page))
    assert "Anna Aalst" in written(pdf, 0, upper=True) and "Cees Culemborg" in written(pdf, 1, upper=True)           # the others: the template's label
    assert fixtures.RECIPIENT[0] in written(pdf, 0, upper=False)                                                      # Bram's place holds the carrier's label
    assert "Bram" not in everything and "Bramweg" not in everything                                                   # and nothing of the label made from his order
    # it is laid exactly as when that label is printed alone in that place
    single = print_label(owner, bram, template, slot=2).data
    lower = [(round(x, 1), round(y, 1), t) for x, y, t in texts(pdf, 0) if y < labels.FORMATS["a4_2xa5"].page_mm[1] * mm / 2]
    assert lower and sorted(lower) == sorted((round(x, 1), round(y, 1), t) for x, y, t in texts(single))


def test_a_batch_of_orders_that_all_have_a_carrier_label_holds_only_those_labels(owner):
    (template,) = templates(owner)
    anna, bram, cees = three(owner)
    for number, order in enumerate((anna, bram, cees)):
        assert put_label(owner, order, fixtures.label(code=f"3STEST00000000{number}")).status_code == 200
    pdf = several(owner, [anna, bram, cees], template, slot=2).data
    reader = PdfReader(io.BytesIO(pdf))
    assert len(reader.pages) == 2                                                                                      # place 2 of sheet 1, then sheet 2
    assert [t for page in (0, 1) for _, _, t in texts(pdf, page)].count(fixtures.RECIPIENT[0]) == 3
    assert written(pdf, 0, upper=True) == "" and fixtures.RECIPIENT[0] in written(pdf, 0, upper=False)
    assert "Aalst" not in " ".join(t for page in (0, 1) for _, _, t in texts(pdf, page))                              # none of their own labels
    assert reader.metadata.title == "Labels van 3 bestellingen"                                                        # the title of the batch stays


def test_without_its_carrier_label_the_order_gets_its_own_label_again_and_the_batch_changes_nothing(owner, app):
    (template,) = templates(owner)
    anna, bram, _ = three(owner)
    put_label(owner, bram, LABEL)
    before = kept(app, bram)["content"]
    assert "Bram" not in " ".join(t for _, _, t in texts(several(owner, [anna, bram], template).data))
    assert several(owner, [anna, bram], template, path=PREVIEW).status_code == 200
    assert bytes(kept(app, bram)["content"]) == bytes(before) and count(app) == 1                                     # a batch only reads it
    assert owner.delete(f"/api/orders/{bram['id']}/carrier-label", headers=NL).status_code == 200
    assert "Bram Breda" in " ".join(t for _, _, t in texts(several(owner, [anna, bram], template).data))


def test_the_preview_says_which_orders_get_their_carrier_label_and_shows_it(owner):
    (template,) = templates(owner)
    anna, bram, cees = three(owner)
    put_label(owner, bram, LABEL)
    res = several(owner, [anna, bram, cees], template, path=PREVIEW)
    first, second = pictures(res)
    assert [(p["sheet"], p["slot"], p["kind"]) for p in res.get_json()["places"]] == [(1, 1, "own"), (1, 2, "carrier"), (2, 1, "own")]
    assert dark(first, upper=True) > 500 and dark(first, upper=False) > 500                                           # the carrier's label (barcode and all) is in the picture
    assert dark(second, upper=False) == 0


@pytest.mark.parametrize("path", [LABELS, PREVIEW])
def test_a_carrier_label_that_cannot_be_read_stops_the_batch_instead_of_leaving_a_gap(owner, app, path):
    (template,) = templates(owner)
    anna, bram, _ = three(owner)
    put_label(owner, bram, LABEL)
    with app.extensions["pool"].connection() as conn:
        conn.execute("UPDATE order_carrier_labels SET content = %s WHERE order_id = %s", (b"%PDF-1.4 not really a pdf", bram["id"]))
    res = several(owner, [anna, bram], template, path=path)
    assert res.status_code == 422 and res.get_json()["error"] == "This is not a usable PDF file."

