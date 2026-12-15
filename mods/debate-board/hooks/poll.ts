import type { DebateBoard } from '../types'

export const FAST_MS = 20_000 // 토론이 돌거나 다음 라운드를 기다릴 때
export const SLOW_MS = 120_000 // 그 밖에는 gh 조회를 아낀다

// 패널 그림이 가끔 빠지거나 멈추는데, 다시 읽어 그리면 돌아온다: 토론 중엔 자주 다시 읽는다
export function pollMs(b: DebateBoard | null): number {
  if (!b) return FAST_MS // 불러오기 실패도 빨리 재시도
  if (Object.keys(b.live ?? {}).length) return FAST_MS
  return b.issues.some(i => !i.isDecided && /실행 중|라운드 대기|시작 대기/.test(i.phase)) ? FAST_MS : SLOW_MS
}
