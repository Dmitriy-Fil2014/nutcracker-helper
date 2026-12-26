#!/usr/bin/env python3
"""Read-only checker for the public Nutcracker event page."""
from urllib.request import Request, urlopen
from datetime import datetime, timezone
import os

URL = "https://russia.ru/events/multizanrovyi-spektakl-shhelkuncik"
req = Request(URL, headers={"User-Agent": "NutcrackerHelperStatusChecker/1.0"})
try:
    with urlopen(req, timeout=20) as response:
        html = response.read().decode("utf-8", errors="replace")
        code = response.status
except Exception as exc:
    print(f"CHECK_ERROR: {type(exc).__name__}: {exc}")
    raise

# Basic text signals only; the site may change its markup or wording.
signals = {
    "registration_pending": "Регистрация скоро начнется" in html,
    "no_seats": "На данное событие свободных мест нет" in html,
    "waitlist": "лист ожидания" in html.lower(),
    "login_required": "Пожалуйста, авторизуйтесь" in html,
}
if signals["no_seats"]:
    status = "NO_SEATS_OR_WAITLIST"
elif signals["registration_pending"]:
    status = "REGISTRATION_NOT_OPEN"
else:
    status = "PAGE_CHANGED_OR_REQUIRES_REVIEW"

stamp = datetime.now(timezone.utc).isoformat()
summary = [
    "## Nutcracker event page check",
    f"- Checked (UTC): {stamp}",
    f"- HTTP status: {code}",
    f"- Result: **{status}**",
    f"- Signals: {signals}",
    f"- Page: {URL}",
    "",
    "This is a read-only page check. It does not log in, bypass CAPTCHA, submit a registration, or reserve a place.",
]
print("\n".join(summary))
summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
if summary_path:
    with open(summary_path, "a", encoding="utf-8") as out:
        out.write("\n".join(summary) + "\n")
