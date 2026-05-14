# Codex Session Manager

English | [中文](#中文)

Codex Session Manager is a local Windows desktop tool for reading, managing, and exporting Codex Desktop conversation sessions.

Codex Session Manager 是一个本地 Windows 桌面工具，用于读取、管理和导出 Codex Desktop 的对话记录。

Author / 作者: Xavier

## English

### Features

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

### Quick Start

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

### Desktop App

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

### Markdown Images

When a Codex session contains embedded base64 images, Markdown export writes them to:

```text
exports\assets
```

The Markdown file then references them normally:

```markdown
![image](assets/example-image-001.png)
```

This avoids huge `data:image/...base64` blocks in `.md` files.

### CLI Export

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

### Data Safety

The tool reads Codex session files locally and does not upload your conversations anywhere.

The delete action in the desktop app moves source `.jsonl` files into:

```text
%USERPROFILE%\.codex\deleted_sessions
```

It also writes a `restore_info.json` file so records can be restored manually if needed.

### Project Structure

```text
codex_exporter.py        CLI exporter and shared parsing/export logic
codex_session_app.py     Tkinter desktop manager
launch_app.ps1           PowerShell desktop launcher
launch_app.bat           Batch wrapper
CodexSessionManager.vbs  Double-click launcher without a console window
export_once.ps1          One-time CLI export wrapper
export_watch.ps1         Watch-mode CLI export wrapper
```

### Requirements

- Windows
- Python 3.10 or newer
- Codex Desktop local session files

No external Python packages are required.

## 中文

### 功能特性

- 本地桌面窗口，无需启动服务器
- 自动读取 `%USERPROFILE%\.codex\sessions` 中的 Codex 会话文件
- 支持读取 `%USERPROFILE%\.codex\archived_sessions` 中的归档会话
- 支持搜索和预览对话
- 支持导出选中记录或当前筛选出的全部记录
- 支持导出 JSON、Markdown、TXT
- 支持自定义导出文件命名模板
- Markdown 中的图片会自动提取到 `assets` 文件夹
- JSON 可选择完整保留原始事件流
- 删除记录时会移入本地恢复目录，而不是直接永久删除
- 不依赖第三方 Python 包

### 快速开始

双击运行：

```text
CodexSessionManager.vbs
```

或者在 PowerShell 中运行：

```powershell
.\launch_app.ps1
```

启动器会优先使用 Codex 自带的 Python 运行时：

```text
%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python
```

如果没有找到，会自动回退到系统 PATH 中的 `python` / `pythonw.exe`。

### 桌面应用

桌面窗口支持：

- 选择 Codex Home 目录
- 选择导出目录
- 选择导出格式
- 过滤用户消息和助手消息
- 显示或隐藏时间戳、阶段信息
- 选择图片处理方式
- 将原始 session 文件移入本地回收目录

默认导出命名模板：

```text
{date}_{time}_{title}_{id8}
```

可用变量：

```text
{date} {time} {title} {cwd} {id} {id8} {index}
```

### Markdown 图片处理

如果 Codex 会话中包含 base64 图片，Markdown 导出会把图片写入：

```text
exports\assets
```

Markdown 文件中会使用正常图片引用：

```markdown
![image](assets/example-image-001.png)
```

这样可以避免 `.md` 文件中出现超长的 `data:image/...base64` 内容。

### 命令行导出

一次性导出：

```powershell
.\export_once.ps1
```

持续监听导出：

```powershell
.\export_watch.ps1
```

常用参数：

```powershell
.\export_once.ps1 --out D:\CodexExports
.\export_once.ps1 --no-archived
.\export_once.ps1 --no-raw-events
```

也可以直接运行 Python 脚本：

```powershell
python .\codex_exporter.py --out .\exports
python .\codex_exporter.py --watch --interval 5
```

### 数据安全

本工具只在本地读取 Codex session 文件，不会上传你的对话内容。

桌面应用中的删除操作会把源 `.jsonl` 文件移动到：

```text
%USERPROFILE%\.codex\deleted_sessions
```

同时会写入 `restore_info.json`，方便后续手动恢复。

### 项目结构

```text
codex_exporter.py        命令行导出器和共享解析逻辑
codex_session_app.py     Tkinter 桌面管理器
launch_app.ps1           PowerShell 桌面启动脚本
launch_app.bat           Batch 包装脚本
CodexSessionManager.vbs  无控制台窗口的双击启动脚本
export_once.ps1          一次性命令行导出脚本
export_watch.ps1         持续监听导出脚本
```

### 运行要求

- Windows
- Python 3.10 或更新版本
- 本地 Codex Desktop session 文件

无需安装任何第三方 Python 包。

## License / 许可证

MIT License. See [LICENSE](LICENSE).

本项目使用 MIT 许可证，详见 [LICENSE](LICENSE)。
