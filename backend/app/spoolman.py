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

from . import bambu_invoice, filament_groups, filament_library, filament_names, spoolmandb
from .api import _serialise, _share_notify, stock_changed
from .colour_names import same_name, words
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
            "print_temp_c", "bed_temp_c", "notes", "archived", "bambulab_id")        # everything but `notify_low`, which is the app's own setting
BAMBULAB_FIELD = "bambulab_id"          # the extra field the owner makes in Spoolman, on the filament and on the spool: the shop's number for a Bambu Lab colour
BAMBULAB_MAX = 20                       # as long as the library's `filament_id` and the roll's `bambulab_id` may be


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


# --- the extra field `bambulab_id` -------------------------------------------------------------------------------------------

def _extra_text(thing: dict) -> str:
    """What the extra field `bambulab_id` of a Spoolman filament or spool holds, as text; "" when it has no value. Spoolman keeps every extra value as JSON text
    (`"10204"` in a text field, `10204` in an integer field), so it is decoded here, and anything that is not a text or a whole number is no value."""
    extra = thing.get("extra") if isinstance(thing.get("extra"), dict) else {}
    raw = extra.get(BAMBULAB_FIELD)
    try:
        value = json.loads(raw) if isinstance(raw, str) else None
    except ValueError:
        return ""
    return _text(value, BAMBULAB_MAX) if isinstance(value, (str, int)) and not isinstance(value, bool) else ""


class Fields:
    """The extra fields Spoolman has for filaments and for spools, read once per run (`GET /field/<kind>`). Spoolman refuses a value for a field it does not
    have, so `bambulab_id` is only sent where the owner made it, and in the shape its type takes: a text, or a whole number. A Spoolman that has no extra fields
    (an old one) answers with an error that no retry helps: that is the same as having none. A Spoolman that cannot be reached stays an error."""

    KINDS = ("filament", "spool")

    def __init__(self):
        self.types: dict[str, dict] = {}
        for kind in self.KINDS:
            try:
                listed = _json("GET", f"/field/{kind}")[1]
            except SpoolmanError as exc:
                if exc.retry:
                    raise
                listed = []
            self.types[kind] = {f["key"]: f.get("field_type") for f in listed if isinstance(f, dict) and isinstance(f.get("key"), str)} if isinstance(listed, list) else {}

    def has(self, kind: str) -> bool:
        return self.types[kind].get(BAMBULAB_FIELD) in ("text", "integer")

    def encode(self, kind: str, value: str) -> "str | None":
        """The JSON text Spoolman keeps for `value` in this field of `kind`; None when there is no such field, or when it is a number field and `value` is not a
        whole number."""
        field_type = self.types[kind].get(BAMBULAB_FIELD)
        if not value or field_type not in ("text", "integer"):
            return None
        if field_type == "text":
            return json.dumps(value)
        return json.dumps(int(value)) if value.isdigit() and len(value) <= 9 else None

    def extra(self, kind: str, value: str) -> dict:
        """The `extra` of a new filament or spool: the field with `value`, or nothing."""
        text = self.encode(kind, value)
        return {BAMBULAB_FIELD: text} if text else {}


def _set_extra(path: str, thing: dict, text: str, *, dry_run: bool) -> None:
    """Put the Bambu Lab ID on a filament or spool that exists. The other extra fields it has are sent back as they are: a Spoolman that keeps them when it is
    given a few (the recent ones) is not harmed by it, and one that replaces them all (the earlier ones) loses none. What is held in memory (`thing`) is what
    Spoolman has afterwards, in a dry run too, so that the plan counts a filament once however many library entries are it."""
    extra = {k: v for k, v in (thing.get("extra") if isinstance(thing.get("extra"), dict) else {}).items() if isinstance(v, str)}
    if not dry_run:
        _json("PATCH", path, json={"extra": {**extra, BAMBULAB_FIELD: text}})
    thing["extra"] = {**extra, BAMBULAB_FIELD: text}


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


def to_roll(spool: dict) -> dict:
    """The columns of a roll from one spool of Spoolman. Spoolman's *filament* is what our roll calls brand/material/colour, its *name* is the
    colour, its *article number* is the barcode (what groups the rolls of one kind), and a price on the spool beats the filament's."""
    filament = spool.get("filament") if isinstance(spool.get("filament"), dict) else {}
    vendor = filament.get("vendor") if isinstance(filament.get("vendor"), dict) else {}
    weight = next((w for w in (_dec(spool.get("initial_weight"), "0.1"), _dec(filament.get("weight"), "0.1")) if w and w > 0), Decimal("1000.0"))
    left = _dec(spool.get("remaining_weight"), "0.1")
    if left is None:
        left = weight - (_dec(spool.get("used_weight"), "0.1") or Decimal(0))
    price = next((p for p in (_dec(spool.get("price"), "0.01"), _dec(filament.get("price"), "0.01")) if p is not None and p >= 0), Decimal("0.00"))
    diameter = _dec(filament.get("diameter"), "0.01")
    colour = _text(filament.get("color_hex"), 7).lstrip("#").lower()
    return {
        "brand": _text(vendor.get("name"), 100) or "Spoolman", "product_type": "", "material": _text(filament.get("material"), 40),
        "colour": _text(filament.get("name"), 40), "colour_hex": f"#{colour}" if HEX.match(colour) else "",
        "roll_weight_g": min(weight, Decimal("99999999.9")), "price": min(price, Decimal("9999999999.99")),
        "remaining_g": min(max(left, Decimal(0)), Decimal("99999999.9")), "barcode": _text(filament.get("article_number"), 100),
        "diameter_mm": diameter if diameter and 0 < diameter <= 5 else Decimal("1.75"),
        "print_temp_c": _temp(filament.get("settings_extruder_temp"), 500), "bed_temp_c": _temp(filament.get("settings_bed_temp"), 200),
        "notes": _text(spool.get("comment"), 1000), "archived": bool(spool.get("archived")),
        "bambulab_id": _extra_text(spool) or _extra_text(filament),            # the spool's own value, else its filament's
    }


def _kept_id(values: dict, roll: dict) -> dict:
    """The columns a roll typed in here takes from the spool it turns out to be, but for the Bambu Lab ID when Spoolman has none for it: the roll keeps the one it
    had (`push_library` or a push of the rolls can then put it in Spoolman). Spoolman's ID is the one that counts when it has one."""
    return {**values, "bambulab_id": roll["bambulab_id"]} if not values["bambulab_id"] and roll["bambulab_id"] else values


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
    typed_by_id = {r["id"]: r for r in typed}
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
                _link(conn, twin, spool["id"], _kept_id(_kept_group(values, group_of(spool)), typed_by_id[twin]))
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
    """The Spoolman filament for a library entry: the colour (with the type before it, as SpoolmanDB names them) is the name, the barcode
    (else the SKU) the article number, and the reference price, excl. VAT as everywhere in this app, the price. The reverse of `to_roll`.
    An entry or roll that was picked from SpoolmanDB (`spoolmandb_id`) says so (`external_id`, which is what that field of Spoolman is for)
    and brings what SpoolmanDB measured: the density, and the weight of an empty spool, which Spoolman needs to work out what is left
    from a weighing; without it the density is a rough value per material and there is no spool weight."""
    name = " ".join(x for x in (entry["product_type"], entry["colour"]) if x)[:64]
    material = entry["material"][:64]
    source_id = str(entry.get("spoolmandb_id") or "")
    source = spoolmandb.find(source_id) if source_id else None
    body = {"name": name, "material": material, "price": float(entry["price"]) if entry["price"] is not None else None,
            "density": source["density"] if source else _density(material), "diameter": float(entry["diameter_mm"]), "weight": float(entry["roll_weight_g"]),
            "spool_weight": source["spool_weight"] if source else None, "external_id": source_id,
            "article_number": (entry["barcode"] or entry["sku"])[:64], "settings_extruder_temp": entry["print_temp_c"],
            "settings_bed_temp": entry["bed_temp_c"], "color_hex": entry["colour_hex"].lstrip("#").upper(), "comment": entry["notes"][:1024]}
    return {k: v for k, v in body.items() if v not in (None, "")}


def _same(filament: dict, vendor: str, wanted: dict, bambulab: str = "") -> bool:
    """Whether Spoolman already has this filament: the vendor and the SpoolmanDB id (`external_id`), the article number or the Bambu Lab ID (`bambulab`, what
    the extra field `bambulab_id` holds: one number is one colour, whatever language its name is in), else the vendor, name and material, where the name is read
    in either language ("Geel" is "Yellow", `colour_names`): Spoolman's filaments come from its own copy of SpoolmanDB, in English, and a library in Dutch must
    not make a second one of each."""
    other = (filament.get("vendor") or {}).get("name") if isinstance(filament.get("vendor"), dict) else None
    if str(other or "").strip().lower() != vendor.lower():
        return False
    external = wanted.get("external_id")
    if external and str(filament.get("external_id") or "").strip() == external:
        return True
    article = wanted.get("article_number")
    if article and str(filament.get("article_number") or "").strip().lower() == article.lower():
        return True
    if bambulab and _extra_text(filament) == bambulab:
        return True
    return (bool(wanted.get("name")) and same_name(filament.get("name"), wanted["name"])
            and str(filament.get("material") or "").strip().lower() == wanted.get("material", "").lower())


class Catalogue:
    """Spoolman's vendors and filaments as they were when a run began, kept current as the run creates more, so two things that need the
    same filament make it once. Only ever *adds*: a filament Spoolman has is found and left as it is."""

    def __init__(self):
        self.vendors = {str(v.get("name") or "").strip().lower(): v["id"] for v in _pages("/vendor")[0]}
        self.known, _ = _pages("/filament")
        self.fields = Fields()

    def find(self, brand: str, wanted: dict, bambulab: str = "") -> "dict | None":
        return next((f for f in self.known if _same(f, brand, wanted, bambulab)), None)

    def get(self, filament_id) -> "dict | None":
        return next((f for f in self.known if f.get("id") == filament_id), None)

    def ensure(self, brand: str, wanted: dict, *, dry_run: bool, bambulab: str = "") -> tuple["int | None", bool, bool]:
        """The id of the filament (None in a dry run that would create it), and whether a vendor and a filament had to be made for it. A filament that is made
        has the Bambu Lab ID (`bambulab`) when Spoolman has the extra field for it."""
        found = self.find(brand, wanted, bambulab)
        if found:
            return found["id"], False, False
        new_vendor = brand.lower() not in self.vendors
        if new_vendor:
            self.vendors[brand.lower()] = 0 if dry_run else _json("POST", "/vendor", json={"name": brand})[1]["id"]
        made_id = None
        extra = self.fields.extra("filament", bambulab)
        if not dry_run:
            made = _json("POST", "/filament", json={**wanted, "vendor_id": self.vendors[brand.lower()], **({"extra": extra} if extra else {})})[1]
            if not isinstance(made, dict) or not isinstance(made.get("id"), int):
                raise SpoolmanError("spoolman.bad_reply", retry=False)
            made_id = made["id"]
        self.known.append({"id": made_id, "vendor": {"name": brand}, **wanted, "extra": extra})
        return made_id, new_vendor, True

    def lacking(self, brand: str, wanted: dict, bambulab: str) -> list:
        """The filaments Spoolman has of this one (`_same`) that have no Bambu Lab ID yet, when the ID is known and the filaments have a field for it. A filament
        that has an ID is never in it, the same or another: what is filled in is not replaced."""
        if not bambulab or self.fields.encode("filament", bambulab) is None:
            return []
        return [f for f in self.known if isinstance(f.get("id"), int) and _same(f, brand, wanted, bambulab) and not _extra_text(f)]

    def complete(self, filament: dict, bambulab: str, *, dry_run: bool) -> None:
        _set_extra(f"/filament/{filament['id']}", filament, self.fields.encode("filament", bambulab), dry_run=dry_run)


def fill_spools(catalogue: Catalogue, *, dry_run: bool, budget: int) -> tuple[int, int]:
    """Put the Bambu Lab ID of its filament on every spool of Spoolman (archived ones are left alone) that has none, when spools have a field for it:
    (spools given it, spools left for another run). A spool that has an ID keeps it. The filaments are read from `catalogue`, which already holds the IDs that
    were just filled in, so a spool follows its filament in the same run."""
    if not catalogue.fields.has("spool"):
        return 0, 0
    try:
        spools, _ = fetch_spools()
    except SpoolmanError as exc:
        if exc.key == "spoolman.too_many":
            return 0, 0                                       # more spools than this app reads: they are left as they are
        raise
    filled = left = 0
    for spool in spools:
        if spool.get("archived") or _extra_text(spool):
            continue
        text = catalogue.fields.encode("spool", _extra_text(catalogue.get(_filament(spool).get("id")) or _filament(spool)))
        if text is None:
            continue
        if filled >= budget:
            left += 1
            continue
        _set_extra(f"/spool/{spool['id']}", spool, text, dry_run=dry_run)
        filled += 1
    return filled, left


def push_library(entries: list, *, dry_run: bool) -> dict:
    """Put the filaments of the library in Spoolman that it does not have yet (a vendor first, when that is new too). Like everywhere in the
    library, what exists is only ever *completed*: a filament Spoolman already has is left as it is, and nothing is ever deleted there. It
    creates filaments, not spools: a spool is a roll on the shelf (see `push_rolls`, or add one in Spoolman and let a sync bring it).
    `entries` are the library's rows, read by the caller: this only talks to Spoolman, so no transaction is open meanwhile.
    **The Bambu Lab ID is what is completed on filaments Spoolman has.** An entry's `filament_id` (Bambu Lab's number for the colour, from an invoice) goes in the
    extra field `bambulab_id` of every filament of Spoolman that is that filament (`_same`: the name in either language, or the ID itself) and has no ID yet
    (`completed`), and then of every spool of those filaments that has none (`spools`). A value that is there is never replaced and the field is only written
    where the owner made it in Spoolman (`no_field` names the kinds that lack it). `without` is how many Bambu Lab filaments have no ID afterwards, because the
    library does not know theirs."""
    catalogue = Catalogue()
    created = existing = skipped = new_vendors = left = completed = 0
    knows_ids = False
    for entry in entries:
        brand = entry["brand"].strip()[:64]
        wanted = filament_of(entry)
        bambulab = filament_library.shop_id(brand, entry["filament_id"])
        knows_ids = knows_ids or bool(bambulab)
        if not wanted.get("name") and not wanted.get("article_number"):
            skipped += 1                                  # nothing to tell it from the other filaments of the brand by
            continue
        if catalogue.find(brand, wanted, bambulab):
            existing += 1
            for filament in catalogue.lacking(brand, wanted, bambulab):
                if completed >= MAX_CREATED:
                    left += 1
                    continue
                catalogue.complete(filament, bambulab, dry_run=dry_run)
                completed += 1
            continue
        if created >= MAX_CREATED:
            left += 1
            continue
        _, new_vendor, _ = catalogue.ensure(brand, wanted, dry_run=dry_run, bambulab=bambulab)
        created += 1
        new_vendors += new_vendor
    spools, spools_left = fill_spools(catalogue, dry_run=dry_run, budget=MAX_CREATED)
    without = sum(1 for f in catalogue.known if isinstance(f.get("id"), int) and isinstance(f.get("vendor"), dict)
                  and str(f["vendor"].get("name") or "").strip().lower() == bambu_invoice.BRAND.lower() and not _extra_text(f))
    return {"created": created, "existing": existing, "vendors": new_vendors, "skipped": skipped, "left": left + spools_left, "completed": completed,
            "spools": spools, "without": without if catalogue.fields.has("filament") else 0,
            "no_field": [kind for kind in Fields.KINDS if knows_ids and not catalogue.fields.has(kind)]}


def push_rolls(*, dry_run: bool) -> dict:
    """Make a spool in Spoolman of every roll typed in here (not archived, not yet from Spoolman) and link the roll to it, so the next sync
    updates it instead of adding a second one. A roll that Spoolman already has as a spool (one no roll here is linked to, of the same
    filament by `_same`) is linked to that spool (`linked`) and nothing is made: a second spool would come back as a second roll. The
    filament is found in Spoolman, or made, the way `push_library` does. Each roll is its own short transaction while the whole run holds
    the sync's lock: the link is committed as soon as the spool exists, so a failure half way never leaves a spool in Spoolman that a
    second run would make again."""
    with named_lock(pool(), LOCK):
        spools, _ = fetch_spools()
        with pool().connection() as conn:
            typed = conn.execute("SELECT * FROM filament_spools WHERE spoolman_id IS NULL AND NOT archived ORDER BY created_at, id").fetchall()
            taken = {r["spoolman_id"] for r in conn.execute("SELECT spoolman_id FROM filament_spools WHERE spoolman_id IS NOT NULL").fetchall()}
            library = filament_library._rows(conn)            # for the Bambu Lab ID of a roll that has none yet
        ids = [r["id"] for r in typed]
        free = {s["id"]: s for s in spools if not s.get("archived") and s["id"] not in taken}           # the spools that no roll here is yet
        twins = {roll_id: free[spool_id] for spool_id, roll_id in _twins(list(free.values()), typed).items()}
        catalogue = Catalogue()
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
                        _link(conn, roll_id, twin["id"], _kept_id(_kept_group(to_roll(twin), filament_groups.ensure(conn, location_of(twin), announce=False)), roll))
                continue
            if done["created"] >= MAX_CREATED:
                done["left"] += 1
                continue
            # The roll's own Bambu Lab ID, else the library's for that filament: the filament Spoolman gets, and its spool, carry it.
            bambulab = filament_library.shop_id(brand, roll["bambulab_id"]) or filament_library.id_for(library, roll)
            filament_id, new_vendor, new_filament = catalogue.ensure(brand, wanted, dry_run=dry_run, bambulab=bambulab)
            done["created"] += 1
            done["vendors"] += new_vendor
            done["filaments"] += new_filament
            if dry_run:
                continue
            weight = roll["roll_weight_g"]
            extra = catalogue.fields.extra("spool", bambulab or _extra_text(catalogue.get(filament_id) or {}))
            body = {"filament_id": filament_id, "initial_weight": float(weight), "remaining_weight": float(min(roll["remaining_g"], weight)),
                    "price": float(roll["price"]), "comment": roll["notes"][:1024], "location": roll["group_name"][:LOCATION_MAX],      # the group is the spool's location
                    **({"extra": extra} if extra else {})}
            made = _json("POST", "/spool", json={k: v for k, v in body.items() if v != ""})[1]
            if not isinstance(made, dict) or not isinstance(made.get("id"), int):
                raise SpoolmanError("spoolman.bad_reply", retry=False)
            with pool().connection() as conn:
                conn.execute("UPDATE filament_spools SET spoolman_id = %s, spoolman_synced_at = now(), "
                             "bambulab_id = CASE WHEN bambulab_id = '' THEN %s ELSE bambulab_id END WHERE id = %s", (made["id"], bambulab, roll_id))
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


MAX_SHOWN = 60                          # changes listed in the answer: a person reads them before confirming, so not all of a large library


def _vendor(f: dict) -> str:
    return str((f.get("vendor") or {}).get("name") or "").strip().lower() if isinstance(f.get("vendor"), dict) else ""


def _place(f: dict) -> str:
    """Where a filament of Spoolman is listed under: its vendor and material."""
    return " · ".join(x for x in (str((f.get("vendor") or {}).get("name") or "").strip() if isinstance(f.get("vendor"), dict) else "", str(f.get("material") or "").strip()) if x)


def _read_world() -> tuple[list, dict, bool]:
    """Spoolman's filaments, the spools on each filament (archived ones too) and whether every spool could be read. With more spools than `fetch_spools` reads what
    is on a filament cannot be known, so the answer says so and nothing is merged."""
    filaments, _ = _pages("/filament")
    try:
        spools = fetch_spools()[0]
    except SpoolmanError as exc:
        if exc.key != "spoolman.too_many":
            raise
        spools = None
    on: dict = {}
    for spool in spools or []:
        on.setdefault(_filament(spool).get("id"), []).append(spool)
    return filaments, on, spools is not None


def _within_budget(plan: dict) -> tuple[list, list, int]:
    """(merges, renames, how many are left for another run): what is done per run is capped, a merge by the filaments that go."""
    merges, renames, used, left = [], [], 0, 0
    for merge in plan["merges"]:
        if used >= MAX_CREATED:
            left += len(merge[1])
        else:
            merges.append(merge)
            used += len(merge[1])
    for rename in plan["renames"]:
        if used >= MAX_CREATED:
            left += 1
        else:
            renames.append(rename)
            used += 1
    return merges, renames, left


def _spoolman_changes(merges: list, renames: list, on: dict) -> list:
    """The lines of the list a person confirms, for what happens in Spoolman: a filament that goes (`into` the one that stays, which gets `to`; with the spools that move)
    and a filament that is renamed."""
    found = [{"where": "spoolman", "of": _place(going), "from": str(going.get("name") or ""), "into": str(survivor.get("name") or ""), "to": name, "merged": True,
              "spools": len(on.get(going["id"], []))} for survivor, others, _, name in merges for going in others]
    return found + [{"where": "spoolman", "of": _place(f), "from": str(f.get("name") or ""), "to": name} for f, name in renames]


def _apply_spoolman(merges: list, renames: list, on: dict) -> int:
    """Do it in Spoolman, in an order in which what fails halfway can be finished by a second run: first everything that can be put right again (the filament that
    stays, then its spools), then what is on the filaments that go is read again and **only a filament with nothing on it is deleted** (the number that was not
    is returned), and last the renames. What is deleted is written to the log in full."""
    for survivor, others, fills, name in merges:
        body = {**fills, **({"name": name} if str(survivor.get("name") or "").strip() != name else {})}
        if body:
            _json("PATCH", f"/filament/{survivor['id']}", json=body)
        for going in others:
            for spool in on.get(going["id"], []):
                _json("PATCH", f"/spool/{spool['id']}", json={"filament_id": survivor["id"]})
    kept = 0
    if merges:
        left_on = {s["filament"]["id"] for s in fetch_spools()[0] if isinstance(s.get("filament"), dict)}
        for survivor, others, _, _ in merges:
            for going in others:
                if going["id"] in left_on:
                    kept += 1
                    log.warning("Spoolman filament %s was not deleted: a spool is still on it", going["id"])
                    continue
                log.info("Spoolman filament %s is deleted, merged into %s: %s", going["id"], survivor["id"], json.dumps(going, default=str, sort_keys=True)[:4000])
                _json("DELETE", f"/filament/{going['id']}")
    for filament, name in renames:
        _json("PATCH", f"/filament/{filament['id']}", json={"name": name})
    return kept


def _library_changes(ours: dict, library: list) -> list:
    """The lines for the library: an entry that is renamed, and two entries that become one, listed once, flagged `merged`, under the name that changes."""
    by_id = {r["id"]: r for r in library}
    label = lambda brand, material: " · ".join(x for x in (str(brand or "").strip(), str(material or "").strip()) if x)
    found = []
    for op in ours["ops"]:
        merging = op[0] == "merge"
        row, going = by_id[op[1]], by_id[op[3]] if merging else None
        target = op[2]["colour"] if merging else op[2]
        was = row["colour"] if not merging or row["colour"] != target else going["colour"]
        found.append({"where": "library", "of": label(row["brand"], row["material"]), "from": was, "to": target, **({"merged": True} if merging else {})})
    return found


def merge_names(*, dry_run: bool) -> dict:
    """Bring the filaments that are one filament together (`filament_names`: "Geel" and "Yellow", the English name stays). In Spoolman two filaments that are one
    become **one**: the spools of the one are moved to the other (`PATCH /spool/<id>` with a `filament_id`), and the one with nothing left on it is deleted, which
    cannot be undone. Filaments that have the name but are not the same product are only renamed (`filament_names.compatible`). The app's rolls and library entries get
    the name too, two library entries that become one being merged; a roll that Spoolman owns keeps its name until the next sync brings Spoolman's.
    **A filament is deleted only when Spoolman, read again after the spools were moved, has no spool left on it** (it would refuse anyway: a spool needs its filament),
    and what is deleted is written to the log in full, so it can be made again. At most `MAX_CREATED` filaments are renamed or merged away per run. The answer counts
    what was (or, in a dry run, would be) changed and lists it (`changes`, at most `MAX_SHOWN`, `more` is the rest): a person confirms that list, and the run does exactly
    that. Spoolman goes first, outside any transaction; the app's own rows follow in one, so a failure at Spoolman changes nothing here and a second run finishes what is
    left (a filament that was emptied and not yet deleted is found again as a duplicate with no spools, and only deleted)."""
    with named_lock(pool(), LOCK_PUSH), named_lock(pool(), LOCK):
        filaments, on, readable = _read_world()
        with pool().read() as conn:
            library = filament_library._rows(conn)
            rolls = conn.execute("SELECT * FROM filament_spools ORDER BY created_at, id").fetchall()
        plan = filament_names.spoolman_plan(filaments, {k: len(v) for k, v in on.items()}, scope=lambda f: (_vendor(f), str(f.get("material") or "").strip().lower()),
                                            kind=lambda f: words(f.get("name")), ident=_extra_text, merge=readable)
        merges, renames, left = _within_budget(plan)
        ours = filament_names.library_plan(library)
        mine = filament_names.rolls_plan(rolls, library)
        label = lambda brand, material: " · ".join(x for x in (str(brand or "").strip(), str(material or "").strip()) if x)
        changes = _spoolman_changes(merges, renames, on)
        changes += [{"where": "rolls", "of": label(r["brand"], r["material"]), "from": r["colour"], "to": name} for r, name in mine["renames"]]
        changes += _library_changes(ours, library)
        gone = sum(len(others) for _, others, _, _ in merges)
        moved = sum(len(on.get(going["id"], [])) for _, others, _, _ in merges for going in others)
        kept = 0
        if not dry_run:
            kept = _apply_spoolman(merges, renames, on)
            with pool().connection() as conn:
                filament_names.apply_library(conn, ours["ops"])
                filament_names.apply_rolls(conn, mine)
        merged = sum(1 for op in ours["ops"] if op[0] == "merge")
        return {"spoolman": {"renamed": len(renames), "merged": gone, "moved": moved, "kept": kept, "left": left},
                "library": {"renamed": len(ours["ops"]) - merged, "merged": merged, "skipped": ours["skipped"]},
                "rolls": {"renamed": len(mine["renames"]), "ids": len(mine["ids"])},
                "changes": changes[:MAX_SHOWN], "more": max(len(changes) - MAX_SHOWN, 0)}


def merge_colours(ids: list, colour, *, dry_run: bool) -> dict:
    """Make the library entries `ids`, picked by a person, one colour (`colour`; "" is the name `filament_names.canonical` gives): the entries get it, two that are one
    entry afterwards become one, the rolls on the shelf of those filaments get it, and **while Spoolman is in use** the filaments of Spoolman that are those
    filaments (`_same`, of the same material) get the name too and become one where they are the same product, by the rules of `merge_names`. It works without
    Spoolman: then there is nothing to ask there and a roll with a spool number is a roll like any other. A dry run, with the same answer as the run, comes first.
    The name in Spoolman is the colour with the line before it (SpoolmanDB names a line "Matte Yellow" and leaves "Basic" out). `filament_names.chosen_plan` refuses
    what is not one brand, material and line. Spoolman goes first; the app's rows follow in one transaction."""
    spoolman_on = enabled()                               # asked before a connection of this request is held (see `address`)
    with named_lock(pool(), LOCK_PUSH), named_lock(pool(), LOCK):
        with pool().read() as conn:
            library = filament_library._rows(conn)
            rolls = conn.execute("SELECT * FROM filament_spools ORDER BY created_at, id").fetchall()
        plan = filament_names.chosen_plan(library, rolls, ids, colour, spoolman_on=spoolman_on)
        merges, renames, left, on = [], [], 0, {}
        if spoolman_on:
            filaments, on, readable = _read_world()
            entries = plan["chosen"]
            there = [f for f in filaments if any(                  # `_same` asks for the vendor too; the material is asked here, `_same` takes an article number or an ID without it
                str(f.get("material") or "").strip().lower() == str(e["material"]).strip().lower()
                and _same(f, str(e["brand"]).strip()[:64], filament_of(e), filament_library.shop_id(e["brand"], e["filament_id"])) for e in entries)]
            line = str(entries[0]["product_type"] or "").strip()
            name = (plan["colour"] if not words(line) else f"{line} {plan['colour']}")[:filament_names.NAME_MAX]
            sp = filament_names.group_plan(there, {k: len(v) for k, v in on.items()}, name, merge=readable)
            merges, renames, left = _within_budget(sp)
        changes = _spoolman_changes(merges, renames, on)
        label = lambda brand, material: " · ".join(x for x in (str(brand or "").strip(), str(material or "").strip()) if x)
        changes += [{"where": "rolls", "of": label(r["brand"], r["material"]), "from": r["colour"], "to": name} for r, name in plan["rolls"]]
        changes += _library_changes(plan["library"], library)
        gone = sum(len(others) for _, others, _, _ in merges)
        moved = sum(len(on.get(going["id"], [])) for _, others, _, _ in merges for going in others)
        kept = 0
        if not dry_run:
            kept = _apply_spoolman(merges, renames, on)
            with pool().connection() as conn:
                filament_names.apply_library(conn, plan["library"]["ops"])
                filament_names.apply_rolls(conn, {"renames": plan["rolls"], "ids": []})
        merged = sum(1 for op in plan["library"]["ops"] if op[0] == "merge")
        return {"colour": plan["colour"], "chosen": len(plan["chosen"]),
                "spoolman": {"enabled": spoolman_on, "renamed": len(renames), "merged": gone, "moved": moved, "kept": kept, "left": left},
                "library": {"renamed": len(plan["library"]["ops"]) - merged, "merged": merged, "skipped": plan["library"]["skipped"]},
                "rolls": {"renamed": len(plan["rolls"])},
                "changes": changes[:MAX_SHOWN], "more": max(len(changes) - MAX_SHOWN, 0)}


@bp.post("/merge-names")
def run_merge_names():
    if not enabled():
        raise ApiError(400, "spoolman.off")
    dry_run = request.args.get("dry_run") == "1"
    try:
        result = merge_names(dry_run=dry_run)
    except SpoolmanError as exc:
        raise exc.api() from None
    if not dry_run and (result["rolls"]["renamed"] or result["rolls"]["ids"]):
        stock_changed()                                   # kinds of filament may have become one: see whether one has run low
    return jsonify(result)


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
