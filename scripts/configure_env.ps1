<#
.SYNOPSIS
  Writes the two personal settings FinIntel needs into .env, so you never edit quotes by hand.

.DESCRIPTION
  Asks for:
    1) your contact email   -> SEC_USER_AGENT="FinIntel research project <email>"
       (SEC requires automated clients to declare a contact; it is sent only to sec.gov)
    2) your Anthropic API key (optional, input hidden) -> ANTHROPIC_API_KEY=<key>
  Existing SEC_USER_AGENT / ANTHROPIC_API_KEY lines are replaced, other settings are kept.
  .env is git-ignored and never committed.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\configure_env.ps1
#>
param(
    [string]$EnvFile = (Join-Path $PSScriptRoot "..\.env"),
    # For automated tests only. Interactive use: leave these empty and answer the prompts.
    [string]$Email = "",
    [string]$ApiKey = "",
    [switch]$SkipKey
)

$EnvFile = [System.IO.Path]::GetFullPath($EnvFile)
if (-not (Test-Path $EnvFile)) {
    Copy-Item (Join-Path $PSScriptRoot "..\.env.example") $EnvFile
}
Write-Host ""
Write-Host "FinIntel settings file: $EnvFile" -ForegroundColor Cyan
Write-Host ""

if (-not $Email) {
    $Email = Read-Host "1) Type your contact email for SEC (just the address, e.g. jane.doe@umich.edu)"
}
$Email = $Email.Trim().Trim('"').Trim("'")
if ($Email -notmatch '^[^@\s"]+@[^@\s"]+\.[^@\s"]+$') {
    Write-Host "That does not look like an email address. Nothing was written." -ForegroundColor Red
    exit 1
}

$key = $ApiKey
if (-not $key -and -not $SkipKey) {
    $secure = Read-Host "2) Paste your Anthropic API key (starts with sk-ant-; input is hidden; press Enter to skip)" -AsSecureString
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try { $key = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr) }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
}
$key = $key.Trim().Trim('"').Trim("'")
if ($key -and $key -notmatch '^sk-ant-') {
    Write-Host "Warning: the key does not start with 'sk-ant-'. It was saved anyway; check it if Claude calls fail." -ForegroundColor Yellow
}

$lines = @(Get-Content $EnvFile | Where-Object {
    $_ -notmatch '^\s*#?\s*SEC_USER_AGENT\s*=' -and (-not $key -or $_ -notmatch '^\s*#?\s*ANTHROPIC_API_KEY\s*=')
})
$lines += 'SEC_USER_AGENT="FinIntel research project ' + $Email + '"'
if ($key) { $lines += 'ANTHROPIC_API_KEY=' + $key }
Set-Content -Path $EnvFile -Value $lines -Encoding ASCII

Write-Host ""
Write-Host "Saved:" -ForegroundColor Green
Write-Host "  SEC_USER_AGENT     set (FinIntel research project <your email>)"
if ($key) { Write-Host "  ANTHROPIC_API_KEY  set (not shown)" } else { Write-Host "  ANTHROPIC_API_KEY  skipped" }
Write-Host ""
