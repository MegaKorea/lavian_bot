<#
.SYNOPSIS
  LAVIAN-BOT agent-team control plane for Windows (replaces the tmux Makefile).
.EXAMPLE
  .\scripts\team.ps1 start        # new Claude session, auto-runs /start-session
  .\scripts\team.ps1 resume       # continue the last Claude session
  .\scripts\team.ps1 feature "users can schedule reminders"
  .\scripts\team.ps1 status       # spec status + lint + git status of every tier
  .\scripts\team.ps1 sync         # ff-only pull super-repo + submodule update
  .\scripts\team.ps1 checkout main
#>
param(
  [Parameter(Position = 0)][ValidateSet('start', 'resume', 'feature', 'status', 'sync', 'checkout', 'lint', 'help')]
  [string]$Command = 'help',
  [Parameter(Position = 1, ValueFromRemainingArguments = $true)][string[]]$Rest
)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Push-Location $Root
try {
  switch ($Command) {
    'start'    { claude '/start-session' }
    'resume'   { claude --continue }
    'feature'  { if (-not $Rest) { throw 'usage: team.ps1 feature "<description>"' }; claude "/feature $($Rest -join ' ')" }
    'status'   { node scripts/spec.mjs status; Write-Host ''; node scripts/tier.mjs status }
    'lint'     { node scripts/spec.mjs lint }
    'sync'     { node scripts/tier.mjs sync }
    'checkout' { $b = if ($Rest) { $Rest[0] } else { 'main' }; node scripts/tier.mjs checkout $b }
    default    { Get-Help $PSCommandPath -Examples }
  }
} finally { Pop-Location }
