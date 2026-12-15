// 단독 사용: 프로젝트마다 debate-relay 사본 하나. 이 mod 는 <사본>/mods/debate-board 에서 돈다(2026-12-09 실측).
// 우선순위: 설정 home > 자기 사본 > C:/dev/debate-relay. 플러그인 캐시 사본은 낡은 복사본이라 쓰지 않는다.
export const FALLBACK_HOME = 'C:/dev/debate-relay'

export function homeFrom(setting: string | undefined, pluginRoot: string | undefined): string {
  const s = (setting ?? '').trim().replaceAll('\\', '/')
  if (s) return s.replace(/\/+$/, '')
  const root = (pluginRoot ?? '').replaceAll('\\', '/').replace(/\/+$/, '')
  const copy = /^(.*)\/mods\/[^/]+$/.exec(root)
  if (copy && !/\/\.claude\/plugins\/cache\//i.test(root)) return copy[1]!
  return FALLBACK_HOME
}
