// Jiný obor než síť prodejen: text -> vlastní datový model a vzorce (LLM) -> dataset. Backend story2data/world (běhy v runs/world).
// Obor pozná „Z pár vět“ samo (POST /api/world/classify); úprava je v Krok po kroku (WorldBuilder). Hotový svět ukazují
// stejné stránky Data a Průzkum dat jako síť prodejen (analytika ve stejném tvaru, world/analytics.py); v URL má předponu „world:“.
import { Accordion, Button, Table, Textarea, TextInput } from '@mantine/core'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowRight, Boxes, Globe, Sparkles, Wand2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { worldApi, WORLD_PREFIX, type WorldCondition, type WorldEffect, type WorldSpec, type WorldTable } from '../api/world.ts'
import { useNavigate } from 'react-router-dom'
import { ErrorNote, Loading, Note, Panel, Tag } from './ui.tsx'
import { useRunState } from '../RunState.tsx'

const KEY = 'story2data.world-draft'
type Draft = { text: string; spec: WorldSpec | null }
const loadDraft = (): Draft => {
  try { return { text: '', spec: null, ...JSON.parse(sessionStorage.getItem(KEY) ?? '{}') } } catch { return { text: '', spec: null } }
}
/** Svět vzniklý v „Z pár vět“ se otevře v Krok po kroku (WorldBuilder si draft načte při založení). */
export const saveWorldDraft = (d: Draft) => saveDraft(d)
const saveDraft = (d: Draft) => { try { sessionStorage.setItem(KEY, JSON.stringify(d)) } catch { /* plné úložiště */ } }

const ROLE = { cause: { label: 'příčina', tone: 'accent' }, background: { label: 'kulisa', tone: 'neutral' }, decoy: { label: 'falešná stopa', tone: 'amber' } } as const
const KIND_LABEL: Record<string, string> = {
  ref: 'odkaz', category: 'kategorie', number: 'číslo', integer: 'celé číslo', bool: 'ano/ne', date: 'datum', text: 'text',
  copy: 'převzato', time: 'čas', end_time: 'čas konce', formula: 'vzorec',
}
const OP: Record<WorldCondition['op'], string> = { eq: '=', ne: '≠', in: '∈', lt: '<', lte: '≤', gt: '>', gte: '≥', between: 'mezi' }
const BUILTIN: Record<string, string> = { weekday: 'den v týdnu (0 = po)', month: 'měsíc', hour: 'hodina', day: 'den období', time: 'čas' }
const num = (v: number, digits = 0) => v.toLocaleString('cs-CZ', { maximumFractionDigits: digits })
const czDate = (iso?: string | null) => (iso ? new Date(`${iso}T00:00:00`).toLocaleDateString('cs-CZ') : '')
const signed = (pct: number) => `${pct > 0 ? '+' : pct < 0 ? '−' : ''}${num(Math.abs(pct), 1)} %`
/** Násobek čitelně: 0,7 -> −30 %, 1,2 -> +20 %, 5 -> ×5. */
const factorText = (f: number) => (f >= 2 ? `×${num(f, 1)}` : signed((f - 1) * 100))

function condText(w: WorldCondition) {
  const col = BUILTIN[w.column] ?? w.column
  const val = w.op === 'in' ? (w.values ?? []).join(', ') : w.op === 'between' ? `${w.values?.[0]} a ${w.values?.[1]}` : w.value
  return `${col} ${OP[w.op]} ${val}`
}

function effectText(e: WorldEffect) {
  const what = e.kind === 'rate'
    ? (e.factor === 0 ? 'žádné záznamy' : `počet záznamů ${factorText(e.factor ?? 1)}`)
    : e.kind === 'value' ? `${e.column} ${factorText(e.factor ?? 1)}`
      : `podíl „${e.share_value}“ ve sloupci ${e.column} na ${num((e.share ?? 0) * 100, 1)} %`
  const when = e.start || e.end ? `${e.start ? czDate(e.start) : 'od začátku'} – ${e.end ? czDate(e.end) : 'do konce'}` : 'celé období'
  return { what: `${e.table}: ${what}`, when, where: e.where.map(condText).join(' a ') }
}

function tableSize(spec: WorldSpec, t: WorldTable) {
  if (t.kind === 'entity') return `${num(t.rows ?? 0)} řádků`
  if (t.parent_table) return `~${num(t.per_parent_mean ?? 1, 1)} na řádek ${t.parent_table}`
  if (t.per_table) {
    const weight = (spec.tables.find((x) => x.name === t.per_table) as (WorldTable & { ref_weight_column?: string | null }) | undefined)?.ref_weight_column
    return `${num((t.per_row_daily_rate ?? 0) * 7, 2)}× týdně na řádek ${t.per_table}${weight ? ` × ${weight}` : ''}`
  }
  return `~${num(t.daily_rows ?? 0, 1)} denně`
}

function columnHint(c: WorldTable['columns'][number]) {
  if (c.kind === 'ref') return `→ ${c.ref_table}`
  if (c.kind === 'copy') return `z ${c.source}`
  if (c.kind === 'formula') return `= ${c.formula}`
  if (c.cycle_values) return c.cycle_values.slice(0, 4).join(', ') + (c.cycle_values.length > 4 ? '…' : '')
  if (c.kind === 'category') return (c.choices ?? []).map((x) => x.value).join(', ')
  if (c.kind === 'bool') return `ano v ${num((c.p_true ?? 0) * 100)} %`
  if (c.kind === 'number' || c.kind === 'integer' || c.kind === 'end_time') return c.mean != null ? `průměr ${num(c.mean, 1)}${c.kind === 'end_time' ? ' min' : ''}` : `${c.min}–${c.max}`
  if (c.kind === 'text') return c.text ?? ''
  if (c.kind === 'date') return c.after ? `po ${c.after}` : 'datum'
  return ''
}

// ------------------------------------------------------------------ datový model a vzorce
function SpecView({ spec }: { spec: WorldSpec }) {
  return (
    <>
      <Panel icon={Boxes} title={`Datový model: ${spec.name}`} subtitle={`${spec.domain} · ${czDate(spec.start)} – ${spec.days} dní · seed ${spec.seed}`}>
        <div className="world-tables">
          {spec.tables.map((t) => (
            <div key={t.name} className="world-table">
              <div className="row between">
                <b>{t.label ?? t.name}</b>
                <Tag tone={t.kind === 'entity' ? 'blue' : 'green'}>{t.kind === 'entity' ? 'kmenová' : t.parent_table ? 'podřízená' : 'události'}</Tag>
              </div>
              <div className="hint mono">{t.name} · {tableSize(spec, t)}{t.active_from || t.active_to ? ` · platnost ${t.active_from ?? ''}–${t.active_to ?? ''}` : ''}</div>
              <ul className="world-cols">
                <li><span className="mono">{t.id_column}</span><span className="hint">klíč</span></li>
                {t.parent_table && <li><span className="mono">{spec.tables.find((x) => x.name === t.parent_table)?.id_column}</span><span className="hint">→ {t.parent_table}</span></li>}
                {t.kind === 'fact' && <li><span className="mono">date{t.hour_profile ? ', time' : ''}</span><span className="hint">kdy</span></li>}
                {t.columns.map((c) => (
                  <li key={c.name} title={c.label ?? ''}>
                    <span className="mono">{c.name}</span>
                    <span className="hint">{KIND_LABEL[c.kind]}{columnHint(c) ? `: ${columnHint(c)}` : ''}</span>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      </Panel>
      <Panel icon={Sparkles} title="Co se v datech děje" subtitle="Vzorce a změny, ze kterých se data vygenerují. Příčinu má analytik v datech najít, kulisa je běžný provoz.">
        {spec.effects.length === 0 ? <p className="hint">Žádné změny – jen základní provoz.</p> : (
          <Table className="data-table" verticalSpacing={6}>
            <Table.Thead><Table.Tr><Table.Th>Co</Table.Th><Table.Th>Role</Table.Th><Table.Th>Změna</Table.Th><Table.Th>Kdy</Table.Th><Table.Th>Pro koho</Table.Th></Table.Tr></Table.Thead>
            <Table.Tbody>
              {spec.effects.map((e) => {
                const d = effectText(e)
                return (
                  <Table.Tr key={e.id}>
                    <Table.Td>{e.label}</Table.Td>
                    <Table.Td><Tag tone={ROLE[e.role].tone}>{ROLE[e.role].label}</Tag></Table.Td>
                    <Table.Td className="mono small">{d.what}</Table.Td>
                    <Table.Td>{d.when}</Table.Td>
                    <Table.Td className="mono small">{d.where || 'všechny'}</Table.Td>
                  </Table.Tr>
                )
              })}
            </Table.Tbody>
          </Table>
        )}
        {spec.data_issues.length > 0 && (
          <p className="hint">Záměrné chyby v datech: {spec.data_issues.map((d) => `${d.kind === 'duplicate' ? 'duplicity' : d.kind === 'missing' ? 'prázdné' : 'překlepy'} ${d.table}${d.column ? `.${d.column}` : ''} ${num(d.pct, 1)} %`).join(', ')}</p>
        )}
      </Panel>
    </>
  )
}

function JsonEditor({ spec, onApply }: { spec: WorldSpec; onApply: (s: WorldSpec) => void }) {
  const [text, setText] = useState(() => JSON.stringify(spec, null, 2))
  const [error, setError] = useState<string | null>(null)
  useEffect(() => { setText(JSON.stringify(spec, null, 2)); setError(null) }, [spec])
  const validate = useMutation({ mutationFn: (s: WorldSpec) => worldApi.validate(s) })
  const apply = () => {
    let parsed: WorldSpec
    try { parsed = JSON.parse(text) as WorldSpec } catch (e) { setError(`Neplatný JSON: ${(e as Error).message}`); return }
    validate.mutate(parsed, {
      onSuccess: (r) => { if (r.problems.length) setError(r.problems.join(' ')); else { setError(null); onApply(parsed) } },
      onError: (e) => setError((e as Error).message),
    })
  }
  return (
    <div className="stack">
      <Textarea value={text} onChange={(e) => setText(e.currentTarget.value)} autosize minRows={12} maxRows={30} className="mono" spellCheck={false} aria-label="Svět jako JSON" />
      {error && <Note tone="red" title="Svět nejde použít">{error}</Note>}
      <div className="row end"><Button variant="default" onClick={apply} loading={validate.isPending}>Zkontrolovat a použít</Button></div>
    </div>
  )
}

// ------------------------------------------------------------------ hotová data
// ------------------------------------------------------------------ Scénář → Krok po kroku, když jde o jiný obor než síť prodejen
export function WorldBuilder() {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const { setRunId } = useRunState()
  const [draft, setDraft] = useState<Draft>(loadDraft)
  const update = (next: Partial<Draft>) => setDraft((d) => { const n = { ...d, ...next }; saveDraft(n); return n })
  const [instruction, setInstruction] = useState('')
  const [since, setSince] = useState(0)
  const examples = useQuery({ queryKey: ['world-examples'], queryFn: worldApi.examples })
  const interpret = useMutation({
    mutationFn: (text: string) => { setSince(Date.now()); return worldApi.interpret(text) },
    onSuccess: (spec) => update({ spec }),
  })
  const edit = useMutation({
    mutationFn: ({ text, spec }: { text: string; spec: WorldSpec }) => { setSince(Date.now()); return worldApi.edit(text, spec) },
    onSuccess: (spec) => { update({ spec }); setInstruction('') },
  })
  const create = useMutation({
    mutationFn: (spec: WorldSpec) => { setSince(Date.now()); return worldApi.createRun(spec) },
    onSuccess: async (run) => {
      await queryClient.invalidateQueries({ queryKey: ['world-runs'] })
      const id = `${WORLD_PREFIX}${run.meta.run_id}`
      setRunId(id)
      navigate(`/data?run=${encodeURIComponent(id)}`)
    },
  })
  const busy = interpret.isPending || edit.isPending
  const spec = draft.spec

  return (
    <>
      <Panel icon={Globe} title="1. Popis firmy" subtitle="Posilovna, e-shop, autoservis, knihovna, škola… AI navrhne vlastní tabulky a vzorce chování a z nich vzniknou propojená data s příčinou k nalezení.">
        <div className="row">
          <span className="hint">Vzory:</span>
          {(examples.data ?? []).map((ex) => (
            <button key={ex.world_id} type="button" className="pill" aria-pressed={spec?.world_id === ex.world_id && draft.text === ex.source_text}
              onClick={() => { update({ text: ex.source_text, spec: ex }); interpret.reset() }}>{ex.domain}</button>
          ))}
        </div>
        <Textarea value={draft.text} onChange={(e) => update({ text: e.currentTarget.value })} autosize minRows={4} maxRows={14} aria-label="Popis firmy"
          placeholder="Např. Síť posiloven ve 4 městech, ~3 500 členů s měsíční nebo roční permanentkou. Špička ve všední dny 17–19 h. V lednu boom nových členů, v létě útlum. Od září zdražila měsíční permanentka a odcházejí studenti." />
        <div className="row between">
          <span className="hint">Návrh přes AI trvá zhruba minutu. Data pak vzniknou během pár sekund.</span>
          <Button leftSection={<Sparkles size={14} />} onClick={() => interpret.mutate(draft.text)} disabled={!draft.text.trim() || busy} loading={interpret.isPending}>Navrhnout datový model</Button>
        </div>
      </Panel>

      {busy && <Loading title={edit.isPending ? 'Upravuji datový model' : 'Navrhuji tabulky a vzorce'} text="AI čte popis a skládá datový model." timer since={since} />}
      {interpret.isError && <ErrorNote title="Datový model se nepodařilo navrhnout" error={interpret.error} onRetry={() => interpret.mutate(draft.text)} />}

      {spec && !busy && (
        <>
          {(spec.notes.length > 0 || spec.unsupported_parts.length > 0) && (
            <Note tone={spec.unsupported_parts.length ? 'amber' : 'blue'} title={spec.unsupported_parts.length ? 'Model je navržený, část popisu ale vyjádřit nešla' : 'Jak AI popis pochopila'}>
              {spec.notes.map((n) => <div key={n}>{n}</div>)}
              {spec.unsupported_parts.length > 0 && <div><b>Vynecháno:</b> {spec.unsupported_parts.join(' · ')}</div>}
            </Note>
          )}
          <SpecView spec={spec} />
          <Panel icon={Wand2} title="2. Upravit" subtitle="Větou („přidej tabulku reklamací“, „zdražení až od října“, „dvakrát víc zákazníků“), nebo přímo v JSON. Co nezmíníte, zůstane.">
            <form className="row" onSubmit={(e) => { e.preventDefault(); if (instruction.trim()) edit.mutate({ text: instruction, spec }) }}>
              <TextInput className="grow" value={instruction} onChange={(e) => setInstruction(e.currentTarget.value)} placeholder="Co změnit…" aria-label="Úprava větou" />
              <Button type="submit" variant="default" leftSection={<Wand2 size={14} />} disabled={!instruction.trim()}>Upravit</Button>
            </form>
            {edit.isError && <ErrorNote title="Úprava se nepodařila" error={edit.error} />}
            <Accordion variant="contained">
              <Accordion.Item value="json"><Accordion.Control>Upravit JSON modelu</Accordion.Control>
                <Accordion.Panel><JsonEditor spec={spec} onApply={(s) => update({ spec: s })} /></Accordion.Panel>
              </Accordion.Item>
            </Accordion>
          </Panel>
          {create.isPending && <Loading timer since={since} title="Vytvářím data" text="Generuje se svět, svět bez příčin a kontroly konzistence." />}
          {create.isError && <ErrorNote title="Data se nepodařilo vytvořit" error={create.error} onRetry={() => create.mutate(spec)} />}
          <div className="panel action-bar">
            <div className="row">
              <Tag>{spec.tables.length} tabulek</Tag><Tag>{spec.days} dní</Tag><Tag>změn: {spec.effects.length}</Tag>
            </div>
            <Button loading={create.isPending} onClick={() => create.mutate(spec)} rightSection={<ArrowRight size={15} />}>Vytvořit data</Button>
          </div>
        </>
      )}
    </>
  )
}
