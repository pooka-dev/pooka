# Install a POOKA chat runner with its vendor's official installer.
# Usage: powershell -NoProfile -ExecutionPolicy Bypass -File install-runner.ps1 -Runner claude|codex|agy
param(
  [Parameter(Mandatory = $true)]
  [ValidateSet("claude", "codex", "agy")]
  [string]$Runner
)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$spec = @{
  claude = @{ Name = "Claude Code"; Url = "https://claude.ai/install.ps1"; Bin = "claude" }
  codex = @{ Name = "Codex CLI"; Url = "https://chatgpt.com/codex/install.ps1"; Bin = "codex" }
  agy = @{ Name = "Antigravity CLI"; Url = "https://antigravity.google/cli/install.ps1"; Bin = "agy" }
}[$Runner]

Write-Host "POOKA · $($spec.Name) 설치"
Write-Host ""
Write-Host "공식 설치 명령을 실행합니다. 관리자 권한은 필요하지 않습니다."
Write-Host "  irm $($spec.Url) | iex"
Write-Host ""
Read-Host "계속하려면 Enter, 취소하려면 Ctrl+C를 누르세요" | Out-Null

Invoke-RestMethod -Uri $spec.Url | Invoke-Expression

# Installers add their folder to the user PATH; read it again for this window.
$env:Path = [Environment]::GetEnvironmentVariable("Path", "User") + ";" + [Environment]::GetEnvironmentVariable("Path", "Machine")
Write-Host ""
$found = Get-Command $spec.Bin -ErrorAction SilentlyContinue
if ($found) {
  $version = (& $found.Source --version 2>$null | Select-Object -First 1)
  Write-Host "$($spec.Name) $version 설치를 확인했습니다."
  Write-Host "이 창을 닫고 POOKA로 돌아가세요. POOKA가 자동으로 다시 점검합니다."
} else {
  Write-Host "설치는 끝났지만 $($spec.Bin) 명령을 찾지 못했습니다. 새 터미널에서 '$($spec.Bin) --version'을 확인한 뒤"
  Write-Host "POOKA에서 다시 점검을 누르세요."
}
