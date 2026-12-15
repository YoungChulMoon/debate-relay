import { expect, test } from 'claude-code/testing'
import { FAST_MS, SLOW_MS, pollMs } from './poll'

const issue = (phase: string, isDecided = false) => ({ number: 1, title: 't', url: '', phase, isDecided, round: 1, models: {} }) as never
const b = (issues: never[], live = {}) => ({ engine: '', fetchedAt: '', issues, live })

test('토론이 돌거나 기다리면 20초', () => {
  expect(pollMs(b([], { '10': {} }))).toBe(FAST_MS)
  expect(pollMs(b([issue('1라운드 대기')]))).toBe(FAST_MS)
  expect(pollMs(b([issue('시작 대기')]))).toBe(FAST_MS)
  expect(pollMs(null)).toBe(FAST_MS)
})

test('판정 대기·결정됨뿐이면 2분', () => {
  expect(pollMs(b([issue('판정 대기'), issue('결정됨', true)]))).toBe(SLOW_MS)
})
