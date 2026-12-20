"""Backup and restore of everything the owner has entered: settings, printers, electricity tariffs, packaging, parts, accessories,
the filament library, filament rolls and calculations (optionally the uploaded print files too).

What is *not* in a backup, on purpose: passkeys, recovery codes, the password and its authenticator secret, and
notification subscriptions. They are credentials or belong to one device; a file that can be mailed around must not
be able to unlock the app. After a restore on a fresh install you sign in with a passkey as usual.

A restore replaces what is there, all or nothing: the whole file is checked first (with the same rules as typing the
data in by hand, and the calculations are recalculated), then everything is swapped in one transaction.
"""
import base64
import binascii
import hashlib
import json
import os
import re
import logging
import shutil
import tempfile
import threading
import time
import uuid
import zipfile
import zlib
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from flask import Blueprint, Response, current_app, g, jsonify, request, send_file

from . import ai_images, bambu_invoice, customers, filament_groups, filament_library, invoice_docs, invoice_logo, invoice_template, labels, listings, orders, packaging_images, preferences, printfile, printplan, stock_items
from .api import BULK_MAX_ROLLS, RESOURCES, _project_fields, _serialise, _validated, stock_changed, validated_preferences
from .http import ApiError, config, json_body, login_required, pool
from .i18n import L, Localized, render, request_language

bp = Blueprint("backup", __name__, url_prefix="/api/backup")
log = logging.getLogger(__name__)

FORMAT = "printpricing-backup"
FORMAT_VERSION = 14         # 14: which piece of a line a planned start is for (`print_plan.copy`; an older release would plan every piece of a line on one start); 13: the start planned for each plate (`print_plan`; an older release would lose it); 12: the stock of packaging, parts and accessories, and what each order took of it (an older release would lose it); 11: the carrier's label kept on an order (an older release would lose it); 10: where a customer came from and their Marktplaats links (an older release would lose them); 9: what each Bambu Lab invoice that was read in brought (an older release would lose that record); 8: a model's price on an order line (`base_price`: an older release would price it from the cost and lose it); 7: the groups of rolls; 6: packaging lines on orders (an older release would list them on the invoice); 5: the filament library; 4: parts, accessories and optional order lines; 3: object descriptions, product images and the AI image model; 2: orders, the invoice template and calculation
                            # numbers. A file of an older version still restores
MAX_ROWS = 20_000
MAX_USAGE_ROWS = 200_000                      # what the pictures cost: a row per picture, and there is no limit on writing them, so there is none on reading them that a real file could meet
ARCHIVE_JSON = "backup.json"                 # the data of a backup with print files: a ZIP with this file and the models next to it, under files/
ZIP_MAGIC = b"PK\x03\x04"
MAX_STAGE_BYTES = 2 * 1024 ** 3              # a backup with print files is many uploads in one; the usual upload cap (MAX_UPLOAD_MB) is for one file
MAX_JSON_BYTES = 512 * 1024 ** 2             # what backup.json may unpack to
STAGE_PREFIX = ".restore-"                   # a backup waiting under UPLOAD_DIR for the owner to confirm; removed after the restore, or after an hour
STAGE_TTL_SECONDS = 3600
STALE_MINUTES = 15                           # a restore that has not moved for this long lost its thread (the container restarted); the swap is one transaction, so nothing had changed
# (key in the file, key in api.RESOURCES) -- the order is the order of insertion
SECTIONS = (("printers", "printers"), ("tariffs", "tariffs"), ("packaging", "packaging"), ("parts", "parts"),
            ("accessories", "accessories"), ("filament_library", "filament-library"), ("spools", "spools"))
STOCK_SECTIONS = ("packaging", "parts", "accessories")      # the lists whose items keep a stock (`stock_items.py`)
PROJECT_COLUMNS = ("id", "number", "name", "notes", "object_description", "image_text", "margin_pct", "vat_pct", "price_rounding", "data", "totals", "source_url",
                   "links", "file_refs", "file_id", "calc_files", "models", "stock_booked_at", "created_at", "updated_at")


class _AnyFile:
    """Stands in for "the files there are" while a backup is only being checked: every id counts, the real ones are known on writing."""

    def __contains__(self, _item) -> bool:
        return True


_ANY_FILE = _AnyFile()


@bp.before_request
@login_required
def _guard():
    """Every route here needs a session."""


def _app_version() -> str:
    from . import VERSION, _commit
    return f"{VERSION} ({_commit()})"


# --- export -----------------------------------------------------------------------------------------------------

@bp.get("")
def export():
    include_files = request.args.get("files") == "1"
    began = time.monotonic()
    with pool().read() as conn:
        doc, attachments = document(conn, g.user_id, include_files)
    queried = time.monotonic() - began
    stamp = datetime.now().strftime("%Y-%m-%d")
    if not include_files:
        log.info("backup: read in %.1fs", queried)
        _remember(include_files)
        return Response(dumps(doc), mimetype="application/json",
                        headers={"Content-Disposition": f'attachment; filename="printpricing-backup-{stamp}.json"'})
    out = tempfile.TemporaryFile(dir=_upload_dir())                  # on the data disk, not in memory: the models can be large
    write_zip(doc, attachments, out)
    size = out.seek(0, os.SEEK_END)
    out.seek(0)
    response = send_file(out, mimetype="application/zip", as_attachment=True, download_name=f"printpricing-backup-{stamp}.zip")      # with its size, so the screen can show how far the download is
    response.headers["Content-Disposition"] = f'attachment; filename="printpricing-backup-{stamp}.zip"'
    response.headers["Content-Length"] = str(size)
    log.info("backup with files: read in %.1fs, zipped in %.1fs, %.1f MB", queried, time.monotonic() - began - queried, size / 1048576)
    _remember(include_files)
    return response


def document(conn, user_id, include_files: bool) -> tuple[dict, list]:
    """Everything a backup holds, read in one transaction: (the JSON document, [(name in the ZIP, path on disk)] of the print files).
    `user_id` is the person whose own preferences go along (the business's always do). The download and the automatic backups both use this."""
    doc = {"format": FORMAT, "format_version": FORMAT_VERSION, "app_version": _app_version(),
           "created_at": datetime.now(timezone.utc).isoformat(), "includes_files": include_files}
    doc["preferences"] = preferences.load(conn, user_id)        # the person's own, and the business's on top
    for key, resource in SECTIONS:
        table, fields, _order = (*RESOURCES[resource][:2], None)
        columns = ["id", *fields, *(["spoolman_id", "bambu_id"] if key == "spools" else []), *(["stock"] if key in STOCK_SECTIONS else []), "created_at"]   # the numbers keep a restored roll linked to its spool in Spoolman or the Bambu cloud
        rows = conn.execute(f"SELECT {', '.join(columns)} FROM {table} ORDER BY created_at, id").fetchall()
        doc[key] = [_serialise(r) for r in rows]
    placed = {str(r["id"]): r["name"] for r in conn.execute("SELECT s.id, g.name FROM filament_spools s JOIN filament_groups g ON g.id = s.group_id").fetchall()}
    for roll in doc["spools"]:                                   # a roll names its group, not the id the group has here: the file is read by any installation
        roll["group"] = placed.get(roll["id"], "")
    doc["groups"] = [r["name"] for r in conn.execute("SELECT name FROM filament_groups ORDER BY created_at, id").fetchall()]     # empty groups are kept too
    rows = conn.execute(f"SELECT {', '.join(PROJECT_COLUMNS)} FROM projects ORDER BY created_at, id").fetchall()
    doc["projects"] = [_serialise(r) for r in rows]
    doc["customers"] = [_serialise(r) for r in conn.execute(
        f"SELECT id, {', '.join(customers.FIELDS)}, created_at, updated_at FROM customers ORDER BY created_at, id").fetchall()]
    doc["orders"] = _export_orders(conn)
    doc["invoice_imports"] = _export_invoice_imports(conn)           # what each Bambu Lab invoice that was read in brought, the oldest first
    doc["invoice_pdfs"] = [{"order_id": str(r["order_id"]), "invoice_number": r["invoice_number"],
                            "content_b64": base64.b64encode(bytes(r["content"])).decode("ascii")}
                           for r in conn.execute("SELECT order_id, invoice_number, content FROM invoice_pdfs ORDER BY created_at, order_id").fetchall()]
    doc["stock_bookings"] = [{"order_id": str(r["order_id"]), "kind": r["kind"], "item_id": r["item_id"], "quantity": str(r["quantity"])}
                             for r in conn.execute("SELECT order_id, kind, item_id, quantity FROM stock_bookings ORDER BY order_id, kind, item_id").fetchall()]
    doc["order_carrier_labels"] = [{"order_id": str(r["order_id"]), "filename": r["filename"], "content_b64": base64.b64encode(bytes(r["content"])).decode("ascii")}
                                   for r in conn.execute("SELECT order_id, filename, content FROM order_carrier_labels ORDER BY created_at, order_id").fetchall()]
    doc["print_plan"] = [{"order_id": str(r["order_id"]), "project_id": r["project_id"], "file_id": r["file_id"], "plate": r["plate"], "copy": r["copy"],
                          "planned_start": r["planned_start"]}
                         for r in conn.execute("SELECT order_id, project_id, file_id, plate, copy, planned_start FROM print_plan ORDER BY order_id, project_id, file_id, plate, copy").fetchall()]
    try:
        template = invoice_template.load(conn)
    except ApiError:                                             # the file went missing: the rest of the backup is still worth having
        template = None
    doc["project_images"] = [
        {"project_id": str(r["project_id"]), "kind": r["kind"], "origin": r["origin"], "model_ref": r["model_ref"], "selected": bool(r["selected"]), "variant": r["variant"], "purpose": r["purpose"], "is_cover": r["is_cover"],
         "created_at": r["created_at"].isoformat(), "content_b64": base64.b64encode(bytes(r["content"])).decode("ascii")}
        for r in conn.execute("SELECT project_id, kind, origin, model_ref, selected, variant, purpose, is_cover, created_at, content FROM project_images "
                              "ORDER BY created_at, id").fetchall()]
    doc["listings"] = [
        {"project_id": str(r["project_id"]), "title": r["title"], "description": r["description"], "price": None if r["price"] is None else str(r["price"]),
         "ean": r["ean"], "created_at": r["created_at"].isoformat(), "updated_at": r["updated_at"].isoformat(),
         "photos": [base64.b64encode(bytes(p["content"])).decode("ascii") for p in conn.execute(
             "SELECT content FROM listing_photos WHERE project_id = %s ORDER BY position, created_at, id", (r["project_id"],)).fetchall()]}
        for r in conn.execute("SELECT * FROM listings ORDER BY created_at, id").fetchall()]
    doc["packaging_images"] = [{"packaging_id": str(r["packaging_id"]), "content_b64": base64.b64encode(bytes(r["content"])).decode("ascii")}
                               for r in conn.execute("SELECT packaging_id, content FROM packaging_images ORDER BY packaging_id").fetchall()]
    ai = conn.execute("SELECT model, quality, price_text_in, price_image_in, price_image_out, usd_eur FROM ai_image_settings").fetchone()      # never the API key
    if ai:
        doc["ai_image_settings"] = {"model": ai["model"], "quality": ai["quality"],
                                    "prices": {k: ai_images._plain(ai[f"price_{k}"]) for k in ai_images.PRICE_KEYS}, "usd_eur": ai_images._plain(ai["usd_eur"])}
    doc["image_text_presets"] = [{"field": r["field"], "text": r["body"]}                # the standard texts of the picture form, the oldest first
                                 for r in conn.execute("SELECT field, body FROM image_text_presets ORDER BY created_at, id").fetchall()]
    doc["ai_image_usage"] = [                                                          # what the pictures cost: the tokens and the prices they were made at
        {"created_at": r["created_at"].isoformat(), "batch_id": str(r["batch_id"]), "project_id": str(r["project_id"]) if r["project_id"] else None,
         "project_number": r["project_number"], "project_name": r["project_name"], "purpose": r["purpose"], "variant": r["variant"], "model": r["model"],
         "quality": r["quality"], "reported": bool(r["reported"]), "input_text_tokens": r["input_text_tokens"], "input_image_tokens": r["input_image_tokens"],
         "output_tokens": r["output_tokens"], "price_text_in": ai_images._plain(r["price_text_in"]), "price_image_in": ai_images._plain(r["price_image_in"]),
         "price_image_out": ai_images._plain(r["price_image_out"]), "usd_eur": ai_images._plain(r["usd_eur"])}
        for r in conn.execute("SELECT * FROM ai_image_usage ORDER BY created_at, id").fetchall()]
    logo = invoice_logo.load(conn)
    if logo:
        doc["invoice_logo"] = {"filename": logo["filename"], "kind": logo["kind"], "content_b64": base64.b64encode(logo["content"]).decode("ascii")}
    if template:
        doc["invoice_template"] = {"filename": template["filename"], "kind": template["kind"], "margin_top_mm": template["margin_top_mm"],
                                   "margin_bottom_mm": template["margin_bottom_mm"],
                                   "content_b64": base64.b64encode(template["content"]).decode("ascii")}
    attachments = []                                             # (name in the ZIP, path on disk)
    if include_files:
        files, used = [], set()
        for row in conn.execute("SELECT * FROM print_files ORDER BY created_at, id").fetchall():
            path = Path(config().upload_dir) / row["stored_name"]
            if not path.is_file():
                continue                                         # the row outlived its file: nothing to back up
            member = _archive_name(row["filename"], used)
            attachments.append((member, path))
            files.append({"id": str(row["id"]), "filename": row["filename"], "kind": row["kind"],
                          "sha256": row["sha256"], "created_at": row["created_at"].isoformat(),
                          "archive_path": member})                # the model itself sits in the ZIP, as a file of its own
        doc["files"] = files
    return doc, attachments


def dumps(doc: dict) -> bytes:
    """The backup as JSON: the same text as `json.dumps(doc, ensure_ascii=False)`, but every row of a list is encoded by a call of its
    own. One call for the whole document does not let go of Python's interpreter lock until it is done (0.8 s for 240 pictures,
    measured: docs/performance.md), and for that long no other request of the worker gets an answer."""
    pieces = [b"{"]
    for n, (key, value) in enumerate(doc.items()):
        pieces.append((", " if n else "").encode() + json.dumps(key, ensure_ascii=False).encode("utf-8") + b": ")
        if isinstance(value, list):
            pieces.append(b"[")
            pieces.extend((b", " if i else b"") + json.dumps(row, ensure_ascii=False).encode("utf-8") for i, row in enumerate(value))
            pieces.append(b"]")
        else:
            pieces.append(json.dumps(value, ensure_ascii=False).encode("utf-8"))
    pieces.append(b"}")
    return b"".join(pieces)


def write_zip(doc: dict, attachments: list, handle) -> None:
    """A backup with print files: backup.json and every model loose under files/, written to `handle` (a file opened for writing)."""
    with zipfile.ZipFile(handle, "w", strict_timestamps=False) as archive:
        archive.writestr(ARCHIVE_JSON, dumps(doc), compress_type=zipfile.ZIP_DEFLATED)
        for member, path in attachments:                             # stored, not deflated: a 3MF is a ZIP already, and deflating an STL costs far more time on a small server than the space it saves
            archive.write(path, member, compress_type=zipfile.ZIP_STORED)


def _remember(with_files: bool) -> None:
    """The moment of the last backup made in the app (*Maak back-up*, or this download): Settings → Over shows when the last one was made."""
    with pool().connection() as conn:
        conn.execute("INSERT INTO app_state (key, value) VALUES ('last_backup', %s) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                     (json.dumps({"at": datetime.now(timezone.utc).isoformat(), "with_files": with_files}),))


def _archive_name(filename: str, used: set) -> str:
    """Where a model goes in the ZIP: files/<its own name>, with (2), (3)… when two models are called the same."""
    name = re.sub(r"[\\/\x00-\x1f]", "_", os.path.basename(str(filename or "").replace("\\", "/"))).strip(". ") or "model"
    stem, ext = os.path.splitext(name)
    candidate, n = name, 1
    while candidate.casefold() in used:
        n += 1
        candidate = f"{stem} ({n}){ext}"
    used.add(candidate.casefold())
    return f"files/{candidate}"


MAX_INVOICE_PDF_BYTES = 10 * 1024 * 1024
ORDER_COLUMNS = ("id", "number", "customer_id", "invoice_number", "invoice_date", "created_at", "updated_at", *orders.ORDER_FIELDS)


def _export_orders(conn) -> list:
    out = []
    rows = conn.execute(f"SELECT {', '.join(ORDER_COLUMNS)} FROM orders ORDER BY number").fetchall()
    lines = orders._lines_of(conn, [r["id"] for r in rows])
    for row in rows:
        item = _serialise(row)
        item["lines"] = [_serialise({k: line[k] for k in ("project_id", "project_number", "description", "quantity", "unit_price", "vat_pct", "cost_price", "margin_pct", "optional", "packaging", "base_price", "price_rounding", "stock_kind", "stock_item_id")})
                         for line in lines[row["id"]]]
        out.append(item)
    return out


# --- restore ----------------------------------------------------------------------------------------------------

def _uuid(value, what: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except (ValueError, AttributeError, TypeError):
        raise Localized("backup.bad_id") from None


def _when(value, default=None):
    if value in (None, ""):
        return default
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        raise Localized("backup.bad_date") from None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _rows(doc: dict, key: str) -> list:
    rows = doc.get(key, [])
    if not isinstance(rows, list) or len(rows) > MAX_ROWS:
        raise ApiError(400, "backup.bad_section", section=L(f"backup.s.{key}"))
    return rows


def _spoolman_id(value, taken: set):
    """The spool number in Spoolman, or None for a roll that is not from Spoolman. Two rolls cannot share one (the database insists)."""
    if value is None:
        return None
    if not isinstance(value, int) or isinstance(value, bool) or not 0 < value < 2 ** 31 or value in taken:
        raise Localized("backup.bad_spoolman_id")
    return value


def _bambu_id(value, taken: set):
    """The spool number in the Bambu cloud (a 64-bit number there), or None for a roll that is not from it. Two rolls cannot share one."""
    if value is None:
        return None
    if not isinstance(value, int) or isinstance(value, bool) or not 0 < value < 2 ** 63 or value in taken:
        raise Localized("backup.bad_bambu_id")
    return value


def _row_error(key: str, n: int, error) -> ApiError:
    reason = error.msg if hasattr(error, "msg") else str(error)
    return ApiError(400, "backup.bad_row", section=L(f"backup.s.{key}"), n=n, reason=reason)


def _parse(doc, archive=None, progress=None) -> dict:
    """Check the whole file and turn it into what will be written. Nothing is written here. `archive` is the ZIP the models sit in, if any."""
    if not isinstance(doc, dict) or doc.get("format") != FORMAT:
        raise ApiError(400, "backup.not_backup")
    version = doc.get("format_version")
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise ApiError(400, "backup.not_backup")
    if version > FORMAT_VERSION:
        raise ApiError(400, "backup.too_new", version=str(doc.get("app_version", "?"))[:40])
    plan = {"sections": {}, "files": [], "file_ids": set()}

    try:
        plan["preferences"] = validated_preferences(doc.get("preferences") if isinstance(doc.get("preferences"), dict) else {})
    except ApiError as exc:
        raise _row_error("preferences", 1, exc) from None

    if doc.get("includes_files") and isinstance(doc.get("files"), list):
        entries = _rows(doc, "files")
        for n, entry in enumerate(entries, 1):
            if progress:
                progress(n, len(entries))                          # reading a model again is the slow part: this is what the screen counts
            try:
                plan["files"].append(_parse_file(entry, archive))
            except (ApiError, Localized, printfile.PrintFileError) as exc:
                raise _row_error("files", n, exc) from None
        plan["file_ids"] = {f["id"] for f in plan["files"]}

    groups: dict[str, str] = {}                                 # the groups of the file by name in lower case (as they are found): the file's own spelling
    for n, name in enumerate(_rows(doc, "groups"), 1):
        try:
            if not isinstance(name, str):
                raise Localized("backup.bad_row_type")
            groups.setdefault(filament_groups.clean(name).lower(), filament_groups.clean(name))
        except (ApiError, Localized) as exc:
            raise _row_error("groups", n, exc) from None

    for key, resource in SECTIONS:
        table, fields = RESOURCES[resource][:2]
        parsed = []
        for n, row in enumerate(_rows(doc, key), 1):
            try:
                if not isinstance(row, dict):
                    raise Localized("backup.bad_row_type")
                values = _validated(fields, row, partial=False)
                group = ""
                if key == "spools":
                    values["spoolman_id"] = _spoolman_id(row.get("spoolman_id"), {p["values"]["spoolman_id"] for p in parsed})
                    values["bambu_id"] = _bambu_id(row.get("bambu_id"), {p["values"]["bambu_id"] for p in parsed})
                    group = filament_groups.clean(row.get("group"), required=False)         # a file before version 6 has none: the roll is in no group
                    if group:
                        group = groups.setdefault(group.lower(), group)                      # a group the roll names is a group, listed or not
                parsed.append({"id": _uuid(row.get("id") or uuid.uuid4(), key), "values": values, "group": group,
                               "stock": (stock_items.delta_of(row.get("stock")) or Decimal(0)) if key in STOCK_SECTIONS else None,         # absent in an older file: none on the shelf
                               "created_at": _when(row.get("created_at"))})
            except (ApiError, Localized) as exc:
                raise _row_error(key, n, exc) from None
        if key == "filament_library":
            clash = filament_library.first_clash([item["values"] for item in parsed])       # a backup must not bring back what the library refuses
            if clash:
                raise _row_error(key, clash[0], Localized("library.duplicate", name=filament_library.name_of(clash[1])))
        if key == "printers":
            named = set()
            for item in parsed:                                     # one printer of HaspelSync is one printer here (the database insists): the first keeps it
                serial = item["values"].get("haspelsync_serial", "")
                if serial in named:
                    item["values"]["haspelsync_serial"] = ""
                named.add(serial)
        if key == "tariffs":
            seen = False
            for item in parsed:                                     # at most one default (the database insists)
                if item["values"].get("is_default"):
                    item["values"]["is_default"] = not seen
                    seen = True
        plan["sections"][key] = (table, parsed)
    plan["groups"] = list(groups.values())

    projects = []
    for n, row in enumerate(_rows(doc, "projects"), 1):
        try:
            if not isinstance(row, dict):
                raise Localized("backup.bad_row_type")
            body = dict(row)
            fields = _project_fields(body, known_files=_ANY_FILE)  # validates and recalculates the totals; which files there are is seen on writing
            projects.append({"id": _uuid(row.get("id") or uuid.uuid4(), "projects"), "fields": fields,
                             "image_text": ai_images.image_text(row.get("image_text")),     # absent in an older file: empty
                             "stock_booked_at": _when(row.get("stock_booked_at")),
                             "created_at": _when(row.get("created_at")), "updated_at": _when(row.get("updated_at"))})
        except (ApiError, Localized) as exc:
            raise _row_error("projects", n, exc) from None
    _number_projects(projects, doc)
    plan["projects"] = projects
    plan["project_images"] = _parse_project_images(doc.get("project_images"), {p["id"] for p in projects})
    plan["listings"] = _parse_listings(doc.get("listings"), {p["id"] for p in projects})
    plan["packaging_images"] = _parse_packaging_images(doc.get("packaging_images"), {item["id"] for item in plan["sections"]["packaging"][1]})
    plan["ai_settings"] = _parse_ai_settings(doc.get("ai_image_settings"))
    plan["ai_usage"] = _parse_ai_usage(doc.get("ai_image_usage"), {p["id"] for p in projects})
    plan["image_text_presets"] = _parse_image_text_presets(doc.get("image_text_presets"))
    plan["invoice_imports"] = _parse_invoice_imports(doc.get("invoice_imports"))
    plan["orders"] = _parse_orders(doc)
    plan["customers"] = _parse_customers(doc, plan["orders"])
    plan["invoice_pdfs"] = _parse_invoice_pdfs(doc.get("invoice_pdfs"), plan["orders"])
    plan["stock_bookings"] = _parse_stock_bookings(doc.get("stock_bookings"), plan["orders"], plan["sections"])
    plan["order_carrier_labels"] = _parse_carrier_labels(doc.get("order_carrier_labels"), plan["orders"])
    plan["print_plan"] = _parse_print_plan(doc.get("print_plan"), plan["orders"])
    plan["template"] = _parse_template(doc.get("invoice_template"))
    plan["logo"] = _parse_logo(doc.get("invoice_logo"))
    return plan


def _positive_int(value):
    if isinstance(value, bool) or not isinstance(value, int) or value < 1 or value > 2_000_000_000:
        return None
    return value


def _number_projects(projects: list, doc: dict) -> None:
    """Calculations keep their numbers; one without (a version 1 file) gets the next free one, in the order of the file."""
    given = [_positive_int(row.get("number")) if isinstance(row, dict) else None for row in doc.get("projects", [])]
    used = [n for n in given if n]
    if len(used) != len(set(used)):
        raise _row_error("projects", 1, Localized("backup.bad_number"))
    free = max(used, default=0)
    for project, number in zip(projects, given):
        if number is None:
            free += 1
            number = free
        project["number"] = number


def _parse_orders(doc: dict) -> list:
    parsed, numbers, invoices = [], set(), set()
    for n, row in enumerate(_rows(doc, "orders"), 1):
        try:
            if not isinstance(row, dict):
                raise Localized("backup.bad_row_type")
            values = orders.validated_order(row)
            for line, raw in zip(values["lines"], row.get("lines", [])):
                line["project_number"] = _positive_int(raw.get("project_number")) if isinstance(raw, dict) else None
            number = _positive_int(row.get("number"))
            invoice = row.get("invoice_number") or None
            if number is None or number in numbers or (invoice is not None and (not isinstance(invoice, str) or len(invoice) > 40 or invoice in invoices)):
                raise Localized("backup.bad_number")
            numbers.add(number)
            if invoice:
                invoices.add(invoice)
            parsed.append({"id": _uuid(row.get("id") or uuid.uuid4(), "orders"), "number": number, "values": values, "invoice_number": invoice,
                           "customer_id": _uuid(row["customer_id"], "orders") if row.get("customer_id") else None,
                           "invoice_date": values["invoice_date"] if invoice else None, "created_at": _when(row.get("created_at")),
                           "updated_at": _when(row.get("updated_at"))})
        except (ApiError, Localized) as exc:
            raise _row_error("orders", n, exc) from None
    return parsed


def _parse_customers(doc: dict, parsed_orders: list) -> list:
    """The customers of the file. An order that names no (known) customer, as in a file from before customers existed, gets one made
    from the details it carries: one per name + customer number, with the next free whole number where that number is empty or taken."""
    out, by_id, numbers = [], {}, set()
    for n, row in enumerate(_rows(doc, "customers"), 1):
        try:
            if not isinstance(row, dict):
                raise Localized("backup.bad_row_type")
            values = customers.validated_customer(row)
            cid = _uuid(row.get("id"), "customers")
            if not values["number"] or values["number"].lower() in numbers or cid in by_id:
                raise Localized("backup.bad_number")
            numbers.add(values["number"].lower())
            item = {"id": cid, "values": values, "created_at": _when(row.get("created_at")), "updated_at": _when(row.get("updated_at"))}
            by_id[cid] = item
            out.append(item)
        except (ApiError, Localized) as exc:
            raise _row_error("customers", n, exc) from None
    made, free = {}, 1
    for order in parsed_orders:
        if order["customer_id"] in by_id:
            continue
        v = order["values"]
        key = (v["customer_name"].lower(), v["customer_number"].lower())
        if key not in made:
            number = v["customer_number"]
            while not number or number.lower() in numbers:
                number, free = str(free), free + 1
            numbers.add(number.lower())
            cid = uuid.uuid4()
            item = {"id": cid, "created_at": None, "updated_at": None, "values": {
                "number": number, "name": v["customer_name"], "address": v["address"], "postal_code": v["postal_code"], "city": v["city"],
                "country": v["country"], "email": v["email"], "phone": v["phone"], "notes": "", "origin": "", "marktplaats_profile_url": "", "marktplaats_chat_url": ""}}
            made[key] = cid
            out.append(item)
        order["customer_id"] = made[key]
        order["values"]["customer_number"] = next(c["values"]["number"] for c in out if c["id"] == made[key])
    return out


def _parse_invoice_pdfs(entries, parsed_orders: list) -> list:
    """The kept invoice PDFs that belong to an order (with that invoice number) of this file; any other one is let go."""
    if not entries:
        return []
    if not isinstance(entries, list):
        raise _row_error("invoice_pdfs", 1, Localized("backup.bad_row_type"))
    numbers = {o["id"]: o["invoice_number"] for o in parsed_orders if o["invoice_number"]}
    out, seen = [], set()
    for n, entry in enumerate(entries, 1):
        try:
            if not isinstance(entry, dict):
                raise Localized("backup.bad_row_type")
            order_id = _uuid(entry.get("order_id"), "invoice_pdfs")
            try:
                content = base64.b64decode(str(entry.get("content_b64", "")), validate=True)
            except (binascii.Error, ValueError):
                raise Localized("backup.bad_file") from None
            if not content.startswith(b"%PDF") or len(content) > MAX_INVOICE_PDF_BYTES:
                raise Localized("backup.bad_file")
        except (ApiError, Localized) as exc:
            raise _row_error("invoice_pdfs", n, exc) from None
        if numbers.get(order_id) and numbers[order_id] == entry.get("invoice_number") and order_id not in seen:
            seen.add(order_id)
            out.append({"order_id": order_id, "invoice_number": numbers[order_id], "content": content})
    return out


def _parse_stock_bookings(entries, parsed_orders: list, sections: dict) -> list:
    """What each order has taken off the stock: absent in an older file (its orders then have taken nothing, and its items come back with the stock they were
    saved with). Only an order and an item that are in the file count, so a file cannot make the shelf lie about something that is not there."""
    if entries in (None, []):
        return []
    if not isinstance(entries, list):
        raise _row_error("stock_bookings", 1, Localized("backup.bad_row_type"))
    order_ids = {o["id"] for o in parsed_orders}
    items = {kind: {item["id"] for item in sections[key][1]} for kind, key in (("packaging", "packaging"), ("part", "parts"), ("accessory", "accessories"))}
    out, seen = [], set()
    for n, entry in enumerate(entries, 1):
        try:
            if not isinstance(entry, dict) or entry.get("kind") not in items:
                raise Localized("backup.bad_row_type")
            order_id, item_id = _uuid(entry.get("order_id"), "stock_bookings"), _uuid(entry.get("item_id"), "stock_bookings")
            quantity = stock_items.delta_of(entry.get("quantity"))
            key = (order_id, entry["kind"], item_id)
            if order_id not in order_ids or item_id not in items[entry["kind"]] or key in seen or quantity is None or quantity < 0:
                continue
            seen.add(key)
            out.append({"order_id": order_id, "kind": entry["kind"], "item_id": item_id, "quantity": quantity})
        except (ApiError, Localized) as exc:
            raise _row_error("stock_bookings", n, exc) from None
    return out


def _parse_carrier_labels(entries, parsed_orders: list) -> list:
    """The carrier's labels that belong to an order of this file; any other one is let go. Each is checked and cut down again by `labels.carrier_clean`, the
    rule of the upload on the order: a file written by hand is as untrusted as an upload, and a backup never gets a label in that a screen would refuse.
    A file from before there were labels has none."""
    if not entries:
        return []
    if not isinstance(entries, list):
        raise _row_error("order_carrier_labels", 1, Localized("backup.bad_row_type"))
    order_ids = {o["id"] for o in parsed_orders}
    out, seen = [], set()
    for n, entry in enumerate(entries, 1):
        try:
            if not isinstance(entry, dict):
                raise Localized("backup.bad_row_type")
            order_id = _uuid(entry.get("order_id"), "order_carrier_labels")
            try:
                content = base64.b64decode(str(entry.get("content_b64", "")), validate=True)
            except (binascii.Error, ValueError):
                raise ApiError(400, "label.err_carrier_pdf") from None
            content = labels.carrier_clean(content)
        except (ApiError, Localized) as exc:
            raise _row_error("order_carrier_labels", n, exc) from None
        if order_id in order_ids and order_id not in seen:
            seen.add(order_id)
            out.append({"order_id": order_id, "filename": labels.carrier_filename(entry.get("filename")), "content": content})
    return out


def _parse_print_plan(entries, parsed_orders: list) -> list:
    """The starts planned for the plates of an order of this file, checked by the rules of the endpoint (`printplan._start`); one of an order that is not in the file
    is let go. A file from before the print planning has none. The project and file ids are names, as they are in the table, and are not matched to anything."""
    if not entries:
        return []
    if not isinstance(entries, list):
        raise _row_error("print_plan", 1, Localized("backup.bad_row_type"))
    order_ids = {o["id"] for o in parsed_orders}
    out, seen = [], set()
    for n, entry in enumerate(entries, 1):
        try:
            if not isinstance(entry, dict):
                raise Localized("backup.bad_row_type")
            order_id = _uuid(entry.get("order_id"), "print_plan")
            project_id, file_id = str(entry.get("project_id") or ""), str(entry.get("file_id") or "")
            plate = int(entry.get("plate") or 0)
            copy = int(1 if entry.get("copy") is None else entry["copy"])                         # a file from before the pieces were told apart: the first piece
            if len(project_id) > 40 or len(file_id) > 40 or not 0 <= plate <= 1000 or not 1 <= copy <= printplan.MAX_COPIES:
                raise ApiError(400, "err.print_plan_entry")
            start = printplan._start(entry.get("planned_start"))
        except (ApiError, Localized, ValueError, TypeError) as exc:
            raise _row_error("print_plan", n, exc if isinstance(exc, (ApiError, Localized)) else Localized("backup.bad_row_type")) from None
        key = (order_id, project_id, file_id, plate, copy)
        if start and order_id in order_ids and key not in seen:
            seen.add(key)
            out.append({"order_id": order_id, "project_id": project_id, "file_id": file_id, "plate": plate, "copy": copy, "planned_start": start})
    return out


def _parse_project_images(entries, project_ids: set) -> list:
    if entries in (None, []):
        return []
    if not isinstance(entries, list) or len(entries) > MAX_ROWS:
        raise _row_error("project_images", 1, Localized("backup.bad_section", section=L("backup.s.project_images")))
    items, covers, chosen = [], set(), {}
    for n, entry in enumerate(entries, 1):
        try:
            if not isinstance(entry, dict) or entry.get("kind") not in ("source", "generated"):
                raise Localized("backup.bad_row_type")
            project_id = _uuid(entry.get("project_id"), "project_images")
            if project_id not in project_ids:
                raise Localized("backup.bad_row_type")
            variant = entry.get("variant")
            if entry["kind"] == "generated" and variant not in ai_images.VARIANTS:
                raise Localized("backup.bad_row_type")
            purpose = entry.get("purpose") if entry["kind"] == "generated" else None     # a picture of before the purposes has none
            if purpose is not None and (not isinstance(purpose, str) or purpose not in ai_images.PURPOSES):
                raise Localized("backup.bad_row_type")
            try:
                content = base64.b64decode(str(entry.get("content_b64", "")), validate=True)
            except (binascii.Error, ValueError):
                raise Localized("backup.bad_file") from None
            content, width, height = ai_images._clean(content)                      # read again, never taken on trust from the file
            is_cover = entry.get("is_cover") is True and project_id not in covers
            # which pictures go to the image model: as kept, at most the number there is room for; a file of before the choice
            # existed has none marked, and the first picture is then the one that is sent (`ai_images._sent`)
            selected = entry["kind"] == "source" and entry.get("selected") is True and chosen.get(project_id, 0) < ai_images.MAX_SELECTED
            if selected:
                chosen[project_id] = chosen.get(project_id, 0) + 1
            origin = entry.get("origin", "photo") if entry["kind"] == "source" else "photo"      # a file of before the 3D view has photos only
            model_ref = str(entry.get("model_ref") or "") if entry["kind"] == "source" and origin == "model" else ""
            if origin not in ai_images.ORIGINS or (model_ref and not ai_images.MODEL_REF.match(model_ref)):
                raise Localized("backup.bad_row_type")
            if is_cover:
                covers.add(project_id)
            items.append({"project_id": project_id, "kind": entry["kind"], "variant": variant if entry["kind"] == "generated" else None, "purpose": purpose, "origin": origin, "model_ref": model_ref, "selected": selected,
                          "is_cover": is_cover, "created_at": _when(entry.get("created_at")), "content": content, "width": width, "height": height})
        except (ApiError, Localized) as exc:
            raise _row_error("project_images", n, exc) from None
    return items


def _price(value, maximum, *, positive=False):
    """A price or a rate from a file, checked as when it is typed (`ai_images._number`); None when it is empty."""
    return ai_images._number(value, "price", maximum=maximum, positive=positive)


def _parse_ai_settings(entry):
    if entry in (None, {}):
        return None
    if not isinstance(entry, dict) or entry.get("quality") not in ai_images.QUALITIES or not ai_images.MODEL.match(str(entry.get("model", ""))):
        raise _row_error("ai_image_settings", 1, Localized("backup.bad_row_type"))
    parsed = {"model": entry["model"], "quality": entry["quality"]}
    if "prices" in entry or "usd_eur" in entry:                       # absent in an older file: what is there stays
        try:
            prices = entry.get("prices") if isinstance(entry.get("prices"), dict) else {}
            parsed["prices"] = {k: _price(prices.get(k), ai_images.MAX_PRICE) for k in ai_images.PRICE_KEYS}
            parsed["usd_eur"] = _price(entry.get("usd_eur"), ai_images.MAX_RATE, positive=True)
        except ApiError as exc:
            raise _row_error("ai_image_settings", 1, exc) from None
    return parsed


def _export_invoice_imports(conn) -> list:
    """Every import of a Bambu Lab invoice with its lines (`filament_library`, `invoice_imports`): the record the owner checks an invoice against."""
    lines: dict = {}
    for row in conn.execute("SELECT * FROM invoice_import_lines ORDER BY import_id, position").fetchall():
        lines.setdefault(row["import_id"], []).append({k: v for k, v in _serialise(row).items() if k not in ("id", "import_id")})
    return [{**{k: v for k, v in _serialise(row).items() if k != "id"}, "lines": lines.get(row["id"], [])}
            for row in conn.execute("SELECT * FROM invoice_imports ORDER BY imported_at, id").fetchall()]


MAX_IMPORTS = 5000                      # the imports of a backup (an invoice has at most `bambu_invoice.MAX_LINES` lines)


def _parse_invoice_import_line(entry, position: int) -> dict:
    """One line of an import, checked as it is written: the filament as the library would take it, whole counts, prices in range, what happened in the library."""
    if not isinstance(entry, dict):
        raise Localized("backup.bad_row_type")
    fields = RESOURCES["filament-library"][1]
    values = _validated(fields, {k: entry.get(k) for k in ("brand", "product_type", "material", "colour", "filament_id", "sku", "barcode", "refill", "roll_weight_g",
                                                          "diameter_mm")}, partial=False)
    if entry.get("library") not in ("added", "updated", "unchanged", "skipped"):
        raise Localized("backup.bad_row_type")
    return {"position": position, **{k: values[k] for k in ("brand", "product_type", "material", "colour", "filament_id", "sku", "barcode", "refill", "roll_weight_g",
                                                          "diameter_mm")},
            "quantity": filament_library._count(entry.get("quantity"), 9999), "rolls_added": filament_library._count(entry.get("rolls_added"), BULK_MAX_ROLLS),
            "paid_price": filament_library._amount(entry.get("paid_price")), "list_price": filament_library._amount(entry.get("list_price")), "library": entry["library"]}


def _parse_invoice_imports(entries) -> list:
    """The record of what the invoices that were read in brought, absent in an older file: each import and each line is checked as it is written, the total of
    rolls is worked out from the lines, and a bad one refuses the file with its place in it."""
    if entries in (None, []):
        return []
    if not isinstance(entries, list) or len(entries) > MAX_IMPORTS:
        raise _row_error("invoice_imports", 1, Localized("backup.bad_row_type"))
    out = []
    for n, entry in enumerate(entries, 1):
        try:
            if not isinstance(entry, dict) or not isinstance(entry.get("lines"), list) or len(entry["lines"]) > bambu_invoice.MAX_LINES:
                raise Localized("backup.bad_row_type")
            meta = filament_library._invoice_meta({**entry, "total": entry.get("invoice_total")})
            lines = [_parse_invoice_import_line(line, position) for position, line in enumerate(entry["lines"], 1)]
            out.append({"header": {"invoice_number": meta["invoice_number"], "order_number": meta["order_number"], "invoice_date": meta["invoice_date"],
                                   "invoice_total": meta["invoice_total"], "lines_total": meta["lines_total"], "rolls_added": sum(l["rolls_added"] for l in lines),
                                   "imported_at": _when(entry.get("imported_at"), datetime.now(timezone.utc))}, "lines": lines})
        except (ApiError, Localized) as exc:
            raise _row_error("invoice_imports", n, exc) from None
    return out


def _parse_image_text_presets(entries) -> list:
    """The standard texts of the picture form, absent in an older file: each is checked as when it is kept (`ai_images.preset_text`, so the same limits as
    the field), the same text twice in a field is kept once, and a field has at most `PRESETS_MAX` of them."""
    if entries in (None, []):
        return []
    if not isinstance(entries, list) or len(entries) > ai_images.PRESETS_MAX * len(ai_images.PRESET_FIELDS):
        raise _row_error("image_text_presets", 1, Localized("backup.bad_row_type"))
    rows, seen = [], set()
    for n, entry in enumerate(entries, 1):
        try:
            if not isinstance(entry, dict):
                raise Localized("backup.bad_row_type")
            field = entry.get("field")
            body = ai_images.preset_text(field, entry.get("text"))
            if (field, body) in seen:
                continue
            seen.add((field, body))
            rows.append({"field": field, "body": body})
        except (ApiError, Localized) as exc:
            raise _row_error("image_text_presets", n, exc) from None
    if any(sum(1 for r in rows if r["field"] == field) > ai_images.PRESETS_MAX for field in ai_images.PRESET_FIELDS):
        raise _row_error("image_text_presets", 1, Localized("backup.bad_row_type"))
    return rows


def _parse_ai_usage(entries, project_ids: set) -> list:
    """What the pictures cost, absent in an older file: every row is checked as it is written (whole counts, prices and a rate in range, a purpose and a variant the app knows).
    A row keeps its calculation only if that is in the file; its number and name are kept either way."""
    if entries in (None, []):
        return []
    if not isinstance(entries, list) or len(entries) > MAX_USAGE_ROWS:
        raise _row_error("ai_image_usage", 1, Localized("backup.bad_row_type"))
    rows = []
    for n, entry in enumerate(entries, 1):
        try:
            if not isinstance(entry, dict):
                raise Localized("backup.bad_row_type")
            project = _uuid(entry["project_id"], "ai_image_usage") if entry.get("project_id") else None
            counts = {k: ai_images._count(entry.get(k)) for k in ("input_text_tokens", "input_image_tokens", "output_tokens")}
            number, name = entry.get("project_number"), entry.get("project_name")
            if (None in counts.values() or entry.get("variant") not in ai_images.VARIANTS or not isinstance(entry.get("reported"), bool)
                    or (entry.get("purpose") is not None and entry.get("purpose") not in ai_images.PURPOSES)
                    or entry.get("quality") not in ai_images.QUALITIES or not ai_images.MODEL.match(str(entry.get("model", "")))
                    or not (number is None or (isinstance(number, int) and not isinstance(number, bool) and 0 <= number <= 10**9))
                    or not (name is None or (isinstance(name, str) and len(name) <= 200))):
                raise Localized("backup.bad_row_type")
            rows.append({"created_at": _when(entry.get("created_at"), datetime.now(timezone.utc)), "batch_id": _uuid(entry.get("batch_id"), "ai_image_usage"),
                         "project_id": project if project in project_ids else None, "project_number": number, "project_name": name, "purpose": entry.get("purpose"),
                         "variant": entry["variant"], "model": entry["model"], "quality": entry["quality"], "reported": entry["reported"], **counts,
                         **{k: _price(entry.get(k), ai_images.MAX_PRICE) for k in ("price_text_in", "price_image_in", "price_image_out")},
                         "usd_eur": _price(entry.get("usd_eur"), ai_images.MAX_RATE, positive=True)})
        except (ApiError, Localized, KeyError) as exc:
            raise _row_error("ai_image_usage", n, exc if not isinstance(exc, KeyError) else Localized("backup.bad_row_type")) from None
    return rows


def _parse_listings(entries, project_ids: set) -> list:
    """What the models are offered for sale as, with their photos: absent in an older file. One per model, of a model that is in the file;
    the fields are checked as when they are typed and every photo is read again like an upload."""
    if entries in (None, []):
        return []
    if not isinstance(entries, list) or len(entries) > MAX_ROWS:
        raise _row_error("listings", 1, Localized("backup.bad_section", section=L("backup.s.listings")))
    items, seen = [], set()
    for n, entry in enumerate(entries, 1):
        try:
            if not isinstance(entry, dict):
                raise Localized("backup.bad_row_type")
            project_id = _uuid(entry.get("project_id"), "listings")
            photos = entry.get("photos") or []
            if project_id not in project_ids or project_id in seen or not isinstance(photos, list) or len(photos) > listings.MAX_PHOTOS:
                raise Localized("backup.bad_row_type")
            seen.add(project_id)
            cleaned = []
            for encoded in photos:
                try:
                    content = base64.b64decode(str(encoded), validate=True)
                except (binascii.Error, ValueError):
                    raise Localized("backup.bad_file") from None
                cleaned.append(listings.clean(content))                              # read again, never taken on trust from the file
            items.append({"project_id": project_id, "fields": listings.fields(entry), "photos": cleaned,
                          "created_at": _when(entry.get("created_at")), "updated_at": _when(entry.get("updated_at"))})
        except (ApiError, Localized) as exc:
            raise _row_error("listings", n, exc) from None
    return items


def _parse_packaging_images(entries, packaging_ids: set) -> list:
    """The pictures of packaging items: absent in an older file. One per item, of an item that is in the file, read again like an upload."""
    if entries in (None, []):
        return []
    if not isinstance(entries, list) or len(entries) > MAX_ROWS:
        raise _row_error("packaging_images", 1, Localized("backup.bad_section", section=L("backup.s.packaging_images")))
    items, seen = [], set()
    for n, entry in enumerate(entries, 1):
        try:
            if not isinstance(entry, dict):
                raise Localized("backup.bad_row_type")
            packaging_id = _uuid(entry.get("packaging_id"), "packaging_images")
            if packaging_id not in packaging_ids or packaging_id in seen:
                raise Localized("backup.bad_row_type")
            seen.add(packaging_id)
            try:
                content = base64.b64decode(str(entry.get("content_b64", "")), validate=True)
            except (binascii.Error, ValueError):
                raise Localized("backup.bad_file") from None
            content, width, height = packaging_images.clean(content)                # read again, never taken on trust from the file
            items.append({"packaging_id": packaging_id, "content": content, "width": width, "height": height})
        except (ApiError, Localized) as exc:
            raise _row_error("packaging_images", n, exc) from None
    return items


def _parse_logo(entry):
    if entry in (None, {}):
        return None
    try:
        if not isinstance(entry, dict):
            raise Localized("backup.bad_row_type")
        try:
            content = base64.b64decode(str(entry.get("content_b64", "")), validate=True)
        except (binascii.Error, ValueError):
            raise Localized("backup.bad_file") from None
        try:
            kind, width, height = invoice_logo.inspect(content)                 # read again, never taken on trust from the file
        except invoice_logo.LogoError as exc:
            raise Localized(exc.key) from None
        return {"filename": invoice_logo.clean_filename(entry.get("filename"), kind), "kind": kind, "content": content, "width": width, "height": height}
    except (ApiError, Localized) as exc:
        raise _row_error("logo", 1, exc) from None


def _parse_template(entry):
    if entry in (None, {}):
        return None
    try:
        if not isinstance(entry, dict) or entry.get("kind") not in ("docx", "pdf"):
            raise Localized("backup.bad_row_type")
        try:
            content = base64.b64decode(str(entry.get("content_b64", "")), validate=True)
        except (binascii.Error, ValueError):
            raise Localized("backup.bad_file") from None
        try:
            invoice_template.validate(entry["kind"], content)
        except invoice_docs.InvoiceError as exc:
            raise Localized(exc.key, **exc.params) from None
        margins = [invoice_template._margin(label, entry.get(key), default) for label, key, default in
                   (("f.margin_top", "margin_top_mm", invoice_template.DEFAULT_TOP_MM), ("f.margin_bottom", "margin_bottom_mm", invoice_template.DEFAULT_BOTTOM_MM))]
        return {"filename": invoice_template.clean_filename(entry.get("filename"), entry["kind"]), "kind": entry["kind"], "content": content,
                "top": margins[0], "bottom": margins[1]}
    except (ApiError, Localized) as exc:
        raise _row_error("template", 1, exc) from None


def _read_member(archive: zipfile.ZipFile, name: str, limit: int) -> bytes:
    """One file out of the ZIP, never more than `limit` bytes: what the ZIP says it unpacks to is not taken on trust."""
    try:
        info = archive.getinfo(name)
    except KeyError:
        raise Localized("backup.missing_file", name=name[:120]) from None
    if info.file_size > limit:
        raise Localized("backup.bad_file")
    try:
        with archive.open(info) as handle:
            data = handle.read(limit + 1)
    except (zipfile.BadZipFile, zlib.error, NotImplementedError, RuntimeError, EOFError):
        raise Localized("backup.bad_file") from None
    if len(data) > limit:
        raise Localized("backup.bad_file")
    return data


def _parse_file(entry, archive=None) -> dict:
    if not isinstance(entry, dict):
        raise Localized("backup.bad_row_type")
    kind = entry.get("kind")
    if kind not in ("stl", "3mf"):
        raise Localized("pf.unsupported")
    member = entry.get("archive_path")
    if member is not None:
        if archive is None or not isinstance(member, str):
            raise Localized("backup.bad_file")
        content = _read_member(archive, member, config().max_upload_mb * 1024 * 1024)      # a model never was bigger than an upload may be
    else:
        try:
            content = base64.b64decode(str(entry.get("content_b64", "")), validate=True)
        except (binascii.Error, ValueError):
            raise Localized("backup.bad_file") from None
    if not content:
        raise Localized("files.empty")
    digest = hashlib.sha256(content).hexdigest()
    if entry.get("sha256") and entry["sha256"] != digest:
        raise Localized("backup.bad_file")                          # damaged or edited: the checksum no longer fits
    filename = re.sub(r"[\\/\x00-\x1f]", "_", os.path.basename(str(entry.get("filename") or f"model.{kind}").replace("\\", "/")))[:200]
    tmp = Path(config().upload_dir)
    tmp.mkdir(parents=True, exist_ok=True)
    tmp = tmp / f".tmp-{uuid.uuid4().hex}"
    try:
        tmp.write_bytes(content)
        analysis = printfile.analyze(tmp, f".{kind}")              # read again, never taken on trust from the file
    finally:
        tmp.unlink(missing_ok=True)
    return {"id": str(_uuid(entry.get("id") or uuid.uuid4(), "files")), "filename": filename or f"model.{kind}", "kind": kind,
            "member": member, "content": content if member is None else None,       # from the ZIP it is read again when written: not all the models in memory at once
            "size": len(content), "sha256": digest, "analysis": analysis, "created_at": _when(entry.get("created_at"))}


def _summary(plan: dict) -> dict:
    return {"printers": len(plan["sections"]["printers"][1]), "tariffs": len(plan["sections"]["tariffs"][1]),
            "packaging": len(plan["sections"]["packaging"][1]),
            "parts": len(plan["sections"]["parts"][1]), "accessories": len(plan["sections"]["accessories"][1]), "spools": len(plan["sections"]["spools"][1]),
            "library": len(plan["sections"]["filament_library"][1]),
            "projects": len(plan["projects"]), "files": len(plan["files"]), "preferences": len(plan["preferences"]),
            "orders": len(plan["orders"]), "customers": len(plan["customers"]), "template": 1 if plan["template"] else 0, "logo": 1 if plan["logo"] else 0,
            "images": len(plan["project_images"])}


def _insert(conn, table: str, values: dict) -> None:
    columns = list(values)
    conn.execute(f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({', '.join(['%s'] * len(columns))})",
                 tuple(values.values()))


def _restart_numbers(conn, name: str, highest: int) -> None:
    """The numbers carry on after the highest one restored (`db.next_number`)."""
    conn.execute("INSERT INTO counters (name, last) VALUES (%s, %s) ON CONFLICT (name) DO UPDATE SET last = excluded.last", (name, highest))


def _restore_orders(conn, items: list) -> None:
    for item in items:
        v = item["values"]
        columns = {"id": item["id"], "number": item["number"], "customer_id": item["customer_id"], "invoice_number": item["invoice_number"],
                   "invoice_date": item["invoice_date"],
                   **{f: v[f] for f in orders.ORDER_FIELDS}}
        for key in ("created_at", "updated_at"):
            if item[key]:
                columns[key] = item[key]
        _insert(conn, "orders", columns)
        orders._write_lines(conn, item["id"], v["lines"])
    _restart_numbers(conn, "order", max((i["number"] for i in items), default=0))
    counters: dict[int, int] = {}
    for item in items:                                              # the next invoice number carries on after the highest one restored
        found = re.fullmatch(r"(\d{4})-(\d+)", item["invoice_number"] or "")
        if found:
            year, last = int(found.group(1)), int(found.group(2))
            counters[year] = max(counters.get(year, 0), last)
    for year, last in counters.items():
        conn.execute("INSERT INTO invoice_counters (year, last) VALUES (%s, %s)", (year, last))


# --- staging: a backup is sent once, checked, and restored from the server's disk after the owner confirmed ------

def _upload_dir() -> Path:
    path = Path(config().upload_dir)
    path.mkdir(parents=True, exist_ok=True)
    return path


def _staged(token) -> Path:
    if not isinstance(token, str) or not re.fullmatch(r"[0-9a-f]{32}", token):
        raise ApiError(400, "backup.expired")
    path = _upload_dir() / f"{STAGE_PREFIX}{token}"
    if not path.is_file():
        raise ApiError(400, "backup.expired")
    return path


def _clear_old_stages() -> None:
    for path in _upload_dir().glob(f"{STAGE_PREFIX}*"):
        try:
            if time.time() - path.stat().st_mtime > STAGE_TTL_SECONDS:
                path.unlink(missing_ok=True)
        except OSError:
            pass


def _open_backup(path: Path):
    """The data of a staged backup: a ZIP (backup.json and the models) or a plain JSON file. Resolves (document, archive or None)."""
    with path.open("rb") as handle:
        magic = handle.read(4)
    if magic == ZIP_MAGIC:
        try:
            archive = zipfile.ZipFile(path)
        except zipfile.BadZipFile:
            raise ApiError(400, "backup.bad_zip") from None
        try:
            doc = json.loads(_read_member(archive, ARCHIVE_JSON, MAX_JSON_BYTES))
        except Localized:
            archive.close()
            raise ApiError(400, "backup.not_backup") from None
        except ValueError:
            archive.close()
            raise ApiError(400, "backup.not_json") from None
        return doc, archive
    try:
        return json.loads(path.read_bytes()), None
    except ValueError:                                              # includes a file that is not text at all
        raise ApiError(400, "backup.not_json") from None


def _summary_of(doc, plan: dict) -> dict:
    doc = doc if isinstance(doc, dict) else {}
    return {**_summary(plan), "app_version": str(doc.get("app_version", ""))[:40],
            "created_at": str(doc.get("created_at", ""))[:40], "includes_files": bool(plan["files"])}


@bp.post("/stage")
def stage():
    """Takes the backup (the raw request body: a ZIP or a JSON file), keeps it on the server's disk and checks all of it.
    The answer says what would come back and gives the token that /restore needs. Nothing in the database changes."""
    request.max_content_length = MAX_STAGE_BYTES
    token, path = _new_stage()
    try:
        with path.open("wb") as handle:
            while True:
                chunk = request.stream.read(1024 * 1024)
                if not chunk:
                    break
                handle.write(chunk)
    except Exception as exc:                                        # werkzeug raises its own error when the limit is passed
        path.unlink(missing_ok=True)
        if getattr(exc, "code", None) == 413:
            raise ApiError(413, "backup.too_large", mb=MAX_STAGE_BYTES // 1024 ** 2) from None
        raise
    return jsonify(_checked_stage(token, path))


def stage_copy(source: Path) -> dict:
    """A backup that is already on the server (an automatic one, `auto_backup.py`), staged like an uploaded one: checked the same way, and
    restored by the same job. The job removes its staged file, so it gets a copy and the original stays where it is."""
    token, path = _new_stage()
    try:
        shutil.copyfile(source, path)
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return _checked_stage(token, path)


def _new_stage() -> tuple[str, Path]:
    _clear_old_stages()
    token = uuid.uuid4().hex
    return token, _upload_dir() / f"{STAGE_PREFIX}{token}"


def _checked_stage(token: str, path: Path) -> dict:
    """Checks all of a staged backup; the answer says what would come back. A file that is refused is not kept."""
    archive = None
    try:
        doc, archive = _open_backup(path)
        summary = _summary_of(doc, _parse(doc, archive))
    except Exception:
        path.unlink(missing_ok=True)
        raise
    finally:
        if archive:
            archive.close()
    return {"ok": True, "token": token, "summary": summary}


@bp.delete("/stage/<token>")
def unstage(token):
    """The owner changed their mind after the check."""
    try:
        _staged(token).unlink(missing_ok=True)
    except ApiError:
        pass
    return jsonify({"ok": True})


@bp.post("/restore")
def restore():
    """The backup as the JSON body, done within this request. The screen uses stage + jobs instead (a restore that survives leaving the page)."""
    doc = json_body()
    plan = _parse(doc)
    summary = _summary_of(doc, plan)
    if request.args.get("dry_run") == "1":
        return jsonify({"ok": True, "dry_run": True, "summary": summary})
    _write(plan, None, g.user_id)
    stock_changed()                                                   # the restored shelf and thresholds may already be low
    return jsonify({"ok": True, "dry_run": False, "summary": summary})


# --- the restore as a background job -------------------------------------------------------------------------------


def _job_json(row) -> dict:
    message = render(L(row["error_key"], **row["error_params"]), request_language()) if row["error_key"] else None
    return {"id": str(row["id"]), "status": row["status"], "phase": row["phase"], "step": row["step"], "steps": row["steps"],
            "message": message, "summary": row["summary"],
            "checking_seconds": row["checking_seconds"], "replacing_seconds": row["replacing_seconds"], "started_at": row["created_at"].isoformat(),
            "finished_at": row["finished_at"].isoformat() if row["finished_at"] else None}


def _recover(conn) -> None:
    """Give up on a restore that has not moved for a while: its thread died with its container. The swap is one transaction, so nothing changed."""
    conn.execute("UPDATE backup_jobs SET status = 'failed', error_key = 'backup.err_interrupted', finished_at = now(), updated_at = now() "
                 "WHERE status = 'running' AND updated_at < %s", (datetime.now(timezone.utc) - timedelta(minutes=STALE_MINUTES),))


def _progress(job_id, phase: str, step: int, steps: int) -> None:
    with pool().connection() as conn:
        conn.execute("UPDATE backup_jobs SET phase = %s, step = %s, steps = %s, updated_at = now() WHERE id = %s AND status = 'running'",
                     (phase, step, steps, job_id))


@bp.get("/jobs/latest")
def latest_job():
    """The restore that is running, or the last one that finished and has not been dismissed. The screen polls this."""
    with pool().connection() as conn:
        _recover(conn)
        row = conn.execute("SELECT * FROM backup_jobs ORDER BY created_at DESC LIMIT 1").fetchone()
    return jsonify({"job": _job_json(row) if row else None})


@bp.post("/jobs")
def start_job():
    """Restore the staged backup in the background and answer at once. From here on nothing depends on this browser: leaving the page does not stop it."""
    staged = _staged(json_body().get("token"))
    with pool().connection() as conn:
        _recover(conn)                                                   # (the transaction holds the write lock: two clicks never start two restores)
        if conn.execute("SELECT 1 FROM backup_jobs WHERE status = 'running'").fetchone():
            raise ApiError(409, "backup.busy")
        conn.execute("DELETE FROM backup_jobs")                          # the last one is dismissed by starting the next
        row = conn.execute("INSERT INTO backup_jobs DEFAULT VALUES RETURNING *").fetchone()
    _start(current_app._get_current_object(), row["id"], staged.name[len(STAGE_PREFIX):], g.user_id, request_language())
    return jsonify({"job": _job_json(row)}), 202


@bp.delete("/jobs/<uuid:job_id>")
def dismiss_job(job_id):
    with pool().connection() as conn:
        conn.execute("DELETE FROM backup_jobs WHERE id = %s AND status <> 'running'", (job_id,))
    return jsonify({"ok": True})


def _start(app, job_id, token, user_id, lang):
    """Restore in a thread of this web worker (tests replace this to run it on the spot)."""
    thread = threading.Thread(target=_run_restore, args=(app, job_id, token, user_id, lang), name="backup-restore", daemon=True)
    thread.start()
    return thread


def _run_restore(app, job_id, token, user_id, lang) -> None:
    with app.app_context():
        staged = _upload_dir() / f"{STAGE_PREFIX}{token}"
        archive = None
        try:
            began = time.monotonic()
            doc, archive = _open_backup(staged)
            plan = _parse(doc, archive, progress=lambda n, total: _progress(job_id, "checking", n, total))
            summary = _summary_of(doc, plan)
            checked = round(time.monotonic() - began, 1)
            with pool().connection() as conn:
                conn.execute("UPDATE backup_jobs SET checking_seconds = %s WHERE id = %s", (checked, job_id))
            _write(plan, archive, user_id, progress=lambda n, total: _progress(job_id, "replacing", n, total), job=(job_id, summary, len(plan["files"])))
            log.info("restore %s: checked in %.1fs, replaced in %.1fs (%s print files)", job_id, checked, time.monotonic() - began - checked, len(plan["files"]))
            try:
                stock_changed()
            except Exception:
                log.exception("low-stock check after a restore failed")
        except Exception as exc:
            known = isinstance(exc, (ApiError, Localized))
            if not known:
                log.exception("restore %s failed", job_id)
            reason = render(exc.msg if known else L("backup.err_unexpected"), lang)
            try:
                with pool().connection() as conn:
                    conn.execute("UPDATE backup_jobs SET status = 'failed', error_key = 'backup.failed', error_params = %s::jsonb, finished_at = now(), "
                                 "updated_at = now() WHERE id = %s", (json.dumps({"reason": reason}), job_id))
            except Exception:
                log.exception("could not mark restore %s as failed", job_id)
        finally:
            if archive:
                archive.close()
            staged.unlink(missing_ok=True)


def _write(plan: dict, archive, user_id, progress=None, job=None) -> None:
    """Swap the plan in, all or nothing. `job` = (id, summary, steps): the job is marked done in the same transaction as the swap."""
    upload_dir = Path(config().upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)
    written, old_files, file_rows = [], [], []
    started = time.monotonic()
    try:
        for n, item in enumerate(plan["files"], 1):                  # the slow part, before the swap: the database is locked for the swap only
            if progress:
                progress(n, len(plan["files"]))
            stored = f"{uuid.uuid4().hex}.{item['kind']}"
            (upload_dir / stored).write_bytes(item["content"] if item["member"] is None else _read_member(archive, item["member"], item["size"]))
            written.append(upload_dir / stored)
            file_rows.append({"id": item["id"], "filename": item["filename"], "kind": item["kind"], "size_bytes": item["size"], "sha256": item["sha256"],
                              "stored_name": stored, "analysis": json.dumps(item["analysis"]),
                              **({"created_at": item["created_at"]} if item["created_at"] else {})})
        with pool().connection() as conn:
            conn.execute("DELETE FROM projects")
            conn.execute("DELETE FROM orders")
            conn.execute("DELETE FROM customers")
            conn.execute("DELETE FROM invoice_counters")
            for table in ("invoice_template", "invoice_logo"):
                replaced = conn.execute(f"DELETE FROM {table} RETURNING stored_name").fetchone()
                if replaced and replaced["stored_name"]:                       # a file an earlier release left under UPLOAD_DIR
                    old_files.append(replaced["stored_name"])
            for table in ("filament_spools", "filament_groups", "filament_library", "packaging_items", "part_items", "accessory_items", "energy_tariffs", "printers"):
                conn.execute(f"DELETE FROM {table}")
            group_ids = {name.lower(): conn.execute("INSERT INTO filament_groups (name) VALUES (%s) RETURNING id", (name,)).fetchone()["id"]
                         for name in plan["groups"]}                          # before the rolls, which name them
            if plan["files"]:
                old_files += [r["stored_name"] for r in conn.execute("DELETE FROM print_files RETURNING stored_name").fetchall()]
                for row in file_rows:
                    _insert(conn, "print_files", row)
            for _key, (table, items) in plan["sections"].items():
                for item in items:
                    values = {"id": item["id"], **item["values"]}
                    if item.get("stock") is not None:
                        values["stock"] = item["stock"]
                    if table == "filament_spools" and item["group"]:
                        values["group_id"] = group_ids[item["group"].lower()]
                    if item["created_at"]:
                        values["created_at"] = item["created_at"]
                    _insert(conn, table, values)
            existing_files = {str(r["id"]) for r in conn.execute("SELECT id FROM print_files").fetchall()}
            for item in plan["projects"]:
                f = item["fields"]
                calc_files = [c for c in f["calc_files"] if c in existing_files]       # a file that is not here is let go
                file_id = calc_files[0] if calc_files else None
                values = {"id": item["id"], "number": item["number"], "name": f["name"], "notes": f["notes"], "object_description": f["object_description"],
                          "image_text": json.dumps(item["image_text"]), "margin_pct": f["margin_pct"],
                          "vat_pct": f["vat_pct"], "price_rounding": f["price_rounding"], "data": json.dumps(f["data"]),
                          "totals": json.dumps(f["totals"]), "source_url": f["source_url"], "links": json.dumps(f["links"]), "file_refs": json.dumps(f["file_refs"] or []),
                          "file_id": file_id, "calc_files": json.dumps(calc_files),
                          "models": json.dumps([m for m in f["models"] if m["file_id"] in existing_files]),      # like file_id: a missing file is let go
                          "stock_booked_at": item["stock_booked_at"]}
                if item["created_at"]:
                    values["created_at"] = item["created_at"]
                    values["updated_at"] = item["updated_at"] or item["created_at"]
                _insert(conn, "projects", values)
            for img in plan["project_images"]:
                conn.execute("INSERT INTO project_images (project_id, kind, origin, model_ref, selected, variant, purpose, mime, content, width_px, height_px, is_cover"
                             + (", created_at" if img["created_at"] else "") + ") VALUES (%s, %s, %s, %s, %s, %s, %s, 'image/jpeg', %s, %s, %s, %s"
                             + (", %s" if img["created_at"] else "") + ")",
                             (img["project_id"], img["kind"], img["origin"], img["model_ref"], img["selected"], img["variant"], img["purpose"], img["content"], img["width"], img["height"], img["is_cover"],
                              *([img["created_at"]] if img["created_at"] else [])))
            for item in plan["listings"]:                           # the models they belong to were put back above
                f = item["fields"]
                values = {"project_id": item["project_id"], "title": f["title"], "description": f["description"], "price": f["price"], "ean": f["ean"]}
                if item["created_at"]:
                    values["created_at"] = item["created_at"]
                    values["updated_at"] = item["updated_at"] or item["created_at"]
                _insert(conn, "listings", values)
                for content, width, height in item["photos"]:
                    listings.add_photo(conn, item["project_id"], content, width, height)
            for img in plan["packaging_images"]:                    # the items they belong to were put back above
                packaging_images.store(conn, img["packaging_id"], img["content"], img["width"], img["height"])
            if plan["ai_settings"]:                                 # model, quality, prices and rate; the API key stays where it is
                conn.execute("INSERT INTO ai_image_settings (id, model, quality) VALUES (true, %s, %s) "
                             "ON CONFLICT (id) DO UPDATE SET model = EXCLUDED.model, quality = EXCLUDED.quality, updated_at = now()",
                             (plan["ai_settings"]["model"], plan["ai_settings"]["quality"]))
                if "prices" in plan["ai_settings"]:
                    price = plan["ai_settings"]["prices"]
                    conn.execute("UPDATE ai_image_settings SET price_text_in = %s, price_image_in = %s, price_image_out = %s, usd_eur = %s",
                                 (price["text_in"], price["image_in"], price["image_out"], plan["ai_settings"]["usd_eur"]))
            conn.execute("DELETE FROM invoice_import_lines")        # what the invoices brought: the file's record replaces the one there (a file from before it has none)
            conn.execute("DELETE FROM invoice_imports")
            for item in plan["invoice_imports"]:
                head = item["header"]
                import_id = conn.execute(f"INSERT INTO invoice_imports ({', '.join(head)}) VALUES ({', '.join(['%s'] * len(head))}) RETURNING id",
                                         tuple(head.values())).fetchone()["id"]
                for line in item["lines"]:
                    _insert(conn, "invoice_import_lines", {"import_id": import_id, **line})
            conn.execute("DELETE FROM image_text_presets")          # the standard texts too: the file's list replaces the one there
            for preset in plan["image_text_presets"]:
                _insert(conn, "image_text_presets", preset)
            conn.execute("DELETE FROM ai_image_usage")              # what is in the file replaces what is there, as everything else does
            for usage in plan["ai_usage"]:
                _insert(conn, "ai_image_usage", usage)
            _restart_numbers(conn, "project", max((p["number"] for p in plan["projects"]), default=0))
            for c in plan["customers"]:
                _insert(conn, "customers", {"id": c["id"], **c["values"], **({"created_at": c["created_at"]} if c["created_at"] else {}),
                                            **({"updated_at": c["updated_at"]} if c["updated_at"] else {})})
            _restore_orders(conn, plan["orders"])
            for pdf in plan["invoice_pdfs"]:
                conn.execute("INSERT INTO invoice_pdfs (order_id, invoice_number, content, size_bytes) VALUES (%s, %s, %s, %s)",
                             (pdf["order_id"], pdf["invoice_number"], pdf["content"], len(pdf["content"])))
            for booked in plan["stock_bookings"]:                    # (the old ones went with their orders too)
                conn.execute("INSERT INTO stock_bookings (order_id, kind, item_id, quantity) VALUES (%s, %s, %s, %s)",
                             (booked["order_id"], booked["kind"], str(booked["item_id"]), booked["quantity"]))
            for kept in plan["order_carrier_labels"]:                # (the old ones went with their orders: `DELETE FROM orders` cascades)
                conn.execute("INSERT INTO order_carrier_labels (order_id, filename, content, size_bytes) VALUES (%s, %s, %s, %s)",
                             (kept["order_id"], kept["filename"], kept["content"], len(kept["content"])))
            for kept in plan["print_plan"]:
                conn.execute("INSERT INTO print_plan (order_id, project_id, file_id, plate, copy, planned_start) VALUES (%s, %s, %s, %s, %s, %s)",
                             (kept["order_id"], kept["project_id"], kept["file_id"], kept["plate"], kept["copy"], kept["planned_start"]))
            if plan["template"]:
                t = plan["template"]
                invoice_template.replace(conn, filename=t["filename"], kind=t["kind"], content=t["content"], top=t["top"], bottom=t["bottom"])
            if plan["logo"]:
                lg = plan["logo"]
                invoice_logo.replace(conn, filename=lg["filename"], kind=lg["kind"], content=lg["content"], width=lg["width"], height=lg["height"])
            own, business = preferences.split(plan["preferences"])
            conn.execute("UPDATE users SET preferences = %s::jsonb WHERE id = %s", (json.dumps(own), user_id))     # the person who restores
            preferences.replace_shared(conn, business)
            if job:
                conn.execute("UPDATE backup_jobs SET status = 'done', phase = 'done', step = %s, steps = %s, summary = %s::jsonb, replacing_seconds = %s, "
                             "finished_at = now(), updated_at = now() WHERE id = %s", (job[2], job[2], json.dumps(job[1]), round(time.monotonic() - started, 1), job[0]))
    except Exception:
        for path in written:                                          # nothing was swapped in: take the new files out again
            path.unlink(missing_ok=True)
        raise
    for name in old_files:                                            # swapped in: the replaced files can go
        (upload_dir / name).unlink(missing_ok=True)
