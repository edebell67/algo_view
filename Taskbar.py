# taskbar.py – movable grip, exit button, wheel-scroll, dedup by PID,
#              live-green, minimise-all button, active-panel highlight,
#              **always-on-top toggle (📌)**

import sys, ctypes, tkinter as tk
import tkinter.font as tkfont
import win32con, win32gui, win32process

# ── DPI awareness ───────────────────────────────────────────────────────────
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass

user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
SW_RESTORE = 9
GA_ROOT    = 2     # GetAncestor flag


def _attach_foreground(hwnd: int) -> None:
    """Bring an external window to the foreground without stealing focus artefacts."""
    tgt = user32.GetWindowThreadProcessId(hwnd, None)
    cur = kernel32.GetCurrentThreadId()
    user32.AttachThreadInput(tgt, cur, True)
    user32.ShowWindow(hwnd, SW_RESTORE)
    user32.SetForegroundWindow(hwnd)
    user32.AttachThreadInput(tgt, cur, False)

# ── caption keywords to recognise a TradePanel window ───────────────────────
# Any visible, top-level window whose *title* contains one of these substrings
# (case-insensitive) will be shown on the bar.
TP_TITLE_SNIPS: tuple[str, ...] = ("tradepanel", "strategy")


# ── enumerate one HWND per process ──────────────────────────────────────────

def _find_tradepanels() -> list[tuple[int, str]]:
    """Return [(hwnd, title), …] where title matches any TP_TITLE_SNIPS substring."""
    out, seen = [], set()

    def cb(hwnd, _):
        # ---------- basic window hygiene ----------
        if not win32gui.IsWindowVisible(hwnd):             # not visible → skip
            return True
        if win32gui.GetWindow(hwnd, win32con.GW_OWNER):    # owned/tool window → skip
            return True
        if win32gui.GetParent(hwnd):                       # child window → skip
            return True

        title = win32gui.GetWindowText(hwnd)
        title_lower = title.lower()

        # ---------- caption keyword filter ----------
        if not any(sn in title_lower for sn in TP_TITLE_SNIPS):
            return True  # does not look like a TradePanel/Strategy window

        # ---------- de-dup by process ----------
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        if pid in seen:                                    # already have a window for this PID
            return True
        seen.add(pid)

        out.append((hwnd, title))
        return True

    win32gui.EnumWindows(cb, None)
    return out


# ── GUI ─────────────────────────────────────────────────────────────────────
class TaskBar(tk.Tk):
    POLL_MS, BAR_H = 1500, 60  # Increased height for scrollbar

    def __init__(self):
        super().__init__()

        # ── always-on-top state ────────────────────────────────────────────
        self._always_on_top = False
        self.attributes("-topmost", self._always_on_top)

        self.overrideredirect(True)
        self.configure(bg="#1e1e1e")

        scr_w = self.winfo_screenwidth()
        self.geometry(f"{scr_w}x{self.BAR_H}+0+0")

        # ── fonts for normal vs. active buttons ────────────────────────────
        self._normal_font = tkfont.Font(family="Segoe UI", size=9)
        self._bold_font   = tkfont.Font(family="Segoe UI", size=9, weight="bold")

        # ── draggable grip ─────────────────────────────────────────────────
        self._drag_off = (0, 0)
        grip = tk.Label(self, text="☰", font=("Segoe UI", 10),
                        bg="#1e1e1e", fg="#777", width=2, cursor="fleur")
        grip.pack(side="left", fill="y")
        for w in (grip, self):            # drag from grip or empty background
            w.bind("<ButtonPress-1>", self._start_drag)
            w.bind("<B1-Motion>",     self._on_drag)

        # ── scrollable button strip ────────────────────────────────────────
        scroll_container = tk.Frame(self, bg="#1e1e1e")
        scroll_container.pack(side="left", fill="both", expand=True)

        self._canvas = tk.Canvas(scroll_container, bg="#1e1e1e", highlightthickness=0)
        self._inner  = tk.Frame(self._canvas, bg="#1e1e1e")
        self._canvas.create_window((0, 0), window=self._inner, anchor="nw")

        # --- Add Horizontal Scrollbar ---
        self._scrollbar = tk.Scrollbar(scroll_container, orient="horizontal", command=self._canvas.xview)
        self._canvas.configure(xscrollcommand=self._scrollbar.set)

        self._scrollbar.pack(side="bottom", fill="x")
        self._canvas.pack(side="top", fill="both", expand=True)

        # mouse-wheel side-scroll
        self._canvas.bind("<Enter>", lambda _: self._canvas.bind_all("<MouseWheel>", self._wheel))
        self._canvas.bind("<Leave>", lambda _: self._canvas.unbind_all("<MouseWheel>"))

        # ── minimise-all button ────────────────────────────────────────────
        min_btn = tk.Button(self, text="–", font=("Segoe UI", 11, "bold"),
                            bg="#1e1e1e", fg="#bbbbbb", width=2,
                            relief="flat", cursor="arrow",
                            command=self._minimise_all,
                            activebackground="#1e1e1e",
                            activeforeground="#dddddd")
        min_btn.pack(side="right", fill="y")

        # ── pin / unpin button ─────────────────────────────────────────────
        self._pin_btn = tk.Button(self, text="📌", font=("Segoe UI", 9),
                                  bg="#1e1e1e", fg="#bbbbbb", width=2,
                                  relief="flat", cursor="arrow",
                                  command=self._toggle_topmost,
                                  activebackground="#1e1e1e",
                                  activeforeground="#dddddd")
        self._pin_btn.pack(side="right", fill="y")

        # ── exit / close button ────────────────────────────────────────────
        exit_btn = tk.Button(self, text="✕", font=("Segoe UI", 9, "bold"),
                             bg="#1e1e1e", fg="#ff5555", width=2,
                             relief="flat", cursor="arrow",
                             command=self.destroy, activebackground="#1e1e1e",
                             activeforeground="#ff7777")
        exit_btn.pack(side="right", fill="y")

        # ── collections ────────────────────────────────────────────────────
        self._buttons: dict[int, tk.Button] = {}   # hwnd → tk.Button
        self._active_hwnd: int | None = None       # highlighted hwnd

        # ── optional keyboard shortcut for pin/unpin ───────────────────────
        self.bind_all("<Control-Alt-p>", lambda e: self._toggle_topmost())

        self.after(100, self._poll)

    # ── drag handlers ──────────────────────────────────────────────────────
    def _start_drag(self, evt):
        self._drag_off = (evt.x_root - self.winfo_x(),
                          evt.y_root - self.winfo_y())

    def _on_drag(self, evt):
        x = evt.x_root - self._drag_off[0]
        y = evt.y_root - self._drag_off[1]
        self.geometry(f"+{x}+{y}")

    # ── wheel scroll ─
    def _wheel(self, evt):
        self._canvas.xview_scroll(int(-evt.delta / 120), "units")

    # ── minimise every TradePanel window currently detected ─
    def _minimise_all(self):
        try:
            for hwnd, _ in _find_tradepanels():
                win32gui.ShowWindow(hwnd, win32con.SW_FORCEMINIMIZE)
        except Exception as e:
            print("Minimise-all error:", e, file=sys.stderr)

    # ── always-on-top toggle ───────────────────────────────────────────────
    def _toggle_topmost(self):
        self._always_on_top = not self._always_on_top
        self.attributes("-topmost", self._always_on_top)

        # Give immediate visual feedback & force z-order
        if self._always_on_top:
            self.lift()
            self._pin_btn.configure(fg="#55ff55")  # green when pinned
        else:
            self.lower()
            self._pin_btn.configure(fg="#bbbbbb")  # grey when un-pinned

    # ── polling loop ─
    def _poll(self):
        try:
            self._update_buttons(_find_tradepanels())
            self._apply_active_highlight()
        except Exception as e:
            print("Poll error:", e, file=sys.stderr)
        self.after(self.POLL_MS, self._poll)

    # ── create / update button strip ─
    def _update_buttons(self, panels):
        live_hwnds = {h for h, _ in panels}

        # remove dead ones
        for hwnd in list(self._buttons):
            if hwnd not in live_hwnds:
                self._buttons[hwnd].destroy()
                del self._buttons[hwnd]

        # create/update live ones
        for hwnd, title in panels:
            live = "live" in title.lower()
            clr  = "#28a745" if live else "#3a3a3a"

            if hwnd in self._buttons:
                self._buttons[hwnd].configure(text=self._trim(title),
                                              bg=clr, activebackground=clr)
                continue

            btn = tk.Button(self._inner,
                            text=self._trim(title),
                            bg=clr, fg="white",
                            font=self._normal_font,
                            relief="flat",
                            activebackground=clr,
                            command=lambda h=hwnd: self._on_button_click(h))
            btn.pack(side="left", padx=4, pady=4)
            self._buttons[hwnd] = btn

        self._inner.update_idletasks()
        self._canvas.config(scrollregion=self._canvas.bbox("all"))

    # ── handle button click ─
    def _on_button_click(self, hwnd: int):
        _attach_foreground(hwnd)
        self._active_hwnd = hwnd
        self._apply_active_highlight()

    # ── highlight whichever TradePanel is foreground ─
    def _apply_active_highlight(self):
        try:
            fg_hwnd = win32gui.GetForegroundWindow()
        except Exception:
            fg_hwnd = None

        # Resolve to top-level window
        if fg_hwnd:
            fg_root = user32.GetAncestor(fg_hwnd, GA_ROOT)
        else:
            fg_root = None

        # Treat our stored click as authoritative fallback
        active = fg_root if fg_root in self._buttons else self._active_hwnd
        self._active_hwnd = active

        for hwnd, btn in self._buttons.items():
            if hwnd == active:
                btn.configure(fg="#ff4444", font=self._bold_font)
            else:
                btn.configure(fg="white",   font=self._normal_font)

    @staticmethod
    def _trim(s: str, max_len: int = 22) -> str:
        return s if len(s) <= max_len else s[:max_len] + "…"


# ── entry ────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    TaskBar().mainloop()
