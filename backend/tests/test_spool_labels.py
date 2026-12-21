"""Labels of spools drawn from Spoolman's label designs: what a design may hold, the placeholders, the PDF, the IPP job and the routes."""
import dataclasses
import io
import json
import struct

import pytest
import requests
from pypdf import PdfReader

from app import config as config_module
from app import ipp, label_designs
from tests.test_auth_api import H
from tests.test_domain_api import owner                      # noqa: F401  (fixture)
from tests.test_users import join_with_passkey

URL = "http://spoolman.test:7912"
PRINTER = "http://printer.test:8631/printers/DYMO"

QR = {"id": "qr", "type": "qr", "x": 2, "y": 2, "size": 21, "ec": "H", "encoding": "scheme", "logo": True}


def text(template, **kw):
    return {"id": "t", "type": "text", "x": 25, "y": 5.4, "w": 23, "fontSize": 3.2, "bold": True, "align": "left", "color": "#000000", "wrap": True,
            "template": template, **kw}


SPOOL_DESIGN = {"id": "d-spool", "name": " Color printer", "kind": "spool", "label": {"w": 55, "h": 25}, "layout": {"mode": "label"},
                "elements": [QR, text("{{vendor.name}}", wrap=False), text("{filament.name}"), text("{{filament.material} · }#{spool.id}", wrap=False),
                             {"id": "s", "type": "swatch", "x": 25, "y": 19, "w": 23, "h": 4, "radius": 1.2}]}
FILAMENT_DESIGN = {"id": "d-fil", "name": "Dymo Labelwriter", "kind": "filament", "label": {"w": 55, "h": 25},
                   "elements": [QR, text("{filament.name}"), text("ID: {filament.extra.bambulab_id}")]}


def spool(number, filament_id=7, name="Zwart", **extra):
    return {"id": number, "remaining_weight": 812.5, "initial_weight": 1000, "price": 19.5, "location": "Plank 1", "registered": "2026-01-02T10:00:00Z",
            "filament": {"id": filament_id, "name": name, "material": "PLA", "color_hex": "1A1A1A", "vendor": {"name": "Bambu Lab"},
                         "extra": {"bambulab_id": "\"10101\""}, **extra}}


# --- the designs ---------------------------------------------------------------------------------------------------

def test_a_design_keeps_what_it_understands_and_counts_what_it_leaves_out():
    raw = {**SPOOL_DESIGN, "elements": [*SPOOL_DESIGN["elements"], {"type": "triangle", "x": 1, "y": 1}, {"type": "qr", "x": "a", "y": 1, "size": 5},
                                        {"type": "text", "x": 1, "y": 1, "w": 10, "fontSize": 3, "template": "x\x00y", "color": "javascript:1", "align": "up"}]}
    design, left_out = label_designs.normalise_design(raw)
    assert left_out == 2 and design["name"] == "Color printer" and len(design["elements"]) == 6
    odd = design["elements"][-1]
    assert odd["color"] == "#000000" and odd["align"] == "left" and "\x00" not in odd["template"]


@pytest.mark.parametrize("raw", [None, [], {"id": 1}, {"id": "a", "name": "", "label": {"w": 55, "h": 25}}, {"id": "a", "name": "x", "label": {"w": 0, "h": 25}}, {"id": "a", "name": "x", "label": {"w": 9999, "h": 25}},
                                 {"id": "a", "name": "x", "label": {"w": "55", "h": 25}}, {"id": "a" * 65, "name": "x", "label": {"w": 55, "h": 25}}])
def test_something_that_cannot_be_a_label_is_not_a_design(raw):
    assert label_designs.normalise_design(raw) is None


def test_numbers_are_clamped_and_a_custom_qr_needs_its_id():
    design, _ = label_designs.normalise_design({"id": "a", "name": "x", "label": {"w": 300, "h": 25}, "elements": [
        {"type": "text", "x": 99999, "y": -99999, "w": 10, "fontSize": 9999, "template": "x"},
        {"type": "qr", "x": 0, "y": 0, "size": 10, "encoding": "custom", "urlTemplate": "https://x.example/"}]})
    assert design["label"]["w"] == 300 and design["elements"][0]["x"] == 500 and design["elements"][0]["fontSize"] == 50 and len(design["elements"]) == 1


# --- the placeholders ----------------------------------------------------------------------------------------------

BINDING = {"spool": spool(42), "filament": spool(42)["filament"], "vendor": {"name": "Bambu Lab"}}


@pytest.mark.parametrize("template,expected", [
    ("{filament.name}", "Zwart"), ("{{vendor.name}}", "Bambu Lab"), ("{{filament.material} · }#{spool.id}", "PLA · #42"),
    ("{spool.remaining} g of {spool.initial} g", "812.5 g of 1000 g"), ("{spool.used}", "187.5"), ("{spool.price}", "19.5"),
    ("{spool.registered}", "2026-01-02"), ("{filament.extra.bambulab_id}", "10101"), ("{filament.extra.nope}", "?"),
    ("{filament.articleNumber}", "?"), ("[{{filament.articleNumber} - }]", "[]"), ("**{filament.name}**\n{filament.material}", "Zwart\nPLA"),
    ("{filament.nope}", "?"), ("{filament.color}", "#1a1a1a"),
])
def test_placeholders_are_filled_the_way_spoolman_does(template, expected):
    assert label_designs.resolve_template(template, BINDING) == expected


def test_a_filament_label_has_no_spool_fields():
    assert label_designs.resolve_template("{spool.id}/{{spool.location} @}/{filament.id}", {**BINDING, "spool": None}) == "?//7"


def test_the_qr_code_says_what_spoolmans_scanner_reads():
    scheme = {"encoding": "scheme"}
    assert label_designs.qr_content(scheme, "spool", 42, "") == "WEB+SPOOLMAN:S-42"
    assert label_designs.qr_content(scheme, "filament", 7, "") == "WEB+SPOOLMAN:F-7"
    assert label_designs.qr_content({"encoding": "url"}, "spool", 42, "https://s.example/") == "https://s.example/spool/show/42"
    assert label_designs.qr_content({"encoding": "custom", "urlTemplate": "https://x/{id}"}, "spool", 42, "") == "https://x/42"


# --- the PDF -------------------------------------------------------------------------------------------------------

def design_of(raw):
    return label_designs.normalise_design(raw)[0]


def pages(pdf):
    return [(float(p.mediabox.width) / 72 * 25.4, float(p.mediabox.height) / 72 * 25.4) for p in PdfReader(io.BytesIO(pdf)).pages]


def test_one_page_per_label_the_size_of_the_design():
    pdf = label_designs.render(design_of(SPOOL_DESIGN), [(BINDING, 42), (BINDING, 43)])
    assert [tuple(round(side, 1) for side in page) for page in pages(pdf)] == [(55.0, 25.0), (55.0, 25.0)]
    assert "Zwart" in PdfReader(io.BytesIO(pdf)).pages[0].extract_text()


def test_a_label_is_turned_onto_the_page_of_the_printer_and_the_other_way_up_on_request():
    design = design_of(SPOOL_DESIGN)
    for rotation in (90, 270):
        pdf = label_designs.render(design, [(BINDING, 42)], page_mm=(25, 54), rotation=rotation)
        assert [tuple(round(side, 1) for side in page) for page in pages(pdf)] == [(25.0, 54.0)]
        assert "Zwart" in PdfReader(io.BytesIO(pdf)).pages[0].extract_text()
    assert label_designs.render(design, [(BINDING, 42)], page_mm=(25, 54), rotation=90) != label_designs.render(design, [(BINDING, 42)], page_mm=(25, 54), rotation=270)


def test_the_label_is_made_smaller_when_it_does_not_fit_the_page():
    placing = label_designs.Page((55, 25), (25, 50))
    assert placing.turn and placing.scale == pytest.approx(50 / 55) and placing.shown[1] <= 50 + 1e-9 and placing.shown[0] <= 25 + 1e-9
    assert label_designs.Page((55, 25), None).scale == 1 and not label_designs.Page((55, 25), (80, 30)).turn


# --- IPP ----------------------------------------------------------------------------------------------------------

def test_the_print_job_is_an_ipp_request_with_the_pdf_after_the_attributes():
    body = ipp.request_body("ipp://printer.test:8631/printers/DYMO", b"%PDF-1.4 x", "Labels", copies=2)
    assert body[:2] == b"\x01\x01" and struct.unpack(">H", body[2:4])[0] == 2 and body[8] == 1
    head, _, document = body.partition(b"\x03")
    assert document == b"%PDF-1.4 x" and b"application/pdf" in head and b"ipp://printer.test:8631/printers/DYMO" in head
    assert b"copies" in head and b"copies" not in ipp.request_body("ipp://x/p", b"", "L")


def test_the_address_of_the_queue_becomes_an_ipp_uri():
    assert ipp.printer_uri(PRINTER) == "ipp://printer.test:8631/printers/DYMO"


class Answer:
    def __init__(self, status=200, body=b"\x01\x01\x00\x00\x00\x00\x00\x01\x03"):
        self.status_code, self.content = status, body


@pytest.mark.parametrize("answer,reason", [(Answer(500), "http"), (Answer(body=b"\x01\x01\x04\x00\x00\x00\x00\x01\x03"), "refused"), (Answer(body=b"<html>"), "bad_reply")])
def test_a_printer_that_does_not_take_the_job_is_reported(monkeypatch, answer, reason):
    monkeypatch.setattr(ipp.requests, "post", lambda *a, **k: answer)
    with pytest.raises(ipp.PrinterError) as error:
        ipp.print_pdf(PRINTER, b"%PDF", "x")
    assert error.value.reason == reason


def test_a_printer_that_is_off_is_reported_and_one_that_answers_is_fine(monkeypatch):
    def down(*a, **k):
        raise requests.ConnectionError("no")
    monkeypatch.setattr(ipp.requests, "post", down)
    with pytest.raises(ipp.PrinterError) as error:
        ipp.print_pdf(PRINTER, b"%PDF", "x")
    assert error.value.reason == "unreachable"
    sent = []
    monkeypatch.setattr(ipp.requests, "post", lambda url, **k: sent.append((url, k)) or Answer())
    ipp.print_pdf(PRINTER, b"%PDF", "x")
    assert sent[0][0] == PRINTER and sent[0][1]["allow_redirects"] is False and sent[0][1]["timeout"]


@pytest.mark.parametrize("name,value", [("LABEL_PAGE_MM", "25x54"), ("LABEL_PAGE_MM", ""), ("LABEL_ROTATION", "270"), ("LABEL_ROTATION", ""),
                                        ("LABEL_PRINTER_URL", PRINTER), ("LABEL_PRINTER_URL", "")])
def test_the_settings_are_read_from_the_environment(monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    read = {"LABEL_PAGE_MM": config_module._label_page_mm, "LABEL_ROTATION": config_module._label_rotation, "LABEL_PRINTER_URL": config_module._label_printer_url}[name]()
    assert read == {("LABEL_PAGE_MM", "25x54"): (25.0, 54.0), ("LABEL_PAGE_MM", ""): (), ("LABEL_ROTATION", "270"): 270, ("LABEL_ROTATION", ""): 90,
                    ("LABEL_PRINTER_URL", PRINTER): PRINTER, ("LABEL_PRINTER_URL", ""): ""}[(name, value)]


@pytest.mark.parametrize("name,value", [("LABEL_PAGE_MM", "25"), ("LABEL_PAGE_MM", "0x54"), ("LABEL_PAGE_MM", "25x999"), ("LABEL_ROTATION", "180"),
                                        ("LABEL_PRINTER_URL", "printer:631"), ("LABEL_PRINTER_URL", "ipp://printer/p")])
def test_a_setting_that_makes_no_sense_is_refused(monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    check = {"LABEL_PAGE_MM": config_module._label_page_mm, "LABEL_ROTATION": config_module._label_rotation, "LABEL_PRINTER_URL": config_module._label_printer_url}[name]
    with pytest.raises(config_module.ConfigError):
        check()


# --- the routes ---------------------------------------------------------------------------------------------------

class Reply:
    def __init__(self, status=200, body=b"{}"):
        self.status_code, self.body = status, body

    def iter_content(self, size):
        yield self.body

    def close(self):
        pass


class Spoolman:
    """A Spoolman that holds designs and spools. A test never reaches a real one."""

    def __init__(self):
        self.designs, self.spools, self.asked, self.down = [SPOOL_DESIGN, FILAMENT_DESIGN], {n: spool(n, filament_id=7 if n < 50 else 8) for n in (1, 2, 3, 60)}, [], False

    def request(self, method, url, params=None, json=None, **kwargs):
        if self.down:
            raise requests.ConnectionError("down")
        path = url[len(URL + "/api/v1"):]
        self.asked.append((method, path))
        assert method == "GET" and kwargs["allow_redirects"] is False
        if path == "/setting/label_designs":
            return Reply(body=json_module.dumps({"value": json_module.dumps(self.designs), "is_set": True, "type": "array"}).encode())
        if path == "/setting/base_url":
            return Reply(body=json_module.dumps({"value": json_module.dumps("https://spoolman.example"), "is_set": True}).encode())
        if path.startswith("/spool/"):
            found = self.spools.get(int(path.split("/")[2]))
            return Reply(body=json_module.dumps(found).encode()) if found else Reply(404)
        raise AssertionError(path)


json_module = json


@pytest.fixture
def server(app, monkeypatch):
    fake = Spoolman()
    monkeypatch.setattr(requests, "request", fake.request)
    app.config["APP_CONFIG"] = dataclasses.replace(app.config["APP_CONFIG"], spoolman_url=URL, label_printer_url=PRINTER, label_page_mm=(25.0, 54.0))
    return fake


def media_answer(width=None, height=None, name=None):
    """What a CUPS queue answers to the question which label it has selected: the size of `media-col-default` in 1/100 mm, and/or the name of `media-default`."""
    def attribute(tag, label, value):
        value = value if isinstance(value, bytes) else value.encode()
        return struct.pack(">BH", tag, len(label)) + label.encode() + struct.pack(">H", len(value)) + value
    body = b"\x01\x01\x00\x00" + struct.pack(">i", 1) + b"\x04"
    if width:
        body += (attribute(ipp.BEG_COLLECTION, "media-col-default", b"") + attribute(ipp.MEMBER_NAME, "", "media-size") + attribute(ipp.BEG_COLLECTION, "", b"")
                 + attribute(ipp.MEMBER_NAME, "", "x-dimension") + attribute(ipp.INTEGER, "", struct.pack(">i", round(width * 100)))
                 + attribute(ipp.MEMBER_NAME, "", "y-dimension") + attribute(ipp.INTEGER, "", struct.pack(">i", round(height * 100)))
                 + attribute(ipp.END_COLLECTION, "", b"") + attribute(ipp.END_COLLECTION, "", b""))
    if name:
        body += attribute(ipp.KEYWORD, "media-default", name)
    return Answer(body=body + b"\x03")


class Jobs(list):
    """The print jobs a queue was sent; `selected` is what the queue answers when asked which label it has selected (the one the labels are made for, by default)."""
    selected = staticmethod(lambda: media_answer(25, 54))


@pytest.fixture
def jobs(monkeypatch):
    sent = Jobs()

    def post(url, data, **k):
        if data[2:4] == struct.pack(">H", ipp.GET_PRINTER_ATTRIBUTES):
            return sent.selected()
        sent.append((url, data))
        return Answer()
    monkeypatch.setattr(ipp.requests, "post", post)
    return sent


def imported(owner):
    res = owner.post("/api/spool-labels/designs/import", json={}, headers=H)
    assert res.status_code == 200, res.get_json()
    return res.get_json()


def pdf_of(res):
    assert res.status_code == 200, res.get_json()
    return PdfReader(io.BytesIO(res.data))


def test_without_spoolman_nothing_can_be_imported_or_made(owner):
    assert owner.post("/api/spool-labels/designs/import", json={}, headers=H).status_code == 400
    assert owner.post("/api/spool-labels/make", json={"design": "x", "spools": [1]}, headers=H).status_code == 400
    assert owner.get("/api/spool-labels/options").get_json()["spoolman"] is False


def test_importing_keeps_the_designs_and_says_what_was_left_out(owner, server):
    server.designs = [SPOOL_DESIGN, {**FILAMENT_DESIGN, "elements": [*FILAMENT_DESIGN["elements"], {"type": "hologram", "x": 0, "y": 0}]}, {"id": "bad"}]
    answer = imported(owner)
    assert (answer["imported"], answer["skipped"], answer["left_out"]) == (2, 1, 1)
    options = owner.get("/api/spool-labels/options").get_json()
    assert [d["name"] for d in options["designs"]] == ["Color printer", "Dymo Labelwriter"]
    assert options["can_print"] is True and options["page_mm"] == [25.0, 54.0] and options["max_batch"] == 100
    server.designs = [{**SPOOL_DESIGN, "name": "Renamed"}]                                   # again: the same id is replaced, nothing is removed
    assert [d["name"] for d in imported(owner)["designs"]] == ["Renamed", "Dymo Labelwriter"]


def test_nothing_usable_in_spoolman_changes_nothing(owner, server):
    imported(owner)
    server.designs = [{"id": "bad"}]
    assert owner.post("/api/spool-labels/designs/import", json={}, headers=H).status_code == 404
    assert len(owner.get("/api/spool-labels/options").get_json()["designs"]) == 2


def test_only_an_administrator_imports_but_everybody_prints(app, owner, server, jobs):
    imported(owner)
    member = join_with_passkey(app, owner)
    assert member.post("/api/spool-labels/designs/import", json={}, headers=H).status_code == 403
    assert member.get("/api/spool-labels/options").get_json()["can_import"] is False and owner.get("/api/spool-labels/options").get_json()["can_import"] is True
    assert member.post("/api/spool-labels/print", json={"design": "d-spool", "spools": [1]}, headers=H).status_code == 200


def test_labels_come_as_a_pdf_one_page_per_spool_in_the_size_of_the_printer(owner, server):
    imported(owner)
    res = owner.post("/api/spool-labels/make", json={"design": "d-spool", "spools": [3, 1, 1, 2], "copies": 2}, headers=H)
    pdf = pdf_of(res)
    assert res.headers["X-Label-Count"] == "6" and len(pdf.pages) == 6
    assert [round(float(pdf.pages[0].mediabox.width) / 72 * 25.4), round(float(pdf.pages[0].mediabox.height) / 72 * 25.4)] == [25, 54]
    assert [p for m, p in server.asked if p.startswith("/spool/")] == ["/spool/3", "/spool/1", "/spool/2"]


def test_a_filament_design_makes_one_label_per_filament(owner, server):
    imported(owner)
    res = owner.post("/api/spool-labels/make", json={"design": "d-fil", "spools": [1, 2, 3, 60]}, headers=H)
    assert res.headers["X-Label-Count"] == "2" and "10101" in pdf_of(res).pages[0].extract_text()


def test_printing_sends_one_ipp_job_to_the_printer(owner, server, jobs):
    imported(owner)
    res = owner.post("/api/spool-labels/print", json={"design": "d-spool", "spools": [1, 2]}, headers=H)
    assert res.status_code == 200 and res.get_json() == {"count": 2}
    assert len(jobs) == 1 and jobs[0][0] == PRINTER and b"%PDF" in jobs[0][1] and b"ipp://printer.test:8631/printers/DYMO" in jobs[0][1]


def test_nothing_is_printed_while_another_label_is_selected_in_the_print_server(owner, server, jobs):
    imported(owner)
    jobs.selected = lambda: media_answer(57, 32)
    res = owner.post("/api/spool-labels/print", json={"design": "d-spool", "spools": [1]}, headers={**H, "X-Lang": "en"})
    assert res.status_code == 409 and jobs == []
    assert "57 × 32" in res.get_json()["error"] and "25 × 54" in res.get_json()["error"]
    assert owner.post("/api/spool-labels/make", json={"design": "d-spool", "spools": [1]}, headers=H).status_code == 200          # the PDF is not held back


def test_the_selected_label_may_lie_the_other_way_up_and_be_named_instead_of_measured(owner, server, jobs):
    imported(owner)
    for selected in (media_answer(54, 25), media_answer(name="om_dymo-25x54_25x54mm"), media_answer(25.4, 54.4)):
        jobs.selected = lambda selected=selected: selected
        assert owner.post("/api/spool-labels/print", json={"design": "d-spool", "spools": [1]}, headers=H).status_code == 200
    assert len(jobs) == 3


def test_a_queue_that_does_not_say_which_label_it_has_is_not_stopped(owner, server, jobs):
    imported(owner)
    jobs.selected = lambda: media_answer()
    assert owner.post("/api/spool-labels/print", json={"design": "d-spool", "spools": [1]}, headers=H).status_code == 200 and len(jobs) == 1


def test_without_a_page_size_set_the_size_of_the_design_is_the_label_that_must_be_selected(app, owner, server, jobs):
    imported(owner)
    app.config["APP_CONFIG"] = dataclasses.replace(app.config["APP_CONFIG"], label_page_mm=())
    design = next(d for d in owner.get("/api/spool-labels/options").get_json()["designs"] if d["id"] == "d-spool")
    jobs.selected = lambda: media_answer(design["w"] + 10, design["h"])
    assert owner.post("/api/spool-labels/print", json={"design": "d-spool", "spools": [1]}, headers=H).status_code == 409 and jobs == []
    jobs.selected = lambda: media_answer(design["w"], design["h"])
    assert owner.post("/api/spool-labels/print", json={"design": "d-spool", "spools": [1]}, headers=H).status_code == 200


def test_a_printer_that_refuses_is_a_502_and_no_printer_is_a_400(app, owner, server, monkeypatch):
    imported(owner)
    monkeypatch.setattr(ipp.requests, "post", lambda *a, **k: Answer(body=b"\x01\x01\x04\x00\x00\x00\x00\x01\x03"))
    res = owner.post("/api/spool-labels/print", json={"design": "d-spool", "spools": [1]}, headers={**H, "X-Lang": "en"})
    assert res.status_code == 502 and "refused" in res.get_json()["error"]
    app.config["APP_CONFIG"] = dataclasses.replace(app.config["APP_CONFIG"], label_printer_url="")
    assert owner.post("/api/spool-labels/print", json={"design": "d-spool", "spools": [1]}, headers=H).status_code == 400
    assert owner.post("/api/spool-labels/make", json={"design": "d-spool", "spools": [1]}, headers=H).status_code == 200          # the PDF still works


@pytest.mark.parametrize("body,status", [({"design": "nope", "spools": [1]}, 404), ({"design": "d-spool", "spools": []}, 400), ({"design": "d-spool", "spools": ["1"]}, 400),
                                         ({"design": "d-spool", "spools": [True]}, 400), ({"design": "d-spool", "spools": [0]}, 400),
                                         ({"design": "d-spool", "spools": [1], "copies": 0}, 400), ({"design": "d-spool", "spools": [1], "copies": 11}, 400),
                                         ({"design": "d-spool", "spools": list(range(1, 12)), "copies": 10}, 400), ({"design": "d-spool", "spools": [99]}, 404)])
def test_a_request_that_makes_no_sense_is_refused_before_anything_is_printed(owner, server, jobs, body, status):
    imported(owner)
    assert owner.post("/api/spool-labels/print", json=body, headers=H).status_code == status
    assert jobs == []


def test_a_spoolman_that_is_down_is_a_502_and_prints_nothing(owner, server, jobs):
    imported(owner)
    server.down = True
    assert owner.post("/api/spool-labels/print", json={"design": "d-spool", "spools": [1]}, headers=H).status_code == 502
    assert jobs == []


def test_the_designs_are_in_the_preferences_and_checked_when_restored(owner, server):
    imported(owner)
    assert len(owner.get("/api/preferences").get_json()["spool_label_designs"]) == 2
    assert owner.put("/api/preferences", json={"spool_label_designs": "x"}, headers=H).status_code == 400
    res = owner.put("/api/preferences", json={"spool_label_designs": [SPOOL_DESIGN, {"id": "bad"}]}, headers=H)
    assert res.status_code == 200 and [d["id"] for d in res.get_json()["spool_label_designs"]] == ["d-spool"]


# --- the address of the printer, typed in the app ---------------------------------------------------------------------

@pytest.fixture
def typed(app, monkeypatch):
    """No printer in .env: the address, if any, is the one typed in the app."""
    app.config["APP_CONFIG"] = dataclasses.replace(app.config["APP_CONFIG"], label_printer_url="")


def test_the_get_printer_attributes_request_asks_only_whether_the_queue_is_there():
    body = ipp.attributes_body("ipp://printer.test:8631/printers/DYMO")
    assert body[:2] == b"\x01\x01" and struct.unpack(">H", body[2:4])[0] == 0x000B and body.endswith(b"\x03") and b"printer-state" in body and b"%PDF" not in body


def test_an_administrator_types_the_address_and_printing_follows_it(owner, typed, monkeypatch):
    assert owner.get("/api/spool-labels/printer").get_json()["configured"] is False
    assert owner.get("/api/spool-labels/options").get_json()["can_print"] is False
    res = owner.put("/api/spool-labels/printer", json={"url": PRINTER + "/"}, headers=H)
    assert res.status_code == 200 and res.get_json() == {"configured": True, "host": "printer.test:8631", "url": PRINTER, "from_env": False, "can_edit": True}
    assert owner.get("/api/spool-labels/options").get_json()["can_print"] is True
    assert owner.put("/api/spool-labels/printer", json={"url": ""}, headers=H).get_json()["configured"] is False


@pytest.mark.parametrize("value", ["printer:631", "ipp://printer/p", "http://user:pw@printer/p", "http://printer/p?x=1", 5])
def test_an_address_that_makes_no_sense_is_refused(owner, typed, value):
    assert owner.put("/api/spool-labels/printer", json={"url": value}, headers=H).status_code == 400


def test_the_address_in_env_wins_and_cannot_be_changed(owner, server):
    status = owner.get("/api/spool-labels/printer").get_json()
    assert status["from_env"] is True and status["url"] == PRINTER
    assert owner.put("/api/spool-labels/printer", json={"url": "http://other.test/printers/X"}, headers=H).status_code == 409


def test_only_an_administrator_changes_or_sees_the_address(app, owner, typed):
    owner.put("/api/spool-labels/printer", json={"url": PRINTER}, headers=H)
    member = join_with_passkey(app, owner)
    status = member.get("/api/spool-labels/printer").get_json()
    assert status["url"] is None and status["can_edit"] is False and status["configured"] is True
    assert member.put("/api/spool-labels/printer", json={"url": "http://evil.test/printers/X"}, headers=H).status_code == 403
    assert member.post("/api/spool-labels/printer/test", json={}, headers=H).status_code == 403


def test_the_connection_and_the_test_ask_the_queue_without_printing(owner, typed, monkeypatch):
    assert owner.get("/api/spool-labels/printer/connection").get_json()["state"] == "off"
    assert owner.post("/api/spool-labels/printer/test", json={}, headers=H).status_code == 400
    owner.put("/api/spool-labels/printer", json={"url": PRINTER}, headers=H)
    asked = []
    monkeypatch.setattr(ipp.requests, "post", lambda url, data, **k: asked.append(data) or Answer())
    assert owner.get("/api/spool-labels/printer/connection").get_json() == {"state": "active", "why": None}
    assert owner.post("/api/spool-labels/printer/test", json={}, headers=H).get_json() == {"ok": True}
    assert len(asked) == 2 and all(struct.unpack(">H", d[2:4])[0] == 0x000B for d in asked)
    monkeypatch.setattr(ipp.requests, "post", lambda *a, **k: (_ for _ in ()).throw(requests.ConnectionError("off")))
    assert owner.get("/api/spool-labels/printer/connection").get_json() == {"state": "offline", "why": "unreachable"}
    assert owner.post("/api/spool-labels/printer/test", json={}, headers=H).status_code == 502


def test_the_address_is_not_in_a_backup(owner, typed):
    owner.put("/api/spool-labels/printer", json={"url": PRINTER}, headers=H)
    assert "printer.test" not in owner.get("/api/backup").get_data(as_text=True)
