import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import type { DebateBoard, DebateIssue, DebateThread, DebateView } from '../types'
import { stageSvg } from './stage'
import { pollMs } from './poll'
import { homeFrom } from './home'
import type { JobState, StageInput } from './stage'

// 데이터는 debate-relay 의 hooks/debate.py 가 GitHub 이슈에서 만든다 (agy·claude -p 호출 없음).
// 디자인 원칙: 글자는 기본색, 색은 작은 점(●)과 숫자 타일만. 테두리는 회색 하나.
// VS Code 는 plain 버튼도 채움 칩으로 그리므로 버튼은 동작에만 쓴다.
const PANE = 'debate-board'
const MODELS: Record<string, { name: string; color: string }> = {
  claude: { name: 'Claude', color: 'claude' },
  gemini: { name: 'Gemini', color: '#4285F4' },
  final: { name: '중계 결론', color: 'success' }, // ADR-0005: 마지막 라운드 뒤 결론
}
const MODEL_ORDER = ['claude', 'gemini']

const board = atom({ plugin: 'debate-board', key: 'board' } as const, null as DebateBoard | null, { shape: 'board-1' })
const view = atom({ plugin: 'debate-board', key: 'view' } as const, { tab: 'list', mode: 'summary' } as DebateView, { shape: 'view-1' })
const thread = atom({ plugin: 'debate-board', key: 'thread' } as const, null as DebateThread | null, { shape: 'thread-1' })
const status = atom({ plugin: 'debate-board', key: 'status' } as const, '', { shape: 'status-1' })
const statusMd = atom({ plugin: 'debate-board', key: 'statusMd' } as const, null as string | null, { shape: 'statusmd-1' })

// 단계 → 점 색 (Text 는 테마 키, Svg 는 라이트·다크 양쪽에서 읽히는 중간 톤 hex)
type Kind = 'waiting' | 'active' | 'todo' | 'done' | 'error'
const KIND: Record<Kind, { label: string; color: string; hex: string }> = {
  waiting: { label: '판정 대기', color: 'warning', hex: '#D29922' },
  active: { label: '진행 중', color: 'suggestion', hex: '#4C8DFF' },
  todo: { label: '토론 전', color: 'subtle', hex: '#8B949E' },
  done: { label: '결정됨', color: 'success', hex: '#3FB950' },
  error: { label: '오류', color: 'error', hex: '#F85149' },
}

function kindOf(i: DebateIssue): Kind {
  if (i.isDecided) return 'done'
  if (i.phase === '판정 대기') return 'waiting'
  if (i.phase === '오류로 중단') return 'error'
  if (i.phase === '토론 전') return 'todo'
  return 'active'
}

// 엔진 이전(#1~#9) 댓글은 라운드 표식이 없어 0
const roundText = (r: number) => (r > 0 ? `${r}라운드` : '엔진 이전')
const metaText = (i: DebateIssue) => (i.round > 0 ? `${i.phase} · ${i.round}라운드` : i.phase)

function decisionsMarkdown(i: DebateIssue): string {
  return i.decisions.map(d => `**${MODELS[d.model]?.name ?? d.model}** · ${roundText(d.round)}\n\n${d.text}`).join('\n\n---\n\n')
}

function planPrompt(i: DebateIssue): string {
  return `토론 #${i.number} 「${i.title}」의 미결정 사항을 같이 검토하자. 두 모델의 정리:\n\n${decisionsMarkdown(i)}\n\n`
}

// 집계 숫자 타일 4개 (VS Code 는 Svg 를 이미지로 그린다)
function kpiSvg(counts: Record<Kind, number>): string {
  const kinds: Kind[] = ['waiting', 'active', 'todo', 'done']
  const w = 130, gap = 10, h = 62
  const tiles = kinds.map((k, n) => {
    const x = n * (w + gap)
    return `<g transform="translate(${x},0)">`
      + `<rect x="0.5" y="0.5" width="${w - 1}" height="${h - 1}" rx="8" fill="none" stroke="#8B949E" stroke-opacity="0.35"/>`
      + `<circle cx="16" cy="20" r="4" fill="${KIND[k].hex}"/>`
      + `<text x="26" y="24" font-size="12" fill="#8B949E" font-family="sans-serif">${KIND[k].label}</text>`
      + `<text x="14" y="50" font-size="22" font-weight="600" fill="${KIND[k].hex}" font-family="sans-serif">${counts[k]}</text>`
      + '</g>'
  })
  const total = kinds.length * w + (kinds.length - 1) * gap
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${total}" height="${h}" viewBox="0 0 ${total} ${h}">${tiles.join('')}</svg>`
}

// 무대에 올릴 토론: 엔진이 지금 돌리는 것 → 판정 대기 → 다음 라운드를 기다리는 것
function stageFor(b: DebateBoard): StageInput {
  const [num, live] = Object.entries(b.live ?? {})[0] ?? []
  const issue = (n: number) => b.issues.find(i => i.number === n)
  const caption = (i?: DebateIssue, n?: number) => `#${i?.number ?? n} ${i?.title ?? ''}`.trim()
  const byRound = (r: number) => (r <= 1 ? 'r1' : r === 2 ? 'r2' : 'r3') as StageInput['stage']
  if (num && live) {
    const stage = live.template === 'r1' || live.template === 'r2' ? live.template : 'r3'
    return { stage, caption: caption(issue(Number(num)), Number(num)), jobs: live.jobs as { claude?: JobState; gemini?: JobState } }
  }
  const waiting = b.issues.find(i => !i.isDecided && i.phase === '판정 대기')
  if (waiting) return { stage: 'waiting', caption: caption(waiting) }
  const queued = b.issues.find(i => !i.isDecided && /라운드 대기|시작 대기/.test(i.phase))
  if (queued) return { stage: byRound(Number(queued.phase.match(/(\d+)라운드/)?.[1] ?? 1)), caption: caption(queued) }
  return { stage: 'idle', caption: '진행 중인 토론 없음' }
}

let helper = 'C:/dev/debate-relay/hooks/debate.py' // session.start 에서 설정 home 또는 자기 사본으로 다시 정한다

// Mac·Linux 는 python3, Windows 는 python (python3 는 스토어 안내용 가짜일 수 있음). 3.11+(tomllib) 인 쪽을 쓴다
let python: string | null = null

async function pickPython($: EngineInterface): Promise<string> {
  for (const cmd of ['python3', 'python']) {
    try {
      const r = await $.process.run([cmd, '-c', 'import sys; sys.exit(sys.version_info < (3, 11))'], { timeoutMs: 15_000 })
      if (r.exitCode === 0) return cmd
    } catch {
      // 실행 파일 없음
    }
  }
  return 'python' // 둘 다 안 되면 실제 호출의 오류 메시지를 패널에 보인다
}

async function py($: EngineInterface, args: string[]): Promise<string> {
  python ??= await pickPython($)
  const r = await $.process.run([python, helper, ...args], { timeoutMs: 90_000 })
  if (r.exitCode !== 0) throw new Error((r.stderr || r.stdout).trim().slice(0, 400) || `exit ${r.exitCode}`)
  return r.stdout
}

let nextAt = 0 // 다음 자동 새로고침 시각(ms). pollMs 로 정한다

async function refresh($: EngineInterface): Promise<void> {
  await update($, status, () => '불러오는 중…')
  try {
    const data = JSON.parse(await py($, ['board'])) as DebateBoard
    await update($, board, () => data)
    await update($, status, () => '')
    nextAt = Date.now() + pollMs(data)
  } catch (err) {
    await update($, status, () => `불러오기 실패: ${String(err)}`)
    nextAt = Date.now() + pollMs(null)
  }
}

async function loadThread($: EngineInterface, n: number): Promise<void> {
  await update($, view, v => ({ ...v, mode: 'full' as const }))
  await update($, thread, () => null)
  try {
    const text = await py($, ['thread', String(n)])
    await update($, thread, () => ({ number: n, text }))
  } catch (err) {
    await update($, thread, () => ({ number: n, text: `불러오기 실패: ${String(err)}` }))
  }
}

// 현황판(docs/status.md, main): 사람이 정리한 미결정·보류·백로그
async function loadStatusMd($: EngineInterface): Promise<void> {
  await update($, view, v => ({ ...v, tab: 'board' as const }))
  try {
    const text = await py($, ['statusmd'])
    await update($, statusMd, () => text)
  } catch (err) {
    await update($, statusMd, () => `불러오기 실패: ${String(err)}`)
  }
}

function openPane($: EngineInterface) {
  return $.ui.open({ id: PANE, title: '토론 보드' })
}

async function findHelper($: EngineInterface, setting: string | undefined) {
  let root: string | undefined
  try {
    root = (await $.process.hookEnv()).CLAUDE_PLUGIN_ROOT
  } catch {
    root = undefined // 못 얻으면 기본 경로
  }
  helper = `${homeFrom(setting, root)}/hooks/debate.py`
}

export const register: Register = (on, options) => {
  const setting = typeof options.home === 'string' ? options.home : undefined
  helper = `${homeFrom(setting, undefined)}/hooks/debate.py`

  on('session.start', async ($, e, next) => {
    const started = await next(e)
    await findHelper($, setting)
    await $.command.register({ name: 'debate-board', description: '토론 보드 패널 열기 (이슈·요약·미결정)' })
    void refresh($)
    $.clock.every(20_000, () => { if (Date.now() >= nextAt) void refresh($) }) // gh 조회만, 토큰 0
    void openPane($)
    return started
  })

  on('command.run', { command: 'debate-board' }, async $ => {
    const r = await openPane($)
    void refresh($)
    return { text: r.isPlaced ? '토론 보드를 열었습니다.' : `패널을 띄울 수 없습니다: ${r.reason}` }
  })

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const els = $.ui.resolve(e)
    const { Box, Text, Button, Markdown, Link } = els
    const Svg = 'Svg' in els ? els.Svg : undefined // 터미널은 Svg 를 그리지 않는다
    const b = await read($, board)
    const v = await read($, view)
    const st = await read($, status)
    const issues = b?.issues ?? []
    const open = issues.filter(i => !i.isDecided && i.decisions.length > 0)
    const go = (patch: Partial<DebateView>) => () => update($, view, cur => ({ ...cur, ...patch }))
    const counts = { waiting: 0, active: 0, todo: 0, done: 0, error: 0 } as Record<Kind, number>
    for (const i of issues) counts[kindOf(i) === 'error' ? 'active' : kindOf(i)]++

    const dot = (k: Kind) => <Text color={KIND[k].color}>●</Text>

    // ── 탭: 지금 탭은 글자, 나머지는 버튼
    const tabs: [DebateView['tab'], string, () => unknown][] = [
      ['list', '토론 목록', go({ tab: 'list' })],
      ['open', `미결정 ${open.length}`, go({ tab: 'open' })],
      ['board', '현황판', () => loadStatusMd($)],
    ]
    const current = v.tab === 'detail' ? 'list' : v.tab

    const failed = st.startsWith('불러오기 실패')
    const alive = b?.engine.includes('동작 중')
    const header = (
      <Box flexDirection="column" gap={1}>
        <Box flexDirection="row" justifyContent="space-between">
          <Text bold>토론 보드</Text>
          <Text>
            <Text color={failed ? 'error' : alive ? 'success' : 'warning'}>● </Text>
            <Text dimColor>{st || (b ? `${b.engine.replace('엔진: ', '엔진 ')} · ${b.fetchedAt.slice(11, 16)}` : '')}</Text>
          </Text>
        </Box>
        {b && Svg && v.tab !== 'detail' && (() => {
          const s = stageFor(b)
          return <Svg source={stageSvg(s)} alt={`토론 무대: ${s.caption}, ${s.stage}`} />
        })()}
        {b && (Svg
          ? <Svg source={kpiSvg(counts)} alt={`판정 대기 ${counts.waiting}, 진행 중 ${counts.active}, 토론 전 ${counts.todo}, 결정됨 ${counts.done}`} />
          : <Text dimColor>{`판정 대기 ${counts.waiting} · 진행 중 ${counts.active} · 토론 전 ${counts.todo} · 결정됨 ${counts.done}`}</Text>)}
        <Box flexDirection="row" gap={1} alignItems="center">
          {tabs.map(([id, label, press]) => id === current
            ? <Text key={`tab-${id}-on`} bold underline>{label}</Text>
            : <Button key={`tab-${id}`} onPress={press}>{label}</Button>)}
          <Button key="refresh" onPress={() => (v.tab === 'board' ? loadStatusMd($) : refresh($))}>↻</Button>
        </Box>
      </Box>
    )

    // ── 카드: 회색 테두리, 제목은 글자, 오른쪽 [보기]
    const card = (i: DebateIssue) => (
      <Box key={`card-${i.number}`} flexDirection="column" borderStyle="round" borderColor="border" borderDimColor paddingX={1}>
        <Box flexDirection="row" justifyContent="space-between" gap={1}>
          <Text wrap="wrap"><Text dimColor>{`#${i.number} `}</Text><Text bold>{i.title}</Text></Text>
          <Button key={`issue-${i.number}`} onPress={go({ tab: 'detail', issue: i.number, mode: 'summary' })}>보기</Button>
        </Box>
        <Box flexDirection="row" justifyContent="space-between">
          <Text>{dot(kindOf(i))}<Text dimColor>{` ${metaText(i)}`}</Text></Text>
          <Text dimColor>{MODEL_ORDER.filter(m => i.models[m as 'claude']).map(m => MODELS[m]!.name).join(' · ')}</Text>
        </Box>
      </Box>
    )

    // ── 모델 의견 상자: 회색 테두리, 모델 이름 앞 색 점
    const modelBox = (key: string, model: string, round: number, text: string) => (
      <Box key={key} flexDirection="column" borderStyle="round" borderColor="border" borderDimColor paddingX={1}>
        <Text><Text color={MODELS[model]?.color}>● </Text><Text bold>{MODELS[model]?.name ?? model}</Text><Text dimColor>{`  ${roundText(round)}`}</Text></Text>
        <Markdown text={text} />
      </Box>
    )

    let body
    if (!b) {
      body = <Text dimColor>{st ? '' : '불러오는 중…'}</Text>
    } else if (v.tab === 'board') {
      const md = await read($, statusMd)
      body = md === null ? <Text dimColor>불러오는 중…</Text> : <Markdown text={md} />
    } else if (v.tab === 'open') {
      body = open.length === 0
        ? <Text dimColor>미결정 사항이 없습니다.</Text>
        : (
          <Box flexDirection="column" gap={2}>
            {open.map(i => (
              <Box key={`open-${i.number}`} flexDirection="column" gap={1}>
                <Text>{dot(kindOf(i))} <Text dimColor>{`#${i.number} `}</Text><Text bold>{i.title}</Text></Text>
                {i.decisions.map((d, k) => modelBox(`dec-${i.number}-${k}`, d.model, d.round, d.text))}
                <Box flexDirection="row" gap={1}>
                  <Button key={`plan-${i.number}`} variant="primary" onPress={() => $.prompt.fill({ text: planPrompt(i) })}>이 안건으로 기획</Button>
                  <Button key={`detail-${i.number}`} onPress={go({ tab: 'detail', issue: i.number, mode: 'summary' })}>자세히</Button>
                </Box>
              </Box>
            ))}
          </Box>
        )
    } else if (v.tab === 'detail' && issues.some(i => i.number === v.issue)) {
      const i = issues.find(x => x.number === v.issue)!
      const t = await read($, thread)
      const heads: string[] = []
      for (const m of Object.values(i.models)) for (const [head] of m?.sections ?? []) if (!heads.includes(head)) heads.push(head)
      body = (
        <Box flexDirection="column" gap={1}>
          <Box flexDirection="row" gap={1} alignItems="center">
            <Button key="back" onPress={go({ tab: 'list' })}>← 목록</Button>
            {v.mode === 'summary'
              ? <><Text key="mode-summary-on" bold underline>요약</Text><Button key="mode-full" onPress={() => loadThread($, i.number)}>전체</Button></>
              : <><Button key="mode-summary" onPress={go({ mode: 'summary' })}>요약</Button><Text key="mode-full-on" bold underline>전체</Text></>}
            {i.decisions.length > 0 && !i.isDecided && (
              <Button key="plan" variant="primary" onPress={() => $.prompt.fill({ text: planPrompt(i) })}>기획</Button>
            )}
          </Box>
          <Box flexDirection="column">
            <Text wrap="wrap"><Text dimColor>{`#${i.number} `}</Text><Text bold>{i.title}</Text></Text>
            <Box flexDirection="row" justifyContent="space-between">
              <Text>{dot(kindOf(i))}<Text dimColor>{` ${metaText(i)}`}</Text></Text>
              <Link href={i.url}>GitHub ↗</Link>
            </Box>
          </Box>
          {v.mode === 'full'
            ? t?.number === i.number ? <Markdown text={t.text} /> : <Text dimColor>불러오는 중…</Text>
            : heads.length === 0
              ? <Text dimColor>아직 모델 의견이 없습니다.</Text>
              : heads.map(head => (
                <Box key={`sec-${head}`} flexDirection="column" gap={1}>
                  <Text bold>{head}</Text>
                  {MODEL_ORDER.map(m => {
                    const mv = i.models[m as 'claude']
                    const s = mv?.sections.find(([x]) => x === head)
                    return s ? modelBox(`sec-${head}-${m}`, m, mv!.round, s[1]) : null
                  })}
                </Box>
              ))}
        </Box>
      )
    } else {
      const groups: [Kind, DebateIssue[]][] = [
        ['waiting', issues.filter(i => kindOf(i) === 'waiting')],
        ['active', issues.filter(i => kindOf(i) === 'active' || kindOf(i) === 'error')],
        ['todo', issues.filter(i => kindOf(i) === 'todo')],
      ]
      const decided = issues.filter(i => i.isDecided)
      body = (
        <Box flexDirection="column" gap={1}>
          {issues.length === 0 && <Text dimColor>토론 이슈가 없습니다.</Text>}
          {groups.filter(([, l]) => l.length > 0).map(([k, list]) => (
            <Box key={`group-${k}`} flexDirection="column">
              <Text>{dot(k)} <Text bold>{KIND[k].label}</Text><Text dimColor>{`  ${list.length}`}</Text></Text>
              {list.map(card)}
            </Box>
          ))}
          {decided.length > 0 && (
            <Box flexDirection="column">
              <Box flexDirection="row" gap={1} alignItems="center">
                <Text>{dot('done')} <Text bold>결정됨</Text><Text dimColor>{`  ${decided.length}`}</Text></Text>
                <Button key="toggle-decided" onPress={go({ showDecided: !v.showDecided })}>{v.showDecided ? '접기' : '펼치기'}</Button>
              </Box>
              {v.showDecided && decided.map(card)}
            </Box>
          )}
        </Box>
      )
    }

    return (
      <Box flexDirection="column" gap={1}>
        {header}
        {body}
      </Box>
    )
  })
}
