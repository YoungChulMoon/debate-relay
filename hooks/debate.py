"""debate-relay 플러그인 도우미: GitHub 라벨과 state.json만 다룬다 (agy·claude -p 호출 없음).

  python debate.py status              토론 이슈 현황
  python debate.py push N < 의견.txt    사람 코멘트 게시 (+ 판정 대기면 debate:more)
  python debate.py stop N              debate:human 으로 전환
  python debate.py hook                SessionStart 훅: 판정 대기 건수 알림
  python debate.py board               mod 패널용 JSON (이슈별 단계·요약·결정 필요)
  python debate.py thread N            mod 패널용 전체 본문 Markdown
  python debate.py statusmd            mod 패널용 현황판(docs/status.md, main)

엔진 위치: DEBATE_RELAY_HOME > 이 파일이 든 사본 > C:/dev/debate-relay.
폴더 마켓플레이스로 설치하면 플러그인은 사본 폴더에서 바로 돈다(2026-12-09 실측). 플러그인 캐시
(~/.claude/plugins/cache)에도 엔진·설정·state.json 복사본이 남지만 낡은 것이라 쓰지 않는다.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import subprocess
import sys
import urllib.parse
from pathlib import Path

FALLBACK_HOME = Path("C:/dev/debate-relay")


def resolve_home(env=os.environ, here: Path = Path(__file__).resolve().parent.parent,
                 cache: Path = Path.home() / ".claude" / "plugins" / "cache") -> Path:
    """프로젝트마다 사본 하나(단독 사용): 자기 사본의 엔진을 쓴다. 캐시 사본은 거부."""
    if env.get("DEBATE_RELAY_HOME"):
        return Path(env["DEBATE_RELAY_HOME"])
    in_cache = cache.resolve() in here.resolve().parents
    if not in_cache and (here / "engine" / "relay.py").exists():
        return here
    return FALLBACK_HOME


HOME = resolve_home()
sys.path.insert(0, str(HOME / "engine"))
try:
    import relay  # noqa: E402  엔진의 GH·라벨 상수·댓글 분류를 그대로 쓴다
except ImportError:
    if sys.argv[1:2] == ["hook"]:
        sys.exit(0)  # 엔진이 없는 PC에서도 세션 시작을 방해하지 않는다
    sys.exit(f"오류: {HOME / 'engine/relay.py'} 없음. config.example.toml 을 복사해 만들거나 DEBATE_RELAY_HOME 을 확인하세요.")

for s in (sys.stdout, sys.stderr):
    s.reconfigure(encoding="utf-8")  # 파이프 출력이 cp949로 깨지지 않게


def labels_of(gh: relay.GH, n: int) -> tuple[str, set[str]]:
    d = json.loads(gh._run(["issue", "view", str(n), "--json", "title,labels"]))
    return d["title"], {l["name"] for l in d["labels"]}


def phase(labels: set[str]) -> str:
    if relay.L_RUNNING in labels:
        return "실행 중"
    if relay.L_ERROR in labels:
        return "오류로 중단"
    rounds = sorted(int(m.group(1)) for l in labels if (m := relay.L_ROUND.match(l)))
    if rounds:
        return f"{rounds[0]}라운드 대기"
    if relay.L_MORE in labels:
        return "추가 라운드 대기"
    if relay.L_HUMAN in labels:
        return "판정 대기"
    return "시작 대기"


def engine_line() -> str:
    try:
        st = json.loads((HOME / "state.json").read_text(encoding="utf-8"))
        hb = dt.datetime.fromisoformat(st["engine"]["heartbeat"])
        age = (dt.datetime.now().astimezone() - hb).total_seconds()
    except (OSError, KeyError, ValueError):
        return "엔진: state.json 없음 (한 번도 안 돌았거나 위치가 다름)"
    alive = "동작 중" if age < 60 else f"멈춤 추정 (마지막 신호 {int(age // 60)}분 전)"
    line = f"엔진: {alive}"
    if st.get("last_error"):
        e = st["last_error"]
        line += f"\n최근 오류: {e.get('at')} #{e.get('issue', '-')} {str(e.get('detail'))[:200]}"
    return line


def live_jobs() -> dict:
    """엔진이 지금 돌리는 라운드: {"15": {"round", "template", "jobs": {"claude": "running|done|error"}}}.
    엔진 신호가 60초 넘게 끊겼으면 남은 기록은 믿지 않는다."""
    try:
        st = json.loads((HOME / "state.json").read_text(encoding="utf-8"))
        hb = dt.datetime.fromisoformat(st["engine"]["heartbeat"])
    except (OSError, KeyError, ValueError):
        return {}
    if (dt.datetime.now().astimezone() - hb).total_seconds() >= 60:
        return {}
    return {k: {"round": a.get("round", 0), "template": a.get("template", ""),
                "jobs": {m: j.get("status", "") for m, j in a.get("jobs", {}).items()}}
            for k, a in st.get("active", {}).items()}


def cmd_status(gh: relay.GH) -> str:
    issues = gh.list_debates()
    out = [engine_line(), f"토론 이슈 {len(issues)}건"]
    out += [f"- #{i['number']} {i['title']} — {phase(i['labels'])} ({i['url']})" for i in issues]
    return "\n".join(out)


def cmd_push(gh: relay.GH, n: int, body: str) -> str:
    body = body.strip()
    if not body:
        return "오류: 의견이 비어 있습니다."
    # 엔진은 [Claude…]/[Gemini…]/[중계…] 머리말이나 표식이 있으면 모델 댓글로 본다
    if relay.classify({"body": body})[0] != "human":
        return "오류: 의견이 `[Claude`·`[Gemini`·`[중계`로 시작하거나 엔진 표식을 포함하면 사람 코멘트로 인식되지 않습니다."
    title, labels = labels_of(gh, n)
    if relay.L_TRIGGER not in labels:
        return f"오류: #{n}은 토론 이슈(`debate` 라벨)가 아닙니다."
    gh.comment(n, body)  # 라벨보다 먼저: 엔진이 라벨을 보고 돌 때 코멘트가 이미 있어야 함
    p = phase(labels)
    if p == "판정 대기":
        gh.relabel(n, add=[relay.L_MORE])
        return f"#{n} 코멘트 게시 + `debate:more` → 엔진이 다음 라운드를 엽니다."
    if p == "오류로 중단":
        return f"#{n} 코멘트 게시. 오류로 멈춘 상태라 `debate:error`를 지워야 재개됩니다."
    return f"#{n} 코멘트 게시 ({p}). 다음 라운드 프롬프트에 사람 코멘트로 들어갑니다."


def cmd_stop(gh: relay.GH, n: int) -> str:
    title, labels = labels_of(gh, n)
    if relay.L_TRIGGER not in labels:
        return f"오류: #{n}은 토론 이슈(`debate` 라벨)가 아닙니다."
    if relay.L_RUNNING in labels:
        # 실행 중에 바꾸면 라운드 종료 시 엔진이 다음 라운드 라벨을 다시 붙인다
        return f"#{n}은 지금 라운드 실행 중입니다. 라운드가 끝난 뒤 다시 stop 하세요."
    if phase(labels) == "판정 대기":
        return f"#{n}은 이미 판정 대기입니다."
    # next_action 우선순위상 rN·more·error가 남아 있으면 human이 무시된다
    remove = sorted(l for l in labels if relay.L_ROUND.match(l) or l in (relay.L_MORE, relay.L_ERROR))
    gh.relabel(n, add=[relay.L_HUMAN], remove=remove)
    return f"#{n} → `debate:human` (제거: {', '.join(remove) or '없음'})"


def cmd_hook(gh: relay.GH) -> None:
    try:
        out = gh._run(["issue", "list", "--label", relay.L_HUMAN, "--state", "open",
                       "--json", "number,title", "--limit", "50"])
        waiting = json.loads(out or "[]")
    except Exception:  # noqa: BLE001  알림 실패로 세션 시작을 막지 않는다
        return
    if not waiting:
        return
    items = ", ".join(f"#{i['number']} {i['title']}" for i in waiting)
    msg = f"[debate-relay] 판정 대기 {len(waiting)}건: {items}"
    print(json.dumps({"systemMessage": msg, "hookSpecificOutput": {
        "hookEventName": "SessionStart", "additionalContext": msg + " (/debate-relay:debate read N 으로 요약)"}},
        ensure_ascii=False))


CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f﻿]")  # Markdown 요소는 탭·개행 외 제어 문자를 거부 (+BOM)


def clean(text: str) -> str:
    return CTRL.sub("", (text or "").replace("\r\n", "\n"))


def sections(body: str) -> list[list[str]]:
    """`### 소제목` 단위로 나눈다. 소제목이 없으면 본문 전체를 한 덩어리로."""
    body = clean(relay.strip_marker(body))
    parts = re.split(r"^###\s+(.+)$", body, flags=re.M)
    if len(parts) == 1:
        return [["본문", body.strip()]]
    return [[parts[i].strip(), parts[i + 1].strip()] for i in range(1, len(parts), 2)]


def summarize(issue: dict) -> dict:
    # 모델별 가장 최근 댓글: 엔진 표식의 라운드 우선, 표식 없는 엔진 이전 댓글(#1~#9)은 순서로
    latest: dict[str, tuple[tuple[int, int], str]] = {}
    decided = issue.get("state") == "CLOSED"
    for idx, c in enumerate(issue["comments"]):
        kind, rnd, model = relay.classify(c)
        if kind == "human" and (c.get("body") or "").lstrip().startswith("[결정]"):
            decided = True
        if kind == "model" and model in ("claude", "gemini") and (rnd or 0, idx) > latest.get(model, ((-1, -1), ""))[0]:
            latest[model] = ((rnd or 0, idx), c["body"])
        if kind == "model" and model == "final" and (rnd or 0, idx) > latest.get(model, ((-1, -1), ""))[0]:
            latest[model] = ((rnd or 0, idx), c["body"])
    final = latest.pop("final", None)
    models = {m: {"round": k[0], "sections": sections(b)} for m, (k, b) in latest.items()}
    if final and final[0][0] >= max((v["round"] for v in models.values()), default=0):
        # 마지막 라운드 뒤 결론(ADR-0005)이 있으면 그 「… 결정 필요」만 쓴다
        decisions = [{"model": "final", "round": final[0][0], "text": t}
                     for h, t in sections(final[1]) if "결정" in h]
    else:
        decisions = [{"model": m, "round": v["round"], "text": t}
                     for m, v in models.items() for h, t in v["sections"] if "결정" in h]
    labels = {l["name"] for l in issue["labels"]}
    if decided:
        p = "결정됨"
    elif relay.L_TRIGGER in labels:
        p = phase(labels)
    else:  # 엔진 밖 이슈: 라벨로는 단계를 모른다
        p = "수동 진행" if models else "토론 전"
    return {"number": issue["number"], "title": issue["title"], "url": issue["url"],
            "phase": p, "isDecided": decided,
            "round": relay.last_round(issue), "models": models, "decisions": decisions}


def cmd_board(gh: relay.GH) -> str:
    found: dict[int, dict] = {}
    for label in (relay.L_TRIGGER, "open-question"):  # gh 의 --label 여러 개는 AND 라 따로 조회
        out = gh._run(["issue", "list", "--label", label, "--state", "all", "--json",
                       "number,title,state,labels,url,comments", "--limit", "100"])
        found.update({i["number"]: i for i in json.loads(out or "[]")})
    issues = [summarize(found[n]) for n in sorted(found, reverse=True)]
    return json.dumps({"engine": engine_line(), "fetchedAt": relay.now(), "issues": issues,
                       "live": live_jobs()},
                      ensure_ascii=False)


def cmd_thread(gh: relay.GH, n: int) -> str:
    issue = gh.view(n)
    return clean(relay.render_thread(issue, max_chars=90_000))  # 한 그림 10만 자 제한 아래로


STATUS_PATH = "docs/status.md"


def link_to_github(md: str, repo: str) -> str:
    """현황판의 상대 링크(decisions/…)를 GitHub 주소로: Markdown 요소는 https 링크만 누를 수 있다."""
    base = f"https://github.com/{repo}/blob/main/{STATUS_PATH.rsplit('/', 1)[0]}/"
    return re.sub(r"\]\((?!https?:|#)([^)\s]+)\)",
                  lambda m: f"]({base}{urllib.parse.quote(m.group(1))})", md)


def cmd_statusmd(repo: str) -> str:
    # gh api 는 -R 을 받지 않아 GH 래퍼 대신 직접 부른다 (읽기 전용)
    r = subprocess.run(["gh", "api", f"repos/{repo}/contents/{STATUS_PATH}",
                        "-H", "Accept: application/vnd.github.raw"],
                       capture_output=True, stdin=subprocess.DEVNULL)
    if r.returncode != 0:
        err = r.stderr.decode("utf-8", "replace")
        if "404" in err:
            return f"_`{STATUS_PATH}`이 아직 {repo} main에 없습니다._"
        raise RuntimeError(f"현황판 조회 실패: {err.strip()[:300]}")
    return clean(link_to_github(r.stdout.decode("utf-8", "replace"), repo))


def main(argv: list[str]) -> int:
    dry = "--dry-run" in argv
    argv = [a for a in argv if a != "--dry-run"]
    if not argv:
        print(__doc__)
        return 2
    try:
        cfg = relay.load_config(HOME / "config.toml")
    except OSError:
        if argv[0] == "hook":
            return 0
        print(f"오류: {HOME / 'config.toml'} 없음. config.example.toml 을 복사해 만들거나 DEBATE_RELAY_HOME 을 확인하세요.")
        return 1
    gh = relay.GH(cfg["repo"], dry_run=dry)
    cmd = argv[0]
    if cmd == "hook":
        cmd_hook(gh)
        return 0
    if cmd == "status":
        print(cmd_status(gh))
    elif cmd == "push" and len(argv) == 2:
        print(cmd_push(gh, int(argv[1]), sys.stdin.buffer.read().decode("utf-8-sig")))
    elif cmd == "board":
        print(cmd_board(gh))
    elif cmd == "thread" and len(argv) == 2:
        print(cmd_thread(gh, int(argv[1])))
    elif cmd == "statusmd":
        print(cmd_statusmd(cfg["repo"]))
    elif cmd == "stop" and len(argv) == 2:
        print(cmd_stop(gh, int(argv[1])))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
