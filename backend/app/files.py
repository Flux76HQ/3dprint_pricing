"""Print files (STL / 3MF): upload, read what they say, download.

The file itself is stored under UPLOAD_DIR (a host-mounted path in Docker); the database holds
the metadata and what was read from it. A file that is uploaded but never linked to a calculation
is removed after a day.
"""
import hashlib
import json
import os
import re
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from flask import Blueprint, Response, jsonify, request, send_file

from . import filament_ids, printfile
from .http import ApiError, config, login_required, pool

bp = Blueprint("files", __name__, url_prefix="/api/print-files")
ALLOWED = (".stl", ".3mf", ".gcode")


@bp.before_request
@login_required
def _guard():
    """Every route here needs a session."""


def _dir() -> Path:
    path = Path(config().upload_dir)
    path.mkdir(parents=True, exist_ok=True)
    return path


def _identified(analysis: dict, conn) -> dict:
    """What each filament of a sliced file is, as the installation knows it (`identity`: the English colour name and the supplier's Filament-ID, from the shelf, the
    library or SpoolmanDB by colour code and material, `filament_ids.identify`). It is worked out on every read and never stored: the library and the shelf change,
    and the file only says a material and a colour code. A filament that cannot be told apart from another gets none."""
    flat = [f for plate in analysis.get("plates") or [] for f in plate.get("filaments") or []]
    if not flat:
        return analysis
    found = iter(filament_ids.identify(conn, flat))
    return {**analysis, "plates": [{**plate, "filaments": [{**f, "identity": identity} if (identity := next(found)) else f for f in plate.get("filaments") or []]}
                                   for plate in analysis["plates"]]}


def serialise(row, conn) -> dict:
    return {"id": str(row["id"]), "filename": row["filename"], "kind": row["kind"],
            "size_bytes": row["size_bytes"], "created_at": row["created_at"].isoformat(),
            "analysis": _identified(row["analysis"], conn)}


def _purge_orphans(conn) -> None:
    """A file is kept while a calculation uses it: as the file its filament is worked out from, or as one of its 3D models."""
    rows = conn.execute(
        "DELETE FROM print_files WHERE created_at < %s "
        "AND NOT EXISTS (SELECT 1 FROM projects p WHERE p.file_id = print_files.id) "
        "AND NOT EXISTS (SELECT 1 FROM projects p, json_each(p.models) m WHERE json_extract(m.value, '$.file_id') = print_files.id) "
        "AND NOT EXISTS (SELECT 1 FROM projects p, json_each(p.calc_files) c WHERE c.value = print_files.id) "
        "RETURNING stored_name",
        (datetime.now(timezone.utc) - timedelta(days=1),)
    ).fetchall()
    for row in rows:
        (_dir() / row["stored_name"]).unlink(missing_ok=True)


@bp.post("")
def upload():
    upload_file = request.files.get("file")
    if upload_file is None or not upload_file.filename:
        raise ApiError(400, "files.pick")
    filename = re.sub(r"[\\/\x00-\x1f]", "_", os.path.basename(upload_file.filename.replace("\\", "/")))[:200]
    ext = os.path.splitext(filename)[1].lower()
    if ext not in ALLOWED:
        raise ApiError(400, "pf.unsupported")

    stored = f"{uuid.uuid4().hex}{ext}"
    target = _dir() / stored
    tmp = _dir() / f".tmp-{uuid.uuid4().hex}"
    digest, size = hashlib.sha256(), 0
    try:
        with open(tmp, "wb") as out:
            for chunk in iter(lambda: upload_file.stream.read(1024 * 1024), b""):
                digest.update(chunk)
                size += len(chunk)
                out.write(chunk)
        if size == 0:
            raise ApiError(400, "files.empty")
        if ext == ".gcode":
            # Kept as what a slicer calls a sliced file: the G-code as plate 1 of a .gcode.3mf. Everything that reads a sliced 3MF (the analysis, a
            # backup, a later release) then reads it too, and nothing else has to know about a second format.
            if size > printfile.MAX_GCODE_BYTES:
                raise ApiError(400, "files.gcode_too_big", mb=printfile.MAX_GCODE_BYTES // (1024 * 1024))
            filename, ext = f"{filename}.3mf", ".3mf"
            stored = f"{uuid.uuid4().hex}{ext}"
            target = _dir() / stored
            digest, size = printfile.wrap_gcode(tmp)
        try:
            analysis = printfile.analyze(tmp, ext)
        except printfile.PrintFileError as exc:
            raise ApiError(400, exc) from None
        tmp.rename(target)
    finally:
        tmp.unlink(missing_ok=True)

    with pool().connection() as conn:
        row = conn.execute(
            "INSERT INTO print_files (filename, kind, size_bytes, sha256, stored_name, analysis) "
            "VALUES (%s, %s, %s, %s, %s, %s) RETURNING *",
            (filename, ext[1:], size, digest.hexdigest(), stored, json.dumps(analysis))).fetchone()
        _purge_orphans(conn)
        body = serialise(row, conn)
    return jsonify(body), 201


def _get(file_id):
    with pool().read() as conn:
        row = conn.execute("SELECT * FROM print_files WHERE id = %s", (file_id,)).fetchone()
    if row is None:
        raise ApiError(404, "files.not_found")
    return row


def with_details(row):
    """A sliced file stored by a release that did not read the size, the name and the picture of its plates yet gets them now, once: read from the stored
    file and written back (`size_mm` is then on every plate, None where the G-code shows no object; `name`, `objects` and `picture` are too, empty where the
    file says nothing), so it is not read again. `row` needs `id`, `stored_name`, `kind` and `analysis`."""
    analysis = row["analysis"] if isinstance(row["analysis"], dict) else json.loads(row["analysis"] or "{}")
    plates = analysis.get("plates") or []
    if not plates or all("size_mm" in p and "name" in p for p in plates):
        return row
    path = _dir() / row["stored_name"]
    sizes = printfile.plate_sizes(path, "." + row["kind"])
    labels = printfile.plate_labels(path, "." + row["kind"])
    analysis = {**analysis, "plates": printfile.with_labels([{**p, "size_mm": p["size_mm"] if "size_mm" in p else sizes.get(p.get("index"))} for p in plates], labels)}
    with pool().connection() as conn:
        updated = conn.execute("UPDATE print_files SET analysis = %s WHERE id = %s RETURNING *",
                               (json.dumps(analysis), row["id"])).fetchone()
    return updated or row


@bp.get("/<uuid:file_id>")
def metadata(file_id):
    row = with_details(_get(file_id))
    with pool().read() as conn:
        return jsonify(serialise(row, conn))


@bp.get("/<uuid:file_id>/download")
def download(file_id):
    row = _get(file_id)
    path = _dir() / row["stored_name"]
    if not path.is_file():
        raise ApiError(404, "files.gone")
    return send_file(path, as_attachment=True, download_name=row["filename"],
                     mimetype="application/octet-stream")


def _plate() -> "int | None":
    """`?plate=2`: one build plate of the file; nothing for all of it."""
    given = request.args.get("plate", "")
    if not given:
        return None
    if not given.isdigit() or not 1 <= int(given) <= 999:
        raise ApiError(400, "files.plate")
    return int(given)


@bp.get("/<uuid:file_id>/parts")
def file_parts(file_id):
    """Which build plates of the file hold a model, and which the slicer left a picture of (see `printfile.parts`)."""
    row = _get(file_id)
    path = _dir() / row["stored_name"]
    if not path.is_file():
        raise ApiError(404, "files.gone")
    return jsonify(printfile.parts(path, row["kind"]))


@bp.get("/<uuid:file_id>/mesh")
def mesh(file_id):
    """The model as raw triangles (see `printfile.triangles`), for the viewer in the browser. Read from the file each time it is
    asked for: it is only looked at now and then, and a copy next to every upload would double what is kept."""
    row = _get(file_id)
    path = _dir() / row["stored_name"]
    if not path.is_file():
        raise ApiError(404, "files.gone")
    try:
        data = printfile.triangles(path, row["kind"], _plate())
    except printfile.PrintFileError as exc:
        raise ApiError(422, exc) from None
    return Response(data, mimetype="application/octet-stream")


@bp.get("/<uuid:file_id>/preview")
def preview(file_id):
    """The slicer's own picture of the build plate, for a file that holds no model to draw. It is decoded and written again
    (`ai_images._clean`: size and pixel caps, nothing of the original file kept), like every picture that comes from an upload."""
    from .ai_images import _clean                           # imported here: that module imports the API this one stands next to
    row = _get(file_id)
    path = _dir() / row["stored_name"]
    if not path.is_file():
        raise ApiError(404, "files.gone")
    picture = printfile.plate_picture(path, row["kind"], _plate())
    if picture is None:
        raise ApiError(404, "files.no_preview")
    try:
        content, _width, _height = _clean(picture)
    except ApiError:
        raise ApiError(404, "files.no_preview") from None
    return Response(content, mimetype="image/jpeg")


@bp.get("/<uuid:file_id>/estimate")
def estimate(file_id):
    row = _get(file_id)
    volume = row["analysis"].get("volume_cm3")
    if not volume:
        raise ApiError(400, "files.no_volume")
    try:
        density = float(request.args.get("density", "1.24"))
        fill = float(request.args.get("fill", "40"))
    except ValueError:
        raise ApiError(400, "files.numbers") from None
    if not 0.5 <= density <= 3 or not 1 <= fill <= 100:
        raise ApiError(400, "files.range")
    return jsonify({"grams": printfile.estimate_grams(volume, density, fill), "density": density, "fill_pct": fill})


@bp.get("/materials")
def materials():
    return jsonify(printfile.DENSITIES)
