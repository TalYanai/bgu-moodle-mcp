# BGU Manager - installer for a new user (Windows 10/11, no admin rights needed).
# Run via "install.cmd" (double-click). Each step can be re-run safely.
$ErrorActionPreference = "Stop"
$src  = Split-Path -Parent $MyInvocation.MyCommand.Path
$dest = Join-Path $env:LOCALAPPDATA "BGUManager"

function Step($t) { Write-Host ""; Write-Host "== $t ==" -ForegroundColor Cyan }

Step "1/7 Python"
$py = $null
foreach ($c in @("py -3.12", "py -3", "python")) {
    try {
        $v = & cmd /c "$c --version 2>&1"
        if ($v -match "Python 3\.(1[0-9])") { $py = $c; break }
    } catch {}
}
if (-not $py) {
    Write-Host "Python 3.10+ not found. Installing Python 3.12 for this user (winget)..."
    winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
    $py = "py -3.12"
    $env:Path = [Environment]::GetEnvironmentVariable("Path", "User") + ";" + [Environment]::GetEnvironmentVariable("Path", "Machine")
}
Write-Host "Using: $py"

Step "2/7 Copying files to $dest"
New-Item -ItemType Directory -Force $dest | Out-Null
Copy-Item -Recurse -Force (Join-Path $src "app") $dest
Copy-Item -Force (Join-Path $src "server.py"), (Join-Path $src "get_token_password.py"), (Join-Path $src "requirements.txt") $dest
# read-only edition: make sure no submission module survives from an older install
Remove-Item -Force -ErrorAction SilentlyContinue (Join-Path $dest "app\submit.py")

Step "3/7 Python environment + libraries (a few minutes the first time)"
$venv = Join-Path $dest ".venv"
if (-not (Test-Path (Join-Path $venv "Scripts\python.exe"))) { & cmd /c "$py -m venv `"$venv`"" }
$vpy = Join-Path $venv "Scripts\python.exe"
& $vpy -m pip install --upgrade pip -q
& $vpy -m pip install -r (Join-Path $dest "requirements.txt") -q
if ($LASTEXITCODE -ne 0) { throw "pip install failed" }

Step "4/7 Moodle login (your BGU username + password; the password is hidden and NOT saved)"
$hasToken = & $vpy -c "import keyring; print(bool(keyring.get_password('bgu-moodle','token')))"
if ($hasToken -eq "True") {
    $ans = Read-Host "A Moodle login is already saved. Log in again? (y/N)"
    if ($ans -match "^[yY]") { & $vpy (Join-Path $dest "get_token_password.py") }
} else {
    & $vpy (Join-Path $dest "get_token_password.py")
}

Step "5/7 Study agent API key (optional - can be done later in the app: Settings)"
$hasKey = & $vpy -c "import keyring; print(bool(keyring.get_password('bgu-moodle','anthropic_api_key')))"
if ($hasKey -ne "True") {
    $ans = Read-Host "Set the Anthropic API key now? A small window will open. (Y/n)"
    if ($ans -notmatch "^[nN]") { & $vpy (Join-Path $dest "app\set_api_key.py") }
} else { Write-Host "API key already saved." }

Step "6/7 Deadline reminders (Windows notifications 48h and 6h before closing)"
$pyw = Join-Path $venv "Scripts\pythonw.exe"
$notifier = Join-Path $dest "app\notifier.py"
$tr = '"' + $pyw + '" "' + $notifier + '"'
& schtasks.exe /Create /F /SC MINUTE /MO 30 /TN "BGU Manager reminders" /TR $tr | Out-Null
if ($LASTEXITCODE -eq 0) {
    Write-Host "Reminders are on (checked every 30 minutes while you are signed in to Windows)."
    & $vpy $notifier --test
    Write-Host "A sample notification was shown. If you did not see it: Windows Settings > System > Notifications > allow Windows PowerShell."
} else { Write-Host "Could not create the reminders task (you can still use the app)." -ForegroundColor Yellow }

Step "7/7 Desktop shortcut"
$ws  = New-Object -ComObject WScript.Shell
$lnk = $ws.CreateShortcut((Join-Path ([Environment]::GetFolderPath("Desktop")) "BGU Manager.lnk"))
$lnk.TargetPath = Join-Path $venv "Scripts\pythonw.exe"
$lnk.Arguments = '"' + (Join-Path $dest "app\bgu_manager.py") + '"'
$lnk.WorkingDirectory = Join-Path $dest "app"
$ico = Join-Path $dest "app\logo.ico"
if (Test-Path $ico) { $lnk.IconLocation = $ico }
$lnk.Description = "BGU Manager"
$lnk.Save()

Write-Host ""
Write-Host "Done! Opening BGU Manager (first start pulls your courses from Moodle)..." -ForegroundColor Green
Start-Process -FilePath (Join-Path $venv "Scripts\pythonw.exe") -ArgumentList ('"' + (Join-Path $dest "app\bgu_manager.py") + '"') -WorkingDirectory (Join-Path $dest "app")
Read-Host "Press Enter to close"
