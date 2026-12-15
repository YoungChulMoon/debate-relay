#!/bin/sh
# debate-relay 엔진 실행 (Mac·Linux). Windows 는 run.ps1
cd "$(dirname "$0")" && exec python3 engine/relay.py "$@"
