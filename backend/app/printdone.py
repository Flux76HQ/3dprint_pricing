"""A notification when a print is finished, so the next one can be started.

Each person chooses it for themselves (the preference `notify_print_done`, off until switched on). While at least one person has it on, a background
loop (`start_worker`, one leader among the web workers, `lead`) looks at the printers every `TICK_SECONDS`: HaspelSync is asked for their state, or, for an
installation on the Bambu cloud, the connection of `bambu_live` is kept open (it is closed again `bambu_live.IDLE_SECONDS` after nobody wants it, so with
nobody switched on nothing runs). That is the one place where the app listens to the printers while nobody has the Printers page open, and it is read only
(section 6o of AGENTS.md: nothing is ever sent to a printer).

What is announced is a printer that **was seen busy and is now `FINISH`**. The state is kept in `print_done_state` (not in memory: the leader can change),
and the end is claimed with one statement, so it is announced once. A print that failed or was cancelled is not announced (it is not "done", and the person
sees it on the printer); a printer already finished when it was first seen is not either. The message goes through `push.notify`: at once, on the usual
terms, held back by quiet hours rather than dropped. It carries a kind of its own for each printer, so two printers that finish together are two messages
and not one that replaces the other.
"""
import logging
import threading
import uuid
from datetime import datetime, timedelta, timezone

from . import bambu_cloud, bambu_live, haspelsync, push
from .db import _utc_text
from .i18n import DEFAULT_LANGUAGE, translate, user_language

log = logging.getLogger(__name__)

PREFERENCE = "notify_print_done"
KIND = "print_done"
TICK_SECONDS = 20                       # well inside `bambu_live.IDLE_SECONDS`, so the connection stays open while somebody wants the message
LEASE_SECONDS = 3 * TICK_SECONDS        # the leader renews it every tick; a leader that dies is replaced after this
LEADER = "print-done-leader"
OWNER = uuid.uuid4().hex                # this process, for the lease
MAX_NAME = 80


def wanting(pool) -> list:
    """The people who switched the notification on."""
    with pool.read() as conn:
        rows = conn.execute("SELECT id, preferences FROM users").fetchall()
    return [r["id"] for r in rows if isinstance(r["preferences"], dict) and r["preferences"].get(PREFERENCE) is True]


def lead(pool, now: "datetime | None" = None) -> bool:
    """Whether this worker is the one that looks at the printers now: the lease is taken when it is free or expired, and renewed by the worker that
    holds it. Several workers run, but only one keeps the connection to the printers."""
    now = now or datetime.now(timezone.utc)
    mine = f"{OWNER}|{_utc_text(now + timedelta(seconds=LEASE_SECONDS))}"
    with pool.connection() as conn:
        conn.execute("DELETE FROM app_state WHERE key = %s AND substr(value, 34) < %s", (LEADER, _utc_text(now)))
        taken = conn.execute("INSERT INTO app_state (key, value) VALUES (%s, %s) ON CONFLICT (key) DO NOTHING RETURNING key", (LEADER, mine)).fetchone()
        if taken:
            return True
        return conn.execute("UPDATE app_state SET value = %s WHERE key = %s AND substr(value, 1, 32) = %s RETURNING key", (mine, LEADER, OWNER)).fetchone() is not None


def printers(pool) -> list:
    with pool.read() as conn:
        return conn.execute("SELECT id, name, haspelsync_serial FROM printers WHERE haspelsync_serial <> '' AND NOT archived ORDER BY name").fetchall()[:bambu_live.MAX_PRINTERS]


def views(rows) -> dict:
    """The state of each printer, by serial number, from the source in use: a printer that did not answer is `None`. Only reads."""
    serials = [r["haspelsync_serial"] for r in rows]
    try:
        if haspelsync.enabled():
            return haspelsync.watch_views(serials)
        if bambu_cloud.active():
            return bambu_live.watch_views(serials)
    except (haspelsync.HaspelSyncError, bambu_cloud.BambuCloudError):
        log.info("The printers could not be read for the print-finished notification", exc_info=True)
    return {}


def finished(pool, serial: str, job: dict) -> bool:
    """Record what the printer is doing and say whether a print has just finished on it. Busy: remember what with. Finished after busy: claimed here, once.
    Anything else (idle, failed, cancelled): forget it, so nothing is announced later."""
    state, busy = job.get("state"), bool(job.get("busy"))
    if not busy and state not in ("FINISH", "IDLE", "FAILED", "CANCEL"):
        return False                                           # nothing known (yet): leave what was remembered alone
    with pool.connection() as conn:
        if busy:
            conn.execute("INSERT INTO print_done_state (serial, job, seen_at) VALUES (%s, %s, %s) ON CONFLICT (serial) DO UPDATE SET job = excluded.job, "
                         "seen_at = excluded.seen_at", (serial, str(job.get("name") or job.get("started_at") or "print"), datetime.now(timezone.utc)))
            return False
        claimed = conn.execute("UPDATE print_done_state SET job = '' WHERE serial = %s AND job <> '' RETURNING job", (serial,)).fetchone()
        if claimed is None:
            conn.execute("INSERT INTO print_done_state (serial, job) VALUES (%s, '') ON CONFLICT (serial) DO NOTHING", (serial,))
        return claimed is not None and state == "FINISH"


def message(lang: str, printer: str, job: dict) -> tuple:
    name = str(job.get("name") or "").strip()[:MAX_NAME]
    printer = printer.strip()[:MAX_NAME]
    key = "push.print_done_body_named" if name else "push.print_done_body"
    return translate(lang, "push.print_done_title"), translate(lang, key, printer=printer, name=name)


def check(pool, cfg, now: "datetime | None" = None) -> int:
    """One look at the printers; returns how many messages were queued or sent. Never raises: a printer that does not answer must not stop the loop."""
    try:
        return _check(pool, cfg, now or datetime.now(timezone.utc))
    except Exception:
        log.exception("print-finished check failed")
        return 0


def _check(pool, cfg, now) -> int:
    people = wanting(pool)
    if not people or not cfg.push_configured or not lead(pool, now):
        return 0
    rows = printers(pool)
    if not rows:
        return 0
    seen = views(rows)
    sent = 0
    for row in rows:
        view = seen.get(row["haspelsync_serial"])
        if not view:
            continue
        job = view.get("job") or {}
        if not finished(pool, row["haspelsync_serial"], job):
            continue
        for user_id in people:
            lang = user_language(user_id, pool) or DEFAULT_LANGUAGE
            title, body = message(lang, row["name"], job)
            try:
                push.notify(pool, cfg, user_id, f"{KIND}_{str(row['id']).replace('-', '')[:12]}", title, body, "/#/printplanning", now)
                sent += 1
            except Exception:
                log.exception("print-finished notification failed")
    return sent


def start_worker(app, every_seconds: float = TICK_SECONDS, stop: "threading.Event | None" = None) -> threading.Thread:
    """One loop per web worker; `lead` makes only one of them look. It runs as long as the process does (`stop` ends it sooner, for a test)."""
    stop = stop or threading.Event()

    def loop():
        while not stop.wait(every_seconds):
            try:
                with app.app_context():
                    check(app.extensions["pool"], app.config["APP_CONFIG"])
            except Exception:
                log.exception("print-finished loop failed; will look again")

    thread = threading.Thread(target=loop, name="print-done", daemon=True)
    thread.start()
    return thread
