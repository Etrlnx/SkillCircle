# The public site: what the Cloudflare Tunnel publishes (CONTRIBUTING.md "Deploying"). Ctrl+C stops it.
# Build the frontend first. The trusted-proxy options give each visitor their own address; without them
# everyone shares the tunnel's, and a few wrong passwords lock an account for all of them.
$waitress = Join-Path $PSScriptRoot '.venv\Scripts\waitress-serve.exe'
if (-not (Test-Path $waitress)) { Write-Error 'No .venv found: see CONTRIBUTING.md, "Setup".'; exit 1 }
$env:SESSION_COOKIE_SECURE = '1'
& $waitress --listen=127.0.0.1:5000 --trusted-proxy=127.0.0.1 '--trusted-proxy-headers=x-forwarded-for x-forwarded-proto' --call backend:create_app
