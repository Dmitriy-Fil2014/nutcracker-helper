#!/usr/bin/env python3
"""Local visible-browser helper: Yandex OAuth, official russia.ru login, read-only event monitor.

The browser profile stays on the user's computer. No passwords, cookies or tokens are
printed or uploaded. The helper never bypasses CAPTCHA/queues or submits registration.
"""
from __future__ import annotations
import base64, hashlib, json, os, secrets, threading, time, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout

CLIENT_ID = "a6ab5d9832b94d998867baa38c416a1e"
REDIRECT_URI = "http://127.0.0.1:8765/callback"
LOGIN_URL = "https://russia.ru/login"
EVENT_URL = "https://russia.ru/events/multizanrovyi-spektakl-shhelkuncik"
PROFILE_DIR = Path.home() / ".nutcracker-helper-browser"
POLL_SECONDS = 30

class CallbackHandler(BaseHTTPRequestHandler):
    result = {}
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != "/callback":
            self.send_response(404); self.end_headers(); return
        CallbackHandler.result = dict(urllib.parse.parse_qs(parsed.query))
        body = b"Authorization response received. You can return to the Nutcracker Helper window."
        self.send_response(200); self.send_header("Content-Type","text/plain; charset=utf-8")
        self.send_header("Content-Length",str(len(body))); self.end_headers(); self.wfile.write(body)
    def log_message(self, *_): pass

def b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

def token_exchange(code: str, verifier: str) -> dict:
    data = urllib.parse.urlencode({
        "grant_type":"authorization_code", "code":code, "client_id":CLIENT_ID,
        "redirect_uri":REDIRECT_URI, "code_verifier":verifier
    }).encode()
    req = urllib.request.Request("https://oauth.yandex.ru/token", data=data,
        headers={"Content-Type":"application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=20) as response:
        return json.loads(response.read().decode())

def profile_for(token: str) -> dict:
    req = urllib.request.Request("https://login.yandex.ru/info?format=json",
        headers={"Authorization":"OAuth "+token})
    with urllib.request.urlopen(req, timeout=20) as response:
        return json.loads(response.read().decode())

def yandex_oauth_in_browser(context):
    verifier = b64url(secrets.token_bytes(48))
    challenge = b64url(hashlib.sha256(verifier.encode()).digest())
    state = secrets.token_urlsafe(32)
    CallbackHandler.result = {}
    server = HTTPServer(("127.0.0.1",8765), CallbackHandler)
    server.timeout = 1
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    params = urllib.parse.urlencode({
        "response_type":"code","client_id":CLIENT_ID,"redirect_uri":REDIRECT_URI,
        "state":state,"code_challenge":challenge,"code_challenge_method":"S256"
    })
    page = context.new_page()
    page.goto("https://oauth.yandex.ru/authorize?"+params, wait_until="domcontentloaded")
    print("Открылся Яндекс ID. Если Яндекс попросит, войдите и подтвердите доступ в этом окне.")
    deadline = time.time()+240
    try:
        while time.time()<deadline and not CallbackHandler.result:
            server.handle_request()
        result = CallbackHandler.result
    finally:
        server.server_close()
    if not result:
        raise RuntimeError("Не получен ответ OAuth за 4 минуты. Проверьте Redirect URI в Яндекс OAuth.")
    if result.get("state",[""])[0] != state:
        raise RuntimeError("OAuth state не совпал; авторизация остановлена.")
    if "error" in result:
        raise RuntimeError("Яндекс OAuth вернул ошибку: "+result["error"][0])
    code = result.get("code",[""])[0]
    if not code: raise RuntimeError("В ответе Яндекса нет кода авторизации.")
    token_data = token_exchange(code, verifier)
    token = token_data.get("access_token")
    if not token: raise RuntimeError("Яндекс не выдал access_token: "+str(token_data.get("error","unknown error")))
    profile = profile_for(token)
    print("Вход в помощник через Яндекс ID подтверждён: "+(profile.get("display_name") or profile.get("login") or "аккаунт Яндекс ID"))
    # Do not persist or print the token. The Yandex browser session remains in this
    # persistent Chromium profile and can be reused by the official russia.ru OAuth flow.
    token = None
    page.close()

def click_official_yandex_login(page, context):
    page.goto(LOGIN_URL, wait_until="domcontentloaded")
    page.wait_for_timeout(1200)
    controls = page.locator('a:visible,button:visible,[role="button"]:visible')
    chosen = None
    for i in range(controls.count()):
        el = controls.nth(i)
        label = " ".join([(el.inner_text() or ""), (el.get_attribute("aria-label") or ""),
                          (el.get_attribute("title") or ""), (el.get_attribute("href") or "")]).lower()
        if ("яндекс" in label or "yandex" in label) and any(x in label for x in ("войти","login","oauth","id")):
            chosen = el; break
    if chosen is None:
        print("Не нашёл на странице входа официальную кнопку Яндекс ID.")
        print("Оставил страницу входа открытой. Ничего не вводилось и не отправлялось.")
        return
    try:
        with page.expect_popup(timeout=2500) as popup_info:
            chosen.click()
        auth_page = popup_info.value
    except PlaywrightTimeout:
        try:
            chosen.click(timeout=5000)
        except Exception as exc:
            print("Не удалось нажать официальную кнопку входа:", exc); return
        auth_page = page
    print("Открыл официальный переход Яндекс ID с сайта russia.ru.")
    print("Ожидаю возврата на russia.ru; если появится CAPTCHA/подтверждение, выполните его вручную.")
    try:
        auth_page.wait_for_url("**russia.ru/**", timeout=120000)
    except PlaywrightTimeout:
        print("Автоматический возврат не подтверждён. Оставляю браузер открытым для ручного завершения.")
        return
    if auth_page != page:
        page = auth_page
    page.goto(EVENT_URL, wait_until="domcontentloaded")
    monitor(page)

def classify(text: str) -> str:
    low = text.lower()
    if "на данное событие свободных мест нет" in low: return "Пока нет свободных мест"
    if "регистрация скоро начнется" in low: return "Регистрация ещё не открыта"
    if "пожалуйста, авторизуйтесь" in low or "войти" in low and "личный кабинет" in low:
        return "Страница просит проверить авторизацию"
    if any(s in low for s in ("зарегистрироваться","регистрация","выбрать сеанс","места доступны")):
        return "Изменился текст страницы — проверьте доступность вручную"
    return "Страница изменилась или статус не распознан — нужна ручная проверка"

def monitor(page):
    print("Начинаю read-only проверку страницы спектакля каждые 30 секунд. Остановить: Ctrl+C.")
    previous = None
    while True:
        try:
            page.goto(EVENT_URL, wait_until="domcontentloaded", timeout=30000)
            body = page.locator("body").inner_text(timeout=10000)
            status = classify(body)
            if status != previous:
                print(time.strftime("%Y-%m-%d %H:%M:%S"), "МСК-проверка:", status)
                previous = status
            else:
                print(time.strftime("%H:%M:%S"), "Проверка завершена; изменений статуса нет.")
        except Exception as exc:
            print("Ошибка проверки:", type(exc).__name__, str(exc)[:180])
        time.sleep(POLL_SECONDS)

def main():
    print("Nutcracker Helper — локальный браузерный режим")
    print("Профиль браузера:", PROFILE_DIR)
    print("Перед запуском добавьте Redirect URI в Яндекс OAuth:", REDIRECT_URI)
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            str(PROFILE_DIR), headless=False, viewport={"width":1360,"height":900}
        )
        try:
            yandex_oauth_in_browser(context)
            page = context.new_page()
            click_official_yandex_login(page, context)
        except KeyboardInterrupt:
            print("Остановлено пользователем.")
        except Exception as exc:
            print("Не удалось завершить запуск:", type(exc).__name__, str(exc))
            print("Браузер оставлен открытым, чтобы можно было проверить сообщение.")
            try: input("Нажмите Enter для закрытия...")
            except EOFError: pass
        finally:
            context.close()

if __name__ == "__main__":
    main()
