// Lab pro svět z jiného oboru: pokusy (upravit efekty světa -> nový běh -> porovnání v Labu) a křivka dopadu
// (jedna páka jednoho efektu). Vzhled jako u sítě prodejen (stejné panely, CurveResult z ImpactCurve).
import { Button, Checkbox, NumberInput, SegmentedControl, Select, Table, TextInput } from '@mantine/core'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Activity, Play, SlidersHorizontal } from 'lucide-react'
import { useState } from 'react'
import { api } from '../api/client.ts'
import type { SweepResult } from '../api/types.ts'
import { worldApi, WORLD_PREFIX, type WorldEffect, type WorldSpec } from '../api/world.ts'
import { longDate, signedPct } from '../format.ts'
import { useRunState } from '../RunState.tsx'
import { CurveResult, type Lever } from './ImpactCurve.tsx'
import { ErrorNote, Loading, Note, Panel } from './ui.tsx'

const ROLE = { cause: 'příčina', background: 'kulisa', decoy: 'falešná stopa' } as const
const MAX_COMPARED = 7

/** Síla efektu v %: násobek × 100 (70 = −30 %), u podílu cílový podíl v %. */
const strength = (e: WorldEffect) => (e.kind === 'share' ? (e.share ?? 0) * 100 : (e.factor ?? 1) * 100)
const strengthLabel = (e: WorldEffect) => (e.kind === 'share' ? `podíl „${e.share_value}“ (%)` : 'síla (100 = beze změny)')

function Experiment({ spec, runId }: { spec: WorldSpec; runId: string }) {
  const queryClient = useQueryClient()
  const { addCompareRun } = useRunState()
  const [draft, setDraft] = useState<WorldSpec>(() => structuredClone(spec))
  const changed = JSON.stringify(draft.effects) !== JSON.stringify(spec.effects)
  const setEffect = (i: number, patch: Partial<WorldEffect>) => setDraft((s) => ({ ...s, effects: s.effects.map((e, j) => (j === i ? { ...e, ...patch } : e)) }))
  const create = useMutation({
    mutationFn: (s: WorldSpec) => worldApi.createRun(s),
    onSuccess: async (run) => {
      await queryClient.invalidateQueries({ queryKey: ['world-runs'] })
      addCompareRun(runId, `${WORLD_PREFIX}${run.meta.run_id}`, MAX_COMPARED)
    },
  })
  const same = create.data && `${WORLD_PREFIX}${create.data.meta.run_id}` === runId
  return (
    <>
      <Panel icon={SlidersHorizontal} title="Co by bylo, kdyby…" subtitle="Upravte efekty světa: sílu, začátek, konec nebo roli. Firma i náhoda zůstanou stejné, takže rozdíl způsobí jen vaše změny.">
        <Table.ScrollContainer minWidth={720}>
          <Table className="data-table" verticalSpacing={6}>
            <Table.Thead><Table.Tr><Table.Th>Efekt</Table.Th><Table.Th>Role</Table.Th><Table.Th>Síla</Table.Th><Table.Th>Od</Table.Th><Table.Th>Do</Table.Th></Table.Tr></Table.Thead>
            <Table.Tbody>{draft.effects.map((e, i) => (
              <Table.Tr key={e.id}>
                <Table.Td><span className="body-text">{e.label}</span><div className="hint">{e.table}</div></Table.Td>
                <Table.Td><Select size="xs" w={140} allowDeselect={false} value={e.role} data={Object.entries(ROLE).map(([value, label]) => ({ value, label }))}
                  onChange={(v) => v && setEffect(i, { role: v as WorldEffect['role'] })} /></Table.Td>
                <Table.Td><NumberInput size="xs" w={120} min={0} max={e.kind === 'share' ? 100 : 1000} value={Math.round(strength(e) * 10) / 10} aria-label={strengthLabel(e)}
                  onChange={(v) => { const n = Number(v) || 0; setEffect(i, e.kind === 'share' ? { share: Math.min(1, n / 100) } : { factor: n / 100 }) }} /></Table.Td>
                <Table.Td><TextInput size="xs" w={140} type="date" value={e.start ?? ''} onChange={(ev) => setEffect(i, { start: ev.currentTarget.value || null })} /></Table.Td>
                <Table.Td><TextInput size="xs" w={140} type="date" value={e.end ?? ''} onChange={(ev) => setEffect(i, { end: ev.currentTarget.value || null })} /></Table.Td>
              </Table.Tr>
            ))}</Table.Tbody>
          </Table>
        </Table.ScrollContainer>
        <div className="row between">
          <span className="hint">{changed ? 'Nový běh trvá pár sekund. Původní data zůstanou. Síla 100 = beze změny, 70 = −30 %, 200 = dvakrát víc.' : 'Změňte aspoň jednu věc.'}</span>
          <div className="row">
            {changed && <Button variant="default" onClick={() => setDraft(structuredClone(spec))}>Vrátit změny</Button>}
            <Button leftSection={<Play size={14} />} loading={create.isPending} disabled={!changed} onClick={() => create.mutate(draft)}>Spustit se změnou</Button>
          </div>
        </div>
      </Panel>
      {create.isError && <ErrorNote title="Nový běh se nepodařilo vytvořit" error={create.error} onRetry={() => create.mutate(draft)} />}
      {same && <Note tone="amber" title="Vyšel stejný běh">Se stejnými parametry vznikne tentýž dataset. Zvolte jinou hodnotu.</Note>}
    </>
  )
}

const linspace = (from: number, to: number, steps: number) =>
  [...new Set(Array.from({ length: steps }, (_, i) => Math.round(from + ((to - from) * i) / (steps - 1))))]

function Curve({ spec, runId, metric }: { spec: WorldSpec; runId: string; metric: string }) {
  const effects = spec.effects
  const [effectId, setEffectId] = useState(effects.find((e) => e.role === 'cause')?.id ?? effects[0].id)
  const effect = effects.find((e) => e.id === effectId) ?? effects[0]
  const levers: Lever[] = [
    { field: 'strength', label: strengthLabel(effect), unit: '%', from: effect.kind === 'share' ? 0 : 0, to: effect.kind === 'share' ? 100 : Math.max(200, Math.round(strength(effect) * 1.5)), min: 0, max: 1000 },
    { field: 'start_day', label: 'Začátek efektu', unit: 'den', from: 0, to: Math.max(1, spec.days - 30), min: 0, max: spec.days - 1 },
  ]
  const [field, setField] = useState('strength')
  const lever = levers.find((l) => l.field === field) ?? levers[0]
  const [from, setFrom] = useState(lever.from)
  const [to, setTo] = useState(lever.to)
  const [steps, setSteps] = useState('8')
  const [uncertainty, setUncertainty] = useState(false)
  const values = linspace(Math.min(from, to), Math.max(from, to), Number(steps))
  const run = useMutation({ mutationFn: () => api.sweep(runId, { event_id: effect.id, field, values, seeds: uncertainty ? 5 : 1 }) })
  const pick = (next: string, e = effect) => {
    const l = [{ f: 'strength', from: 0, to: e.kind === 'share' ? 100 : Math.max(200, Math.round(strength(e) * 1.5)) }, { f: 'start_day', from: 0, to: Math.max(1, spec.days - 30) }].find((x) => x.f === next)!
    setField(next); setFrom(l.from); setTo(l.to)
  }
  const dayDate = (v: number) => longDate(new Date(Date.parse(`${spec.start}T00:00:00Z`) + v * 86400000).toISOString().slice(0, 10))
  const xLabel = (v: number) => (field === 'start_day' ? dayDate(v) : `${v} %`)
  return (
    <>
      <Panel icon={Activity} title="Křivka dopadu" subtitle={`Jednu páku jednoho efektu projede v řadě hodnot a ukáže, jak se mění ${metric.toLowerCase()} proti stejnému světu bez tohoto efektu (stejná náhoda).`}>
        <div className="grid-fields">
          <Select label="Efekt" allowDeselect={false} value={effect.id}
            data={effects.map((e) => ({ value: e.id, label: `${e.label} (${ROLE[e.role]})` }))}
            onChange={(id) => { if (id) { setEffectId(id); pick('strength', effects.find((e) => e.id === id)!) } }} />
          <Select label="Páka" allowDeselect={false} value={field} data={levers.map((l) => ({ value: l.field, label: l.label }))} onChange={(v) => v && pick(v)} />
          <NumberInput label={`Od (${lever.unit})`} min={lever.min} max={lever.max} value={from} onChange={(v) => setFrom(Number(v) || 0)} />
          <NumberInput label={`Do (${lever.unit})`} min={lever.min} max={lever.max} value={to} onChange={(v) => setTo(Number(v) || 0)} />
          <Select label="Počet bodů" allowDeselect={false} value={steps} data={['5', '8', '12']} onChange={(v) => v && setSteps(v)} />
        </div>
        <div className="row between">
          <Checkbox checked={uncertainty} onChange={(e) => setUncertainty(e.currentTarget.checked)} label="S nejistotou: každý bod 5× s jinou náhodou (pásmo 10.–90. percentil)" />
          <Button leftSection={<Play size={14} />} loading={run.isPending} disabled={values.length < 2} onClick={() => run.mutate()}>Spočítat křivku</Button>
        </div>
        <span className="hint">{values.length} hodnot: {values.map(xLabel).join(', ')}</span>
      </Panel>
      {run.isPending && <Loading timer title="Generuji svět pro každou hodnotu" text="Každá hodnota = jeden celý svět, trvá to pár sekund." />}
      {run.isError && <ErrorNote title="Křivku se nepodařilo spočítat" error={run.error} onRetry={() => run.mutate()} />}
      {run.data && <CurveResult result={run.data as SweepResult} xLabel={xLabel} lever={lever} metric={metric} />}
    </>
  )
}

let lastMode: 'ab' | 'curve' = 'ab'

export default function WorldLab({ runId, metric }: { runId: string; metric: string }) {
  const id = runId.slice(WORLD_PREFIX.length)
  const run = useQuery({ queryKey: ['world-run', id], queryFn: () => worldApi.run(id) })
  const [mode, setModeState] = useState<'ab' | 'curve'>(() => lastMode)
  const setMode = (next: 'ab' | 'curve') => { lastMode = next; setModeState(next) }
  if (run.isError) return <ErrorNote title="Svět se nepodařilo načíst" error={run.error} onRetry={() => void run.refetch()} />
  if (!run.data) return <Loading title="Načítám svět" />
  const spec = run.data.spec
  return (
    <>
      <SegmentedControl value={mode} onChange={(v) => setMode(v as 'ab' | 'curve')} w="fit-content"
        data={[{ value: 'ab', label: 'Pokusy (A, B, C…)' }, { value: 'curve', label: 'Křivka dopadu' }]} />
      {spec.effects.length === 0 ? <Note tone="neutral" title="Svět nemá žádné efekty">Přidejte je ve Scénáři (Krok po kroku) a vytvořte data znovu.</Note>
        : mode === 'ab' ? <Experiment key={runId} spec={spec} runId={runId} /> : <Curve key={runId} spec={spec} runId={runId} metric={metric} />}
    </>
  )
}

/** „čím se běh liší od A“ pro porovnání světů: změněné efekty jednou větou. */
export function worldDiff(a: WorldSpec, b: WorldSpec): string {
  const out: string[] = []
  for (const eb of b.effects) {
    const ea = a.effects.find((e) => e.id === eb.id)
    if (!ea) { out.push(`+ ${eb.label}`); continue }
    if (strength(ea) !== strength(eb)) out.push(`${eb.label}: síla ${Math.round(strength(ea))} → ${Math.round(strength(eb))} % (${signedPct(strength(eb) - strength(ea))})`)
    if (ea.start !== eb.start) out.push(`${eb.label}: od ${ea.start ? longDate(ea.start) : 'začátku'} → ${eb.start ? longDate(eb.start) : 'začátku'}`)
    if (ea.end !== eb.end) out.push(`${eb.label}: do ${ea.end ? longDate(ea.end) : 'konce'} → ${eb.end ? longDate(eb.end) : 'konce'}`)
    if (ea.role !== eb.role) out.push(`${eb.label}: ${ROLE[ea.role]} → ${ROLE[eb.role]}`)
  }
  for (const ea of a.effects) if (!b.effects.some((e) => e.id === ea.id)) out.push(`− ${ea.label}`)
  return out.length ? out.join(' · ') : 'stejné parametry jako A'
}

