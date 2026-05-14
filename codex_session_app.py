#!/usr/bin/env python3
"""
Local desktop manager for Codex Desktop conversation sessions.

This app uses only the Python standard library. It reads Codex JSONL session
files, previews user/assistant transcripts, exports common formats, and moves
records into a local trash folder when asked to delete them.
"""

from __future__ import annotations

import datetime as dt
import json
import shutil
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any

import codex_exporter as exporter


APP_TITLE = "Codex Session Manager"
TRASH_DIR_NAME = "deleted_sessions"


class SessionRecord:
    def __init__(self, path: Path):
        self.path = path
        self.events: list[dict[str, Any]] = []
        self.errors: list[dict[str, Any]] = []
        self.meta: dict[str, Any] = {}
        self.messages: list[dict[str, Any]] = []
        self.loaded = False
        self.load_error = ""

    def load(self) -> None:
        self.events, self.errors = exporter.read_jsonl(self.path)
        self.meta = exporter.extract_meta(self.events, self.path)
        self.messages = exporter.extract_messages(self.events)
        self.loaded = True

    @property
    def session_id(self) -> str:
        return str(self.meta.get("id") or self.path.stem)

    @property
    def timestamp(self) -> str:
        return str(self.meta.get("timestamp") or "")

    @property
    def cwd(self) -> str:
        return str(self.meta.get("cwd") or "")

    @property
    def size_label(self) -> str:
        size = self.path.stat().st_size if self.path.exists() else 0
        if size >= 1024 * 1024:
            return f"{size / 1024 / 1024:.1f} MB"
        if size >= 1024:
            return f"{size / 1024:.1f} KB"
        return f"{size} B"


class ExportOptions:
    def __init__(
        self,
        include_user: bool = True,
        include_assistant: bool = True,
        include_timestamps: bool = True,
        include_phase: bool = True,
        image_mode: str = "file",
        include_raw_events: bool = True,
    ):
        self.include_user = include_user
        self.include_assistant = include_assistant
        self.include_timestamps = include_timestamps
        self.include_phase = include_phase
        self.image_mode = image_mode
        self.include_raw_events = include_raw_events


def now_utc() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def normalized_messages(messages: list[dict[str, Any]], options: ExportOptions) -> list[dict[str, Any]]:
    allowed_roles: set[str] = set()
    if options.include_user:
        allowed_roles.add("user")
    if options.include_assistant:
        allowed_roles.add("assistant")

    normalized: list[dict[str, Any]] = []
    for message in messages:
        role = str(message.get("role") or "")
        if role not in allowed_roles:
            continue
        item = dict(message)
        text = str(item.get("text") or "")
        if options.image_mode in {"file", "placeholder"}:
            text = shorten_image_payloads(text)
        elif options.image_mode == "remove":
            text = remove_image_payloads(text)
        item["text"] = text
        normalized.append(item)
    return normalized


def shorten_image_payloads(text: str) -> str:
    if "data:image/" not in text:
        return text
    return exporter.DATA_IMAGE_RE.sub("[image: embedded data omitted]", text)


def remove_image_payloads(text: str) -> str:
    text = exporter.DATA_IMAGE_RE.sub("", text)
    text = text.replace("[image: ]", "")
    return "\n".join(line for line in text.splitlines() if line.strip() not in {"<image>", "</image>"}).strip()


def build_export(record: SessionRecord, options: ExportOptions) -> dict[str, Any]:
    if not record.loaded:
        record.load()
    data: dict[str, Any] = {
        "schema_version": 1,
        "exported_at": now_utc(),
        "meta": record.meta,
        "messages": normalized_messages(record.messages, options),
        "parse_errors": record.errors,
    }
    if options.include_raw_events:
        data["events"] = record.events
    return data


def render_markdown_with_options(
    data: dict[str, Any],
    options: ExportOptions,
    assets_dir: Path | None = None,
    asset_stem: str | None = None,
) -> str:
    meta = data["meta"]
    messages = data["messages"]
    title = exporter.md_escape_heading(str(meta.get("id", "Codex Session")))
    lines = [
        f"# Codex Conversation {title}",
        "",
        f"- Exported at: `{data['exported_at']}`",
        f"- Session time: `{meta.get('timestamp', '')}`",
        f"- Source file: `{meta.get('source_file', '')}`",
        f"- Working directory: `{meta.get('cwd', '')}`",
        f"- Messages: `{len(messages)}`",
        "",
        "## Transcript",
        "",
    ]
    image_counter = [0]
    for message in messages:
        role = str(message.get("role", "unknown")).title()
        phase = message.get("phase")
        suffix = f" / {phase}" if options.include_phase and phase else ""
        lines.append(f"### {role}{suffix}")
        timestamp = message.get("timestamp") or ""
        if options.include_timestamps and timestamp:
            lines.append(f"`{timestamp}`")
            lines.append("")
        text = str(message.get("text") or "")
        if options.image_mode == "file" and assets_dir is not None and asset_stem is not None:
            raw_message = next(
                (
                    raw
                    for raw in data.get("_raw_messages", [])
                    if raw.get("index") == message.get("index")
                ),
                message,
            )
            text = exporter.materialize_data_images(
                str(raw_message.get("text") or text),
                assets_dir,
                asset_stem,
                image_counter,
            )
        lines.append(text.rstrip())
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_text(data: dict[str, Any], options: ExportOptions) -> str:
    meta = data["meta"]
    lines = [
        f"Codex Conversation {meta.get('id', '')}",
        f"Session time: {meta.get('timestamp', '')}",
        f"Source file: {meta.get('source_file', '')}",
        "",
    ]
    for message in data["messages"]:
        role = str(message.get("role", "unknown")).upper()
        phase = message.get("phase")
        if options.include_phase and phase:
            role = f"{role} / {phase}"
        lines.append(f"[{role}]")
        if options.include_timestamps and message.get("timestamp"):
            lines.append(str(message["timestamp"]))
        lines.append(str(message.get("text") or "").rstrip())
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_name_template(
    template: str,
    meta: dict[str, Any],
    messages: list[dict[str, Any]],
    source: Path,
    index: int,
) -> str:
    timestamp = str(meta.get("timestamp") or "")
    date = timestamp[:10] if len(timestamp) >= 10 else dt.datetime.now().strftime("%Y-%m-%d")
    time_part = "unknown"
    if "T" in timestamp:
        time_part = timestamp.split("T", 1)[1].replace("Z", "")[:8].replace(":", "-")
    session_id = str(meta.get("id") or source.stem)
    cwd = Path(str(meta.get("cwd") or "")).name or "codex"
    title = exporter.title_from_messages(messages)
    values = {
        "date": date,
        "time": time_part,
        "id": session_id,
        "id8": session_id[-8:],
        "title": title,
        "cwd": cwd,
        "index": str(index),
    }
    name = template
    for key, value in values.items():
        name = name.replace("{" + key + "}", str(value))
    return exporter.safe_filename(name)


def unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    counter = 1
    while True:
        candidate = path.with_name(f"{path.stem}-{counter}{path.suffix}")
        if not candidate.exists():
            return candidate
        counter += 1


def write_exports(
    record: SessionRecord,
    out_dir: Path,
    formats: set[str],
    options: ExportOptions,
    name_template: str,
    index: int,
) -> list[Path]:
    data = build_export(record, options)
    data["_raw_messages"] = record.messages
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = render_name_template(name_template, data["meta"], record.messages, record.path, index)
    assets_dir = out_dir / "assets"
    written: list[Path] = []
    if "json" in formats:
        path = unique_path(out_dir / f"{stem}.json")
        json_data = dict(data)
        json_data.pop("_raw_messages", None)
        path.write_text(json.dumps(json_data, ensure_ascii=False, indent=2), encoding="utf-8")
        written.append(path)
    if "md" in formats:
        path = unique_path(out_dir / f"{stem}.md")
        path.write_text(render_markdown_with_options(data, options, assets_dir, stem), encoding="utf-8")
        written.append(path)
    if "txt" in formats:
        path = unique_path(out_dir / f"{stem}.txt")
        path.write_text(render_text(data, options), encoding="utf-8")
        written.append(path)
    return written


class CodexSessionApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("1180x760")
        self.minsize(980, 640)

        self.codex_home = exporter.default_codex_home()
        self.output_dir = Path.cwd() / "exports"
        self.records: dict[str, SessionRecord] = {}
        self.visible_paths: list[str] = []

        self.include_archived = tk.BooleanVar(value=True)
        self.auto_refresh = tk.BooleanVar(value=False)
        self.include_user = tk.BooleanVar(value=True)
        self.include_assistant = tk.BooleanVar(value=True)
        self.include_timestamps = tk.BooleanVar(value=True)
        self.include_phase = tk.BooleanVar(value=True)
        self.include_raw_events = tk.BooleanVar(value=True)
        self.format_json = tk.BooleanVar(value=True)
        self.format_md = tk.BooleanVar(value=True)
        self.format_txt = tk.BooleanVar(value=False)
        self.image_mode = tk.StringVar(value="file")
        self.name_template = tk.StringVar(value="{date}_{time}_{title}_{id8}")
        self.search_text = tk.StringVar()
        self.status_text = tk.StringVar(value="Ready")

        self._build_ui()
        self.refresh_sessions()
        self.after(5000, self._auto_refresh_tick)

    def _build_ui(self) -> None:
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)

        top = ttk.Frame(self, padding=(10, 8))
        top.grid(row=0, column=0, sticky="ew")
        top.columnconfigure(4, weight=1)

        ttk.Label(top, text="Codex Home").grid(row=0, column=0, padx=(0, 6))
        self.codex_home_label = ttk.Label(top, text=str(self.codex_home), width=54)
        self.codex_home_label.grid(row=0, column=1, sticky="w")
        ttk.Button(top, text="选择", command=self.choose_codex_home).grid(row=0, column=2, padx=4)
        ttk.Button(top, text="刷新", command=self.refresh_sessions).grid(row=0, column=3, padx=4)
        ttk.Checkbutton(top, text="包含归档", variable=self.include_archived, command=self.refresh_sessions).grid(
            row=0, column=5, padx=4
        )
        ttk.Checkbutton(top, text="自动刷新", variable=self.auto_refresh).grid(row=0, column=6, padx=4)

        body = ttk.PanedWindow(self, orient=tk.HORIZONTAL)
        body.grid(row=1, column=0, sticky="nsew")

        left = ttk.Frame(body, padding=8)
        left.rowconfigure(2, weight=1)
        left.columnconfigure(0, weight=1)
        body.add(left, weight=1)

        search_row = ttk.Frame(left)
        search_row.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        search_row.columnconfigure(1, weight=1)
        ttk.Label(search_row, text="搜索").grid(row=0, column=0, padx=(0, 6))
        search_entry = ttk.Entry(search_row, textvariable=self.search_text)
        search_entry.grid(row=0, column=1, sticky="ew")
        self.search_text.trace_add("write", lambda *_: self.apply_filter())

        columns = ("time", "messages", "size", "cwd")
        self.tree = ttk.Treeview(left, columns=columns, show="headings", selectmode="extended")
        self.tree.heading("time", text="时间")
        self.tree.heading("messages", text="消息")
        self.tree.heading("size", text="大小")
        self.tree.heading("cwd", text="工作目录")
        self.tree.column("time", width=170, anchor="w")
        self.tree.column("messages", width=60, anchor="center")
        self.tree.column("size", width=80, anchor="e")
        self.tree.column("cwd", width=320, anchor="w")
        self.tree.grid(row=2, column=0, sticky="nsew")
        self.tree.bind("<<TreeviewSelect>>", lambda _event: self.show_selected())

        tree_scroll = ttk.Scrollbar(left, orient=tk.VERTICAL, command=self.tree.yview)
        tree_scroll.grid(row=2, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=tree_scroll.set)

        left_buttons = ttk.Frame(left)
        left_buttons.grid(row=3, column=0, sticky="ew", pady=(8, 0))
        ttk.Button(left_buttons, text="导出选中", command=self.export_selected).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(left_buttons, text="导出全部", command=self.export_all_visible).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(left_buttons, text="移入回收站", command=self.delete_selected).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(left_buttons, text="打开源文件", command=self.open_selected_source).pack(side=tk.LEFT)

        right = ttk.Frame(body, padding=8)
        right.rowconfigure(5, weight=1)
        right.columnconfigure(0, weight=1)
        body.add(right, weight=2)

        output = ttk.LabelFrame(right, text="导出地址", padding=8)
        output.grid(row=0, column=0, sticky="ew")
        output.columnconfigure(0, weight=1)
        self.output_label = ttk.Label(output, text=str(self.output_dir))
        self.output_label.grid(row=0, column=0, sticky="w")
        ttk.Button(output, text="选择目录", command=self.choose_output_dir).grid(row=0, column=1, padx=(8, 0))
        ttk.Button(output, text="打开目录", command=lambda: self.open_path(self.output_dir)).grid(row=0, column=2, padx=(8, 0))

        naming = ttk.LabelFrame(right, text="文件命名", padding=8)
        naming.grid(row=1, column=0, sticky="ew", pady=(8, 0))
        naming.columnconfigure(1, weight=1)
        ttk.Label(naming, text="模板").grid(row=0, column=0, padx=(0, 6))
        ttk.Entry(naming, textvariable=self.name_template).grid(row=0, column=1, sticky="ew")
        ttk.Label(naming, text="可用变量：{date} {time} {title} {cwd} {id8} {index}").grid(
            row=1, column=1, sticky="w", pady=(4, 0)
        )

        formats = ttk.LabelFrame(right, text="格式处理", padding=8)
        formats.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        for index in range(8):
            formats.columnconfigure(index, weight=0)
        ttk.Checkbutton(formats, text="JSON", variable=self.format_json).grid(row=0, column=0, padx=(0, 12))
        ttk.Checkbutton(formats, text="Markdown", variable=self.format_md).grid(row=0, column=1, padx=(0, 12))
        ttk.Checkbutton(formats, text="TXT", variable=self.format_txt).grid(row=0, column=2, padx=(0, 12))
        ttk.Checkbutton(formats, text="用户", variable=self.include_user).grid(row=0, column=3, padx=(0, 12))
        ttk.Checkbutton(formats, text="助手", variable=self.include_assistant).grid(row=0, column=4, padx=(0, 12))
        ttk.Checkbutton(formats, text="时间", variable=self.include_timestamps).grid(row=0, column=5, padx=(0, 12))
        ttk.Checkbutton(formats, text="阶段", variable=self.include_phase).grid(row=0, column=6, padx=(0, 12))
        ttk.Checkbutton(formats, text="完整原始事件", variable=self.include_raw_events).grid(row=0, column=7, padx=(0, 12))

        ttk.Label(formats, text="图片").grid(row=1, column=0, sticky="w", pady=(8, 0))
        ttk.Radiobutton(formats, text="导出文件", variable=self.image_mode, value="file").grid(
            row=1, column=1, sticky="w", pady=(8, 0)
        )
        ttk.Radiobutton(formats, text="占位", variable=self.image_mode, value="placeholder").grid(
            row=1, column=2, sticky="w", pady=(8, 0)
        )
        ttk.Radiobutton(formats, text="移除", variable=self.image_mode, value="remove").grid(
            row=1, column=3, sticky="w", pady=(8, 0)
        )

        meta_frame = ttk.LabelFrame(right, text="记录信息", padding=8)
        meta_frame.grid(row=3, column=0, sticky="ew", pady=(8, 0))
        meta_frame.columnconfigure(1, weight=1)
        self.meta_text = tk.StringVar(value="未选择记录")
        ttk.Label(meta_frame, textvariable=self.meta_text, justify=tk.LEFT).grid(row=0, column=0, columnspan=2, sticky="w")

        preview_label = ttk.Label(right, text="预览")
        preview_label.grid(row=4, column=0, sticky="w", pady=(8, 2))
        preview_frame = ttk.Frame(right)
        preview_frame.grid(row=5, column=0, sticky="nsew")
        preview_frame.rowconfigure(0, weight=1)
        preview_frame.columnconfigure(0, weight=1)
        self.preview = tk.Text(preview_frame, wrap=tk.WORD, undo=False)
        self.preview.grid(row=0, column=0, sticky="nsew")
        preview_scroll = ttk.Scrollbar(preview_frame, orient=tk.VERTICAL, command=self.preview.yview)
        preview_scroll.grid(row=0, column=1, sticky="ns")
        self.preview.configure(yscrollcommand=preview_scroll.set)

        status = ttk.Frame(self, padding=(10, 5))
        status.grid(row=2, column=0, sticky="ew")
        status.columnconfigure(0, weight=1)
        ttk.Label(status, textvariable=self.status_text).grid(row=0, column=0, sticky="w")

    def options(self) -> ExportOptions:
        return ExportOptions(
            include_user=self.include_user.get(),
            include_assistant=self.include_assistant.get(),
            include_timestamps=self.include_timestamps.get(),
            include_phase=self.include_phase.get(),
            image_mode=self.image_mode.get(),
            include_raw_events=self.include_raw_events.get(),
        )

    def selected_formats(self) -> set[str]:
        formats: set[str] = set()
        if self.format_json.get():
            formats.add("json")
        if self.format_md.get():
            formats.add("md")
        if self.format_txt.get():
            formats.add("txt")
        return formats

    def choose_codex_home(self) -> None:
        selected = filedialog.askdirectory(initialdir=str(self.codex_home), title="选择 Codex Home")
        if selected:
            self.codex_home = Path(selected)
            self.codex_home_label.configure(text=str(self.codex_home))
            self.refresh_sessions()

    def choose_output_dir(self) -> None:
        selected = filedialog.askdirectory(initialdir=str(self.output_dir), title="选择导出目录")
        if selected:
            self.output_dir = Path(selected)
            self.output_label.configure(text=str(self.output_dir))

    def refresh_sessions(self) -> None:
        self.status_text.set("正在读取 session...")
        self.update_idletasks()
        paths = exporter.iter_session_files(self.codex_home, self.include_archived.get())
        records: dict[str, SessionRecord] = {}
        for path in paths:
            key = str(path)
            record = self.records.get(key) or SessionRecord(path)
            try:
                record.load()
            except Exception as exc:  # noqa: BLE001 - show parse/load failures in UI.
                record.load_error = str(exc)
            records[key] = record
        self.records = records
        self.apply_filter()
        self.status_text.set(f"已读取 {len(self.records)} 条记录")

    def apply_filter(self) -> None:
        query = self.search_text.get().strip().lower()
        self.tree.delete(*self.tree.get_children())
        self.visible_paths = []
        sorted_records = sorted(
            self.records.values(),
            key=lambda item: item.timestamp or item.path.name,
            reverse=True,
        )
        for record in sorted_records:
            haystack = " ".join(
                [
                    record.timestamp,
                    record.session_id,
                    record.cwd,
                    record.path.name,
                    " ".join(str(msg.get("text") or "")[:500] for msg in record.messages[:8]),
                ]
            ).lower()
            if query and query not in haystack:
                continue
            key = str(record.path)
            self.visible_paths.append(key)
            self.tree.insert(
                "",
                tk.END,
                iid=key,
                values=(
                    record.timestamp,
                    len(record.messages),
                    record.size_label,
                    record.cwd or record.path.parent.name,
                ),
            )
        self.status_text.set(f"显示 {len(self.visible_paths)} / {len(self.records)} 条记录")

    def selected_records(self) -> list[SessionRecord]:
        return [self.records[item] for item in self.tree.selection() if item in self.records]

    def show_selected(self) -> None:
        records = self.selected_records()
        self.preview.delete("1.0", tk.END)
        if not records:
            self.meta_text.set("未选择记录")
            return
        record = records[0]
        self.meta_text.set(
            "\n".join(
                [
                    f"ID: {record.session_id}",
                    f"时间: {record.timestamp}",
                    f"消息: {len(record.messages)}    解析错误: {len(record.errors)}    大小: {record.size_label}",
                    f"源文件: {record.path}",
                    f"工作目录: {record.cwd}",
                ]
            )
        )
        data = build_export(record, self.options())
        text = render_text(data, self.options())
        if len(text) > 120_000:
            text = text[:120_000] + "\n\n[preview truncated]"
        self.preview.insert("1.0", text)

    def export_selected(self) -> None:
        records = self.selected_records()
        if not records:
            messagebox.showinfo(APP_TITLE, "请先选择要导出的记录。")
            return
        self.export_records(records)

    def export_all_visible(self) -> None:
        records = [self.records[key] for key in self.visible_paths if key in self.records]
        if not records:
            messagebox.showinfo(APP_TITLE, "没有可导出的记录。")
            return
        self.export_records(records)

    def export_records(self, records: list[SessionRecord]) -> None:
        formats = self.selected_formats()
        if not formats:
            messagebox.showinfo(APP_TITLE, "请至少选择一种导出格式。")
            return
        options = self.options()
        self.status_text.set("正在导出...")
        self.update_idletasks()
        try:
            count = 0
            template = self.name_template.get().strip() or "{date}_{time}_{title}_{id8}"
            for index, record in enumerate(records, start=1):
                count += len(write_exports(record, self.output_dir, formats, options, template, index))
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror(APP_TITLE, f"导出失败：\n{exc}")
            self.status_text.set("导出失败")
            return
        self.status_text.set(f"已导出 {len(records)} 条记录，生成 {count} 个文件")
        messagebox.showinfo(APP_TITLE, f"导出完成：{count} 个文件\n{self.output_dir}")

    def delete_selected(self) -> None:
        records = self.selected_records()
        if not records:
            messagebox.showinfo(APP_TITLE, "请先选择要删除的记录。")
            return
        if not messagebox.askyesno(APP_TITLE, f"将 {len(records)} 条原始 session 移入本地回收站？"):
            return
        trash_root = self.codex_home / TRASH_DIR_NAME / dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        trash_root.mkdir(parents=True, exist_ok=True)
        moved: list[dict[str, str]] = []
        try:
            for record in records:
                target = trash_root / record.path.name
                counter = 1
                while target.exists():
                    target = trash_root / f"{record.path.stem}-{counter}{record.path.suffix}"
                    counter += 1
                shutil.move(str(record.path), str(target))
                moved.append({"source": str(record.path), "trash": str(target)})
            (trash_root / "restore_info.json").write_text(
                json.dumps({"moved_at": now_utc(), "items": moved}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror(APP_TITLE, f"移动到回收站失败：\n{exc}")
            return
        self.status_text.set(f"已移入回收站：{trash_root}")
        self.refresh_sessions()

    def open_selected_source(self) -> None:
        records = self.selected_records()
        if not records:
            return
        self.open_path(records[0].path)

    def open_path(self, path: Path) -> None:
        try:
            if path.is_file():
                subprocess.Popen(["explorer", "/select,", str(path)])
            else:
                path.mkdir(parents=True, exist_ok=True)
                subprocess.Popen(["explorer", str(path)])
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror(APP_TITLE, f"无法打开路径：\n{exc}")

    def _auto_refresh_tick(self) -> None:
        if self.auto_refresh.get():
            threading.Thread(target=self._refresh_thread, daemon=True).start()
        self.after(5000, self._auto_refresh_tick)

    def _refresh_thread(self) -> None:
        self.after(0, self.refresh_sessions)


def smoke_test() -> int:
    codex_home = exporter.default_codex_home()
    paths = exporter.iter_session_files(codex_home, True)
    if not paths:
        print("No session files found")
        return 0
    record = SessionRecord(paths[0])
    record.load()
    data = build_export(record, ExportOptions())
    print(
        json.dumps(
            {
                "codex_home": str(codex_home),
                "sessions": len(paths),
                "first_messages": len(data["messages"]),
                "first_has_events": "events" in data,
            },
            ensure_ascii=False,
        )
    )
    return 0


def main() -> int:
    if "--smoke" in sys.argv:
        return smoke_test()
    app = CodexSessionApp()
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
