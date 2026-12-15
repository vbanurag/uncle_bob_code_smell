import { expect, test } from 'claude-code/testing'

import { add, cmdOf, delta, fmtTok, isUncleBob, lines, spark, status, sum } from './register'

const SCANNED = {
  project: 'shop',
  python: true,
  scanned: true,
  hub: '/tmp/hub/index.html',
  dp: 7.6,
  cc: 8.5,
  dp_delta: 0.3,
  cc_delta: null,
  areas: [
    { id: 'cycles', tag: 'ADP', title: 'Break package import cycles', score: 4.4 },
    { id: 'big-files', tag: 'CC-V1', title: 'Split oversized modules', score: 5.0 },
  ],
  n_areas: 10,
  when: '2026-12-15 12:37',
  sha: 'abc1234',
  stale: true,
  report: '/tmp/shop/.uncle-bob/report.html',
  trend_dp: [7.0, 7.3, 7.6],
  trend_cc: [8.4, 8.5, 8.5],
  tokens: { repo: 407838, outline: 29042, symbols: 1695, calls: 2623, saved: 123400, queries: 12, runs: 3, runs_total: 85000, last: { cmd: '/uncle-bob:scan', output: 4000, total: 41000 } },
}
const SESSION = { input: 1200, output: 34000, cache_read: 900000, cache_write: 60000 }

const BAND = {
  plugin: 'uncle-bob',
  component: 'AbovePrompt',
  requestId: 'above',
  props: { hasSurvey: false, isCollapsed: false, isWorking: false, maxRows: 6, bodyColumns: 120, scroll: { offset: 0, bodyRows: 6 }, view: {} },
} as const

const seed = (value: object | null, extra: Record<string, boolean> = {}) => (_: unknown, e: { key: string }) => ({
  value: { value: e.key === 'band' ? value : e.key === 'session' ? SESSION : (extra[e.key] ?? false), version: 1 },
})

test('helpers', () => {
  expect(spark([0, 5, 10])).toBe('▁▅█')
  expect(status(8).label).toBe('healthy')
  expect(status(6.4).color).toBe('warning')
  expect(status(4.4).icon).toBe('✕')
  expect(delta(0.3)).toBe(' ▲0.3')
  expect(delta(-1.25)).toBe(' ▼1.3')
  expect(delta(0)).toBe('')
  expect(delta(null)).toBe('')
  const svg = lines([7, 8], [8, 9], true)
  expect(svg.match(/<polyline/g)?.length).toBe(2)
  expect(lines([7], [8])).toContain('<circle')
  expect(lines([], [])).not.toContain('<polyline')
  const u = add({ input: 1, output: 2, cache_read: 3, cache_write: 4 }, { input_tokens: 10, output_tokens: 20, cache_read_input_tokens: 30, cache_creation_input_tokens: 40 })
  expect(sum(u)).toBe(110)
  expect(fmtTok(995200)).toBe('995k')
  expect(fmtTok(1_250_000)).toBe('1.3M')
  expect(fmtTok(4200)).toBe('4.2k')
  expect(isUncleBob('/uncle-bob:scan app')).toBe(true)
  expect(isUncleBob('fix the login bug')).toBe(false)
  expect(isUncleBob('<command-name>/uncle-bob:review</command-name>')).toBe(true)
  expect(isUncleBob('/uncle-bob')).toBe(true)
  expect(isUncleBob('push uncle-bob to github')).toBe(false)
  expect(isUncleBob('open ~/project/uncle-bob/README.md')).toBe(false)
  expect(cmdOf('  /uncle-bob:improve cycles\nmore')).toBe('/uncle-bob:improve cycles')
})

test('scanned: scores, worst area, stale flag, and the bands beneath stay', async ($, on) => {
  on('state.get', seed(SCANNED))
  on('ui.render', ($, e) => {
    const { Text } = $.ui.resolve(e)
    return <Text>journal band</Text>
  })
  for (const surface of ['terminal', 'desktop', 'vscode'] as const) {
    const ui = await $.ui.mount({ ...BAND, surface })
    expect(await ui.find({ type: 'Text', text: /uncle-bob/ })).toBeTruthy()
    expect(await ui.find({ type: 'Text', text: /7\.6/ })).toBeTruthy()
    expect(await ui.find({ type: 'Text', text: /▲0\.3/ })).toBeTruthy()
    expect(await ui.find({ type: 'Text', text: /Break package import cycles/ })).toBeTruthy()
    expect(await ui.find({ type: 'Text', text: /stale/ })).toBeTruthy()
    expect(await ui.find({ type: 'Button', text: /^Improve$/ })).toBeTruthy()
    expect(await ui.find({ type: 'Button', text: /^Rescan$/ })).toBeTruthy()
    expect(await ui.find({ type: 'Text', text: /journal band/ })).toBeTruthy()
    expect(await ui.find({ type: 'Text', text: /995k/ })).toBeTruthy()
    expect(await ui.find({ type: 'Text', text: /graph saved ≈123k/ })).toBeTruthy()
    expect(Boolean(await ui.find({ type: 'Svg' }))).toBe(surface !== 'terminal')
    await ui.unmount()
  }
})

test('details: three columns and the top areas', async ($, on) => {
  on('state.get', seed(SCANNED, { details: true }))
  const ui = await $.ui.mount({ ...BAND, surface: 'desktop' })
  expect(await ui.find({ type: 'Text', text: /Martin design/ })).toBeTruthy()
  expect(await ui.find({ type: 'Text', text: /code changed since/ })).toBeTruthy()
  expect(await ui.find({ type: 'Text', text: /Split oversized modules/ })).toBeTruthy()
  expect(await ui.find({ type: 'Text', text: /uncle-bob 85k \(last 41k\)/ })).toBeTruthy()
  expect(await ui.find({ type: 'Text', text: /1695 symbols · outline 29k of 408k/ })).toBeTruthy()
  expect(await ui.find({ type: 'Button', text: /^Less$/ })).toBeTruthy()
  await ui.unmount()
})

test('python repo never scanned: a Scan prompt, no scores', async ($, on) => {
  on('state.get', seed({ project: 'shop', python: true, scanned: false, hub: '/tmp/hub/index.html' }))
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect(await ui.find({ type: 'Button', text: /^Scan$/ })).toBeTruthy()
  expect(await ui.find({ type: 'Text', text: /Not scanned yet/ })).toBeTruthy()
  expect(await ui.find({ type: 'Button', text: /^Improve$/ })).toBeFalsy()
  await ui.unmount()
})

test('not python and never scanned, or no figures yet: only the bands beneath', async ($, on) => {
  on('state.get', seed({ project: 'site', python: false, scanned: false, hub: '/tmp/hub/index.html' }))
  on('ui.render', ($, e) => {
    const { Text } = $.ui.resolve(e)
    return <Text>journal band</Text>
  })
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect(await ui.find({ type: 'Text', text: /uncle-bob/ })).toBeFalsy()
  expect(await ui.find({ type: 'Text', text: /journal band/ })).toBeTruthy()
  await ui.unmount()
})

test('minimized: header with Expand only', async ($, on) => {
  on('state.get', seed(SCANNED, { minimized: true }))
  const ui = await $.ui.mount({ ...BAND, surface: 'vscode' })
  expect(await ui.find({ type: 'Button', text: /^Expand$/ })).toBeTruthy()
  expect(await ui.find({ type: 'Button', text: /^Improve$/ })).toBeFalsy()
  expect(await ui.find({ type: 'Text', text: /areas/ })).toBeFalsy()
  await ui.unmount()
})
