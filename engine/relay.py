"""debate-relay 엔진: GitHub 이슈 라벨을 순번표로 삼아 Claude·Gemini 기획 토론을 중계한다.

- 감시: gh CLI로 `debate` 라벨 이슈를 주기적으로 확인 (LLM 토큰 0)
- 실행: claude -p / agy -p 를 이 스크립트가 직접 호출 (두 모델은 서로를 부르지 않음)
- 기록: 모델 답변은 엔진이 헤더를 붙여 이슈 댓글로 올림 (모델은 읽기 전용)
- 상태: state.json 에 엔진 상태를 기록 (대시보드 mod가 읽음)
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import tomllib
import traceback
from pathlib import Path

VERSION = "0.1.0"
ROOT = Path(__file__).resolve().parent.parent
RUNS = ROOT / "runs"
PROMPTS = ROOT / "prompts"

L_TRIGGER = "debate"
L_RUNNING = "debate:running"
L_HUMAN = "debate:human"
L_MORE = "debate:more"
L_ERROR = "debate:error"
L_ROUND = re.compile(r"^debate:r(\d+)$")

MARKER = re.compile(r"<!--\s*debate-relay round=(\d+) model=(\w+)\s*-->")
MODEL_HEADER = re.compile(r"^\s*\[(Claude|Gemini|중계)")
NAMES = {"claude": "Claude", "gemini": "Gemini"}
OTHER = {"claude": "gemini", "gemini": "claude"}
QUOTA_HINTS = ("quota", "rate limit", "usage limit", "resource_exhausted", "429", "한도")

LABEL_DEFS = {
    L_TRIGGER: ("5319E7", "debate-relay: 토론 대상"),
    L_RUNNING: ("FBCA04", "debate-relay: 모델 실행 중"),
    L_HUMAN: ("D93F0B", "debate-relay: 판정 대기"),
    L_MORE: ("0E8A16", "debate-relay: 한 라운드 더"),
    L_ERROR: ("B60205", "debate-relay: 오류로 중단"),
}


def now() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def log(msg: str) -> None:
    print(f"[{dt.datetime.now():%H:%M:%S}] {msg}", flush=True)


# ---------------------------------------------------------------- 설정 / 상태
def load_config(path: Path) -> dict:
    # 메모장 등이 붙이는 BOM 허용
    cfg = tomllib.loads(path.read_text(encoding="utf-8-sig"))
    for key in ("claude", "gemini"):
        cmd = cfg[key].get("cmd") or default_cmd(key)
        cfg[key]["cmd"] = os.path.normpath(os.path.expanduser(os.path.expandvars(cmd)))
    cfg["workdir"] = os.path.normpath(os.path.expanduser(os.path.expandvars(cfg["workdir"])))
    return cfg


def default_cmd(key: str, windows: bool = os.name == "nt") -> str:
    """config 의 cmd 가 비었을 때. Windows 는 PATH 의 claude 가 데스크톱 앱이라 npm 경로를 고정한다."""
    if windows:
        return {"claude": "%APPDATA%/npm/claude.cmd", "gemini": "%LOCALAPPDATA%/agy/bin/agy.exe"}[key]
    name = {"claude": "claude", "gemini": "agy"}[key]
    return shutil.which(name) or name


class State:
    """대시보드용 state.json. 원자적으로 기록한다."""

    def __init__(self, path: Path):
        self.path = path
        self.lock = threading.Lock()
        self.data = {
            "engine": {"version": VERSION, "pid": os.getpid(), "started_at": now(),
                       "heartbeat": now(), "status": "idle"},
            "active": {}, "awaiting_human": [], "today": {}, "last_error": None, "history": [],
        }
        self.save()

    def save(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
        # Windows: 다른 프로세스(보드 도우미·백신)가 state.json을 여는 순간엔 교체가 거부된다
        for i in range(5):
            try:
                os.replace(tmp, self.path)
                return
            except PermissionError:
                time.sleep(0.1 * (i + 1))
        log("state.json 저장 실패(파일 잠김) — 다음 저장 때 다시 씀")  # 표시용이라 엔진은 계속

    def update(self, fn) -> None:
        with self.lock:
            fn(self.data)
            self.data["engine"]["heartbeat"] = now()
            self.save()

    def event(self, kind: str, issue: int | None, text: str) -> None:
        def f(d):
            d["history"] = ([{"at": now(), "kind": kind, "issue": issue, "text": text}]
                            + d["history"])[:30]
        self.update(f)

    def count_run(self, model: str) -> None:
        def f(d):
            day = dt.date.today().isoformat()
            if d["today"].get("date") != day:
                d["today"] = {"date": day, "claude_runs": 0, "gemini_runs": 0}
            d["today"][f"{model}_runs"] += 1
        self.update(f)


# ---------------------------------------------------------------- GitHub (gh CLI)
class GH:
    def __init__(self, repo: str, dry_run: bool = False):
        self.repo = repo
        self.dry = dry_run

    def _run(self, args: list[str], write: bool = False) -> str:
        if write and self.dry:
            log(f"(dry-run) gh {' '.join(args)}")
            return ""
        r = subprocess.run(["gh", *args, "-R", self.repo], capture_output=True,
                           stdin=subprocess.DEVNULL)
        out = r.stdout.decode("utf-8", "replace")
        if r.returncode != 0:
            raise RuntimeError(f"gh {args[0]} {args[1] if len(args) > 1 else ''} 실패: "
                               + r.stderr.decode("utf-8", "replace").strip())
        return out

    def ensure_labels(self) -> None:
        existing = {l["name"] for l in json.loads(self._run(
            ["label", "list", "--json", "name", "--limit", "200"]) or "[]")}
        for name, (color, desc) in LABEL_DEFS.items():
            if name not in existing:
                self._run(["label", "create", name, "--color", color, "--description", desc],
                          write=True)
        for n in range(1, 10):
            name = f"debate:r{n}"
            if name not in existing:
                self._run(["label", "create", name, "--color", "C2E0C6",
                           "--description", f"debate-relay: {n}라운드 대기"], write=True)

    def list_debates(self) -> list[dict]:
        out = self._run(["issue", "list", "--label", L_TRIGGER, "--state", "open",
                         "--json", "number,title,labels,url,updatedAt", "--limit", "50"])
        issues = json.loads(out or "[]")
        for i in issues:
            i["labels"] = {l["name"] for l in i["labels"]}
        return issues

    def view(self, number: int) -> dict:
        return json.loads(self._run(["issue", "view", str(number),
                                     "--json", "number,title,body,url,comments"]))

    def comment(self, number: int, body: str) -> None:
        RUNS.mkdir(exist_ok=True)
        f = RUNS / f"_comment_{number}_{int(time.time() * 1000)}.md"
        f.write_text(body, encoding="utf-8")
        try:
            self._run(["issue", "comment", str(number), "--body-file", str(f)], write=True)
        finally:
            f.unlink(missing_ok=True)

    def relabel(self, number: int, add: list[str] = (), remove: list[str] = ()) -> None:
        args = ["issue", "edit", str(number)]
        for a in add:
            args += ["--add-label", a]
        for r in remove:
            args += ["--remove-label", r]
        if len(args) > 3:
            self._run(args, write=True)


# ---------------------------------------------------------------- 스레드 해석
def classify(comment: dict) -> tuple[str, int | None, str | None]:
    """댓글을 (종류, 라운드, 모델)로 분류. 종류: model | human"""
    body = comment.get("body") or ""
    m = MARKER.search(body)
    if m:
        return "model", int(m.group(1)), m.group(2)
    h = MODEL_HEADER.match(body)
    if h:
        who = h.group(1)
        return "model", None, {"Claude": "claude", "Gemini": "gemini"}.get(who, "relay")
    return "human", None, None


def strip_marker(body: str) -> str:
    return MARKER.sub("", body).strip()


def last_round(issue: dict) -> int:
    rounds = [classify(c)[1] for c in issue["comments"]]
    return max([r for r in rounds if r] or [0])


def has_legacy_debate(issue: dict) -> bool:
    return any(classify(c)[0] == "model" for c in issue["comments"])


def render_thread(issue: dict, blind_for: str | None = None, max_chars: int = 250_000) -> str:
    """이슈 본문+댓글을 프롬프트용 텍스트로. blind_for 지정 시 모델 의견은 모두 숨긴다(1라운드)."""
    parts = [f"# 이슈 #{issue['number']}: {issue['title']}\n\n{issue.get('body') or '(본문 없음)'}"]
    for c in issue["comments"]:
        kind, rnd, model = classify(c)
        body = strip_marker(c.get("body") or "")
        when = (c.get("createdAt") or "")[:16].replace("T", " ")
        if kind == "human":
            parts.append(f"---\n## [{{human}} 코멘트] ({when})\n\n{body}")
        elif blind_for is None and model != "relay":
            parts.append(f"---\n## ({when})\n\n{body}")
    text = "\n\n".join(parts)
    if len(text) > max_chars:
        text = text[:20_000] + "\n\n…(중략: 길이 제한)…\n\n" + text[-(max_chars - 20_000):]
    return text


def template_for(round_no: int, legacy: bool) -> str:
    if round_no == 1 and not legacy:
        return "r1"
    if round_no == 2 and not legacy:
        return "r2"
    return "r3"


HEADERS = {
    "r1": "[{me} 독립 의견]",
    "r2": "[{me} 반박 — {other} 독립 의견]",
    "r3": "[{me} 재반박·정리]",
}


def adr_index(cfg: dict) -> str:
    """workdir 의 docs/decisions/*.md 제목과 상태 줄 목록 (폐기 조항 인용 방지, ADR-0005)."""
    lines = []
    for f in sorted((Path(cfg["workdir"]) / "docs" / "decisions").glob("*.md")):
        try:
            text = f.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        title = next((l.lstrip("# ").strip() for l in text if l.startswith("#")), f.stem)
        st = next((l.lstrip("- ").strip() for l in text if l.lstrip("- ").startswith("상태")), "")
        lines.append(f"- `docs/decisions/{f.name}`: {title}" + (f" ({st})" if st else ""))
    return "# 확정·잠정 ADR\n\n" + ("\n".join(lines) or "(아직 없음)")


LIMITS = {"r1": 3000, "r2": 3000, "r3": 3000, "final": 2500}  # 글자 수 상한 (ADR-0005)


def length_check(tpl: str) -> str:
    """프롬프트 맨 끝에 두는 분량 점검. 앞쪽 규칙은 긴 토론 자료 뒤에서 잘 안 지켜진다(#4 실측)."""
    return (f"# 출력 전 점검\n\n"
            f"- 본문은 **최대 {LIMITS[tpl]:,}자**다. 이슈 본문이나 {{human}} 코멘트에 상한이 적혀 있으면 그것을 따른다.\n"
            f"- 넘으면 반복, 덜 중요한 근거, 이미 합의된 내용의 재서술부터 지워서 줄여라.\n"
            f"- 형식에 적힌 블록별 분량을 지켰는지 확인하라. 소제목에는 `(약 N자)` 표시를 쓰지 마라.")


def human_name(cfg: dict) -> str:
    """프롬프트에서 최종 결정권자를 부르는 이름 (config.toml `human`)."""
    return cfg.get("human") or "사람"


def build_prompt(cfg: dict, issue: dict, model: str, round_no: int, tpl: str) -> str:
    me, other = NAMES[model], NAMES[OTHER[model]]
    common = (PROMPTS / "common.md").read_text(encoding="utf-8")
    body = (PROMPTS / f"{tpl}.md").read_text(encoding="utf-8")
    thread = render_thread(issue, blind_for=model if tpl == "r1" else None)
    text = "\n\n".join([common, body, adr_index(cfg), "# 토론 자료\n\n" + thread, length_check(tpl)])
    return (text.replace("{me}", me).replace("{other}", other)
            .replace("{round}", str(round_no)).replace("{repo}", cfg["repo"])
            .replace("{max_rounds}", str(cfg.get("max_rounds", 2))).replace("{human}", human_name(cfg)))


def build_final_prompt(cfg: dict, issue: dict, round_no: int) -> str:
    body = (PROMPTS / "final.md").read_text(encoding="utf-8")
    text = "\n\n".join([body, adr_index(cfg), "# 토론 자료\n\n" + render_thread(issue), length_check("final")])
    return (text.replace("{round}", str(round_no)).replace("{repo}", cfg["repo"])
            .replace("{human}", human_name(cfg)))


# ---------------------------------------------------------------- 모델 실행
class RunError(Exception):
    def __init__(self, msg: str, quota: bool = False):
        super().__init__(msg)
        self.quota = quota


_gemini_gate = threading.Lock()
_gemini_last = [0.0]


def _exec(argv: list[str], cwd: str, timeout: int, stdin_text: str | None) -> str:
    try:
        r = subprocess.run(argv, cwd=cwd, capture_output=True, timeout=timeout,
                           input=stdin_text.encode("utf-8") if stdin_text is not None else None,
                           stdin=None if stdin_text is not None else subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise RunError(f"{timeout}초 시간 초과")
    out = r.stdout.decode("utf-8", "replace")
    err = r.stderr.decode("utf-8", "replace")
    blob = (out + err).lower()
    if r.returncode != 0 and not out.strip().startswith("{"):
        raise RunError(f"종료 코드 {r.returncode}: {err.strip()[:500]}",
                       quota=any(h in blob for h in QUOTA_HINTS))
    return out


def run_claude(cfg: dict, prompt_file: Path) -> tuple[str, dict]:
    c = cfg["claude"]
    argv = [c["cmd"], "-p", "--output-format", "json", *c.get("args", [])]
    if c.get("model"):
        argv += ["--model", c["model"]]
    out = _exec(argv, cfg["workdir"], c.get("timeout", 900),
                prompt_file.read_text(encoding="utf-8"))
    data = json.loads(out[out.index("{"):])
    if data.get("is_error") or not data.get("result"):
        text = json.dumps(data, ensure_ascii=False)[:500]
        raise RunError(f"Claude 오류 응답: {text}", quota=any(h in text.lower() for h in QUOTA_HINTS))
    return data["result"].strip(), {"duration_s": round(data.get("duration_ms", 0) / 1000, 1)}


def run_gemini(cfg: dict, prompt_file: Path) -> tuple[str, dict]:
    g = cfg["gemini"]
    with _gemini_gate:  # agy 호출 간 최소 간격 (빠른 반복 금지)
        wait = g.get("min_gap_seconds", 20) - (time.time() - _gemini_last[0])
        if wait > 0:
            time.sleep(wait)
        _gemini_last[0] = time.time()
    # 읽기 권한은 --add-dir 로 준 폴더에만 생긴다 (print 모드는 그 밖의 읽기를 자동 거부)
    argv = [g["cmd"], "--output-format", "json", "--add-dir", cfg["workdir"], "--add-dir", str(RUNS),
            "--print-timeout", f"{g.get('timeout', 900)}s", *g.get("args", [])]
    if g.get("model"):
        argv += ["--model", g["model"]]
    argv += ["-p", f"파일 {prompt_file} 을 끝까지 읽고, 그 안의 지시에 따라 답변 본문만 출력하라."]
    out = _exec(argv, cfg["workdir"], g.get("timeout", 900) + 60, None)
    data = json.loads(out[out.index("{"):])
    if data.get("status") != "SUCCESS" or not data.get("response"):
        text = json.dumps(data, ensure_ascii=False)[:500]
        raise RunError(f"Gemini 오류 응답: {text}", quota=any(h in text.lower() for h in QUOTA_HINTS))
    return data["response"].strip(), {"duration_s": round(data.get("duration_seconds", 0), 1)}


RUNNERS = {"claude": run_claude, "gemini": run_gemini}


def run_with_retry(cfg: dict, model: str, prompt_file: Path) -> tuple[str, dict]:
    try:
        return RUNNERS[model](cfg, prompt_file)
    except RunError as e:
        if e.quota:
            raise
        log(f"{model} 실패, 60초 후 1회 재시도: {e}")
        time.sleep(60)
        return RUNNERS[model](cfg, prompt_file)


# ---------------------------------------------------------------- 저장소 동기화
def sync_workdir(cfg: dict) -> None:
    """라운드 시작 전 모델이 읽을 저장소 사본을 최신으로 (fast-forward만, 실패해도 진행)."""
    if not cfg.get("sync_repo", True):
        return
    r = subprocess.run(["git", "-C", cfg["workdir"], "pull", "--ff-only", "--quiet"],
                       capture_output=True, stdin=subprocess.DEVNULL)
    if r.returncode != 0:
        log("저장소 동기화 실패(이전 사본으로 진행): "
            + r.stderr.decode("utf-8", "replace").strip()[:300])


# ---------------------------------------------------------------- 라운드 진행
class Relay:
    def __init__(self, cfg: dict, state: State, gh: GH):
        self.cfg, self.state, self.gh = cfg, state, gh

    def next_action(self, issue: dict) -> tuple[str, int | None]:
        labels = issue["labels"]
        if L_RUNNING in labels or L_ERROR in labels:
            return "skip", None
        rounds = sorted(int(m.group(1)) for l in labels if (m := L_ROUND.match(l)))
        if rounds:
            return "run", rounds[0]
        if L_MORE in labels:
            return "more", None
        if L_HUMAN in labels:
            return "wait", None
        return "start", None

    def tick(self) -> None:
        issues = self.gh.list_debates()
        waiting = []
        for meta in issues:
            action, rnd = self.next_action(meta)
            num = meta["number"]
            if action == "wait":
                waiting.append({"issue": num, "title": meta["title"], "url": meta["url"],
                                "since": meta.get("updatedAt")})
            elif action == "start":
                self.gh.relabel(num, add=["debate:r1"])
                self.state.event("start", num, f"토론 시작: {meta['title']}")
            elif action == "more":
                full = self.gh.view(num)
                nxt = last_round(full) + 1
                self.gh.relabel(num, add=[f"debate:r{nxt}"], remove=[L_MORE, L_HUMAN])
                self.state.event("more", num, f"{nxt}라운드 추가")
        self.state.update(lambda d: d.update(awaiting_human=waiting))
        # 실행은 한 번에 한 이슈씩 (구독 사용량 보호). 라벨을 방금 바꾼 이슈는 다음 tick에서 실행.
        for meta in issues:
            action, rnd = self.next_action(meta)
            if action == "run":
                self.run_round(meta["number"], rnd)
                break

    def run_round(self, num: int, round_no: int) -> None:
        cfg = self.cfg
        sync_workdir(cfg)
        issue = self.gh.view(num)
        legacy = has_legacy_debate(issue) and last_round(issue) == 0 and round_no == 1
        tpl = template_for(round_no, legacy)
        max_rounds = cfg.get("max_rounds", 2)
        self.gh.relabel(num, add=[L_RUNNING])
        log(f"#{num} {round_no}라운드 시작 (템플릿 {tpl})")
        self.state.event("round", num, f"{round_no}라운드 시작")
        jobs = {m: {"status": "running", "started": now()} for m in ("claude", "gemini")}
        self.state.update(lambda d: d["active"].update({str(num): {
            "issue": num, "title": issue["title"], "url": issue["url"], "round": round_no,
            "max_rounds": max_rounds, "template": tpl, "jobs": jobs}}))

        RUNS.mkdir(exist_ok=True)
        results: dict[str, tuple[str, dict] | Exception] = {}

        def work(model: str) -> None:
            pf = RUNS / f"{num}-r{round_no}-{model}.prompt.md"
            pf.write_text(build_prompt(cfg, issue, model, round_no, tpl), encoding="utf-8")
            try:
                text, meta = run_with_retry(cfg, model, pf)
                (RUNS / f"{num}-r{round_no}-{model}.out.md").write_text(text, encoding="utf-8")
                results[model] = (text, meta)
                self.state.count_run(model)
                st = {"status": "done", "finished": now(), **meta}
            except Exception as e:  # noqa: BLE001
                results[model] = e
                st = {"status": "error", "finished": now(), "error": str(e)[:300]}
            self.state.update(lambda d: d["active"][str(num)]["jobs"][model].update(st))

        done = {mdl for c in issue["comments"]
                for k, r, mdl in [classify(c)] if k == "model" and r == round_no}
        todo = [m for m in ("claude", "gemini") if m not in done]
        for m in done:
            jobs[m] = {"status": "done", "finished": now(), "note": "이미 게시됨"}
        threads = [threading.Thread(target=work, args=(m,)) for m in todo]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        errors = {m: r for m, r in results.items() if isinstance(r, Exception)}
        # 성공한 쪽은 먼저 올린다 (작업 손실 방지)
        for model in ("claude", "gemini"):
            r = results.get(model)
            if isinstance(r, tuple):
                me, other = NAMES[model], NAMES[OTHER[model]]
                header = HEADERS[tpl].format(me=me, other=other)
                body = (f"{header}\n\n{r[0]}\n\n---\n"
                        f"_debate-relay {VERSION} · {round_no}라운드 · {r[1].get('duration_s', '?')}초"
                        f" · {len(r[0]):,}자_\n"
                        f"<!-- debate-relay round={round_no} model={model} -->")
                self.gh.comment(num, body)

        remove = [L_RUNNING, f"debate:r{round_no}"]
        if errors:
            quota = any(getattr(e, "quota", False) for e in errors.values())
            detail = "\n".join(f"- {NAMES[m]}: {str(e)[:400]}" for m, e in errors.items())
            note = ("사용량 한도로 보입니다. 한도가 풀린 뒤 " if quota else "") + \
                "`debate:error` 라벨을 지우면 실패한 모델만 이 라운드를 다시 실행합니다."
            self.gh.comment(num, f"[중계 오류] {round_no}라운드\n\n{detail}\n\n{note}\n"
                                 f"<!-- debate-relay round=0 model=relay -->")
            self.gh.relabel(num, add=[L_ERROR], remove=[L_RUNNING])
            self.state.update(lambda d: d.update(last_error={"at": now(), "issue": num,
                                                             "round": round_no, "detail": detail}))
            self.state.event("error", num, f"{round_no}라운드 오류")
        elif round_no >= max_rounds or legacy:
            # 엔진 이전부터 이어진 토론은 재반박·정리 1라운드로 끝내고 결론 (교차 반박이 뒤에 오지 않게)
            failed = self.conclude(num, round_no)
            extra = f"\n\n결론 정리는 실패했습니다: {failed}" if failed else ""
            self.gh.comment(num, f"[중계] {round_no}라운드 완료 — 판정 대기{extra}\n\n"
                                 f"결정을 댓글로 남기거나, 한 라운드 더 필요하면 `debate:more` 라벨을 붙이세요.\n"
                                 f"<!-- debate-relay round=0 model=relay -->")
            self.gh.relabel(num, add=[L_HUMAN], remove=remove)
            self.state.event("human", num, "판정 대기")
        else:
            self.gh.relabel(num, add=[f"debate:r{round_no + 1}"], remove=remove)
        self.state.update(lambda d: d["active"].pop(str(num), None))
        log(f"#{num} {round_no}라운드 종료 (오류 {len(errors)}건)")

    def conclude(self, num: int, round_no: int) -> str | None:
        """마지막 라운드 뒤 결론 1회 (ADR-0005). 실패하면 사유를 돌려주고 판정 대기는 그대로 진행."""
        issue = self.gh.view(num)  # 방금 올린 두 댓글까지 포함
        pf = RUNS / f"{num}-r{round_no}-final.prompt.md"
        pf.write_text(build_final_prompt(self.cfg, issue, round_no), encoding="utf-8")
        try:
            text, meta = run_with_retry(self.cfg, "claude", pf)
        except Exception as e:  # noqa: BLE001
            log(f"#{num} 결론 정리 실패: {e}")
            return str(e)[:300]
        (RUNS / f"{num}-r{round_no}-final.out.md").write_text(text, encoding="utf-8")
        self.state.count_run("claude")
        self.gh.comment(num, f"[중계 결론] {round_no}라운드 종합 (Claude 정리)\n\n{text}\n\n---\n"
                             f"_debate-relay {VERSION} · 결론 · {meta.get('duration_s', '?')}초 · {len(text):,}자_\n"
                             f"<!-- debate-relay round={round_no} model=final -->")
        return None


# ---------------------------------------------------------------- 진입점
def main() -> None:
    ap = argparse.ArgumentParser(description="debate-relay 엔진")
    ap.add_argument("--config", default=str(ROOT / "config.toml"))
    ap.add_argument("--once", action="store_true", help="한 번만 확인하고 종료")
    ap.add_argument("--dry-run", action="store_true", help="GitHub에 쓰지 않고 로그만")
    args = ap.parse_args()

    if not Path(args.config).exists():
        sys.exit(f"{args.config} 없음. config.example.toml 을 config.toml 로 복사해 repo·workdir 를 채우세요.")
    cfg = load_config(Path(args.config))
    state = State(ROOT / "state.json")
    gh = GH(cfg["repo"], dry_run=args.dry_run)
    gh.ensure_labels()
    relay = Relay(cfg, state, gh)
    log(f"debate-relay {VERSION} 시작 · {cfg['repo']} · {cfg.get('poll_seconds', 20)}초 간격")
    state.event("engine", None, "엔진 시작")
    while True:
        try:
            state.update(lambda d: d["engine"].update(status="running"))
            relay.tick()
            state.update(lambda d: d["engine"].update(status="idle"))
        except Exception as e:  # noqa: BLE001
            log(f"tick 오류: {e}")
            traceback.print_exc()
            state.update(lambda d: d.update(last_error={"at": now(), "detail": str(e)[:500]})
                         or d["engine"].update(status="error"))
        if args.once:
            break
        time.sleep(cfg.get("poll_seconds", 20))


if __name__ == "__main__":
    main()
