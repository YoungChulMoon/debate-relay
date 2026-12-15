import { expect, test } from 'claude-code/testing'

const PANE = {
  plugin: 'debate-board',
  component: 'Pane',
  requestId: 'debate-board',
  props: {
    title: '토론 보드',
    isFocused: false,
    bodyColumns: 60,
    placement: 'dock',
    scroll: { offset: 0, bodyRows: 30 },
    view: {},
  },
} as const

const BOARD = {
  engine: '엔진: 동작 중',
  fetchedAt: '2026-12-09T13:00:00+09:00',
  issues: [
    {
      number: 15, title: '라운드 수', url: 'https://github.com/o/r/issues/15',
      phase: '판정 대기', isDecided: false, round: 3,
      models: {
        claude: { round: 3, sections: [['합의된 점', '- 2라운드'], ['대장 결정 필요', '1. A안']] },
        gemini: { round: 3, sections: [['대장 결정 필요', '1. B안']] },
      },
      decisions: [{ model: 'claude', round: 3, text: '1. A안' }, { model: 'gemini', round: 3, text: '1. B안' }],
    },
    {
      number: 1, title: '옛 결정', url: 'https://github.com/o/r/issues/1',
      phase: '결정됨', isDecided: true, round: 0, models: {}, decisions: [],
    },
  ],
}

const RUN = { stderr: '', isStdoutTruncated: false, isStderrTruncated: false }

test('목록 → 상세 요약 → 미결정, 모든 화면에서', async ($, on) => {
  on('command.register', () => ({ value: { command: 'debate-board' } }))
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('process.run', (_, e) => ({
    value: { ...RUN, exitCode: 0, stdout: e.argv.includes('statusmd') ? '# 논의 현황\n- #3 판정 대기' : JSON.stringify(BOARD) },
  }))
  on('clock.every', () => ({ value: undefined }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))

  await $.session.start({ cwd: '/', surface: 'vscode', isInteractive: true })

  for (const surface of ['terminal', 'desktop', 'vscode'] as const) {
    const ui = await $.ui.mount({ ...PANE, surface })
    expect(await ui.find({ type: 'Text', text: /판정 대기\s+1/ })).toBeDefined()
    // 결정됨은 접혀 있다가 펼친다
    expect(await ui.find({ key: 'issue-1' })).toBeUndefined()
    await ui.press({ key: 'toggle-decided' })
    expect(await ui.find({ key: 'issue-1' })).toBeDefined()
    await ui.press({ key: 'toggle-decided' })

    await ui.press({ key: 'issue-15' })
    const texts = (await ui.findAll({ type: 'Markdown' })).map(x => x.text).join('\n')
    expect(texts).toMatch(/A안[\s\S]*B안/)

    await ui.press({ key: 'tab-open' })
    expect(await ui.find({ key: 'plan-15' })).toBeDefined()

    await ui.press({ key: 'tab-board' })
    expect((await ui.find({ type: 'Markdown' }))?.text).toMatch(/#3 판정 대기/)

    await ui.press({ key: 'tab-list' })
    await ui.unmount()
  }
})

test('불러오기 실패는 패널에 보인다', async ($, on) => {
  on('command.register', () => ({ value: { command: 'debate-board' } }))
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('process.run', () => ({ value: { ...RUN, exitCode: 1, stdout: '', stderr: 'gh 인증 필요' } }))
  on('clock.every', () => ({ value: undefined }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))

  await $.session.start({ cwd: '/', surface: 'vscode', isInteractive: true })
  const ui = await $.ui.mount({ ...PANE, surface: 'vscode' })
  expect((await ui.find({ type: 'Text', text: /실패/ }))?.text).toMatch(/gh 인증 필요/)
  await ui.unmount()
})

test('python3 가 없거나 3.11 미만이면 python 으로 부른다', async ($, on) => {
  const calls: string[][] = []
  on('command.register', () => ({ value: { command: 'debate-board' } }))
  on('ui.open', () => ({ value: { isPlaced: true } }))
  on('process.run', (_, e) => {
    calls.push([...e.argv])
    const exitCode = e.argv[0] === 'python3' ? 1 : 0
    return { value: { ...RUN, exitCode, stdout: e.argv.includes('-c') ? '' : JSON.stringify(BOARD) } }
  })
  on('clock.every', () => ({ value: undefined }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))

  await $.session.start({ cwd: '/', surface: 'vscode', isInteractive: true })
  const ui = await $.ui.mount({ ...PANE, surface: 'vscode' })
  expect(await ui.find({ type: 'Text', text: /판정 대기\s+1/ })).toBeDefined()
  const board = calls.filter(a => a.includes('board'))
  expect(board.length).toBeGreaterThan(0)
  expect(board.every(a => a[0] === 'python')).toBe(true)
  await ui.unmount()
})
