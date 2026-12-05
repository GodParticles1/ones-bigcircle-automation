"""Tk desktop history view, reusable from the existing ONES workbench."""
import argparse
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, ttk

import history_workbench as ledger
import receive_history_capture as receiver
from history_connection_diagnostic import ConnectionDiagnostic
from history_completion_panel import CompletionQueue

STATUS_CN = {
    "SOURCE_ID_PENDING": "缺原生记录身份，待核",
    "WAIT_ONES_VERIFICATION": "待核 ONES（非已匹配）",
    "CROSS_SOURCE_IDENTITY_CONFLICT": "两来源编号重叠，身份冲突",
    "DUPLICATE_KEY_IDENTITY_CONFLICT": "重复编号或身份冲突",
    "DUPLICATE_OR_CONFLICTING_KEY": "重复或冲突编号",
    "VERSION_UNVERIFIED_CONFLICT": "无可信版本，待核",
    "OBSERVED_CHANGE_WAIT_VERSION": "发现不同观察，待核记录版本",
    "SAME_VERSION_CONFLICT": "同观察时刻异内容，冲突",
    "MISSING_KEY": "无外部工单号",
    "YF_ONLY": "仅原生工单号，待核",
    "AMBIGUOUS_KEY": "外部工单号歧义",
    "AMBIGUOUS_EXTERNAL_CLAIMS": "外部编号声明冲突",
    "OTHER_OR_AMBIGUOUS_HANDLER": "非本人或多人处理",
    "INCOMPLETE_OR_OTHER": "不完整或其他行（保留）",
    "OUTSIDE_OR_UNKNOWN_DATE": "日期越界或未知",
    "CUTOFF_INTRADAY_UNVERIFIED": "截止日时间待核",
    "CHECKPOINT_MARKER": "检查点",
    "EMPTY": "空行",
    "CONTROL": "控制行",
    "INCOMPLETE": "未完成记录",
    "UNCONFIRMED": "未确认记录",
}


class WaitFiles(ValueError):
    def __init__(self, count):
        self.count = count


class HistoryPanel:
    def __init__(self, window, state_dir, *, person="", cutoff="", from_date="",
                 root_id="", table_ids=(), native_run_date=None):
        self.window = window
        self.state_dir = Path(state_dir)
        self.output = self.state_dir / "history-reconciliation.json"
        self.pending = self.incoming = self.source = None
        self.expected = None
        self.kind = None
        # Only the isolated automated fixture supplies an explicit historical day.
        self.native_run_date = native_run_date
        window.title("ONES | 历史底账与增量对账（只读）")
        window.minsize(850, 510)
        body = tk.Frame(window, bg="#101f36", padx=18, pady=16)
        body.pack(fill="both", expand=True)
        tk.Label(body, text="历史底账与增量对账", fg="white", bg="#101f36",
                 font=("Microsoft YaHei UI", 17, "bold")).pack(anchor="w")
        form = ttk.Frame(body, padding=8)
        form.pack(fill="x", pady=(10, 5))
        self.person = tk.StringVar(window, person)
        self.cutoff = tk.StringVar(window, cutoff)
        self.from_date = tk.StringVar(window, from_date)
        self.native_root = tk.StringVar(window, root_id)
        self.native_tables = tk.StringVar(window, ",".join(table_ids))
        ttk.Label(form, text="处理人").grid(row=0, column=0, sticky="w")
        ttk.Entry(form, textvariable=self.person, width=20).grid(row=0, column=1, sticky="ew", padx=5)
        ttk.Label(form, text="开始日期（YYYY-MM-DD；留空使用最早周）").grid(row=0, column=2, sticky="w")
        ttk.Entry(form, textvariable=self.from_date, width=18).grid(row=0, column=3, sticky="ew", padx=5)
        ttk.Label(form, text="截止时刻（带时区；非记录版本）").grid(row=1, column=2, sticky="w")
        ttk.Entry(form, textvariable=self.cutoff, width=30).grid(row=1, column=3, sticky="ew", padx=5)
        ttk.Label(form, text="大圆增量：已授权根表 ID").grid(row=2, column=0, sticky="w")
        ttk.Entry(form, textvariable=self.native_root, width=20).grid(row=2, column=1, sticky="ew", padx=5)
        ttk.Label(form, text="已授权子表 ID（英文逗号分隔）").grid(row=2, column=2, sticky="w")
        ttk.Entry(form, textvariable=self.native_tables).grid(row=2, column=3, sticky="ew", padx=5)
        ttk.Label(form, text="大圆须先在普通‘在电脑工作’指定私有文件夹；仅接收当日完整四件原件。",
                  wraplength=820).grid(row=3, column=0, columnspan=4, sticky="w", pady=(6, 0))
        form.columnconfigure(3, weight=1)
        actions = ttk.Frame(body, padding=5)
        actions.pack(fill="x")
        self.choose_xlsx = ttk.Button(actions, text="选取原版 XLSX 全量底账", command=self.pick_xlsx)
        self.choose_xlsx.pack(side="left", padx=3)
        self.choose_json = ttk.Button(actions, text="选取大圆增量 scan.json", command=self.pick_native)
        self.choose_json.pack(side="left", padx=3)
        self.choose_json.configure(text="选择大圆本地文件夹")
        self.preview_button = ttk.Button(actions, text="预览分类", command=self.preview, state="disabled")
        self.preview_button.pack(side="left", padx=3)
        self.confirm_button = ttk.Button(actions, text="生成本地 JSON", command=self.confirm, state="disabled")
        self.confirm_button.pack(side="left", padx=3)
        self.connection_check_button = ttk.Button(actions, text="Relay 连接与配对",
                                                  command=self.open_connection_diagnostic)
        self.connection_check_button.pack(side="right", padx=3)
        self.completion_button = ttk.Button(actions, text="待补齐", command=self.open_completion)
        self.completion_button.pack(side="right", padx=3)
        self.source_label = tk.StringVar(window, "未选择来源")
        tk.Label(body, textvariable=self.source_label, fg="#d0dfef", bg="#101f36", anchor="w").pack(fill="x")
        self.summary = tk.StringVar(window, "等待导入；真实 ONES 写入关闭。")
        tk.Label(body, textvariable=self.summary, anchor="w", justify="left", wraplength=1000,
                 fg="white", bg="#203856", padx=10, pady=8).pack(fill="x", pady=8)
        self.rows = ttk.Treeview(body, columns=("source", "key", "date", "state", "observations"), show="headings")
        for col, label, width in (("source", "来源",100), ("key", "外部编号/待核",130),
                                  ("date", "原日期",100), ("state", "核对状态",330),
                                  ("observations", "保留观察",85)):
            self.rows.heading(col, text=label)
            self.rows.column(col, width=width, minwidth=60)
        self.rows.pack(fill="both", expand=True)
        self.status = tk.StringVar(window, "仅本地预览。不会调度 Relay、领取或写入工单。")
        tk.Label(body, textvariable=self.status, anchor="w", justify="left", wraplength=1000,
                 fg="#dcecff", bg="#101f36").pack(fill="x", pady=(8, 0))
        self.person.trace_add("write", self.invalidate)
        self.cutoff.trace_add("write", self.invalidate)
        self.from_date.trace_add("write", self.invalidate)
        self.native_root.trace_add("write", self.invalidate)
        self.native_tables.trace_add("write", self.invalidate)
        try:
            self.committed = ledger.load_ledger(self.output)
            if self.committed:
                self.render(self.committed)
                self.status.set("已读取本地历史；查看不会重新导入或提交。")
        except (ValueError, OSError, KeyError, TypeError):
            self.committed = None
            self.status.set("历史账本校验失败；原文件保留，禁止覆盖。")

    def open_connection_diagnostic(self):
        current = getattr(self, "connection_diagnostic", None)
        if current is not None and current.window.winfo_exists():
            current.window.lift()
            current.window.focus_set()
            return
        dialog = tk.Toplevel(self.window)
        if self.window.state() == "withdrawn":
            dialog.withdraw()
        self.connection_diagnostic = ConnectionDiagnostic(dialog, self.state_dir)


    def open_completion(self):
        current = getattr(self, "completion_queue", None)
        if current is not None and current.window.winfo_exists():
            current.window.lift()
            current.window.focus_set()
            return
        dialog = tk.Toplevel(self.window)
        if self.window.state() == "withdrawn":
            dialog.withdraw()
        self.completion_queue = CompletionQueue(dialog, self.state_dir, self.completion_ledger)

    def completion_ledger(self):
        state = receiver.private_path.local_root(self.state_dir)
        if self.output.exists():
            receiver.private_path.read_leaf(state, self.output.name, ledger.MAX_LEDGER)
        return ledger.load_ledger(self.output)

    def invalidate(self, *_):
        self.pending = self.incoming = self.expected = None
        self.confirm_button.configure(state="disabled")

    def select(self, path, kind):
        self.invalidate()
        self.source, self.kind = Path(path), kind
        if kind == "NATIVE" and self.source.name == "scan.json":
            self.source = self.source.parent
        self.source_label.set(("XLSX 全量 · " if kind == "XLSX" else "大圆本机文件夹（人工辅助） · ") + self.source.name)
        self.preview_button.configure(state="normal")
        self.status.set("已选文件，尚未预览或写盘。")

    def pick_xlsx(self):
        path = filedialog.askopenfilename(parent=self.window, filetypes=[("Excel XLSX", "*.xlsx")])
        if path:
            self.select(path, "XLSX")

    def pick_native(self):
        path = filedialog.askdirectory(parent=self.window, mustexist=True)
        if path:
            self.select(path, "NATIVE")

    def native_scope(self):
        tables = tuple(item.strip() for item in self.native_tables.get().split(",") if item.strip())
        return {"person": self.person.get(), "root_id": self.native_root.get().strip(),
                "table_ids": tables, "run_date": self.native_run_date or datetime.now(ledger.xlsx.BEIJING).date()}

    def snapshot(self):
        if self.kind == "XLSX":
            return ledger.workbook_snapshot(self.source, self.person.get(), self.cutoff.get(), self.from_date.get())
        inspected = receiver.inspect_batch(self.source, self.state_dir, **self.native_scope())
        if inspected["status"] == "WAIT_FILES":
            raise WaitFiles(inspected["missingFiles"])
        return inspected["incoming"]

    def render(self, result):
        self.rows.delete(*self.rows.get_children())
        for row in result["rows"]:
            obs = row["latestObservation"] or row["observations"][0]
            labels = {"XLSX_BASELINE": "XLSX 底账", "NATIVE_INCREMENT": "大圆增量"}
            source = " + ".join(sorted({labels.get(o["sourceKind"], o["sourceKind"]) for o in row["observations"]}))
            self.rows.insert("", "end", values=(source, obs["externalKey"] or "无/待核", obs["date"] or "未知",
                                                   STATUS_CN.get(row["status"], row["status"]), len(row["observations"])))
        counts = result["counts"]
        self.summary.set(f"来源快照 {len(result['snapshots'])} · 原始观察 {result['sourceObservations']} · 对账组 {len(result['rows'])} · 已核 ONES 0 / 写入 0\n"
                         + "   ".join(f"{STATUS_CN.get(key,key)}: {value}" for key, value in counts.items()))

    def restore_committed_view(self):
        """A rejected preview/confirmation must never look like committed history."""
        try:
            state = receiver.private_path.local_root(self.state_dir)
            if self.output.exists():
                receiver.private_path.read_leaf(state, self.output.name, ledger.MAX_LEDGER)
            self.committed = ledger.load_ledger(self.output)
        except (ValueError, OSError, KeyError, TypeError):
            self.committed = None
        if self.committed is not None:
            self.render(self.committed)
        else:
            self.rows.delete(*self.rows.get_children())
            self.summary.set("无可核实的已保存账本；已核 ONES 0 / 写入 0。")
        return self.committed is not None

    def preview(self):
        self.invalidate()
        try:
            # Read the previous ledger freshly. A malformed ledger cannot be replaced.
            if self.kind == "NATIVE":
                _, state = receiver.checked_directories(self.source, self.state_dir)
                self.expected = receiver.private_path.read_leaf(state, self.output.name, ledger.MAX_LEDGER) if self.output.exists() else None
            else:
                self.expected = self.output.read_bytes() if self.output.exists() else None
            self.committed = ledger.load_ledger(self.output)
            self.incoming = self.snapshot()
            self.pending, status = ledger.append_snapshot(self.committed, self.incoming)
            self.render(self.pending)
            self.confirm_button.configure(state="normal" if status != "DUPLICATE" else "disabled")
            self.status.set("同源同快照已存在，未重复导入。" if status == "DUPLICATE" else
                            "预览完成；需核身份/版本的记录不会自动合并。确认仅生成本地 JSON。")
        except Exception as error:
            # Do not log original cells, paths or private source metadata.
            self.invalidate()
            self.restore_committed_view()
            if isinstance(error, WaitFiles):
                self.status.set(f"WAIT_FILES：缺 {error.count} 份原件；等待大圆完成，原账本不变。")
            elif isinstance(error, ledger.scheduled.WaitScan):
                self.status.set("WAIT_SCAN：未有完整当日 SCAN_COMPLETE，原账本不变。")
            else:
                # Never show exception payloads or source row content in diagnostics.
                reasons = {"SCOPE_REQUIRED": "请填写已授权根表和全部子表 ID",
                           "SCAN_ROOT_SCOPE_MISMATCH": "原始根表范围不符",
                           "SCAN_DAY_MISMATCH": "批次不是当前北京时间日期（过期或未来）",
                           "TABLE_SCOPE_MISMATCH": "子表范围不符",
                           "CAPTURE_BINDING_INVALID": "四件原始证据或 SHA 不符",
                           "CAPTURE_TIMELINE_INVALID": "readThrough 或采集时序不符",
                           "SAME_SNAPSHOT_CONFLICT": "同一快照有不同原始字节",
                           "SCAN_ID_WINDOW_CONFLICT": "同一扫描 ID 对应不同范围"}
                code = str(error) if isinstance(error, ValueError) else ""
                self.status.set("BLOCKED：" + reasons.get(code, "导入失败或范围/原始证据冲突") + "；原账本不变，未生成新文件。")

    def confirm(self):
        if self.pending is None:
            return
        try:
            if self.snapshot() != self.incoming:
                raise ValueError("SOURCE_CHANGED_REPREVIEW")
            self.state_dir.mkdir(exist_ok=True, parents=True)
            if self.kind == "NATIVE":
                receipt = receiver.receive(self.source, self.state_dir, **self.native_scope(),
                                           expected_snapshot=self.incoming, expected_ledger=self.expected)
                if receipt["status"] != "LOCAL_RECEIVED":
                    raise ValueError("NATIVE_RECEIVE_NOT_SETTLED")
                state, digest = receipt["status"], receipt["ledgerSha256"]
                self.committed = ledger.load_ledger(self.output)
                self.render(self.committed)
            else:
                state, digest = ledger.save_ledger(self.output, self.pending, self.expected)
                self.committed = self.pending
            completion = getattr(self, "completion_queue", None)
            if completion is not None and completion.window.winfo_exists():
                completion.ledger_changed()
            self.status.set(f"{state} · 本地 JSON SHA-256 {digest[:16]} · 写入工单 0")
            self.invalidate()
        except Exception as error:
            self.invalidate()
            restored = self.restore_committed_view()
            if isinstance(error, ValueError) and str(error) == "SCAN_DAY_MISMATCH":
                self.status.set("EXPIRED_BATCH：已跨北京时间日期；增量未入账。" +
                                ("已恢复保存的底账。" if restored else "无可核实的已保存账本。"))
            else:
                self.status.set("生成中止；请重新预览。原账本保留，未提交写入。")


def add_history_button(parent, workbench_window, state_dir):
    """Attach one read-only view to the existing Tk workbench; no writer path."""
    def opened():
        HistoryPanel(tk.Toplevel(workbench_window), state_dir)
    return ttk.Button(parent, text="历史 XLSX + JSON 增量对账", command=opened)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", type=Path, required=True, help="Dedicated private desktop history state, not a Relay inbox")
    args = parser.parse_args()
    win = tk.Tk()
    HistoryPanel(win, args.state_dir)
    win.mainloop()


if __name__ == "__main__":
    main()
