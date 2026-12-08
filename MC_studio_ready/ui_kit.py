# -*- coding: utf-8 -*-
"""Тема и самодельные виджеты MC studio: шрифт Bit Cell, плоские кнопки, поля, карточки."""
import os
import sys
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

FONT_FILE = "bitcell_memesbruh03.ttf"
FONT_FAMILY = "Bit Cell"  # внутреннее имя шрифта в .ttf
FALLBACK_FAMILY = "Consolas"

# Палитра
BG = "#070d0b"
SURFACE = "#0e1814"
SURFACE2 = "#142720"
FIELD = "#0a130f"
LINE = "#1f3a2f"
ACCENT = "#35e0a1"
ACCENT_HOVER = "#6cf2bd"
ACCENT_DIM = "#123d2d"
TEXT = "#e8f6ef"
MUTED = "#86a396"
DANGER = "#e5575a"
DANGER_DIM = "#3d1a1c"
DARK = "#04110c"
SELECT = "#1a6a50"


def resource_path(*parts):
    """Путь к файлу рядом со скриптом или внутри собранного .exe (PyInstaller)."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, *parts)


def load_font():
    """Подключает шрифт из assets на время работы программы (Windows). Вызывать ДО создания окна."""
    if os.name != "nt":
        return False
    try:
        import ctypes
        path = resource_path("assets", FONT_FILE)
        if not os.path.exists(path):
            return False
        FR_PRIVATE = 0x10  # шрифт виден только этому процессу, в систему не устанавливается
        return ctypes.windll.gdi32.AddFontResourceExW(path, FR_PRIVATE, 0) > 0
    except Exception:
        return False


class Theme:
    """Размеры и шрифты. Шрифт Bit Cell пиксельный (сетка 16 px), поэтому размеры кратны 16 — буквы чёткие."""
    family = FALLBACK_FAMILY
    custom_font = False
    s = 1.0   # масштаб Windows (1.0 = 100%)
    k = 1     # целый множитель размера шрифта

    def setup(self, root):
        self.s = max(1.0, root.winfo_fpixels("1i") / 96.0)
        self.k = max(1, round(self.s + 0.2))
        try:
            self.custom_font = FONT_FAMILY in tkfont.families(root)
        except tk.TclError:
            self.custom_font = False
        self.family = FONT_FAMILY if self.custom_font else FALLBACK_FAMILY
        self._style(root)

    def px(self, n):
        return int(round(n * self.s))

    def font(self, units=1):
        """units: 1 — обычный текст (16 px), 2 — заголовок (32 px), 3 — крупный (48 px). Минус = размер в пикселях."""
        return (self.family, -16 * self.k * units)

    def _style(self, root):
        st = ttk.Style(root)
        st.theme_use("clam")
        f = self.font()
        st.configure("Treeview", background=SURFACE, fieldbackground=SURFACE, foreground=TEXT,
                     rowheight=self.px(38), font=f, borderwidth=0, relief="flat")
        st.configure("Treeview.Heading", background=SURFACE2, foreground=ACCENT, font=f,
                     relief="flat", borderwidth=0, padding=(self.px(10), self.px(8)))
        st.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        st.map("Treeview", background=[("selected", SELECT)], foreground=[("selected", "#ffffff")])
        st.map("Treeview.Heading", background=[("active", ACCENT_DIM)])
        st.configure("Vertical.TScrollbar", background=ACCENT_DIM, troughcolor=SURFACE, bordercolor=SURFACE,
                     lightcolor=ACCENT_DIM, darkcolor=ACCENT_DIM, arrowcolor=ACCENT, relief="flat")
        st.map("Vertical.TScrollbar", background=[("active", SELECT)])


theme = Theme()


def label(parent, text="", color=TEXT, units=1, bg=None, **kw):
    return tk.Label(parent, text=text, fg=color, bg=bg or parent.cget("bg"), font=theme.font(units), **kw)


def divider(parent, color=LINE):
    return tk.Frame(parent, bg=color, height=1)


def card(parent, bg=SURFACE, border=LINE):
    return tk.Frame(parent, bg=bg, highlightthickness=1, highlightbackground=border, highlightcolor=border)


# ---------- кнопка ----------
class Btn(tk.Label):
    # вид: (фон, текст, фон при наведении, текст при наведении, рамка)
    KINDS = {
        "primary": (ACCENT, DARK, ACCENT_HOVER, DARK, ACCENT),
        "secondary": (SURFACE2, TEXT, ACCENT_DIM, ACCENT, LINE),
        "danger": (DANGER_DIM, "#ffb3b5", DANGER, DARK, "#5a2528"),
        "ghost": (None, MUTED, SURFACE2, TEXT, None),  # None = цвет родителя
    }

    def __init__(self, parent, text, command=None, kind="primary", **kw):
        pbg = parent.cget("bg")
        bg, fg, hbg, hfg, border = self.KINDS[kind]
        self._bg, self._fg, self._hbg, self._hfg = bg or pbg, fg, hbg, hfg
        border = border or pbg
        super().__init__(parent, text=text, bg=self._bg, fg=self._fg, font=theme.font(), cursor="hand2",
                         padx=theme.px(16), pady=theme.px(9), highlightthickness=1,
                         highlightbackground=border, highlightcolor=border, **kw)
        self._command = command
        self._enabled = True
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<ButtonRelease-1>", self._release)

    def _enter(self, _e):
        if self._enabled:
            self.config(bg=self._hbg, fg=self._hfg)

    def _leave(self, _e):
        self.config(bg=self._bg, fg=self._fg if self._enabled else MUTED)

    def _release(self, e):
        inside = 0 <= e.x < self.winfo_width() and 0 <= e.y < self.winfo_height()
        if self._enabled and inside and self._command:
            self._command()  # команда может перерисовать экран и уничтожить эту кнопку — после неё self не трогаем

    def set_text(self, text):
        self.config(text=text)

    def set_enabled(self, flag):
        self._enabled = flag
        self.config(bg=self._bg, fg=self._fg if flag else MUTED, cursor="hand2" if flag else "arrow")


# ---------- поле ввода ----------
class Field(tk.Frame):
    """Поле с рамкой, которая подсвечивается при фокусе."""

    def __init__(self, parent, show="", width=20, textvariable=None):
        super().__init__(parent, bg=LINE, padx=1, pady=1)
        kw = {"textvariable": textvariable} if textvariable is not None else {}
        self.entry = tk.Entry(self, bg=FIELD, fg=TEXT, insertbackground=ACCENT, relief="flat", bd=0,
                              font=theme.font(), show=show, width=width, highlightthickness=0,
                              selectbackground=SELECT, selectforeground="#ffffff", **kw)
        self.entry.pack(fill="x", ipady=theme.px(7), ipadx=theme.px(8))
        self.entry.bind("<FocusIn>", lambda e: self.config(bg=ACCENT))
        self.entry.bind("<FocusOut>", lambda e: self.config(bg=LINE))

    def get(self):
        return self.entry.get()

    def insert(self, index, text):
        self.entry.insert(index, text)

    def delete(self, first, last=None):
        self.entry.delete(first, last)

    def focus_set(self):
        self.entry.focus_set()

    def bind(self, sequence=None, func=None, add=None):
        return self.entry.bind(sequence, func, add)


# ---------- переключатель «галочка» ----------
class Toggle(tk.Frame):
    def __init__(self, parent, text, variable, command=None):
        bg = parent.cget("bg")
        super().__init__(parent, bg=bg, cursor="hand2")
        self.var, self.command = variable, command
        size = theme.px(20)
        self.box = tk.Canvas(self, width=size, height=size, bg=bg, highlightthickness=0, cursor="hand2")
        self.box.pack(side="left")
        self.text = tk.Label(self, text=text, bg=bg, fg=TEXT, font=theme.font(), cursor="hand2")
        self.text.pack(side="left", padx=(theme.px(8), 0))
        for w in (self, self.box, self.text):
            w.bind("<Button-1>", self._toggle)
        self._draw()

    def _draw(self):
        c, size, m = self.box, theme.px(20), theme.px(2)
        c.delete("all")
        on = bool(self.var.get())
        c.create_rectangle(m, m, size - m, size - m, outline=ACCENT if on else LINE, width=2,
                           fill=ACCENT_DIM if on else FIELD)
        if on:
            i = theme.px(6)
            c.create_rectangle(i, i, size - i, size - i, fill=ACCENT, outline="")

    def _toggle(self, _e=None):
        self.var.set(not self.var.get())
        self._draw()
        if self.command:
            self.command()


# ---------- аватар ----------
class Avatar(tk.Canvas):
    def __init__(self, parent, letter, size=40):
        size = theme.px(size)
        super().__init__(parent, width=size, height=size, bg=parent.cget("bg"), highlightthickness=0)
        self.create_rectangle(1, 1, size - 1, size - 1, fill=ACCENT_DIM, outline=ACCENT)
        self.create_text(size // 2, size // 2, text=(letter or "?")[:1].upper(), fill=ACCENT, font=theme.font())


# ---------- кнопка «Войти через Google» ----------
class GoogleBtn(tk.Canvas):
    """Белая кнопка с логотипом Google (нарисован на холсте, без внешних файлов)."""

    def __init__(self, parent, text, command=None):
        super().__init__(parent, height=theme.px(46), bg=parent.cget("bg"), highlightthickness=0, cursor="hand2")
        self._text, self._command, self._bg = text, command, "#ffffff"
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Enter>", lambda e: self._set_bg("#e8f5ef"))
        self.bind("<Leave>", lambda e: self._set_bg("#ffffff"))
        self.bind("<ButtonRelease-1>", self._release)

    def _set_bg(self, color):
        self._bg = color
        self._draw()

    def _release(self, e):
        if self._command and 0 <= e.x < self.winfo_width() and 0 <= e.y < self.winfo_height():
            self._command()

    def _draw(self):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 10:
            return
        self.delete("all")
        self.create_rectangle(0, 0, w, h, fill=self._bg, outline="")
        cx, cy, r, lw = theme.px(28), h // 2, theme.px(9), max(3, theme.px(4))
        box = (cx - r, cy - r, cx + r, cy + r)
        for start, extent, color in ((40, 115, "#ea4335"), (155, 60, "#fbbc05"),
                                     (215, 85, "#34a853"), (300, 60, "#4285f4")):
            self.create_arc(*box, start=start, extent=extent, style="arc", outline=color, width=lw)
        self.create_line(cx, cy, cx + r + lw // 2, cy, fill="#4285f4", width=lw)
        self.create_text(w // 2 + theme.px(14), h // 2, text=self._text, fill="#1f1f1f", font=theme.font())


# ---------- диалоги ----------
class Modal(tk.Toplevel):
    def __init__(self, parent, title, width, height):
        super().__init__(parent)
        self.parent = parent
        self.title(title)
        self.configure(bg=SURFACE)
        self.resizable(False, False)
        self.transient(parent)
        w, h = theme.px(width), theme.px(height)
        x = parent.winfo_rootx() + max(0, (parent.winfo_width() - w) // 2)
        y = parent.winfo_rooty() + max(0, (parent.winfo_height() - h) // 3)
        self.geometry(f"{w}x{h}+{x}+{y}")
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", lambda e: self.close())
        self.result = None
        self.update_idletasks()
        try:
            self.grab_set()
        except tk.TclError:
            pass

    def close(self, result=None):
        self.result = result
        try:
            self.grab_release()
        except tk.TclError:
            pass
        self.destroy()

    def show(self):
        self.wait_window(self)
        return self.result


def ask_secret(parent, title, prompt):
    """Запрос пароля в стиле приложения. Возвращает строку или None, если нажали «Отмена»."""
    d = Modal(parent, title, 460, 250)
    body = tk.Frame(d, bg=SURFACE)
    body.pack(fill="both", expand=True, padx=theme.px(28), pady=theme.px(24))
    label(body, prompt, wraplength=theme.px(400), justify="left").pack(anchor="w", pady=(0, theme.px(12)))
    fld = Field(body, show="•", width=30)
    fld.pack(fill="x")
    row = tk.Frame(body, bg=SURFACE)
    row.pack(fill="x", pady=(theme.px(20), 0))
    Btn(row, "Готово", lambda: d.close(fld.get()), "primary").pack(side="left")
    Btn(row, "Отмена", lambda: d.close(None), "ghost").pack(side="left", padx=theme.px(8))
    fld.bind("<Return>", lambda e: d.close(fld.get()))
    fld.focus_set()
    return d.show()
