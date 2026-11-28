// Lab – pokusy (libovolná změna událostí → nový běh → srovnání A s B, C, D… + kontrafaktuál) a křivka dopadu.  Vlastník: David.  Zadání: docs/tasks/03_david_ui.md
import { Accordion, Button, MultiSelect, SegmentedControl, Select, Table } from '@mantine/core'
import { useMutation, useQueries, useQuery, useQueryClient } from '@tanstack/react-query'
import { ChartLine, FlaskConical, Globe, Play, Plus, Scale, SlidersHorizontal } from 'lucide-react'
import { useState } from 'react'
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '../api/client.ts'
import type { CounterfactualRow, RunResult, Scenario, ScenarioEvent } from '../api/types.ts'
import EventEditor, { Timeline } from '../components/EventEditor.tsx'
import ImpactCurve from '../components/ImpactCurve.tsx'
import { ChartTooltip, Legend, paddedDomain, SERIES_COLORS } from '../components/charts.tsx'
import { Empty, ErrorNote, Loading, Note, PageHeader, Panel } from '../components/ui.tsx'
import { EVENT_KINDS } from '../events.ts'
import { dateLabel, decimal, fullWeeks, integer, money, pct, signedPct, thousands } from '../format.ts'
import { nameFrom, namesQuery, runLabel, useNames } from '../names.ts'
import { scenarioDiff } from '../scenarioDiff.ts'
import { LAB_KEY, useLastMutation } from '../generation.ts'
import { useRunState } from '../RunState.tsx'
import { worldApi, worldRunId, WORLD_PREFIX } from '../api/world.ts'
import WorldLab, { worldDiff } from '../components/WorldLab.tsx'
import { DIFFICULTY_OPTIONS } from '../labels.ts'

const metricValue = (name: string, v: number) =>
  /tržb|košík/i.test(name) ? money(v) : /konverz/i.test(name) ? `${pct(v * 100)} %` : /zpoždění/i.test(name) ? `${decimal(v)} dne` : integer(v)

/** Jeden pokus: upravit libovolnou páku (síla, entita, začátek, náběh, délka, role, přidat/odebrat událost,
 *  obtížnost) a spustit svět znovu se stejnou náhodou. Výsledek = běh B pro srovnání A/B. */
function Experiment({ scenario }: { scenario: Scenario }) {
  const queryClient = useQueryClient()
  const { runId, addCompareRun } = useRunState()
  const [draft, setDraft] = useState<Scenario>(() => structuredClone(scenario))
  const [openEvent, setOpenEvent] = useState<string | null>(null)
  const baseline = useQuery({ queryKey: ['baseline', scenario.seed, scenario.company], queryFn: () => api.baseline(scenario) })
  const changed = JSON.stringify(draft.events) !== JSON.stringify(scenario.events) || draft.difficulty !== scenario.difficulty
  const update = (change: (s: Scenario) => Scenario) => setDraft((s) => change(s))
  const addEvent = () => {
    const used = new Set(draft.events.map((e) => e.event_id))
    let n = 1
    while (used.has(`E${n}`)) n++
    const event: ScenarioEvent = { event_id: `E${n}`, type: 'supplier_delay', role: 'cause', start_day: Math.min(59, draft.period.days - 1), ramp_days: 7, duration_days: null, params: { ...EVENT_KINDS.supplier_delay.defaults } }
    update((s) => ({ ...s, events: [...s.events, event] }))
    setOpenEvent(event.event_id)
  }
  // Pokus běží i po odchodu z Labu (globální MutationCache pod klíčem běhu A). Po doběhnutí se jeho běh
  // přidá k porovnání, ale jen když je pořád vybraný stejný běh A (addCompareRun čte aktuální URL).
  const create = useMutation({
    mutationKey: LAB_KEY(runId), gcTime: Infinity,
    mutationFn: (s: Scenario) => api.createRun(s),
    onSuccess: async (result) => {
      await queryClient.invalidateQueries({ queryKey: ['runs'] })
      addCompareRun(runId, result.run_id, MAX_COMPARED)
    },
  })
  const last = useLastMutation<RunResult, Scenario>(LAB_KEY(runId))
  const pending = last?.status === 'pending'
  const same = last?.status === 'success' && last.data?.run_id === runId
  return (
    <>
      <Panel icon={SlidersHorizontal} title="Co by bylo, kdyby…" subtitle="Upravte cokoli na událostech: sílu, kdo je zasažen, začátek, náběh, délku nebo roli. Můžete i přidat nebo odebrat událost. Firma i náhoda zůstanou stejné, takže rozdíl způsobí jen vaše změny."
        actions={<Button variant="default" size="compact-sm" leftSection={<Plus size={14} />} onClick={addEvent}>Přidat událost</Button>}>
        {draft.events.length > 0 ? <Timeline scenario={draft} baseline={baseline.data} /> : <p className="body-text">Žádná událost. Přidejte ji a zjistěte, co by v klidném světě způsobila.</p>}
        {draft.events.length > 0 && (
          <Accordion variant="separated" chevronPosition="right" value={openEvent} onChange={setOpenEvent}>
            {draft.events.map((event, index) => (
              <EventEditor key={event.event_id} event={event} scenario={draft} baseline={baseline.data}
                onChange={(next) => update((s) => ({ ...s, events: s.events.map((e, i) => (i === index ? next : e)) }))}
                onRemove={() => update((s) => ({ ...s, events: s.events.filter((_, i) => i !== index) }))} />
            ))}
          </Accordion>
        )}
        <div className="grid-fields">
          <Select label="Obtížnost (šum v datech)" allowDeselect={false} value={draft.difficulty}
            data={DIFFICULTY_OPTIONS}
            onChange={(v) => v && update((s) => ({ ...s, difficulty: v as Scenario['difficulty'] }))} />
        </div>
        <div className="row between">
          <span className="hint">{changed ? 'Nový běh trvá asi 20 sekund. Původní data zůstanou.' : 'Změňte aspoň jednu věc.'}</span>
          <div className="row">
            {changed && <Button variant="default" onClick={() => setDraft(structuredClone(scenario))}>Vrátit změny</Button>}
            <Button leftSection={<Play size={14} />} loading={pending} disabled={!changed || pending} onClick={() => create.mutate(draft)}>Spustit se změnou</Button>
          </div>
        </div>
      </Panel>
      {pending && <Loading timer since={last?.submittedAt} title="Simuluji upravený svět" text="Můžete mezitím přejít jinam, výsledek se přidá k porovnání." />}
      {last?.status === 'error' && <ErrorNote title="Nový běh se nepodařilo vytvořit" error={last.error} onRetry={() => create.mutate(last.variables ?? draft)} />}
      {same && <Note tone="amber" title="Vyšel stejný běh">Se stejnými parametry vznikne tentýž dataset. Zvolte jinou hodnotu.</Note>}
    </>
  )
}

function Worlds({ title, color, rows, domain, format = money, axis = thousands }: { title: string; color: string; rows: CounterfactualRow[]; domain: [number, number]; format?: (v: number) => string; axis?: (v: number) => string }) {
  const data = fullWeeks(rows)
  const actual = rows.reduce((sum, row) => sum + row.revenue_actual, 0)
  const without = rows.reduce((sum, row) => sum + row.revenue_cf, 0)
  const impact = without > 0 ? ((actual - without) / without) * 100 : 0
  return (
    <div className="stack tight">
      <div className="body-text"><b>{title}</b>: {signedPct(impact)} proti světu bez příčin</div>
      <ResponsiveContainer width="100%" height={210}>
        <LineChart data={data} margin={{ top: 6, right: 12, left: 0, bottom: 0 }}>
          <CartesianGrid vertical={false} />
          <XAxis dataKey="date" tickFormatter={dateLabel} minTickGap={24} />
          <YAxis width={72} tickFormatter={axis} domain={domain} />
          <Tooltip content={<ChartTooltip format={format} title={(date) => `týden od ${dateLabel(date)}`} />} />
          <Line dataKey="revenue_cf" name="Bez příčin" stroke="var(--text-tertiary)" strokeDasharray="5 4" strokeWidth={2} dot={false} isAnimationActive={false} />
          <Line dataKey="revenue_actual" name="S událostmi" stroke={color} strokeWidth={2} dot={false} isAnimationActive={false} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  )
}

// Porovnání: A = hlavní běh, další běhy B, C, D… (každý svou barvou z palety, barva patří běhu)
const MAX_COMPARED = SERIES_COLORS.length - 1
const letter = (i: number) => String.fromCharCode(65 + i)   // 0 -> A, 1 -> B…

function Comparison({ a, others, labelOf }: { a: string; others: string[]; labelOf: (id: string) => string }) {
  const world = !!worldRunId(a)
  const labels = useNames(a).labels          // co je metrika (u sítě prodejen tržby, beze změny)
  const compares = useQueries({ queries: others.map((b) => ({ queryKey: ['compare', a, b], queryFn: () => api.compare(a, b) })) })
  // scénáře kvůli popisu „čím se běh liší od A“ (stejný klíč jako hlavní stránka -> z cache)
  const details = useQueries({ queries: [a, ...others].map((id) => ({ queryKey: ['run', id], queryFn: () => api.run(id), enabled: !world })) })
  const worldSpecs = useQueries({ queries: [a, ...others].map((id) => ({ queryKey: ['world-run', worldRunId(id)], queryFn: () => worldApi.run(worldRunId(id)!), enabled: world })) })
  // názvy dodavatelů a regionů každého běhu z jeho vlastních dat (jiná firma = jiné názvy pro stejné ID)
  const names = useQueries({ queries: [a, ...others].map((id) => namesQuery(id)) })
  const diffOf = (i: number) => {
    if (world) {
      const wa = worldSpecs[0].data?.spec, wb = worldSpecs[i].data?.spec
      return wa && wb ? worldDiff(wa, wb) : null
    }
    const sa = details[0].data?.scenario, sb = details[i].data?.scenario
    if (!sa || !sb || !names[0].data || !names[i].data) return null
    const changes = scenarioDiff(sa, sb, nameFrom(names[0].data), nameFrom(names[i].data))
    return changes.length ? changes.join(' · ') : 'stejné parametry jako A'
  }
  const cfs = useQueries({ queries: [a, ...others].map((id) => ({ queryKey: ['counterfactual', id], queryFn: () => api.counterfactual(id) })) })
  const failed = compares.find((q) => q.isError)
  if (failed) return <ErrorNote title="Porovnání se nepodařilo načíst" error={failed.error} onRetry={() => compares.forEach((q) => void q.refetch())} />
  if (compares.some((q) => !q.data)) return <Loading title={`Porovnávám ${others.length + 1} běhy`} />
  const results = compares.map((q) => q.data!)
  const runs = [a, ...others].map((id, i) => ({ id, key: `r${i}`, name: `Běh ${letter(i)}`, color: SERIES_COLORS[i], label: labelOf(id) }))

  // týdenní tržby všech běhů v jedné tabulce řádků (A je v každém porovnání stejné)
  const byPeriod = new Map<string, Record<string, string | number>>()
  results.forEach((res, i) => res.revenue.forEach((r) => {
    const row = byPeriod.get(r.period) ?? { period: r.period }
    row.r0 = r.a
    row[`r${i + 1}`] = r.b
    byPeriod.set(r.period, row)
  }))
  const revenue = [...byPeriod.values()].sort((x, y) => String(x.period).localeCompare(String(y.period)))
  const allCf = cfs.flatMap((q) => fullWeeks(q.data ?? []))
  const domain = paddedDomain(allCf.flatMap((row) => [row.revenue_actual, row.revenue_cf]))
  const cfFailed = cfs.find((q) => q.isError)

  return (
    <>
      <Panel icon={Scale} title={`Výsledek: A proti ${others.map((_, i) => letter(i + 1)).join(', ')}`}
        subtitle="A je původní běh. U ostatních je v závorce změna proti A.">
        <div className="stack tight">
          {runs.map((r, i) => (
            <div key={r.id} className="body-text">
              <i className="dot" style={{ background: r.color }} aria-hidden /> <b>{r.name}</b>{' '}
              {i === 0 ? <span>výchozí běh</span> : <span>{diffOf(i) ?? 'načítám změny…'}</span>}
              <span className="hint"> · {r.label}</span>
            </div>
          ))}
        </div>
        <Table.ScrollContainer minWidth={360 + 140 * others.length}>
          <Table className="data-table" highlightOnHover>
            <Table.Thead><Table.Tr><Table.Th>Ukazatel</Table.Th>{runs.map((r) => <Table.Th key={r.id} className="num">{letter(runs.indexOf(r))}</Table.Th>)}</Table.Tr></Table.Thead>
            <Table.Tbody>{results[0].metrics.map((m, mi) => (
              <Table.Tr key={m.name}>
                <Table.Td>{m.name}</Table.Td>
                <Table.Td className="num">{metricValue(m.name, m.a)}</Table.Td>
                {results.map((res, i) => {
                  const x = res.metrics[mi]
                  return <Table.Td key={others[i]} className="num">{metricValue(x.name, x.b)} <b>({signedPct(x.diff_pct)})</b></Table.Td>
                })}
              </Table.Tr>
            ))}</Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      </Panel>
      <Panel icon={ChartLine} title={world ? `Týdenní ${labels.metric.toLowerCase()} všech běhů` : 'Týdenní tržby všech běhů'} subtitle="Osa nezačíná od nuly.">
        <ResponsiveContainer width="100%" height={270}>
          <LineChart data={revenue} margin={{ top: 6, right: 12, left: 0, bottom: 0 }}>
            <CartesianGrid vertical={false} />
            <XAxis dataKey="period" tickFormatter={dateLabel} minTickGap={24} />
            <YAxis width={72} tickFormatter={labels.axis} domain={paddedDomain(revenue.flatMap((row) => runs.map((r) => Number(row[r.key] ?? NaN)).filter(Number.isFinite)))} />
            <Tooltip content={<ChartTooltip format={labels.format} title={(date) => `týden od ${dateLabel(date)}`} />} />
            {runs.map((r) => <Line key={r.id} dataKey={r.key} name={r.name} stroke={r.color} strokeWidth={2} dot={false} isAnimationActive={false} />)}
          </LineChart>
        </ResponsiveContainer>
        <Legend items={runs.map((r) => ({ label: r.name, color: r.color }))} />
      </Panel>
      <Panel icon={Globe} title="Každý běh proti světu bez příčin" subtitle="Čárkovaně je stejný svět, ve kterém se příčiny nestaly (falešné stopy v něm zůstávají). Všechny grafy mají stejné měřítko.">
        {cfFailed ? <ErrorNote title="Svět bez příčin se nepodařilo načíst" error={cfFailed.error} />
          : cfs.some((q) => !q.data) ? <Loading title="Načítám světy bez příčin" />
          : <>
            <div className="grid-2">{runs.map((r, i) => <Worlds key={r.id} title={r.name} color={r.color} rows={cfs[i].data!} domain={domain} format={labels.format} axis={labels.axis} />)}</div>
            <Legend items={[{ label: 'S událostmi (barva běhu)', color: 'var(--series-1)' }, { label: 'Bez příčin', color: 'var(--text-tertiary)' }]} />
          </>}
      </Panel>
    </>
  )
}

let lastMode: 'ab' | 'curve' = 'ab'

export default function LabPage() {
  const { runId, compareRunIds, setCompareRunIds } = useRunState()
  const world = !!worldRunId(runId)
  const run = useQuery({ queryKey: ['run', runId], queryFn: () => api.run(runId), enabled: !!runId && !world })
  const runs = useQuery({ queryKey: ['runs'], queryFn: api.listRuns })
  const worldRuns = useQuery({ queryKey: ['world-runs'], queryFn: worldApi.runs, enabled: world })
  // svět se porovnává se světy (stejný datový model), síť prodejen se sítí prodejen
  const others = world
    ? (worldRuns.data ?? []).map((r) => ({ run_id: `${WORLD_PREFIX}${r.run_id}`, label: `${r.name} (${r.domain}), ${r.run_id.split('-').pop()}` })).filter((r) => r.run_id !== runId)
    : (runs.data ?? []).filter((r) => r.run_id !== runId).map((r) => ({ run_id: r.run_id, label: '' }))
  const compared = compareRunIds.filter((id) => id !== runId).slice(0, MAX_COMPARED)
  const comparing = compared.length > 0
  const labelOfRun = (id: string) => {
    if (worldRunId(id)) return others.find((r) => r.run_id === id)?.label ?? (id === runId ? 'vybraný svět' : id)
    const meta = (runs.data ?? []).find((r) => r.run_id === id)
    return meta ? runLabel(meta, { withCode: true }) : id
  }
  // režim přežije odchod ze stránky (po návratu na běžící křivku nemusíte znovu přepínat)
  const [mode, setModeState] = useState<'ab' | 'curve'>(() => lastMode)
  const setMode = (next: 'ab' | 'curve') => { lastMode = next; setModeState(next) }
  const names = useNames(runId)

  return (
    <>
      <PageHeader icon={FlaskConical} title="Lab" subtitle="Experimenty se stejnou firmou a stejnou náhodou: pokusy porovnají několik světů vedle sebe, křivka dopadu ukáže, jak výsledek roste s pákou." />
      {!runId ? <Empty icon={FlaskConical} title="Není vybraný žádný běh">Vyberte dataset v horní liště.</Empty>
        : world ? <WorldLab key={runId} runId={runId} metric={names.labels.metric} />
        : run.isError ? <ErrorNote title="Scénář se nepodařilo načíst" error={run.error} onRetry={() => void run.refetch()} />
        : !run.data ? <Loading title="Načítám scénář" />
        : <>
          <SegmentedControl value={mode} onChange={(v) => setMode(v as 'ab' | 'curve')} w="fit-content"
            data={[{ value: 'ab', label: 'Pokusy (A, B, C…)' }, { value: 'curve', label: 'Křivka dopadu' }]} />
          {mode === 'ab' ? <Experiment key={runId} scenario={run.data.scenario} />
            : run.data.scenario.events.length === 0
              ? <Empty icon={FlaskConical} title="V tomhle běhu se nic nestalo">Křivka potřebuje aspoň jednu událost. Přidejte ji v režimu Pokusy, nebo vyberte jiný běh.</Empty>
              : <ImpactCurve key={runId} runId={runId} scenario={run.data.scenario} names={names.name} />}
        </>}

      {(mode === 'ab' || world) && runId && others.length > 0 && (
        <div className="row">
          <MultiSelect aria-label="Porovnat s běhy" placeholder={comparing ? 'Přidat další běh' : 'Nebo porovnat s už hotovými běhy'} w={{ base: '100%', sm: 520 }}
            clearable searchable withScrollArea={false} classNames={{ dropdown: 'run-dropdown' }} maxValues={MAX_COMPARED}
            value={compared} onChange={setCompareRunIds}
            data={others.map((r) => ({ value: r.run_id, label: labelOfRun(r.run_id) }))} />
          {comparing && <Button variant="default" onClick={() => setCompareRunIds([])}>Zrušit porovnání</Button>}
          <span className="hint">Až {MAX_COMPARED} běhů najednou.</span>
        </div>
      )}
      {(mode === 'ab' || world) && comparing && <Comparison a={runId} others={compared} labelOf={labelOfRun} />}
    </>
  )
}
