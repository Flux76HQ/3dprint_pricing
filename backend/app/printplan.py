"""The print planning: every build plate that still has to be printed for the orders that are in progress, with its print time, and the date and
time the person plans to start it on.

* What is listed is read, never stored: of each **order in progress** (`in_behandeling`), every line that is made from a model (a calculation; a
  delivery fee, a packaging line or an optional line is not printed), and of each such model the build plates of the print files its filament is worked
  out from (`projects.calc_files`, else `file_id`). A plate has the print time the slicer predicted (`analysis.plates[].hours`); a line of 3 pieces prints
  that plate 3 times, so its time is `hours x quantity` (the same model on two lines of an order counts as one, with the quantities added).
* What cannot be read is **listed all the same, with `hours` empty** and a reason (`unknown`): a model without a sliced file (nothing says how long it
  takes), a sliced plate without a time, a model without any print file, and an order without a model line at all. The screen shows a warning on it;
  nothing is guessed from the calculation's hours.
* Only the chosen start is kept (`print_plan`, migration 0032), by what the entry is (order, model, file, plate, copy). The end is start plus time, worked out
  in the browser from the two. An entry that is no longer listed (the order moved on, the file was replaced) keeps its row, which is harmless and comes
  back if the entry does; the row goes with its order.
"""
import json
import math
import uuid
from datetime import datetime

from flask import Blueprint, jsonify

from .db import id_list
from .files import with_details
from .http import ApiError, json_body, login_required, pool

bp = Blueprint("printplan", __name__, url_prefix="/api/print-plan")

IN_PROGRESS = "in_behandeling"
MAX_COPIES = 500                      # a piece of a line is an entry of its own: a typo of 100000 pieces must not make a page of that many rows


@bp.before_request
@login_required
def _guard():
    """Every route here needs a session."""


def _analysis(raw) -> dict:
    return raw if isinstance(raw, dict) else (json.loads(raw) if raw else {})


def _entries_of(project, files: dict) -> list:
    """The plates of one piece of a model: [{file_id, filename, plate, hours, unknown}], one per plate with a time and one `unknown` per file or plate without."""
    ids = [str(i) for i in (project["calc_files"] or [])] or ([str(project["file_id"])] if project["file_id"] else [])
    out = []
    for file_id in ids:
        row = files.get(file_id)
        if row is None:
            continue                                                      # a file that is gone says nothing
        plates = _analysis(row["analysis"]).get("plates") or []
        if not plates:                                                    # an STL or an unsliced 3MF: no time to read
            out.append({"file_id": file_id, "filename": row["filename"], "plate": 0, "hours": None, "unknown": "not_sliced"})
            continue
        for plate in plates:
            hours = plate.get("hours")
            out.append({"file_id": file_id, "filename": row["filename"], "plate": int(plate.get("index") or 0),
                        "plate_name": plate.get("name") or "", "objects": plate.get("objects") or [], "picture": bool(plate.get("picture")),
                        "hours": round(float(hours), 2) if hours else None, "unknown": None if hours else "no_time"})
    return out or [{"file_id": "", "filename": "", "plate": 0, "hours": None, "unknown": "no_file"}]


@bp.get("")
def overview():
    """Everything to print for the orders in progress, in order number, then line, then plate; `planned_start` is the chosen start or `null`."""
    with pool().read() as conn:
        orders = conn.execute("SELECT id, number, subject, customer_name, delivery_date FROM orders WHERE status = %s ORDER BY number", (IN_PROGRESS,)).fetchall()
        lines: dict = {o["id"]: {} for o in orders}
        projects: dict = {}
        files: dict = {}
        plan: dict = {}
        if orders:
            ids = id_list([o["id"] for o in orders])
            for row in conn.execute("SELECT order_id, project_id, quantity FROM order_lines WHERE order_id IN (SELECT value FROM json_each(%s)) "
                                    "AND project_id IS NOT NULL AND NOT optional AND NOT packaging ORDER BY order_id, position", (ids,)).fetchall():
                mine = lines[row["order_id"]]
                mine[str(row["project_id"])] = mine.get(str(row["project_id"]), 0) + row["quantity"]
            wanted = {p for mine in lines.values() for p in mine}
            if wanted:
                for p in conn.execute("SELECT id, number, name, file_id, calc_files FROM projects WHERE id IN (SELECT value FROM json_each(%s))", (id_list(wanted),)).fetchall():
                    projects[str(p["id"])] = p
                names = {str(i) for p in projects.values() for i in (p["calc_files"] or ([p["file_id"]] if p["file_id"] else []))}
                if names:
                    for f in conn.execute("SELECT id, filename, kind, stored_name, analysis FROM print_files WHERE id IN (SELECT value FROM json_each(%s))", (id_list(names),)).fetchall():
                        files[str(f["id"])] = f
            for row in conn.execute("SELECT order_id, project_id, file_id, plate, copy, planned_start FROM print_plan WHERE order_id IN (SELECT value FROM json_each(%s))", (ids,)).fetchall():
                plan[(str(row["order_id"]), row["project_id"], row["file_id"], row["plate"], row["copy"])] = row["planned_start"]
    files = {k: with_details(v) for k, v in files.items()}               # a file stored before the names of the plates were read gets them now, once
    items = []
    for order in orders:
        oid = str(order["id"])
        head = {"order_id": oid, "order_number": order["number"], "order_subject": order["subject"], "customer_name": order["customer_name"],
                "delivery_date": order["delivery_date"].isoformat() if order["delivery_date"] else None}
        entries = []
        for project_id, quantity in lines[order["id"]].items():
            project = projects.get(project_id)
            pieces = min(MAX_COPIES, max(1, math.ceil(quantity)))         # 2 pieces: every plate twice, as two entries
            if project is None:                                           # a calculation that is gone: the line has nothing to print from
                for copy in range(1, pieces + 1):
                    entries.append({"project_id": project_id, "project_name": "", "project_number": None, "quantity": pieces, "copy": copy,
                                    "file_id": "", "filename": "", "plate": 0, "hours": None, "unknown": "no_file"})
                continue
            found = _entries_of(project, files)
            for copy in range(1, pieces + 1):
                for e in found:
                    entries.append({"project_id": project_id, "project_name": project["name"], "project_number": project["number"], "quantity": pieces, "copy": copy, **e})
        if not entries:                                                   # nothing in the order is printed from a model: say so, once
            entries.append({"project_id": "", "project_name": "", "project_number": None, "quantity": 0, "copy": 1, "file_id": "", "filename": "", "plate": 0,
                            "hours": None, "unknown": "no_model"})
        for e in entries:
            items.append({**head, "plate_name": "", "objects": [], "picture": False, **e, "planned_start": plan.get((oid, e["project_id"], e["file_id"], e["plate"], e["copy"]))})
    return jsonify({"items": items})


def _start(value):
    """`2026-12-21T09:30` (or with seconds) as typed in a `datetime-local` field, kept as minutes; `None` / empty clears it."""
    if value in (None, ""):
        return None
    try:
        parsed = datetime.fromisoformat(str(value))
    except ValueError:
        raise ApiError(400, "err.print_plan_start") from None
    if parsed.tzinfo is not None or not 2000 <= parsed.year <= 2100:
        raise ApiError(400, "err.print_plan_start")
    return parsed.strftime("%Y-%m-%dT%H:%M")


@bp.put("")
def set_start():
    """Hang a start on one entry (or take it off with `planned_start: null`). The entry is named by `order_id`, `project_id`, `file_id`, `plate` and `copy` (1 when left out), as listed."""
    body = json_body()
    try:
        order_id = uuid.UUID(str(body.get("order_id")))
        plate = int(body.get("plate") or 0)
        copy = int(1 if body.get("copy") is None else body["copy"])
    except (ValueError, TypeError):
        raise ApiError(400, "err.print_plan_entry") from None
    project_id, file_id = str(body.get("project_id") or ""), str(body.get("file_id") or "")
    if len(project_id) > 40 or len(file_id) > 40 or not 0 <= plate <= 1000 or not 1 <= copy <= MAX_COPIES:
        raise ApiError(400, "err.print_plan_entry")
    start = _start(body.get("planned_start"))
    with pool().connection() as conn:
        if conn.execute("SELECT 1 FROM orders WHERE id = %s", (order_id,)).fetchone() is None:
            raise ApiError(404, "err.print_plan_order")
        conn.execute("DELETE FROM print_plan WHERE order_id = %s AND project_id = %s AND file_id = %s AND plate = %s AND copy = %s", (order_id, project_id, file_id, plate, copy))
        if start:
            conn.execute("INSERT INTO print_plan (order_id, project_id, file_id, plate, copy, planned_start) VALUES (%s, %s, %s, %s, %s, %s)", (order_id, project_id, file_id, plate, copy, start))
    return jsonify({"planned_start": start})
