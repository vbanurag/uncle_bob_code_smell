import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register, RenderElement } from 'claude-code'

import type { Band, Usage } from './types'

const band = atom({ plugin: 'uncle-bob', key: 'band' } as const, null)
const details = atom({ plugin: 'uncle-bob', key: 'details' } as const, false)
const minimized = atom({ plugin: 'uncle-bob', key: 'minimized' } as const, false)
const ZERO: Usage = { input: 0, output: 0, cache_read: 0, cache_write: 0 }
const sessionTok = atom({ plugin: 'uncle-bob', key: 'session' } as const, ZERO)

type Run = Usage & { turnId: string; cmd: string; model: string }
let run: Run | null = null // the uncle-bob turn in flight; subagent turns that end meanwhile count toward it

type ApiUsage = { input_tokens: number; output_tokens: number; cache_read_input_tokens: number; cache_creation_input_tokens: number }
export const add = (a: Usage, u: ApiUsage): Usage => ({
  input: a.input + u.input_tokens,
  output: a.output + u.output_tokens,
  cache_read: a.cache_read + u.cache_read_input_tokens,
  cache_write: a.cache_write + u.cache_creation_input_tokens,
})
export const sum = (u: Usage): number => u.input + u.output + u.cache_read + u.cache_write
export const fmtTok = (n: number): string =>
  n >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : n >= 1e3 ? `${(n / 1e3).toFixed(n >= 1e4 ? 0 : 1)}k` : String(n)
// A slash command, typed or expanded (<command-name>/uncle-bob:scan</command-name>); a prompt that only
// mentions the plugin ("push uncle-bob") or a path (~/project/uncle-bob/x) is not a run.
export const isUncleBob = (text: string): boolean => /(^|[\s>])\/uncle-bob(:[a-z-]+)?(?![\w/-])/i.test(text)
export const cmdOf = (text: string): string => (text.trim().split('\n')[0] ?? '').slice(0, 60)

const BARS = '▁▂▃▄▅▆▇█'

// Scores live on a fixed 0–10 scale, so the sparkline is not rescaled to its own max.
export const spark = (values: number[]): string =>
  values.map(v => BARS[Math.max(0, Math.min(BARS.length - 1, Math.round((v / 10) * (BARS.length - 1))))]).join('')

export const status = (v: number): { icon: string; label: string; color: 'success' | 'warning' | 'error' } =>
  v >= 8 ? { icon: '✓', label: 'healthy', color: 'success' } : v >= 6 ? { icon: '!', label: 'watch', color: 'warning' } : { icon: '✕', label: 'rot', color: 'error' }

export const delta = (d: number | null | undefined): string =>
  d === null || d === undefined || Math.abs(d) < 0.05 ? '' : d > 0 ? ` ▲${d.toFixed(1)}` : ` ▼${Math.abs(d).toFixed(1)}`

// Two score lines on the same 0–10 axis (design blue, clean-code orange), for surfaces with proportional fonts.
export const lines = (dp: number[], cc: number[], big = false): string => {
  const w = big ? 120 : 72
  const h = big ? 28 : 16
  const path = (vals: number[]) =>
    vals.map((v, i) => `${vals.length > 1 ? ((i * w) / (vals.length - 1)).toFixed(1) : w / 2},${(h - 1 - (v / 10) * (h - 2)).toFixed(1)}`).join(' ')
  const line = (vals: number[], color: string) => {
    const [only] = vals
    if (only === undefined) return '' // no scans recorded yet
    return vals.length > 1
      ? `<polyline points="${path(vals)}" fill="none" stroke="${color}" stroke-width="2" stroke-linejoin="round"/>`
      : `<circle cx="${w / 2}" cy="${(h - 1 - (only / 10) * (h - 2)).toFixed(1)}" r="2.5" fill="${color}"/>`
  }
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}">${line(dp, '#338ced')}${line(cc, '#e76624')}</svg>`
}

// Reads the project's last scan via report.py --band (no rescan); a failure keeps the last figures.
async function refresh($: EngineInterface): Promise<void> {
  const root = await $.session.root()
  const ran = await $.process
    .run(['python3', '-I', `${$.plugin.root}/skills/uncle-bob/scripts/report.py`, '--band', root])
    .catch(() => undefined)
  if (!ran || ran.exitCode !== 0) return
  try {
    const next: Band = JSON.parse(ran.stdout.trim().split('\n').pop() ?? '')
    await update($, band, () => next)
  } catch {
    // Unparseable output: keep what the band showed.
  }
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    const result = await next(e)
    const saved = (await $.store.get('details')) === true
    await update($, details, () => saved)
    const min = (await $.store.get('minimized')) === true
    await update($, minimized, () => min)
    void refresh($)
    return result
  })

  on('turn.start', async ($, e, next) => {
    const result = await next(e)
    if (e.agentId === undefined && isUncleBob(e.text)) run = { turnId: e.turnId, cmd: cmdOf(e.text), model: '', ...ZERO }
    return result
  })

  on('turn.complete', async ($, e, next) => {
    const result = await next(e)
    if (e.usage) {
      const u = e.usage
      await update($, sessionTok, s => add(s, u))
      if (run && (e.turnId === run.turnId || e.agentId !== undefined)) run = { ...run, ...add(run, u), model: u.model }
    }
    if (e.agentId !== undefined) return result
    if (run && e.turnId === run.turnId) {
      const done = run
      run = null
      const root = await $.session.root()
      // Real API counts for this run go to <repo>/.uncle-bob/usage.jsonl, where the dashboard reads them.
      await $.process
        .run(['python3', '-I', `${$.plugin.root}/skills/uncle-bob/scripts/report.py`, '--record-usage', root, JSON.stringify(done)])
        .catch(() => undefined)
    }
    void refresh($) // a scan or an improve finishes with the main turn
    return result
  })

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    const below = await next(e)
    const b = await read($, band)
    // Nothing to say outside Python repos that were never scanned.
    if (e.props.hasSurvey || b === null || (!b.scanned && !b.python)) return below

    const isOpen = await read($, details)
    const isMin = await read($, minimized)
    const sess = await read($, sessionTok)
    const { Box, Text, Button } = $.ui.resolve(e)
    const isTerminal = e.surface === 'terminal'
    const width = isTerminal ? e.props.bodyColumns : undefined

    const run = (command: string, args = '') => $.command.run({ command, args })
    const open = (path: string, what: string) =>
      $.process.run(['open', path]).catch(() => $.ui.toast(`uncle-bob: could not open the ${what}`))
    const toggle = async () => {
      const value = !(await read($, details))
      await update($, details, () => value)
      await $.store.set('details', value)
    }
    const toggleMin = async () => {
      const value = !(await read($, minimized))
      await update($, minimized, () => value)
      await $.store.set('minimized', value)
    }

    // Other plugins' bands stay, under this one.
    const stack = (mine: RenderElement): RenderElement => (
      <Box flexDirection="column">
        {mine}
        {below}
      </Box>
    )
    const rule = (
      <Text dimColor wrap="truncate-end">
        {'─'.repeat(e.props.bodyColumns)}
      </Text>
    )
    const worst = b.areas?.[0]
    const t = b.tokens
    const header = (
      <Box flexDirection="row" alignItems="center" gap={1}>
        <Text>
          <Text color="suggestion">{'{✓} '}</Text>
          <Text bold>uncle-bob</Text>
          <Text dimColor> · {b.project}</Text>
          {b.stale && <Text color="warning"> · stale</Text>}
        </Text>
        <Box flexGrow={1} />
        {!isMin && b.scanned && b.report && <Button key="open" plain label="Open" onPress={() => open(b.report!, 'report')} />}
        {!isMin && <Button key="hub" plain label="Portfolio" onPress={() => open(b.hub, 'portfolio')} />}
        {!isMin && <Button key="scan" plain label={b.scanned ? 'Rescan' : 'Scan'} onPress={() => run('uncle-bob:scan')} />}
        {!isMin && worst && <Button key="improve" plain label="Improve" onPress={() => run('uncle-bob:improve', worst.id)} />}
        {!isMin && b.scanned && <Button key="details" plain label={isOpen ? 'Less' : 'Details'} onPress={toggle} />}
        <Button key="min" plain label={isMin ? 'Expand' : 'Minimize'} onPress={toggleMin} />
      </Box>
    )

    if (isMin || !b.scanned) {
      return stack(
        <Box flexDirection="column" width={width} marginTop={1}>
          {rule}
          {header}
          {!isMin && <Text dimColor>Not scanned yet. Scan scores this repo against Martin's design principles and Clean Code.</Text>}
        </Box>,
      )
    }

    const dp = b.dp ?? 0
    const cc = b.cc ?? 0
    const sep = <Text dimColor> │ </Text>
    const score = (label: string, v: number, d: number | null | undefined) => {
      const s = status(v)
      return (
        <Text>
          <Text dimColor>{label} </Text>
          <Text bold color={s.color}>
            {v.toFixed(1)}
          </Text>
          <Text color={s.color}> {s.icon}</Text>
          <Text dimColor>{delta(d)}</Text>
        </Text>
      )
    }
    const trend = (big: boolean): RenderElement => {
      const dpT = b.trend_dp ?? []
      const ccT = b.trend_cc ?? []
      if (isTerminal) return <Text color="suggestion">{spark(dpT)}</Text>
      const { Svg } = $.ui.resolve(e)
      const alt = `Score history, last ${dpT.length} scans. Martin design: ${dpT.join(', ')}. Clean Code: ${ccT.join(', ')}`
      return <Svg source={lines(dpT, ccT, big)} alt={alt} width={big ? 120 : 72} height={big ? 28 : 16} />
    }

    if (!isOpen) {
      return stack(
        <Box flexDirection="column" width={width} marginTop={1}>
          {rule}
          {header}
          <Box flexDirection="row" alignItems="center" flexWrap="wrap">
            {score('Design', dp, b.dp_delta)}
            {sep}
            {score('Clean', cc, b.cc_delta)}
            {sep}
            <Text>
              <Text bold>{b.n_areas ?? 0}</Text>
              <Text dimColor> areas</Text>
            </Text>
            {worst && sep}
            {worst && (
              <Text wrap="truncate-end">
                <Text dimColor>worst </Text>
                <Text color={status(worst.score).color}>[{worst.tag}]</Text>
                <Text> {worst.title} </Text>
                <Text bold>{worst.score.toFixed(1)}</Text>
              </Text>
            )}
            {sep}
            {trend(false)}
            {sep}
            <Text>
              <Text bold>{fmtTok(sum(sess))}</Text>
              <Text dimColor> tok session</Text>
              {(t?.saved ?? 0) > 0 && <Text dimColor> · graph saved ≈{fmtTok(t?.saved ?? 0)}</Text>}
            </Text>
          </Box>
        </Box>,
      )
    }

    const cols = [
      { key: 'dp', label: 'Martin design', value: dp.toFixed(1), color: status(dp).color, sub: `${status(dp).icon} ${status(dp).label}${delta(b.dp_delta)}` },
      { key: 'cc', label: 'Clean Code', value: cc.toFixed(1), color: status(cc).color, sub: `${status(cc).icon} ${status(cc).label}${delta(b.cc_delta)}` },
      {
        key: 'tok',
        label: 'Tokens · session',
        value: fmtTok(sum(sess)),
        color: undefined,
        sub: `out ${fmtTok(sess.output)} · uncle-bob ${fmtTok(t?.runs_total ?? 0)}${t?.last ? ` (last ${fmtTok(t.last.total)})` : ''}`,
      },
      {
        key: 'graph',
        label: 'Code graph',
        value: `≈${fmtTok(t?.saved ?? 0)} saved`,
        color: undefined,
        sub: `${t?.symbols ?? 0} symbols · outline ${fmtTok(t?.outline ?? 0)} of ${fmtTok(t?.repo ?? 0)}`,
      },
      { key: 'scan', label: 'Last scan', value: b.sha ?? '-', color: b.stale ? ('warning' as const) : undefined, sub: b.stale ? `${b.when} · code changed since` : (b.when ?? '') },
    ]
    const colSize = width === undefined ? { flexGrow: 1 } : { width: Math.max(14, Math.floor((width - 60) / cols.length) - 2) }

    return stack(
      <Box flexDirection="column" width={width} marginTop={1}>
        {rule}
        {header}
        <Box flexDirection="row" gap={2} marginTop={1}>
          {cols.map(c => (
            <Box key={c.key} flexDirection="column" {...colSize}>
              <Text dimColor>{c.label}</Text>
              <Text bold color={c.color}>
                {c.value}
              </Text>
              <Text dimColor wrap="truncate-end">
                {c.sub}
              </Text>
            </Box>
          ))}
          <Box key="areas" flexDirection="column" flexGrow={1}>
            <Text dimColor>Top areas · {b.n_areas ?? 0} open</Text>
            {(b.areas ?? []).map(a => (
              <Text key={a.id} wrap="truncate-end">
                <Text color={status(a.score).color}>{a.score.toFixed(1)}</Text>
                <Text dimColor> [{a.tag}] </Text>
                <Text>{a.title}</Text>
              </Text>
            ))}
          </Box>
          <Box key="trend" flexDirection="column" flexShrink={0}>
            <Text dimColor>Trend</Text>
            {trend(true)}
            <Text dimColor>{(b.trend_dp ?? []).length} scans</Text>
          </Box>
        </Box>
      </Box>,
    )
  })
}
