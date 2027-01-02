# Install XENIO on Windows with one line, in PowerShell:
#
#   irm https://raw.githubusercontent.com/tanishqnarula12/Xenio/main/install.ps1 | iex
#
# It asks one question (which free key to use), and ends with XENIO open and talking. Safe to run again: it goes on where it stopped.
# From a copy of this repository: powershell -ExecutionPolicy Bypass -File install.ps1
#
# Options (with -File):  -NoQuestions  ask nothing (add the key later with `xenio setup`)
#                        -CodeOnly     only XENIO Code: the `xenio` command and the extension for VS Code, Cursor, Antigravity and Windsurf
#                                      (-NoEditor: without the extension)
#                        -Upgrade      get the newest XENIO first          -Uninstall    take it off this PC again
# XENIO_HOME: where the one-line install keeps XENIO (default %LOCALAPPDATA%\xenio-app).
#
# What it changes, and nothing else: XENIO's own folder (its Python, tools and packages stay inside it), your PATH (so that `xenio` works in every
# terminal), XENIO in the Start menu, XENIO's data in %LOCALAPPDATA%\xenio, Git when this PC has none (with winget), and Hermes Agent
# (github.com/NousResearch/hermes-agent), which Hermes' own installer puts in %LOCALAPPDATA%\hermes when it is not there yet. No administrator needed.
#
# Plain ASCII, for the PowerShell 5.1 that is on every PC. Never `exit` when the text itself is run (irm | iex): that would close the window.
param([switch]$CodeOnly, [switch]$NoEditor, [switch]$NoQuestions, [switch]$Upgrade, [switch]$Uninstall)

& {
  param($Opt, $From)
  $ErrorActionPreference = 'Stop'
  $global:XenioFailed = 0
  $ProgressPreference = 'SilentlyContinue'  # the moving bar of PowerShell 5.1 makes a download many times slower
  [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

  $RepoUrl = if ($env:XENIO_REPO_URL) { $env:XENIO_REPO_URL } else { 'https://github.com/tanishqnarula12/Xenio.git' }
  $Downloads = if ($env:XENIO_DOWNLOADS) { $env:XENIO_DOWNLOADS } else { 'https://github.com/tanishqnarula12/Xenio/releases/download' }
  $ReleaseVsix = 'https://github.com/tanishqnarula12/Xenio/releases/latest/download/xenio-code.vsix'
  $HermesInstaller = 'https://hermes-agent.nousresearch.com/install.ps1'
  $Data = Join-Path $env:LOCALAPPDATA 'xenio'
  $Log = if ($env:XENIO_INSTALL_LOG) { $env:XENIO_INSTALL_LOG } else { Join-Path $Data 'logs\install.log' }
  $script:Step = 0
  $script:Steps = 6
  $script:Why = @()

  function Say($text) { Write-Host "  $text" }
  function Good($text) { Write-Host '  OK  ' -ForegroundColor Green -NoNewline; Write-Host $text }
  function Warn($text) { Write-Host '  !   ' -ForegroundColor Yellow -NoNewline; Write-Host $text }
  function Step($text) { $script:Step++; Write-Host ''; Write-Host "[$($script:Step)/$($script:Steps)] " -ForegroundColor Magenta -NoNewline; Write-Host $text }
  function Note($text) { Add-Content -LiteralPath $Log -Value $text -Encoding UTF8 }

  # A program with its output in the log. Gives back whether it went well; -Must stops the whole install with that sentence when it did not, and
  # the program's last words are then shown too. -Tries: how often, for what comes over weak internet.
  function Quietly($what, [scriptblock]$do, $must = '', $tries = 1) {
    if ($what) { Say "$what..." }
    for ($try = 1; $try -le $tries; $try++) {
      if ($try -gt 1) { Say "that broke off, trying once more ($try of $tries)..."; Start-Sleep -Seconds 5 }
      Note "== $what"
      $said = New-Object System.Collections.ArrayList
      $before = $ErrorActionPreference
      $ErrorActionPreference = 'Continue'  # PowerShell 5.1 takes every line on stderr for a crash otherwise
      $global:LASTEXITCODE = 0
      try { & $do 2>&1 | ForEach-Object { Note "$_"; [void]$said.Add("$_") }; $ok = $LASTEXITCODE -eq 0 }
      catch { Note "$_"; [void]$said.Add("$_"); $ok = $false }
      finally { $ErrorActionPreference = $before }
      if ($ok) { break }
    }
    if (-not $ok -and $must) { $script:Why = @($said); throw $must }
    return $ok
  }

  # What the program that failed said last, and what usually helps against it.
  function Show-Why {
    $last = @($script:Why | ForEach-Object { $_ -split "`n" } | ForEach-Object { $_.Trim() } | Where-Object { $_ -and $_ -ne 'System.Management.Automation.RemoteException' } | Select-Object -Last 4)
    if (-not $last.Count) { return }
    Say 'Why:'
    foreach ($line in $last) { Write-Host "    $(if ($line.Length -gt 220) { $line.Substring(0, 220) + '...' } else { $line })" -ForegroundColor DarkGray }
    $all = $script:Why -join ' '
    if ($all -match 'certificate|UnknownIssuer') { Say 'An antivirus or this network looks into encrypted connections. Try another network, such as your phone''s hotspot.' }
    elseif ($all -match 'os error (5|32|225|4551)\b|access is denied|virus|application control|being used by another') { Say 'Windows or an antivirus held a file back. Look at what it blocked, then try again.' }
    elseif ($all -match 'os error 112\b|not enough space') { Say 'The disk is full. Make some room, then try again.' }
    elseif ($all -match 'timed? ?out|dns|resolve|connect|error sending request|error decoding|reset|os error 1\d{4}\b') { Say 'The connection broke. Try another network, such as your phone''s hotspot.' }
  }

  function Get-File($url, $to) {  # weak internet is the normal case, so it goes on where it broke
    return (Quietly '' { curl.exe -fL --silent --show-error --retry 6 --retry-delay 2 --connect-timeout 20 -C - -o $to $url })
  }

  function Update-Path {  # programs that were installed a moment ago are only on the PATH of new windows
    $all = @($env:Path -split ';') + @(foreach ($who in 'User', 'Machine') { [Environment]::GetEnvironmentVariable('Path', $who) -split ';' })
    $env:Path = (@($all | Where-Object { $_ } | Select-Object -Unique) -join ';')
  }

  function Test-Program($name) { return [bool](Get-Command $name -CommandType Application -ErrorAction SilentlyContinue) }

  # Your own PATH, read and written as it stands (with %NAMES% in it): .NET's way would replace them for good.
  function Set-OnPath($folder, [bool]$on) {
    $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey('Environment', $true)
    try {
      $now = [string]$key.GetValue('Path', '', [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames)
      $rest = @($now -split ';' | Where-Object { $_ -and $_.TrimEnd('\') -ne $folder.TrimEnd('\') })
      $new = (@($rest) + @(if ($on) { $folder })) -join ';'
      if ($new -ne $now.TrimEnd(';')) {
        $key.SetValue('Path', $new, [Microsoft.Win32.RegistryValueKind]::ExpandString)
        [Environment]::SetEnvironmentVariable('XENIO_INSTALLING', $null, 'User')  # tells the other windows that something changed
      }
    } finally { $key.Close() }
    if ($on) { Update-Path }
  }

  # ---- the parts ---------------------------------------------------------------------------------------------------------

  function Check-PC {
    if (-not [Environment]::Is64BitOperatingSystem) { throw 'XENIO needs a 64-bit Windows' }
    $build = [Environment]::OSVersion.Version.Build
    if ($build -lt 17763) { throw 'XENIO needs Windows 10 (version 1809) or newer' }
    $free = [math]::Floor((Get-PSDrive -Name ($env:LOCALAPPDATA.Substring(0, 1))).Free / 1GB)
    if ($free -lt 6) { throw "XENIO and its voice need about 6 GB, and only $free GB are free" }
    Good "Windows $(if ($build -ge 22000) { '11' } else { '10' }), $free GB free"
  }

  function Get-Git {  # XENIO comes and stays new with it, and its coding agent runs commands in the bash that Git brings
    Update-Path
    if (Test-Program git) { Good 'Git'; return }
    if (-not (Test-Program winget)) { throw 'Git is needed: get it from https://git-scm.com/download/win and run this again' }
    Quietly 'getting Git' { winget install --id Git.Git -e --silent --disable-interactivity --accept-source-agreements --accept-package-agreements } | Out-Null
    Update-Path
    foreach ($place in "$env:LOCALAPPDATA\Programs\Git\cmd", "$env:ProgramFiles\Git\cmd") {
      if (-not (Test-Program git) -and (Test-Path "$place\git.exe")) { $env:Path = "$place;$env:Path" }
    }
    if (-not (Test-Program git)) { throw 'Git could not be installed: get it from https://git-scm.com/download/win and run this again' }
    Good 'Git'
  }

  function Get-Code {
    $script:Here = ''
    if ($From -and (Test-Path (Join-Path $From 'app\code\cli.py'))) { $script:Here = $From; $script:Root = $From }
    else {
      $script:Root = if ($env:XENIO_HOME) { $env:XENIO_HOME } else { Join-Path $env:LOCALAPPDATA 'xenio-app' }
      if (Test-Path (Join-Path $Root '.git')) { $Opt.Upgrade = $true }
      else {  # the code without its pictures and film (docs/media: four fifths of the whole download); whole or not at all
        $part = "$Root.part"
        if (Test-Path $part) { Remove-Item -Recurse -Force $part }
        New-Item -ItemType Directory -Force (Split-Path $Root) | Out-Null
        $gone = 'XENIO could not be downloaded: check the internet connection'
        Quietly 'downloading XENIO' { git clone --depth 1 --filter=blob:none --no-checkout -c core.autocrlf=false -c core.longpaths=true $RepoUrl $part } $gone | Out-Null
        Quietly '' { git -C $part sparse-checkout set --no-cone '/*' '!/docs/media/' } $gone | Out-Null
        Quietly '' { git -C $part checkout --quiet } $gone | Out-Null
        Move-Item $part $Root
      }
    }
    if ($Opt.Upgrade -and (Test-Path (Join-Path $Root '.git'))) {
      if (git -C $Root status --porcelain --untracked-files=no) { Warn "you have changes of your own in ${Root}: not updated (commit or stash them first)" }
      elseif (-not (Quietly 'updating XENIO' { git -C $Root pull --ff-only --quiet })) { Warn 'XENIO could not be updated just now: going on with the version that is here' }
    }
    Good "XENIO $(git -C $Root log -1 --format=%h) in $Root"
  }

  function Stop-IfOpen {  # Windows does not let anybody replace files that are in use
    $mine = Join-Path $Root '.venv\'
    $open = @(Get-Process -Name python, pythonw -ErrorAction SilentlyContinue | Where-Object { $_.Path -and $_.Path.StartsWith($mine, [StringComparison]::OrdinalIgnoreCase) })
    if ($open.Count) { throw 'XENIO is open, and Windows cannot replace what is in use: quit it (Settings, Quit XENIO), close any `xenio code`, and run this again' }
  }

  function Get-Python {
    $venv = Join-Path $Root '.venv'
    $script:Py = Join-Path $venv 'Scripts\python.exe'
    $uv = Join-Path $Root '.tools\uv.exe'
    if (-not (Test-Path $Py) -or -not (Quietly '' { & $Py -m pip --version })) {  # (without pip: one that broke off half way)
      # one that does not start (it arrived in pieces) is brought again
      if (-not (Test-Path $uv) -or -not (Quietly '' { & $uv --version })) {
        New-Item -ItemType Directory -Force (Join-Path $Root '.tools') | Out-Null
        $env:UV_UNMANAGED_INSTALL = Join-Path $Root '.tools'
        try { Quietly 'getting uv, which brings Python' { powershell -NoProfile -ExecutionPolicy Bypass -Command 'irm https://astral.sh/uv/install.ps1 | iex' } 'Python could not be downloaded' 2 | Out-Null }
        finally { Remove-Item Env:UV_UNMANAGED_INSTALL -ErrorAction SilentlyContinue }
      }
      $env:UV_PYTHON_INSTALL_DIR = Join-Path $Root '.tools\python'
      $patient = @{ UV_HTTP_TIMEOUT = '120'; UV_HTTP_RETRIES = '6' }  # it waits 30 seconds otherwise; what you set yourself stays
      $mine = @($patient.Keys | Where-Object { -not [Environment]::GetEnvironmentVariable($_) })
      foreach ($name in $mine) { Set-Item "Env:$name" $patient[$name] }
      # x86_64 also on a PC with an ARM chip: the voice's packages exist for that one, and Windows runs it there
      try { Quietly 'getting Python (only for XENIO)' { & $uv venv --clear --seed --python cpython-3.14-windows-x86_64-none --python-preference only-managed $venv } 'Python could not be set up' 2 | Out-Null }
      finally { foreach ($name in @('UV_PYTHON_INSTALL_DIR') + $mine) { Remove-Item "Env:$name" -ErrorAction SilentlyContinue } }
    }
    $lock = Join-Path $Root $(if ($Opt.CodeOnly) { 'requirements-code.lock' } else { 'requirements.lock' })
    $want = (Get-FileHash $lock).Hash
    $mark = Join-Path $venv '.xenio-packages'
    if (-not (Test-Path $mark) -or (Get-Content $mark -Raw).Trim() -ne $want) {
      Stop-IfOpen
      Quietly "installing XENIO's packages (a few minutes)" { & $Py -m pip install --disable-pip-version-check --no-input --retries 8 --timeout 30 -r $lock } "XENIO's packages did not install" 2 | Out-Null
      Set-Content -LiteralPath $mark -Value $want -Encoding ASCII
    }
    $only = Join-Path $venv '.code-only'
    if ($Opt.CodeOnly -and -not (Test-Path (Join-Path $Root 'ui\dist'))) { Set-Content -LiteralPath $only -Value '' } elseif (Test-Path $only) { Remove-Item $only }
    if (-not $Opt.CodeOnly -and -not (Quietly '' { & $Py -c 'import numpy, sherpa_onnx, sounddevice' })) {
      Warn "XENIO's voice needs Microsoft's C++ runtime, which this PC does not have. Get it with: winget install Microsoft.VCRedist.2015+.x64"
    }
    Good "$(& $Py --version) and XENIO's packages"
  }

  function Get-Screens {  # the interface: built by GitHub for exactly this version, or here when that is not there yet
    $dist = Join-Path $Root 'ui\dist'
    $tree = "$(git -C $Root rev-parse HEAD:ui)".Trim()
    $made = Join-Path $dist '.xenio-build'
    if ((Test-Path (Join-Path $dist 'index.html')) -and ($Here -or ((Test-Path $made) -and (Get-Content $made -Raw).Trim() -eq $tree))) { Good "XENIO's screens"; return }
    $new = Join-Path $Root 'ui\.dist-new'
    if (Test-Path $new) { Remove-Item -Recurse -Force $new }
    New-Item -ItemType Directory -Force $new | Out-Null
    Say "getting XENIO's screens..."
    $tar = "$env:SystemRoot\System32\tar.exe"
    if ((Get-File "$Downloads/app-builds/ui-$tree.tar.gz" "$new\ui.tar.gz") -and (Quietly '' { & $tar -xzf "$new\ui.tar.gz" -C $new }) -and (Test-Path "$new\dist\index.html")) {
      if (Test-Path $dist) { Remove-Item -Recurse -Force $dist }
      Move-Item "$new\dist" $dist
    } else {
      Get-Node
      Push-Location (Join-Path $Root 'ui')
      try {
        Quietly "building XENIO's screens" { npm.cmd ci --no-audit --no-fund } "XENIO's screens could not be built" | Out-Null
        Quietly '' { npx.cmd vite build } "XENIO's screens could not be built" | Out-Null
      } finally { Pop-Location }
    }
    Remove-Item -Recurse -Force $new
    Set-Content -LiteralPath $made -Value $tree -Encoding ASCII
    Good "XENIO's screens"
  }

  function Get-Node {  # only when the finished screens are not there
    if ((Test-Program npm.cmd) -and [int]("$(node -p process.versions.node)" -split '\.')[0] -ge 20) { return }
    $node = Join-Path $Root '.tools\node'
    if (-not (Test-Path "$node\node.exe")) {
      $dir = 'https://nodejs.org/dist/latest-v22.x'
      $tmp = Join-Path $Root '.tools\node-new'
      if (Test-Path $tmp) { Remove-Item -Recurse -Force $tmp }
      New-Item -ItemType Directory -Force $tmp | Out-Null
      if (-not (Get-File "$dir/SHASUMS256.txt" "$tmp\sums")) { throw 'Node.js could not be downloaded' }
      $line = Get-Content "$tmp\sums" | Where-Object { $_ -match '-win-x64\.zip$' } | Select-Object -First 1
      $sum, $file = $line -split '\s+'
      Say 'getting Node.js (only for XENIO)...'
      if (-not (Get-File "$dir/$file" "$tmp\$file")) { throw 'Node.js could not be downloaded' }
      if ((Get-FileHash "$tmp\$file" -Algorithm SHA256).Hash -ne $sum) { throw 'Node.js arrived damaged' }
      Quietly '' { & "$env:SystemRoot\System32\tar.exe" -xf "$tmp\$file" -C $tmp } 'Node.js could not be unpacked' | Out-Null
      Move-Item "$tmp\$($file -replace '\.zip$', '')" $node
      Remove-Item -Recurse -Force $tmp
    }
    $env:Path = "$node;$env:Path"
  }

  function Get-TheCommand {
    $bin = Join-Path $Root 'bin'
    Set-OnPath $bin $true
    $said = & (Join-Path $bin 'xenio.cmd') code --version
    if ($LASTEXITCODE -ne 0) { throw "the xenio command did not start: run `"$bin\xenio.cmd`" code --version to see why" }
    Good "the xenio command ($said)"
  }

  function Get-Hermes {
    $home_ = if ($env:HERMES_HOME) { $env:HERMES_HOME } else { Join-Path $env:LOCALAPPDATA 'hermes' }
    Update-Path
    if (-not (Test-Program hermes) -and (Test-Path "$home_\bin")) { $env:Path = "$home_\bin;$env:Path" }
    if (Test-Program hermes) { Good 'Hermes Agent is already here'; return }
    Say "Hermes Agent runs XENIO's chat. Its own installer brings it (the biggest download)."
    $file = Join-Path ([IO.Path]::GetTempPath()) "xenio-hermes-$([guid]::NewGuid().ToString('N')).ps1"
    try {
      Invoke-WebRequest -UseBasicParsing $HermesInstaller -OutFile $file
      Quietly 'installing Hermes Agent (a few minutes)' { powershell -NoProfile -ExecutionPolicy Bypass -File $file -NonInteractive -SkipComputerUse } 'Hermes Agent did not install' | Out-Null
    } finally { if (Test-Path $file) { Remove-Item $file } }
    Update-Path
    if (-not (Test-Program hermes) -and (Test-Path "$home_\bin")) { $env:Path = "$home_\bin;$env:Path" }
    if (-not (Test-Program hermes)) { throw "Hermes Agent was installed, but its command is not in $home_\bin" }
    Set-Content -LiteralPath (Join-Path $home_ '.xenio-made-this') -Value ''  # its model is XENIO's to choose (app/firstrun.py)
    Good 'Hermes Agent'
  }

  function Get-Editors {
    $found = @(foreach ($name in 'code', 'cursor', 'antigravity-ide', 'windsurf') { Get-Command "$name.cmd" -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty Source })
    foreach ($place in "$env:LOCALAPPDATA\Programs\Microsoft VS Code\bin\code.cmd", "$env:ProgramFiles\Microsoft VS Code\bin\code.cmd",
                       "$env:LOCALAPPDATA\Programs\cursor\resources\app\bin\cursor.cmd", "$env:LOCALAPPDATA\Programs\Windsurf\bin\windsurf.cmd") {
      if (Test-Path $place) { $found += $place }
    }
    return @($found | Where-Object { $_ } | Sort-Object -Unique)
  }

  function Get-Extension {
    $editors = @(Get-Editors)
    if (-not $editors.Count) { Say 'no VS Code, Cursor, Antigravity or Windsurf found: skipped (run this again after installing one)'; return }
    $vsix = Join-Path $Root 'vscode\xenio-code.vsix'
    if (-not (Test-Path $vsix)) {
      $vsix = Join-Path ([IO.Path]::GetTempPath()) 'xenio-code.vsix'
      if (Test-Path $vsix) { Remove-Item $vsix }
      if (-not (Get-File $ReleaseVsix $vsix)) { Warn 'the editor extension could not be downloaded: run this again later'; return }
    }
    foreach ($editor in $editors) {
      $name = [IO.Path]::GetFileNameWithoutExtension($editor)
      if (Quietly '' { & $editor --install-extension $vsix --force }) { Good "XENIO Code in $name (reload its window, then the X in the sidebar)" }
      else { Warn "XENIO Code could not be added to $name" }
    }
  }

  function Remove-Xenio {
    $script:Steps = 1; Step 'Taking XENIO off this PC'
    $root = if ($From -and (Test-Path (Join-Path $From 'app\code\cli.py'))) { $From } elseif ($env:XENIO_HOME) { $env:XENIO_HOME } else { Join-Path $env:LOCALAPPDATA 'xenio-app' }
    Set-OnPath (Join-Path $root 'bin') $false; Good 'the xenio command'
    foreach ($editor in Get-Editors) { if (Quietly '' { & $editor --uninstall-extension xenio.xenio-code }) { Good "XENIO Code in $([IO.Path]::GetFileNameWithoutExtension($editor))" } }
    $link = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\XENIO.lnk'
    if (Test-Path $link) { Remove-Item $link; Good 'XENIO in the Start menu' }
    if (-not $Opt.CodeOnly -and (Test-Program hermes)) { if (Quietly '' { hermes plugins disable xenio-guard }) { Good "XENIO's part in Hermes (Hermes itself stays)" } }
    Say "Kept, because they are yours: XENIO's folder with your key ($root) and your chats and memory ($Data)."
    Say 'To delete them too, put both in the Recycle Bin.'
  }

  # ---- all of it -----------------------------------------------------------------------------------------------------------

  New-Item -ItemType Directory -Force (Split-Path $Log) | Out-Null
  Set-Content -LiteralPath $Log -Value "XENIO install, $(Get-Date -Format s)" -Encoding UTF8
  try {
    if ($Opt.Uninstall) { Remove-Xenio; return }
    if ($Opt.Upgrade -and $From -and (Test-Path (Join-Path $From '.venv\.code-only'))) { $Opt.CodeOnly = $true }  # an update brings no more than was asked for
    $cmd = { Join-Path $Root 'bin\xenio.cmd' }
    if ($Opt.CodeOnly) {
      $script:Steps = 4
      Step 'XENIO Code'; Get-Git; Get-Code; Get-Python
      Step 'The xenio command'; Get-TheCommand
      Step 'Your editor'; if (-not $Opt.NoEditor) { Get-Extension }
      Step 'Your key'
      if ($Opt.NoQuestions) { Say 'Its key (one question, free to start): xenio code --setup' } else { & (& $cmd) code --setup }
      Write-Host ''; Good 'Done. In a project folder: xenio code'
      return
    }
    Write-Host ''; Write-Host '  XENIO' -ForegroundColor Magenta -NoNewline; Write-Host '  an assistant that hears you and works on your PC'
    Step 'Your PC'; Check-PC; Get-Git
    Step 'XENIO'; Get-Code
    Step 'Python, only for XENIO'; Get-Python; Get-TheCommand
    Step 'The screens'; Get-Screens
    Step 'Hermes Agent'; Get-Hermes
    Step 'Your key, and its first words'
    if ($Opt.NoQuestions) { & (& $cmd) setup --no-questions } else { & (& $cmd) setup --open }
    $ok = $LASTEXITCODE -eq 0
    Write-Host ''
    if ($ok) { Good 'XENIO is installed.' } else { Warn 'XENIO is installed, and the lines above say what is left. Then run: xenio setup' }
    Say 'Open it: Start menu > XENIO, or: xenio      Check it: xenio health      Update it: xenio update'
  } catch {
    Note "$($_ | Out-String)"
    Write-Host ''; Write-Host "  XENIO could not be installed: $($_.Exception.Message)" -ForegroundColor Red
    Show-Why
    Say "Details: $Log"
    Say 'Run the same line again: it goes on where it stopped.'
    Say 'Stuck? github.com/tanishqnarula12/Xenio/discussions'
    $global:XenioFailed = 1
  }
} @{ CodeOnly = [bool]$CodeOnly; NoEditor = [bool]$NoEditor; NoQuestions = [bool]$NoQuestions; Upgrade = [bool]$Upgrade; Uninstall = [bool]$Uninstall } $PSScriptRoot
# (not in a pipe: XENIO's own question needs the real window)
if ($PSCommandPath) { exit [int]$global:XenioFailed }
