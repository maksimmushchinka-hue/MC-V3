# -*- coding: utf-8 -*-
"""База данных и правила доступа MC studio (без GUI, чтобы можно было тестировать)."""
import hashlib
import hmac
import math
import secrets
import sqlite3

ITERATIONS = 200_000
NO_PASSWORD = "!"  # значение в поле pw: входа по паролю нет (аккаунт только через Google)


class ShopError(Exception):
    """Понятная пользователю ошибка."""


def hash_pw(pw, salt=None):
    salt = salt or secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), bytes.fromhex(salt), ITERATIONS)
    return salt, h.hex()


def parse_price(text):
    try:
        p = float(str(text).replace(" ", "").replace(",", "."))
    except ValueError:
        raise ShopError("Цена должна быть числом, например 1500 или 99.90")
    if not math.isfinite(p) or p < 0 or p > 1_000_000_000:
        raise ShopError("Цена должна быть от 0 до 1 000 000 000")
    return round(p, 2)


def fmt_number(p):
    """1500.0 -> '1500', 99.9 -> '99.9' (без экспоненты, в отличие от format 'g')."""
    s = f"{p:.2f}".rstrip("0").rstrip(".")
    return s or "0"


def _fold(value):
    """Регистронезависимое сравнение, работает и для кириллицы (LIKE в SQLite — только для ASCII)."""
    return value.casefold() if isinstance(value, str) else value


class DB:
    def __init__(self, path=":memory:"):
        self.c = sqlite3.connect(path)
        self.c.row_factory = sqlite3.Row
        self.c.execute("PRAGMA foreign_keys=ON")
        self.c.create_function("fold", 1, _fold, deterministic=True)
        self.c.executescript("""
        CREATE TABLE IF NOT EXISTS users(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            login TEXT NOT NULL UNIQUE COLLATE NOCASE,
            salt TEXT NOT NULL, pw TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('owner','user')));
        CREATE TABLE IF NOT EXISTS services(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL, descr TEXT NOT NULL DEFAULT '',
            price REAL NOT NULL,
            owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE);
        """)
        self._migrate()
        self.c.commit()

    def _migrate(self):
        """Старые базы (без Google) обновляются на месте, данные не теряются."""
        cols = {r["name"] for r in self.c.execute("PRAGMA table_info(users)")}
        if "email" not in cols:
            self.c.execute("ALTER TABLE users ADD COLUMN email TEXT")
        if "google_sub" not in cols:
            self.c.execute("ALTER TABLE users ADD COLUMN google_sub TEXT")
        self.c.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_users_google "
                       "ON users(google_sub) WHERE google_sub IS NOT NULL")

    def close(self):
        self.c.close()

    # ---------- пользователи ----------
    @staticmethod
    def _user_dict(r):
        return {"id": r["id"], "login": r["login"], "role": r["role"],
                "email": r["email"], "google": r["google_sub"] is not None}

    def has_owner(self):
        return self.c.execute("SELECT 1 FROM users WHERE role='owner'").fetchone() is not None

    def create_user(self, login, pw, role="user"):
        login = login.strip()
        if not 3 <= len(login) <= 32:
            raise ShopError("Логин: от 3 до 32 символов")
        if len(pw) < 6:
            raise ShopError("Пароль: минимум 6 символов")
        if role == "owner" and self.has_owner():
            raise ShopError("Владелец уже существует")
        salt, h = hash_pw(pw)
        try:
            cur = self.c.execute("INSERT INTO users(login,salt,pw,role) VALUES(?,?,?,?)",
                                 (login, salt, h, role))
        except sqlite3.IntegrityError:
            raise ShopError("Такой логин уже занят")
        self.c.commit()
        return cur.lastrowid

    def login(self, login, pw):
        r = self.c.execute("SELECT * FROM users WHERE login=?", (login.strip(),)).fetchone()
        if r is None or r["pw"] == NO_PASSWORD:
            hash_pw(pw)  # одинаковое время ответа, чтобы нельзя было угадывать логины
            return None
        _, h = hash_pw(pw, r["salt"])
        if hmac.compare_digest(h, r["pw"]):
            return self._user_dict(r)
        return None

    # ---------- вход через Google ----------
    def _unique_login(self, base):
        base = " ".join((base or "").split())[:28] or "user"
        base = base.ljust(3, "_")
        cand, n = base, 1
        while self.c.execute("SELECT 1 FROM users WHERE login=?", (cand,)).fetchone():
            n += 1
            cand = f"{base}_{n}"
        return cand

    def google_login(self, sub, email, name=""):
        """Вход/регистрация по аккаунту Google. Возвращает (user, created).

        Аккаунт ищется только по неизменяемому идентификатору Google (sub), а не по e-mail,
        поэтому чужой обычный аккаунт с похожим логином захватить нельзя.
        Если владельца ещё нет, первый вошедший становится владельцем, иначе — обычным пользователем.
        """
        sub, email = str(sub or "").strip(), str(email or "").strip()
        if not sub or not email:
            raise ShopError("Google не вернул данные аккаунта")
        r = self.c.execute("SELECT * FROM users WHERE google_sub=?", (sub,)).fetchone()
        if r is not None:
            if r["email"] != email:
                self.c.execute("UPDATE users SET email=? WHERE id=?", (email, r["id"]))
                self.c.commit()
                r = self.c.execute("SELECT * FROM users WHERE id=?", (r["id"],)).fetchone()
            return self._user_dict(r), False
        role = "user" if self.has_owner() else "owner"
        login = self._unique_login(name or email.split("@")[0])
        cur = self.c.execute(
            "INSERT INTO users(login,salt,pw,role,email,google_sub) VALUES(?,?,?,?,?,?)",
            (login, "", NO_PASSWORD, role, email, sub))
        self.c.commit()
        r = self.c.execute("SELECT * FROM users WHERE id=?", (cur.lastrowid,)).fetchone()
        return self._user_dict(r), True

    def has_password(self, uid):
        r = self.c.execute("SELECT pw FROM users WHERE id=?", (uid,)).fetchone()
        return r is not None and r["pw"] != NO_PASSWORD

    def _actor(self, user):
        """Роль берём из БД, а не из переданного словаря."""
        if not user:
            raise ShopError("Нужно войти в аккаунт")
        r = self.c.execute("SELECT id, role FROM users WHERE id=?", (user["id"],)).fetchone()
        if r is None:
            raise ShopError("Аккаунт не найден")
        return r

    def _owner_only(self, user):
        if self._actor(user)["role"] != "owner":
            raise ShopError("Это действие доступно только владельцу")

    def add_user(self, actor, login, pw):
        self._owner_only(actor)
        return self.create_user(login, pw, "user")

    def list_users(self):
        return self.c.execute("""SELECT u.id, u.login, u.role, u.email,
            (u.google_sub IS NOT NULL) AS google,
            (SELECT COUNT(*) FROM services WHERE owner_id=u.id) AS n
            FROM users u ORDER BY u.id""").fetchall()

    def delete_user(self, actor, uid):
        self._owner_only(actor)
        r = self.c.execute("SELECT role FROM users WHERE id=?", (uid,)).fetchone()
        if r is None:
            raise ShopError("Пользователь не найден")
        if r["role"] == "owner":
            raise ShopError("Владельца удалить нельзя")
        self.c.execute("DELETE FROM users WHERE id=?", (uid,))
        self.c.commit()

    def set_password(self, actor, uid, pw):
        a = self._actor(actor)
        if a["role"] != "owner" and a["id"] != uid:
            raise ShopError("Можно менять только свой пароль")
        if len(pw) < 6:
            raise ShopError("Пароль: минимум 6 символов")
        salt, h = hash_pw(pw)
        self.c.execute("UPDATE users SET salt=?, pw=? WHERE id=?", (salt, h, uid))
        self.c.commit()

    # ---------- услуги ----------
    def list_services(self, search="", owner_id=None):
        q = ("SELECT s.id, s.title, s.descr, s.price, s.owner_id, u.login AS seller "
             "FROM services s JOIN users u ON u.id=s.owner_id WHERE 1=1")
        args = []
        needle = _fold(search.strip())
        if needle:
            q += " AND (instr(fold(s.title), ?) > 0 OR instr(fold(s.descr), ?) > 0)"
            args += [needle, needle]
        if owner_id is not None:
            q += " AND s.owner_id=?"
            args.append(owner_id)
        return self.c.execute(q + " ORDER BY s.id DESC", args).fetchall()

    def get_service(self, sid):
        return self.c.execute("SELECT * FROM services WHERE id=?", (sid,)).fetchone()

    def can_modify(self, user, sid):
        try:
            a = self._actor(user)
        except ShopError:
            return False
        s = self.get_service(sid)
        return s is not None and (a["role"] == "owner" or s["owner_id"] == a["id"])

    @staticmethod
    def _clean(title, descr):
        title, descr = title.strip(), descr.strip()
        if not title:
            raise ShopError("Введите название услуги")
        if len(title) > 120 or len(descr) > 1000:
            raise ShopError("Слишком длинный текст")
        return title, descr

    def add_service(self, user, title, descr, price):
        a = self._actor(user)
        title, descr = self._clean(title, descr)
        cur = self.c.execute("INSERT INTO services(title,descr,price,owner_id) VALUES(?,?,?,?)",
                             (title, descr, price, a["id"]))
        self.c.commit()
        return cur.lastrowid

    def _check_service(self, user, sid):
        a = self._actor(user)
        s = self.get_service(sid)
        if s is None:
            raise ShopError("Услуга не найдена")
        if a["role"] != "owner" and s["owner_id"] != a["id"]:
            raise ShopError("Можно менять и убирать только свои услуги")

    def update_service(self, user, sid, title, descr, price):
        self._check_service(user, sid)
        title, descr = self._clean(title, descr)
        self.c.execute("UPDATE services SET title=?, descr=?, price=? WHERE id=?",
                       (title, descr, price, sid))
        self.c.commit()

    def delete_service(self, user, sid):
        self._check_service(user, sid)
        self.c.execute("DELETE FROM services WHERE id=?", (sid,))
        self.c.commit()
