# debate-relay 엔진 실행 (콘솔에 로그 표시)
$ErrorActionPreference = "Stop"
$env:PYTHONUTF8 = "1"
Set-Location $PSScriptRoot
python engine\relay.py @args
