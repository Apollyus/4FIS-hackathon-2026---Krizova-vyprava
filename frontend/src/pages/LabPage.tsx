// Lab – změna síly jedné události → nový běh → srovnání A/B + kontrafaktuál.  Vlastník: David.  Zadání: docs/tasks/03_david_ui.md
import { Button, Select, Slider, Table } from '@mantine/core'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ChartLine, FlaskConical, Globe, Play, Scale, SlidersHorizontal } from 'lucide-react'
import { useState } from 'react'
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '../api/client.ts'
import type { CounterfactualRow, Scenario } from '../api/types.ts'
import { ChartTooltip, Legend, paddedDomain } from '../components/charts.tsx'
import { Empty, ErrorNote, Loading, Note, PageHeader, Panel } from '../components/ui.tsx'
import { EVENT_KINDS, entityLabel } from '../events.ts'
import { dateLabel, decimal, fullWeeks, integer, money, pct, signedPct, thousands } from '../format.ts'
import { runTime, scenarioLabel, useNames } from '../names.ts'
import { useRunState } from '../RunState.tsx'

const metricValue = (name: string, v: number) =>
  /tržb|košík/i.test(name) ? money(v) : /konverz/i.test(name) ? `${pct(v * 100)} %` : /zpoždění/i.test(name) ? `${decimal(v)} dne` : integer(v)

function Experiment({ runId, scenario }: { runId: string; scenario: Scenario }) {
  const queryClient = useQueryClient()
  const { setCompareRunId } = useRunState()
  const names = useNames(runId)
  const [eventId, setEventId] = useState(scenario.events[0].event_id)
  const [changed, setChanged] = useState<number | null>(null)
  const event = scenario.events.find((e) => e.event_id === eventId) ?? scenario.events[0]
  const kind = EVENT_KINDS[event.type]
  const original = Number(event.params[kind.param] ?? kind.initial)
  const value = changed ?? original
  const entity = event.params[kind.entity] == null ? entityLabel(event) : names.name(String(event.params[kind.entity]))
  const create = useMutation({
    mutationFn: () => api.createRun({ ...scenario, events: scenario.events.map((e) => (e.event_id === event.event_id ? { ...e, params: { ...e.params, [kind.param]: value } } : e)) }),
    onSuccess: async (result) => {
      await queryClient.invalidateQueries({ queryKey: ['runs'] })
      setCompareRunId(result.run_id)
    },
  })
  return (
    <>
      <Panel icon={SlidersHorizontal} title="Co by bylo, kdyby…" subtitle="Změňte sílu jedné události a spusťte svět znovu. Náhoda zůstane stejná, takže rozdíl způsobí jen vaše změna.">
        <div className="grid-fields">
          <Select label="Událost k úpravě" allowDeselect={false} value={event.event_id}
            data={scenario.events.map((e) => ({ value: e.event_id, label: `${EVENT_KINDS[e.type].label}: ${e.params[EVENT_KINDS[e.type].entity] == null ? 'celá síť' : names.name(String(e.params[EVENT_KINDS[e.type].entity]))}` }))}
            onChange={(id) => { if (id) { setEventId(id); setChanged(null) } }} />
        </div>
        <div className="stack tight">
          <div className="row between">
            <span className="field-label">{kind.strength} ({entity})</span>
            <b className="body-text">{value === original ? `${original} ${kind.unit}` : `${original} → ${value} ${kind.unit}`}</b>
          </div>
          <Slider aria-label={kind.strength} min={0} max={Math.max(kind.max, original)} value={value} onChange={setChanged} label={(v) => `${v} ${kind.unit}`} />
        </div>
        <div className="row between">
          <span className="hint">{value === original ? 'Posuňte jezdec na jinou hodnotu.' : 'Nový běh trvá asi 20 sekund. Původní data zůstanou.'}</span>
          <Button leftSection={<Play size={14} />} loading={create.isPending} disabled={value === original} onClick={() => create.mutate()}>Spustit se změnou</Button>
        </div>
      </Panel>
      {create.isPending && <Loading timer title="Simuluji upravený svět" />}
      {create.isError && <ErrorNote title="Nový běh se nepodařilo vytvořit" error={create.error} onRetry={() => create.mutate()} />}
    </>
  )
}

function Worlds({ title, rows, domain }: { title: string; rows: CounterfactualRow[]; domain: [number, number] }) {
  const data = fullWeeks(rows)
  const actual = rows.reduce((sum, row) => sum + row.revenue_actual, 0)
  const without = rows.reduce((sum, row) => sum + row.revenue_cf, 0)
  const impact = without > 0 ? ((actual - without) / without) * 100 : 0
  return (
    <div className="stack tight">
      <div className="body-text"><b>{title}</b>: {signedPct(impact)} proti světu bez událostí</div>
      <ResponsiveContainer width="100%" height={210}>
        <LineChart data={data} margin={{ top: 6, right: 12, left: 0, bottom: 0 }}>
          <CartesianGrid vertical={false} />
          <XAxis dataKey="date" tickFormatter={dateLabel} minTickGap={24} />
          <YAxis width={72} tickFormatter={thousands} domain={domain} />
          <Tooltip content={<ChartTooltip format={money} title={(date) => `týden od ${dateLabel(date)}`} />} />
          <Line dataKey="revenue_cf" name="Bez událostí" stroke="var(--text-tertiary)" strokeDasharray="5 4" strokeWidth={2} dot={false} isAnimationActive={false} />
          <Line dataKey="revenue_actual" name="S událostmi" stroke="var(--series-1)" strokeWidth={2} dot={false} isAnimationActive={false} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  )
}

function Comparison({ a, b }: { a: string; b: string }) {
  const compare = useQuery({ queryKey: ['compare', a, b], queryFn: () => api.compare(a, b) })
  const cfA = useQuery({ queryKey: ['counterfactual', a], queryFn: () => api.counterfactual(a) })
  const cfB = useQuery({ queryKey: ['counterfactual', b], queryFn: () => api.counterfactual(b) })
  if (compare.isError) return <ErrorNote title="Porovnání se nepodařilo načíst" error={compare.error} onRetry={() => void compare.refetch()} />
  if (!compare.data) return <Loading title="Porovnávám oba běhy" />
  const domain = paddedDomain([...fullWeeks(cfA.data ?? []), ...fullWeeks(cfB.data ?? [])].flatMap((row) => [row.revenue_actual, row.revenue_cf]))
  const revenue = compare.data.revenue
  return (
    <>
      <Panel icon={Scale} title="Výsledek: A proti B" subtitle="A je původní běh, B je běh k porovnání.">
        <Table.ScrollContainer minWidth={520}>
          <Table className="data-table" highlightOnHover>
            <Table.Thead><Table.Tr><Table.Th>Ukazatel</Table.Th><Table.Th className="num">A</Table.Th><Table.Th className="num">B</Table.Th><Table.Th className="num">Změna v B</Table.Th></Table.Tr></Table.Thead>
            <Table.Tbody>{compare.data.metrics.map((m) => (
              <Table.Tr key={m.name}><Table.Td>{m.name}</Table.Td><Table.Td className="num">{metricValue(m.name, m.a)}</Table.Td><Table.Td className="num">{metricValue(m.name, m.b)}</Table.Td><Table.Td className="num"><b>{signedPct(m.diff_pct)}</b></Table.Td></Table.Tr>
            ))}</Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      </Panel>
      <Panel icon={ChartLine} title="Týdenní tržby obou běhů" subtitle="Osa nezačíná od nuly.">
        <ResponsiveContainer width="100%" height={270}>
          <LineChart data={revenue} margin={{ top: 6, right: 12, left: 0, bottom: 0 }}>
            <CartesianGrid vertical={false} />
            <XAxis dataKey="period" tickFormatter={dateLabel} minTickGap={24} />
            <YAxis width={72} tickFormatter={thousands} domain={paddedDomain(revenue.flatMap((r) => [r.a, r.b]))} />
            <Tooltip content={<ChartTooltip format={money} title={(date) => `týden od ${dateLabel(date)}`} />} />
            <Line dataKey="a" name="Běh A" stroke="var(--series-1)" strokeWidth={2} dot={false} isAnimationActive={false} />
            <Line dataKey="b" name="Běh B" stroke="var(--series-2)" strokeWidth={2} dot={false} isAnimationActive={false} />
          </LineChart>
        </ResponsiveContainer>
        <Legend items={[{ label: 'Běh A', color: 'var(--series-1)' }, { label: 'Běh B', color: 'var(--series-2)' }]} />
      </Panel>
      <Panel icon={Globe} title="Každý běh proti světu bez událostí" subtitle="Čárkovaně je stejný svět, ve kterém se příčiny nestaly. Oba grafy mají stejné měřítko.">
        {cfA.isError || cfB.isError ? <ErrorNote title="Svět bez událostí se nepodařilo načíst" error={cfA.error ?? cfB.error} />
          : !cfA.data || !cfB.data ? <Loading title="Načítám svět bez událostí" />
          : <>
            <div className="grid-2"><Worlds title="Běh A" rows={cfA.data} domain={domain} /><Worlds title="Běh B" rows={cfB.data} domain={domain} /></div>
            <Legend items={[{ label: 'S událostmi', color: 'var(--series-1)' }, { label: 'Bez událostí', color: 'var(--text-tertiary)' }]} />
          </>}
      </Panel>
    </>
  )
}

export default function LabPage() {
  const { runId, compareRunId, setCompareRunId } = useRunState()
  const run = useQuery({ queryKey: ['run', runId], queryFn: () => api.run(runId), enabled: !!runId })
  const runs = useQuery({ queryKey: ['runs'], queryFn: api.listRuns })
  const others = (runs.data ?? []).filter((r) => r.run_id !== runId)
  const comparing = !!compareRunId && compareRunId !== runId

  return (
    <>
      <PageHeader icon={FlaskConical} title="Lab" subtitle="Experimenty: upravte jednu věc, spusťte svět znovu a porovnejte, co se změnilo." />
      {!runId ? <Empty icon={FlaskConical} title="Není vybraný žádný běh">Vyberte dataset v horní liště.</Empty>
        : run.isError ? <ErrorNote title="Scénář se nepodařilo načíst" error={run.error} onRetry={() => void run.refetch()} />
        : !run.data ? <Loading title="Načítám scénář" />
        : run.data.scenario.events.length === 0
          ? <Empty icon={FlaskConical} title="V tomhle běhu se nic nestalo">Není co měnit. Vyberte v horní liště běh, který obsahuje aspoň jednu událost.</Empty>
          : <Experiment runId={runId} scenario={run.data.scenario} />}

      {runId && others.length > 0 && (
        <div className="row">
          <Select aria-label="Porovnat s během" placeholder="Nebo porovnat s už hotovým během" w={{ base: '100%', sm: 360 }} clearable searchable
            value={comparing ? compareRunId : null} onChange={(id) => setCompareRunId(id ?? '')}
            data={others.map((r) => ({ value: r.run_id, label: `${scenarioLabel(r.scenario_id)}, ${runTime(r)}, kód ${r.run_id.split('-').pop()}` }))} />
          {comparing && <Button variant="default" onClick={() => setCompareRunId('')}>Zrušit porovnání</Button>}
        </div>
      )}
      {compareRunId && compareRunId === runId && <Note tone="amber" title="Vyšel stejný běh">Se stejnými parametry vznikne tentýž dataset. Zvolte jinou hodnotu.</Note>}
      {comparing && <Comparison a={runId} b={compareRunId} />}
    </>
  )
}
