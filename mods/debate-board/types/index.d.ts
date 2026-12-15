export type DebateModel = { round: number; sections: [string, string][] }
export type DebateIssue = {
  number: number
  title: string
  url: string
  phase: string
  isDecided: boolean
  round: number
  models: { claude?: DebateModel; gemini?: DebateModel }
  decisions: { model: string; round: number; text: string }[]
}
export type DebateLive = { round: number; template: string; jobs: { claude?: string; gemini?: string } }
export type DebateBoard = { engine: string; fetchedAt: string; issues: DebateIssue[]; live?: Record<string, DebateLive> }
export type DebateView = { tab: 'list' | 'open' | 'board' | 'detail'; issue?: number; mode: 'summary' | 'full'; showDecided?: boolean }
export type DebateThread = { number: number; text: string }

declare module 'claude-code' {
  interface PluginState {
    'debate-board': {
      board: Shaped<DebateBoard | null>
      view: Shaped<DebateView>
      thread: Shaped<DebateThread | null>
      status: Shaped<string>
      statusMd: Shaped<string | null>
    }
  }
}
