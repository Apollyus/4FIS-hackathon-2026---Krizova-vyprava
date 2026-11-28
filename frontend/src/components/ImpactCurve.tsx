// Lab – křivka dopadu: jednu páku jedné události projede v řadě hodnot (jen simulace, bez datasetu)
// a ukáže, jak se mění tržby proti stejnému světu bez této události. Volitelně s nejistotou (víc náhod).
import { Button, Checkbox, NumberInput, Select, Table } from '@mantine/core'
import { useMutation } from '@tanstack/react-query'
import { Activity, Play } from 'lucide-react'
import { useState } from 'react'
import { Area, CartesianGrid, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '../api/client.ts'
import type { Scenario, ScenarioEvent, SweepResult } from '../api/types.ts'
import { ChartTooltip, Legend, paddedDomain } from './charts.tsx'
import { useLastMutation } from '../generation.ts'
import { ErrorNote, Loading, Note, Panel } from './ui.tsx'
import { EVENT_KINDS, dayToDate } from '../events.ts'
import { decimal, integer, longDate, pct, signedPct } from '../format.ts'

export type Lever = { field: string; label: string; unit: string; from: number; to: number; min: number; max: number }

/** Páky, které jde u události projet: síla + časování. */
function leversFor(event: ScenarioEvent, scenario: Scenario): Lever[] {
  const kind = EVENT_KINDS[event.type]
  const days = scenario.period.days
  return [
    { field: kind.param, label: kind.strength, unit: kind.unit, from: Math.max(kind.min, -50), to: kind.max, min: kind.min, max: Math.max(kind.max, 60) },
    { field: 'start_day', label: 'Začátek události', unit: 'den', from: 0, to: Math.max(1, days - 30), min: 0, max: days - 1 },
    { field: 'ramp_days', label: 'Náběh do plné síly', unit: 'dní', from: 0, to: 28, min: 0, max: days },
    { field: 'duration_days', label: 'Délka trvání (0 = do konce)', unit: 'dní', from: 14, to: days, min: 0, max: days },
  ]
}

const linspace = (from: number, to: number, steps: number) =>
  [...new Set(Array.from({ length: steps }, (_, i) => Math.round(from + ((to - from) * i) / (steps - 1))))]

// Výpočet křivky přežije odchod ze stránky (i přepnutí na Pokusy): stav drží globální MutationCache
// pod klíčem běhu, ne komponenta. Po návratu se ukáže, že se pořád počítá, nebo hotová křivka.
type SweepVars = { event_id: string; field: string; values: number[]; seeds: number; from: number; to: number; steps: string }
const sweepKey = (runId: string) => ['sweep', runId] as const

export default function ImpactCurve({ runId, scenario, names }: { runId: string; scenario: Scenario; names: (id: string) => string }) {
  const events = scenario.events
  const last = useLastMutation<SweepResult, SweepVars>(sweepKey(runId))
  const prev = last?.variables                    // formulář po návratu začne tam, kde byl poslední výpočet
  const [eventId, setEventId] = useState(prev?.event_id ?? events[0].event_id)
  const event = events.find((e) => e.event_id === eventId) ?? events[0]
  const levers = leversFor(event, scenario)
  const [field, setField] = useState(prev?.field ?? levers[0].field)
  const lever = levers.find((l) => l.field === field) ?? levers[0]
  const [from, setFrom] = useState<number>(prev?.from ?? lever.from)
  const [to, setTo] = useState<number>(prev?.to ?? lever.to)
  const [steps, setSteps] = useState(prev?.steps ?? '8')
  const [uncertainty, setUncertainty] = useState((prev?.seeds ?? 1) > 1)
  const values = linspace(Math.min(from, to), Math.max(from, to), Number(steps))
  const seeds = uncertainty ? 5 : 1
  const run = useMutation({
    mutationKey: sweepKey(runId), gcTime: Infinity,
    mutationFn: (v: SweepVars) => api.sweep(runId, { event_id: v.event_id, field: v.field, values: v.values, seeds: v.seeds }),
  })
  const start = () => run.mutate({ event_id: event.event_id, field, values, seeds, from, to, steps })
  const pending = last?.status === 'pending'

  // výsledek se popisuje podle parametrů, se kterými se počítal (formulář mezitím mohl změnit páku)
  const shownEvent = events.find((e) => e.event_id === prev?.event_id) ?? event
  const shownLever = leversFor(shownEvent, scenario).find((l) => l.field === prev?.field) ?? lever
  const xLabel = (v: number) => (shownLever.field === 'start_day' ? longDate(dayToDate(scenario, v)) : `${v} ${shownLever.unit}`)

  const pickLever = (next: string, ev = event) => {
    const l = leversFor(ev, scenario).find((x) => x.field === next) ?? leversFor(ev, scenario)[0]
    setField(l.field); setFrom(l.from); setTo(l.to)
  }
  const eventLabel = (e: ScenarioEvent) => {
    const id = e.params[EVENT_KINDS[e.type].entity]
    return `${EVENT_KINDS[e.type].label}: ${id == null ? 'celá síť' : names(String(id))}`
  }

  return (
    <>
      <Panel icon={Activity} title="Křivka dopadu" subtitle="Jednu páku projedeme v řadě hodnot. Pro každou se svět nasimuluje znovu se stejnou náhodou a změří se, o kolik se změní tržby proti stejnému světu bez této události.">
        <div className="grid-fields wide">
          <Select label="Událost" allowDeselect={false} value={event.event_id}
            data={events.map((e) => ({ value: e.event_id, label: eventLabel(e) }))}
            onChange={(id) => { if (id) { const ev = events.find((e) => e.event_id === id)!; setEventId(id); pickLever(EVENT_KINDS[ev.type].param, ev) } }} />
          <Select label="Páka" allowDeselect={false} value={field} data={levers.map((l) => ({ value: l.field, label: l.label }))}
            onChange={(v) => v && pickLever(v)} />
          <NumberInput label={`Od (${lever.unit})`} min={lever.min} max={lever.max} value={from} onChange={(v) => setFrom(Number(v) || 0)} />
          <NumberInput label={`Do (${lever.unit})`} min={lever.min} max={lever.max} value={to} onChange={(v) => setTo(Number(v) || 0)} />
          <Select label="Počet bodů" allowDeselect={false} value={steps} data={['5', '8', '12']} onChange={(v) => v && setSteps(v)} />
        </div>
        <div className="row between">
          <Checkbox checked={uncertainty} onChange={(e) => setUncertainty(e.currentTarget.checked)}
            label="S nejistotou: každý bod 5× s jinou náhodou (pásmo 10.–90. percentil)" />
          <Button leftSection={<Play size={14} />} loading={pending} disabled={values.length < 2} onClick={start}>Spočítat křivku</Button>
        </div>
        {values.length < 2 && <span className="hint">„Od“ a „Do“ musí být různé, křivka potřebuje aspoň dvě hodnoty.</span>}
        <span className="hint">{values.length} {values.length < 5 ? 'hodnoty' : 'hodnot'}: {values.map((v) => (field === 'start_day' ? dayToDate(scenario, v).slice(5) : v)).join(', ')} · {values.length * seeds + seeds} simulací, asi {Math.max(2, Math.round((values.length * seeds + seeds) * 0.3))} s</span>
      </Panel>
      {pending && <Loading timer since={last?.submittedAt} title="Simuluji svět pro každou hodnotu" text="Můžete mezitím přejít jinam, výpočet poběží dál a výsledek tu najdete." />}
      {last?.status === 'error' && <ErrorNote title="Křivku se nepodařilo spočítat" error={last.error} onRetry={() => prev && run.mutate(prev)} />}
      {last?.status === 'success' && last.data && <CurveResult result={last.data} xLabel={xLabel} lever={shownLever} />}
    </>
  )
}

/** metric = svět z jiného oboru: dopad na jeho hlavní metriku, bez řádků konverze, zásob a stížností. */
export function CurveResult({ result, xLabel, lever, metric }: { result: SweepResult; xLabel: (v: number) => string; lever: Lever; metric?: string }) {
  const what = metric ? metric.toLowerCase() : 'tržeb'
  const pts = result.points
  const data = pts.map((p) => ({ value: p.value, p50: p.impact_pct.p50, low: p.impact_pct.p10, band: p.impact_pct.p90 - p.impact_pct.p10 }))
  const withBand = result.seeds > 1
  // nejcitlivější úsek = největší změna dopadu mezi dvěma sousedními body
  if (pts.length < 2) return <Panel title="Jak dopad roste s pákou"><p className="body-text">Křivka potřebuje aspoň dvě hodnoty páky.</p></Panel>
  let steepest = { from: pts[0], to: pts[1], delta: 0 }
  for (let i = 1; i < pts.length; i++) {
    const delta = pts[i].impact_pct.p50 - pts[i - 1].impact_pct.p50
    if (Math.abs(delta) > Math.abs(steepest.delta)) steepest = { from: pts[i - 1], to: pts[i], delta }
  }
  const last = pts[pts.length - 1], first = pts[0]
  const maxSpread = Math.max(...pts.map((p) => p.impact_pct.p90 - p.impact_pct.p10))
  const metricRows: { label: string; get: (p: SweepResult['points'][number]) => string }[] = [
    { label: metric ? `${metric} proti světu bez tohoto efektu` : 'Tržby proti světu bez této události', get: (p) => signedPct(p.impact_pct.p50) },
    ...(withBand ? [{ label: 'Rozptyl při jiné náhodě', get: (p: SweepResult['points'][number]) => `${decimal(p.impact_pct.p10, 1)} až ${decimal(p.impact_pct.p90, 1)}` }] : []),
    ...(metric ? [{ label: 'Počet záznamů', get: (p: SweepResult['points'][number]) => integer(p.metrics.visitors) }] : [
      { label: 'Konverze', get: (p: SweepResult['points'][number]) => `${pct(p.metrics.conversion * 100)} %` },
      { label: 'Dny bez zásob (prodejna × produkt)', get: (p: SweepResult['points'][number]) => integer(p.metrics.stockout_days) },
      { label: 'Stížnosti', get: (p: SweepResult['points'][number]) => integer(p.metrics.complaints) },
    ]),
  ]
  return (
    <Panel title="Jak dopad roste s pákou" subtitle={`Změna ${what} proti stejnému světu bez této jedné události (ostatní události zůstávají, proto se to nemusí rovnat dopadu ve „Vyhodnotit analýzu“). ${withBand ? 'Pásmo = 80 % výsledků při jiné náhodě.' : ''}`}>
      <Note tone="blue">
        {xLabel(first.value)} → {signedPct(first.impact_pct.p50)}, {xLabel(last.value)} → {signedPct(last.impact_pct.p50)}.{' '}
        Nejcitlivější je úsek <b>{xLabel(steepest.from.value)} až {xLabel(steepest.to.value)}</b>: dopad se tam změní o {decimal(Math.abs(steepest.delta), 1)} procentního bodu.
      </Note>
      {withBand && maxSpread < 0.5 && <Note tone="neutral">
        Pásmo nejistoty je úzké (nejvýš {decimal(maxSpread, 2)} procentního bodu): s událostí i bez ní se počítá se stejnou náhodou,
        takže se náhoda v rozdílu skoro vyruší. Dopad je tedy stabilní a nezávisí na tom, jak se zrovna chovali zákazníci.
      </Note>}
      <ResponsiveContainer width="100%" height={300}>
        <ComposedChart data={data} margin={{ top: 24, right: 16, left: 0, bottom: 0 }}>
          <CartesianGrid vertical={false} />
          <XAxis dataKey="value" type="number" domain={['dataMin', 'dataMax']} tickFormatter={xLabel} ticks={pts.map((p) => p.value)} />
          <YAxis width={64} tickFormatter={(v: number) => signedPct(v)} domain={paddedDomain(pts.flatMap((p) => [p.impact_pct.p10, p.impact_pct.p90, 0]))} />
          <Tooltip content={<ChartTooltip format={(v) => signedPct(v)} title={(v) => xLabel(Number(v))} hide={['low', 'band']} />} />
          <ReferenceLine y={0} stroke="var(--text-tertiary)" />
          {result.original != null && <ReferenceLine x={result.original} stroke="var(--accent)" strokeDasharray="4 4" label={{ value: 'teď', fill: 'var(--accent-ink)', position: 'top', fontSize: 12 }} />}
          {withBand && <Area dataKey="low" stackId="band" stroke="none" fill="transparent" isAnimationActive={false} />}
          {withBand && <Area dataKey="band" stackId="band" stroke="none" fill="var(--series-1)" fillOpacity={0.18} isAnimationActive={false} />}
          <Line dataKey="p50" name={metric ? `Dopad: ${metric.toLowerCase()}` : 'Dopad na tržby'} stroke="var(--series-1)" strokeWidth={2.5} dot={{ r: 3 }} isAnimationActive={false} />
        </ComposedChart>
      </ResponsiveContainer>
      <Legend items={[{ label: metric ? `Dopad: ${metric.toLowerCase()} (medián)` : 'Dopad na tržby (medián)', color: 'var(--series-1)' }, ...(withBand ? [{ label: 'Rozptyl při jiné náhodě', color: 'var(--accent-soft)' }] : []), ...(result.original != null ? [{ label: 'Současná hodnota', color: 'var(--accent)' }] : [])]} />
      <Table.ScrollContainer minWidth={560}>
        <Table className="data-table">
          <Table.Thead><Table.Tr><Table.Th>{lever.label}</Table.Th>{pts.map((p) => <Table.Th key={p.value} className="num">{xLabel(p.value)}</Table.Th>)}</Table.Tr></Table.Thead>
          <Table.Tbody>{metricRows.map((row) => (
            <Table.Tr key={row.label}><Table.Td>{row.label}</Table.Td>{pts.map((p) => <Table.Td key={p.value} className="num">{row.get(p)}</Table.Td>)}</Table.Tr>
          ))}</Table.Tbody>
        </Table>
      </Table.ScrollContainer>
    </Panel>
  )
}
