$ErrorActionPreference = "Stop"

$BundledPython = Join-Path $HOME ".cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if (Test-Path $BundledPython) {
    $Python = $BundledPython
} else {
    $Python = "python"
}

& $Python (Join-Path $PSScriptRoot "codex_exporter.py") --out (Join-Path $PSScriptRoot "exports") --watch --interval 5 @args
