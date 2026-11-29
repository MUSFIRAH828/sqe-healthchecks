"""Unit tests for the views of the two workflows (hc/api/views.py): ping and create/read/update/delete check.

These run in-process with the Django test client, so they count for coverage.
They cover FR1-FR11, BR1-BR5 and the extra ping rules found in the view code:
  - exit status above 255 gives 400, above 0 means fail
  - a check that accepts POST only ignores GET pings
  - keyword filters on the ping body choose the action
  - ping by project key and slug, with ?create=1 auto-creation limited to twice the check limit
"""
import json
from datetime import timedelta as td

import pytest
from django.utils.timezone import now

from hc.accounts.models import Profile
from hc.api.models import Check, Ping

API = "/api/v3/checks/"


@pytest.fixture
def keys(project):
    rw = project.set_api_key()
    ro = project.set_api_key_readonly()
    project.save()
    return {"rw": rw, "ro": ro}


@pytest.fixture
def ping_key(project):
    key = project.set_ping_key()
    project.save()
    return key


def call(client, method, url, key=None, body=None):
    headers = {"HTTP_X_API_KEY": key} if key else {}
    data = json.dumps(body) if body is not None else ""
    return getattr(client, method)(url, data, content_type="application/json", **headers)


# ======================= ping view (workflow 2) ===============================================

def test_ping_unknown_code_is_404(client, db):
    assert client.get("/ping/00000000-0000-0000-0000-000000000000").status_code == 404


def test_success_ping_returns_ok_and_marks_check_up(client, make_check):
    check = make_check(status="new")
    r = client.get(f"/ping/{check.code}")
    assert r.status_code == 200 and r.content == b"OK"
    assert r["Access-Control-Allow-Origin"] == "*"
    check.refresh_from_db()
    assert check.status == "up" and check.n_pings == 1


@pytest.mark.parametrize("suffix,status", [("/fail", "down"), ("/start", "new"), ("/log", "new"), ("/0", "up")])
def test_ping_url_variants(client, make_check, suffix, status):
    check = make_check(status="new")
    assert client.get(f"/ping/{check.code}{suffix}").status_code == 200
    check.refresh_from_db()
    assert check.status == status and check.n_pings == 1


@pytest.mark.parametrize("code,expected", [(1, "down"), (255, "down"), (256, None)])
def test_ping_exit_status_boundaries(client, make_check, code, expected):
    check = make_check(status="up", last_ping=now())
    r = client.get(f"/ping/{check.code}/{code}")
    check.refresh_from_db()
    if expected is None:
        assert r.status_code == 400
        assert check.status == "up" and check.n_pings == 0      # untouched
    else:
        assert r.status_code == 200 and check.status == expected


def test_ping_with_valid_rid_is_accepted(client, make_check, new_rid):
    check = make_check()
    assert client.get(f"/ping/{check.code}?rid={new_rid()}").status_code == 200


def test_ping_with_invalid_rid_is_400(client, make_check):
    check = make_check()
    r = client.get(f"/ping/{check.code}?rid=not-a-uuid")
    assert r.status_code == 400
    check.refresh_from_db()
    assert check.n_pings == 0


def test_ping_without_ping_body_limit_sends_no_limit_header(client, make_check, settings):
    settings.PING_BODY_LIMIT = None
    check = make_check()
    assert "Ping-Body-Limit" not in client.get(f"/ping/{check.code}")


def test_ping_with_ping_body_limit_sends_the_header(client, make_check, settings):
    settings.PING_BODY_LIMIT = 100
    check = make_check()
    assert client.get(f"/ping/{check.code}")["Ping-Body-Limit"] == "100"


def test_remote_address_is_taken_from_x_forwarded_for(client, make_check):
    check = make_check()
    client.get(f"/ping/{check.code}", HTTP_X_FORWARDED_FOR="203.0.113.7, 10.0.0.1")
    assert Ping.objects.get(owner=check).remote_addr == "203.0.113.7"


def test_ipv4_with_port_has_the_port_removed(client, make_check):
    check = make_check()
    client.get(f"/ping/{check.code}", HTTP_X_FORWARDED_FOR="203.0.113.7:51234")
    assert Ping.objects.get(owner=check).remote_addr == "203.0.113.7"


def test_check_that_accepts_post_only_ignores_get(client, make_check):
    check = make_check(status="new", methods="POST")
    assert client.get(f"/ping/{check.code}").status_code == 200
    check.refresh_from_db()
    assert check.status == "new" and check.last_ping is None
    assert Ping.objects.get(owner=check).kind == "ign"


def test_check_that_accepts_post_only_processes_post(client, make_check):
    check = make_check(status="new", methods="POST")
    client.post(f"/ping/{check.code}", "hello", content_type="text/plain")
    check.refresh_from_db()
    assert check.status == "up"


KW = dict(filter_http_body=True, failure_kw="ERROR", success_kw="DONE", start_kw="BEGIN")


@pytest.mark.parametrize("body,status", [("job ERROR", "down"), ("job DONE", "up"), ("BEGIN job", "new")])
def test_body_keywords_choose_the_action(client, make_check, body, status):
    check = make_check(status="new", **KW)
    client.post(f"/ping/{check.code}", body, content_type="text/plain")
    check.refresh_from_db()
    assert check.status == status


def test_body_without_keyword_is_ignored_by_default(client, make_check):
    check = make_check(status="new", **KW)
    client.post(f"/ping/{check.code}", "nothing special", content_type="text/plain")
    check.refresh_from_db()
    assert check.status == "new"
    assert Ping.objects.get(owner=check).kind == "ign"


def test_body_without_keyword_fails_when_default_fail_is_on(client, make_check):
    check = make_check(status="up", last_ping=now(), filter_default_fail=True, **KW)
    client.post(f"/ping/{check.code}", "nothing special", content_type="text/plain")
    check.refresh_from_db()
    assert check.status == "down"


def test_paused_check_with_manual_resume_ignores_a_view_ping(client, make_check):
    check = make_check(status="paused", manual_resume=True)
    client.get(f"/ping/{check.code}")
    check.refresh_from_db()
    assert check.status == "paused"


# ======================= ping by project key and slug ==========================================

def test_ping_by_slug_finds_the_check(client, project, ping_key, make_check):
    check = make_check(status="new", slug="nightly-backup")
    assert client.get(f"/ping/{ping_key}/nightly-backup").status_code == 200
    check.refresh_from_db()
    assert check.status == "up"


def test_ping_by_slug_unknown_slug_is_404(client, project, ping_key):
    assert client.get(f"/ping/{ping_key}/no-such-check").status_code == 404


def test_ping_by_slug_uppercase_slug_is_400(client, project, ping_key):
    assert client.get(f"/ping/{ping_key}/Nightly").status_code == 400


def test_ping_by_slug_create_makes_a_check_and_returns_201(client, project, ping_key):
    r = client.get(f"/ping/{ping_key}/brand-new?create=1")
    assert r.status_code == 201 and r.content == b"Created"
    assert Check.objects.filter(project=project, slug="brand-new").count() == 1


def test_ping_by_slug_create_twice_does_not_duplicate(client, project, ping_key):
    client.get(f"/ping/{ping_key}/same-one?create=1")
    r = client.get(f"/ping/{ping_key}/same-one?create=1")
    assert r.status_code == 200
    assert Check.objects.filter(project=project, slug="same-one").count() == 1


def test_ping_by_slug_create_with_unknown_project_key_is_404(client, db):
    assert client.get("/ping/unknownkey/some-slug?create=1").status_code == 404


def test_ping_by_slug_create_stops_at_twice_the_check_limit(client, project, ping_key):
    profile = Profile.objects.for_user(project.owner)
    profile.check_limit = 1
    profile.save()
    assert client.get(f"/ping/{ping_key}/one?create=1").status_code == 201
    assert client.get(f"/ping/{ping_key}/two?create=1").status_code == 201
    assert client.get(f"/ping/{ping_key}/three?create=1").status_code == 404   # 2 x limit reached
    assert Check.objects.filter(project=project).count() == 2


def test_ping_by_slug_with_two_checks_of_the_same_slug_is_409(client, project, ping_key, make_check):
    make_check(slug="dup")
    make_check(slug="dup")
    assert client.get(f"/ping/{ping_key}/dup").status_code == 409


def test_ping_by_slug_fail_variant(client, project, ping_key, make_check):
    check = make_check(status="up", slug="job", last_ping=now())
    assert client.get(f"/ping/{ping_key}/job/fail").status_code == 200
    check.refresh_from_db()
    assert check.status == "down"


# ======================= create check (workflow 1) =============================================

def test_create_with_schedule_uses_the_cron_kind(client, keys, project):
    r = call(client, "post", API, keys["rw"], {"name": "cron", "schedule": "5 4 * * *", "tz": "UTC"})
    assert r.status_code == 201
    assert Check.objects.get(project=project, name="cron").kind == "cron"


def test_create_with_on_calendar_schedule_uses_the_oncalendar_kind(client, keys, project):
    r = call(client, "post", API, keys["rw"], {"name": "oc", "schedule": "Mon *-*-* 04:00"})
    assert r.status_code == 201
    assert Check.objects.get(project=project, name="oc").kind == "oncalendar"


@pytest.mark.parametrize("schedule", ["99 99 * * *", "not a schedule"])
def test_create_with_invalid_schedule_is_400(client, keys, project, schedule):
    r = call(client, "post", API, keys["rw"], {"name": "bad", "schedule": schedule})
    assert r.status_code == 400
    assert Check.objects.filter(project=project).count() == 0


def test_create_with_invalid_timezone_is_400(client, keys, project):
    r = call(client, "post", API, keys["rw"], {"name": "tz", "schedule": "5 4 * * *", "tz": "Mars/Olympus"})
    assert r.status_code == 400


def test_create_with_nul_character_in_name_is_400(client, keys, project):
    r = call(client, "post", API, keys["rw"], {"name": "bad\u0000name"})
    assert r.status_code == 400


def test_create_with_null_value_is_400(client, keys, project):
    r = call(client, "post", API, keys["rw"], {"name": None})
    assert r.status_code == 400


@pytest.mark.parametrize("body,fragment", [
    ({"timeout": 59}, "timeout is too small"),
    ({"timeout": 31536001}, "timeout is too large"),
    ({"name": "x" * 101}, "name is too long"),
    ({"name": 5}, "name is not a string"),
    ({"timeout": "soon"}, "timeout is not a number"),
    ({"unique": ["colour"]}, "an item in 'unique' has unexpected value"),
    ({"unique": "name"}, "unique is not an array"),
    ({"manual_resume": "yes"}, "manual_resume is not a boolean"),
    ({"slug": "Bad Slug"}, "slug does not match pattern"),
])
def test_rejected_input_error_message_says_what_to_correct(client, keys, project, body, fragment):
    r = call(client, "post", API, keys["rw"], body)
    assert r.status_code == 400
    assert fragment in r.json()["error"]
    assert Check.objects.filter(project=project).count() == 0


@pytest.mark.parametrize("field,value", [
    ("name", "one"), ("slug", "one-slug"), ("tags", "a b"), ("timeout", 3600), ("grace", 600),
])
def test_unique_on_each_field_returns_the_existing_check(client, keys, project, field, value):
    body = {"name": "one", "slug": "one-slug", "tags": "a b", "timeout": 3600, "grace": 600}
    first = call(client, "post", API, keys["rw"], dict(body, unique=[field]))
    second = call(client, "post", API, keys["rw"], dict(body, unique=[field]))
    assert first.status_code == 201 and second.status_code == 200
    assert Check.objects.filter(project=project).count() == 1


def test_unique_with_a_missing_field_creates_a_new_check(client, keys, project):
    call(client, "post", API, keys["rw"], {"name": "a", "unique": ["name"]})
    r = call(client, "post", API, keys["rw"], {"unique": ["name"]})        # no name: cannot match
    assert r.status_code == 201
    assert Check.objects.filter(project=project).count() == 2


def test_channels_star_empty_and_invalid(client, keys, project):
    ok = call(client, "post", API, keys["rw"], {"name": "c1", "channels": "*"})
    empty = call(client, "post", API, keys["rw"], {"name": "c2", "channels": ""})
    bad = call(client, "post", API, keys["rw"], {"name": "c3", "channels": "nope"})
    blank = call(client, "post", API, keys["rw"], {"name": "c4", "channels": ","})
    assert ok.status_code == 201 and empty.status_code == 201
    assert bad.status_code == 400 and "invalid channel identifier" in bad.json()["error"]
    assert blank.status_code == 400 and "empty channel identifier" in blank.json()["error"]


def test_deprecated_subject_fields_map_to_keywords(client, keys, project):
    r = call(client, "post", API, keys["rw"], {"name": "kw", "subject": "OK", "subject_fail": "BAD"})
    assert r.status_code == 201
    check = Check.objects.get(project=project, name="kw")
    assert (check.success_kw, check.failure_kw, check.filter_subject) == ("OK", "BAD", True)


# ======================= read, update, delete ==================================================

def test_list_filters_by_tag_and_slug(client, keys, project, make_check):
    make_check(tags="prod web", slug="a")
    make_check(tags="dev", slug="b")
    by_tag = client.get(API + "?tag=prod", HTTP_X_API_KEY=keys["ro"]).json()["checks"]
    by_slug = client.get(API + "?slug=b", HTTP_X_API_KEY=keys["ro"]).json()["checks"]
    assert [c["slug"] for c in by_tag] == ["a"]
    assert [c["slug"] for c in by_slug] == ["b"]


def test_list_with_nul_in_filter_is_400(client, keys):
    assert client.get(API + "?tag=a%00b", HTTP_X_API_KEY=keys["ro"]).status_code == 400
    assert client.get(API + "?slug=a%00b", HTTP_X_API_KEY=keys["ro"]).status_code == 400


def test_read_one_check_and_read_back_after_a_ping(client, keys, make_check):
    check = make_check(status="new")
    client.get(f"/ping/{check.code}")
    r = client.get(f"{API}{check.code}", HTTP_X_API_KEY=keys["ro"])
    assert r.status_code == 200
    assert r.json()["status"] == "up" and r.json()["n_pings"] == 1


def test_read_one_check_unknown_is_404(client, keys):
    r = client.get(f"{API}00000000-0000-0000-0000-000000000000", HTTP_X_API_KEY=keys["ro"])
    assert r.status_code == 404


def test_read_check_of_another_project_is_403(client, keys, make_check, db):
    from django.contrib.auth.models import User
    from hc.accounts.models import Project
    other = Project.objects.create(owner=User.objects.create(username="bob", email="bob@example.com"), name="other", badge_key="other-bk")
    foreign = Check.objects.create(project=other, name="foreign")
    assert client.get(f"{API}{foreign.code}", HTTP_X_API_KEY=keys["ro"]).status_code == 403
    assert call(client, "post", f"{API}{foreign.code}", keys["rw"], {"name": "x"}).status_code == 403
    assert call(client, "delete", f"{API}{foreign.code}", keys["rw"]).status_code == 403


def test_read_by_unique_key(client, keys, make_check):
    check = make_check(name="by key")
    ok = client.get(f"{API}{check.unique_key}", HTTP_X_API_KEY=keys["ro"])
    missing = client.get(f"{API}{'a' * 40}", HTTP_X_API_KEY=keys["ro"])
    assert ok.status_code == 200 and ok.json()["name"] == "by key"
    assert missing.status_code == 404


def test_update_check_changes_the_fields_and_keeps_the_rest(client, keys, make_check):
    check = make_check(name="old", status="up", last_ping=now())
    r = call(client, "post", f"{API}{check.code}", keys["rw"], {"name": "new name", "timeout": 7200, "grace": 120})
    assert r.status_code == 200
    check.refresh_from_db()
    assert (check.name, check.timeout, check.grace, check.status) == ("new name", td(hours=2), td(minutes=2), "up")


def test_update_check_with_invalid_value_is_400_and_changes_nothing(client, keys, make_check):
    check = make_check(name="keep")
    r = call(client, "post", f"{API}{check.code}", keys["rw"], {"timeout": 10})
    assert r.status_code == 400
    check.refresh_from_db()
    assert check.name == "keep"


def test_update_check_with_bad_channel_is_400(client, keys, make_check):
    check = make_check()
    assert call(client, "post", f"{API}{check.code}", keys["rw"], {"channels": "nope"}).status_code == 400


def test_update_with_read_only_key_is_401(client, keys, make_check):
    check = make_check(name="same")
    assert call(client, "post", f"{API}{check.code}", keys["ro"], {"name": "x"}).status_code == 401
    check.refresh_from_db()
    assert check.name == "same"


def test_delete_check_removes_it(client, keys, project, make_check):
    check = make_check()
    r = call(client, "delete", f"{API}{check.code}", keys["rw"])
    assert r.status_code == 200
    assert Check.objects.filter(project=project, code=check.code).count() == 0


def test_delete_with_read_only_key_is_401(client, keys, project, make_check):
    check = make_check()
    assert call(client, "delete", f"{API}{check.code}", keys["ro"]).status_code == 401
    assert Check.objects.filter(code=check.code).count() == 1


def test_pause_of_check_in_another_project_is_403(client, keys, db):
    from django.contrib.auth.models import User
    from hc.accounts.models import Project
    other = Project.objects.create(owner=User.objects.create(username="eve", email="eve@example.com"), name="o2", badge_key="o2-bk")
    foreign = Check.objects.create(project=other, name="f", status="up")
    assert call(client, "post", f"{API}{foreign.code}/pause", keys["rw"]).status_code == 403
    assert call(client, "post", f"{API}{foreign.code}/resume", keys["rw"]).status_code == 403
    foreign.refresh_from_db()
    assert foreign.status == "up"


def test_list_pings_endpoint(client, keys, make_check, project):
    Profile.objects.for_user(project.owner)          # the pings view reads the owner's ping log limit
    check = make_check()
    client.get(f"/ping/{check.code}")
    r = client.get(f"{API}{check.code}/pings/", HTTP_X_API_KEY=keys["rw"])
    assert r.status_code == 200 and len(r.json()["pings"]) == 1


# ======================= remaining branches ===================================================

def test_unparsable_remote_address_is_stored_as_sent(client, make_check):
    check = make_check()
    client.get(f"/ping/{check.code}", HTTP_X_FORWARDED_FOR="not-an-ip")
    assert Ping.objects.get(owner=check).remote_addr == "not-an-ip"


def test_tag_filter_is_exact_even_when_the_database_filter_is_approximate(client, keys, make_check):
    make_check(tags="production", slug="p")
    make_check(tags="prod", slug="q")
    found = client.get(API + "?tag=prod", HTTP_X_API_KEY=keys["ro"]).json()["checks"]
    assert [c["slug"] for c in found] == ["q"]


def test_channels_can_be_given_by_code_or_by_name(client, keys, project):
    from hc.api.models import Channel
    one = Channel.objects.create(project=project, kind="email", value="a@example.com", name="ops")
    two = Channel.objects.create(project=project, kind="email", value="b@example.com", name="dev")
    r = call(client, "post", API, keys["rw"], {"name": "with channels", "channels": f"{one.code},dev"})
    assert r.status_code == 201
    check = Check.objects.get(project=project, name="with channels")
    assert set(check.channel_set.all()) == {one, two}


def test_channel_name_used_twice_is_rejected(client, keys, project):
    from hc.api.models import Channel
    Channel.objects.create(project=project, kind="email", value="a@example.com", name="same")
    Channel.objects.create(project=project, kind="email", value="b@example.com", name="same")
    r = call(client, "post", API, keys["rw"], {"name": "dup channel", "channels": "same"})
    assert r.status_code == 400 and "non-unique channel identifier" in r.json()["error"]


def test_update_of_a_check_deleted_in_the_meantime_is_404(client, keys, make_check, monkeypatch):
    check = make_check()

    def gone(*args, **kwargs):
        raise Check.NotUpdated()

    monkeypatch.setattr("hc.api.views._update", gone)
    assert call(client, "post", f"{API}{check.code}", keys["rw"], {"name": "x"}).status_code == 404


def test_old_api_version_generates_the_slug_from_the_name(client, keys, project):
    r = call(client, "post", "/api/v1/checks/", keys["rw"], {"name": "Nightly Backup", "timeout": 3600})
    assert r.status_code == 201
    assert Check.objects.get(project=project, name="Nightly Backup").slug == "nightly-backup"
