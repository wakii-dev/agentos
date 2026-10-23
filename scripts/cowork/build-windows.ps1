<#
.SYNOPSIS
  Reproducible Windows build of RAI Cowork: clean tree -> NSIS -setup.exe.

.DESCRIPTION
  Spec docs/specs/cowork-windows.html R-5, Design 6 (T-12). Windows PowerShell 5.1.

  Steps: preflight (named failures) -> signing gate -> npm ci (services/ui-v2,
  apps/cowork, apps/cowork-extension) -> `tauri build --bundles nsis` (release)
  for the given release channel -> SHA-256 + Get-AuthenticodeSignature -> a JSON
  manifest next to the installer, consumed by scripts/cowork-release.sh
  (--windows-artifact). The updater (minisign) signature is NOT made here: it
  covers the final bytes, so it happens after Authenticode, on the release
  machine (tauri.windows.conf.json keeps createUpdaterArtifacts=false). This
  script never reads an updater key.

  Authenticode (OQ-39: certificate deferred). tauri.windows.conf.json carries no
  signCommand, so a build signs nothing by default. When the environment
  variable COWORK_WINDOWS_SIGN_COMMAND is set (a command line containing %1,
  the file to sign - e.g. artifact-signing-cli / relic / signtool), it is
  passed to Tauri as bundle.windows.signCommand through --config, and Tauri
  signs the app exe and the installer with it. Channel rules:
    uat, prod  : a signer is required and the installer must verify as Valid;
                 -Unsigned is refused before anything is built.
    local, ci  : either a signer, or the explicit -Unsigned switch.

.PARAMETER Channel
  Release channel (apps/cowork/release-channels/<channel>.json): local|ci|uat|prod.
.PARAMETER Unsigned
  Build without Authenticode. Only valid for local and ci.
.PARAMETER SandboxIngress
  local only: IPv4:port of the kind ingress, compiled in as COWORK_SANDBOX_INGRESS.
.PARAMETER MutagenRoot
  Override of the Mutagen-synced tree the build refuses to touch (tests only).
  Default: any %USERPROFILE%\OneDrive*\Documents\workspaces.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts/cowork/build-windows.ps1 -Channel ci -Unsigned

.NOTES
  Where to build (spec R-14): the tree in C:\build\agentos-cowork\wt (pushed by
  scripts/cowork/win-remote.sh), CARGO_TARGET_DIR=C:\build\agentos-cowork\target.
  The OneDrive Documents\workspaces tree is synced two-way by Mutagen to the
  Mac; a build there would sync node_modules/target back. The script refuses
  (mutagen_tree_refused) when its own tree, the current directory or the
  target dir is inside it - before it runs or writes anything.

  Output: <target>\release\bundle\nsis\<productName>_<version>_x64-setup.exe and
  <same>.manifest.json. <target> = $env:CARGO_TARGET_DIR, else
  apps\cowork\src-tauri\target. Exit 0 = built; 1 = named failure on stderr.
#>
[CmdletBinding()]
param(
  [Parameter(Mandatory = $true)]
  [ValidateSet('local', 'ci', 'uat', 'prod')]
  [string]$Channel,
  [switch]$Unsigned,
  [string]$SandboxIngress = '',
  [string]$MutagenRoot = ''
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Fail([string]$Code, [string]$Message) {
  [Console]::Error.WriteLine("build-windows: ${Code}: $Message")
  exit 1
}

function Say([string]$Message) { Write-Host "==> $Message" }

# Native programs report through $LASTEXITCODE, not exceptions. Their stderr is
# progress output (npm, cargo), so it must not trip ErrorActionPreference=Stop.
function Invoke-Native([string]$Code, [scriptblock]$Command) {
  $saved = $ErrorActionPreference
  $ErrorActionPreference = 'Continue'
  try { & $Command | Out-Host } finally { $ErrorActionPreference = $saved }
  if ($LASTEXITCODE -ne 0) { Fail $Code "exit code $LASTEXITCODE" }
}

function Get-NativeOutput([scriptblock]$Command) {
  $saved = $ErrorActionPreference
  $ErrorActionPreference = 'Continue'
  try { return (& $Command 2>$null | Out-String).Trim() }
  catch { return '' }
  finally { $ErrorActionPreference = $saved }
}

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$AppDir = Join-Path $RepoRoot 'apps\cowork'
$TauriDir = Join-Path $AppDir 'src-tauri'
$targetDir = $env:CARGO_TARGET_DIR
if ([string]::IsNullOrWhiteSpace($targetDir)) { $targetDir = Join-Path $TauriDir 'target' }

# --- Mutagen guard (first: nothing has been written yet) -----------------------
# Path prefix test on the full (not necessarily existing) path; the default
# root pattern covers every OneDrive* folder of the current user.
if ($MutagenRoot) { $mutagenRe = '^' + [regex]::Escape($ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($MutagenRoot).TrimEnd('\')) + '\\' }
else { $mutagenRe = '^' + [regex]::Escape($env:USERPROFILE.TrimEnd('\')) + '\\OneDrive[^\\]*\\Documents\\workspaces\\' }
foreach ($check in @(@('script tree', $RepoRoot), @('working dir', $PWD.ProviderPath), @('CARGO_TARGET_DIR', $targetDir))) {
  $full = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($check[1]).TrimEnd('\') + '\'
  if ($full -match $mutagenRe) {
    Fail 'mutagen_tree_refused' "$($check[0]) '$($check[1])' is inside the Mutagen-synced tree; build in C:\build\agentos-cowork\wt with CARGO_TARGET_DIR=C:\build\agentos-cowork\target"
  }
}

# --- argument rules (before any tool runs) -----------------------------------
$SignCommand = [Environment]::GetEnvironmentVariable('COWORK_WINDOWS_SIGN_COMMAND')
$HasSigner = -not [string]::IsNullOrWhiteSpace($SignCommand)

if ($Channel -eq 'uat' -or $Channel -eq 'prod') {
  if ($Unsigned) {
    Fail 'authenticode_required' "channel $Channel never ships an unsigned installer; -Unsigned is only valid for local and ci (OQ-39)"
  }
  if (-not $HasSigner) {
    Fail 'authenticode_required' "channel $Channel needs COWORK_WINDOWS_SIGN_COMMAND (Authenticode signer, D-4)"
  }
}
if ($Unsigned -and $HasSigner) {
  Fail 'signing_mode_ambiguous' '-Unsigned was given but COWORK_WINDOWS_SIGN_COMMAND is set; choose one'
}
if (-not $Unsigned -and -not $HasSigner) {
  Fail 'authenticode_signer_missing' "no Authenticode signer configured (COWORK_WINDOWS_SIGN_COMMAND); pass -Unsigned to build channel $Channel unsigned"
}
if ($HasSigner -and $SignCommand -notmatch '%1') {
  Fail 'sign_command_invalid' 'COWORK_WINDOWS_SIGN_COMMAND must contain %1 (the file Tauri asks to sign)'
}
if ($SandboxIngress -ne '' -and $Channel -ne 'local') {
  Fail 'sandbox_ingress_local_only' "-SandboxIngress is only accepted for channel local (got $Channel)"
}

# --- preflight ----------------------------------------------------------------
Say "preflight (channel $Channel)"

$nodeVersion = Get-NativeOutput { node -v }
if ($nodeVersion -notmatch '^v24\.') {
  Fail 'toolchain_node' "Node 24.x required, found '$nodeVersion'"
}
if (-not (Get-Command npm.cmd -ErrorAction SilentlyContinue)) {
  Fail 'toolchain_npm' 'npm.cmd not found on PATH'
}

$toolchain = Get-NativeOutput { rustup show active-toolchain }
if ($toolchain -notmatch '-msvc') {
  Fail 'toolchain_rust_msvc' "active Rust toolchain must be *-msvc, found '$toolchain'"
}

$vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
if (-not (Test-Path -LiteralPath $vswhere)) {
  Fail 'toolchain_vswhere' "vswhere.exe not found at $vswhere (install VS 2022 Build Tools)"
}
$vsPath = Get-NativeOutput { & $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath }
if ([string]::IsNullOrWhiteSpace($vsPath)) {
  Fail 'toolchain_vc_tools' 'no Visual Studio installation with the VC x86/x64 tools (workload VCTools)'
}

# WebView2 Evergreen runtime: per-machine (WOW6432Node) or per-user client key, value pv.
$webview2Guid = '{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}'
$webview2 = ''
foreach ($key in @(
    "HKLM:\SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\$webview2Guid",
    "HKLM:\SOFTWARE\Microsoft\EdgeUpdate\Clients\$webview2Guid",
    "HKCU:\Software\Microsoft\EdgeUpdate\Clients\$webview2Guid")) {
  if (Test-Path -LiteralPath $key) {
    $pv = (Get-ItemProperty -LiteralPath $key -ErrorAction SilentlyContinue).pv
    if ($pv -and $pv -ne '0.0.0.0') { $webview2 = $pv; break }
  }
}
if ($webview2 -eq '') { Fail 'toolchain_webview2' 'WebView2 runtime not found in the registry' }

Write-Host "    node $nodeVersion | rust $toolchain | VC $vsPath | WebView2 $webview2"

# --- version + output paths -----------------------------------------------------
$conf = Get-Content -LiteralPath (Join-Path $TauriDir 'tauri.conf.json') -Raw | ConvertFrom-Json
$version = [string]$conf.version
$product = [string]$conf.productName
if ($version -notmatch '^\d+\.\d+\.\d+$') { Fail 'version_invalid' "tauri.conf.json version '$version' is not MAJOR.MINOR.PATCH" }

$nsisDir = Join-Path $targetDir 'release\bundle\nsis'
$setupName = "${product}_${version}_x64-setup.exe"
$setupPath = Join-Path $nsisDir $setupName
$manifestPath = "$setupPath.manifest.json"
# A file left by an earlier build must never be reported as this build's output.
foreach ($stale in @($setupPath, $manifestPath)) {
  if (Test-Path -LiteralPath $stale) { Remove-Item -LiteralPath $stale -Force }
}

# --- dependencies -------------------------------------------------------------
foreach ($dir in @('services\ui-v2', 'apps\cowork', 'apps\cowork-extension')) {
  Say "npm ci in $dir"
  Push-Location -LiteralPath (Join-Path $RepoRoot $dir)
  try { Invoke-Native "npm_ci_failed:$dir" { npm.cmd ci --no-audit --no-fund } }
  finally { Pop-Location }
}

# --- build ----------------------------------------------------------------------
$env:COWORK_RELEASE_CHANNEL = $Channel
if ($SandboxIngress -ne '') { $env:COWORK_SANDBOX_INGRESS = $SandboxIngress }

$buildArgs = @('tauri', 'build', '--bundles', 'nsis')
$overlay = $null
if ($HasSigner) {
  # Wiring of bundle.windows.signCommand: only present when a signer is
  # configured, so an unsigned build has nothing that could run a signer.
  $overlay = Join-Path ([IO.Path]::GetTempPath()) ("cowork-sign-" + [Guid]::NewGuid().ToString('N') + '.json')
  $json = @{ bundle = @{ windows = @{ signCommand = $SignCommand } } } | ConvertTo-Json -Depth 4
  [IO.File]::WriteAllText($overlay, $json, (New-Object Text.UTF8Encoding $false))
  $buildArgs += @('--config', $overlay)
}

Say "tauri build --bundles nsis (release, channel $Channel, $(if ($HasSigner) { 'Authenticode signer configured' } else { 'UNSIGNED' }))"
Push-Location -LiteralPath $AppDir
try { Invoke-Native 'tauri_build_failed' { npx.cmd @buildArgs } }
finally {
  Pop-Location
  if ($overlay -and (Test-Path -LiteralPath $overlay)) { Remove-Item -LiteralPath $overlay -Force }
}

if (-not (Test-Path -LiteralPath $setupPath)) {
  Fail 'artifact_missing' "expected installer not produced: $setupPath"
}

# --- result -------------------------------------------------------------------
$sha256 = (Get-FileHash -LiteralPath $setupPath -Algorithm SHA256).Hash.ToLowerInvariant()
$sig = Get-AuthenticodeSignature -LiteralPath $setupPath
$sigStatus = [string]$sig.Status
$signer = ''
if ($sig.SignerCertificate) { $signer = [string]$sig.SignerCertificate.Subject }

if ($HasSigner -and $sigStatus -ne 'Valid') {
  Fail 'authenticode_invalid' "signer ran but Get-AuthenticodeSignature reports '$sigStatus' for $setupName"
}

$manifest = [ordered]@{
  artifact    = $setupName
  version     = $version
  channel     = $Channel
  target      = 'windows-x86_64'
  sha256      = $sha256
  authenticode = [ordered]@{ status = $sigStatus; signer = $signer }
}
[IO.File]::WriteAllText($manifestPath, ($manifest | ConvertTo-Json -Depth 4), (New-Object Text.UTF8Encoding $false))

Write-Host ''
Write-Host "artifact:     $setupPath"
Write-Host "version:      $version"
Write-Host "channel:      $Channel"
Write-Host "sha256:       $sha256"
Write-Host "authenticode: $sigStatus$(if ($signer) { " ($signer)" })"
Write-Host "manifest:     $manifestPath"
exit 0
