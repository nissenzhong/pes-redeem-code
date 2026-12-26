# -*- coding: utf-8 -*-
"""实况足球官方公众号兑换码批量提交器 —— 图形界面。

每条码由 UI Automation 控件文本读取结果；状态颜色来自界面自身的队列与日志。
"""
from __future__ import annotations

import csv
import json
from pathlib import Path
import queue
import re
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox, scrolledtext, ttk
import traceback

import pes_redeem as core


APP_TITLE = "实况足球 · 礼包码批量兑换"
BG = "#f4f6f8"
CARD = "#ffffff"
TEXT = "#1f2933"
MUTED = "#64748b"
ACCENT = "#2563eb"
GOOD = "#166534"
BAD = "#991b1b"
WARN = "#92400e"
LINE = "#d8dee9"
STATUS_LABEL = {
    "pending": "发送／等待中", "success": "兑换成功", "rejected": "未通过",
    "unknown": "结果未知", "busy": "公众号繁忙", "queued": "待发送",
    "unconfirmed": "已发送 · 未确认",
    "skipped": "本批次已处理", "cancelled": "已停止", "input_error": "输入未通过", "stopped": "未发送",
}


def regex_non_ascii(text: str) -> bool:
    return bool(re.search(r"[^\x00-\x7f]", text))


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title(APP_TITLE)
        self.root.geometry("1100x880")
        self.root.minsize(960, 780)
        self.root.configure(bg=BG)
        self.root.report_callback_exception = self._on_tk_error
        self.ui_queue: queue.Queue = queue.Queue()
        self.events_queue: queue.Queue = queue.Queue()
        self.progress = core.load_progress()
        self.runner: threading.Thread | None = None
        self.worker_messages: list[str] = []
        self.session_started = False
        self.cancel_event = threading.Event()
        self.pause_event = threading.Event()
        self.codes: list[str] = []
        self.rows: dict[str, ttk.Treeview] = {}
        self.internal_lock = threading.Lock()
        # One most-recent forwarded post is the normal input: keep it in a tiny
        # local file so a new batch (and restarting the app) is effortless.
        self.last_input_file = core.HERE / "last-input.txt"
        self.last_account_file = core.HERE / "last-account.txt"

        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("TLabel", background=BG, foreground=TEXT, font=("Microsoft YaHei UI", 10))
        style.configure("TButton", font=("Microsoft YaHei UI", 10), padding=(10, 5))
        style.configure("TEntry", fieldbackground="white")
        style.configure("Treeview", rowheight=30, font=("Microsoft YaHei UI", 10), background="white", fieldbackground="white")
        style.configure("Treeview.Heading", font=("Microsoft YaHei UI", 10, "bold"))
        style.configure("Status.TNotebook", tabmargins=[2, 5, 2, 0])
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self._build()
        self._load_accounts()
        self.root.after(80, self._poll)
        self.root.after(250, self._load_log)

    def _on_tk_error(self, exc, val, tb):
        traceback.print_exception(exc, val, tb)

    def _build(self):
        # Header
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=1)
        head = tk.Frame(self.root, bg="#102a43")
        head.grid(row=0, column=0, sticky="ew")
        tk.Label(head, text="实况足球  ·  礼包码批量兑换", bg="#102a43", fg="white",
                 font=("Microsoft YaHei UI", 18, "bold"), pady=0).pack(anchor="w", padx=26, pady=(20, 3))
        tk.Label(head, text="电脑版微信  →  《实况足球》官方公众号  →  逐条发送并记录结果",
                 bg="#102a43", fg="#c9d9e8", font=("Microsoft YaHei UI", 10)).pack(anchor="w", padx=28)

        wrap = tk.Frame(self.root, bg=BG)
        wrap.grid(row=1, column=0, sticky="nsew", padx=22, pady=10)
        wrap.columnconfigure(0, weight=1)
        wrap.rowconfigure(4, weight=1)

        # Account row
        card = tk.Frame(wrap, bg=CARD, highlightbackground=LINE, highlightthickness=1)
        card.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        tk.Label(card, text="兑换账号（本机进度分组）", bg=CARD, fg=TEXT, font=("Microsoft YaHei UI", 10, "bold")).grid(row=0, column=0, padx=(14, 8), pady=10, sticky="w")
        self.account_var = tk.StringVar(value="默认账号")
        self.account_combo = ttk.Combobox(card, textvariable=self.account_var, width=24, font=("Microsoft YaHei UI", 10))
        self.account_combo.grid(row=0, column=1, padx=(0, 8), pady=10, sticky="w")
        self.account_combo.bind("<<ComboboxSelected>>", lambda e: self._refresh_after_account_change())
        tk.Label(card, text="每个微信号单独记进度；已成功／已用的码不会重发", bg=CARD, fg=MUTED, font=("Microsoft YaHei UI", 9)).grid(row=0, column=2, padx=(0, 8), sticky="w")
        tk.Label(card, text="发送间隔", bg=CARD, fg=TEXT, font=("Microsoft YaHei UI", 9)).grid(row=0, column=3, padx=(22, 3))
        self.delay_var = tk.StringVar(value="1.5")
        ttk.Spinbox(card, from_=0, to=30, increment=0.5, width=5, textvariable=self.delay_var).grid(row=0, column=4, padx=(0, 14))

        # Code input
        card2 = tk.Frame(wrap, bg=CARD, highlightbackground=LINE, highlightthickness=1)
        card2.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        top = tk.Frame(card2, bg=CARD)
        top.pack(fill="x", padx=14, pady=(10, 4))
        tk.Label(top, text="粘贴整段分享内容（标题、说明、署名都直接带上）", bg=CARD, fg=TEXT, font=("Microsoft YaHei UI", 10, "bold")).pack(side="left")
        self.summary_var = tk.StringVar(value="0 条待兑换")
        tk.Label(top, textvariable=self.summary_var, bg=CARD, fg=MUTED, font=("Microsoft YaHei UI", 9)).pack(side="right")
        self.code_text = tk.Text(card2, height=6, wrap="word", font=("Consolas", 11), bg="#fbfdff", fg=TEXT,
                                 relief="flat", highlightthickness=1, highlightbackground=LINE,
                                 highlightcolor=ACCENT, undo=True, padx=10, pady=8)
        self.code_text.pack(fill="x", padx=14, pady=(0, 6))
        self.code_text.bind("<<Modified>>", self._on_modified)
        self.code_text.bind("<Control-Return>", lambda e: (self.start_batch(), "break")[1])
        row = tk.Frame(card2, bg=CARD)
        row.pack(fill="x", padx=14, pady=(0, 10))
        tk.Label(row, text="整段转发也能识别：标题、说明、作者署名自动忽略；重复码只留一条。",
                 bg=CARD, fg=MUTED, font=("Microsoft YaHei UI", 9)).pack(side="left")
        self.import_buttons = []
        for label, cmd in (("导入 TXT 文件", self._import_file), ("读取剪贴板原文", self._paste_clipboard), ("清空输入", self._clear_codes)):
            b = ttk.Button(row, text=label, command=cmd)
            b.pack(side="right", padx=(8, 0))
            self.import_buttons.append(b)

        notice = tk.Frame(wrap, bg="#fff8e6", highlightbackground="#f1dfb5", highlightthickness=1)
        notice.grid(row=3, column=0, sticky="ew")
        tk.Label(notice, text="直接使用你已经打开并登录的微信，不会另开微信或弹出登录。程序自动从「通讯录」找《实况足球》公众号并点「私信」；每条码前只发一次「兑换码」→ 等提示 → 发码并读结果。\n"
                 "每批开始前请保持桌面解锁；脚本不处理绑定角色／手机验证，奖励需到游戏内礼物盒手动领取。",
                 bg="#fff8e6", fg="#6b4e16", justify="left", font=("Microsoft YaHei UI", 9), padx=10, pady=6).pack(anchor="w")

        # Controls at row 2, notice at row 3, results at row 4.
        wrap.rowconfigure(2, weight=0)
        wrap.rowconfigure(3, weight=0)
        actionbar = tk.Frame(wrap, bg=BG)
        actionbar.grid(row=2, column=0, sticky="ew", pady=(0, 6))
        self._rebuild_bottom(actionbar)
        self.notebook = ttk.Notebook(wrap)
        self.notebook.grid(row=4, column=0, sticky="nsew", pady=(8, 0))
        tab1 = tk.Frame(self.notebook, bg=CARD)
        tab2 = tk.Frame(self.notebook, bg=CARD)
        self.notebook.add(tab1, text="  兑换进度  ")
        self.notebook.add(tab2, text="  历史记录  ")
        cols = ("number", "code", "status", "reply", "time")
        self.tree = ttk.Treeview(tab1, columns=cols, show="headings", selectmode="browse")
        for col, title, width, anchor in (
            ("number", "序号", 52, "center"), ("code", "兑换码", 180, "w"),
            ("status", "状态", 120, "w"), ("reply", "公众号回复", 390, "w"), ("time", "时间", 150, "center"),
        ):
            self.tree.heading(col, text=title)
            self.tree.column(col, width=width, minwidth=44, anchor=anchor, stretch=(col == "reply"))
        self.tree.tag_configure("success", foreground=GOOD)
        self.tree.tag_configure("rejected", foreground=BAD)
        self.tree.tag_configure("unknown", foreground=WARN)
        self.tree.tag_configure("busy", foreground=WARN)
        self.tree.tag_configure("unconfirmed", foreground=WARN)
        self.tree.tag_configure("pending", foreground=ACCENT)
        self.tree.tag_configure("stopped", foreground=MUTED)
        self.tree.tag_configure("cancelled", foreground=MUTED)
        self.tree.tag_configure("skipped", foreground=MUTED)
        vsb = ttk.Scrollbar(tab1, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        self.log_text = scrolledtext.ScrolledText(tab2, wrap="word", font=("Consolas", 9), bg="white", fg=TEXT,
                                                  relief="flat", padx=8, pady=8, state="disabled")
        self.log_text.pack(fill="both", expand=True)
        self.log_text.tag_configure("success", foreground=GOOD)
        self.log_text.tag_configure("rejected", foreground=BAD)
        self.log_text.tag_configure("pending", foreground=MUTED)

        # Footer
        foot = tk.Frame(self.root, bg=BG)
        foot.grid(row=2, column=0, sticky="ew", padx=24, pady=(0, 8))
        self.footer_var = tk.StringVar(value="")
        tk.Label(foot, textvariable=self.footer_var, bg=BG, fg=MUTED, font=("Microsoft YaHei UI", 9)).pack(side="left")
        tk.Label(foot, text="仅本机运行  ·  非网易官方接口", bg=BG, fg=MUTED, font=("Microsoft YaHei UI", 9)).pack(side="right")

    def _rebuild_bottom(self, action):
        self.start_btn = tk.Button(action, text="▶ 开始批量兑换", command=self.start_batch, bg=ACCENT, fg="white",
                                   activebackground="#1d4ed8", activeforeground="white", relief="flat",
                                   font=("Microsoft YaHei UI", 11, "bold"), padx=18, pady=7, cursor="hand2")
        self.start_btn.pack(side="left")
        self.pause_btn = tk.Button(action, text="暂停（不自动重发当前码）", command=self._toggle_pause, bg="#e2e8f0", fg=TEXT,
                                   activebackground="#cbd5e1", relief="flat", font=("Microsoft YaHei UI", 10), padx=12, pady=7, state="disabled")
        self.pause_btn.pack(side="left", padx=(8, 0))
        self.stop_btn = tk.Button(action, text="停止", command=self._stop, bg="#fee2e2", fg=BAD,
                                  activebackground="#fecaca", relief="flat", font=("Microsoft YaHei UI", 10), padx=12, pady=7, state="disabled")
        self.stop_btn.pack(side="left", padx=(8, 0))
        self.progress_var = tk.StringVar(value="就绪")
        tk.Label(action, textvariable=self.progress_var, bg=BG, fg=TEXT, font=("Microsoft YaHei UI", 10, "bold")).pack(side="right")
        self.progress_bar = ttk.Progressbar(action, mode="determinate", maximum=100, length=260)
        self.progress_bar.pack(side="right", padx=12)

    # ---------------- queue pump ----------------
    def _poll(self):
        try:
            while True:
                try:
                    kind, payload = self.ui_queue.get_nowait()
                except queue.Empty:
                    break
                self._handle_ui(kind, payload)
        finally:
            self.root.after(80, self._poll)

    def _post(self, kind, payload=None):
        self.ui_queue.put((kind, payload))

    def _handle_ui(self, kind, payload):
        if kind == "row":
            index, code, status, reply = payload
            self._set_row(index, code, status, reply)
        elif kind == "progress":
            done, total, text = payload
            self.progress_bar["value"] = (done / total * 100) if total else 0
            self.progress_var.set(text)
        elif kind == "running":
            running = bool(payload)
            self.start_btn.configure(state="disabled" if running else "normal")
            self.stop_btn.configure(state="normal" if running else "disabled")
            self.pause_btn.configure(state="normal" if running else "disabled")
            self.account_combo.configure(state="disabled" if running else "readonly")
            self.code_text.configure(state="disabled" if running else "normal")
        elif kind == "notice":
            self.notebook.select(1)
            self._load_log()
        elif kind == "log":
            text, tag = payload
            self._append_log_text(text, tag)
        elif kind == "topmost":
            self.root.attributes("-topmost", bool(payload))
        elif kind == "finished":
            self._refresh_after_run()
        elif kind == "input_locked":
            state = "disabled" if payload else "normal"
            for btn in self.import_buttons:
                btn.configure(state=state)

    def _set_row(self, index, code, status, reply, time_text=None):
        # Code is the stable row identity, so progress after pause shows on the same row.
        iid = code
        if time_text is None:
            time_text = time.strftime("%H:%M:%S") if status != "queued" else ""
        values = (f"{index:02d}", code, STATUS_LABEL.get(status, status), reply, time_text)
        # A local-journal hit for this account batch does not resend today.
        if self.tree.exists(iid):
            self.tree.item(iid, values=values, tags=(status,))
            self.tree.see(iid)
        else:
            self.tree.insert("", "end", iid=iid, values=values, tags=(status,))

    def _refresh_rows_from_journal(self):
        self.tree.delete(*self.tree.get_children())
        prior = self.progress.get("accounts", {}).get(self.account_var.get().strip() or "默认账号", {})
        codes = self._parse()
        for i, code in enumerate(codes, 1):
            rec = prior.get(code)
            if rec:
                self._set_row(i, code, rec.get("status", "unknown"), rec.get("reply", ""), rec.get("time", ""))
            else:
                self._set_row(i, code, "queued", "", "")
        self._refresh_summary()
        try:
            self.progress_bar["value"] = 0
            self.progress_var.set("就绪")
        except Exception:
            pass

    def _refresh_after_account_change(self):
        self._refresh_rows_from_journal()

    # ---------------- loading ----------------
    def _load_accounts(self):
        names = ["默认账号"] + sorted(k for k in self.progress.get("accounts", {}) if k != "默认账号")
        preferred = "默认账号"
        try:
            saved = self.last_account_file.read_text(encoding="utf-8").strip()
            if saved:
                preferred = saved
                if saved not in names:
                    names.append(saved)
        except Exception:
            pass
        self.account_combo["values"] = names
        self.account_var.set(preferred)
        # Prefer the last pasted/imported post; fall back to the old codes.txt.
        path = self.last_input_file if self.last_input_file.exists() else core.HERE / "codes.txt"
        try:
            text = core.read_text_file_any(path)
            codes, _ = core.parse_codes([text])
            if codes:
                self.code_text.insert("1.0", "\n".join(codes) + "\n")
        except Exception:
            pass
        self._refresh_rows_from_journal()

    def _parse(self):
        raw = self.code_text.get("1.0", "end-1c")
        codes, _ = core.parse_codes([raw])
        return codes

    def _refresh_summary(self):
        raw = self.code_text.get("1.0", "end-1c")
        codes, invalid = core.parse_codes([raw])
        self.codes = codes
        prior = self.progress.get("accounts", {}).get(self.account_var.get().strip() or "默认账号", {})
        fresh = [c for c in codes if c not in prior]
        text = f"{len(codes)} 个兑换码 · {len(fresh)} 个待发送"
        # Prose/title/attribution is expected in a forwarded post; report it as a
        # reassuring note, not as if the user made a mistake.
        if invalid:
            text += f" · 已忽略 {len(invalid)} 段标题／说明文字"
        self.summary_var.set(text)

    def _on_modified(self, _event=None):
        self.code_text.edit_modified(False)
        if self.runner is None or not self.runner.is_alive():
            self._refresh_rows_from_journal()

    def _clear_codes(self):
        if self.runner and self.runner.is_alive():
            return
        if self.code_text.get("1.0", "end-1c").strip() and not messagebox.askyesno("清空输入", "清空输入框里的全部兑换码？不会清除已记录的结果。"):
            return
        self.code_text.delete("1.0", "end")
        self._refresh_rows_from_journal()

    def _paste_clipboard(self):
        if self.runner and self.runner.is_alive():
            return
        try:
            text = self.root.clipboard_get()
        except tk.TclError:
            messagebox.showinfo("剪贴板为空", "剪贴板里没有文字。可以先把兑换码复制出来，或直接在输入框里粘贴。")
            return
        codes, invalid = core.parse_codes([text])
        if not codes:
            messagebox.showwarning("没识别到兑换码", "剪贴板里没有识别出 8–20 位的大写兑换码（纯大写字母或含数字都可以）。")
            return
        # A copied post is a complete new batch: replace the old text rather than
        # merging yesterday's codes into today's post.
        previous = self._parse()
        merged = list(dict.fromkeys(codes))
        self.code_text.delete("1.0", "end")
        self.code_text.insert("1.0", "\n".join(merged))
        self._remember_input(merged)
        prior = self.progress.get("accounts", {}).get(self.account_var.get().strip() or "默认账号", {})
        new_count = sum(1 for c in merged if c not in prior)
        self._refresh_rows_from_journal()
        replaced = "已替换上一次输入。" if previous and set(previous) != set(merged) else ""
        skip_note = f"本账号里已有 {len(merged) - new_count} 条处理过，自动跳过。" if new_count < len(merged) else ""
        self.footer_var.set(
            f"已识别 {len(codes)} 个兑换码，说明文字已忽略，{new_count} 条待发送。" + skip_note + replaced
        )

    def _import_file(self):
        if self.runner and self.runner.is_alive():
            return
        from tkinter import filedialog
        name = filedialog.askopenfilename(title="选择兑换码文本文件", filetypes=[("文本文件", "*.txt;*.csv;*.log"), ("所有文件", "*.*")], initialdir=str(core.HERE))
        if not name:
            return
        try:
            text = core.read_text_file_any(Path(name))
            codes, invalid = core.parse_codes([text])
            if not codes:
                messagebox.showwarning("没读到兑换码", "这个文件里没有识别出 8–20 位的大写兑换码（纯大写字母或含数字都可以）。")
                return
            merged = list(dict.fromkeys(codes))
            self.code_text.delete("1.0", "end")
            self.code_text.insert("1.0", "\n".join(merged))
            self._remember_input(merged)
            self._refresh_rows_from_journal()
            self.footer_var.set(
                f"已识别 {len(codes)} 个兑换码，{len(invalid)} 段标题／说明文字自动忽略。"
                + ("其中已有本地记录的码会自动跳过，不会重发。" if any(c in self.progress.get("accounts", {}).get(self.account_var.get().strip() or "默认账号", {}) for c in codes) else "")
            )
        except Exception as exc:
            messagebox.showerror("导入失败", str(exc))

    def _remember_input(self, codes):
        """Save only the extracted codes (never unrelated clipboard text)."""
        try:
            self.last_input_file.write_text("\n".join(codes) + "\n", encoding="utf-8")
        except Exception:
            pass

    # ---------------- worker ----------------
    def start_batch(self):
        if self.runner and self.runner.is_alive():
            return
        codes = self._parse()
        if not codes:
            messagebox.showwarning("还没有兑换码", "请先在上面的输入框里粘贴兑换码（一行一个），或点「导入 TXT 文件」选择你写好的文件。")
            return
        account = self.account_var.get().strip() or "默认账号"
        prior = self.progress.get("accounts", {}).get(account, {})
        todo = [c for c in codes if c not in prior]
        if not todo:
            if not messagebox.askyesno("本批次已处理", "这个账号批次里，这些兑换码全都已有本地记录，不会再发送。\n\n要重新发送它们吗？（可能重复兑换；仅在你确实换了绑定角色或要重试时才这样做）"):
                return
            try:
                (core.LOGS / f"progress-backup-{time.strftime('%Y%m%d-%H%M%S')}.json").parent.mkdir(parents=True, exist_ok=True)
                (core.LOGS / f"progress-backup-{time.strftime('%Y%m%d-%H%M%S')}.json").write_text(
                    __import__("json").dumps(self.progress, ensure_ascii=False, indent=2), encoding="utf-8")
            except Exception:
                pass
            self.progress["accounts"][account] = {}
            core.save_progress(self.progress)
            todo = list(codes)
        try:
            delay = float(self.delay_var.get())
            if delay < 0 or delay > 120:
                raise ValueError
        except ValueError:
            messagebox.showwarning("间隔无效", "发送间隔请填 0 到 120 秒之间的数字。")
            return
        reply_timeout = 35.0
        self.cancel_event = threading.Event()
        self.pause_event = threading.Event()
        self._refresh_rows_from_journal()
        self.progress_bar["value"] = 0
        self.progress_var.set("启动中…")
        self.footer_var.set(f"账号批次：{account}   ·   共 {len(todo)} 条待发送")
        self._post("input_locked", True)
        self._post("running", True)
        self.session_started = True
        self.runner = threading.Thread(target=self._worker, args=(list(todo), account, delay, reply_timeout), daemon=False)
        self.runner.start()

    def _toggle_pause(self):
        if self.pause_event.is_set():
            self.pause_event.clear()
            self.pause_btn.configure(text="暂停（不自动重发当前码）")
            self.progress_var.set("继续运行中…")
        else:
            self.pause_event.set()
            self.pause_btn.configure(text="继续")
            self.progress_var.set("已暂停（处理完当前回复后停住）")

    def _stop(self):
        self.pause_event.clear()
        self.cancel_event.set()
        if self.pause_btn.cget("text") == "继续":
            self.pause_btn.configure(text="暂停（不自动重发当前码）")
        self.progress_var.set("正在停止…")

    def _worker(self, todo, account, delay, reply_timeout):
        try:
            # Raise the app window just long enough to bring WeChat forward.
            self._post("topmost", True)
            time.sleep(0.25)
            self._post("topmost", False)
            # The worker emits UI messages, never touches Tk widgets directly.
            # UI Automation/COM must be initialized on this worker thread before
            # any WeChat lookup; without this, window discovery fails and (in the
            # previous version) wrongly launched a fresh WeChat login window.
            try:
                core.init_automation_thread()
            except Exception as exc:
                self._worker_log("初始化 Windows 界面自动化失败：%s。未发送任何内容。" % exc, "pending")
                self._post("notice")
                return
            chat = core.open_official_chat(emit=lambda message: self._worker_log(message))
            bubbles = core.wait_for(lambda: core.read_bubbles(chat), 10, 0.35)
            if not bubbles:
                raise core.StopBatch("已进入《实况足球》会话，但没有读到聊天内容。请先在微信里手动打开该会话确认正常，再重试。")
            self._worker_log("已找到《实况足球》公众号会话。每条码前只发送一次触发词「兑换码」。")
            total = len(todo)
            processed = 0
            for index, code in enumerate(todo, 1):
                if self.cancel_event.is_set():
                    break
                if self.pause_event.is_set():
                    self._worker_log("已暂停（当前码未发送）。")
                    while self.pause_event.is_set() and not self.cancel_event.is_set():
                        time.sleep(0.15)
                    if self.cancel_event.is_set():
                        break
                    self._worker_log("继续。")
                try:
                    core.send_trigger_and_wait(chat, emit=lambda message: self._worker_log(message), cancel=self.cancel_event)
                except core.CancelledBeforeSend:
                    self._worker_log("已停止（触发词或兑换码未发送）。", "pending")
                    self._post("notice")
                    break
                except core.StopBatch as exc:
                    self._worker_log("已暂停：" + str(exc), "pending")
                    self._post("notice")
                    break
                self._post("progress", (processed, total, f"正在处理 {index}/{total}"))
                self._emit_row(index, code, "pending", "正在发送…")
                self._worker_log(f"[{index}/{total}] {code}  发送中…")
                try:
                    status, reply, _ = core.redeem_one(
                        chat, code, self.progress, account, reply_timeout,
                        emit=lambda message: self._worker_log(message),
                        cancel=self.cancel_event,
                    )
                except core.CancelledBeforeSend:
                    self._emit_row(index, code, "stopped", "已停止（未发送）")
                    self._worker_log(f"{code}  在发送前停止。", "pending")
                    break
                processed += 1
                self._emit_row(index, code, status, reply)
                tag = status if status in ("success", "rejected") else "pending"
                self._worker_log(f"{STATUS_LABEL.get(status, status)}  {code}  —  {reply}", tag)
                self._post("progress", (processed, total, f"已处理 {processed}/{total}"))
                if status in ("unknown", "unconfirmed", "busy"):
                    self._worker_log("公众号没有给出可确认的结果，已暂停；不会自动重发。请检查微信里的实际提示。", "pending")
                    break
                # Delay between codes, cancellable and pause-aware.
                end = time.monotonic() + delay
                while time.monotonic() < end and not self.cancel_event.is_set():
                    if self.pause_event.is_set():
                        break
                    time.sleep(0.08)
            self._worker_log("本轮结束。奖励到账情况请在游戏内【礼物盒／邮件】手动确认。")
            self._post("progress", (processed, total, f"已处理 {processed}/{total}"))
            self._post("notice")
        except core.StopBatch as exc:
            self._worker_log("已暂停：" + str(exc), "pending")
            self._post("notice")
        except Exception as exc:
            self._worker_log("意外错误：" + str(exc), "pending")
            traceback.print_exc()
            self._post("notice")
        finally:
            try:
                core.close_automation_thread()
            except Exception:
                pass
            self._post("running", False)
            self._post("finished")

    def _emit_row(self, index, code, status, reply):
        self._post("row", (index, code, status, reply))

    def _worker_log(self, text, tag=None):
        try:
            self.worker_messages.append(f"{time.strftime('%H:%M:%S')} {text}")
        except Exception:
            pass
        self.ui_queue.put(("log", (text, tag)))

    def _append_log_text(self, text, tag=None):
        # Called on Tk thread from _handle_ui extension (see _poll_handle).
        if not hasattr(self, "log_text"):
            return
        self.log_text.configure(state="normal")
        self.log_text.insert("end", f"[{time.strftime('%H:%M:%S')}] {text}\n", (tag,) if tag else ())
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _refresh_after_run(self):
        done = self.progress_var.get()
        self._refresh_rows_from_journal()
        self.progress_var.set(done if done.startswith("已处理") else "已结束")
        self.pause_btn.configure(text="暂停（不自动重发当前码）")
        self.pause_event.clear()
        self._load_log()
        counts = {}
        for c in self._parse():
            rec = self.progress.get("accounts", {}).get(self.account_var.get().strip() or "默认账号", {}).get(c)
            if rec:
                counts[rec.get("status", "unknown")] = counts.get(rec.get("status", "unknown"), 0) + 1
        summary = "，".join(f"{STATUS_LABEL.get(k, k)} {v} 条" for k, v in counts.items())
        self.footer_var.set("本轮已完成。" + (summary or "没有处理记录") + "。到账请在游戏邮箱确认。")

    def _load_log(self):
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        try:
            with core.LOGFILE.open("r", encoding="utf-8-sig", newline="") as fh:
                for row in csv.reader(fh):
                    if len(row) != 5 or row[0] == "时间":
                        continue
                    st = STATUS_LABEL.get(row[3], row[3])
                    tag = row[3] if row[3] in ("success", "rejected") else "pending"
                    self.log_text.insert("end", f"{row[0]}  [{row[1]}]  {row[2]}  {st}  —  {row[4]}\n", (tag,))
        except FileNotFoundError:
            self.log_text.insert("end", "还没有兑换记录。\n")
        except Exception as exc:
            self.log_text.insert("end", f"读取日志失败：{exc}\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _on_close(self):
        if self.runner and self.runner.is_alive():
            if not messagebox.askyesno("仍在运行", "批量兑换还在运行。关闭会中断并留下未完成的码，确定关闭吗？"):
                return
            self.cancel_event.set()
            self.pause_event.clear()
        try:
            current = self._parse()
            if current:
                self._remember_input(current)
            account = self.account_var.get().strip()
            if account:
                self.last_account_file.write_text(account, encoding="utf-8")
        except Exception:
            pass
        self.root.destroy()


def main():
    # On high-DPI displays Windows scales Tk twice if DPI awareness is not set.
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    root = tk.Tk()
    app = App(root)

    if len(sys.argv) > 1 and sys.argv[1] == "--smoke":
        # Render once and exit cleanly; used only to check the Tk layout can start.
        root.after(500, root.destroy)
    elif len(sys.argv) > 1 and sys.argv[1] == "--selftest":
        # 仅供打包验收：使用 exe 同级目录里的 last-input.txt / last-account.txt，
        # 自动点“开始批量兑换”，把本轮真实 UI 自动化结果写入自测报告并退出。
        report_path = core.HERE / "_selftest-result.json"
        started = time.monotonic()

        def finish(error=""):
            try:
                account = app.account_var.get().strip() or "默认账号"
                recs = core.load_progress().get("accounts", {}).get(account, {})
                codes = app._parse()
                conclusive = ("success", "rejected")
                ok = (bool(recs) and all(c in recs for c in codes)
                      and all(recs[c].get("status") in conclusive and recs[c].get("reply") for c in codes))
                payload = {
                    "ok": bool(ok), "error": error, "title_root": root.title(),
                    "frozen": bool(getattr(sys, "frozen", False)),
                    "here": str(core.HERE), "account": account,
                    "codes": codes, "records": recs,
                    "log_exists": core.LOGFILE.exists(),
                    "state": app.progress_var.get(),
                    "footer": app.footer_var.get(),
                    "log_text": app.log_text.get("1.0", "end").strip()[-4000:],
                    "worker_messages": list(app.worker_messages),
                    "tree_rows": [app.tree.item(i, "values") for i in app.tree.get_children()],
                    "seconds": round(time.monotonic() - started, 2),
                }
                report_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            except Exception:
                traceback.print_exc()
            if app.runner is not None and app.runner.is_alive():
                app.cancel_event.set()
                app.pause_event.clear()
                root.after(1800, root.destroy)
                return
            try:
                app._on_close()
            except Exception:
                root.destroy()

        def watch(done_at=None):
            try:
                if app.runner is not None and not app.runner.is_alive():
                    if done_at is None:
                        root.after(1200, watch, time.monotonic())
                        return
                    if time.monotonic() - done_at >= 1.2:
                        finish()
                    else:
                        root.after(150, watch, done_at)
                    return
                if app.runner is None and time.monotonic() - started > 2:
                    finish("batch did not start")
                    return
                if time.monotonic() - started > 75:
                    finish("selftest timeout")
                    return
                root.after(200, watch)
            except Exception as exc:
                finish(str(exc))

        def begin():
            try:
                app.start_batch()
                root.after(300, watch)
            except Exception as exc:
                finish(str(exc))

        root.after(700, begin)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
