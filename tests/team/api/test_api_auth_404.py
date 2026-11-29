import uuid
import requests


def test_get_checks_list_without_api_key_returns_401(api):
    r = requests.get(f"{api.base_url}/api/v3/checks/", timeout=10)
    assert r.status_code == 401


def test_get_single_check_unknown_uuid_returns_404(api):
    unknown = str(uuid.uuid4())
    r = api.get_check(unknown)
    assert r.status_code == 404
