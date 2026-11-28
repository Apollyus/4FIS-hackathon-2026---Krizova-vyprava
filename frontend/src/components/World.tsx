// Jiný obor než síť prodejen: text -> vlastní datový model a vzorce (LLM) -> dataset -> průzkum dat -> odhalení pravdy.
// Backend: story2data/world (běhy v runs/world). Obor pozná „Z pár vět“ samo (POST /api/world/classify); úprava je v Krok po kroku (WorldBuilder) a stránka Data
// pro vybraný svět (WorldData); ve výběru případu nese běh předponu „world:“ (viz worldRunId).
import { Accordion, Button, Pagination, Select, Table, Textarea, TextInput } from '@mantine/core'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowRight, Boxes, Database, Download, Eye, Globe, Play, Sparkles, Table2, Terminal, Wand2 } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { worldApi, WORLD_PREFIX, type Row, type WorldCondition, type WorldEffect, type WorldSpec, type WorldTable } from '../api/world.ts'
import { useNavigate } from 'react-router-dom'
import { ChartTooltip, Legend, seriesColor } from './charts.tsx'
import { ErrorNote, Loading, Note, PageHeader, Panel, Tag } from './ui.tsx'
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
function SpecView({ spec, hideEffects = false }: { spec: WorldSpec; hideEffects?: boolean }) {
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
      {!hideEffects && <Panel icon={Sparkles} title="Co se v datech děje" subtitle="Vzorce a změny, ze kterých se data vygenerují. Příčinu má analytik v datech najít, kulisa je běžný provoz.">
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
      </Panel>}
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
function WeeklyChart({ data, series, format = (v: number) => num(v) }: { data: Record<string, string | number>[]; series: { key: string; label: string; dashed?: boolean; color?: string }[]; format?: (v: number) => string }) {
  return (
    <>
      <div style={{ height: 260 }}>
        <ResponsiveContainer>
          <LineChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
            <CartesianGrid stroke="var(--border-subtle)" vertical={false} />
            <XAxis dataKey="week" tickFormatter={(v: string) => czDate(v).slice(0, -5)} tick={{ fontSize: 11 }} minTickGap={24} />
            <YAxis tick={{ fontSize: 11 }} width={56} tickFormatter={(v: number) => num(v)} />
            <Tooltip content={<ChartTooltip format={format} title={(l) => `týden od ${czDate(l)}`} />} />
            {series.map((s, i) => <Line key={s.key} dataKey={s.key} name={s.label} stroke={s.color ?? seriesColor(i)} strokeDasharray={s.dashed ? '5 4' : undefined} dot={false} strokeWidth={2} isAnimationActive={false} />)}
          </LineChart>
        </ResponsiveContainer>
      </div>
      <Legend items={series.map((s, i) => ({ label: s.label, color: s.color ?? seriesColor(i) }))} />
    </>
  )
}

function TableBrowser({ runId }: { runId: string }) {
  const tables = useQuery({ queryKey: ['world-tables', runId], queryFn: () => worldApi.tables(runId) })
  const [name, setName] = useState<string | null>(null)
  const [page, setPage] = useState(1)
  const current = tables.data?.find((t) => t.name === name) ?? tables.data?.[0]
  const PAGE = 50
  const rows = useQuery({ queryKey: ['world-rows', runId, current?.name, page], queryFn: () => worldApi.rows(runId, current!.name, PAGE, (page - 1) * PAGE), enabled: !!current })
  if (tables.isError) return <ErrorNote title="Tabulky nejde načíst" error={tables.error} />
  if (!tables.data || !current) return <Loading title="Načítám tabulky" />
  return (
    <div className="stack">
      <div className="world-chips">
        {tables.data.map((t) => (
          <button key={t.name} type="button" className={`chip ${t.name === current.name ? 'active' : ''}`} onClick={() => { setName(t.name); setPage(1) }}>
            {t.label ?? t.name} <span className="hint">{num(t.rows)}</span>
          </button>
        ))}
      </div>
      <div className="table-scroll">
        <Table className="data-table" striped verticalSpacing={4}>
          <Table.Thead><Table.Tr>{current.columns.map((c) => <Table.Th key={c.name} title={c.label ?? ''}>{c.name}</Table.Th>)}</Table.Tr></Table.Thead>
          <Table.Tbody>
            {(rows.data ?? []).map((r: Row, i) => (
              <Table.Tr key={i}>{current.columns.map((c) => <Table.Td key={c.name} className={r[c.name] === null ? 'hint' : ''}>{r[c.name] === null ? 'NULL' : String(r[c.name])}</Table.Td>)}</Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </div>
      <div className="row between">
        <span className="hint">{current.label ?? current.name}: {num(current.rows)} řádků{current.refs.length ? ` · odkazuje na ${current.refs.map((r) => r.table).join(', ')}` : ''}{current.parent ? ` · patří k ${current.parent}` : ''}</span>
        <Pagination size="sm" total={Math.max(1, Math.ceil(current.rows / PAGE))} value={page} onChange={setPage} />
      </div>
    </div>
  )
}

function SqlConsole({ runId, example }: { runId: string; example: string }) {
  const [query, setQuery] = useState(example)
  const run = useMutation({ mutationFn: () => worldApi.sql(runId, query) })
  return (
    <div className="stack">
      <Textarea value={query} onChange={(e) => setQuery(e.currentTarget.value)} autosize minRows={3} className="mono" spellCheck={false} aria-label="SQL dotaz" />
      <div className="row between">
        <span className="hint">Jen čtení (SELECT / WITH), nejvýš 500 řádků a 5 s.</span>
        <Button leftSection={<Play size={14} />} onClick={() => run.mutate()} loading={run.isPending}>Spustit</Button>
      </div>
      {run.isError && <ErrorNote title="Dotaz neprošel" error={run.error} />}
      {run.data && (
        <div className="table-scroll">
          <Table className="data-table" striped verticalSpacing={4}>
            <Table.Thead><Table.Tr>{run.data.columns.map((c) => <Table.Th key={c}>{c}</Table.Th>)}</Table.Tr></Table.Thead>
            <Table.Tbody>{run.data.rows.map((r, i) => <Table.Tr key={i}>{r.map((v, j) => <Table.Td key={j}>{v === null ? 'NULL' : String(v)}</Table.Td>)}</Table.Tr>)}</Table.Tbody>
          </Table>
          {run.data.truncated && <p className="hint">Zobrazeno prvních 500 řádků.</p>}
        </div>
      )}
    </div>
  )
}

function TruthView({ runId }: { runId: string }) {
  const truth = useQuery({ queryKey: ['world-truth', runId], queryFn: () => worldApi.truth(runId) })
  const [table, setTable] = useState<string | null>(null)
  const [metric, setMetric] = useState<'rows' | 'sum' | null>(null)
  if (truth.isError) return <ErrorNote title="Pravdu nejde načíst" error={truth.error} />
  if (!truth.data) return <Loading title="Odkrývám pravdu" />
  const t = truth.data
  const causes = t.effects.filter((e) => e.role === 'cause')
  // výchozí pohled: tabulka a metrika, kde se skutečnost od světa bez příčiny liší nejvíc
  const gaps = Object.entries(t.counterfactual).flatMap(([name, c]) => [
    { name, m: 'rows' as const, gap: Math.abs(c.rows_gap_pct) },
    ...Object.values(c.sums).slice(0, 1).map((v) => ({ name, m: 'sum' as const, gap: Math.abs(v.gap_pct) })),
  ]).sort((a, b) => b.gap - a.gap)
  const current = table ?? gaps[0]?.name ?? Object.keys(t.counterfactual)[0]
  const rows = t.weekly.filter((w) => w.table === current)
  const hasSum = rows.some((w) => w.metric)
  const best = gaps.find((g) => g.name === current)?.m ?? 'rows'
  const m = (metric ?? best) === 'sum' && hasSum ? 'sum' : 'rows'
  const data = rows.map((w) => ({ week: w.week, actual: m === 'sum' ? w.sum_actual ?? 0 : w.rows_actual, cf: m === 'sum' ? w.sum_cf ?? 0 : w.rows_cf }))
  const cf = t.counterfactual[current]
  return (
    <div className="stack">
      <Note tone="accent" title={causes.length ? `Skutečná příčina: ${causes.map((e) => e.label).join('; ')}` : 'Ve světě není žádná příčina, jen běžný provoz.'}>
        {causes.map((e) => { const d = effectText(e); return <div key={e.id}>{d.what}, {d.when}{d.where ? `, pro ${d.where}` : ''}</div> })}
      </Note>
      <div className="row">
        <Select size="xs" label="Tabulka" value={current} allowDeselect={false} data={Object.keys(t.counterfactual)} onChange={(v) => { setTable(v); setMetric(null) }} w={220} />
        {hasSum && <Select size="xs" label="Měřit" value={m} allowDeselect={false} w={220} onChange={(v) => setMetric(v as 'rows' | 'sum')}
          data={[{ value: 'rows', label: 'počet záznamů' }, { value: 'sum', label: `součet ${rows[0]?.metric}` }]} />}
      </div>
      <WeeklyChart data={data} series={[{ key: 'actual', label: 'skutečnost' }, { key: 'cf', label: 'svět bez příčiny', dashed: true, color: 'var(--series-muted)' }]} />
      {cf && (
        <p className="hint">
          {current}: {num(cf.rows_actual)} záznamů proti {num(cf.rows_cf)} bez příčiny ({signed(cf.rows_gap_pct)})
          {Object.entries(cf.sums).map(([k, v]) => ` · ${k}: ${signed(v.gap_pct)}`).join('')}
        </p>
      )}
      {t.data_issues.length > 0 && (
        <p className="hint">Pokažená data: {t.data_issues.map((d) => `${d.kind === 'duplicate' ? 'duplicity' : d.kind === 'missing' ? 'prázdné hodnoty' : 'překlepy'} v ${d.table}${d.column ? `.${d.column}` : ''}: ${num(d.count)}`).join(', ')}</p>
      )}
    </div>
  )
}

/** Stránka Data pro vybraný svět: kontroly, týdenní průběh, tabulky, SQL, export a odhalení pravdy. */
export function WorldData({ runId }: { runId: string }) {
  const run = useQuery({ queryKey: ['world-run', runId], queryFn: () => worldApi.run(runId) })
  const weekly = useQuery({ queryKey: ['world-weekly', runId], queryFn: () => worldApi.weekly(runId) })
  const [revealed, setRevealed] = useState(false)
  const chart = useMemo(() => {
    const byWeek = new Map<string, Record<string, string | number>>()
    for (const r of weekly.data ?? []) {
      const w = byWeek.get(r.week) ?? { week: r.week }
      w[r.table] = r.n
      byWeek.set(r.week, w)
    }
    return [...byWeek.values()].sort((a, b) => String(a.week).localeCompare(String(b.week)))
  }, [weekly.data])
  if (run.isError) return <ErrorNote title="Běh nejde načíst" error={run.error} />
  if (!run.data) return <Loading title="Načítám data" />
  const { meta, spec, checks } = run.data
  const facts = spec.tables.filter((t) => t.kind === 'fact' && !t.parent_table)
  const firstFact = spec.tables.find((t) => t.kind === 'fact')
  const example = firstFact ? `SELECT strftime('%Y-%m', date) AS mesic, COUNT(*) AS pocet\nFROM ${firstFact.name}\nGROUP BY mesic\nORDER BY mesic` : 'SELECT 1'
  return (
    <>
      <PageHeader icon={Database} title="Data" subtitle={`${meta.name} (${meta.domain}): datový model navrhla AI podle popisu firmy. Kontroly konzistence, průběh v čase, tabulky a vlastní SQL.`} />
      <SpecView spec={spec} hideEffects={!revealed} />
      <Panel icon={Database} title="Přehled dat" subtitle={`${Object.keys(meta.rows).length} tabulek · ${num(Object.values(meta.rows).reduce((a, b) => a + b, 0))} řádků · vytvořeno za ${num(meta.timings.total ?? 0, 1)} s`}
        actions={<Button component="a" href={worldApi.exportUrl(runId)} variant="default" leftSection={<Download size={14} />}>CSV (ZIP)</Button>}>
        <Note tone={meta.n_checks_passed === meta.n_checks ? 'green' : 'red'} title={`Prošlo ${meta.n_checks_passed} z ${meta.n_checks} kontrol konzistence`}>
          <Accordion variant="unstyled" chevronPosition="left">
            <Accordion.Item value="c"><Accordion.Control>Zobrazit kontroly</Accordion.Control>
              <Accordion.Panel>{checks.map((c) => <div key={c.name}>{c.passed ? '✓' : '✗'} {c.name}{c.passed ? '' : ` – ${c.detail}`}</div>)}</Accordion.Panel>
            </Accordion.Item>
          </Accordion>
        </Note>
        {chart.length > 0 && <WeeklyChart data={chart} series={facts.map((t) => ({ key: t.name, label: t.label ?? t.name }))} />}
      </Panel>
      <Panel icon={Table2} title="Tabulky" subtitle="Náhled vygenerovaných dat po stránkách.">
        <TableBrowser runId={runId} />
      </Panel>
      <Panel icon={Terminal} title="SQL" subtitle="Vlastní dotaz nad datasetem – stejně jako analytik nebo AI agent.">
        <SqlConsole key={runId} runId={runId} example={example} />
      </Panel>
      <Panel icon={Eye} title="Odhalit pravdu" subtitle="Co se ve světě opravdu stalo a jak by data vypadala bez příčiny."
        actions={!revealed && <Button variant="default" onClick={() => setRevealed(true)}>Odhalit</Button>}>
        {revealed ? <TruthView runId={runId} /> : <p className="hint">Nejdřív zkuste příčinu najít v datech sami.</p>}
      </Panel>
    </>
  )
}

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
