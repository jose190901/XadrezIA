# Baixa o Stockfish 19 (Windows x86-64) para engines\stockfish
# Uso: powershell -ExecutionPolicy Bypass -File tools\baixar_stockfish.ps1
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$root = Split-Path -Parent $PSScriptRoot
$dest = Join-Path $root 'engines\stockfish'
New-Item -ItemType Directory -Force -Path $dest | Out-Null

$asset = 'stockfish-windows-x86-64-universal.zip'
$url = "https://github.com/official-stockfish/Stockfish/releases/download/sf_19/$asset"
$zip = Join-Path $env:TEMP $asset

Write-Host "Baixando $asset (~80 MB)..."
Invoke-WebRequest -Uri $url -OutFile $zip -Headers @{ 'User-Agent' = 'XadrezIA' }
Write-Host "Extraindo..."
$tmp = Join-Path $env:TEMP 'xa-sf-extract'
if (Test-Path $tmp) { Remove-Item -Recurse -Force $tmp }
Expand-Archive -Path $zip -DestinationPath $tmp -Force

$exe = Get-ChildItem -Path $tmp -Recurse -Filter 'stockfish*.exe' | Select-Object -First 1
if (-not $exe) { throw 'executavel do Stockfish nao encontrado no zip' }
Copy-Item $exe.FullName (Join-Path $dest $exe.Name) -Force
foreach ($doc in @('Copying.txt', 'README.md', 'AUTHORS')) {
  $d = Get-ChildItem -Path $tmp -Recurse -Filter $doc | Select-Object -First 1
  if ($d) { Copy-Item $d.FullName (Join-Path $dest $doc) -Force }
}
Remove-Item -Recurse -Force $tmp
Remove-Item -Force $zip
Write-Host ("Stockfish instalado em " + (Join-Path $dest $exe.Name))
