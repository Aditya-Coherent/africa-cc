"""CoherentConnect Desktop v2 — minimal Outlook sender."""
from __future__ import annotations

import logging
import sys
import threading
import tkinter as tk
from tkinter import messagebox, ttk

import api
import config
import outlook
import scheduler

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("desktop_v2.log", encoding="utf-8"),
    ],
)
log = logging.getLogger("desktop_v2.app")

# ── Palette ───────────────────────────────────────────────────────────────────
BG          = "#1a1a1a"
SURFACE     = "#242424"
SURFACE2    = "#2e2e2e"
BORDER      = "#383838"
ACCENT      = "#f59e0b"
ACCENT_DIM  = "#92610a"
TEXT        = "#f0f0f0"
TEXT_MUT    = "#888888"
GREEN       = "#22c55e"
RED         = "#ef4444"
FONT        = ("Segoe UI", 10)
FONT_SM     = ("Segoe UI", 9)
FONT_BOLD   = ("Segoe UI", 10, "bold")
FONT_H      = ("Segoe UI", 13, "bold")


def _style_btn(btn: tk.Button, primary: bool = False) -> None:
    if primary:
        btn.configure(bg=ACCENT, fg="#000", activebackground=ACCENT_DIM,
                      activeforeground="#000", relief="flat", cursor="hand2",
                      font=FONT_BOLD, padx=14, pady=6)
    else:
        btn.configure(bg=SURFACE2, fg=TEXT, activebackground=BORDER,
                      activeforeground=TEXT, relief="flat", cursor="hand2",
                      font=FONT, padx=10, pady=5)


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("CoherentConnect Desktop")
        self.geometry("680x580")
        self.minsize(580, 480)
        self.configure(bg=BG)
        self._cfg = config.load_config()
        self._tick_id: str | None = None
        self._sent_log: list[dict] = []   # in-memory only — no data.json
        self._build()
        self._apply_config()
        self.after(200, self._refresh_accounts)
        self.after(1000, self._schedule_tick)

    # ── UI build ──────────────────────────────────────────────────────────────

    def _build(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        # Header
        hdr = tk.Frame(self, bg=SURFACE, pady=12)
        hdr.grid(row=0, column=0, sticky="ew")
        tk.Label(hdr, text="CoherentConnect Desktop", font=FONT_H,
                 bg=SURFACE, fg=TEXT).pack(side="left", padx=20)

        self._status_lbl = tk.Label(hdr, text="●  Idle", font=FONT_SM,
                                    bg=SURFACE, fg=TEXT_MUT)
        self._status_lbl.pack(side="right", padx=20)

        # Notebook tabs
        style = ttk.Style(self)
        style.theme_use("default")
        style.configure("TNotebook", background=BG, borderwidth=0)
        style.configure("TNotebook.Tab", background=SURFACE2, foreground=TEXT_MUT,
                        padding=[14, 6], font=FONT)
        style.map("TNotebook.Tab",
                  background=[("selected", SURFACE)],
                  foreground=[("selected", TEXT)])

        nb = ttk.Notebook(self)
        nb.grid(row=1, column=0, sticky="nsew", padx=0, pady=0)

        self._tab_main   = tk.Frame(nb, bg=BG)
        self._tab_settings = tk.Frame(nb, bg=BG)
        nb.add(self._tab_main,     text="  Outreach  ")
        nb.add(self._tab_settings, text="  Settings  ")

        self._build_main(self._tab_main)
        self._build_settings(self._tab_settings)

    def _build_main(self, parent: tk.Frame) -> None:
        parent.grid_columnconfigure(0, weight=1)
        parent.grid_rowconfigure(1, weight=1)

        # Stats bar
        stats = tk.Frame(parent, bg=SURFACE, pady=10)
        stats.grid(row=0, column=0, sticky="ew", padx=0)
        for col, (label, attr) in enumerate([
            ("Pending", "_lbl_pending"),
            ("Sent",    "_lbl_sent"),
            ("Failed",  "_lbl_failed"),
        ]):
            f = tk.Frame(stats, bg=SURFACE)
            f.pack(side="left", padx=24)
            tk.Label(f, text=label, font=FONT_SM, bg=SURFACE, fg=TEXT_MUT).pack()
            lbl = tk.Label(f, text="—", font=("Segoe UI", 16, "bold"),
                           bg=SURFACE, fg=TEXT)
            lbl.pack()
            setattr(self, attr, lbl)

        self._retry_btn = tk.Button(stats, text="↺ Retry Failed",
                                    command=self._on_retry_all)
        _style_btn(self._retry_btn)
        self._retry_btn.configure(fg=RED)
        self._retry_btn.pack(side="right", padx=20)
        self._retry_btn.pack_forget()  # hidden until there are failures

        # Sent log list
        list_frame = tk.Frame(parent, bg=BG)
        list_frame.grid(row=1, column=0, sticky="nsew", padx=16, pady=(12, 4))
        list_frame.grid_columnconfigure(0, weight=1)
        list_frame.grid_rowconfigure(1, weight=1)

        tk.Label(list_frame, text="Sent this session", font=FONT_BOLD,
                 bg=BG, fg=TEXT_MUT).grid(row=0, column=0, sticky="w", pady=(0, 6))

        self._log_canvas = tk.Canvas(list_frame, bg=BG, highlightthickness=0)
        sb = tk.Scrollbar(list_frame, orient="vertical",
                          command=self._log_canvas.yview,
                          bg=SURFACE2, troughcolor=BG)
        self._log_canvas.configure(yscrollcommand=sb.set)
        self._log_canvas.grid(row=1, column=0, sticky="nsew")
        sb.grid(row=1, column=1, sticky="ns")

        self._log_inner = tk.Frame(self._log_canvas, bg=BG)
        self._log_canvas.create_window((0, 0), window=self._log_inner, anchor="nw")
        self._log_inner.bind("<Configure>", lambda e: self._log_canvas.configure(
            scrollregion=self._log_canvas.bbox("all")
        ))
        self._render_log()

    def _build_settings(self, parent: tk.Frame) -> None:
        parent.grid_columnconfigure(1, weight=1)

        def row(r: int, label: str) -> tk.Entry:
            tk.Label(parent, text=label, font=FONT, bg=BG, fg=TEXT_MUT,
                     anchor="w").grid(row=r, column=0, sticky="w", padx=(24, 12), pady=8)
            e = tk.Entry(parent, font=FONT, bg=SURFACE2, fg=TEXT,
                         insertbackground=TEXT, relief="flat",
                         highlightthickness=1, highlightcolor=ACCENT,
                         highlightbackground=BORDER)
            e.grid(row=r, column=1, sticky="ew", padx=(0, 24), pady=8, ipady=6)
            return e

        self._e_url = row(0, "Backend URL")
        self._e_pat = row(1, "PAT Token")

        # Send-from picker
        tk.Label(parent, text="Send From", font=FONT, bg=BG, fg=TEXT_MUT,
                 anchor="w").grid(row=2, column=0, sticky="w", padx=(24, 12), pady=8)

        self._from_var = tk.StringVar()
        self._from_menu = tk.OptionMenu(parent, self._from_var, "")
        self._from_menu.configure(bg=SURFACE2, fg=TEXT, activebackground=BORDER,
                                   activeforeground=TEXT, relief="flat", font=FONT,
                                   highlightthickness=0)
        self._from_menu["menu"].configure(bg=SURFACE2, fg=TEXT, font=FONT,
                                           activebackground=ACCENT, activeforeground="#000")
        self._from_menu.grid(row=2, column=1, sticky="ew", padx=(0, 24), pady=8)

        btn_row = tk.Frame(parent, bg=BG)
        btn_row.grid(row=3, column=0, columnspan=2, pady=16, padx=24, sticky="w")

        save_btn = tk.Button(btn_row, text="Save & Connect",
                             command=self._on_save)
        _style_btn(save_btn, primary=True)
        save_btn.pack(side="left", padx=(0, 10))

        refresh_btn = tk.Button(btn_row, text="Refresh Accounts",
                                command=self._refresh_accounts)
        _style_btn(refresh_btn)
        refresh_btn.pack(side="left")

        self._conn_lbl = tk.Label(parent, text="", font=FONT_SM, bg=BG, fg=TEXT_MUT)
        self._conn_lbl.grid(row=4, column=0, columnspan=2, padx=24, sticky="w")

        # ── Microsoft Graph login ──────────────────────────────────────────────
        sep = tk.Frame(parent, bg=BORDER, height=1)
        sep.grid(row=5, column=0, columnspan=2, sticky="ew", padx=24, pady=(16, 8))

        tk.Label(parent, text="Microsoft Account (Graph API)",
                 font=FONT_BOLD, bg=BG, fg=TEXT).grid(
            row=6, column=0, columnspan=2, sticky="w", padx=24, pady=(0, 4))
        tk.Label(parent,
                 text="Sign in once to enable sending on any OS without Outlook app.",
                 font=FONT_SM, bg=BG, fg=TEXT_MUT).grid(
            row=7, column=0, columnspan=2, sticky="w", padx=24)

        ms_btn_row = tk.Frame(parent, bg=BG)
        ms_btn_row.grid(row=8, column=0, columnspan=2, padx=24, pady=10, sticky="w")

        self._ms_login_btn = tk.Button(ms_btn_row, text="Sign in with Microsoft",
                                        command=self._on_ms_login)
        _style_btn(self._ms_login_btn, primary=True)
        self._ms_login_btn.pack(side="left", padx=(0, 10))

        ms_logout_btn = tk.Button(ms_btn_row, text="Sign out",
                                   command=self._on_ms_logout)
        _style_btn(ms_logout_btn)
        ms_logout_btn.pack(side="left")

        self._ms_status_lbl = tk.Label(parent, text="", font=FONT_SM, bg=BG, fg=TEXT_MUT)
        self._ms_status_lbl.grid(row=9, column=0, columnspan=2, padx=24, sticky="w")

    # ── Config apply ──────────────────────────────────────────────────────────

    def _apply_config(self) -> None:
        self._e_url.delete(0, "end")
        self._e_url.insert(0, self._cfg.get("backend_url", "https://coherentconnect.ai"))
        self._e_pat.delete(0, "end")
        self._e_pat.insert(0, self._cfg.get("pat", ""))
        saved_from = self._cfg.get("from_smtp", "")
        if saved_from:
            self._from_var.set(saved_from)
        user = self._cfg.get("verified_user") or {}
        if user.get("email"):
            self._conn_lbl.configure(
                text=f"✓ Connected as {user['email']}", fg=GREEN)
        # Check Graph login status
        self._refresh_ms_status()

    def _refresh_ms_status(self) -> None:
        import graph
        token = graph.get_token()
        if token:
            info = graph.get_user_info()
            name = info.get("name") or info.get("email") or "Microsoft account"
            self._ms_status_lbl.configure(
                text=f"✓ Signed in as {name}  (Graph API active — works on all platforms)",
                fg=GREEN)
            self._ms_login_btn.configure(text="Re-authenticate")
        else:
            self._ms_status_lbl.configure(
                text="Not signed in — emails will use Outlook COM (Windows only)",
                fg=TEXT_MUT)
            self._ms_login_btn.configure(text="Sign in with Microsoft")

    def _on_ms_login(self) -> None:
        """Open a popup showing the device code, then complete login in background."""
        import graph, re, webbrowser
        popup = tk.Toplevel(self)
        popup.title("Sign in with Microsoft")
        popup.geometry("500x260")
        popup.configure(bg=BG)
        popup.resizable(False, False)

        tk.Label(popup, text="Starting login…", font=FONT, bg=BG, fg=TEXT_MUT).pack(
            padx=24, pady=(24, 4), anchor="w")

        # URL — clickable
        url_var = tk.StringVar(value="")
        url_lbl = tk.Label(popup, textvariable=url_var, font=FONT, bg=BG,
                           fg="#4da6ff", cursor="hand2", wraplength=450)
        url_lbl.pack(padx=24, anchor="w")

        # Code row — selectable Entry so user can Ctrl+C
        tk.Label(popup, text="Enter this code:", font=FONT_SM, bg=BG,
                 fg=TEXT_MUT).pack(padx=24, pady=(12, 2), anchor="w")

        code_var = tk.StringVar(value="")
        code_entry = tk.Entry(popup, textvariable=code_var, font=("Consolas", 18, "bold"),
                              bg=SURFACE2, fg=ACCENT, relief="flat",
                              justify="center", state="readonly",
                              readonlybackground=SURFACE2)
        code_entry.pack(padx=24, pady=(0, 4), fill="x")

        copy_btn = tk.Button(popup, text="Copy code",
                             command=lambda: (popup.clipboard_clear(),
                                             popup.clipboard_append(code_var.get())))
        _style_btn(copy_btn)
        copy_btn.pack(padx=24, anchor="w")

        tk.Label(popup, text="Waiting for sign-in…", font=FONT_SM,
                 bg=BG, fg=TEXT_MUT).pack(padx=24, pady=(8, 0), anchor="w")

        def _on_message(msg: str) -> None:
            # Parse URL and code out of the MSAL message
            url_match  = re.search(r'https://\S+', msg)
            code_match = re.search(r'enter the code\s+(\S+)', msg, re.IGNORECASE)
            url  = url_match.group(0).rstrip('.') if url_match else ""
            code = code_match.group(1) if code_match else ""

            def _update():
                if url:
                    url_var.set(url)
                    url_lbl.configure(text=url)
                    url_lbl.bind("<Button-1>", lambda e: webbrowser.open(url))
                if code:
                    code_var.set(code)
                    # Auto-select the code for easy copying
                    code_entry.configure(state="normal")
                    code_entry.select_range(0, "end")
                    code_entry.configure(state="readonly")
                    # Auto-copy to clipboard
                    popup.clipboard_clear()
                    popup.clipboard_append(code)
            self.after(0, _update)

        def _work() -> None:
            ok, err = graph.login_device_code(_on_message)
            def _done():
                popup.destroy()
                if ok:
                    self._refresh_ms_status()
                    self._set_status("Signed in to Microsoft account — Graph API active", GREEN)
                else:
                    messagebox.showerror("Sign in failed", err[:300], parent=self)
            self.after(0, _done)

        threading.Thread(target=_work, daemon=True).start()

    def _on_ms_logout(self) -> None:
        import graph
        graph.logout()
        self._refresh_ms_status()
        self._set_status("Signed out of Microsoft account", TEXT_MUT)

    def _refresh_accounts(self) -> None:
        def _work():
            accounts = outlook.list_accounts()
            self.after(0, lambda: self._set_accounts(accounts))
        threading.Thread(target=_work, daemon=True).start()

    def _set_accounts(self, accounts: list[str]) -> None:
        menu = self._from_menu["menu"]
        menu.delete(0, "end")
        if not accounts:
            menu.add_command(label="(no Outlook accounts found)",
                             command=lambda: self._from_var.set(""))
            return
        current = self._from_var.get()
        for addr in accounts:
            menu.add_command(label=addr, command=lambda a=addr: self._from_var.set(a))
        if current in accounts:
            self._from_var.set(current)
        elif accounts:
            self._from_var.set(accounts[0])

    # ── Settings save ─────────────────────────────────────────────────────────

    def _on_save(self) -> None:
        url = self._e_url.get().strip().rstrip("/")
        pat = self._e_pat.get().strip()
        if not url or not pat:
            messagebox.showwarning("Missing", "Backend URL and PAT are required.")
            return
        self._conn_lbl.configure(text="Verifying…", fg=TEXT_MUT)
        self.update_idletasks()

        def _work():
            try:
                user = api.verify_pat(url, pat)
                cfg = {
                    "backend_url":   url,
                    "pat":           pat,
                    "from_smtp":     self._from_var.get(),
                    "verified_user": user,
                }
                config.save_config(cfg)
                self._cfg = cfg
                self.after(0, lambda: self._conn_lbl.configure(
                    text=f"✓ Connected as {user.get('email', '?')}", fg=GREEN))
                self.after(0, lambda: self._set_status("Connected", GREEN))
            except Exception as e:
                self.after(0, lambda: self._conn_lbl.configure(
                    text=f"✗ {str(e)[:120]}", fg=RED))

        threading.Thread(target=_work, daemon=True).start()

    # ── Scheduler tick ────────────────────────────────────────────────────────

    def _schedule_tick(self) -> None:
        from_smtp = self._from_var.get() or self._cfg.get("from_smtp", "")
        scheduler.tick(from_smtp=from_smtp, on_result=self._on_send_result)
        self._tick_id = self.after(5_000, self._schedule_tick)
        # Refresh counts every tick
        threading.Thread(target=self._refresh_counts, daemon=True).start()

    def _refresh_counts(self) -> None:
        counts = scheduler.get_counts()
        self.after(0, lambda: self._update_counts(counts))

    def _update_counts(self, counts: dict) -> None:
        self._lbl_pending.configure(text=str(counts.get("pending", 0)))
        self._lbl_sent.configure(text=str(counts.get("sent", 0)))
        failed = counts.get("failed", 0)
        self._lbl_failed.configure(text=str(failed), fg=RED if failed else TEXT)
        if failed:
            self._retry_btn.pack(side="right", padx=20)
        else:
            self._retry_btn.pack_forget()

    def _on_send_result(self, item: dict, ok: bool, err: str) -> None:
        self._sent_log.insert(0, {
            "item_id": item.get("id", ""),
            "email":   item.get("contact_email", ""),
            "company": item.get("company_name", ""),
            "subject": item.get("subject", ""),
            "ok":      ok,
            "err":     err,
        })
        self._sent_log = self._sent_log[:100]
        status = f"✓ Sent to {item.get('contact_email', '')}" if ok else f"✗ Failed: {err[:80]}"
        color  = GREEN if ok else RED
        self._set_status(status, color)
        self._render_log()

    def _on_retry_all(self) -> None:
        self._set_status("Retrying failed emails…", ACCENT)
        def _work():
            n = api.retry_failed()
            def _done():
                if n:
                    self._set_status(f"↺ {n} failed email(s) re-queued", GREEN)
                else:
                    self._set_status("No failed emails to retry", TEXT_MUT)
                threading.Thread(target=self._refresh_counts, daemon=True).start()
            self.after(0, _done)
        threading.Thread(target=_work, daemon=True).start()

    # ── Log render ────────────────────────────────────────────────────────────

    def _render_log(self) -> None:
        for w in self._log_inner.winfo_children():
            w.destroy()
        if not self._sent_log:
            tk.Label(self._log_inner, text="No emails sent this session.",
                     font=FONT_SM, bg=BG, fg=TEXT_MUT).pack(anchor="w", pady=8)
            return
        for entry in self._sent_log:
            row = tk.Frame(self._log_inner, bg=SURFACE, pady=8, padx=12)
            row.pack(fill="x", pady=2)
            row.grid_columnconfigure(1, weight=1)

            # Status dot
            dot_color = GREEN if entry["ok"] else RED
            tk.Label(row, text="●", font=FONT_SM, bg=SURFACE,
                     fg=dot_color).grid(row=0, column=0, rowspan=2,
                                         padx=(0, 10), sticky="n", pady=2)
            # Company + email
            tk.Label(row, text=f"{entry['company']}  ·  {entry['email']}",
                     font=FONT_BOLD, bg=SURFACE, fg=TEXT,
                     anchor="w").grid(row=0, column=1, sticky="ew")
            # Subject or error
            sub = entry["subject"][:80] if entry["ok"] else f"Error: {entry['err'][:80]}"
            tk.Label(row, text=sub, font=FONT_SM, bg=SURFACE,
                     fg=TEXT_MUT, anchor="w").grid(row=1, column=1, sticky="ew")
            # Retry button — only on failed rows
            if not entry["ok"]:
                retry_btn = tk.Button(row, text="↺ Retry",
                                      command=self._on_retry_all)
                _style_btn(retry_btn)
                retry_btn.configure(fg=RED, font=FONT_SM, padx=8, pady=3)
                retry_btn.grid(row=0, column=2, rowspan=2, padx=(10, 0), sticky="e")

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _set_status(self, text: str, color: str = TEXT_MUT) -> None:
        self._status_lbl.configure(text=f"●  {text}", fg=color)


def main() -> None:
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()
