---
description: Claude·Gemini 기획 토론 — new "제목" | status | read N | push N "의견" | stop N
argument-hint: new "제목" | status | read N | push N "의견" | stop N
allowed-tools: Bash(python:*), Bash(python3:*), Bash(gh issue view:*), Bash(gh issue list:*)
---

debate-relay 토론을 다룬다. 인자: `$ARGUMENTS`

도우미: `python3 "${CLAUDE_PLUGIN_ROOT}/hooks/debate.py"` (아래에서 `HELPER`). Windows이거나 `python3`가 없거나 3.11 미만이면 `python`으로 부른다.
대상 저장소는 엔진 설정(`${CLAUDE_PLUGIN_ROOT}/config.toml`, `DEBATE_RELAY_HOME`이 있으면 그 폴더)의 `repo`다. 모르면 그 파일을 읽어 확인한다.

**금지**: `agy`·`claude -p`·엔진(`run.ps1`, `relay.py`) 실행. GitHub 이슈/라벨만 다룬다. `[Claude …]` 머리말 의견 댓글을 직접 달지 않는다(엔진과 겹친다).

첫 단어로 분기한다.

## new "제목"
1. 이 대화 맥락으로 이슈 초안을 쓴다: 제목, 본문(배경 / 검토 질문 2~4개 / 전제·제약 / 근거 문서 경로). 본문은 `[Claude`·`[Gemini`·`[중계`로 시작하지 않는다.
2. 초안 전체를 보여 주고 **사용자 확인을 받는다**. 확인 전에는 아무것도 만들지 않는다.
3. 승인되면 본문을 임시 파일(UTF-8)에 쓰고 `gh issue create -R <repo> --title "<제목>" --body-file <파일> --label debate`. 이슈 URL을 알린다(엔진이 20초 안에 1라운드 시작).

## status
`HELPER status` 결과를 그대로 보여 준다. 판정 대기 건이 있으면 `/debate read N`을 권한다.

## read N
1. `gh issue view N -R <repo> --json title,body,labels,comments,url`
2. 요약: 안건 한 줄 → 두 모델의 합의점 → 남은 쟁점(각자 주장과 근거) → 사용자가 결정할 것(번호 목록, 가능하면 ⭐ 추천) → 현재 상태(라벨). 사람 코멘트가 있으면 반영 여부를 표시한다.
3. 읽는 사람은 개발자라고 본다. 논문체 대신 개발자 말로 쓰고, 전문용어는 처음 나올 때 괄호로 풀며, 결정 항목마다 코드·운영에서 바뀌는 것과 나중에 바꾸기 쉬운지를 적는다.
4. 원문 인용은 짧게, 이슈 URL을 끝에 단다.

## push N "의견"
의견을 고치지 말고 그대로 넘긴다:
```bash
HELPER push N <<'EOF'
<의견 원문>
EOF
```
결과 메시지를 전달한다(판정 대기였으면 `debate:more`까지 붙는다).

## stop N
`HELPER stop N` 결과를 전달한다. 실행 중이라 거부되면 라운드가 끝난 뒤 다시 하라고 안내한다.

## 인자가 없거나 다르면
위 다섯 가지 사용법을 짧게 보여 준다.
