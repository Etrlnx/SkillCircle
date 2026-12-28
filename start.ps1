# Runs the backend (:5000) and the frontend (:5173) together in this terminal. Ctrl+C stops both.
$root = $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) { Write-Error 'No .venv found: see CONTRIBUTING.md, "Setup".'; exit 1 }

$backend = Start-Process $python '-m flask --app backend run --debug' -WorkingDirectory $root -NoNewWindow -PassThru
try {
    npm --prefix (Join-Path $root 'frontend') run dev
} finally {
    # /T also ends the child process that Flask's reloader starts
    if (-not $backend.HasExited) { taskkill /T /F /PID $backend.Id | Out-Null }
}
