export type Area = { id: string; tag: string; title: string; score: number }

export type Usage = { input: number; output: number; cache_read: number; cache_write: number }

export type Tokens = {
  repo: number
  outline: number
  symbols: number
  calls: number
  saved: number
  queries: number
  runs: number
  runs_total: number
  last: { cmd: string; output: number; total: number } | null
}

export type Band = {
  project: string
  python: boolean
  scanned: boolean
  hub: string
  dp?: number
  cc?: number
  dp_delta?: number | null
  cc_delta?: number | null
  areas?: Area[]
  n_areas?: number
  when?: string
  sha?: string
  stale?: boolean
  report?: string
  trend_dp?: number[]
  trend_cc?: number[]
  tokens?: Tokens
}

declare module 'claude-code' {
  interface PluginState {
    'uncle-bob': { band: Band | null; details: boolean; minimized: boolean; session: Usage }
  }
}
