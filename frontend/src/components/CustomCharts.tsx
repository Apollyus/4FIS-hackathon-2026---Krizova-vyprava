// Grafy na míru: přednastavené pohledy podle role (Obchod, Logistika, Zákaznická péče, Vedení)
// + graf z textu přes AI. Oba zdroje vrací ChartResult, kreslí je jeden ChartCard.
import { Alert, Badge, Button, Card, CloseButton, Code, Group, Loader, SegmentedControl, SimpleGrid, Stack, Text, Textarea, Title } from '@mantine/core'
import { useMutation, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '../api/client.ts'
import type { ChartResult, Row } from '../api/types.ts'
import { dateLabel } from '../format.ts'

const COLORS = ['#4263eb', '#12b886', '#f08c00', '#e64980', '#7950f2', '#15aabf', '#82c91e', '#fa5252', '#868e96', '#fab005']
const EXAMPLES = ['tržby po regionech po týdnech', 'top 5 dodavatelů podle zpožděných dodávek', 'průměrný košík podle segmentu zákazníků po měsících', 'NPS podle prodejny']

const isDate = (v: unknown) => typeof v === 'string' && /^\d{4}-\d{2}(-\d{2})?$/.test(v)
const xLabel = (v: unknown) => (isDate(v) && String(v).length === 10 ? dateLabel(String(v)) : String(v))
const num = (v: number) => {
  const a = Math.abs(v)
  if (a >= 1e6) return `${(v / 1e6).toLocaleString('cs-CZ', { maximumFractionDigits: 1 })} mil.`
  if (a >= 1e4) return `${Math.round(v / 1e3).toLocaleString('cs-CZ')} tis.`
  return v.toLocaleString('cs-CZ', { maximumFractionDigits: 2 })
}

/** Dlouhý formát (x, series, y) -> široký (x, <série1>, <série2>…), aby šel nakreslit jednou čarou na sérii. */
function toChartData(chart: ChartResult): { data: Row[]; keys: string[] } {
  if (!chart.series) return { data: chart.rows, keys: chart.y }
  const y = chart.y[0], byX = new Map<string, Row>(), keys = new Set<string>()
  for (const row of chart.rows) {
    const x = String(row[chart.x]), s = String(row[chart.series])
    keys.add(s)
    const item = byX.get(x) ?? { [chart.x]: row[chart.x] }
    item[s] = row[y]
    byX.set(x, item)
  }
  // seřazené série -> stejná entita (SUP03, Praha…) má ve všech grafech stejnou barvu
  return { data: [...byX.values()], keys: [...keys].sort((a, b) => a.localeCompare(b, 'cs')).slice(0, COLORS.length) }
}

function ChartCard({ chart, onClose }: { chart: ChartResult; onClose?: () => void }) {
  const [showSql, setShowSql] = useState(false)
  const { data, keys } = toChartData(chart)
  const common = { data, margin: { top: 8, right: 12, left: 0, bottom: 0 } }
  const axes = <>
    <CartesianGrid strokeDasharray="3 3" />
    <XAxis dataKey={chart.x} tickFormatter={xLabel} minTickGap={16} />
    <YAxis width={72} tickFormatter={num} />
    <Tooltip labelFormatter={xLabel} formatter={(v) => [`${num(Number(v))} ${chart.y_label}`.trim()]} />
    {keys.length > 1 && <Legend />}
  </>
  const body = chart.chart_type === 'bar'
    ? <BarChart {...common}>{axes}{keys.map((k, i) => <Bar key={k} dataKey={k} fill={COLORS[i % COLORS.length]} />)}</BarChart>
    : chart.chart_type === 'area'
      ? <AreaChart {...common}>{axes}{keys.map((k, i) => <Area key={k} dataKey={k} stroke={COLORS[i % COLORS.length]} fill={COLORS[i % COLORS.length]} fillOpacity={0.15} />)}</AreaChart>
      : <LineChart {...common}>{axes}{keys.map((k, i) => <Line key={k} dataKey={k} stroke={COLORS[i % COLORS.length]} strokeWidth={2} dot={false} />)}</LineChart>
  return (
    <Card withBorder>
      <Stack gap={6}>
        <Group justify="space-between" wrap="nowrap" align="flex-start">
          <Stack gap={0}>
            <Group gap="xs"><Text fw={700}>{chart.title}</Text>{chart.id === 'ai' && <Badge size="xs" color="violet">AI</Badge>}</Group>
            <Text size="xs" c="dimmed">{chart.description}{chart.y_label ? ` · ${chart.y_label}` : ''}</Text>
          </Stack>
          {onClose && <CloseButton aria-label="Zavřít graf" onClick={onClose} />}
        </Group>
        {chart.error ? <Alert color="red">Graf se nepodařilo spočítat: {chart.error}</Alert>
          : chart.rows.length === 0 ? <Text c="dimmed" size="sm">Dotaz nevrátil žádná data.</Text>
          : <ResponsiveContainer width="100%" height={260}>{body}</ResponsiveContainer>}
        <Button variant="subtle" size="compact-xs" w="fit-content" onClick={() => setShowSql(v => !v)}>{showSql ? 'Skrýt SQL' : 'Zobrazit SQL'}</Button>
        {showSql && <Code block style={{ whiteSpace: 'pre-wrap' }}>{chart.sql}</Code>}
      </Stack>
    </Card>
  )
}

export default function CustomCharts({ runId }: { runId: string }) {
  const roles = useQuery({ queryKey: ['views'], queryFn: api.views })
  const [role, setRole] = useState('sales')
  const charts = useQuery({ queryKey: ['roleViews', runId, role], queryFn: () => api.roleViews(runId, role), enabled: !!runId })
  const [question, setQuestion] = useState('')
  const [aiCharts, setAiCharts] = useState<ChartResult[]>([])
  const ask = useMutation({
    mutationFn: (q: string) => api.aiChart(runId, q),
    onSuccess: (chart) => { setAiCharts(list => [chart, ...list]); setQuestion('') },
  })
  const submit = () => { if (question.trim() && !ask.isPending) ask.mutate(question.trim()) }

  return (
    <Card withBorder bg="var(--mantine-color-gray-0)">
      <Stack>
        <Group justify="space-between">
          <Title order={3}>Vlastní pohled</Title>
          {roles.data && <SegmentedControl value={role} onChange={setRole} data={roles.data.map(r => ({ value: r.role, label: r.label }))} />}
        </Group>

        <Card withBorder>
          <Stack gap="xs">
            <Text fw={600}>Zeptejte se AI na graf</Text>
            <Group align="flex-end" wrap="nowrap">
              <Textarea style={{ flex: 1 }} autosize minRows={1} placeholder="např. tržby po regionech po týdnech"
                value={question} onChange={(e) => setQuestion(e.currentTarget.value)}
                onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); submit() } }} />
              <Button onClick={submit} loading={ask.isPending} disabled={!question.trim()}>Vytvořit graf</Button>
            </Group>
            <Group gap={6}>{EXAMPLES.map(q => <Badge key={q} variant="light" style={{ cursor: 'pointer', textTransform: 'none' }} onClick={() => ask.mutate(q)}>{q}</Badge>)}</Group>
            {ask.isError && <Alert color="orange">{ask.error.message}</Alert>}
          </Stack>
        </Card>

        {aiCharts.length > 0 && <SimpleGrid cols={{ base: 1, lg: 2 }}>
          {aiCharts.map((chart, i) => <ChartCard key={`${chart.title}-${i}`} chart={chart} onClose={() => setAiCharts(list => list.filter((_, j) => j !== i))} />)}
        </SimpleGrid>}

        {charts.isError ? <Alert color="red">Pohled se nepodařilo načíst: {charts.error.message}</Alert>
          : !charts.data ? <Loader aria-label="Načítám pohled" />
          : <SimpleGrid cols={{ base: 1, lg: 2 }}>{charts.data.map(chart => <ChartCard key={chart.id} chart={chart} />)}</SimpleGrid>}
      </Stack>
    </Card>
  )
}
