"""Labels of spools and filaments, drawn from the designs made in Spoolman and printed on the label printer.

* **Designs.** `POST /api/spool-labels/designs/import` (administrators) reads the setting `label_designs` of Spoolman and keeps what it can use in the business's
  shared preferences (`spool_label_designs`): a design that is already there is replaced (same id), one that is new is added, none is removed. A part of a design
  that is not understood is left out and counted in the answer (`label_designs.py`). From then on the designs are this app's: a backup holds them, and drawing a
  label asks Spoolman only for the spool.
* **Labels.** `POST /api/spool-labels/make` and `.../print` take `{design, spools, copies}`: `spools` are the numbers of the spools in Spoolman (a roll that
  was mirrored from it has one, `spoolman_id`). Each spool is read from Spoolman at that moment, so a label says what Spoolman says now. A design of filaments gets one
  label per filament, however many of its spools are picked. `make` answers the PDF (one page per label); `print` sends the same PDF to the label printer
  (`LABEL_PRINTER_URL`, a CUPS queue, over IPP) and answers how many labels went.
* **Size.** The page is the size of the design, or of the label in the printer when `LABEL_PAGE_MM` is set (such as `25x54`): the design is turned onto it
  when it lies the other way (`LABEL_ROTATION`, 90 or 270) and made smaller when it is larger.
"""
import json
import logging
from urllib.parse import urlparse

from flask import Blueprint, Response, g, jsonify

from . import ipp, label_designs, preferences, spoolman
from .config import ConfigError, check_label_printer_url
from .http import ApiError, config, json_body, login_required, pool

log = logging.getLogger(__name__)
bp = Blueprint("spool_labels", __name__, url_prefix="/api/spool-labels")
KEY = "spool_label_designs"
MAX_BATCH = 100                         # the most labels in one job: every spool is a request to Spoolman, and a label is a page the printer takes a few seconds for
MAX_COPIES = 10
MAX_SPOOL_ID = 9_999_999_999


@bp.before_request
@login_required
def _guard():
    """Every route here needs a session; importing the designs is for administrators (`access.ADMIN_ONLY`)."""


def printer_address() -> str:
    """Where the label printer is: `LABEL_PRINTER_URL` when .env sets it, else the address an administrator typed in the app, else "" (no printer). Read once per request."""
    if getattr(g, "label_printer_address", None) is None:
        found = config().label_printer_url
        if not found:
            with pool().read() as conn:
                row = conn.execute("SELECT url FROM label_printer_settings").fetchone()
            found = row["url"] if row else ""
        g.label_printer_address = found
    return g.label_printer_address


def _stored() -> list:
    with pool().read() as conn:
        return preferences.shared(conn).get(KEY) or []


@bp.get("/options")
def options():
    """What the print screen needs: the designs (id, name, kind, size), whether there is a printer and a Spoolman, the size of the label in the printer, the limits."""
    cfg = config()
    return jsonify({"designs": [{"id": d["id"], "name": d["name"], "kind": d["kind"], "w": d["label"]["w"], "h": d["label"]["h"]} for d in _stored()],
                    "can_print": bool(printer_address()), "can_import": getattr(g, "role", None) == "admin", "spoolman": bool(spoolman.address()), "page_mm": list(cfg.label_page_mm),
                    "max_batch": MAX_BATCH, "max_copies": MAX_COPIES})


@bp.post("/designs/import")
def import_designs():
    """Reads the label designs of Spoolman and keeps the ones this app can draw. Answers how many came in, how many designs were skipped and how many
    parts of a design were left out, so a person knows when a label will not look as it does in Spoolman."""
    if not spoolman.address():
        raise ApiError(400, "spool_label.err_no_spoolman")
    try:
        _, answer = spoolman._json("GET", "/setting/label_designs")
        found = json.loads(answer["value"]) if isinstance(answer, dict) and isinstance(answer.get("value"), str) else None
    except spoolman.SpoolmanError as exc:
        raise exc.api() from None
    except ValueError:
        found = None
    if not isinstance(found, list):
        raise ApiError(502, "spool_label.err_import_reply")
    checked = [label_designs.normalise_design(d) for d in found]
    designs = [c[0] for c in checked if c]
    if not designs:
        raise ApiError(404, "spool_label.err_import_none")
    with pool().connection() as conn:
        kept = {d["id"]: d for d in preferences.shared(conn).get(KEY) or []}
        kept.update({d["id"]: d for d in designs})
        if len(kept) > label_designs.MAX_DESIGNS:
            raise ApiError(400, "spool_label.err_too_many_designs", max=label_designs.MAX_DESIGNS)
        preferences.merge_shared(conn, {KEY: list(kept.values())})
    return jsonify({"imported": len(designs), "skipped": len(checked) - len(designs), "left_out": sum(c[1] for c in checked if c),
                    "designs": [{"id": d["id"], "name": d["name"], "kind": d["kind"], "w": d["label"]["w"], "h": d["label"]["h"]} for d in kept.values()]})


def _spools(body: dict) -> list:
    raw = body.get("spools")
    if not isinstance(raw, list) or not raw or any(isinstance(n, bool) or not isinstance(n, int) or not 0 < n <= MAX_SPOOL_ID for n in raw):
        raise ApiError(400, "spool_label.err_spools")
    return list(dict.fromkeys(raw))                                      # a spool picked twice is one label; more of one is `copies`


def _base_url() -> str:
    """Where Spoolman says it is on the web (its setting `base_url`), for a QR code that holds an address; else the address this app reaches it on."""
    try:
        _, answer = spoolman._json("GET", "/setting/base_url")
        value = json.loads(answer["value"]) if isinstance(answer, dict) and isinstance(answer.get("value"), str) else ""
    except (spoolman.SpoolmanError, ValueError):
        value = ""
    return value if isinstance(value, str) and value else spoolman.address()


def _prepare(body: dict) -> tuple:
    """(design, `(binding, subject)` per label in print order, how many labels) for a request, or an ApiError."""
    if not spoolman.address():
        raise ApiError(400, "spool_label.err_no_spoolman")
    design = next((d for d in _stored() if d["id"] == str(body.get("design", ""))), None)
    if design is None:
        raise ApiError(404, "spool_label.err_no_design")
    numbers = _spools(body)
    copies = body.get("copies", 1)
    if isinstance(copies, bool) or not isinstance(copies, int) or not 1 <= copies <= MAX_COPIES:
        raise ApiError(400, "spool_label.err_copies", max=MAX_COPIES)
    if len(numbers) * copies > MAX_BATCH:
        raise ApiError(400, "spool_label.err_batch_max", max=MAX_BATCH)
    labels, seen = [], set()
    for number in numbers:
        try:
            _, spool = spoolman._json("GET", f"/spool/{number}")
        except spoolman.SpoolmanError as exc:
            if exc.key == "spoolman.bad_status" and exc.params.get("code") == 404:
                raise ApiError(404, "spool_label.err_spool_gone", id=number) from None
            raise exc.api() from None
        filament = spool.get("filament") if isinstance(spool, dict) else None
        if not isinstance(filament, dict) or not isinstance(filament.get("id"), int):
            raise ApiError(502, "spool_label.err_spool_reply")
        binding = {"spool": spool if design["kind"] == "spool" else None, "filament": filament, "vendor": filament.get("vendor") or {}}
        subject = spool["id"] if design["kind"] == "spool" else filament["id"]
        if subject not in seen:
            seen.add(subject)
            labels += [(binding, subject)] * copies
    return design, labels


def _pdf(body: dict) -> tuple:
    design, labels = _prepare(body)
    cfg = config()
    uses_address = any(e["type"] == "qr" and e["encoding"] == "url" for e in design["elements"])
    pdf = label_designs.render(design, labels, _base_url() if uses_address else "", cfg.label_page_mm or None, cfg.label_rotation)
    return design, labels, pdf


@bp.post("/make")
def make():
    """The labels as a PDF to download, one page each; `X-Label-Count` says how many."""
    design, labels, pdf = _pdf(json_body())
    return Response(pdf, mimetype="application/pdf", headers={"Content-Disposition": 'attachment; filename="Spool-labels.pdf"', "X-Label-Count": str(len(labels))})


def _size(value: float) -> str:
    return f"{value:g}"


def _require_selected_label(url: str, design: dict) -> None:
    """Nothing is printed on the wrong label: the size the print queue has selected (its default media) must be the size the labels are made for, which is
    `LABEL_PAGE_MM` or else the design's own. A queue that does not say what it has selected is not stopped (that is no proof of a wrong label); one that
    says something else is: 409, with both sizes, and the PDF can still be downloaded."""
    cfg = config()
    wanted = tuple(cfg.label_page_mm) or (float(design["label"]["w"]), float(design["label"]["h"]))
    try:
        selected = ipp.media(url)
    except ipp.PrinterError as exc:
        raise ApiError(502, "spool_label.err_printer", why=exc.reason) from None
    if selected is not None and not ipp.same_size(selected, wanted):
        raise ApiError(409, "spool_label.err_wrong_label", selected=f"{_size(round(selected[0], 1))} × {_size(round(selected[1], 1))}",
                       wanted=f"{_size(round(wanted[0], 1))} × {_size(round(wanted[1], 1))}")


@bp.post("/print")
def print_labels():
    """The same labels, sent as one job to the label printer. 400 when there is no printer set up, 502 when it does not take the job."""
    url = printer_address()
    if not url:
        raise ApiError(400, "spool_label.err_no_printer")
    design, labels, pdf = _pdf(json_body())
    _require_selected_label(url, design)
    try:
        ipp.print_pdf(url, pdf, f"Spoolman labels: {design['name']}")
    except ipp.PrinterError as exc:
        raise ApiError(502, "spool_label.err_printer", why=exc.reason) from None
    return jsonify({"count": len(labels)})


def _printer_status() -> dict:
    admin = getattr(g, "role", None) == "admin"
    url = printer_address()
    return {"configured": bool(url), "host": urlparse(url).netloc if url else None, "url": url if admin else None, "from_env": bool(config().label_printer_url), "can_edit": admin}


@bp.get("/printer")
def printer_status():
    """Whether a label printer is set up, and where it comes from; the address itself only for administrators."""
    return jsonify(_printer_status())


@bp.put("/printer")
def save_printer():
    """The administrator types the address of the label printer. It is checked like `LABEL_PRINTER_URL`; empty removes it. Refused while .env sets it."""
    if config().label_printer_url:
        raise ApiError(409, "spool_label.err_printer_locked")
    value = json_body().get("url")
    if not isinstance(value, str):
        raise ApiError(400, "spool_label.err_bad_printer_url")
    try:
        url = check_label_printer_url(value)
    except ConfigError:
        raise ApiError(400, "spool_label.err_bad_printer_url") from None
    with pool().connection() as conn:
        conn.execute("INSERT INTO label_printer_settings (singleton, url) VALUES (true, %s) ON CONFLICT (singleton) DO UPDATE SET url = EXCLUDED.url", (url,))
    g.label_printer_address = url
    return jsonify(_printer_status())


@bp.get("/printer/connection")
def printer_connection():
    """The state for the badge on the card of Settings -> Integrations: `off` (no address), `active` (the queue answers) or `offline`, with why."""
    url = printer_address()
    if not url:
        return jsonify({"state": "off", "why": None})
    try:
        ipp.check(url)
    except ipp.PrinterError as exc:
        return jsonify({"state": "offline", "why": exc.reason})
    return jsonify({"state": "active", "why": None})


@bp.post("/printer/test")
def test_printer():
    """Ask the saved address whether it is a print queue that answers. Nothing is printed."""
    url = printer_address()
    if not url:
        raise ApiError(400, "spool_label.err_no_printer")
    try:
        ipp.check(url)
    except ipp.PrinterError as exc:
        raise ApiError(502, "spool_label.err_printer", why=exc.reason) from None
    return jsonify({"ok": True})
