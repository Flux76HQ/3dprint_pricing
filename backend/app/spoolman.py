"""Spoolman (https://github.com/Donkie/Spoolman) as the source of the rolls and of what is left on them.

With `SPOOLMAN_URL` set, *Sync* reads every spool from Spoolman and mirrors it as a roll in `filament_spools`, keyed on Spoolman's own spool
number (`spoolman_id`). A calculation keeps pointing at a local roll, so prices and saved calculations work as before; only where the roll's
details come from changes. The details of a mirrored roll are Spoolman's to change (the app refuses to edit them, see `api.update`), a sync
overwrites them, and a spool that is gone from Spoolman is archived here, never deleted, because calculations may refer to it.

A roll is one row here, wherever it was entered first. A spool that is new to the app is first looked for among the rolls typed in by hand
(`_same`, the rule that finds a roll's filament in Spoolman): the roll that is it gets linked and keeps its id, and only a spool no roll
is yet becomes a new row. `push_rolls` does the same the other way round: a roll Spoolman already has as a spool is linked to that spool
instead of being made there a second time. Without this the same roll would show twice, once typed and once mirrored.

What is used is Spoolman's to keep as well (the printer reports it there), so with a Spoolman nothing is booked from a calculation
(`api.book_stock` refuses): the same grams would be taken off twice. `spoolman_pending_use` only holds what was booked while the app
still reported it (`PUT /api/v1/spool/<id>/use`): a sync sends what is left of it first, and until it is sent the weight Spoolman
reports is reduced by it, so the shelf does not jump back up. Nothing is added to it any more.

A spool's *location* is the roll's group (`filament_groups.py`): a sync reads it (a group is made for a location that is new here), a roll moved
here is moved there first (`filament_groups.assign`), a group renamed here is renamed there (`rename_location`), and `push_groups` fills in the
location of a spool that has none. A roll that was typed in here and turns out to be a spool keeps its group when Spoolman has no location for it.
Spoolman lists a location only while a spool is in it, except on its *Locations* page, which keeps a list of its own (the setting `locations`, an array of names,
shown next to the locations of the spools): that is where a group without a roll in it can exist there. A group made here is put on that list (`add_locations`),
a group renamed here is renamed on it and a group deleted here (only an empty one is) is taken off it, so the two never disagree; nothing is read from it.
The labels Spoolman prints (a QR code with `WEB+SPOOLMAN:S-<id>`, or the address of the spool's page) name one spool: `scanned_spool` reads them.

A filament in Spoolman is "material + type" with the colour alone as its name ("PLA Matte" / "Black"), and a roll here keeps material, type and colour apart
(`split_material`, `join_material`, `filament_of`, `to_roll`); the Bambu Lab ID goes to and from Spoolman's own field `bambulab_id` (`id_field`, `_id_extra`),
which the app never makes. The invoice import puts its new rolls on as new spools (`push_rolls(only=..., link=False)`).

The address is configuration, never taken from a request. Nothing is followed on a redirect, every answer is capped in size, and Spoolman's
data is validated and clamped before it reaches a column (a malformed spool is skipped and counted, never fatal). The library
(`filament_library`) is not touched by any of this.
"""
import json
import logging
import re
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from urllib.parse import quote, urlparse

import requests
from flask import Blueprint, g, jsonify, request

from . import filament_groups, filament_library, spoolmandb
from .api import _serialise, _share_notify, stock_changed
from .colour_names import same_name
from .config import ConfigError, check_spoolman_url
from .db import id_list, named_lock
from .http import ApiError, config, json_body, login_required, pool
from .i18n import L, render, request_language

log = logging.getLogger(__name__)
bp = Blueprint("spoolman", __name__, url_prefix="/api/spoolman")

LOCK = "spoolman"                       # named lock (db.named_lock): one sync or push of the rolls at a time
PAGE = 200
MAX_SPOOLS = 5_000
MAX_BYTES = 20 * 1024 * 1024            # one page of spools is far below this; it is only a stop for a server that never ends
TIMEOUT = (5, 20)                       # connect, read: the screen waits for a sync, so it must end
HEX = re.compile(r"^[0-9a-f]{6}$")
MIRRORED = ("brand", "product_type", "material", "colour", "colour_hex", "roll_weight_g", "price", "remaining_g", "barcode", "diameter_mm",
            "print_temp_c", "bed_temp_c", "notes", "archived", "filament_id")        # everything but `notify_low`, which is the app's own setting; `filament_id` only when Spoolman has one
# A filament in Spoolman is "material + type" with the colour as its name ("PLA Matte" / "Black"); here a roll keeps material, type and colour apart, so a sliced
# file still finds its roll by material and colour. The base materials below are what `split_material` recognises at the start of Spoolman's material.
BASE_MATERIAL = re.compile(r"^(?:PLA|PETG|PET|ABS|ASA|TPU|PAHT|PPA|PPS|PVA|HIPS|PA\d*|PC)(?:[-+][A-Za-z0-9]*)?(?=\s|$)", re.IGNORECASE)
EXTRA_ID = "bambulab_id"                 # the field Spoolman itself has for the Bambu Lab filament ID (the app never makes it)
ID_MAX = 20                              # what a roll's `filament_id` may hold


class SpoolmanError(Exception):
    """Spoolman could not be reached or did not answer as Spoolman does. `retry` is whether trying again later can help."""

    def __init__(self, key: str, *, retry: bool = True, **params):
        super().__init__(key)
        self.key, self.retry, self.params = key, retry, params

    def api(self) -> ApiError:
        return ApiError(502, self.key, **self.params)

    def words(self) -> str:
        return render(L(self.key, **self.params), request_language())


@bp.before_request
@login_required
def _guard():
    """Every route here needs a session; syncing is for administrators (`access.ADMIN_ONLY`)."""


def address() -> str:
    """Where Spoolman is: `SPOOLMAN_URL` when .env sets it, else the address an administrator typed in the app, else "" (no Spoolman). Read once
    per request, and before a request holds a connection of its own, so the lookup never waits for a second one from the pool."""
    if getattr(g, "spoolman_address", None) is None:
        found = config().spoolman_url
        if not found:
            with pool().read() as conn:
                row = conn.execute("SELECT url FROM spoolman_settings").fetchone()
            found = row["url"] if row else ""
        g.spoolman_address = found
    return g.spoolman_address


def enabled() -> bool:
    """Whether Spoolman is in use: an address, and Spoolman + HaspelSync chosen as the source (`sources.py`). Chosen otherwise, the address rests."""
    from . import sources                                 # imported here: it is asked by what this module imports
    return bool(address()) and sources.uses("spoolman")


def _call(method: str, path: str, **kwargs):
    url = address() + "/api/v1" + path
    try:
        reply = requests.request(method, url, timeout=TIMEOUT, allow_redirects=False, stream=True, headers={"Accept": "application/json"}, **kwargs)
    except requests.RequestException as exc:
        log.warning("Spoolman %s %s failed: %s", method, path, type(exc).__name__)
        raise SpoolmanError("spoolman.unreachable") from None
    try:
        if 300 <= reply.status_code < 400:
            raise SpoolmanError("spoolman.redirect", retry=False)
        if reply.status_code >= 400:
            raise SpoolmanError("spoolman.bad_status", retry=reply.status_code >= 500, code=reply.status_code)
        body = b""
        for chunk in reply.iter_content(65536):
            body += chunk
            if len(body) > MAX_BYTES:
                raise SpoolmanError("spoolman.bad_reply", retry=False)
        return reply, body
    finally:
        reply.close()


def _json(method: str, path: str, **kwargs):
    reply, body = _call(method, path, **kwargs)
    try:
        return reply, json.loads(body)
    except ValueError:
        raise SpoolmanError("spoolman.bad_reply", retry=False) from None


def _pages(path: str, params: dict | None = None, *, cap: int = MAX_SPOOLS) -> tuple[list[dict], int]:
    """Every object of a Spoolman list, and how many entries were not an object with a whole-number id."""
    found, skipped, offset = [], 0, 0
    while True:
        reply, page = _json("GET", path, params={**(params or {}), "limit": PAGE, "offset": offset})
        if not isinstance(page, list):
            raise SpoolmanError("spoolman.bad_reply", retry=False)
        for item in page:
            if isinstance(item, dict) and isinstance(item.get("id"), int) and not isinstance(item["id"], bool):
                found.append(item)
            else:
                skipped += 1
        offset += len(page)
        if not page or len(page) < PAGE:
            return found, skipped
        if offset >= cap:
            raise SpoolmanError("spoolman.too_many", retry=False, max=cap)


def fetch_spools() -> tuple[list[dict], int]:
    return _pages("/spool", {"allow_archived": "true"})        # archived ones too, so a spool archived in Spoolman is archived here as well


def _dec(value, places: str):
    """A number as Decimal rounded to `places`, or None when it is not a finite number."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return None
    return number.quantize(Decimal(places)) if number.is_finite() else None


def _text(value, limit: int) -> str:
    return str(value).strip()[:limit] if value is not None else ""


def _temp(value, high: int):
    return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value <= high else None


LOCATION_MAX = filament_groups.NAME_MAX                 # what Spoolman accepts for a spool's location
LABEL = re.compile(r"^web\+spoolman:s-(?P<id>[0-9]{1,10})$", re.IGNORECASE)                       # the QR code of a label, as Spoolman's own scanner reads it
LABEL_URL = re.compile(r"^https?://[^/\s?#]+(?:/[^\s?#]*)?/spool/show/(?P<id>[0-9]{1,10})/?(?:[?#]\S*)?$", re.IGNORECASE)     # or the address of the spool's page (a base path is fine)


def scanned_spool(code: str) -> "int | None":
    """The number of the spool a scanned code names, when the code is a label printed by Spoolman: its QR code holds `WEB+SPOOLMAN:S-<id>`, or, when
    the label was made with the address option, `<Spoolman>/spool/show/<id>`. None for anything else (an ordinary barcode). Only the number is taken:
    the host in an address is not checked or called (the number is looked up among the rolls here), and whatever the case, as Spoolman's own scanner."""
    found = LABEL.match(code or "") or LABEL_URL.match(code or "")
    number = int(found["id"]) if found else 0
    return number if 0 < number < 2 ** 31 else None


def location_of(spool: dict) -> str:
    """Where Spoolman keeps this spool: its location, trimmed; empty for none. It is the name of the roll's group."""
    return _text(spool.get("location"), LOCATION_MAX)


def set_location(number: int, name: "str | None") -> None:
    """Put a spool in a location in Spoolman (None: in none). The only thing of a spool that is ever changed there besides what a sync reads."""
    _json("PATCH", f"/spool/{int(number)}", json={"location": name or None})


def rename_location(old: str, new: str) -> None:
    """Rename a location in Spoolman: every spool in it moves to the new name in one call."""
    _json("PATCH", f"/location/{quote(old, safe='')}", json={"name": new})


LOCATIONS = "locations"                                 # the setting of Spoolman's Locations page: the names of its locations, in the order it shows them


def _locations() -> list:
    """Spoolman's list of locations (the setting `locations`), as it is: names, and whatever else somebody put there, which is never touched."""
    _, answer = _json("GET", f"/setting/{LOCATIONS}")
    try:
        found = json.loads(answer["value"]) if isinstance(answer, dict) and isinstance(answer.get("value"), str) else []
    except ValueError:
        found = []
    return found if isinstance(found, list) else []


def _same_name(a, b) -> bool:
    return isinstance(a, str) and isinstance(b, str) and a.strip().lower() == b.strip().lower()


def edit_locations(change) -> bool:
    """Change Spoolman's list of locations: `change(list)` gives the new one, which is only written when it differs. A setting is sent as a JSON string that
    holds the JSON, which is how Spoolman's own page sends it. Not locked: the caller holds `LOCK` (a read and a write of the whole list must not
    overlap another's), which `add_locations` does for the one that has none. True when something was written."""
    current = _locations()
    new = change(list(current))
    if new == current:
        return False
    _json("POST", f"/setting/{LOCATIONS}", json=json.dumps(new))
    return True


def rename_listed(old: str, new: str) -> bool:
    """Rename a location on Spoolman's list (put the new name on it when the old one was not there; one name that is there twice is kept once). The
    caller holds `LOCK`."""
    def change(current):
        out, placed = [], False
        for entry in current:
            if _same_name(entry, old) or _same_name(entry, new):
                if not placed:
                    out.append(new)
                    placed = True
            else:
                out.append(entry)
        return out if placed else [*out, new]
    return edit_locations(change)


def unlist(name: str) -> bool:
    """Take a location off Spoolman's list: a spool that is still in it keeps it (a location is only a text on the spool). The caller holds `LOCK`."""
    return edit_locations(lambda current: [entry for entry in current if not _same_name(entry, name)])


def add_locations(names) -> int:
    """Put these names on Spoolman's list of locations, those it has not got yet (any case counts as the same), at the end; how many were added.
    A group made here is announced like this, so that it is on Spoolman's *Locations* page before any spool is in it."""
    added = []

    def change(current):
        for name in dict.fromkeys(str(n).strip() for n in names):
            if name and not any(_same_name(name, have) for have in current + added):
                added.append(name)
        return current + added

    with named_lock(pool(), LOCK):
        edit_locations(change)
    return len(added)


def split_material(text) -> tuple[str, str]:
    """Spoolman's material as a roll's (material, type): 'PLA Matte' is ('PLA', 'Matte'). Only a material that starts with a known base material
    (`BASE_MATERIAL`, with a suffix such as `+` or `-CF`) and has more after it is split; anything else is all material and has no type. Spaces are
    single, so `join_material` gives the same text back."""
    words = " ".join(str(text or "").split())
    found = BASE_MATERIAL.match(words)
    if not found or found.end() == len(words):
        return words, ""
    return words[:found.end()], words[found.end():].strip()


def join_material(material, product_type) -> str:
    """What `split_material` takes apart: the material and the type, one space between."""
    return " ".join(part for part in (" ".join(str(material or "").split()), " ".join(str(product_type or "").split())) if part)


def _extra_text(holder) -> str:
    """The Bambu Lab ID that a spool or filament of Spoolman holds in its field `bambulab_id`: Spoolman keeps a field's value as JSON text (a string
    holds `"10101"`), and a value that is not JSON is taken as it is. Empty for none."""
    extra = holder.get("extra") if isinstance(holder, dict) else None
    raw = extra.get(EXTRA_ID) if isinstance(extra, dict) else None
    if not isinstance(raw, str):
        return ""
    try:
        value = json.loads(raw)
    except ValueError:
        value = raw
    return _text(value, ID_MAX) if isinstance(value, (str, int)) and not isinstance(value, bool) else ""


def id_field() -> "tuple[str, str] | None":
    """Where Spoolman has the field `bambulab_id`: (the entity it is on, `filament` or `spool`, and the field's type), or None when it has it on neither
    or cannot say. The app never makes the field: it is the owner's. The filament comes first because the ID belongs to a colour, not to a roll."""
    for entity in ("filament", "spool"):
        try:
            _, fields = _json("GET", f"/field/{entity}")
        except SpoolmanError:
            continue
        found = next((f for f in fields if isinstance(f, dict) and f.get("key") == EXTRA_ID), None) if isinstance(fields, list) else None
        if found:
            return entity, str(found.get("field_type") or "text")
    return None


def _id_extra(where: "tuple[str, str] | None", entity: str, value) -> dict:
    """The `extra` of a new filament or spool that carries this ID: {} when the field is on the other entity, when there is no ID, or when the field's
    type cannot hold it (a number field and an ID that is not a number)."""
    value = str(value or "").strip()[:ID_MAX]
    if not where or where[0] != entity or not value:
        return {}
    if where[1] == "text":
        return {"extra": {EXTRA_ID: json.dumps(value)}}
    if where[1] == "integer" and value.isdigit():
        return {"extra": {EXTRA_ID: json.dumps(int(value))}}
    return {}


def to_roll(spool: dict) -> dict:
    """The columns of a roll from one spool of Spoolman. Spoolman's *filament* is what our roll calls brand/material/type/colour: its *material* is the roll's
    material and type ("PLA Matte", `split_material`), its *name* is the colour, its *article number* is the barcode (what groups the rolls of one kind),
    and a price on the spool beats the filament's. The Bambu Lab ID (`filament_id`) is only there when Spoolman holds one (the spool's, else the filament's),
    so a sync never blanks the one kept here."""
    filament = spool.get("filament") if isinstance(spool.get("filament"), dict) else {}
    material, product_type = split_material(filament.get("material"))
    bambu_id = _extra_text(spool) or _extra_text(filament)
    vendor = filament.get("vendor") if isinstance(filament.get("vendor"), dict) else {}
    weight = next((w for w in (_dec(spool.get("initial_weight"), "0.1"), _dec(filament.get("weight"), "0.1")) if w and w > 0), Decimal("1000.0"))
    left = _dec(spool.get("remaining_weight"), "0.1")
    if left is None:
        left = weight - (_dec(spool.get("used_weight"), "0.1") or Decimal(0))
    price = next((p for p in (_dec(spool.get("price"), "0.01"), _dec(filament.get("price"), "0.01")) if p is not None and p >= 0), Decimal("0.00"))
    diameter = _dec(filament.get("diameter"), "0.01")
    colour = _text(filament.get("color_hex"), 7).lstrip("#").lower()
    roll = {
        "brand": _text(vendor.get("name"), 100) or "Spoolman", "product_type": product_type[:60], "material": material[:40],
        "colour": _text(filament.get("name"), 40), "colour_hex": f"#{colour}" if HEX.match(colour) else "",
        "roll_weight_g": min(weight, Decimal("99999999.9")), "price": min(price, Decimal("9999999999.99")),
        "remaining_g": min(max(left, Decimal(0)), Decimal("99999999.9")), "barcode": _text(filament.get("article_number"), 100),
        "diameter_mm": diameter if diameter and 0 < diameter <= 5 else Decimal("1.75"),
        "print_temp_c": _temp(filament.get("settings_extruder_temp"), 500), "bed_temp_c": _temp(filament.get("settings_bed_temp"), 200),
        "notes": _text(spool.get("comment"), 1000), "archived": bool(spool.get("archived")),
    }
    if bambu_id:
        roll["filament_id"] = bambu_id
    return roll


def _differs(row: dict, values: dict) -> bool:
    return any(row[k] != v for k, v in values.items())


# --- what was booked before the use became Spoolman's -----------------------------------------------------------------

LEASE = timedelta(minutes=2)            # how long a use that is being sent is left alone by other flushes; longer than the request can take


def _claim_use(last: int, *, wait: bool):
    """The oldest use after `last` that no other flush is sending, now claimed for `LEASE`; None when there is none. With `wait`, a use that another
    flush is sending is waited for (it is gone, or released, when it is done) instead of being skipped."""
    while True:
        now = datetime.now(timezone.utc)
        with pool().connection() as conn:
            row = conn.execute("UPDATE spoolman_pending_use SET claimed_until = %s WHERE id = (SELECT id FROM spoolman_pending_use WHERE id > %s "
                               "AND (claimed_until IS NULL OR claimed_until < %s) ORDER BY id LIMIT 1) RETURNING id, spoolman_id, grams",
                               (now + LEASE, last, now)).fetchone()
            busy = wait and row is None and conn.execute("SELECT 1 FROM spoolman_pending_use WHERE id > %s AND claimed_until >= %s",
                                                         (last, now)).fetchone()
        if row is not None or not busy:
            return row
        time.sleep(0.2)


def flush(*, wait: bool) -> tuple[int, int]:
    """Send what is owed to Spoolman, oldest first; (sent, dropped). Each use is claimed, sent and deleted on its own, so one that was sent is gone
    even when the next one fails. A use that Spoolman refuses for good (the spool no longer exists) is dropped, anything else stays for the next
    time and ends the run. `wait` is whether to queue behind another flush that is sending a use (a sync does, so the weights it reads are final) or
    to leave it to that flush. No transaction is open while Spoolman is called."""
    sent = dropped = last = 0
    while True:
        row = _claim_use(last, wait=wait)
        if row is None:
            return sent, dropped
        last = row["id"]
        try:
            _call("PUT", f"/spool/{row['spoolman_id']}/use", json={"use_weight": float(row["grams"])})
            sent += 1
        except SpoolmanError as exc:
            if exc.retry:
                with pool().connection() as conn:
                    conn.execute("UPDATE spoolman_pending_use SET claimed_until = NULL WHERE id = %s", (row["id"],))
                raise
            dropped += 1
            log.warning("Spoolman refused a use of %s g on spool %s; dropped", row["grams"], row["spoolman_id"])
        with pool().connection() as conn:
            conn.execute("DELETE FROM spoolman_pending_use WHERE id = %s", (row["id"],))


# --- one roll, one row ---------------------------------------------------------------------------------------------------

def _filament(spool: dict) -> dict:
    return spool.get("filament") if isinstance(spool.get("filament"), dict) else {}


def _as_filament(roll: dict) -> tuple[str, dict]:
    """The brand and the Spoolman filament of a roll typed in here: what `_same` compares a spool's filament with."""
    return roll["brand"].strip()[:64], filament_of({**roll, "sku": "", "notes": ""})        # the roll's notes belong to the spool, not to the filament


def _named(wanted: dict) -> bool:
    """Whether a roll can be told from the other rolls of its brand: without a name or a barcode it is nobody's twin."""
    return bool(wanted.get("name") or wanted.get("article_number"))


def _twins(spools: list, typed: list) -> dict:
    """Which roll typed in here is which of these spools: {spool id: roll id}. A roll is a spool when its filament is the spool's (`_same`,
    the rule that finds a roll's filament in Spoolman) and it has a name or a barcode to be told by. One roll is never two spools and one
    spool never two rolls; where several of one kind could be each other's (two rolls, two spools), the nearest in weight are paired first,
    then the first spool read and the oldest roll."""
    named = [(roll, *_as_filament(roll)) for roll in typed]
    weights = [to_roll(spool)["remaining_g"] for spool in spools]
    close = sorted((abs(roll["remaining_g"] - weights[i]), i, j) for i, spool in enumerate(spools) for j, (roll, brand, wanted) in enumerate(named)
                   if _named(wanted) and _same(_filament(spool), brand, wanted))
    twins, paired = {}, set()
    for _, i, j in close:
        if spools[i]["id"] not in twins and j not in paired:
            twins[spools[i]["id"]] = named[j][0]["id"]
            paired.add(j)
    return twins


def _link(conn, roll_id, spool_id: int, values: dict) -> None:
    """A roll typed in here turns out to be this spool: it is that spool's roll from now on, with Spoolman's details. It keeps its id, because
    calculations point at it, and its `notify_low`, which is the app's own."""
    conn.execute(f"UPDATE filament_spools SET spoolman_id = %s, spoolman_synced_at = now(), {', '.join(f'{k} = %s' for k in values)} WHERE id = %s",
                 (spool_id, *values.values(), roll_id))


def _kept_group(values: dict, group_id) -> dict:
    """The columns a roll typed in here takes from the spool it turns out to be: Spoolman's, except the group when Spoolman has no location for the
    spool, so the roll keeps the one it had (`push_groups` can then put it in Spoolman)."""
    return {**values, **({"group_id": group_id} if group_id is not None else {})}


# --- the sync ----------------------------------------------------------------------------------------------------------

def sync(conn, spools: list, skipped: int) -> dict:
    """Bring the rolls in line with the spools just read (`fetch_spools`; what is owed to Spoolman has been sent by now: see `run_sync`).
    A spool that is new here and that a roll typed in by hand already is, is linked to that roll (`linked`) instead of added next to it."""
    owed: dict[int, Decimal] = {}                       # added up here, not in SQL: a SUM would come back as a float
    for r in conn.execute("SELECT spoolman_id, grams FROM spoolman_pending_use").fetchall():
        owed[r["spoolman_id"]] = owed.get(r["spoolman_id"], Decimal(0)) + r["grams"]
    have = {r["spoolman_id"]: r for r in conn.execute("SELECT * FROM filament_spools WHERE spoolman_id IS NOT NULL").fetchall()}
    typed = conn.execute("SELECT * FROM filament_spools WHERE spoolman_id IS NULL AND NOT archived ORDER BY created_at, id").fetchall()
    twins = _twins([s for s in spools if s["id"] not in have and not s.get("archived")], typed)       # only a spool that is new here can be one
    created = updated = linked = 0
    groups_before = conn.execute("SELECT count(*) AS n FROM filament_groups").fetchone()["n"]
    made: dict[str, object] = {}                         # the groups met in this sync, by name: one question per name, not per spool

    def group_of(spool: dict):
        place = location_of(spool)
        if place and place.lower() not in made:
            made[place.lower()] = filament_groups.ensure(conn, place, announce=False)         # it came from Spoolman: nothing to tell it
        return made.get(place.lower()) if place else None

    for spool in spools:
        values = to_roll(spool)
        values["remaining_g"] = max(values["remaining_g"] - owed.get(spool["id"], Decimal(0)), Decimal(0))
        row = have.pop(spool["id"], None)
        if row is None:
            if values["archived"]:
                continue                                 # an archived spool that was never here is not worth a roll
            twin = twins.pop(spool["id"], None)
            if twin is not None:                         # typed in here before it was read from Spoolman: the same roll, so not a second row
                _link(conn, twin, spool["id"], _kept_group(values, group_of(spool)))
                linked += 1
                continue
            values["group_id"] = group_of(spool)
            row = conn.execute(f"INSERT INTO filament_spools (spoolman_id, spoolman_synced_at, {', '.join(values)}) "
                               f"VALUES (%s, now(), {', '.join(['%s'] * len(values))}) RETURNING *", (spool["id"], *values.values())).fetchone()
            _share_notify(conn, row, explicit=False, creating=True)      # a new roll of a kind that is watched is watched too
            created += 1
            continue
        values["group_id"] = group_of(spool)             # Spoolman's location is the group, and none there is none here
        if _differs(row, values):
            conn.execute(f"UPDATE filament_spools SET {', '.join(f'{k} = %s' for k in values)} WHERE id = %s", (*values.values(), row["id"]))
            updated += 1
        conn.execute("UPDATE filament_spools SET spoolman_synced_at = now() WHERE id = %s", (row["id"],))
    gone = [r["id"] for r in have.values() if not r["archived"]]
    if gone:
        conn.execute("UPDATE filament_spools SET archived = true WHERE id IN (SELECT value FROM json_each(%s))", (id_list(gone),))
    groups = conn.execute("SELECT count(*) AS n FROM filament_groups").fetchone()["n"] - groups_before
    return {"created": created, "linked": linked, "updated": updated, "archived": len(gone), "skipped": skipped, "total": len(spools), "groups": groups}


# --- the library to Spoolman ----------------------------------------------------------------------------------------------

LOCK_PUSH = "spoolman-push"            # named lock: one push of the library at a time
MAX_CREATED = 300                       # new filaments per run: every one is a request, and the screen waits; run it again for the rest
DENSITY = {"PLA": 1.24, "PETG": 1.27, "ABS": 1.04, "ASA": 1.07, "TPU": 1.21, "PC": 1.20, "PA": 1.14, "PVA": 1.23, "HIPS": 1.04, "PET": 1.38}
DEFAULT_DENSITY = 1.24                  # Spoolman insists on one; it is only used to turn grams into metres, so a rough value is harmless


def _density(material: str) -> float:
    word = re.split(r"[^A-Za-z]+", material.strip())[0].upper() if material.strip() else ""
    return DENSITY.get(word, DEFAULT_DENSITY)


def filament_of(entry: dict) -> dict:
    """The Spoolman filament for a library entry: the material with the type after it ("PLA Matte", `join_material`) is the material, the colour alone
    is the name ("Black"), the barcode (else the SKU) the article number, and the reference price, excl. VAT as everywhere in this app, the price. The
    reverse of `to_roll`. (Before this the type went in front of the colour in the name, with the plain material; `_same` still knows a filament that way.)
    An entry or roll that was picked from SpoolmanDB (`spoolmandb_id`) says so (`external_id`, which is what that field of Spoolman is for)
    and brings what SpoolmanDB measured: the density, and the weight of an empty spool, which Spoolman needs to work out what is left
    from a weighing; without it the density is a rough value per material and there is no spool weight."""
    if entry["material"]:
        name, material = entry["colour"][:64], join_material(entry["material"], entry["product_type"])[:64]
    else:                                                      # no material to put the type behind: it stays in front of the colour, or Spoolman would call the type a material
        name, material = " ".join(x for x in (entry["product_type"], entry["colour"]) if x)[:64], ""
    source_id = str(entry.get("spoolmandb_id") or "")
    source = spoolmandb.find(source_id) if source_id else None
    body = {"name": name, "material": material, "price": float(entry["price"]) if entry["price"] is not None else None,
            "density": source["density"] if source else _density(material), "diameter": float(entry["diameter_mm"]), "weight": float(entry["roll_weight_g"]),
            "spool_weight": source["spool_weight"] if source else None, "external_id": source_id,
            "article_number": (entry["barcode"] or entry["sku"])[:64], "settings_extruder_temp": entry["print_temp_c"],
            "settings_bed_temp": entry["bed_temp_c"], "color_hex": entry["colour_hex"].lstrip("#").upper(), "comment": entry["notes"][:1024]}
    return {k: v for k, v in body.items() if v not in (None, "")}


def _same(filament: dict, vendor: str, wanted: dict) -> bool:
    """Whether Spoolman already has this filament: the vendor and the SpoolmanDB id (`external_id`) or the article number, else the vendor,
    name and material, where the name is read in either language ("Geel" is "Yellow", `colour_names`): Spoolman's filaments come from its own
    copy of SpoolmanDB, in English, and a library in Dutch must not make a second one of each."""
    other = (filament.get("vendor") or {}).get("name") if isinstance(filament.get("vendor"), dict) else None
    if str(other or "").strip().lower() != vendor.lower():
        return False
    external = wanted.get("external_id")
    if external and str(filament.get("external_id") or "").strip() == external:
        return True
    article = wanted.get("article_number")
    if article and str(filament.get("article_number") or "").strip().lower() == article.lower():
        return True
    material, wanted_material = str(filament.get("material") or "").strip().lower(), wanted.get("material", "").lower()
    if not wanted.get("name"):
        return False
    if same_name(filament.get("name"), wanted["name"]) and material == wanted_material:
        return True
    base, kind = split_material(wanted.get("material", ""))                  # the form the app made before the type moved into the material: "Matte Black" / "PLA"
    return bool(kind) and same_name(filament.get("name"), f"{kind} {wanted['name']}") and material == base.lower()


class Catalogue:
    """Spoolman's vendors and filaments as they were when a run began, kept current as the run creates more, so two things that need the
    same filament make it once. Only ever *adds*: a filament Spoolman has is found and left as it is."""

    def __init__(self):
        self.vendors = {str(v.get("name") or "").strip().lower(): v["id"] for v in _pages("/vendor")[0]}
        self.known, _ = _pages("/filament")

    def find(self, brand: str, wanted: dict) -> "dict | None":
        return next((f for f in self.known if _same(f, brand, wanted)), None)

    def ensure(self, brand: str, wanted: dict, *, dry_run: bool, extra: "dict | None" = None) -> tuple["int | None", bool, bool]:
        """The id of the filament (None in a dry run that would create it), and whether a vendor and a filament had to be made for it. `extra` is what
        a filament that is made carries besides `wanted` (the Bambu Lab ID, `_id_extra`); a filament that is found is left as it is."""
        found = self.find(brand, wanted)
        if found:
            return found["id"], False, False
        new_vendor = brand.lower() not in self.vendors
        if new_vendor:
            self.vendors[brand.lower()] = 0 if dry_run else _json("POST", "/vendor", json={"name": brand})[1]["id"]
        made_id = None
        if not dry_run:
            made = _json("POST", "/filament", json={**wanted, **(extra or {}), "vendor_id": self.vendors[brand.lower()]})[1]
            if not isinstance(made, dict) or not isinstance(made.get("id"), int):
                raise SpoolmanError("spoolman.bad_reply", retry=False)
            made_id = made["id"]
        self.known.append({"id": made_id, "vendor": {"name": brand}, **wanted})
        return made_id, new_vendor, True


def push_library(entries: list, *, dry_run: bool) -> dict:
    """Put the filaments of the library in Spoolman that it does not have yet (a vendor first, when that is new too). Like everywhere in the
    library, what exists is only ever *completed*: a filament Spoolman already has is left as it is, and nothing is ever deleted there. It
    creates filaments, not spools: a spool is a roll on the shelf (see `push_rolls`, or add one in Spoolman and let a sync bring it).
    `entries` are the library's rows, read by the caller: this only talks to Spoolman, so no transaction is open meanwhile."""
    catalogue = Catalogue()
    where = id_field() if any(str(e.get("filament_id") or "").strip() for e in entries) else None         # where the owner's field for the Bambu Lab ID is, if anywhere
    created = existing = skipped = new_vendors = left = 0
    for entry in entries:
        brand = entry["brand"].strip()[:64]
        wanted = filament_of(entry)
        if not wanted.get("name") and not wanted.get("article_number"):
            skipped += 1                                  # nothing to tell it from the other filaments of the brand by
            continue
        if catalogue.find(brand, wanted):
            existing += 1
            continue
        if created >= MAX_CREATED:
            left += 1
            continue
        _, new_vendor, _ = catalogue.ensure(brand, wanted, dry_run=dry_run, extra=_id_extra(where, "filament", entry.get("filament_id")))
        created += 1
        new_vendors += new_vendor
    return {"created": created, "existing": existing, "vendors": new_vendors, "skipped": skipped, "left": left}


def push_rolls(*, dry_run: bool, only: "set | None" = None, link: bool = True) -> dict:
    """Make a spool in Spoolman of every roll typed in here (not archived, not yet from Spoolman) and link the roll to it, so the next sync
    updates it instead of adding a second one. A roll that Spoolman already has as a spool (one no roll here is linked to, of the same
    filament by `_same`) is linked to that spool (`linked`) and nothing is made: a second spool would come back as a second roll. The
    filament is found in Spoolman, or made, the way `push_library` does. Each roll is its own short transaction while the whole run holds
    the sync's lock: the link is committed as soon as the spool exists, so a failure half way never leaves a spool in Spoolman that a
    second run would make again. `only` limits the run to these roll ids (the rolls an invoice just made); `link` off never links a roll to a spool that
    no roll is yet, so every roll becomes a new spool (a new full roll must not be taken for an old, half-used spool of the same filament)."""
    with named_lock(pool(), LOCK):
        spools, _ = fetch_spools()
        with pool().connection() as conn:
            typed = conn.execute("SELECT * FROM filament_spools WHERE spoolman_id IS NULL AND NOT archived ORDER BY created_at, id").fetchall()
            taken = {r["spoolman_id"] for r in conn.execute("SELECT spoolman_id FROM filament_spools WHERE spoolman_id IS NOT NULL").fetchall()}
        if only is not None:
            typed = [r for r in typed if str(r["id"]) in only]
        ids = [r["id"] for r in typed]
        free = {s["id"]: s for s in spools if not s.get("archived") and s["id"] not in taken}           # the spools that no roll here is yet
        twins = {roll_id: free[spool_id] for spool_id, roll_id in _twins(list(free.values()), typed).items()} if link else {}
        catalogue = Catalogue()
        where = id_field() if any(str(r["filament_id"] or "").strip() for r in typed) else None       # where the owner's field for the Bambu Lab ID is, if anywhere
        done = {"created": 0, "linked": 0, "filaments": 0, "vendors": 0, "skipped": 0, "left": 0}
        for roll_id in ids:
            with pool().connection() as conn:
                roll = conn.execute(f"{filament_groups.SPOOLS_WITH_GROUP} WHERE s.id = %s AND s.spoolman_id IS NULL AND NOT s.archived", (roll_id,)).fetchone()
            if roll is None:
                continue                                  # linked, archived or removed since the list was read
            brand, wanted = _as_filament(roll)
            if not _named(wanted):
                done["skipped"] += 1                      # no name or barcode: every such roll would be a filament of its own
                continue
            twin = twins.get(roll_id)
            if twin is not None:                          # Spoolman has this roll already: it is linked, not made a second time
                done["linked"] += 1
                if not dry_run:
                    with pool().connection() as conn:
                        _link(conn, roll_id, twin["id"], _kept_group(to_roll(twin), filament_groups.ensure(conn, location_of(twin), announce=False)))
                continue
            if done["created"] >= MAX_CREATED:
                done["left"] += 1
                continue
            filament_id, new_vendor, new_filament = catalogue.ensure(brand, wanted, dry_run=dry_run, extra=_id_extra(where, "filament", roll["filament_id"]))
            done["created"] += 1
            done["vendors"] += new_vendor
            done["filaments"] += new_filament
            if dry_run:
                continue
            weight = roll["roll_weight_g"]
            body = {"filament_id": filament_id, "initial_weight": float(weight), "remaining_weight": float(min(roll["remaining_g"], weight)),
                    "price": float(roll["price"]), "comment": roll["notes"][:1024], "location": roll["group_name"][:LOCATION_MAX],      # the group is the spool's location
                    **_id_extra(where, "spool", roll["filament_id"])}
            made = _json("POST", "/spool", json={k: v for k, v in body.items() if v != ""})[1]
            if not isinstance(made, dict) or not isinstance(made.get("id"), int):
                raise SpoolmanError("spoolman.bad_reply", retry=False)
            with pool().connection() as conn:
                conn.execute("UPDATE filament_spools SET spoolman_id = %s, spoolman_synced_at = now() WHERE id = %s", (made["id"], roll_id))
        return done


MAX_PUSHED = MAX_CREATED                # spools put in a location per run: each one is a request, and the screen waits


def push_groups(*, dry_run: bool) -> dict:
    """Put the groups Spoolman has nowhere on its list of locations (`listed`: a group without a roll in it, or with only rolls that are not spools; the ones a spool
    has, or the list has, are not counted), and put the group of every roll that is a spool in Spoolman in that spool's location, where Spoolman has none yet (`set`). Like the other pushes it only
    *completes*: a spool that already has a location is left as it is, the same one (`same`) or another (`other`: Spoolman's word is the one a sync
    brings here), and nothing is cleared. Archived rolls and rolls that are no group's are not asked. A roll whose spool has gone from Spoolman (`gone`) is
    left for the next sync, which archives it. Moving a roll in the app tells Spoolman at once (`filament_groups.assign`), so this is for what was
    in a group before it was linked to its spool."""
    with named_lock(pool(), LOCK):
        spools = fetch_spools()[0]
        by_number = {spool["id"]: spool for spool in spools}
        listed = _locations()
        with pool().read() as conn:
            rolls = conn.execute("SELECT s.spoolman_id, g.name AS group_name FROM filament_spools s JOIN filament_groups g ON g.id = s.group_id "
                                 "WHERE s.spoolman_id IS NOT NULL AND NOT s.archived ORDER BY s.created_at, s.id").fetchall()
            names = [r["name"] for r in conn.execute("SELECT name FROM filament_groups ORDER BY lower(name)").fetchall()]
        known = [*listed, *(location_of(spool) for spool in spools)]
        unknown = [name for name in names if not any(_same_name(name, have) for have in known)]
        done = {"set": 0, "same": 0, "other": 0, "gone": 0, "left": 0, "listed": len(unknown)}
        if unknown and not dry_run:
            _json("POST", f"/setting/{LOCATIONS}", json=json.dumps([*listed, *unknown]))        # under the lock already, so not through `add_locations`
        for roll in rolls:
            spool = by_number.get(roll["spoolman_id"])
            if spool is None:
                done["gone"] += 1
                continue
            there = location_of(spool)
            if there.lower() == roll["group_name"].lower():
                done["same"] += 1
            elif there:
                done["other"] += 1
            elif done["set"] >= MAX_PUSHED:
                done["left"] += 1
            else:
                done["set"] += 1
                if not dry_run:
                    set_location(roll["spoolman_id"], roll["group_name"][:LOCATION_MAX])
        return done


@bp.post("/push-groups")
def run_push_groups():
    if not enabled():
        raise ApiError(400, "spoolman.off")
    try:
        return jsonify(push_groups(dry_run=request.args.get("dry_run") == "1"))
    except SpoolmanError as exc:
        raise exc.api() from None


@bp.post("/push-library")
def run_push_library():
    if not enabled():
        raise ApiError(400, "spoolman.off")
    dry_run = request.args.get("dry_run") == "1"
    try:
        with named_lock(pool(), LOCK_PUSH):
            with pool().connection() as conn:
                entries = filament_library._rows(conn)
                spoolmandb.refresh(conn)                       # the list in use, which a sync in another worker may have replaced: its density and spool weight go along
            return jsonify(push_library(entries, dry_run=dry_run))
    except SpoolmanError as exc:
        raise exc.api() from None


@bp.post("/push-rolls")
def run_push_rolls():
    if not enabled():
        raise ApiError(400, "spoolman.off")
    dry_run = request.args.get("dry_run") == "1"
    with pool().read() as conn:
        spoolmandb.refresh(conn)
    try:
        result = push_rolls(dry_run=dry_run)
    except SpoolmanError as exc:
        raise exc.api() from None
    if result["linked"] and not dry_run:
        stock_changed()                                   # a linked roll has the weight Spoolman gives it: see whether a kind has run low
    return jsonify(result)


@bp.get("")
def status():
    """Whether there is a Spoolman, where, when it was last read, and how much is waiting to be reported to it. An administrator also gets the
    whole address and whether it can be changed here (it cannot while .env sets it)."""
    admin = getattr(g, "role", None) == "admin"
    from_env = bool(config().spoolman_url)
    if not enabled():
        return jsonify({"enabled": False, "can_sync": admin, "url": "" if admin else None, "from_env": False})
    parts = urlparse(address())
    with pool().read() as conn:
        rolls = conn.execute("SELECT count(*) AS n FROM filament_spools WHERE spoolman_id IS NOT NULL").fetchone()["n"]
        latest = conn.execute("SELECT spoolman_synced_at AS at FROM filament_spools WHERE spoolman_id IS NOT NULL "
                              "ORDER BY spoolman_synced_at DESC LIMIT 1").fetchone()
        pending = conn.execute("SELECT count(*) AS n FROM spoolman_pending_use").fetchone()["n"]
    return jsonify(_serialise({"enabled": True, "host": parts.netloc, "rolls": rolls, "last_sync": latest["at"] if latest else None, "pending": pending,
                               "can_sync": admin, "url": address() if admin else None, "from_env": from_env}))


@bp.put("/settings")
def save_settings():
    """The administrator types the address of Spoolman. It is checked like `SPOOLMAN_URL`; empty removes it. Refused while .env sets it."""
    if config().spoolman_url:
        raise ApiError(409, "spoolman.locked")
    value = json_body().get("url")
    if not isinstance(value, str):
        raise ApiError(400, "spoolman.bad_url")
    try:
        url = check_spoolman_url(value)
    except ConfigError:
        raise ApiError(400, "spoolman.bad_url") from None
    with pool().connection() as conn:
        conn.execute("INSERT INTO spoolman_settings (singleton, url) VALUES (true, %s) ON CONFLICT (singleton) DO UPDATE SET url = EXCLUDED.url", (url,))
    from . import sources                                 # imported here: it is asked by what this module imports
    sources.clear()                                       # the source may follow from the address while nobody chose one
    g.spoolman_address = url
    return status()


@bp.get("/connection")
def connection():
    """The state of the connection, for the badge on the card of Settings -> Integrations: `off` (no address), `active` (Spoolman answers its own health check) or `offline`
    (there is an address and Spoolman does not answer as it should, with why in the words of whoever asks). Nothing of what Spoolman answered is passed on."""
    if not enabled():
        return jsonify({"state": "off", "message": None})
    try:
        _json("GET", "/health")
    except SpoolmanError as exc:
        return jsonify({"state": "offline", "message": exc.words()})
    return jsonify({"state": "active", "message": None})


@bp.post("/test")
def test_connection():
    """Ask the saved address whether it is a Spoolman that answers. Nothing from the answer is passed on but the verdict."""
    if not enabled():
        raise ApiError(400, "spoolman.off")
    try:
        _json("GET", "/health")
    except SpoolmanError as exc:
        raise exc.api() from None
    return jsonify({"ok": True})


@bp.post("/sync")
def run_sync():
    if not enabled():
        raise ApiError(400, "spoolman.off")
    try:
        with named_lock(pool(), LOCK):                    # one sync (or push of the rolls) at a time; no transaction is open while Spoolman is called
            sent, dropped = flush(wait=True)              # what is owed goes first, or the weights read below would be older than the shelf
            spools, skipped = fetch_spools()
            with pool().connection() as conn:
                result = {**sync(conn, spools, skipped), "sent": sent, "dropped": dropped}
    except SpoolmanError as exc:
        raise exc.api() from None
    stock_changed()                                       # what is left may have changed: see whether a kind has run low
    return jsonify(result)
