"""debate-relay 설치 도우미 (Windows · Mac · Linux 공용, 표준 라이브러리만).

  python install.py                      점검 → config.toml 만들기 → Claude Code 플러그인 설치
  python install.py --repo o/r --workdir 경로 --no-plugins

로그인(gh, Claude Code, Gemini agy)은 각자 직접 해야 한다. 이 스크립트는 agy 를 실행하지 않는다(약관: README).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "engine"))


def fill_config(text: str, repo: str, workdir: str) -> str:
    """config.example.toml 의 repo·workdir 줄만 바꾼다(주석은 유지)."""
    text = re.sub(r'^repo = "[^"]*"', f'repo = "{repo}"', text, count=1, flags=re.M)
    return re.sub(r'^workdir = "[^"]*"', f'workdir = "{Path(workdir).as_posix()}"', text, count=1, flags=re.M)


def valid_repo(repo: str) -> bool:
    return bool(re.fullmatch(r"[\w.-]+/[\w.-]+", repo))


def tool(cmd: str) -> str | None:
    """실행 파일 경로. 없으면 None."""
    p = os.path.expandvars(cmd)
    if os.path.isabs(p):
        return p if os.path.isfile(p) else None
    return shutil.which(p)


def run(argv: list[str]) -> tuple[int, str]:
    try:
        r = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           stdin=subprocess.DEVNULL, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, str(e)
    return r.returncode, (r.stdout + r.stderr).strip()


def check() -> tuple[list[str], str | None]:
    """빠진 것 목록과 claude 실행 파일 경로."""
    from relay import default_cmd  # 3.11 이상 확인 뒤에 읽는다 (tomllib)

    missing = []
    gh = tool("gh")
    if not gh:
        missing.append("GitHub CLI `gh` 없음 → https://cli.github.com/")
    elif run([gh, "auth", "status"])[0] != 0:
        missing.append("`gh` 로그인 안 됨 → gh auth login")
    claude = tool(default_cmd("claude"))
    if not claude:
        missing.append(f"Claude Code CLI 없음({default_cmd('claude')}) → https://claude.com/claude-code (설치 뒤 claude 로 로그인)")
    if not tool(default_cmd("gemini")):
        missing.append(f"Gemini Antigravity CLI `agy` 없음({default_cmd('gemini')}) → 설치 뒤 자기 Google 구독으로 로그인")
    return missing, claude


def make_config(repo: str | None, workdir: str | None) -> None:
    cfg = ROOT / "config.toml"
    if cfg.exists():
        print(f"- config.toml 있음 (그대로 둠): {cfg}")
        return
    while not (repo and valid_repo(repo)):
        repo = input("토론할 GitHub 저장소 (owner/repo): ").strip()
    while not (workdir and (Path(workdir).expanduser() / ".git").exists()):
        if workdir:
            print(f"  {workdir} 는 git 저장소가 아닙니다. 그 저장소를 먼저 clone 하세요.")
        workdir = input("그 저장소의 로컬 사본 경로: ").strip()
    text = (ROOT / "config.example.toml").read_text(encoding="utf-8")
    cfg.write_text(fill_config(text, repo, str(Path(workdir).expanduser())), encoding="utf-8", newline="\n")
    print(f"- config.toml 만듦: {cfg}")


def install_plugins(claude: str, scope: str) -> bool:
    market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))["name"]
    steps = [[claude, "plugin", "marketplace", "add", str(ROOT), "--scope", scope]]
    steps += [[claude, "plugin", "install", f"{p}@{market}", "--scope", scope] for p in ("debate-relay", "debate-board")]
    for argv in steps:
        code, out = run(argv)
        print(f"- {' '.join(argv[1:])}: {'완료' if code == 0 else '실패'}")
        if code != 0 and "already" not in out.lower():
            print("  " + out[-400:].replace("\n", "\n  "))
            return False
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description="debate-relay 설치 도우미")
    ap.add_argument("--repo", help="토론할 GitHub 저장소 owner/repo")
    ap.add_argument("--workdir", help="그 저장소의 로컬 사본 경로")
    ap.add_argument("--scope", default="user", choices=["user", "project", "local"], help="플러그인 설치 범위")
    ap.add_argument("--no-plugins", action="store_true", help="Claude Code 플러그인은 설치하지 않음")
    args = ap.parse_args()

    if sys.version_info < (3, 11):
        print(f"Python 3.11 이상이 필요합니다(지금 {sys.version.split()[0]}). Mac 은 brew install python 뒤 python3 install.py")
        return 1
    print("1) 필요한 도구 점검")
    missing, claude = check()
    for m in missing:
        print(f"  ✗ {m}")
    if not missing:
        print("  ✓ gh(로그인), claude, agy 확인")

    print("2) 설정 파일")
    make_config(args.repo, args.workdir)

    ok = True
    if not args.no_plugins:
        print("3) Claude Code 플러그인")
        if claude:
            ok = install_plugins(claude, args.scope)
        else:
            print("  claude 가 없어 건너뜀. 설치 뒤 다시 실행하세요.")
            ok = False

    run_cmd = r".\run.ps1" if os.name == "nt" else "./run.sh"
    print(f"\n다음: {run_cmd} --once --dry-run 으로 점검한 뒤 {run_cmd} 로 상시 실행.")
    if missing or not ok:
        print("위 ✗ 항목을 해결한 뒤 이 스크립트를 다시 실행하면 됩니다(이미 된 단계는 건너뜀).")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
