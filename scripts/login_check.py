#!/usr/bin/env python3
"""Open russia.ru and locate its Yandex ID sign-in handoff.

This diagnostic deliberately does not collect Yandex credentials, OTPs, cookies,
or tokens, and does not submit an event registration.
"""
import re
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout

LOGIN_URL = "https://russia.ru/login"
EVENT_URL = "https://russia.ru/events/multizanrovyi-spektakl-shhelkuncik"
OUT = Path("artifacts")
OUT.mkdir(exist_ok=True)

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    context = browser.new_context()
    page = context.new_page()
    page.set_default_timeout(10000)
    page.goto(LOGIN_URL, wait_until="domcontentloaded")
    page.screenshot(path=str(OUT / "login-page.png"), full_page=True)

    # Find the official site's Yandex ID sign-in control by visible text,
    # accessible label, or link destination. Do not guess or fabricate an OAuth URL.
    candidates = page.locator('a:visible, button:visible, [role="button"]:visible')
    yandex_control = None
    for i in range(candidates.count()):
        el = candidates.nth(i)
        text = (el.inner_text() or "").strip().lower()
        aria = (el.get_attribute("aria-label") or "").lower()
        title = (el.get_attribute("title") or "").lower()
        href = (el.get_attribute("href") or "").lower()
        combined = " ".join((text, aria, title, href))
        if ("яндекс" in combined or "yandex" in combined) and ("id" in combined or "войти" in combined or "login" in combined or "oauth" in combined):
            yandex_control = el
            break

    if yandex_control is None:
        print("YANDEX_ID_CONTROL: not found on the current login page.")
        print("Saved login-page.png for inspection; no credentials were entered.")
        browser.close()
        sys.exit(3)

    try:
        with page.expect_navigation(wait_until="domcontentloaded", timeout=12000):
            yandex_control.click()
    except PlaywrightTimeout:
        # Some sign-in buttons open a popup or update the page without navigation.
        try:
            yandex_control.click(timeout=2000)
        except Exception:
            pass
    page.wait_for_timeout(1500)
    page.screenshot(path=str(OUT / "yandex-id-handoff.png"), full_page=True)

    print("YANDEX_ID_CONTROL: clicked the sign-in option presented by russia.ru.")
    print("CURRENT_URL:", page.url)
    print("MANUAL_AUTH_REQUIRED: complete Yandex ID sign-in in an interactive browser.")
    print("This headless diagnostic cannot receive your Yandex session or finish an interactive sign-in.")
    print("No Yandex password, OTP, cookies, or OAuth token were collected.")
    print("No event registration was submitted.")
    browser.close()
