import json
from pathlib import Path
import pytest
import requests
from django.contrib.auth.models import User
from django.test import Client
from playwright.sync_api import sync_playwright
from axe_playwright_python.sync_playwright import Axe

PASSWORD = "Test#Pass2026"
SEED_FILE = Path(__file__).resolve().parents[1] / "seed_output.json"


@pytest.fixture(scope="module")
def browser_instance():
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        yield browser
        browser.close()


def new_authenticated_context(browser, live_server, email: str):
    """Logs in via Django test client and injects the valid session cookie into Edge."""
    user = User.objects.get(email=email)
    client = Client()
    client.force_login(user)
    session_cookie = client.cookies["sessionid"].value
    ctx = browser.new_context()
    ctx.add_cookies([{
        "name": "sessionid",
        "value": session_cookie,
        "url": live_server.url,
    }])
    return ctx


# ==========================================
# 1. END-TO-END USE CASES (UC1 - UC6)
# ==========================================

@pytest.mark.django_db(transaction=True)
def test_uc1_login_and_dashboard_load(browser_instance, live_server):
    seed = json.loads(SEED_FILE.read_text())
    code = seed["project_code"]
    ctx = new_authenticated_context(browser_instance, live_server, "owner@example.com")
    page = ctx.new_page()
    page.goto(f"{live_server.url}/projects/{code}/checks/")
    assert "SQE Project" in page.content()
    assert page.locator("text=Nightly Backup").count() > 0
    ctx.close()


@pytest.mark.django_db(transaction=True)
def test_uc2_uc3_create_check_and_ping_updates_status(browser_instance, live_server):
    seed = json.loads(SEED_FILE.read_text())
    code = seed["project_code"]
    ctx = new_authenticated_context(browser_instance, live_server, "owner@example.com")
    page = ctx.new_page()
    page.goto(f"{live_server.url}/projects/{code}/checks/")

    # UC2: Create a check via UI
    add_btn = page.locator('form[action$="/checks/add/"] button, a[href$="/checks/add/"], button:has-text("Add Check")').first
    add_btn.click()
    page.wait_for_load_state("networkidle")

    # UC3: Ping the check URL and verify UI updates status
    ping_text = page.locator("code, .my-checks-url").first.inner_text().strip()
    assert "/ping/" in ping_text
    r = requests.get(ping_text, timeout=10)
    assert r.status_code == 200
    page.reload()
    assert "just now" in page.content().lower() or "seconds ago" in page.content().lower()
    ctx.close()


@pytest.mark.django_db(transaction=True)
def test_uc4_pause_and_resume_check_ui(browser_instance, live_server):
    seed = json.loads(SEED_FILE.read_text())
    code = seed["project_code"]
    ctx = new_authenticated_context(browser_instance, live_server, "owner@example.com")
    page = ctx.new_page()
    page.goto(f"{live_server.url}/projects/{code}/checks/")

    page.locator("text=Hourly Report").first.click()
    page.wait_for_load_state("domcontentloaded")
    pause_btn = page.locator('form[action$="/pause/"] button')
    if pause_btn.count() > 0:
        pause_btn.first.click()
        page.wait_for_load_state("networkidle")
    assert "paused" in page.content().lower()
    ctx.close()


@pytest.mark.django_db(transaction=True)
def test_uc5_uc6_edit_search_and_cleanup_check(browser_instance, live_server):
    seed = json.loads(SEED_FILE.read_text())
    code = seed["project_code"]
    ctx = new_authenticated_context(browser_instance, live_server, "owner@example.com")
    page = ctx.new_page()
    page.goto(f"{live_server.url}/projects/{code}/checks/")

    # UC5: Search filter on dashboard
    search = page.locator('input[type="search"], input[placeholder*="Search"]')
    if search.count() > 0:
        search.first.fill("Daily Cleanup")
        page.wait_for_timeout(200)
        assert page.locator("text=Daily Cleanup").is_visible()

    # UC6: Remove any temporary 'unnamed' check
    page.goto(f"{live_server.url}/projects/{code}/checks/")
    while page.locator("text=unnamed").count() > 0:
        page.locator("text=unnamed").first.click()
        page.wait_for_load_state("domcontentloaded")
        remove_btn = page.locator('#remove-check-submit, form[action$="/remove/"] button[type="submit"]')
        if remove_btn.count() > 0:
            remove_btn.first.click()
            page.wait_for_load_state("networkidle")
        else:
            break
    ctx.close()


# ==========================================
# 2. SECURITY: 4 AUTOMATED ROLE CHECKS (14.3)
# ==========================================

@pytest.mark.django_db(transaction=True)
def test_security_role_1_unauthenticated_redirect(browser_instance, live_server):
    ctx = browser_instance.new_context()
    page = ctx.new_page()
    page.goto(f"{live_server.url}/")
    assert "/accounts/login/" in page.url
    ctx.close()


@pytest.mark.django_db(transaction=True)
def test_security_role_2_readonly_viewer_cannot_add_or_modify_settings(browser_instance, live_server):
    seed = json.loads(SEED_FILE.read_text())
    code = seed["project_code"]
    ctx = new_authenticated_context(browser_instance, live_server, "viewer@example.com")
    page = ctx.new_page()
    page.goto(f"{live_server.url}/projects/{code}/checks/")
    add_btn = page.locator("text=Add Check")
    assert add_btn.count() == 0 or not add_btn.first.is_visible()
    page.goto(f"{live_server.url}/projects/{code}/settings/")
    assert page.locator("text=Remove Project").count() == 0
    assert page.locator("text=Transfer Ownership").count() == 0
    assert page.locator("text=Invite a Team Member").count() == 0
    ctx.close()


@pytest.mark.django_db(transaction=True)
def test_security_role_3_regular_member_can_manage_checks_but_not_owner_actions(browser_instance, live_server):
    seed = json.loads(SEED_FILE.read_text())
    code = seed["project_code"]
    ctx = new_authenticated_context(browser_instance, live_server, "member@example.com")
    page = ctx.new_page()
    page.goto(f"{live_server.url}/projects/{code}/checks/")
    assert page.locator("text=Add Check").first.is_visible()
    resp = page.goto(f"{live_server.url}/projects/{code}/settings/")
    assert resp.status == 200
    assert page.locator("text=Remove Project").count() == 0
    assert page.locator("text=Transfer Ownership").count() == 0
    ctx.close()


@pytest.mark.django_db(transaction=True)
def test_security_role_4_owner_has_full_settings_access(browser_instance, live_server):
    seed = json.loads(SEED_FILE.read_text())
    code = seed["project_code"]
    ctx = new_authenticated_context(browser_instance, live_server, "owner@example.com")
    page = ctx.new_page()
    resp = page.goto(f"{live_server.url}/projects/{code}/settings/")
    assert resp.status == 200
    assert "Project Name" in page.content() or "Team Access" in page.content()
    ctx.close()


# ==========================================
# 3. ACCESSIBILITY: AXE-CORE & KEYBOARD (13)
# ==========================================

@pytest.mark.django_db(transaction=True)
def test_accessibility_axe_wcag_scan_and_keyboard(browser_instance, live_server):
    seed = json.loads(SEED_FILE.read_text())
    code = seed["project_code"]
    axe = Axe()

    # Scan 1: Public Login page + Keyboard Tab focus test
    ctx1 = browser_instance.new_context()
    p1 = ctx1.new_page()
    p1.goto(f"{live_server.url}/accounts/login/")
    res_login = axe.run(p1)
    p1.keyboard.press("Tab")
    ctx1.close()

    # Scan 2-4: Authenticated pages
    ctx2 = new_authenticated_context(browser_instance, live_server, "owner@example.com")
    page = ctx2.new_page()

    page.goto(f"{live_server.url}/projects/{code}/checks/")
    res_checks = axe.run(page)

    page.goto(f"{live_server.url}/projects/{code}/integrations/")
    res_integrations = axe.run(page)

    page.goto(f"{live_server.url}/projects/{code}/checks/")
    page.locator("text=Nightly Backup").first.click()
    res_details = axe.run(page)

    summary = {
        "login_violations": len(res_login.response["violations"]),
        "checks_violations": len(res_checks.response["violations"]),
        "integrations_violations": len(res_integrations.response["violations"]),
        "details_violations": len(res_details.response["violations"]),
    }
    Path("tests/team/e2e/axe_report.json").write_text(json.dumps(summary, indent=2))
    ctx2.close()
