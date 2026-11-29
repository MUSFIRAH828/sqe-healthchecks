"""Second round of mutation killers (mutmut 3.8 re-run on Check.ping and Check.get_status).

After the first round, 7 of 140 mutants survived. One is equivalent
(get_status__mutmut_17: with_started=False -> None, both are falsy in get_grace_start).
The tests below kill the other six by asserting fields that were written but never checked.
"""
import uuid
from datetime import timedelta as td

from hc.api.models import Check, Ping


def _ping(check, action="success", body=b"", rid=None, exitstatus=None):
    check.ping("1.2.3.4", "http", "GET", "unit-test", body, action, rid, exitstatus)
    return Check.objects.get(id=check.id)


def test_start_ping_stores_the_run_id_on_the_check(make_check):
    # kills ping__mutmut_15 (last_start_rid = None)
    rid = uuid.uuid4()
    check = _ping(make_check(status="new"), action="start", rid=rid)
    assert check.last_start_rid == rid


def test_success_ping_sets_alert_after_to_the_next_deadline(make_check):
    # kills ping__mutmut_58 (alert_after = None)
    check = _ping(make_check(status="up", timeout=td(hours=1), grace=td(minutes=5)))
    assert check.alert_after is not None
    assert check.alert_after == check.last_ping + td(hours=1) + td(minutes=5)


def test_body_with_invalid_utf8_is_decoded_with_replacement(make_check):
    # kills ping__mutmut_68 and ping__mutmut_69 (unknown error handler -> LookupError)
    check = _ping(make_check(status="up"), body=b"\xff\xfe please confirm")
    assert check.has_confirmation_link is True
    assert Ping.objects.filter(owner=check).count() == 1


def test_ping_row_stores_rid_and_exit_status(make_check):
    # kills ping__mutmut_98 (ping.rid = None) and ping__mutmut_99 (ping.exitstatus = None)
    rid = uuid.uuid4()
    check = _ping(make_check(status="up"), action="fail", rid=rid, exitstatus=3)
    ping = Ping.objects.get(owner=check)
    assert ping.rid == rid
    assert ping.exitstatus == 3
