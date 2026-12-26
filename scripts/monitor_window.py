#!/usr/bin/env python3
"""Time-window monitor for the public Nutcracker event page (read-only)."""
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
from urllib.request import Request, urlopen
import json
import time

ROOT = Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT / "schedule.json").read_text(encoding="utf-8"))
TZ = ZoneInfo(CONFIG.get("timezone", "Europe/Moscow"))
URL = "https://russia.ru/events/multizanrovyi-spektakl-shhelkuncik"

def log(message):
    print(f"[{datetime.now(TZ).isoformat(timespec='seconds')}] {message}", flush=True)

if not CONFIG.get("enabled") or not CONFIG.get("date") or not CONFIG.get("open_time"):
    log("Schedule is not configured. Set enabled=true, date=YYYY-MM-DD and open_time=HH:MM in schedule.json.")
    raise SystemExit(0)

event_dt = datetime.strptime(CONFIG["date"] + " " + CONFIG["open_time"], "%Y-%m-%d %H:%M").replace(tzinfo=TZ)
start = event_dt - timedelta(minutes=int(CONFIG.get("minutes_before", 5)))
end = event_dt + timedelta(minutes=int(CONFIG.get("minutes_after", 10)))
now = datetime.now(TZ)

if now < start:
    wait = (start - now).total_seconds()
    if wait > 300:
        log(f"Outside monitoring window. Next start: {start.isoformat()}")
        raise SystemExit(0)
    log(f"Waiting until monitoring window starts at {start.isoformat()}")
    time.sleep(wait)

interval = max(10, int(CONFIG.get("poll_interval_seconds", 10)))
log(f"Read-only monitoring window active: {start.isoformat()} through {end.isoformat()} (Moscow time)")
attempt = 0
while datetime.now(TZ) <= end:
    attempt += 1
    req = Request(URL, headers={"User-Agent": "NutcrackerHelperStatusChecker/1.0"})
    try:
        with urlopen(req, timeout=20) as response:
            html = response.read().decode("utf-8", errors="replace")
            code = response.status
        signals = {
            "registration_pending": "Регистрация скоро начнется" in html,
            "no_seats": "На данное событие свободных мест нет" in html,
            "waitlist": "лист ожидания" in html.lower(),
            "login_required": "Пожалуйста, авторизуйтесь" in html,
            "guest_limit_message": "Невозможно добавить гостя" in html,
        }
        if signals["no_seats"]:
            status = "NO_SEATS_OR_WAITLIST"
        elif signals["registration_pending"]:
            status = "REGISTRATION_NOT_OPEN"
        else:
            status = "PAGE_CHANGED_OR_REQUIRES_REVIEW"
        log(f"Attempt {attempt}: HTTP {code}; {status}; signals={signals}")
        if status == "PAGE_CHANGED_OR_REQUIRES_REVIEW":
            log("Inspect the official page manually. No session selection or form submission is attempted.")
    except Exception as exc:
        log(f"Attempt {attempt}: CHECK_ERROR {type(exc).__name__}: {exc}")
    remaining = (end - datetime.now(TZ)).total_seconds()
    if remaining > 0:
        time.sleep(min(interval, remaining))

log(f"Monitoring window ended after {attempt} checks.")
log("Read-only monitor: no login, CAPTCHA bypass, guest addition, form completion, or registration submission.")
