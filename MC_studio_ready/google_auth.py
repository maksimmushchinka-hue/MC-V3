# -*- coding: utf-8 -*-
"""Вход через аккаунт Google для настольного приложения (OAuth 2.0 + PKCE, только стандартная библиотека).

Как это работает:
  1. Приложение поднимает крошечный сервер на 127.0.0.1 (свободный порт).
  2. Открывается браузер на странице Google с выбором аккаунта.
  3. После выбора Google перенаправляет браузер на 127.0.0.1 с одноразовым кодом.
  4. Приложение меняет код на токен и получает e-mail/имя аккаунта.
"""
import base64
import hashlib
import html
import json
import os
import secrets
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
SCOPE = "openid email profile"
CONFIG_NAME = "google.json"
BUNDLED_CONFIG = "google_config.json"
ENV_ID, ENV_SECRET = "MC_GOOGLE_CLIENT_ID", "MC_GOOGLE_CLIENT_SECRET"


class GoogleAuthError(Exception):
    """Понятная пользователю ошибка входа через Google."""


# ---------- настройки (Client ID / Client secret) ----------
def _app_dir():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "MCStudio")


def user_config_path():
    return os.path.join(_app_dir(), CONFIG_NAME)


def _bundled_config_path():
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, BUNDLED_CONFIG)


def _read_json(path):
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def load_config():
    """Возвращает (client_id, client_secret) или None, если Google ещё не настроен.

    Порядок: переменные окружения -> файл в %APPDATA%\\MCStudio\\google.json -> файл, вшитый при сборке.
    """
    cid, sec = os.environ.get(ENV_ID, "").strip(), os.environ.get(ENV_SECRET, "").strip()
    if cid:
        return cid, sec
    for path in (user_config_path(), _bundled_config_path()):
        d = _read_json(path)
        cid = str(d.get("client_id", "")).strip()
        if cid:
            return cid, str(d.get("client_secret", "")).strip()
    return None


def save_config(client_id, client_secret):
    client_id, client_secret = client_id.strip(), client_secret.strip()
    if not client_id:
        raise GoogleAuthError("Введите Client ID")
    os.makedirs(_app_dir(), exist_ok=True)
    with open(user_config_path(), "w", encoding="utf-8") as f:
        json.dump({"client_id": client_id, "client_secret": client_secret}, f, indent=2)


# ---------- PKCE ----------
def make_pkce():
    verifier = secrets.token_urlsafe(64)  # 86 символов, в пределах 43..128
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


# ---------- страница, которую видит пользователь в браузере ----------
_PAGE = """<!doctype html><html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>MC studio</title>
<style>
html,body{{height:100%;margin:0}}
body{{display:flex;align-items:center;justify-content:center;background:#070d0b;color:#e8f6ef;
font-family:system-ui,Segoe UI,Arial,sans-serif}}
.card{{max-width:420px;margin:24px;padding:36px 32px;background:#0e1814;border:1px solid #1f3a2f;
border-radius:14px;text-align:center}}
.dot{{width:56px;height:56px;border-radius:50%;margin:0 auto 18px;display:flex;align-items:center;
justify-content:center;font-size:28px;background:{color};color:#04110c}}
h1{{font-size:21px;margin:0 0 10px}}p{{margin:0;color:#86a396;line-height:1.5}}
</style></head><body><div class="card"><div class="dot">{icon}</div>
<h1>{title}</h1><p>{text}</p></div></body></html>"""


def _page(ok, title, text):
    return _PAGE.format(color="#35e0a1" if ok else "#e5575a", icon="&#10003;" if ok else "!",
                        title=html.escape(title), text=html.escape(text)).encode("utf-8")


class _Server(ThreadingHTTPServer):
    """Многопоточный: браузер может держать «запасное» соединение и не должен блокировать ответ."""
    daemon_threads = True
    allow_reuse_address = False
    expected_state = ""
    result = None  # dict с ключами code | error


class _Handler(BaseHTTPRequestHandler):
    timeout = 10  # зависшее соединение не держит поток вечно

    def log_message(self, *args):  # в оконном .exe нет stderr — стандартное логирование упало бы
        pass

    def _send(self, code, body):
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        if url.path != "/callback":
            return self._send(404, _page(False, "Не найдено", "Эта страница не используется."))
        q = urllib.parse.parse_qs(url.query)
        got_state = (q.get("state") or [""])[0]
        if not secrets.compare_digest(got_state.encode(), self.server.expected_state.encode()):
            # чужой/устаревший запрос: игнорируем и ждём настоящий ответ Google
            return self._send(400, _page(False, "Неверный запрос",
                                         "Начните вход заново из приложения MC studio."))
        if q.get("error"):
            self.server.result = {"error": q["error"][0]}
            return self._send(200, _page(False, "Вход отменён", "Вернитесь в приложение MC studio."))
        code = (q.get("code") or [""])[0]
        if not code:
            self.server.result = {"error": "no_code"}
            return self._send(400, _page(False, "Что-то пошло не так", "Google не вернул код входа."))
        self.server.result = {"code": code}
        self._send(200, _page(True, "Готово!", "Аккаунт выбран. Можно закрыть эту вкладку и вернуться в MC studio."))


# ---------- сам вход ----------
def _post_form(url, data, timeout=20):
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode("ascii"),
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    return _open_json(req, timeout)


def _get_json(url, token, timeout=20):
    return _open_json(urllib.request.Request(url, headers={"Authorization": "Bearer " + token}), timeout)


def _open_json(req, timeout):
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            body = json.loads(e.read().decode("utf-8"))
        except Exception:
            body = {}
        raise GoogleAuthError(_explain(body.get("error"), body.get("error_description")))
    except (urllib.error.URLError, OSError):
        raise GoogleAuthError("Нет связи с Google. Проверьте интернет и попробуйте ещё раз.")
    except ValueError:
        raise GoogleAuthError("Google ответил непонятно. Попробуйте ещё раз.")


def _explain(code, descr):
    hints = {
        "invalid_client": "Неверный Client ID или Client secret. Проверьте настройки Google.",
        "invalid_grant": "Код входа устарел. Начните вход заново.",
        "redirect_uri_mismatch": "Тип OAuth-клиента должен быть «Приложение для ПК» (Desktop app).",
        "access_denied": "Вход отменён.",
    }
    return hints.get(code) or f"Google отклонил вход: {descr or code or 'неизвестная ошибка'}"


class GoogleSignIn:
    """Один сеанс входа. start() -> ссылка для браузера; wait() ждёт выбор аккаунта (вызывать в потоке)."""

    def __init__(self, client_id, client_secret="", timeout=300):
        self.client_id, self.client_secret, self.timeout = client_id, client_secret, timeout
        self._cancel = threading.Event()
        self._server = None
        self._verifier = ""
        self.redirect_uri = ""

    def start(self):
        self._verifier, challenge = make_pkce()
        state = secrets.token_urlsafe(24)
        try:
            self._server = _Server(("127.0.0.1", 0), _Handler)
        except OSError:
            raise GoogleAuthError("Не удалось открыть локальный порт для входа. Проверьте брандмауэр.")
        self._server.expected_state = state
        self.redirect_uri = f"http://127.0.0.1:{self._server.server_address[1]}/callback"
        params = {
            "client_id": self.client_id, "redirect_uri": self.redirect_uri, "response_type": "code",
            "scope": SCOPE, "state": state, "code_challenge": challenge, "code_challenge_method": "S256",
            "prompt": "select_account",  # всегда показывать выбор аккаунта
        }
        return AUTH_URL + "?" + urllib.parse.urlencode(params)

    def cancel(self):
        self._cancel.set()

    def wait(self):
        """Блокирует до выбора аккаунта. Возвращает {'sub','email','name'}; ошибки — GoogleAuthError."""
        if self._server is None:
            raise GoogleAuthError("Вход не был запущен")
        srv = self._server
        srv.timeout = 0.3
        deadline = time.monotonic() + self.timeout
        try:
            while srv.result is None:
                if self._cancel.is_set():
                    raise GoogleAuthError("Вход отменён.")
                if time.monotonic() > deadline:
                    raise GoogleAuthError("Время ожидания вышло. Попробуйте войти ещё раз.")
                srv.handle_request()
        finally:
            srv.server_close()
        res = srv.result
        if "error" in res:
            raise GoogleAuthError("Вход отменён." if res["error"] == "access_denied"
                                  else _explain(res["error"], None))
        return self._fetch_profile(res["code"])

    def _fetch_profile(self, code):
        data = {"code": code, "client_id": self.client_id, "redirect_uri": self.redirect_uri,
                "grant_type": "authorization_code", "code_verifier": self._verifier}
        if self.client_secret:
            data["client_secret"] = self.client_secret
        tok = _post_form(TOKEN_URL, data)
        access = tok.get("access_token")
        if not access:
            raise GoogleAuthError("Google не выдал токен доступа.")
        info = _get_json(USERINFO_URL, access)
        if not info.get("sub") or not info.get("email"):
            raise GoogleAuthError("Google не вернул e-mail аккаунта.")
        if info.get("email_verified") is not True:
            raise GoogleAuthError("E-mail этого Google-аккаунта не подтверждён.")
        return {"sub": str(info["sub"]), "email": str(info["email"]), "name": str(info.get("name") or "")}
