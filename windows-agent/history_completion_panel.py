"""Tk queue for committed reconciliation rows and local operator drafts."""
import tkinter as tk
from tkinter import ttk

import history_completion as completion


class CompletionQueue:
    def __init__(self, window, state, load_committed):
        self.window = window
        self.state = state
        self.load_committed = load_committed
        self.entries = {}
        self.ack = tk.StringVar(window)
        window.title("待补齐 · 本地对账")
        window.minsize(680, 530)
        body = ttk.Frame(window, padding=12)
        body.pack(fill="both", expand=True)
        toolbar = ttk.Frame(body)
        toolbar.pack(fill="x")
        self.filter = ttk.Combobox(toolbar, values=("全部待补齐", *completion.REASONS.values()),
                                   state="readonly", width=22)
        self.filter.set("全部待补齐")
        self.filter.pack(side="left", padx=(0, 8))
        self.filter.bind("<<ComboboxSelected>>", lambda _: self.render())
        ttk.Button(toolbar, text="刷新已保存账本", command=self.reload).pack(side="left")
        rows = ttk.Frame(body)
        rows.pack(fill="both", expand=True, pady=(8, 8))
        self.table = ttk.Treeview(rows, columns=("source", "key", "reasons"), show="headings",
                                  selectmode="browse", height=8)
        for column, label, width in (("source", "源表 / 行", 220), ("key", "来源编号", 130),
                                     ("reasons", "缺项与核对状态", 340)):
            self.table.heading(column, text=label)
            self.table.column(column, width=width, minwidth=80)
        scroll = ttk.Scrollbar(rows, command=self.table.yview)
        self.table.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.table.pack(fill="both", expand=True)
        self.table.bind("<<TreeviewSelect>>", self.select)
        ttk.Label(body, text="原始备注（留在源账本）").pack(anchor="w")
        self.original = tk.Text(body, height=3, wrap="word", state="disabled")
        self.original.pack(fill="x")
        edits = ttk.Frame(body)
        edits.pack(fill="x", pady=(6, 0))
        self.inputs = {}
        for column, (field, label) in enumerate((("rootCause", "人工草稿 · 根因"), ("treatment", "人工草稿 · 处理办法"))):
            edits.columnconfigure(column, weight=1)
            ttk.Label(edits, text=label).grid(row=0, column=column, sticky="w")
            box = tk.Text(edits, width=24, height=3, wrap="word", state="disabled")
            box.grid(row=1, column=column, sticky="ew", padx=(0, 4))
            box.bind("<KeyRelease>", self.clear_preview)
            self.inputs[field] = box
        actions = ttk.Frame(body)
        actions.pack(fill="x", pady=(8, 0))
        self.save_button = ttk.Button(actions, text="保存草稿", command=self.save, state="disabled")
        self.save_button.pack(side="left", padx=(0, 6))
        self.preview_button = ttk.Button(actions, text="重新对账预览草稿", command=self.preview, state="disabled")
        self.preview_button.pack(side="left")
        self.preview_text = tk.Text(body, height=4, wrap="word", state="disabled")
        self.preview_text.pack(fill="x", pady=(6, 0))
        ttk.Label(body, textvariable=self.ack, wraplength=650).pack(fill="x", pady=(6, 0))
        self.reload()

    def selected(self):
        active = self.table.selection()
        return self.entries.get(active[0]) if active else None

    def write(self, widget, value, *, editable=False):
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", value)
        if not editable:
            widget.configure(state="disabled")

    def clear_preview(self, _event=None):
        self.write(self.preview_text, "")

    def ledger_changed(self):
        self.clear_preview()
        self.ack.set("本地账本已更新。编辑框保留，请刷新后重新预览。")

    def select(self, _event=None):
        entry = self.selected()
        draft = (entry["draft"] or {}) if entry else {}
        self.write(self.original, (entry["remarks"] or "（空）") if entry else "")
        for field, box in self.inputs.items():
            self.write(box, draft.get(field, ""), editable=entry is not None)
        self.save_button.configure(state="normal" if entry else "disabled")
        self.preview_button.configure(state="normal" if draft else "disabled")
        self.clear_preview()

    def reload(self, message=None):
        current = self.selected()
        try:
            committed = self.load_committed()
            self.entries = {entry["digest"]: entry for entry in completion.queue(committed, completion.read_drafts(self.state))}
        except (OSError, ValueError, KeyError, TypeError):
            self.entries = {}
            message = "账本或草稿校验失败；请核对本地文件。"
        self.render(current["digest"] if current else None)
        self.ack.set(message or (f"已保存账本中的待核来源观察：{len(self.entries)}。工单现值尚未核对。"
                                 if self.entries else "确认导入到本地账本后，这里会列出待核来源观察。"))

    def render(self, selected=None):
        self.table.delete(*self.table.get_children())
        selected_filter = self.filter.get()
        for key, entry in self.entries.items():
            reasons = [completion.REASONS[reason] for reason in entry["reasons"]]
            if selected_filter != "全部待补齐" and selected_filter not in reasons:
                continue
            self.table.insert("", "end", iid=key, values=(completion.source_locator(entry), entry["number"] or "无唯一来源编号",
                                                          " / ".join(reasons)))
        if selected and self.table.exists(selected):
            self.table.selection_set(selected)
        self.select()

    def fresh_entry(self, entry):
        committed = self.load_committed()
        drafts = completion.read_drafts(self.state)
        for latest in completion.queue(committed, drafts):
            if latest["digest"] == entry["digest"] and latest["draft"] == entry["draft"]:
                return latest
        raise ValueError("DRAFT_BASE_CHANGED")

    def save(self):
        entry = self.selected()
        if entry is None:
            return
        try:
            current = self.fresh_entry(entry)
            completion.save_draft(self.state, current, self.inputs["rootCause"].get("1.0", "end-1c"),
                                  self.inputs["treatment"].get("1.0", "end-1c"))
        except (OSError, ValueError, KeyError, TypeError):
            self.clear_preview()
            self.ack.set("无法保存。请核对账本和草稿是否变更，且每项不超过 4000 字符。")
            return
        self.reload("人工草稿已保存。可重新对账预览；工单对应和现值仍待核。")

    def preview(self):
        entry = self.selected()
        if entry is None or not entry["draft"]:
            return
        draft = entry["draft"]
        if any(box.get("1.0", "end-1c") != draft[field] for field, box in self.inputs.items()):
            self.clear_preview()
            self.ack.set("草稿有未保存修改，请先保存。")
            return
        try:
            entry = self.fresh_entry(entry)
        except (OSError, ValueError, KeyError, TypeError):
            self.clear_preview()
            self.ack.set("账本或草稿已变更，请刷新后重新预览。")
            return
        reasons = " / ".join(completion.REASONS[reason] for reason in entry["reasons"] if reason != "DRAFT")
        lines = [completion.source_locator(entry), reasons]
        for key, title in (("rootCause", "根因"), ("treatment", "处理办法")):
            origin = "人工草稿" if draft[key] else "来源"
            value = draft[key] or entry["fields"][key]
            lines.append(f"{title}（{origin}）：{value or '仍待补齐'}")
        lines.append("正式写入资格：待核准工单与现值。")
        self.write(self.preview_text, "\n".join(lines))
        self.ack.set("预览依据当前账本与已保存草稿。")
