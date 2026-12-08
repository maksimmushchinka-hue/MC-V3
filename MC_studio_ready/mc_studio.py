# -*- coding: utf-8 -*-
"""MC studio — магазин услуг с живым пиксельным фоном."""
import os
import queue
import random
import sys
import threading
import tkinter as tk
import webbrowser
from tkinter import messagebox, ttk

import google_auth
import ui_kit
from google_auth import GoogleAuthError
from shop_db import DB, ShopError, fmt_number, parse_price
from ui_kit import (ACCENT, ACCENT_DIM, BG, LINE, MUTED, SURFACE, SURFACE2, TEXT, Avatar, Btn, Field,
                    GoogleBtn, Modal, Toggle, ask_secret, card, divider, label, theme)

LETTER_M = ["X...X", "XX.XX", "X.X.X", "X...X", "X...X"]
LETTER_C = ["XXXX", "X...", "X...", "X...", "XXXX"]
CLOUD_URL = "https://console.cloud.google.com/apis/credentials"


def data_dir():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    path = os.path.join(base, "MCStudio")
    os.makedirs(path, exist_ok=True)
    return path


def fmt_price(p):
    s = f"{p:,.2f}".replace(",", " ")
    return (s[:-3] if s.endswith(".00") else s) + " ₽"


ROLE = {"owner": "владелец", "user": "пользователь"}


class GoogleSetupDialog(Modal):
    """Окно, где вставляют Client ID / Client secret из Google Cloud (один раз)."""

    def __init__(self, parent):
        super().__init__(parent, "Настройка входа через Google", 600, 560)
        px = theme.px
        body = tk.Frame(self, bg=SURFACE)
        body.pack(fill="both", expand=True, padx=px(28), pady=px(22))
        label(body, "Вход через Google", units=2).pack(anchor="w")
        label(body, "Нужно один раз получить ключи в Google Cloud:\n"
                    "1. Создайте проект и откройте «Credentials».\n"
                    "2. Create credentials → OAuth client ID.\n"
                    "3. Тип приложения: «Desktop app».\n"
                    "4. Скопируйте Client ID и Client secret сюда.",
              color=MUTED, wraplength=px(530), justify="left").pack(anchor="w", pady=(px(8), px(12)))
        Btn(body, "Открыть Google Cloud", lambda: webbrowser.open(CLOUD_URL), "secondary").pack(anchor="w")
        label(body, "Client ID").pack(anchor="w", pady=(px(14), px(4)))
        self.f_id = Field(body, width=40)
        self.f_id.pack(fill="x")
        label(body, "Client secret").pack(anchor="w", pady=(px(10), px(4)))
        self.f_secret = Field(body, show="•", width=40)
        self.f_secret.pack(fill="x")
        cfg = google_auth.load_config()
        if cfg:
            self.f_id.insert(0, cfg[0])
            self.f_secret.insert(0, cfg[1])
        row = tk.Frame(body, bg=SURFACE)
        row.pack(fill="x", pady=(px(18), 0))
        Btn(row, "Сохранить", self.save, "primary").pack(side="left")
        Btn(row, "Отмена", lambda: self.close(False), "ghost").pack(side="left", padx=px(8))
        self.f_id.focus_set()

    def save(self):
        cid = self.f_id.get().strip()
        if cid and not cid.endswith(".apps.googleusercontent.com"):
            if not messagebox.askyesno("MC studio", "Client ID выглядит необычно (обычно он заканчивается на "
                                       ".apps.googleusercontent.com). Всё равно сохранить?", parent=self):
                return
        try:
            google_auth.save_config(cid, self.f_secret.get())
        except (GoogleAuthError, OSError) as ex:
            return messagebox.showwarning("MC studio", str(ex), parent=self)
        self.close(True)


class UsersDialog(Modal):
    """Управление пользователями (только владелец)."""

    def __init__(self, app):
        super().__init__(app, "Пользователи", 760, 600)
        self.app = app
        px = theme.px
        body = tk.Frame(self, bg=SURFACE)
        body.pack(fill="both", expand=True, padx=px(24), pady=px(20))
        label(body, "Пользователи", units=2).pack(anchor="w", pady=(0, px(10)))
        box = tk.Frame(body, bg=LINE, padx=1, pady=1)
        box.pack(fill="both", expand=True)
        self.tv = ttk.Treeview(box, columns=("login", "email", "role", "kind", "n"), show="headings",
                               selectmode="browse", height=8)
        for col, text, w, st in (("login", "Логин", 150, False), ("email", "E-mail", 230, True),
                                 ("role", "Роль", 120, False), ("kind", "Вход", 90, False),
                                 ("n", "Услуг", 70, False)):
            self.tv.heading(col, text=text)
            self.tv.column(col, width=px(w), stretch=st)
        self.tv.pack(fill="both", expand=True)

        form = tk.Frame(body, bg=SURFACE)
        form.pack(fill="x", pady=(px(16), 0))
        label(form, "Логин").grid(row=0, column=0, sticky="w")
        label(form, "Пароль").grid(row=0, column=1, sticky="w", padx=px(10))
        self.e1, self.e2 = Field(form, width=16), Field(form, show="•", width=16)
        self.e1.grid(row=1, column=0, sticky="we")
        self.e2.grid(row=1, column=1, sticky="we", padx=px(10))
        Btn(form, "Добавить", lambda: self.guarded(self.add), "primary").grid(row=1, column=2)
        form.columnconfigure(0, weight=1)
        form.columnconfigure(1, weight=1)
        row = tk.Frame(body, bg=SURFACE)
        row.pack(fill="x", pady=(px(14), 0))
        Btn(row, "Сбросить пароль", lambda: self.guarded(self.reset), "secondary").pack(side="left")
        Btn(row, "Удалить", lambda: self.guarded(self.delete), "danger").pack(side="left", padx=px(8))
        Btn(row, "Закрыть", self.close, "ghost").pack(side="right")
        self.reload()

    def reload(self):
        self.tv.delete(*self.tv.get_children())
        for r in self.app.db.list_users():
            self.tv.insert("", "end", iid=str(r["id"]),
                           values=(r["login"], r["email"] or "—", ROLE[r["role"]],
                                   "Google" if r["google"] else "пароль", r["n"]))

    def guarded(self, fn):
        try:
            fn()
        except ShopError as ex:
            messagebox.showwarning("MC studio", str(ex), parent=self)
        self.reload()
        self.app.refresh()

    def pick(self):
        sel = self.tv.selection()
        if not sel:
            raise ShopError("Выберите пользователя в списке")
        return int(sel[0])

    def add(self):
        self.app.db.add_user(self.app.user, self.e1.get(), self.e2.get())
        self.e1.delete(0, "end")
        self.e2.delete(0, "end")

    def delete(self):
        uid = self.pick()
        if messagebox.askyesno("MC studio", "Удалить пользователя вместе со всеми его услугами?", parent=self):
            self.app.db.delete_user(self.app.user, uid)

    def reset(self):
        uid = self.pick()
        pw = ask_secret(self, "Пароль", "Новый пароль (от 6 символов):")
        if pw is not None:
            self.app.db.set_password(self.app.user, uid, pw)


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        theme.setup(self)
        px = theme.px
        self.CELL = px(14)
        self.title("MC studio")
        self.geometry(f"{px(1120)}x{px(800)}")
        self.minsize(px(960), px(700))
        self.configure(bg=BG)
        self.db = DB(os.path.join(data_dir(), "shop.db"))
        self.user = None
        self.edit_id = None
        self.mode = "auth"
        self._google = None
        self.w = self.h = 0
        self.cells = {}
        self.cv = tk.Canvas(self, bg=BG, highlightthickness=0)
        self.cv.pack(fill="both", expand=True)
        self.card = card(self.cv)
        self.cv.bind("<Configure>", self.on_resize)
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.after(70, self.tick)
        self.start()

    def on_close(self):
        if self._google:
            self._google["flow"].cancel()
            self._google = None
        self.db.close()
        self.destroy()

    # ---------- фон и логотип ----------
    def on_resize(self, e):
        self.w, self.h = e.width, e.height
        self.cv.delete("bg")
        self.cells.clear()
        self.draw_logo()

    def tick(self):
        cv, cs = self.cv, self.CELL
        if self.w > 50 and self.h > 50:
            cols, rows = self.w // cs + 1, self.h // cs + 1
            for _ in range(9):
                gx = int(random.gauss(cols / 2, cols * 0.2))
                gy = int(random.gauss(rows / 2, rows * 0.22))
                if 0 <= gx < cols and 0 <= gy < rows and (gx, gy) not in self.cells:
                    item = cv.create_rectangle(gx * cs, gy * cs, gx * cs + cs - 1, gy * cs + cs - 1,
                                               fill=BG, outline="", tags="bg")
                    cv.tag_lower(item)
                    self.cells[(gx, gy)] = [item, 1.0, random.uniform(0.02, 0.06), random.random() < 0.04]
            for key in list(self.cells):
                cell = self.cells[key]
                cell[1] -= cell[2]
                if cell[1] <= 0:
                    cv.delete(cell[0])
                    del self.cells[key]
                    continue
                top = (53, 224, 161) if cell[3] else (16, 90, 64)
                t = cell[1] ** 2
                color = "#%02x%02x%02x" % tuple(int(b + (a - b) * t) for a, b in zip(top, (7, 13, 11)))
                cv.itemconfigure(cell[0], fill=color)
        self.after(70, self.tick)

    def set_mode(self, mode):
        self.mode = mode
        self.draw_logo()

    def draw_logo(self):
        cv, px = self.cv, theme.px
        cv.delete("logo")
        big = self.mode == "auth"
        s = px(10 if big else 5)
        pts = [(c, r) for r, row in enumerate(LETTER_M) for c, ch in enumerate(row) if ch == "X"]
        pts += [(c + 6, r) for r, row in enumerate(LETTER_C) for c, ch in enumerate(row) if ch == "X"]
        x0, y0 = ((self.w - 10 * s) // 2, px(28)) if big else (px(30), px(18))
        f = s / 10
        for pad, col in ((10, "#06251b"), (6, "#0a4733"), (3, "#12795a"), (0, "#ffffff")):
            pad = int(pad * f)
            for c, r in pts:
                cv.create_rectangle(x0 + c * s - pad, y0 + r * s - pad, x0 + (c + 1) * s + pad,
                                    y0 + (r + 1) * s + pad, fill=col, outline="", tags="logo")
        if big:
            cv.create_text(self.w // 2, y0 + 5 * s + px(34), text="studio", fill=TEXT,
                           font=theme.font(2), tags="logo")
        else:
            cv.create_text(x0 + 10 * s + px(18), y0 + 5 * s // 2, text="studio", fill=TEXT,
                           font=theme.font(1), anchor="w", tags="logo")

    # ---------- каркас экранов ----------
    def clear(self):
        for w in self.card.winfo_children():
            w.destroy()
        self.card.place_forget()

    def auth_card(self, title, subtitle):
        """Узкая карточка по центру (вход/регистрация). Возвращает рамку для содержимого."""
        px = theme.px
        self.clear()
        self.set_mode("auth")
        self.card.place(relx=0.5, y=px(200), anchor="n", width=px(480))
        body = tk.Frame(self.card, bg=SURFACE)
        body.pack(fill="both", expand=True, padx=px(34), pady=px(28))
        label(body, title, units=2).pack(anchor="w")
        label(body, subtitle, color=MUTED, wraplength=px(410), justify="left").pack(
            anchor="w", pady=(px(4), px(20)))
        return body

    def or_divider(self, parent):
        px = theme.px
        row = tk.Frame(parent, bg=SURFACE)
        row.pack(fill="x", pady=px(16))
        divider(row).pack(side="left", fill="x", expand=True, pady=px(8))
        label(row, "или", color=MUTED).pack(side="left", padx=px(12))
        divider(row).pack(side="left", fill="x", expand=True, pady=px(8))

    def field_block(self, parent, caption, show="", last=False):
        px = theme.px
        label(parent, caption).pack(anchor="w")
        f = Field(parent, show=show)
        f.pack(fill="x", pady=(px(4), px(14) if not last else 0))
        return f

    # ---------- экраны входа ----------
    def start(self):
        self.setup_screen() if not self.db.has_owner() else self.login_screen()

    def setup_screen(self):
        c = self.auth_card("Первый запуск", "Создайте аккаунт владельца: он управляет всеми услугами.")
        fields = [self.field_block(c, "Логин"), self.field_block(c, "Пароль (от 6 символов)", "•"),
                  self.field_block(c, "Повторите пароль", "•", last=True)]

        def create():
            if fields[1].get() != fields[2].get():
                return messagebox.showwarning("MC studio", "Пароли не совпадают")
            try:
                self.db.create_user(fields[0].get(), fields[1].get(), "owner")
                self.user = self.db.login(fields[0].get(), fields[1].get())
            except ShopError as ex:
                return messagebox.showwarning("MC studio", str(ex))
            self.main_screen()

        fields[2].bind("<Return>", lambda e: create())
        Btn(c, "Создать и войти", create, "primary").pack(fill="x", pady=(theme.px(20), 0))
        self.or_divider(c)
        GoogleBtn(c, "Создать через Google", self.start_google).pack(fill="x")
        fields[0].focus_set()

    def login_screen(self):
        c = self.auth_card("Вход", "Войдите по логину или выберите аккаунт Google.")
        e1 = self.field_block(c, "Логин")
        e2 = self.field_block(c, "Пароль", "•", last=True)

        def go():
            u = self.db.login(e1.get(), e2.get())
            if u is None:
                return messagebox.showerror("MC studio", "Неверный логин или пароль")
            self.user = u
            self.main_screen()

        def guest():
            self.user = None
            self.main_screen()

        e1.bind("<Return>", lambda e: e2.focus_set())
        e2.bind("<Return>", lambda e: go())
        Btn(c, "Войти", go, "primary").pack(fill="x", pady=(theme.px(20), 0))
        self.or_divider(c)
        GoogleBtn(c, "Войти через Google", self.start_google).pack(fill="x")
        Btn(c, "Смотреть каталог без входа", guest, "ghost").pack(fill="x", pady=(theme.px(12), 0))
        e1.focus_set()

    # ---------- вход через Google ----------
    def start_google(self):
        cfg = google_auth.load_config()
        if cfg is None:
            if not GoogleSetupDialog(self).show():
                return
            cfg = google_auth.load_config()
            if cfg is None:
                return
        flow = google_auth.GoogleSignIn(*cfg)
        try:
            url = flow.start()
        except GoogleAuthError as ex:
            return messagebox.showerror("MC studio", str(ex))
        results = queue.Queue()
        state = {"flow": flow, "q": results, "url": url}
        self._google = state

        def worker():
            try:
                results.put(("ok", flow.wait()))
            except GoogleAuthError as ex:
                results.put(("error", str(ex)))
            except Exception as ex:  # любая неожиданность не должна оставлять окно ждать вечно
                results.put(("error", f"Непредвиденная ошибка входа: {ex}"))

        threading.Thread(target=worker, daemon=True).start()
        try:
            webbrowser.open(url)
        except Exception:
            pass  # ссылку можно открыть вручную кнопками на экране ожидания
        self.google_screen(state)
        self.after(150, lambda: self.poll_google(state))

    def google_screen(self, state):
        px = theme.px
        c = self.auth_card("Вход через Google", "Браузер открыт: выберите аккаунт Google для входа. "
                                                "Потом вернитесь сюда.")
        status = label(c, "Ждём ответ от браузера", color=ACCENT)
        status.pack(anchor="w", pady=(0, px(18)))
        Btn(c, "Открыть браузер ещё раз", lambda: webbrowser.open(state["url"]), "secondary").pack(fill="x")

        def copy():
            self.clipboard_clear()
            self.clipboard_append(state["url"])
            status.config(text="Ссылка скопирована")

        Btn(c, "Скопировать ссылку", copy, "ghost").pack(fill="x", pady=(px(8), 0))
        Btn(c, "Отмена", self.cancel_google, "danger").pack(fill="x", pady=(px(16), 0))

        def animate(n=0):
            if self._google is not state:
                return
            try:
                if status.cget("text").startswith("Ждём"):
                    status.config(text="Ждём ответ от браузера" + "." * (n % 4))
            except tk.TclError:
                return
            self.after(450, lambda: animate(n + 1))

        animate()

    def cancel_google(self):
        state, self._google = self._google, None
        if state:
            state["flow"].cancel()
        self.start()

    def poll_google(self, state):
        if self._google is not state:
            return  # вход отменён или окно закрыто
        try:
            kind, payload = state["q"].get_nowait()
        except queue.Empty:
            self.after(150, lambda: self.poll_google(state))
            return
        self._google = None
        if kind != "ok":
            messagebox.showerror("MC studio", payload)
            return self.start()
        try:
            user, created = self.db.google_login(payload["sub"], payload["email"], payload["name"])
        except ShopError as ex:
            messagebox.showerror("MC studio", str(ex))
            return self.start()
        self.user = user
        note = (f"Аккаунт создан: {user['email']}" if created else f"С возвращением, {user['login']}!")
        self.main_screen(note)
        self.lift()
        self.focus_force()

    # ---------- главный экран ----------
    def main_screen(self, note=""):
        px = theme.px
        self.clear()
        self.set_mode("main")
        y = px(78)
        self.card.place(relx=0.5, y=y, anchor="n", relwidth=0.95, relheight=1.0, height=-(y + px(20)))
        self.edit_id = None
        p, u = self.card, self.user

        head = tk.Frame(p, bg=SURFACE)
        head.pack(fill="x", padx=px(22), pady=(px(16), px(14)))
        left = tk.Frame(head, bg=SURFACE)
        left.pack(side="left")
        Avatar(left, u["login"] if u else "?").pack(side="left")
        names = tk.Frame(left, bg=SURFACE)
        names.pack(side="left", padx=px(12))
        label(names, u["login"] if u else "Гость").pack(anchor="w")
        sub = (ROLE[u["role"]] + (f" · {u['email']}" if u and u["email"] else "")) if u else "просмотр каталога"
        label(names, sub, color=MUTED).pack(anchor="w")
        Btn(head, "Выйти" if u else "Войти", self.logout, "secondary").pack(side="right", padx=(px(8), 0))
        if u:
            Btn(head, "Пароль", self.change_password, "ghost").pack(side="right", padx=px(4))
        if u and u["role"] == "owner":
            Btn(head, "Пользователи", lambda: UsersDialog(self).show(), "ghost").pack(side="right", padx=px(4))
        divider(p).pack(fill="x")

        if note:
            banner = tk.Frame(p, bg=ACCENT_DIM)
            banner.pack(fill="x")
            label(banner, note, color=ACCENT).pack(anchor="w", padx=px(22), pady=px(8))
            self.after(6000, lambda: banner.destroy() if banner.winfo_exists() else None)

        bar = tk.Frame(p, bg=SURFACE)
        bar.pack(fill="x", padx=px(22), pady=(px(16), px(8)))
        label(bar, "Поиск").pack(side="left")
        self.search = tk.StringVar()
        self.search.trace_add("write", lambda *a: self.refresh())
        Field(bar, width=28, textvariable=self.search).pack(side="left", padx=px(12))
        self.mine = tk.BooleanVar(value=False)
        if u:
            Toggle(bar, "Только мои", self.mine, self.refresh).pack(side="left", padx=px(10))
        self.count = label(bar, "", color=MUTED)
        self.count.pack(side="right")

        box = tk.Frame(p, bg=LINE, padx=1, pady=1)
        box.pack(fill="both", expand=True, padx=px(22), pady=px(8))
        self.tree = ttk.Treeview(box, columns=("title", "descr", "price", "seller"),
                                 show="headings", selectmode="browse")
        for col, text, w, anc, st in (("title", "Услуга", 240, "w", False), ("descr", "Описание", 380, "w", True),
                                      ("price", "Цена", 130, "e", False), ("seller", "Продавец", 150, "w", False)):
            self.tree.heading(col, text=text, anchor="w" if anc == "w" else "e")
            self.tree.column(col, width=px(w), anchor=anc, stretch=st)
        self.tree.tag_configure("mine", foreground=ACCENT)
        self.tree.tag_configure("odd", background="#0b1511")
        sb = ttk.Scrollbar(box, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        self.empty = label(box, "Пока ничего не найдено", color=MUTED, bg=SURFACE)

        if u:
            self.build_editor(p)
        else:
            row = tk.Frame(p, bg=SURFACE)
            row.pack(fill="x", padx=px(22), pady=(px(6), px(18)))
            label(row, "Войдите, чтобы выставлять свои услуги", color=MUTED).pack(side="left")
            Btn(row, "Войти", self.logout, "primary").pack(side="right")
        self.refresh()

    def build_editor(self, p):
        px = theme.px
        ed = card(p, bg=SURFACE2)
        ed.pack(fill="x", padx=px(22), pady=(px(8), px(20)))
        inner = tk.Frame(ed, bg=SURFACE2)
        inner.pack(fill="x", padx=px(18), pady=px(16))
        self.f_title, self.f_price, self.f_descr = Field(inner, width=26), Field(inner, width=12), Field(inner, width=60)
        label(inner, "Название").grid(row=0, column=0, sticky="w")
        label(inner, "Цена, ₽").grid(row=0, column=1, sticky="w", padx=px(12))
        self.f_title.grid(row=1, column=0, sticky="we")
        self.f_price.grid(row=1, column=1, sticky="we", padx=px(12))
        label(inner, "Описание").grid(row=2, column=0, sticky="w", pady=(px(10), 0))
        self.f_descr.grid(row=3, column=0, columnspan=2, sticky="we")
        inner.columnconfigure(0, weight=1)
        for f in (self.f_title, self.f_price, self.f_descr):
            f.bind("<Return>", lambda e: self.save())
        bt = tk.Frame(inner, bg=SURFACE2)
        bt.grid(row=4, column=0, columnspan=2, sticky="w", pady=(px(16), 0))
        self.save_btn = Btn(bt, "Выставить", self.save, "primary")
        self.save_btn.pack(side="left", padx=(0, px(8)))
        Btn(bt, "Изменить выбранное", self.edit_selected, "secondary").pack(side="left", padx=px(4))
        Btn(bt, "Убрать выбранное", self.remove_selected, "danger").pack(side="left", padx=px(4))
        Btn(bt, "Очистить", self.reset_form, "ghost").pack(side="left", padx=px(4))

    def refresh(self):
        u = self.user
        owner_id = u["id"] if (u and self.mine.get()) else None
        rows = self.db.list_services(self.search.get(), owner_id)
        self.tree.delete(*self.tree.get_children())
        for i, r in enumerate(rows):
            tags = (("mine",) if (u and r["owner_id"] == u["id"]) else ()) + (("odd",) if i % 2 else ())
            self.tree.insert("", "end", iid=str(r["id"]), tags=tags,
                             values=(r["title"], r["descr"], fmt_price(r["price"]), r["seller"]))
        self.count.config(text=f"Услуг: {len(rows)}")
        if rows:
            self.empty.place_forget()
        else:
            self.empty.place(relx=0.5, rely=0.5, anchor="center")

    def selected_id(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("MC studio", "Сначала выберите услугу в списке")
            return None
        return int(sel[0])

    def reset_form(self):
        self.edit_id = None
        for f in (self.f_title, self.f_price, self.f_descr):
            f.delete(0, "end")
        self.save_btn.set_text("Выставить")

    def save(self):
        try:
            price = parse_price(self.f_price.get())
            if self.edit_id:
                self.db.update_service(self.user, self.edit_id, self.f_title.get(), self.f_descr.get(), price)
            else:
                self.db.add_service(self.user, self.f_title.get(), self.f_descr.get(), price)
        except ShopError as ex:
            return messagebox.showwarning("MC studio", str(ex))
        self.reset_form()
        self.refresh()

    def edit_selected(self):
        sid = self.selected_id()
        if sid is None:
            return
        if not self.db.can_modify(self.user, sid):
            return messagebox.showwarning("MC studio", "Можно менять только свои услуги")
        s = self.db.get_service(sid)
        self.reset_form()
        self.f_title.insert(0, s["title"])
        self.f_price.insert(0, fmt_number(s["price"]))
        self.f_descr.insert(0, s["descr"])
        self.edit_id = sid
        self.save_btn.set_text("Сохранить изменения")

    def remove_selected(self):
        sid = self.selected_id()
        if sid is None:
            return
        if not messagebox.askyesno("MC studio", "Убрать выбранную услугу из магазина?"):
            return
        try:
            self.db.delete_service(self.user, sid)
        except ShopError as ex:
            return messagebox.showwarning("MC studio", str(ex))
        if self.edit_id == sid:
            self.reset_form()
        self.refresh()

    def logout(self):
        self.user = None
        self.start()

    def change_password(self):
        uid = self.user["id"]
        has_pw = self.db.has_password(uid)
        if has_pw:
            old = ask_secret(self, "Пароль", "Текущий пароль:")
            if old is None:
                return
            if self.db.login(self.user["login"], old) is None:
                return messagebox.showerror("MC studio", "Текущий пароль неверный")
        new = ask_secret(self, "Пароль", "Новый пароль (от 6 символов):" if has_pw else
                         "Задайте пароль, чтобы входить и по логину (от 6 символов):")
        if new is None:
            return
        try:
            self.db.set_password(self.user, uid, new)
            messagebox.showinfo("MC studio", "Пароль сохранён")
        except ShopError as ex:
            messagebox.showwarning("MC studio", str(ex))


def _log(path, text):
    try:
        with open(path, "a", encoding="utf-8") as f:
            f.write(text + "\n")
    except OSError:
        pass


def selftest(out_path):
    """Проверка в CI: окно создаётся, шрифт и база на месте. Каждый шаг сразу пишется в файл;
    если что-то зависнет, сторожевой таймер сам завершит программу, и CI увидит причину."""
    try:
        open(out_path, "w", encoding="utf-8").close()
    except OSError:
        pass

    def watchdog():
        _log(out_path, "SELFTEST FAILED: timeout, the window did not finish starting in 60 s")
        os._exit(3)

    timer = threading.Timer(60, watchdog)
    timer.daemon = True
    timer.start()
    ok = True
    try:
        _log(out_path, "start: python " + sys.version.split()[0] + ", frozen=" + str(getattr(sys, "frozen", False)))
        font_file = ui_kit.resource_path("assets", ui_kit.FONT_FILE)
        if not os.path.exists(font_file):
            raise RuntimeError("не найден файл шрифта: " + font_file)
        _log(out_path, "font file found")
        app = App()
        _log(out_path, "window created")
        app.update()
        _log(out_path, f"font_loaded={theme.custom_font} family={theme.family}")
        _log(out_path, f"has_owner={app.db.has_owner()}")
        app.on_close()
        _log(out_path, "SELFTEST OK")
    except Exception:
        import traceback
        ok = False
        _log(out_path, traceback.format_exc())
        _log(out_path, "SELFTEST FAILED")
    timer.cancel()
    return 0 if ok else 1


def report_crash():
    """В .exe без консоли ошибки не видны: пишем их в crash.log и показываем окно."""
    import traceback
    text = traceback.format_exc()
    log = ""
    try:
        log = os.path.join(data_dir(), "crash.log")
        with open(log, "a", encoding="utf-8") as f:
            f.write(text + "\n")
    except OSError:
        pass
    try:
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("MC studio", "Программа завершилась с ошибкой.\n"
                             + (f"Подробности: {log}\n\n" if log else "\n") + text[-600:])
        root.destroy()
    except Exception:
        pass


def main():
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    # режим самопроверки для CI: путь к файлу результата — из переменной окружения или аргумента
    out = os.environ.get("MC_SELFTEST_OUT") or (sys.argv[2] if len(sys.argv) >= 3 and sys.argv[1] == "--selftest" else "")
    if out:
        ui_kit.load_font()
        sys.exit(selftest(out))
    try:
        ui_kit.load_font()  # до создания окна
        App().mainloop()
    except Exception:
        report_crash()
        sys.exit(1)


if __name__ == "__main__":
    main()
