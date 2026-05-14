# Codex Session Manager

Codex Session Manager is a local Windows desktop tool for reading, managing, and exporting Codex Desktop conversation sessions.

It reads Codex's local JSONL session files directly, renders readable transcripts, and exports conversations as JSON, Markdown, and TXT.

Author: Xavier

## Features

- Local desktop window, no server required
- Automatically reads Codex session files from `%USERPROFILE%\.codex\sessions`
- Includes archived sessions from `%USERPROFILE%\.codex\archived_sessions`
- Search and preview conversations
- Export selected or all visible sessions
- Export formats: JSON, Markdown, TXT
- Custom file naming templates
- Markdown image extraction to an `assets` folder
- Optional raw event preservation in JSON
- Move source session files into a local recovery folder instead of permanent deletion
- Zero third-party Python dependencies

## Quick Start

Double-click:

```text
CodexSessionManager.vbs
```

Or run from PowerShell:

```powershell
.\launch_app.ps1
```

The launcher first tries to use Codex's bundled Python runtime:

```text
%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python
```

If it is not available, it falls back to `python` / `pythonw.exe` from your PATH.

## Desktop App

The desktop window supports:

- Choosing the Codex home directory
- Choosing the export directory
- Selecting output formats
- Filtering user and assistant messages
- Including or hiding timestamps and phases
- Choosing image handling mode
- Moving original session files to a local trash folder

Default export naming template:

```text
{date}_{time}_{title}_{id8}
```

Available variables:

```text
{date} {time} {title} {cwd} {id} {id8} {index}
```

## Markdown Images

When a Codex session contains embedded base64 images, Markdown export writes them to:

```text
exports\assets
```

The Markdown file then references them normally:

```markdown
![image](assets/example-image-001.png)
```

This avoids huge `data:image/...base64` blocks in `.md` files.

## CLI Export

One-time export:

```powershell
.\export_once.ps1
```

Watch mode:

```powershell
.\export_watch.ps1
```

Common options:

```powershell
.\export_once.ps1 --out D:\CodexExports
.\export_once.ps1 --no-archived
.\export_once.ps1 --no-raw-events
```

You can also run the Python module directly:

```powershell
python .\codex_exporter.py --out .\exports
python .\codex_exporter.py --watch --interval 5
```

## Data Safety

The tool reads Codex session files locally and does not upload your conversations anywhere.

The delete action in the desktop app moves source `.jsonl` files into:

```text
%USERPROFILE%\.codex\deleted_sessions
```

It also writes a `restore_info.json` file so records can be restored manually if needed.

## Project Structure

```text
codex_exporter.py        CLI exporter and shared parsing/export logic
codex_session_app.py     Tkinter desktop manager
launch_app.ps1           PowerShell desktop launcher
launch_app.bat           Batch wrapper
CodexSessionManager.vbs  Double-click launcher without a console window
export_once.ps1          One-time CLI export wrapper
export_watch.ps1         Watch-mode CLI export wrapper
```

## Requirements

- Windows
- Python 3.10 or newer
- Codex Desktop local session files

No external Python packages are required.

## License

MIT License. See [LICENSE](LICENSE).
