"""State transition tests for a Check (business rule BR3, risk P2).

Stored states: new, up, down, paused. For every state this file tests each allowed event and at
least one disallowed or no-op event, so the state model in docs/openapi.yaml and the report
(section 8.4) is fully executed.

Events: success ping, fail ping, start ping, log ping, pause, resume (API), time passing.
A flip row is expected only when the stored status really changes (pause and resume also create one).
"""
import json
from datetime import timedelta as td

import pytest
from django.utils.timezone import now

from hc.api.models import Check, Flip, Ping


@pytest.fixture
def keys(project):
    rw = project.set_api_key()
    ro = project.set_api_key_readonly()
    project.save()
    return {"rw": rw, "ro": ro}


def api_post(client, check, action, key):
    return client.post(f"/api/v3/checks/{check.code}/{action}", "", content_type="application/json",
                       HTTP_X_API_KEY=key)


# ---- ping events: every stored state x every ping action -----------------------------------
# (from state, manual_resume, action, expected status, expected last_ping set?, expected kind of logged ping)
PING_TRANSITIONS = [
    ("new", False, "success", "up", True, None),
    ("new", False, "fail", "down", True, "fail"),
    ("new", False, "start", "new", False, "start"),
    ("new", False, "log", "new", False, "log"),
    ("up", False, "success", "up", True, None),
    ("up", False, "fail", "down", True, "fail"),
    ("up", False, "start", "up", True, "start"),
    ("up", False, "log", "up", True, "log"),
    ("down", False, "success", "up", True, None),
    ("down", False, "fail", "down", True, "fail"),
    ("down", False, "start", "down", True, "start"),
    ("down", False, "log", "down", True, "log"),
    ("paused", False, "success", "up", True, None),
    ("paused", False, "fail", "down", True, "fail"),
    ("paused", True, "success", "paused", False, "ign"),
    ("paused", True, "fail", "paused", False, "ign"),
    ("paused", True, "start", "paused", False, "ign"),
    ("paused", True, "log", "paused", False, "ign"),
]


@pytest.mark.parametrize("state,manual,action,expected,last_ping_set,kind", PING_TRANSITIONS)
def test_ping_event_from_every_state(make_check, do_ping, state, manual, action, expected, last_ping_set, kind):
    # "up" and "down" checks have been pinged before, so they carry a last_ping
    seed = {"last_ping": now()} if state in ("up", "down") else {}
    check = make_check(status=state, manual_resume=manual, **seed)
    flips_before = Flip.objects.filter(owner=check).count()

    do_ping(check, action)

    assert check.status == expected
    assert (check.last_ping is not None) == last_ping_set
    assert check.n_pings == 1                       # every accepted or ignored ping is counted
    assert Ping.objects.get(owner=check).kind == kind
    changed = expected != state
    assert Flip.objects.filter(owner=check).count() == flips_before + (1 if changed else 0)


# ---- pause ------------------------------------------------------------------------------------
@pytest.mark.parametrize("state", ["new", "up", "down"])
def test_pause_is_allowed_from_new_up_and_down(client, keys, make_check, state):
    check = make_check(status=state, last_start=now())
    r = api_post(client, check, "pause", keys["rw"])
    assert r.status_code == 200
    check.refresh_from_db()
    assert check.status == "paused"
    assert check.last_start is None                 # pausing clears the running mark
    assert check.alert_after is None
    assert Flip.objects.filter(owner=check, new_status="paused").count() == 1


def test_pause_of_an_already_paused_check_is_a_no_op(client, keys, make_check):
    check = make_check(status="paused")
    r = api_post(client, check, "pause", keys["rw"])
    assert r.status_code == 200
    check.refresh_from_db()
    assert check.status == "paused"
    assert Flip.objects.filter(owner=check).count() == 0      # no new flip


# ---- resume -----------------------------------------------------------------------------------
def test_resume_of_a_paused_check_gives_new_and_clears_last_ping(client, keys, make_check):
    check = make_check(status="paused", last_ping=now(), last_start=now())
    r = api_post(client, check, "resume", keys["rw"])
    assert r.status_code == 200
    check.refresh_from_db()
    assert check.status == "new"
    assert check.last_ping is None
    assert check.last_start is None
    assert Flip.objects.filter(owner=check, new_status="new").count() == 1


@pytest.mark.parametrize("state", ["new", "up", "down"])
def test_resume_is_rejected_from_every_state_that_is_not_paused(client, keys, make_check, state):
    seed = {"last_ping": now()} if state in ("up", "down") else {}
    check = make_check(status=state, **seed)
    r = api_post(client, check, "resume", keys["rw"])
    assert r.status_code == 409
    check.refresh_from_db()
    assert check.status == state
    assert (check.last_ping is not None) == bool(seed)         # nothing changed
    assert Flip.objects.filter(owner=check).count() == 0


# ---- read-only key may not change state ------------------------------------------------------
@pytest.mark.parametrize("action,state", [("pause", "up"), ("resume", "paused")])
def test_read_only_key_cannot_change_state(client, keys, make_check, action, state):
    check = make_check(status=state, last_ping=now())
    r = api_post(client, check, action, keys["ro"])
    assert r.status_code == 401
    check.refresh_from_db()
    assert check.status == state


# ---- time passing -----------------------------------------------------------------------------
def test_up_check_is_up_inside_timeout_and_down_after_grace(make_check):
    check = make_check(status="up", last_ping=now() - td(minutes=30))     # timeout 1 h, grace 5 min
    assert check.get_status() == "up"
    check.last_ping = now() - td(hours=1, minutes=2)                      # inside grace
    assert check.get_status() == "grace"
    check.last_ping = now() - td(hours=1, minutes=6)                      # grace is over
    assert check.get_status() == "down"
    check.refresh_from_db()
    assert check.status == "up"          # stored status changes only when a job (sendalerts) runs


# ---- full life cycle --------------------------------------------------------------------------
def test_full_life_cycle_new_up_down_paused_new(client, keys, make_check, do_ping):
    check = make_check(status="new")
    do_ping(check, "success")
    assert check.status == "up"
    do_ping(check, "fail")
    assert check.status == "down"
    assert api_post(client, check, "pause", keys["rw"]).status_code == 200
    check.refresh_from_db()
    assert check.status == "paused"
    assert api_post(client, check, "resume", keys["rw"]).status_code == 200
    check.refresh_from_db()
    assert check.status == "new"
    assert check.last_ping is None
    assert check.n_pings == 2
    assert Check.objects.filter(project=check.project).count() == 1
