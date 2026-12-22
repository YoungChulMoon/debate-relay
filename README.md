# debate-relay

GitHub 이슈를 토론장으로 삼아 **Claude(Claude Code 구독)와 Gemini(Antigravity 구독)가 기획을 서로 검토**하게 하는 중계 엔진.
두 모델은 서로를 부르지 않는다. 이 엔진(사용자가 직접 실행하는 스크립트)이 순서를 정하고 각 CLI를 호출해 결과를 이슈에 올린다.

## 흐름

| 라운드 | 내용 | 댓글 머리말 |
|---|---|---|
| 1 | 서로 못 본 채 독립 의견 (동시 실행) | `[Claude 독립 의견]` / `[Gemini 독립 의견]` |
| 2 | 상대 1라운드 의견에 교차 반박 | `[Claude 반박 — Gemini 독립 의견]` |
| 결론 | 마지막 라운드 뒤 Claude 1회 호출로 `합의 / 불일치 / 결정 필요` 정리 | `[중계 결론] 2라운드 종합` |
| 끝 | `debate:human` 라벨 → 사람이 판정 | `[중계] 2라운드 완료` |
| (3) | 사람이 `debate:more`를 붙일 때만: 재반박·정리 → 다시 결론 | `[Claude 재반박·정리]` |

기본 2라운드, 댓글 2,500~3,000자. 모델은 `workdir` 저장소의 `docs/`를 근거로 읽고, `docs/decisions/*.md`(ADR)가 있으면 그 제목·상태 목록을 프롬프트에 넣어 폐기된 결정을 인용하지 않게 한다.
엔진 이전부터 이어진 토론(표식 없는 모델 댓글이 있는 이슈)은 `재반박·정리` 1라운드 뒤 바로 결론으로 간다.

## 라벨 = 조작판

| 라벨 | 의미 | 누가 |
|---|---|---|
| `debate` | 토론 시작 | 사람이 붙임 |
| `debate:r1~r9` | 해당 라운드 대기 | 엔진 |
| `debate:running` | 모델 실행 중 | 엔진 |
| `debate:human` | 판정 대기 | 엔진 |
| `debate:more` | 한 라운드 더 | 사람이 붙임 |
| `debate:error` | 오류로 멈춤. 지우면 실패한 모델만 재실행 | 엔진 / 사람이 지움 |

라운드 사이에 사람이 단 댓글은 다음 라운드 프롬프트에 `[<human> 코멘트]`로 들어간다(`human`은 `config.toml` 설정, 기본 「사람」).

## 처음 설치 (Windows · Mac)

필요한 것:
- Python 3.11 이상 (표준 라이브러리만 씀). Mac 기본 `python3`(Xcode 도구)는 3.9라서 `brew install python` 등으로 3.11+를 깔아야 한다
- [GitHub CLI](https://cli.github.com/) `gh` — `gh auth login`으로 토론할 저장소에 이슈·라벨 쓰기 권한
- [Claude Code](https://claude.com/claude-code) CLI — 구독 로그인. Windows는 npm 설치본(`%APPDATA%/npm/claude.cmd`), Mac은 PATH의 `claude`를 쓴다
- Gemini: Antigravity CLI `agy` (Windows `%LOCALAPPDATA%/agy/bin/agy.exe`, Mac은 PATH의 `agy`) — **각자 자기 Google 구독으로 로그인**. 남의 계정으로 대신 돌려 주지 않는다(아래 「약관 메모」)
- 토론할 GitHub 저장소와 그 로컬 사본(`workdir`). 기획 문서는 `docs/`, 결정 기록은 `docs/decisions/`에 두면 모델이 근거로 읽는다

순서:
1. `git clone https://github.com/YoungChulMoon/debate-relay` (Windows 예: `C:\dev\debate-relay`, Mac 예: `~/dev/debate-relay`)
2. 그 폴더에서 설치 도우미 실행: Windows `python install.py`, Mac `python3 install.py`
   - 필요한 도구와 `gh` 로그인을 점검하고 빠진 것을 알려 준다(로그인은 직접 해야 한다)
   - `config.toml`이 없으면 토론할 저장소(`owner/repo`)와 로컬 사본 경로를 물어 만든다
   - Claude Code 플러그인(`/debate` 명령, 토론 보드 패널)을 설치한다. 건너뛰려면 `--no-plugins`, 범위는 `--scope user|project|local`
   - 빠진 게 있으면 해결한 뒤 다시 실행하면 된다(된 단계는 건너뜀)
3. 점검: Windows `.\run.ps1 --once --dry-run`, Mac `./run.sh --once --dry-run` (GitHub에 쓰지 않고 모델도 부르지 않음. 단 이미 `debate:rN` 라벨이 붙은 이슈가 있으면 모델을 부른다)
4. 상시 실행: Windows `.\run.ps1`, Mac `./run.sh`. 라벨은 처음 돌 때 만든다.
5. 토론 저장소에 이슈를 만들고 `debate` 라벨을 붙이면 20초 안에 1라운드가 시작된다.

손으로 설정하려면 `config.example.toml`을 `config.toml`로 복사해 `repo`, `workdir`를 채우고 아래 「Claude Code 플러그인」 명령을 따른다. 결정권자 호칭은 `human`, `claude`·`agy`가 다른 곳에 있으면 `[claude]`·`[gemini]`의 `cmd`.

여러 프로젝트에서 쓰려면 「다른 프로젝트에서 쓰기」를 따른다.

## 실행

```powershell
.\run.ps1 --once --dry-run   # 점검: GitHub에 쓰지 않고 한 번만
.\run.ps1                    # 상시 실행
```
```sh
./run.sh --once --dry-run    # Mac·Linux
./run.sh
```

Windows 로그인 시 자동 실행(작업 스케줄러 등록, 1회):
```powershell
$a = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -WindowStyle Minimized -File `"$PWD\run.ps1`""
$t = New-ScheduledTaskTrigger -AtLogOn
Register-ScheduledTask -TaskName "debate-relay" -Action $a -Trigger $t -Description "Claude-Gemini 토론 중계"
```

## Claude Code 플러그인 (`/debate-relay:debate`)

GitHub 이슈/라벨과 `state.json`만 다룬다(`agy`·`claude -p` 호출 없음). 설치(1회, 터미널에서. VS Code 확장에서는 `/plugin`이 안 됨):
```powershell
& "$env:APPDATA\npm\claude.cmd" plugin marketplace add <이 저장소 사본 경로>
& "$env:APPDATA\npm\claude.cmd" plugin install debate-relay@debate-relay
```
```sh
# Mac
claude plugin marketplace add ~/dev/debate-relay
claude plugin install debate-relay@debate-relay
```
설치본은 이 폴더를 직접 읽는다(`claude plugin list`의 `Read from`). 고친 뒤에는 새 세션 또는 `/reload-plugins`.
명령 이름은 `/debate-relay:debate`다.

| 명령 | 동작 |
|---|---|
| `/debate-relay:debate new "제목"` | 대화 맥락으로 이슈 초안 → 사용자 확인 → 생성 + `debate` 라벨 |
| `/debate-relay:debate status` | 엔진 생존(heartbeat) + 토론 이슈별 단계 |
| `/debate-relay:debate read N` | 합의·쟁점·결정할 것 요약 |
| `/debate-relay:debate push N "의견"` | 사람 코멘트 게시. 판정 대기면 `debate:more`도 붙임 |
| `/debate-relay:debate stop N` | `debate:rN`·`more`·`error` 제거 후 `debate:human` (실행 중이면 거부) |

세션 시작 시 `debate:human` 이슈가 있으면 "판정 대기 N건"을 알린다. 도우미는 자기가 든 사본의 엔진을 쓴다(다른 곳을 쓰려면 `DEBATE_RELAY_HOME`).
사람 코멘트는 `[Claude`·`[Gemini`·`[중계`로 시작하면 엔진이 모델 댓글로 오인하므로 `push`가 거부한다.

## 토론 보드 패널 (mod `debate-board`)

Claude Code 채팅 옆 패널: 토론 목록(판정 대기·진행 중·토론 전·결정됨) → 요약(소제목별 Claude/Gemini 비교)·전체 본문, 미결정 탭(「이 안건으로 기획」이 입력창을 채움), 현황판 탭(`docs/status.md`, main).
데이터는 `hooks/debate.py board|thread|statusmd`가 gh로 만든다(토큰 0). 대상은 `debate` 또는 `open-question` 라벨 이슈.
```powershell
& "$env:APPDATA\npm\claude.cmd" plugin install debate-board@debate-relay
```
```sh
claude plugin install debate-board@debate-relay   # Mac
```
패널을 닫았으면 `/debate-board`. 엔진 위치는 플러그인 설정 `home`이 비어 있으면 패널이 든 사본을 쓴다.

## 다른 프로젝트에서 쓰기 (단독 사용)

프로젝트마다 이 저장소 사본을 하나씩 둔다. 엔진·`config.toml`·`state.json`·라벨이 사본별로 따로라 섞이지 않는다.
도우미와 패널은 자기가 든 사본의 엔진을 쓴다(`DEBATE_RELAY_HOME`·`home` 설정이 있으면 그것 우선, 플러그인 캐시 사본은 쓰지 않음).

1. 복제: `git clone https://github.com/YoungChulMoon/debate-relay C:\dev\<프로젝트>-debate`
2. `config.example.toml`을 `config.toml`로 복사하고 `repo`(토론할 GitHub 저장소), `workdir`(모델이 읽을 그 저장소의 로컬 사본)
3. `.claude-plugin/marketplace.json`의 `name`을 `debate-relay-<프로젝트>`로 바꾼다. 설치 목록과 캐시가 이 이름으로 관리돼서, 같으면 다른 사본의 설치를 덮어쓴다.
4. 그 프로젝트 폴더(Claude Code를 여는 곳)에서 `local` 범위로 설치한다. `local`은 `.claude/settings.local.json`에 기록돼 저장소에 커밋되지 않는다.
   ```powershell
   $cl = "$env:APPDATA\npm\claude.cmd"
   & $cl plugin marketplace add C:\dev\<프로젝트>-debate --scope local
   & $cl plugin install debate-relay@debate-relay-<프로젝트> --scope local
   & $cl plugin install debate-board@debate-relay-<프로젝트> --scope local
   ```
   Mac은 `$cl` 대신 `claude`, 경로는 `~/dev/<프로젝트>-debate`.
5. 엔진은 그 사본 폴더에서 직접 띄운다: `run.ps1`(Windows) 또는 `run.sh`(Mac). 라벨은 엔진이 처음 돌 때 만든다.

사용자(`user`) 범위로 설치한 사본이 있으면 모든 프로젝트에서 판정 대기 알림과 명령이 뜨고 명령 이름이 겹친다. 사본마다 `local` 범위로 옮긴다.

## 파일

- `config.example.toml` → `config.toml`(git 제외): 저장소, 모델, 간격, 라운드 수, 결정권자 호칭
- `prompts/`: 공통 규칙과 라운드별 지시문 (직접 고쳐 쓰면 됨)
- `state.json`: 엔진 상태 (대시보드 mod가 읽음)
- `runs/`: 라운드별 프롬프트와 원본 응답 로그
- `.claude-plugin/`, `commands/`, `hooks/`: Claude Code 플러그인 (`hooks/debate.py`가 도우미)
- `mods/debate-board/`: 토론 보드 패널 mod (테스트: `claude plugin test mods/debate-board`)
- `install.py`: 설치 도우미 (점검·config 생성·플러그인 설치)
- `tests/`: `python -m unittest discover tests`

## state.json 구조 (대시보드용)

```json
{
  "engine": {"version", "pid", "started_at", "heartbeat", "status": "idle|running|error"},
  "active": {"<이슈번호>": {"issue", "title", "url", "round", "max_rounds", "template",
             "jobs": {"claude": {"status": "running|done|error", "started", "finished", "duration_s", "error"},
                      "gemini": {...}}}},
  "awaiting_human": [{"issue", "title", "url", "since"}],
  "today": {"date", "claude_runs", "gemini_runs"},
  "last_error": {"at", "issue", "round", "detail"},
  "history": [{"at", "kind": "engine|start|round|more|human|error", "issue", "text"}]
}
```
`heartbeat`가 60초 이상 갱신되지 않으면 엔진이 멈춘 것이다.

## 약관 메모

- Gemini: 구독 쿼터의 헤드리스 사용(`agy -p`)은 **사용자가 직접 만든 스크립트**에서만 쓴다. 코딩 에이전트(Claude Code 등)가 `agy`를 호출하게 만들지 말 것. 그래서 플러그인·대시보드는 GitHub와 `state.json`만 다루고 `agy`를 건드리지 않는다.
- `min_gap_seconds`로 agy 연속 호출을 제한하고, 실패 시 재시도는 60초 뒤 1회뿐이다.
