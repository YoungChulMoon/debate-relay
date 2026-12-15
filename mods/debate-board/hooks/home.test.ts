import { expect, test } from 'claude-code/testing'
import { FALLBACK_HOME, homeFrom } from './home'

test('설정 home 이 가장 우선한다', () => {
  expect(homeFrom('D:\\work\\relay\\', 'C:/dev/a/mods/debate-board')).toBe('D:/work/relay')
})

test('설정이 비면 이 패널이 든 사본을 쓴다', () => {
  expect(homeFrom('', 'C:\\dev\\myproj-debate\\mods\\debate-board')).toBe('C:/dev/myproj-debate')
})

test('플러그인 캐시 사본과 알 수 없는 경로는 기본 경로로', () => {
  expect(homeFrom('', 'C:/Users/u/.claude/plugins/cache/debate-relay/debate-board/0.1.0')).toBe(FALLBACK_HOME)
  expect(homeFrom(undefined, undefined)).toBe(FALLBACK_HOME)
})
