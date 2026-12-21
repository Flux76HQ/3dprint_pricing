"""The notification for a print that is finished: that it is off until a person switches it on, that a printer going from busy to finished is announced
once (also with several workers), and, just as important, when nothing is announced: a printer already finished when first seen, a print that failed or was
stopped, a printer that does not answer. The printers are replaced by `printdone.views`: nothing here reaches HaspelSync or the Bambu cloud."""
import json
from datetime import datetime, timedelta, timezone
from unittest import mock

import pytest

from app import bambu_cloud, bambu_live, haspelsync, printdone, push
from tests.test_auth_api import H
from tests.test_domain_api import make
from tests.test_push import NIGHT, at, owner, pushapp, subscribe      # noqa: F401  (fixtures)

P1 = "01P00A123456789"
P2 = "01P00A987654321"


def printer(owner, name, serial):
    return make(owner, "/api/printers", {"name": name, "purchase_price": "700", "lifetime_hours": "3000", "power_kw": "0.15", "haspelsync_serial": serial})


def switch(owner, on=True):
    res = owner.put("/api/preferences", json={"notify_print_done": on}, headers=H)
    assert res.status_code == 200, res.get_json()


def job(state, name="Gearbox housing"):
    return {"job": {"state": state, "busy": state in ("PREPARE", "RUNNING", "PAUSE"), "name": name, "started_at": "2026-06-10T10:00:00+00:00"}}


class Printers:
    """What the printers say now; a test changes `now` between two looks."""
    def __init__(self):
        self.now = {}

    def __call__(self, rows):
        return {r["haspelsync_serial"]: self.now.get(r["haspelsync_serial"]) for r in rows}


@pytest.fixture
def shop(owner, pushapp, monkeypatch):
    """A person with a device, the notification on, a printer, and a way to tell what it does."""
    subscribe(owner)
    switch(owner)
    made = {"P1": printer(owner, "Bambu P1S", P1)}
    seen = Printers()
    monkeypatch.setattr(printdone, "views", seen)
    return type("Shop", (), {"owner": owner, "app": pushapp, "printers": seen, "made": made,
                             "cfg": pushapp.config["APP_CONFIG"], "pool": pushapp.extensions["pool"]})


def look(shop, now=None):
    """One look at the printers; the messages that went out."""
    with mock.patch("app.push.webpush") as mocked:
        count = printdone.check(shop.pool, shop.cfg, now or datetime.now(timezone.utc))
    return count, [json.loads(c.kwargs["data"]) for c in mocked.call_args_list]


# --- the setting --------------------------------------------------------------------------------------------------------------

def test_it_is_off_until_a_person_switches_it_on(owner, pushapp):
    assert "notify_print_done" not in owner.get("/api/preferences").get_json()
    assert printdone.wanting(pushapp.extensions["pool"]) == []
    switch(owner)
    assert len(printdone.wanting(pushapp.extensions["pool"])) == 1
    switch(owner, False)
    assert printdone.wanting(pushapp.extensions["pool"]) == []


@pytest.mark.parametrize("bad", ["yes", 1, None, {}])
def test_a_setting_that_is_not_a_yes_or_no_is_refused(owner, bad):
    assert owner.put("/api/preferences", json={"notify_print_done": bad}, headers=H).status_code == 400


def test_nothing_is_looked_at_while_nobody_wants_it(owner, pushapp, monkeypatch):
    printer(owner, "Bambu P1S", P1)
    asked = mock.Mock(return_value={})
    monkeypatch.setattr(printdone, "views", asked)
    assert printdone.check(pushapp.extensions["pool"], pushapp.config["APP_CONFIG"]) == 0
    asked.assert_not_called()


# --- what is announced --------------------------------------------------------------------------------------------------------

def test_a_print_that_finishes_is_announced_once_with_the_printer_and_the_model(shop):
    shop.printers.now[P1] = job("RUNNING")
    assert look(shop) == (0, [])                                             # busy: nothing to say yet
    shop.printers.now[P1] = job("FINISH")
    count, (sent,) = look(shop)
    assert count == 1
    assert sent["title"] == "Print klaar" and sent["body"] == "Bambu P1S is klaar met printen: Gearbox housing."
    assert sent["url"] == "/#/printplanning" and sent["silent"] is True and sent["kind"].startswith("print_done_")
    assert look(shop) == (0, [])                                             # it stays finished: not again
    assert look(shop) == (0, [])


def test_the_message_is_in_the_language_of_the_person(shop):
    shop.owner.put("/api/preferences", json={"language": "en"}, headers=H)
    shop.printers.now[P1] = job("PAUSE")
    look(shop)
    shop.printers.now[P1] = job("FINISH", name="")
    _count, (sent,) = look(shop)
    assert sent["title"] == "Print finished" and sent["body"] == "Bambu P1S has finished printing."


def test_a_next_print_is_announced_again(shop):
    for _ in range(2):
        shop.printers.now[P1] = job("RUNNING")
        look(shop)
        shop.printers.now[P1] = job("FINISH")
        assert look(shop)[0] == 1


def test_a_printer_that_was_already_finished_when_first_seen_is_not_announced(shop):
    shop.printers.now[P1] = job("FINISH")
    assert look(shop) == (0, [])
    assert look(shop) == (0, [])


@pytest.mark.parametrize("ended", ["FAILED", "CANCEL", "IDLE"])
def test_a_print_that_failed_or_was_stopped_is_not_announced_and_is_forgotten(shop, ended):
    shop.printers.now[P1] = job("RUNNING")
    look(shop)
    shop.printers.now[P1] = job(ended)
    assert look(shop) == (0, [])
    shop.printers.now[P1] = job("FINISH")                                     # a later FINISH was not this print
    assert look(shop) == (0, [])


def test_a_printer_that_does_not_answer_keeps_what_was_known_of_it(shop):
    shop.printers.now[P1] = job("RUNNING")
    look(shop)
    shop.printers.now[P1] = None                                              # offline for a moment
    assert look(shop) == (0, [])
    shop.printers.now[P1] = {"job": {"state": None, "busy": False}}           # a report that says nothing yet
    assert look(shop) == (0, [])
    shop.printers.now[P1] = job("FINISH")
    assert look(shop)[0] == 1                                                 # it finished while out of sight: still announced


def test_two_printers_finishing_together_are_two_messages(shop):
    printer(shop.owner, "Bambu A1", P2)
    shop.printers.now.update({P1: job("RUNNING", "One"), P2: job("RUNNING", "Two")})
    look(shop)
    shop.printers.now.update({P1: job("FINISH", "One"), P2: job("FINISH", "Two")})
    with mock.patch("app.push.webpush") as mocked:
        assert printdone.check(shop.pool, shop.cfg) == 2
    bodies = sorted(json.loads(c.kwargs["data"])["body"] for c in mocked.call_args_list)
    assert bodies == ["Bambu A1 is klaar met printen: Two.", "Bambu P1S is klaar met printen: One."]
    assert len({json.loads(c.kwargs["data"])["kind"] for c in mocked.call_args_list}) == 2        # each has its own kind, so one cannot replace the other


def test_an_archived_printer_and_one_without_a_serial_are_not_watched(shop):
    gone = printer(shop.owner, "Old", P2)
    shop.owner.patch(f"/api/printers/{gone['id']}", json={"archived": True}, headers=H)
    printer(shop.owner, "No serial", "")
    assert [r["haspelsync_serial"] for r in printdone.printers(shop.pool)] == [P1]


def test_every_person_who_switched_it_on_is_told_and_nobody_else(shop):
    from tests.test_users import join_with_passkey
    anna = join_with_passkey(shop.app, shop.owner)
    shop.printers.now[P1] = job("RUNNING")
    look(shop)
    shop.printers.now[P1] = job("FINISH")
    with mock.patch("app.push.deliver_now", return_value={"sent": 1, "failed": 0}) as delivered:
        assert printdone.check(shop.pool, shop.cfg) == 1                     # only the owner switched it on
    told = [str(c.args[2]) for c in delivered.call_args_list]
    assert told == [shop.owner.get("/api/auth/status").get_json()["user"]["id"]] and str(anna.user_id) not in told


def test_quiet_hours_hold_the_message_back_and_do_not_drop_it(shop):
    shop.owner.put("/api/preferences", json={"quiet_hours": NIGHT}, headers=H)
    shop.printers.now[P1] = job("RUNNING")
    look(shop, at("2026-06-10 22:30"))
    shop.printers.now[P1] = job("FINISH")
    count, sent = look(shop, at("2026-06-10 23:30"))
    assert (count, sent) == (1, [])                                           # queued, nothing sent in the night
    with shop.pool.connection() as conn:
        (held,) = conn.execute("SELECT kind FROM push_outbox").fetchall()
    assert held["kind"].startswith("print_done_")


def test_without_push_configured_nothing_is_watched(owner, fresh_db, tmp_path):
    from app import create_app
    from app.db import run_migrations
    from tests.test_push import config
    run_migrations(fresh_db)
    app = create_app(config(fresh_db, tmp_path))
    try:
        assert app.config["APP_CONFIG"].push_configured is False
        assert printdone.check(app.extensions["pool"], app.config["APP_CONFIG"]) == 0
    finally:
        app.extensions["pool"].close()


# --- several workers ----------------------------------------------------------------------------------------------------------

def test_one_worker_leads_and_another_takes_over_when_the_lease_runs_out(pushapp, monkeypatch):
    pool, now = pushapp.extensions["pool"], datetime.now(timezone.utc)
    assert printdone.lead(pool, now) is True
    assert printdone.lead(pool, now + timedelta(seconds=printdone.TICK_SECONDS)) is True          # renewed by the same worker
    monkeypatch.setattr(printdone, "OWNER", "b" * 32)
    assert printdone.lead(pool, now + timedelta(seconds=printdone.TICK_SECONDS)) is False         # the other one waits
    assert printdone.lead(pool, now + timedelta(seconds=printdone.TICK_SECONDS + printdone.LEASE_SECONDS + 1)) is True


def test_a_worker_that_does_not_lead_looks_at_nothing(shop, monkeypatch):
    shop.printers.now[P1] = job("RUNNING")
    monkeypatch.setattr(printdone, "OWNER", "a" * 32)
    assert printdone.lead(shop.pool) is True
    monkeypatch.setattr(printdone, "OWNER", "b" * 32)
    asked = mock.Mock(side_effect=shop.printers)
    monkeypatch.setattr(printdone, "views", asked)
    assert look(shop) == (0, [])
    asked.assert_not_called()


def test_two_workers_that_see_the_end_at_the_same_moment_announce_it_once(shop):
    shop.printers.now[P1] = job("RUNNING")
    look(shop)
    assert printdone.finished(shop.pool, P1, job("FINISH")["job"]) is True
    assert printdone.finished(shop.pool, P1, job("FINISH")["job"]) is False


# --- where the printers are read ----------------------------------------------------------------------------------------------

def test_the_source_in_use_decides_who_is_asked(owner, pushapp, monkeypatch):
    rows = [{"haspelsync_serial": P1}]
    monkeypatch.undo()
    with mock.patch.object(haspelsync, "enabled", return_value=True), mock.patch.object(haspelsync, "watch_views", return_value={P1: "H"}) as h, \
            mock.patch.object(bambu_cloud, "active", return_value=True), mock.patch.object(bambu_live, "watch_views", return_value={P1: "B"}) as b:
        assert printdone.views(rows) == {P1: "H"} and b.call_count == 0 and h.call_count == 1
    with mock.patch.object(haspelsync, "enabled", return_value=False), mock.patch.object(bambu_cloud, "active", return_value=True), \
            mock.patch.object(bambu_live, "watch_views", return_value={P1: "B"}):
        assert printdone.views(rows) == {P1: "B"}
    with mock.patch.object(haspelsync, "enabled", return_value=False), mock.patch.object(bambu_cloud, "active", return_value=False):
        assert printdone.views(rows) == {}                                    # no source: nothing is opened


def test_a_source_that_fails_does_not_stop_the_loop(owner):
    with mock.patch.object(haspelsync, "enabled", return_value=True), \
            mock.patch.object(haspelsync, "watch_views", side_effect=haspelsync.HaspelSyncError("haspelsync.bad_reply", host_wide=True)):
        assert printdone.views([{"haspelsync_serial": P1}]) == {}
