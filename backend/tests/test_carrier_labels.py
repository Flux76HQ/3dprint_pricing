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
from tests.test_labels import templates, texts
from tests.test_orders import new_order
from tests.test_users import join_with_passkey

LABEL = fixtures.label()
ON_A4 = fixtures.on_a4()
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
    origin_x, origin_y = shown(source_pdf)[:2]                                           # the source's coordinates are counted from the corner of the page, its box may start elsewhere
    scale = min((box_w - 2 * MARGIN) / w, (box_h - 2 * MARGIN) / h)
    left, bottom = box_x + (box_w - w * scale) / 2, box_y + (box_h - h * scale) / 2
    assert left >= box_x + MARGIN - 0.01 and bottom >= box_y + MARGIN - 0.01                         # inside the place, with the margin
    assert left + w * scale <= box_x + box_w - MARGIN + 0.01 and bottom + h * scale <= box_y + box_h - MARGIN + 0.01
    source, found = {t: (x, y) for x, y, t in texts(source_pdf)}, {t: (x, y) for x, y, t in texts(sheet_pdf)}
    assert source and set(found) == set(source)                                               # all of it is there, and nothing else
    for text, (x, y) in found.items():
        assert x == pytest.approx(left + (source[text][0] - origin_x) * scale, abs=0.5) and y == pytest.approx(bottom + (source[text][1] - origin_y) * scale, abs=0.5), text


def shown(pdf: bytes) -> tuple:
    """(left, bottom, right, top) of the box a viewer shows of the first page, in points."""
    box = PdfReader(io.BytesIO(pdf)).pages[0].mediabox
    return tuple(float(v) for v in (box.left, box.bottom, box.right, box.top))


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


@pytest.mark.parametrize("content", [LABEL, fixtures.turned(LABEL, 90), fixtures.turned(LABEL, 270), fixtures.with_extras(LABEL), ON_A4, fixtures.turned(ON_A4, 90), fixtures.moved(ON_A4, 30, 50)],
                         ids=["plain", "a-quarter", "three-quarters", "extras", "on-a4", "on-a4-a-quarter", "on-a4-moved"])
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


# --- the label that comes on an A4 page --------------------------------------------------------------------------

def test_a_label_on_an_a4_page_is_cut_out_of_it_with_all_it_says(owner, app):
    """The PostNL label printed from Marktplaats is an A4 page with the 10 x 15 cm label in the upper part. What is kept is that label: its frame with a little
    round it, and every piece of text still on it, where it was."""
    order = new_order(owner)
    assert size_of(ON_A4) == pytest.approx(fixtures.A4_PORTRAIT)
    assert put_label(owner, order, ON_A4).status_code == 200
    content = bytes(kept(app, order)["content"])
    x, y, width, height = fixtures.FRAME
    left, bottom, right, top = shown(content)
    assert (left, bottom, right, top) == pytest.approx((x - 2, y - 2, x + width + 2, y + height + 2), abs=0.5)       # the frame, and the width of its line
    assert PdfReader(io.BytesIO(content)).pages[0].cropbox == PdfReader(io.BytesIO(content)).pages[0].mediabox          # what merging clips to
    assert [t for _, _, t in texts(content)] == [t for _, _, t in texts(ON_A4)] and fixtures.CODE in [t for _, _, t in texts(content)]
    assert {t: (x, y) for x, y, t in texts(content)} == {t: (x, y) for x, y, t in texts(ON_A4)}                         # nothing moved: only the box is smaller


def test_a_label_on_an_a4_page_is_printed_as_large_as_the_label_itself_fits(owner, app):
    """Placed as a whole page it would come out at under half of what the label can be: the page, not the label, would have to fit the place."""
    template = templates(owner)[0]
    sheet = labels.FORMATS[template["format"]]
    order = new_order(owner)
    put_label(owner, order, ON_A4)
    content = bytes(kept(app, order)["content"])
    x, y, width, height = fixtures.FRAME
    place_w, place_h = sheet.slots[0][2] * mm, sheet.slots[0][3] * mm
    as_a_page = min((place_w - 2 * MARGIN) / fixtures.A4_PORTRAIT[0], (place_h - 2 * MARGIN) / fixtures.A4_PORTRAIT[1])
    left, bottom, right, top = shown(content)
    as_the_label = min((place_w - 2 * MARGIN) / (right - left), (place_h - 2 * MARGIN) / (top - bottom))
    assert as_the_label > 2.5 * as_a_page                                                       # 1.3 against 0.47
    for slot in (1, 2):
        assert_placed(print_label(owner, order, template, slot).data, content, sheet, slot)


def test_a_label_that_is_a_page_of_its_own_is_not_cut(owner, app):
    """What fills its page is left as it is (the label before this one is an A6 page that is the label): only a page with a lot of white round the drawing is cut."""
    order = new_order(owner)
    put_label(owner, order, LABEL)
    assert shown(bytes(kept(app, order)["content"])) == pytest.approx((0, 0, *fixtures.A6_LANDSCAPE), abs=0.01)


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
