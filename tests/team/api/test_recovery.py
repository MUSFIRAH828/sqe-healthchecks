import pytest
from django.db import OperationalError
from hc.accounts.models import Project
from hc.api.models import Check, Ping
from django.contrib.auth.models import User

@pytest.mark.django_db(transaction=True)
def test_ping_failure_then_retry_leaves_no_half_state(monkeypatch):
    user = User.objects.create_user(username="rec_user", email="rec@example.com", password="pw")
    project = Project.objects.create(owner=user, name="Recovery Project")
    check = Check.objects.create(project=project, name="recovery")
    before = (check.status, check.n_pings, check.last_ping)

    def boom(self, *a, **kw):
        raise OperationalError("database unavailable")

    monkeypatch.setattr(Ping, "save", boom)
    with pytest.raises(OperationalError):
        check.ping("1.2.3.4", "http", "GET", "ua", b"", "success", None)

    check.refresh_from_db()
    assert (check.status, check.n_pings, check.last_ping) == before
    assert Ping.objects.filter(owner=check).count() == 0

    monkeypatch.undo()
    check.ping("1.2.3.4", "http", "GET", "ua", b"", "success", None)
    check.refresh_from_db()
    assert check.status == "up" and check.n_pings == 1
    assert Ping.objects.filter(owner=check).count() == 1
    assert Check.objects.filter(project=project, name="recovery").count() == 1
