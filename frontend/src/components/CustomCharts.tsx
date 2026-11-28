// Grafy na míru: přednastavené pohledy podle role (Obchod, Logistika, Zákaznická péče, Vedení)
// + graf z textu přes AI. Oba zdroje vrací ChartResult, kreslí je jeden ChartCard.
import { ActionIcon, Button, SegmentedControl, Table, TextInput } from '@mantine/core'
import { useMutation, useQuery } from '@tanstack/react-query'
import { Code, Sparkles, Table2, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '../api/client.ts'
import type { ChartResult, Row } from '../api/types.ts'
import { compact, dateLabel, decimal } from '../format.ts'
import { ChartTooltip, Legend, SERIES_COLORS, seriesColor } from './charts.tsx'
import { ErrorNote, Loading, Note, Panel, Tag } from './ui.tsx'

const EXAMPLES = ['tržby po regionech po týdnech', 'top 5 dodavatelů podle zpožděných dodávek', 'průměrný košík podle segmentu zákazníků po měsících', 'NPS podle prodejny']

const WORLD_EXAMPLES = ['počet záznamů po týdnech podle skupin', 'top 10 nejaktivnějších zákazníků', 'průměr po měsících']

const isDate = (v: unknown) => typeof v === 'string' && /^\d{4}-\d{2}(-\d{2})?$/.test(v)
const xLabel = (v: unknown) => (isDate(v) && String(v).length === 10 ? dateLabel(String(v)) : String(v))

/** Dlouhý formát (x, series, y) -> široký (x, <série1>, <série2>…), aby šel nakreslit jednou čarou na sérii. */
function toChartData(chart: ChartResult): { data: Row[]; keys: string[]; hidden: number } {
  if (!chart.series) return { data: chart.rows, keys: chart.y, hidden: 0 }
  const y = chart.y[0], byX = new Map<string, Row>(), keys = new Set<string>()
  for (const row of chart.rows) {
    const x = String(row[chart.x]), s = String(row[chart.series])
    keys.add(s)
    const item = byX.get(x) ?? { [chart.x]: row[chart.x] }
    item[s] = row[y]
    byX.set(x, item)
  }
  // seřazené série -> stejná entita (SUP03, Praha…) má ve všech grafech stejnou barvu
  const sorted = [...keys].sort((a, b) => a.localeCompare(b, 'cs'))
  return { data: [...byX.values()], keys: sorted.slice(0, SERIES_COLORS.length), hidden: Math.max(0, sorted.length - SERIES_COLORS.length) }
}

function ChartCard({ chart, onClose }: { chart: ChartResult; onClose?: () => void }) {
  const [showSql, setShowSql] = useState(false)
  const [asTable, setAsTable] = useState(false)
  const { data, keys, hidden } = toChartData(chart)
  const common = { data, margin: { top: 6, right: 12, left: 0, bottom: 0 } }
  const axes = <>
    <CartesianGrid vertical={false} />
    <XAxis dataKey={chart.x} tickFormatter={xLabel} minTickGap={16} />
    <YAxis width={64} tickFormatter={compact} />
    <Tooltip content={<ChartTooltip format={(v) => `${decimal(v)} ${chart.y_label}`.trim()} title={xLabel} />} />
  </>
  const body = chart.chart_type === 'bar'
    ? <BarChart {...common}>{axes}{keys.map((k, i) => <Bar key={k} dataKey={k} fill={seriesColor(i)} radius={[4, 4, 0, 0]} isAnimationActive={false} />)}</BarChart>
    : chart.chart_type === 'area'
      ? <AreaChart {...common}>{axes}{keys.map((k, i) => <Area key={k} dataKey={k} stroke={seriesColor(i)} fill={seriesColor(i)} fillOpacity={0.15} strokeWidth={2} isAnimationActive={false} />)}</AreaChart>
      : <LineChart {...common}>{axes}{keys.map((k, i) => <Line key={k} dataKey={k} stroke={seriesColor(i)} strokeWidth={2} dot={false} isAnimationActive={false} />)}</LineChart>
  const columns = Object.keys(chart.rows[0] ?? {})
  const hasData = !chart.error && chart.rows.length > 0
  return (
    <Panel title={<>{chart.title}{chart.id === 'ai' && <Tag tone="blue">vytvořila AI</Tag>}</>}
      subtitle={`${chart.description}${chart.y_label ? ` (${chart.y_label})` : ''}`}
      actions={onClose && <ActionIcon variant="subtle" color="gray" aria-label="Zavřít graf" onClick={onClose}><X size={15} /></ActionIcon>}>
      {chart.error ? <Note tone="red" title="Graf se nepodařilo spočítat">{chart.error}</Note>
        : chart.rows.length === 0 ? <p className="hint">Dotaz nevrátil žádná data.</p>
        : asTable ? (
          <Table.ScrollContainer minWidth={300} h={240}>
            <Table className="data-table" stickyHeader>
              <Table.Thead><Table.Tr>{columns.map((c) => <Table.Th key={c}>{c}</Table.Th>)}</Table.Tr></Table.Thead>
              <Table.Tbody>{chart.rows.slice(0, 500).map((row, i) => <Table.Tr key={i}>{columns.map((c) => <Table.Td key={c}>{String(row[c] ?? '')}</Table.Td>)}</Table.Tr>)}</Table.Tbody>
            </Table>
          </Table.ScrollContainer>
        ) : <ResponsiveContainer width="100%" height={240}>{body}</ResponsiveContainer>}
      {hasData && !asTable && keys.length > 1 && <Legend items={keys.map((k, i) => ({ label: k, color: seriesColor(i) }))} />}
      {hidden > 0 && !asTable && <p className="hint">Do grafu se vešlo {keys.length} sérií z {keys.length + hidden}. Všechny jsou v tabulce.</p>}
      <div className="row">
        {hasData && <Button variant="default" size="compact-xs" leftSection={<Table2 size={12} />} onClick={() => setAsTable((v) => !v)}>{asTable ? 'Zobrazit graf' : 'Zobrazit tabulku'}</Button>}
        <Button variant="default" size="compact-xs" leftSection={<Code size={12} />} onClick={() => setShowSql((v) => !v)}>{showSql ? 'Skrýt SQL' : 'Zobrazit SQL'}</Button>
      </div>
      {showSql && <pre className="code-block">{chart.sql}</pre>}
    </Panel>
  )
}

// grafy od AI přežijí přepnutí pohledu i stránky (do obnovení okna)
const savedAiCharts = new Map<string, ChartResult[]>()
/** Po smazání běhů (Nastavení) zapomenout AI grafy, patřily k datům, která už nejsou. */
export const clearSavedCharts = () => savedAiCharts.clear()

export default function CustomCharts({ runId }: { runId: string }) {
  // svět z jiného oboru má vlastní přehled (role „overview“) a AI dostane jeho schéma
  const world = runId.startsWith('world:')
  const roles = useQuery({ queryKey: world ? ['views', runId] : ['views'], queryFn: () => api.views(world ? runId : '') })
  const [picked, setRole] = useState('sales')
  const role = world ? 'overview' : picked
  const charts = useQuery({ queryKey: ['roleViews', runId, role], queryFn: () => api.roleViews(runId, role), enabled: !!runId })
  const [question, setQuestion] = useState('')
  const [aiCharts, setAiCharts] = useState<ChartResult[]>(() => savedAiCharts.get(runId) ?? [])
  useEffect(() => { savedAiCharts.set(runId, aiCharts) }, [runId, aiCharts])
  const ask = useMutation({
    mutationFn: (q: string) => api.aiChart(runId, q),
    onSuccess: (chart) => { setAiCharts((list) => [chart, ...list]); setQuestion('') },
  })
  const submit = () => { if (question.trim() && !ask.isPending) ask.mutate(question.trim()) }

  return (
    <div className="stack">
      <Panel icon={Sparkles} title="Zeptejte se na vlastní graf" subtitle="Napište otázku česky. AI z ní sestaví dotaz nad datasetem (potřebuje API klíč).">
        <form className="row" onSubmit={(e) => { e.preventDefault(); submit() }}>
          <TextInput style={{ flex: 1, minWidth: 240 }} aria-label="Otázka pro graf" placeholder={world ? `například: ${WORLD_EXAMPLES[0]}` : 'například: tržby po regionech po týdnech'}
            value={question} onChange={(e) => setQuestion(e.currentTarget.value)} />
          <Button type="submit" loading={ask.isPending} disabled={!question.trim()}>Vytvořit graf</Button>
        </form>
        <div className="row">
          {(world ? WORLD_EXAMPLES : EXAMPLES).map((q) => <button type="button" className="pill" key={q} disabled={ask.isPending} onClick={() => ask.mutate(q)}>{q}</button>)}
        </div>
        {ask.isError && <Note tone="amber" title="Graf od AI se nepodařilo vytvořit">{ask.error.message}</Note>}
      </Panel>

      {aiCharts.length > 0 && <div className="grid-2">
        {aiCharts.map((chart, i) => <ChartCard key={`${chart.title}-${i}`} chart={chart} onClose={() => setAiCharts((list) => list.filter((_, j) => j !== i))} />)}
      </div>}

      <div className="row between">
        <h2 className="section-title">{world ? 'Připravené pohledy' : 'Připravené pohledy podle role'}</h2>
        {roles.data && !world && <SegmentedControl size="xs" value={role} onChange={setRole} data={roles.data.map((r) => ({ value: r.role, label: r.label }))} />}
      </div>
      {charts.isError ? <ErrorNote title="Pohled se nepodařilo načíst" error={charts.error} onRetry={() => void charts.refetch()} />
        : !charts.data ? <Loading title="Načítám pohled" />
        : <div className="grid-2">{charts.data.map((chart) => <ChartCard key={chart.id} chart={chart} />)}</div>}
    </div>
  )
}
