# -*- coding: utf-8 -*-
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from unittest import mock

import google_auth
from google_auth import GoogleAuthError, GoogleSignIn
from shop_db import DB, ShopError, NO_PASSWORD, fmt_number


def hit(url):
    """Имитация браузера: открыть ссылку, вернуть (код, тело)."""
    try:
        with urllib.request.urlopen(url, timeout=5) as r:
            return r.status, r.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8")


class GoogleFlowTests(unittest.TestCase):
    def run_flow(self, browser, profile=None, timeout=5):
        flow = GoogleSignIn("cid.apps.googleusercontent.com", "sec", timeout=timeout)
        url = flow.start()
        out = {}

        def worker():
            try:
                with mock.patch.object(google_auth, "_post_form", return_value={"access_token": "tok"}), \
                     mock.patch.object(google_auth, "_get_json", return_value=profile or {
                         "sub": "123", "email": "a@b.c", "email_verified": True, "name": "Аня"}):
                    out["res"] = flow.wait()
            except GoogleAuthError as e:
                out["err"] = str(e)

        t = threading.Thread(target=worker)
        t.start()
        browser(flow, url)
        t.join(10)
        self.assertFalse(t.is_alive())
        return out

    def test_auth_url_forces_account_chooser_and_pkce(self):
        flow = GoogleSignIn("cid", "sec")
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(flow.start()).query)
        flow.cancel()
        self.assertEqual(q["prompt"], ["select_account"])
        self.assertEqual(q["code_challenge_method"], ["S256"])
        self.assertTrue(q["redirect_uri"][0].startswith("http://127.0.0.1:"))
        self.assertEqual(q["response_type"], ["code"])
        flow._server.server_close()

    def test_pkce_challenge_matches_verifier(self):
        import base64, hashlib
        v, c = google_auth.make_pkce()
        self.assertTrue(43 <= len(v) <= 128)
        self.assertEqual(c, base64.urlsafe_b64encode(hashlib.sha256(v.encode()).digest()).rstrip(b"=").decode())

    def test_success(self):
        def browser(flow, url):
            state = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["state"][0]
            code, body = hit(f"{flow.redirect_uri}?code=abc&state={state}")
            self.assertEqual(code, 200)
            self.assertIn("Готово", body)
        out = self.run_flow(browser)
        self.assertEqual(out["res"], {"sub": "123", "email": "a@b.c", "name": "Аня"})

    def test_wrong_state_is_ignored_then_real_callback_works(self):
        def browser(flow, url):
            state = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["state"][0]
            self.assertEqual(hit(f"{flow.redirect_uri}?code=evil&state=WRONG")[0], 400)
            self.assertEqual(hit(f"http://127.0.0.1:{flow._server.server_address[1]}/favicon.ico")[0], 404)
            self.assertEqual(hit(f"{flow.redirect_uri}?code=abc&state={state}")[0], 200)
        self.assertIn("res", self.run_flow(browser))

    def test_user_denied_in_browser(self):
        def browser(flow, url):
            state = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["state"][0]
            hit(f"{flow.redirect_uri}?error=access_denied&state={state}")
        self.assertIn("отменён", self.run_flow(browser)["err"])

    def test_cancel(self):
        out = self.run_flow(lambda flow, url: flow.cancel())
        self.assertIn("отменён", out["err"])

    def test_timeout(self):
        out = self.run_flow(lambda flow, url: None, timeout=0.5)
        self.assertIn("Время ожидания", out["err"])

    def test_unverified_email_rejected(self):
        def browser(flow, url):
            state = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["state"][0]
            hit(f"{flow.redirect_uri}?code=abc&state={state}")
        out = self.run_flow(browser, profile={"sub": "1", "email": "a@b.c", "email_verified": False})
        self.assertIn("не подтверждён", out["err"])


class ConfigTests(unittest.TestCase):
    def test_env_then_file(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"APPDATA": d}, clear=False):
            for k in (google_auth.ENV_ID, google_auth.ENV_SECRET):
                os.environ.pop(k, None)
            with mock.patch.object(google_auth, "_bundled_config_path", return_value=os.path.join(d, "none.json")):
                self.assertIsNone(google_auth.load_config())
                google_auth.save_config(" id1 ", " s1 ")
                self.assertEqual(google_auth.load_config(), ("id1", "s1"))
                with mock.patch.dict(os.environ, {google_auth.ENV_ID: "envid", google_auth.ENV_SECRET: "envs"}):
                    self.assertEqual(google_auth.load_config(), ("envid", "envs"))
                with self.assertRaises(GoogleAuthError):
                    google_auth.save_config("  ", "x")


class GoogleDbTests(unittest.TestCase):
    def setUp(self):
        self.db = DB()

    def test_first_google_user_becomes_owner_next_are_users(self):
        u1, created1 = self.db.google_login("s1", "boss@gmail.com", "Boss")
        u2, created2 = self.db.google_login("s2", "x@gmail.com", "Иван")
        self.assertEqual((u1["role"], created1), ("owner", True))
        self.assertEqual((u2["role"], created2), ("user", True))
        self.assertTrue(u2["google"])

    def test_repeat_login_same_account_and_email_update(self):
        u1, _ = self.db.google_login("s1", "a@gmail.com", "A")
        u2, created = self.db.google_login("s1", "new@gmail.com", "A")
        self.assertFalse(created)
        self.assertEqual(u1["id"], u2["id"])
        self.assertEqual(u2["email"], "new@gmail.com")

    def test_no_password_login_for_google_accounts(self):
        self.db.create_user("boss", "secret1", "owner")
        u, _ = self.db.google_login("s9", "z@gmail.com", "zed")
        for pw in ("", "!", "anything"):
            self.assertIsNone(self.db.login(u["login"], pw))
        self.assertFalse(self.db.has_password(u["id"]))
        self.db.set_password(u, u["id"], "newpass1")
        self.assertIsNotNone(self.db.login(u["login"], "newpass1"))
        self.assertTrue(self.db.has_password(u["id"]))

    def test_google_cannot_take_over_existing_login(self):
        self.db.create_user("alice", "alicepw1", "owner")
        u, _ = self.db.google_login("s5", "alice@gmail.com", "alice")
        self.assertNotEqual(u["login"].lower(), "alice")
        self.assertIsNotNone(self.db.login("alice", "alicepw1"))

    def test_short_and_duplicate_names(self):
        a, _ = self.db.google_login("1", "a@x.com", "")
        b, _ = self.db.google_login("2", "a@y.com", "")
        self.assertGreaterEqual(len(a["login"]), 3)
        self.assertNotEqual(a["login"], b["login"])

    def test_bad_profile(self):
        with self.assertRaises(ShopError):
            self.db.google_login("", "a@b.c")

    def test_old_database_is_migrated(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "old.db")
            import sqlite3
            c = sqlite3.connect(path)
            c.executescript("""CREATE TABLE users(id INTEGER PRIMARY KEY AUTOINCREMENT,
                login TEXT NOT NULL UNIQUE COLLATE NOCASE, salt TEXT NOT NULL, pw TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('owner','user')));
                CREATE TABLE services(id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
                descr TEXT NOT NULL DEFAULT '', price REAL NOT NULL,
                owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE);""")
            c.commit()
            c.close()
            db = DB(path)
            db.create_user("boss", "secret1", "owner")
            self.assertEqual(db.login("boss", "secret1")["role"], "owner")
            u, _ = db.google_login("g", "g@g.com", "gg")
            self.assertEqual(u["role"], "user")
            db.close()
            DB(path).close()  # повторное открытие не падает


class MiscTests(unittest.TestCase):
    def test_cyrillic_search_is_case_insensitive(self):
        db = DB()
        db.create_user("boss", "secret1", "owner")
        boss = db.login("boss", "secret1")
        db.add_service(boss, "Анимация ЛОГОТИПА", "Майнкрафт", 100)
        self.assertEqual(len(db.list_services("логотипа")), 1)
        self.assertEqual(len(db.list_services("МАЙНКРАФТ")), 1)
        self.assertEqual(len(db.list_services("нет такого")), 0)

    def test_fmt_number(self):
        self.assertEqual(fmt_number(1500.0), "1500")
        self.assertEqual(fmt_number(1500000.0), "1500000")
        self.assertEqual(fmt_number(99.9), "99.9")
        self.assertEqual(fmt_number(0), "0")
        self.assertEqual(NO_PASSWORD, "!")


if __name__ == "__main__":
    unittest.main()
