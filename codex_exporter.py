#!/usr/bin/env python3
"""
Export Codex Desktop conversation JSONL files to JSON and Markdown.

The exporter intentionally reads Codex's local session JSONL files directly.
It preserves the complete raw event stream in JSON while also rendering a
human-friendly chat transcript to Markdown.
"""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any


DEFAULT_OUT_DIR = Path.cwd() / "exports"
TEXT_CONTENT_TYPES = {"input_text", "output_text", "text"}
DATA_IMAGE_RE = re.compile(
    r"data:image/(?P<kind>png|jpeg|jpg|gif|webp);base64,(?P<data>[A-Za-z0-9+/=]+)",
    re.IGNORECASE,
)


def default_codex_home() -> Path:
    env_home = os.environ.get("CODEX_HOME")
    if env_home:
        return Path(env_home).expanduser()
    return Path.home() / ".codex"


def iter_session_files(codex_home: Path, include_archived: bool) -> list[Path]:
    roots = [codex_home / "sessions"]
    if include_archived:
        roots.append(codex_home / "archived_sessions")

    files: list[Path] = []
    for root in roots:
        if root.exists():
            files.extend(root.rglob("*.jsonl"))
    return sorted(files, key=lambda item: str(item).lower())


def read_jsonl(path: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    events: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line_number, line in enumerate(handle, start=1):
            text = line.strip()
            if not text:
                continue
            try:
                events.append(json.loads(text))
            except json.JSONDecodeError as exc:
                errors.append(
                    {
                        "line": line_number,
                        "error": str(exc),
                        "preview": text[:240],
                    }
                )
    return events, errors


def text_from_content(content: Any) -> str:
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""

    parts: list[str] = []
    for item in content:
        if not isinstance(item, dict):
            continue
        item_type = item.get("type")
        if item_type in TEXT_CONTENT_TYPES and isinstance(item.get("text"), str):
            parts.append(item["text"])
        elif item_type in {"image", "input_image"}:
            url = item.get("image_url") or item.get("url") or "[image]"
            parts.append(f"[image: {url}]")
    return "\n\n".join(part for part in parts if part)


def extract_messages(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    messages: list[dict[str, Any]] = []
    for index, event in enumerate(events):
        event_type = event.get("type")
        payload = event.get("payload")
        if not isinstance(payload, dict):
            continue

        item: dict[str, Any] | None = None
        if event_type == "response_item" and isinstance(payload, dict):
            item = payload

        if not item or item.get("type") != "message":
            continue

        role = item.get("role") or "unknown"
        if role not in {"user", "assistant"}:
            continue

        text = text_from_content(item.get("content"))
        if not text:
            continue
        if text.lstrip().startswith("<environment_context>"):
            continue

        messages.append(
            {
                "index": index,
                "timestamp": event.get("timestamp"),
                "role": role,
                "phase": item.get("phase"),
                "text": text,
            }
        )
    return messages


def extract_meta(events: list[dict[str, Any]], source: Path) -> dict[str, Any]:
    meta: dict[str, Any] = {
        "source_file": str(source),
        "source_mtime": dt.datetime.fromtimestamp(source.stat().st_mtime).isoformat(),
        "source_size": source.stat().st_size,
    }

    for event in events:
        if event.get("type") != "session_meta":
            continue
        payload = event.get("payload")
        if isinstance(payload, dict):
            for key in (
                "id",
                "timestamp",
                "cwd",
                "originator",
                "cli_version",
                "source",
                "model_provider",
            ):
                if key in payload:
                    meta[key] = payload[key]
        break

    if "id" not in meta:
        digest = hashlib.sha1(str(source).encode("utf-8")).hexdigest()[:12]
        meta["id"] = digest
    if "timestamp" not in meta:
        meta["timestamp"] = dt.datetime.fromtimestamp(source.stat().st_ctime).isoformat()
    return meta


def safe_filename(value: str, max_length: int = 96) -> str:
    value = re.sub(r"[^\w.-]+", "-", value, flags=re.UNICODE).strip("-._")
    if not value:
        value = "codex-session"
    return value[:max_length]


def clean_title_text(text: str, max_length: int = 42) -> str:
    text = remove_data_images(text)
    text = re.sub(r"<image>.*?</image>", " ", text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"[#*_`>\[\]()]|https?://\S+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return "untitled"
    return text[:max_length].strip()


def title_from_messages(messages: list[dict[str, Any]]) -> str:
    for message in messages:
        if message.get("role") == "user":
            title = clean_title_text(str(message.get("text") or ""))
            if title and title != "untitled":
                return title
    return "untitled"


def remove_data_images(text: str) -> str:
    return DATA_IMAGE_RE.sub("[image]", text)


def output_stem(meta: dict[str, Any], source: Path, title: str | None = None) -> str:
    timestamp = str(meta.get("timestamp") or "")
    timestamp_part = timestamp.replace("T", "_").replace("Z", "")
    timestamp_part = re.sub(r"[:.]", "-", timestamp_part)[:19]
    session_id = str(meta.get("id") or source.stem)[-8:]
    title_part = title or "untitled"
    return safe_filename(f"{timestamp_part}_{title_part}_{session_id}")


def materialize_data_images(text: str, assets_dir: Path, stem: str, counter: list[int]) -> str:
    def replace(match: re.Match[str]) -> str:
        kind = match.group("kind").lower()
        ext = "jpg" if kind == "jpeg" else kind
        counter[0] += 1
        assets_dir.mkdir(parents=True, exist_ok=True)
        image_name = safe_filename(f"{stem}-image-{counter[0]:03}") + f".{ext}"
        image_path = assets_dir / image_name
        try:
            image_path.write_bytes(base64.b64decode(match.group("data"), validate=False))
        except Exception:
            return "[image: decode failed]"
        return f"assets/{image_name}"

    text = DATA_IMAGE_RE.sub(replace, text)
    text = re.sub(r"\[image:\s*(assets/[^\]\s]+)\]", r"![image](\1)", text)
    text = re.sub(r"</?image>", "", text, flags=re.IGNORECASE)
    return text


def md_escape_heading(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n").strip()


def fenced(text: str) -> str:
    fence = "```"
    while fence in text:
        fence += "`"
    return f"{fence}\n{text.rstrip()}\n{fence}"


def render_markdown(
    export: dict[str, Any],
    assets_dir: Path | None = None,
    asset_stem: str | None = None,
) -> str:
    meta = export["meta"]
    messages = export["messages"]
    title = md_escape_heading(str(meta.get("id", "Codex Session")))

    lines = [
        f"# Codex Conversation {title}",
        "",
        f"- Exported at: `{export['exported_at']}`",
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
        timestamp = message.get("timestamp") or ""
        suffix = f" / {phase}" if phase else ""
        lines.append(f"### {role}{suffix}")
        if timestamp:
            lines.append(f"`{timestamp}`")
            lines.append("")
        text = str(message.get("text", ""))
        if assets_dir is not None and asset_stem is not None:
            text = materialize_data_images(text, assets_dir, asset_stem, image_counter)
        else:
            text = remove_data_images(text)
        if "\n```" in text or text.strip().startswith("```"):
            lines.append(fenced(text))
        else:
            lines.append(text.rstrip())
        lines.append("")

    if export.get("parse_errors"):
        lines.extend(["## Parse Errors", ""])
        for error in export["parse_errors"]:
            lines.append(f"- line {error['line']}: {error['error']}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def export_one(path: Path, out_dir: Path, include_raw_events: bool) -> tuple[Path, Path]:
    events, parse_errors = read_jsonl(path)
    meta = extract_meta(events, path)
    messages = extract_messages(events)
    exported_at = dt.datetime.now(dt.timezone.utc).isoformat()

    export: dict[str, Any] = {
        "schema_version": 1,
        "exported_at": exported_at,
        "meta": meta,
        "messages": messages,
        "parse_errors": parse_errors,
    }
    if include_raw_events:
        export["events"] = events

    out_dir.mkdir(parents=True, exist_ok=True)
    stem = output_stem(meta, path, title_from_messages(messages))
    json_path = out_dir / f"{stem}.json"
    md_path = out_dir / f"{stem}.md"
    assets_dir = out_dir / "assets"

    json_path.write_text(
        json.dumps(export, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    md_path.write_text(render_markdown(export, assets_dir, stem), encoding="utf-8")
    return json_path, md_path


def source_signature(path: Path) -> tuple[int, float]:
    stat = path.stat()
    return stat.st_size, stat.st_mtime


def export_all(args: argparse.Namespace, seen: dict[str, tuple[int, float]] | None = None) -> int:
    codex_home = Path(args.codex_home).expanduser()
    out_dir = Path(args.out).expanduser()
    files = iter_session_files(codex_home, args.include_archived)

    changed = 0
    for path in files:
        key = str(path)
        signature = source_signature(path)
        if seen is not None and seen.get(key) == signature:
            continue
        export_one(path, out_dir, args.raw_events)
        if seen is not None:
            seen[key] = signature
        changed += 1

    print(f"exported {changed} session(s) to {out_dir}")
    return changed


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Export Codex Desktop conversations to JSON and Markdown."
    )
    parser.add_argument(
        "--codex-home",
        default=str(default_codex_home()),
        help="Codex home directory. Defaults to CODEX_HOME or ~/.codex.",
    )
    parser.add_argument(
        "--out",
        default=str(DEFAULT_OUT_DIR),
        help="Output directory for .json and .md files.",
    )
    parser.add_argument(
        "--include-archived",
        action="store_true",
        default=True,
        help="Include ~/.codex/archived_sessions. Enabled by default.",
    )
    parser.add_argument(
        "--no-archived",
        action="store_false",
        dest="include_archived",
        help="Only export active session files.",
    )
    parser.add_argument(
        "--raw-events",
        action="store_true",
        default=True,
        help="Include complete raw JSONL events in JSON exports. Enabled by default.",
    )
    parser.add_argument(
        "--no-raw-events",
        action="store_false",
        dest="raw_events",
        help="Only write normalized metadata and transcript messages.",
    )
    parser.add_argument(
        "--watch",
        action="store_true",
        help="Keep running and automatically re-export changed sessions.",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=5.0,
        help="Polling interval in seconds for --watch.",
    )
    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    codex_home = Path(args.codex_home).expanduser()
    if not codex_home.exists():
        print(f"Codex home not found: {codex_home}", file=sys.stderr)
        return 2

    if not args.watch:
        export_all(args)
        return 0

    print(f"watching {codex_home} every {args.interval:g}s")
    seen: dict[str, tuple[int, float]] = {}
    try:
        while True:
            export_all(args, seen=seen)
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print("stopped")
        return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
