# debate-relay 개발 지침 (Claude Code용)

GitHub 이슈를 토론장으로 Claude·Gemini가 기획을 서로 검토하게 하는 중계 엔진. 사용법은 README.md.
대상 저장소와 로컬 사본은 `config.toml`(`config.example.toml` 복사본, git 제외). 개인 메모는 `CLAUDE.local.md`(git 제외).

## 절대 규칙

1. **엔진(`run.ps1`, `engine/relay.py`)을 실제 모드로 실행하지 않는다.** 엔진은 사용자가 VS Code 터미널에서 직접 띄운다.
   Google 약관상 구독 쿼터의 `agy -p`는 사용자가 직접 실행한 스크립트에서만 허용되고, 코딩 에이전트가 `agy`를 호출·래핑하면 안 된다.
   - 허용: `python engine/relay.py --once --dry-run` (GitHub 쓰기 없음, 모델 호출 없음), 문법 검사, 가짜 객체로 하는 단위 테스트
   - 금지: `agy` 직접 실행, `run_gemini` 호출, dry-run 없는 엔진 실행
2. 플러그인·대시보드 코드는 GitHub 이슈/라벨과 `state.json`만 다룬다. `agy`나 `claude -p`를 부르지 않는다.
3. 표준 라이브러리만 쓴다(Python 3.11, `tomllib`). 외부 의존성 추가 시 사용자 확인.
4. Windows 환경. 파일은 UTF-8(BOM 없음)으로 쓴다. PowerShell `Set-Content`는 기본 인코딩이 달라 쓰지 말 것.
5. 엔진 댓글 끝의 `<!-- debate-relay round=N model=... -->` 표식 형식은 바꾸지 않는다(라운드 계산과 기존 이슈 호환).

## 구조

- `engine/relay.py`: 전부 여기. `GH`(gh CLI 래퍼), `State`(state.json), `render_thread`/`build_prompt`, `run_claude`/`run_gemini`, `Relay.tick`/`run_round`
- `prompts/common.md` + `r1.md`(독립 의견, 블라인드) / `r2.md`(교차 반박) / `r3.md`(재반박·정리, `debate:more` 때만) / `final.md`(마지막 라운드 뒤 결론, Claude 1회, 표식 `model=final`)
- `config.toml`: 저장소, 모델, `poll_seconds`, `max_rounds`, `sync_repo`, `human`(프롬프트 속 결정권자 호칭)
- `hooks/debate.py`: 플러그인·mod 도우미(gh 읽기·라벨만). `mods/debate-board/`: 패널 mod (VS Code는 plain 버튼도 채움 칩으로 그림 → 버튼은 동작에만)
- 상태 머신은 이슈 라벨이 진실: `debate` → `debate:rN` → `debate:running` → `debate:human` / `debate:more` / `debate:error`

## 검증된 사실 (2026-12-09)

- `claude -p`: stdin으로 프롬프트, `--permission-mode plan --strict-mcp-config`, 경로는 `%APPDATA%/npm/claude.cmd` 고정(PATH의 `claude.exe`는 데스크톱 앱)
- `agy -p`: 값이 바로 붙어야 함(`-p "..."`). 프롬프트는 파일로 주고 읽게 함. **읽기 권한은 `--add-dir`로 준 폴더에만 생기며 경로는 `os.path.normpath`로 정규화해야 함**(슬래시 경로면 읽기 거부, 빈 응답 + `denied_actions`)
- 실전 시험 #15: 3라운드 약 5분 40초, 오류 0
