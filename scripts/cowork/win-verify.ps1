<#
.SYNOPSIS
  RAI Cowork Windows verification lane (L0-L10), run ON the Windows machine.

.DESCRIPTION
  Spec docs/specs/cowork-windows.html R-7, Design 9 (T-13). Windows PowerShell 5.1.
  Normally started by scripts/cowork/win-verify.sh on the Mac over SSH, which
  passes the channel facts read from apps/cowork/release-channels/<channel>.json.

  The SSH session is not the user's desktop: the app and the throwaway browsers
  are started through scheduled tasks with an Interactive principal (task path
  \cw-lane\), so they run in the logged-on user's session. State is checked
  through external traces only: processes and command lines (CIM
  Win32_Process), registry, the \\.\pipe\ listing and the pipe DACL.

  Output protocol (parsed by win-verify.sh):
    STEP <id> <PASS|FAIL|HUMAN|BLOCKED> <summary>
    EVID <id> <raw evidence line>
  Exit 0 when no step FAILed, 1 otherwise.

  The lane never installs a CA, edits hosts, proxy or browser policy, and never
  touches the user's own browser profile (each browser gets a throwaway
  --user-data-dir under the lane dir, removed in L10).

  Nothing is written inside the Mutagen-synced tree
  %USERPROFILE%\OneDrive*\Documents\workspaces (spec R-14): when this script,
  -LaneDir or -SourceDir is inside it, the lane stops before any step with
  `mutagen_tree_refused` (exit 2). -MutagenRoot overrides the root (tests).
#>
[CmdletBinding()]
param(
  [Parameter(Mandatory = $true)][ValidateSet('local', 'ci', 'uat', 'prod')][string]$Channel,
  [string]$Installer = '',
  [string]$Steps = 'L0,L1,L2,L2b,L2c,L3,L4,R6,L5,L6,L8,L9,L10',
  [Parameter(Mandatory = $true)][string]$ExtensionIds,  # comma list, channel extension_ids[].id
  [string]$StoreIds = '',                                # comma list, ids with source=store
  [string]$ExtensionDir = '',                            # unpacked extension (dist) for L3c
  [string]$ExtensionSource = '',                         # pushed apps\cowork-extension at HEAD: built into <LaneDir>\extension-dist when -ExtensionDir is empty
  [string]$ExpectedBuildId = '',                         # HEAD short sha: the dist's build-id.txt must equal it (TD-1161)
  [Parameter(Mandatory = $true)][string]$CoreBaseUrl,   # channel core_base_url (L6)
  [Parameter(Mandatory = $true)][string]$LocalBaseUrl,  # local channel core_base_url (L0)
  [string]$SourceDir = '',                               # pushed tree for the L9 build
  [string]$SandboxIngress = '',                          # <Mac LAN IP>:8443 for L9
  [string]$LaneDir = 'C:\build\agentos-cowork\lane',
  [string]$MutagenRoot = ''
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
# An unexpected error ends the lane loudly with its line (win-verify.sh reports it).
trap { Write-Output "CRASH line $($_.InvocationInfo.ScriptLineNumber): $($_.Exception.Message)"; exit 3 }
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

# Mutagen guard: before the first write (New-Item $LaneDir below).
$pathApi = $ExecutionContext.SessionState.Path
if ($MutagenRoot) { $mutagenRe = '^' + [regex]::Escape($pathApi.GetUnresolvedProviderPathFromPSPath($MutagenRoot).TrimEnd('\')) + '\\' }
else { $mutagenRe = '^' + [regex]::Escape($env:USERPROFILE.TrimEnd('\')) + '\\OneDrive[^\\]*\\Documents\\workspaces\\' }
foreach ($check in @(@('script', $PSScriptRoot), @('-LaneDir', $LaneDir), @('-SourceDir', $SourceDir), @('-ExtensionSource', $ExtensionSource))) {
  if (-not $check[1]) { continue }
  if (($pathApi.GetUnresolvedProviderPathFromPSPath($check[1]).TrimEnd('\') + '\') -match $mutagenRe) {
    Write-Output "win-verify: mutagen_tree_refused: $($check[0]) '$($check[1])' is inside the Mutagen-synced tree; use C:\build\agentos-cowork\{wt,lane}"
    exit 2
  }
}

$Want = @($Steps -split ',' | ForEach-Object { $_.Trim() } | Where-Object { $_ })
$Ids = @($ExtensionIds -split ',' | Where-Object { $_ })
$Store = @($StoreIds -split ',' | Where-Object { $_ })
$HostName = 'vn.frt.raicowork.host'
$Product = 'RAI Cowork'
$TaskPath = '\cw-lane\'
$UserSid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
$UserName = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$Vendors = [ordered]@{ chrome = 'Google\Chrome'; edge = 'Microsoft\Edge' }
$script:Failed = $false
$script:Install = $null   # @{ Dir; Exe; Uninstall } once known

function Step([string]$Id, [string]$Status, [string]$Summary) {
  if ($Status -eq 'FAIL') { $script:Failed = $true }
  Write-Output "STEP $Id $Status $Summary"
}
function Evid([string]$Id, [string]$Line) { Write-Output "EVID $Id $($Line -replace "`r?`n", ' | ')" }
function Want([string]$Id) { return $Want -contains $Id }

function Get-Cowork {
  @(Get-CimInstance Win32_Process -Filter "Name='cowork.exe'" | ForEach-Object {
      [pscustomobject]@{ Id = [int]$_.ProcessId; Parent = [int]$_.ParentProcessId
        Path = [string]$_.ExecutablePath; Cmd = [string]$_.CommandLine }
    })
}
function Get-Bridges { @(Get-Cowork | Where-Object { $_.Cmd -like '*chrome-extension://*' }) }
function Get-Apps { @(Get-Cowork | Where-Object { $_.Cmd -notlike '*chrome-extension://*' -and $_.Cmd -notlike '*-native-host*' }) }

# Installed product from the Uninstall entry the NSIS installer writes.
function Find-Install {
  foreach ($root in 'HKCU:', 'HKLM:') {
    $base = "$root\Software\Microsoft\Windows\CurrentVersion\Uninstall"
    if (-not (Test-Path $base)) { continue }
    foreach ($k in Get-ChildItem $base) {
      # RegistryKey.GetValue: a key without values has no PSObject properties.
      if ([string]$k.GetValue('DisplayName') -eq $Product) {
        $un = ([string]$k.GetValue('UninstallString')).Trim('"')
        $dir = Split-Path -Parent $un
        return @{ Key = $k.Name; Dir = $dir; Exe = (Join-Path $dir 'cowork.exe'); Uninstall = $un
          Version = [string]$k.GetValue('DisplayVersion') }
      }
    }
  }
  return $null
}

function Start-Interactive([string]$Name, [string]$Exe, [string]$Arguments) {
  $action = if ($Arguments) { New-ScheduledTaskAction -Execute $Exe -Argument $Arguments } else { New-ScheduledTaskAction -Execute $Exe }
  $principal = New-ScheduledTaskPrincipal -UserId $UserName -LogonType Interactive
  $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 2)
  Register-ScheduledTask -TaskPath $TaskPath -TaskName $Name -Action $action -Principal $principal -Settings $settings -Force | Out-Null
  Start-ScheduledTask -TaskPath $TaskPath -TaskName $Name | Out-Null
}

function Wait-Until([int]$Seconds, [scriptblock]$Probe) {
  $deadline = (Get-Date).AddSeconds($Seconds)
  do { $r = & $Probe; if ($r) { return $r }; Start-Sleep -Milliseconds 500 } while ((Get-Date) -lt $deadline)
  return $null
}

function Stop-App {
  if (-not $script:Install) { return }
  Get-ScheduledTask -TaskPath $TaskPath -ErrorAction SilentlyContinue | Where-Object TaskName -in 'app', 'deeplink' |
    ForEach-Object { Stop-ScheduledTask -TaskPath $TaskPath -TaskName $_.TaskName -ErrorAction SilentlyContinue }
  Get-Cowork | Where-Object { $_.Path -eq $script:Install.Exe } | ForEach-Object { Stop-Process -Id $_.Id -Force -ErrorAction SilentlyContinue }
  Wait-Until 10 { -not (Get-Cowork | Where-Object { $_.Path -eq $script:Install.Exe }) } | Out-Null
}

function Get-PipeName { @([System.IO.Directory]::GetFiles('\\.\pipe\') | ForEach-Object { $_.Substring($_.LastIndexOf('\') + 1) } | Where-Object { $_ -like 'vn.frt.raicowork.native.*' }) }

# Runs the installed exe as a native host would be run (origin in argv, stdin = empty file).
function Invoke-Host([string]$Origin) {
  $tmp = Join-Path $LaneDir 'host'
  New-Item -ItemType Directory -Force -Path $tmp | Out-Null
  $in = Join-Path $tmp 'stdin.bin'; $out = Join-Path $tmp 'stdout.txt'; $err = Join-Path $tmp 'stderr.txt'
  [IO.File]::WriteAllBytes($in, [byte[]]@())
  $p = Start-Process -FilePath $script:Install.Exe -ArgumentList $Origin -RedirectStandardInput $in `
    -RedirectStandardOutput $out -RedirectStandardError $err -PassThru
  $null = $p.Handle
  if (-not $p.WaitForExit(15000)) { Stop-Process -Id $p.Id -Force; return @{ Exit = 'timeout'; Text = '' } }
  return @{ Exit = $p.ExitCode; Text = ([string](Get-Content -Raw $err) + [string](Get-Content -Raw $out)) }
}

function Read-HostKeys {
  $found = @()
  foreach ($b in $Vendors.Keys) {
    foreach ($root in 'HKCU:', 'HKLM:', 'HKLM:\SOFTWARE\WOW6432Node') {
      $k = if ($root -like '*WOW6432Node') { "$root\$($Vendors[$b])\NativeMessagingHosts\$HostName" } else { "$root\SOFTWARE\$($Vendors[$b])\NativeMessagingHosts\$HostName" }
      if (Test-Path $k) { $found += [pscustomobject]@{ Browser = $b; Key = $k; Value = (Get-Item $k).GetValue('') } }
    }
  }
  return $found
}

function Read-ExternalKeys {
  $found = @()
  foreach ($b in $Vendors.Keys) {
    foreach ($id in $Ids + $Store) {
      foreach ($k in "HKCU:\SOFTWARE\$($Vendors[$b])\Extensions\$id", "HKLM:\SOFTWARE\$($Vendors[$b])\Extensions\$id",
        "HKLM:\SOFTWARE\WOW6432Node\$($Vendors[$b])\Extensions\$id") {
        if (Test-Path $k) { $found += $k }
      }
    }
  }
  return $found
}

function Read-Policy([string]$Browser) {
  $k = "HKLM:\SOFTWARE\Policies\$($Vendors[$Browser])"
  if (-not (Test-Path $k)) { return 'absent(key)' }
  $v = (Get-Item $k).GetValue('NativeMessagingUserLevelHosts')
  if ($null -eq $v) { return 'absent' }
  return [string]$v
}

function Get-BrowserExe([string]$Browser) {
  $name = if ($Browser -eq 'chrome') { 'chrome.exe' } else { 'msedge.exe' }
  $k = "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\$name"
  if (-not (Test-Path $k)) { return $null }
  return (Get-Item $k).GetValue('')
}

function Get-ProcChain([int]$ProcessId) {
  $chain = @(); $cur = $ProcessId
  for ($i = 0; $i -lt 4 -and $cur; $i++) {
    $p = Get-CimInstance Win32_Process -Filter "ProcessId=$cur"
    if (-not $p) { break }
    $chain += $p; $cur = [int]$p.ParentProcessId
  }
  return $chain
}

function Stop-LaneBrowsers {
  Get-CimInstance Win32_Process | Where-Object { $_.Name -in 'chrome.exe', 'msedge.exe' -and $_.CommandLine -like "*$LaneDir\profile-*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
  Wait-Until 15 { -not (Get-CimInstance Win32_Process | Where-Object { $_.Name -in 'chrome.exe', 'msedge.exe' -and $_.CommandLine -like "*$LaneDir\profile-*" }) } | Out-Null
}

New-Item -ItemType Directory -Force -Path $LaneDir | Out-Null
$script:Install = Find-Install
$session = @(Get-CimInstance Win32_Process -Filter "Name='explorer.exe'" | Where-Object {
    $_.SessionId -gt 0 -and (Invoke-CimMethod -InputObject $_ -MethodName GetOwner).User -eq $env:USERNAME })
$HasDesktop = $session.Count -gt 0
Write-Output "INFO channel=$Channel user=$UserName sid=$UserSid desktop_session=$(if ($HasDesktop) { $session[0].SessionId } else { 'none' }) ssh_session=$((Get-Process -Id $PID).SessionId)"

# --- L0: local channel prep (R-8) ------------------------------------------------
if (Want 'L0') {
  $hosts = @(Select-String -Path "$env:SystemRoot\System32\drivers\etc\hosts" -Pattern '^\s*[^#].*\bagentos\.test\b' -ErrorAction SilentlyContinue)
  $ca = @(Get-ChildItem Cert:\CurrentUser\Root | Where-Object { $_.Subject -like '*AgentOS local sandbox CA*' })
  Evid 'L0' "hosts lines for agentos.test: $($hosts.Count); CurrentUser\Root 'AgentOS local sandbox CA': $($ca.Count)"
  $hosts | ForEach-Object { Evid 'L0' "hosts: $($_.Line.Trim())" }
  $url = "$LocalBaseUrl/healthz"
  $ok = $false
  try { $r = Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 15; Evid 'L0' "GET $url -> $($r.StatusCode)"; $ok = $r.StatusCode -eq 200 }
  catch { Evid 'L0' "GET $url -> $($_.Exception.GetType().Name): $($_.Exception.Message)" }
  if ($ok) { Step 'L0' 'PASS' "healthz 200 with certificate checks on" }
  elseif ($hosts.Count -eq 0 -or $ca.Count -eq 0) { Step 'L0' 'BLOCKED' 'HUMAN B: import local CA into CurrentUser\Root + hosts entries; AD-3 realm issuer not yet applied on kind' }
  else { Step 'L0' 'FAIL' 'CA and hosts present but healthz did not answer 200' }
}

# --- L1: silent install ----------------------------------------------------------
if (Want 'L1') {
  $running = @(Get-Cowork)
  if (-not $Installer -or -not (Test-Path -LiteralPath $Installer)) { Step 'L1' 'FAIL' "installer not found: '$Installer'" }
  elseif ($running.Count -gt 0) {
    $running | ForEach-Object { Evid 'L1' "running pid=$($_.Id) $($_.Cmd)" }
    Step 'L1' 'BLOCKED' 'a cowork.exe is running; /S would exit 2 (TD-1113) - close it first'
  } else {
    $man = "$Installer.manifest.json"
    $mchan = if (Test-Path -LiteralPath $man) { (Get-Content -Raw -LiteralPath $man | ConvertFrom-Json).channel } else { '' }
    $sig = Get-AuthenticodeSignature -LiteralPath $Installer
    $sha = (Get-FileHash -LiteralPath $Installer -Algorithm SHA256).Hash.ToLower()
    Evid 'L1' "installer=$Installer sha256=$sha manifest.channel=$mchan authenticode=$($sig.Status)"
    $p = Start-Process -FilePath $Installer -ArgumentList '/S' -Wait -PassThru
    $script:Install = Find-Install
    Evid 'L1' "exit=$($p.ExitCode) uninstall_entry=$(if ($script:Install) { "$($script:Install.Key) version=$($script:Install.Version)" } else { 'none' })"
    $sigOk = $sig.Status -eq 'Valid' -or ($Channel -in 'local', 'ci' -and $sig.Status -eq 'NotSigned')
    if ($mchan -ne $Channel) { Step 'L1' 'FAIL' "installer manifest channel '$mchan' != '$Channel'" }
    elseif (-not $sigOk) { Step 'L1' 'FAIL' "Authenticode $($sig.Status) not acceptable for channel $Channel" }
    elseif ($p.ExitCode -ne 0 -or -not $script:Install -or -not (Test-Path -LiteralPath $script:Install.Exe)) { Step 'L1' 'FAIL' "install exit $($p.ExitCode) or exe missing" }
    else {
      $exeSig = Get-AuthenticodeSignature -LiteralPath $script:Install.Exe
      Evid 'L1' "exe=$($script:Install.Exe) file_version=$((Get-Item -LiteralPath $script:Install.Exe).VersionInfo.FileVersion) authenticode=$($exeSig.Status)"
      Get-Cowork | ForEach-Object { Evid 'L1' "after install: pid=$($_.Id) $($_.Cmd)" }
      Step 'L1' 'PASS' "silent install exit 0, Authenticode $($sig.Status) (accepted for $Channel)"
    }
  }
}

# --- L2: registry + manifest + policy -------------------------------------------
if (Want 'L2') {
  if (-not $script:Install) { Step 'L2' 'BLOCKED' 'Cowork not installed (L1)' } else {
    $problems = @()
    $keys = @(Read-HostKeys)
    foreach ($b in $Vendors.Keys) {
      $policy = Read-Policy $b
      $expectRoot = if ($policy -eq '0') { 'HKLM:' } else { 'HKCU:' }
      Evid 'L2' "$b policy NativeMessagingUserLevelHosts=$policy -> expected branch $expectRoot"
      $mine = @($keys | Where-Object { $_.Browser -eq $b })
      $mine | ForEach-Object { Evid 'L2' "$($_.Key) = $($_.Value)" }
      if ($mine.Count -ne 1 -or $mine[0].Key -notlike "$expectRoot\*") { $problems += "$b keys=$($mine.Count)"; continue }
      $path = [string]$mine[0].Value
      if (-not (Test-Path -LiteralPath $path)) { $problems += "$b manifest missing"; continue }
      $bytes = [IO.File]::ReadAllBytes($path)
      $bom = $bytes.Length -ge 3 -and $bytes[0] -eq 0xEF -and $bytes[1] -eq 0xBB -and $bytes[2] -eq 0xBF
      try { $j = [Text.Encoding]::UTF8.GetString($bytes) | ConvertFrom-Json } catch { $problems += "$b manifest not JSON"; continue }
      $wantOrigins = @($Ids | ForEach-Object { "chrome-extension://$_/" } | Sort-Object)
      $got = @($j.allowed_origins | Sort-Object)
      Evid 'L2' "$b manifest bom=$bom name=$($j.name) type=$($j.type) path=$($j.path) allowed_origins=$($got -join ',')"
      if ($bom) { $problems += "$b BOM" }
      if ($j.name -ne $HostName -or $j.type -ne 'stdio') { $problems += "$b name/type" }
      if ($j.path -ne $script:Install.Exe) { $problems += "$b path != installed exe" }
      if (($wantOrigins -join ',') -ne ($got -join ',')) { $problems += "$b allowed_origins" }
    }
    if ($problems.Count) { Step 'L2' 'FAIL' ($problems -join '; ') } else { Step 'L2' 'PASS' '2 keys -> BOM-free manifest, path = installed exe, origins = channel IDs, branch matches policy' }
  }
}

if (Want 'L2b') {
  foreach ($b in $Vendors.Keys) { Evid 'L2b' "$b NativeMessagingUserLevelHosts=$(Read-Policy $b) (left untouched)" }
  Evid 'L2b' 'unit gate: tests/native_install.rs policy_zero_moves_that_browser_to_hklm_and_not_hkcu, policy_zero_without_elevation_exits_3_and_still_registers_the_other_browser, unregister_without_elevation_reports_what_stays_in_hklm'
  Step 'L2b' 'BLOCKED' 'HUMAN: needs B permission to set the HKLM policy temporarily + an interactive UAC install'
}

if (Want 'L2c') {
  $ext = @(Read-ExternalKeys)
  $ext | ForEach-Object { Evid 'L2c' "external-extension key present: $_" }
  Evid 'L2c' "channel store ids: '$($Store -join ',')'; external-extension keys found: $($ext.Count)"
  if ($Store.Count -eq 0) {
    if ($ext.Count -gt 0) { Step 'L2c' 'FAIL' 'external-extension key written for a channel without a store ID' }
    else { Step 'L2c' 'BLOCKED' 'no store ID on this channel (AD-2/D-3); verified: no key points at a non-existent store item' }
  } elseif ($ext.Count -eq 0) { Step 'L2c' 'FAIL' 'channel has store IDs but no external-extension key' }
  else { Step 'L2c' 'HUMAN' 'keys present; B opens Chrome/Edge and clicks Enable once (HKCU read unverified)' }
}

# --- L3c precondition: the extension under test is HEAD's (TD-1161) --------------
$script:ExtProblem = ''
if ((Want 'L3') -and -not $ExtensionDir -and $ExtensionSource) {
  $dist = Join-Path $LaneDir 'extension-dist'
  $saved = $ErrorActionPreference; $ErrorActionPreference = 'Continue'   # npm progress goes to stderr
  try {
    Push-Location -LiteralPath $ExtensionSource
    & cmd.exe /c 'npm.cmd ci --no-audit --no-fund 2>&1' | Out-Host; $ciExit = $LASTEXITCODE
    $buildExit = -1
    if ($ciExit -eq 0) { & cmd.exe /c "npm.cmd run build -- --build-id $ExpectedBuildId 2>&1" | Out-Host; $buildExit = $LASTEXITCODE }
  } finally { Pop-Location; $ErrorActionPreference = $saved }
  Evid 'L3' "extension build from ${ExtensionSource}: npm ci exit=$ciExit build exit=$buildExit"
  if ($buildExit -ne 0) { $script:ExtProblem = "extension_build_failed: npm ci exit=$ciExit build exit=$buildExit" }
  else {
    if (Test-Path -LiteralPath $dist) { Remove-Item -Recurse -Force -LiteralPath $dist }
    Copy-Item -Recurse -Force -LiteralPath (Join-Path $ExtensionSource 'dist') -Destination $dist; $ExtensionDir = $dist
  }
}
if (-not $script:ExtProblem -and $ExtensionDir -and $ExpectedBuildId) {
  $idFile = Join-Path $ExtensionDir 'build-id.txt'
  $gotId = if (Test-Path -LiteralPath $idFile) { (Get-Content -LiteralPath $idFile -Raw).Trim() } else { '<no build-id.txt>' }
  Evid 'L3' "extension $ExtensionDir build-id=$gotId expected=$ExpectedBuildId"
  if ($gotId -ne $ExpectedBuildId) { $script:ExtProblem = "extension_version_mismatch: $ExtensionDir build-id=$gotId, lane expects HEAD $ExpectedBuildId" }
}

# --- L3 / L4 / R6: bridge, pipe, single instance --------------------------------
if (Want 'L3' -or Want 'L4' -or Want 'R6') {
  if (-not $script:Install) { foreach ($s in 'L3', 'L4', 'R6') { if (Want $s) { Step $s 'BLOCKED' 'Cowork not installed (L1)' } } } else {
    Stop-App
    if (Want 'L3') {
      $origin = "chrome-extension://$($Ids[0])/"
      $a = Invoke-Host $origin
      Evid 'L3' "(a) app stopped, origin=$origin -> exit=$($a.Exit) out=$($a.Text.Trim())"
      $b = Invoke-Host 'chrome-extension://aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa/'
      Evid 'L3' "(b) origin=chrome-extension://aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa/ -> exit=$($b.Exit) out=$($b.Text.Trim())"
      $okA = $a.Exit -eq 1 -and $a.Text -match 'exit=native_app_not_running'
      $okB = $b.Exit -eq 1 -and $b.Text -match 'exit=native_origin_rejected'
      Step 'L3a' $(if ($okA) { 'PASS' } else { 'FAIL' }) 'app not running -> host exit 1 native_app_not_running (stderr reaches a redirected handle from the GUI-subsystem exe)'
      Step 'L3b' $(if ($okB) { 'PASS' } else { 'FAIL' }) 'unknown origin -> host exit 1 native_origin_rejected'
    }
    if (-not $HasDesktop) {
      foreach ($s in 'L3c', 'L4', 'R6') { if (Want $s.Substring(0, 2)) { Step $s 'BLOCKED' 'no interactive desktop session of this user (scheduled task Interactive cannot run)' } }
    } else {
      Start-Interactive 'app' $script:Install.Exe ''
      $pipe = Wait-Until 30 { Get-PipeName }
      $apps = Get-Apps
      $apps | ForEach-Object { Evid 'L4' "app pid=$($_.Id) cmd=$($_.Cmd)" }
      if (Want 'L3') {
        if (-not $pipe) { Step 'L3c' 'FAIL' 'app started via scheduled task but its pipe never appeared' }
        elseif ($script:ExtProblem) { Step 'L3c' 'FAIL' $script:ExtProblem }
        elseif (-not $ExtensionDir -or -not (Test-Path -LiteralPath (Join-Path $ExtensionDir 'manifest.json'))) { Step 'L3c' 'BLOCKED' "unpacked extension not found: '$ExtensionDir'" }
        else {
          $results = @{}
          foreach ($br in 'chrome', 'edge') {
            $exe = Get-BrowserExe $br
            if (-not $exe) { Evid 'L3' "$br not installed"; $results[$br] = 'absent'; continue }
            Evid 'L3' "$br $exe $((Get-Item -LiteralPath $exe).VersionInfo.ProductVersion)"
            $results[$br] = 'not_loaded'
            # 2nd attempt: Chrome's documented escape hatch for the 137+ removal.
            foreach ($extra in '', '--disable-features=DisableLoadExtensionCommandLineSwitch') {
              $prof = Join-Path $LaneDir "profile-$br"
              Stop-LaneBrowsers
              if (Test-Path $prof) { Remove-Item -Recurse -Force $prof }
              $argsLine = "--user-data-dir=`"$prof`" --load-extension=`"$ExtensionDir`" --no-first-run --no-default-browser-check --disable-sync --disable-features=msImplicitSignin $extra about:blank"
              # Edge 155 disables an unpacked extension when the SAME profile is reopened
              # (Secure Preferences disable_reasons 1<<24, TD-1132): the task runs a launcher
              # that recreates the throwaway profile on EVERY start, incl. a manual restart.
              # --disable-sync + no implicit sign-in: the throwaway profile must never sign
              # into (and sync) the Windows user's own Microsoft account.
              $launcher = Join-Path $LaneDir "launch-$br.cmd"
              Set-Content -LiteralPath $launcher -Encoding ASCII -Value @(
                '@echo off',
                "if exist `"$prof`" rmdir /s /q `"$prof`"",
                "start `"`" `"$exe`" $argsLine")
              Start-Interactive "browser-$br" "$env:SystemRoot\System32\cmd.exe" "/c `"$launcher`""
              $bridge = Wait-Until 25 {
                Get-Bridges | Where-Object { (Get-ProcChain $_.Id | Where-Object { $_.CommandLine -like "*$prof*" }) } | Select-Object -First 1 }
              $prefs = @('Preferences', 'Secure Preferences') | ForEach-Object { Join-Path $prof "Default\$_" } | Where-Object { Test-Path $_ }
              $known = @($prefs | Where-Object { (Get-Content -Raw $_) -match $Ids[0] }).Count -gt 0
              Evid 'L3' "$br args='$extra' extension_in_profile_prefs=$known bridge=$(if ($bridge) { "pid=$($bridge.Id)" } else { 'none' })"
              if ($bridge) {
                Start-Sleep -Seconds 10
                $alive = Get-Process -Id $bridge.Id -ErrorAction SilentlyContinue
                $chain = (Get-ProcChain $bridge.Id | ForEach-Object { "$($_.Name)#$($_.ProcessId)" }) -join ' <- '
                Evid 'L3' "$br bridge cmd=$($bridge.Cmd) chain=$chain alive_after_10s=$([bool]$alive)"
                $results[$br] = if ($alive) { 'alive' } else { 'died' }
                break
              }
            }
            Stop-LaneBrowsers
            Unregister-ScheduledTask -TaskPath $TaskPath -TaskName "browser-$br" -Confirm:$false -ErrorAction SilentlyContinue
          }
          Evid 'L3' "app-side bridge.hello browser is not observable from outside (no app log); proxy = the browser in the bridge's parent chain"
          $vals = @($results.Values)
          if ($vals -contains 'died') { Step 'L3c' 'FAIL' "bridge exited within 10 s: $(($results.GetEnumerator() | ForEach-Object { "$($_.Key)=$($_.Value)" }) -join ' ')" }
          elseif (@($vals | Where-Object { $_ -ne 'alive' }).Count -eq 0) { Step 'L3c' 'PASS' 'Chrome and Edge each hold a live bridge >= 10 s' }
          else { Step 'L3c' 'HUMAN' "--load-extension not honoured ($(($results.GetEnumerator() | ForEach-Object { "$($_.Key)=$($_.Value)" }) -join ' ')): B loads the extension unpacked once" }
        }
      }
      if (Want 'L4') {
        $expect = "vn.frt.raicowork.native.$UserSid"
        Evid 'L4' "pipes: $($pipe -join ',')"
        if (-not $pipe -or $pipe -notcontains $expect) { Step 'L4' 'FAIL' "pipe $expect not listed" } else {
          $client = New-Object System.IO.Pipes.NamedPipeClientStream('.', $expect, [System.IO.Pipes.PipeDirection]::InOut)
          try {
            $client.Connect(5000)
            $sec = $client.GetAccessControl()
            $rules = @($sec.GetAccessRules($true, $true, [System.Security.Principal.SecurityIdentifier]))
            Evid 'L4' "sddl=$($sec.GetSecurityDescriptorSddlForm([System.Security.AccessControl.AccessControlSections]::Access))"
            $rules | ForEach-Object { Evid 'L4' "ace $($_.AccessControlType) $($_.IdentityReference.Value) $($_.PipeAccessRights) inherited=$($_.IsInherited)" }
            if ($rules.Count -eq 1 -and $rules[0].IdentityReference.Value -eq $UserSid -and $rules[0].AccessControlType -eq 'Allow') { Step 'L4' 'PASS' "1 ACE, Allow, SID $UserSid" }
            else { Step 'L4' 'FAIL' "$($rules.Count) ACE(s), expected exactly 1 for $UserSid" }
          } catch { Evid 'L4' "$($_.Exception.Message)"; Step 'L4' 'FAIL' 'could not open/read the pipe DACL' }
          finally { $client.Dispose() }
        }
      }
      if (Want 'R6') {
        $before = @(Get-Apps)
        Start-Interactive 'deeplink' $script:Install.Exe '"rai-cowork://record?x=1"'
        Start-Sleep -Seconds 5
        $after = @(Get-Apps)
        Evid 'R6' "app processes before=$(($before | ForEach-Object Id) -join ',') after 5 s=$(($after | ForEach-Object Id) -join ',')"
        if ($before.Count -eq 1 -and $after.Count -eq 1 -and $after[0].Id -eq $before[0].Id) { Step 'R6' 'PASS' 'second launch with a deep link folded into the running instance' }
        else { Step 'R6' 'FAIL' 'single instance not kept' }
      }
    }
  }
}

if (Want 'L5') {
  Evid 'L5' "needs a logged-in session against a live core: ci = HUMAN login (client rai-cowork on realm ain-dev); local = kind with the agentos.test issuer (AD-3) + L0"
  Step 'L5' 'BLOCKED' 'record/replay smoke needs a HUMAN login (ci) / AD-3+L0 (local)'
}

if (Want 'L6') {
  $url = "$CoreBaseUrl/healthz"
  $ok = $false
  try { $r = Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 15; Evid 'L6' "GET $url (no credentials) -> $($r.StatusCode) $($r.Headers['Content-Type'])"; $ok = $r.StatusCode -eq 200 }
  catch { Evid 'L6' "GET $url -> $($_.Exception.GetType().Name): $($_.Exception.Message)" }
  $is = Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings'
  $dcs = (Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings\Connections' -ErrorAction SilentlyContinue).DefaultConnectionSettings
  $auto = if ($dcs) { [bool]($dcs[8] -band 0x08) } else { 'unknown' }
  $pac = if ($is.PSObject.Properties.Name -contains 'AutoConfigURL') { $is.AutoConfigURL } else { 'none' }
  $static = if ($is.PSObject.Properties.Name -contains 'ProxyServer') { $is.ProxyServer } else { 'none' }
  Evid 'L6' "proxy: auto_detect=$auto pac=$pac static_enabled=$($is.ProxyEnable) static=$static winhttp=$((netsh winhttp show proxy | Out-String).Trim() -replace '\s+', ' ')"
  if (-not $ok) { Step 'L6' 'FAIL' "TLS/health to $url via the system store failed" }
  else { Step 'L6' 'BLOCKED' 'TLS via system store OK; login + Credential Manager round-trip need a HUMAN login; no real proxy here' }
}

# --- L8: clean uninstall ---------------------------------------------------------
if (Want 'L8') {
  if (-not $script:Install) { Step 'L8' 'BLOCKED' 'Cowork not installed' } else {
    Stop-App
    $dir = $script:Install.Dir
    $p = Start-Process -FilePath $script:Install.Uninstall -ArgumentList '/S' -Wait -PassThru
    # The NSIS uninstaller re-launches itself from %TEMP% and returns at once.
    $gone = Wait-Until 90 { (-not (Find-Install)) -and -not (Test-Path -LiteralPath $dir) }
    $keys = @(Read-HostKeys); $ext = @(Read-ExternalKeys)
    $manifests = @("$env:LOCALAPPDATA\$Product\native-messaging", "$env:ProgramData\$Product\native-messaging") |
      Where-Object { Test-Path $_ } | ForEach-Object { Get-ChildItem $_ -Filter '*.json' }
    Evid 'L8' "uninstall exit=$($p.ExitCode) entry_gone=$(-not (Find-Install)) dir_gone=$(-not (Test-Path -LiteralPath $dir)) host_keys=$($keys.Count) external_keys=$($ext.Count) manifests=$(@($manifests).Count) cowork_procs=$(@(Get-Cowork).Count)"
    $keys | ForEach-Object { Evid 'L8' "left: $($_.Key)" }
    if ($p.ExitCode -eq 0 -and $gone -and $keys.Count -eq 0 -and $ext.Count -eq 0 -and @($manifests).Count -eq 0) { $script:Install = $null; Step 'L8' 'PASS' '0 host keys (HKCU+HKLM), 0 external-extension keys, 0 manifests, install dir gone' }
    else { Step 'L8' 'FAIL' 'uninstall left traces' }
  }
}

if (Want 'L9') {
  $l0 = $false
  try { $l0 = (Invoke-WebRequest -Uri "$LocalBaseUrl/healthz" -UseBasicParsing -TimeoutSec 10).StatusCode -eq 200 } catch { Evid 'L9' "L0 precondition: $($_.Exception.Message)" }
  if (-not $l0) { Step 'L9' 'BLOCKED' 'L0 not met (AD-3 issuer on kind + HUMAN CA/hosts); local build not started' }
  elseif (-not $SourceDir -or -not $SandboxIngress) { Step 'L9' 'BLOCKED' 'pass -SourceDir and -SandboxIngress <Mac IP>:8443 to build the local channel' }
  else {
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $SourceDir 'scripts\cowork\build-windows.ps1') -Channel local -Unsigned -SandboxIngress $SandboxIngress | Out-Host
    if ($LASTEXITCODE -ne 0) { Step 'L9' 'FAIL' "local build exit $LASTEXITCODE" }
    else { Step 'L9' 'HUMAN' 'local build OK; B installs it, logs in (PKCE, agentos.test) in Chrome + Edge, links the machine, runs L5 on kind' }
  }
}

# --- L10: cleanup ----------------------------------------------------------------
if (Want 'L10') {
  Stop-LaneBrowsers
  Stop-App
  Get-ScheduledTask -TaskPath $TaskPath -ErrorAction SilentlyContinue | ForEach-Object {
    Stop-ScheduledTask -TaskPath $TaskPath -TaskName $_.TaskName -ErrorAction SilentlyContinue
    Unregister-ScheduledTask -TaskPath $TaskPath -TaskName $_.TaskName -Confirm:$false }
  # The (now empty) \cw-lane\ task folder itself: only the COM API deletes folders.
  $sched = New-Object -ComObject Schedule.Service
  $sched.Connect()
  $notFound = -2147024894  # 0x80070002: the folder is already gone
  $folder = $true
  try { $sched.GetFolder($TaskPath.TrimEnd('\')) | Out-Null }
  catch { if ($_.Exception.HResult -ne $notFound -and $_.Exception.InnerException.HResult -ne $notFound) { throw }; $folder = $false }
  if ($folder) { $sched.GetFolder('\').DeleteFolder($TaskPath.Trim('\'), 0) }
  $folderLeft = $true
  try { $sched.GetFolder($TaskPath.TrimEnd('\')) | Out-Null } catch { $folderLeft = $false }
  Get-ChildItem $LaneDir -Directory -ErrorAction SilentlyContinue | Where-Object { $_.Name -like 'profile-*' -or $_.Name -eq 'host' } |
    ForEach-Object { Remove-Item -Recurse -Force -LiteralPath $_.FullName -ErrorAction SilentlyContinue }
  Get-ChildItem $LaneDir -File -Filter 'launch-*.cmd' -ErrorAction SilentlyContinue | Remove-Item -Force -ErrorAction SilentlyContinue
  $tasks = @(Get-ScheduledTask -TaskPath $TaskPath -ErrorAction SilentlyContinue).Count
  $profiles = @(Get-ChildItem $LaneDir -Directory -Filter 'profile-*' -ErrorAction SilentlyContinue).Count
  $laneProcs = @(Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like "*$LaneDir\profile-*" }).Count
  $ca = @(Get-ChildItem Cert:\CurrentUser\Root | Where-Object { $_.Subject -like '*AgentOS local sandbox CA*' }).Count
  $hosts = @(Select-String -Path "$env:SystemRoot\System32\drivers\etc\hosts" -Pattern '^\s*[^#].*agentos\.test' -ErrorAction SilentlyContinue).Count
  Evid 'L10' "lane tasks=$tasks task_folder_left=$folderLeft profiles=$profiles lane_browser_procs=$laneProcs cowork_procs=$(@(Get-Cowork).Count) installed=$([bool](Find-Install))"
  Evid 'L10' "read-only: CurrentUser\Root local CA=$ca hosts agentos.test lines=$hosts (B decides keep/remove)"
  if ($tasks -eq 0 -and -not $folderLeft -and $profiles -eq 0 -and $laneProcs -eq 0) { Step 'L10' 'PASS' 'lane tasks, throwaway profiles and lane processes removed' }
  else { Step 'L10' 'FAIL' 'lane leftovers remain' }
}

if ($script:Failed) { exit 1 }
exit 0
