#!/usr/bin/env python3
"""Open russia.ru in a cloud Chromium session and verify an ordinary account login.

Credentials are read only from GitHub Actions secrets. This script never submits
an event registration and never bypasses CAPTCHA or other access controls.
"""
import os
import re
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout

LOGIN_URL = "https://russia.ru/login"
EVENT_URL = "https://russia.ru/events/multizanrovyi-spektakl-shhelkuncik"
OUT = Path("artifacts")
OUT.mkdir(exist_ok=True)

login = os.getenv("RUSSIA_LOGIN", "").strip()
password = os.getenv("RUSSIA_PASSWORD", "")
if not login or not password:
    print("Missing repository secrets: RUSSIA_LOGIN and/or RUSSIA_PASSWORD.")
    sys.exit(2)

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    context = browser.new_context()
    page = context.new_page()
    page.set_default_timeout(12000)
    page.goto(LOGIN_URL, wait_until="domcontentloaded")
    page.screenshot(path=str(OUT / "login-page.png"), full_page=True)

    # Locate ordinary email/username and password fields without assuming
    # a particular frontend framework or relying on brittle CSS class names.
    password_field = page.locator('input[type="password"]').first
    if password_field.count() == 0:
        print("No password field detected on the official login page.")
        print("Login form may use a social provider or a different flow; manual review required.")
        browser.close()
        sys.exit(3)

    candidates = page.locator('input:not([type="password"]):visible')
    login_field = None
    for i in range(candidates.count()):
        field = candidates.nth(i)
        typ = (field.get_attribute("type") or "text").lower()
        name = (field.get_attribute("name") or "").lower()
        placeholder = (field.get_attribute("placeholder") or "").lower()
        aria = (field.get_attribute("aria-label") or "").lower()
        hint = " ".join([typ, name, placeholder, aria])
        if typ in ("email", "text", "tel") and any(k in hint for k in ("email", "почт", "логин", "телефон", "phone", "login")):
            login_field = field
            break
    if login_field is None:
        for i in range(candidates.count()):
            field = candidates.nth(i)
            if (field.get_attribute("type") or "text").lower() in ("email", "text", "tel"):
                login_field = field
                break

    if login_field is None:
        print("Could not identify the account-name field. No credentials were submitted.")
        browser.close()
        sys.exit(4)

    login_field.fill(login)
    password_field.fill(password)

    # Click a visible submit button whose text indicates login.
    buttons = page.locator('button:visible, input[type="submit"]:visible')
    submitted = False
    for i in range(buttons.count()):
        button = buttons.nth(i)
        label = " ".join([
            button.inner_text() if button.evaluate("(e) => e.tagName") == "BUTTON" else "",
            button.get_attribute("value") or "",
            button.get_attribute("aria-label") or "",
        ]).strip().lower()
        if re.search(r"войти|вход|log\s*in|sign\s*in", label):
            button.click()
            submitted = True
            break
    if not submitted:
        print("Could not identify the login submit button. No form was submitted.")
        page.screenshot(path=str(OUT / "login-form-unrecognized.png"), full_page=True)
        browser.close()
        sys.exit(5)

    try:
        page.wait_for_load_state("domcontentloaded", timeout=15000)
    except PlaywrightTimeout:
        pass
    page.wait_for_timeout(2500)
    page.screenshot(path=str(OUT / "after-login.png"), full_page=True)

    # A successful login should leave /login and expose an account/logout control.
    body = (page.locator("body").inner_text() or "").lower()
    url = page.url.lower()
    login_form_visible = page.locator('input[type="password"]:visible').count() > 0
    success_text = any(s in body for s in ("выйти", "личный кабинет", "мой профиль", "профиль"))
    success = ("/login" not in url and not login_form_visible) or success_text

    if success:
        print("LOGIN_CHECK: authenticated session appears to be active.")
        page.goto(EVENT_URL, wait_until="domcontentloaded")
        page.screenshot(path=str(OUT / "event-after-login.png"), full_page=True)
        event_text = (page.locator("body").inner_text() or "").lower()
        if "невозможно добавить гостя" in event_text:
            print("EVENT_CHECK: site currently displays a guest-addition restriction.")
        if "свободных мест нет" in event_text:
            print("EVENT_CHECK: site currently displays no available places.")
        print("No event registration was submitted.")
    else:
        print("LOGIN_CHECK: could not confirm authentication. Review the screenshots.")
        print("If the site shows an extra verification or unsupported login step, finish it manually; this workflow will not bypass it.")
        browser.close()
        sys.exit(6)

    browser.close()
