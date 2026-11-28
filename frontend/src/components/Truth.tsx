// „Odhalit pravdu“: porovnání detekce se skrytou pravdou a dopad proti světu bez příčin (falešné stopy v něm zůstávají).
import { Button, Table } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { Eye, Scale } from 'lucide-react'
import { useState } from 'react'
import { Area, CartesianGrid, ComposedChart, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '../api/client.ts'
import type { Findings } from '../api/types.ts'
import { causeLabel, dateLabel, daysText, fullWeeks, longDate, money, pct, thousands } from '../format.ts'
import type { useNames } from '../names.ts'
import { ChartTooltip, Legend, paddedDomain } from './charts.tsx'
import { ErrorNote, Loading, Panel, Tag } from './ui.tsx'
import { detectedDate } from './Verdict.tsx'

type TruthEvent = { event_id?: string; type?: string; role?: string; start_date?: string; entity?: string | null; params?: Record<string, unknown> }

const entityOf = (event: TruthEvent) => String(event.entity ?? event.params?.supplier_id ?? event.params?.region_id ?? '')

function timing(truth?: string, found?: string) {
  if (!truth || !found) return 'nelze určit'
  const days = Math.round((Date.parse(found) - Date.parse(truth)) / 86400000)
  return days === 0 ? 'na den přesně' : `o ${daysText(Math.abs(days))} ${days > 0 ? 'později' : 'dříve'}`
}

export default function Truth({ runId, finding, names }: { runId: string; finding: Findings; names: ReturnType<typeof useNames> }) {
  const [revealed, setRevealed] = useState(false)
  const truth = useQuery({ queryKey: ['truth', runId], queryFn: () => api.truth(runId), enabled: revealed })
  const counterfactual = useQuery({ queryKey: ['counterfactual', runId], queryFn: () => api.counterfactual(runId), enabled: revealed })

  if (!revealed) {
    return (
      <Panel icon={Eye} title="Měla analýza pravdu?" subtitle="Data jsme vytvořili simulací, takže skutečnou příčinu známe. Odhalte ji, až si projdete důkazy.">
        <div><Button leftSection={<Eye size={15} />} onClick={() => setRevealed(true)}>Odhalit pravdu</Button></div>
      </Panel>
    )
  }
  if (truth.isError || counterfactual.isError) {
    return <ErrorNote title="Pravdu se nepodařilo načíst" error={truth.error ?? counterfactual.error}
      onRetry={() => { void truth.refetch(); void counterfactual.refetch() }} />
  }
  if (!truth.data || !counterfactual.data) return <Loading title="Odkrývám pravdu" />

  const events = truth.data.events as TruthEvent[]
  const causes = events.filter((event) => event.role === 'cause')
  const decoys = events.filter((event) => event.role === 'decoy')
  const confident = finding.hypotheses.filter((h, i) => h.cause !== 'none' && (i === 0 || h.score >= 0.8))
  const weeks = fullWeeks(counterfactual.data).map((row) => ({
    ...row, band: [Math.min(row.revenue_actual, row.revenue_cf), Math.max(row.revenue_actual, row.revenue_cf)],
  }))
  // dopad se počítá ze všech dní, do grafu jdou jen celé týdny
  const actual = counterfactual.data.reduce((sum, row) => sum + row.revenue_actual, 0)
  const without = counterfactual.data.reduce((sum, row) => sum + row.revenue_cf, 0)
  const impact = without > 0 ? ((without - actual) / without) * 100 : 0

  return (
    <Panel icon={Scale} title="Detekce proti pravdě">
      <Table.ScrollContainer minWidth={560}>
        <Table className="data-table" verticalSpacing="xs">
          <Table.Thead><Table.Tr><Table.Th>Skutečná příčina</Table.Th><Table.Th>Začátek</Table.Th><Table.Th>Co našla analýza</Table.Th><Table.Th>Výsledek</Table.Th></Table.Tr></Table.Thead>
          <Table.Tbody>
            {causes.map((event) => {
              const entity = entityOf(event)
              const match = confident.find((h) => h.cause === event.type && (!entity || h.entity === entity))
              return (
                <Table.Tr key={String(event.event_id)}>
                  <Table.Td>{causeLabel(String(event.type))}{entity ? `: ${names.name(entity)}` : ''}</Table.Td>
                  <Table.Td>{event.start_date ? longDate(event.start_date) : '—'}</Table.Td>
                  <Table.Td>{match ? `stejná příčina, stopa ${timing(event.start_date, detectedDate(finding, match))}` : 'tuto příčinu s jistotou neoznačila'}</Table.Td>
                  <Table.Td><Tag tone={match ? 'green' : 'amber'}>{match ? 'Nalezeno' : 'Nenalezeno'}</Tag></Table.Td>
                </Table.Tr>
              )
            })}
            {causes.length === 0 && (
              <Table.Tr>
                <Table.Td>Žádná skutečná příčina poklesu</Table.Td><Table.Td>—</Table.Td>
                <Table.Td>{confident.length ? `označila: ${confident.map((h) => causeLabel(h.cause)).join(', ')}` : 'žádnou příčinu neoznačila'}</Table.Td>
                <Table.Td><Tag tone={confident.length ? 'amber' : 'green'}>{confident.length ? 'Falešný poplach' : 'Správně'}</Tag></Table.Td>
              </Table.Tr>
            )}
            {confident.filter((h) => causes.length > 0 && !causes.some((event) => event.type === h.cause && (!entityOf(event) || entityOf(event) === h.entity))).map((h) => (
              <Table.Tr key={`${h.cause}-${h.entity}`}>
                <Table.Td>—</Table.Td><Table.Td>—</Table.Td>
                <Table.Td>navíc označila: {causeLabel(h.cause)}{h.entity ? `, ${names.name(h.entity)}` : ''}</Table.Td>
                <Table.Td><Tag tone="amber">Navíc</Tag></Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
      {decoys.length > 0 && <p className="hint">Nastražená falešná stopa: {decoys.map((event) => causeLabel(String(event.type)).toLowerCase()).join(', ')}.</p>}
      <p className="body-text">
        {Math.abs(impact) < 0.05
          ? 'Ve stejném světě bez příčin by tržby vyšly prakticky stejně.'
          : <>Ve světě, který jsme vytvořili, jsou tržby kvůli událostem <b>o {pct(Math.abs(impact))} % {impact > 0 ? 'nižší' : 'vyšší'}</b> než ve stejném světě bez nich.</>}
      </p>
      <ResponsiveContainer width="100%" height={250}>
        <ComposedChart data={weeks} margin={{ top: 6, right: 12, left: 0, bottom: 0 }}>
          <CartesianGrid vertical={false} />
          <XAxis dataKey="date" tickFormatter={dateLabel} minTickGap={24} />
          <YAxis width={72} tickFormatter={thousands} domain={paddedDomain(weeks.flatMap((row) => row.band))} />
          <Tooltip content={<ChartTooltip format={money} title={(date) => `týden od ${dateLabel(date)}`} hide={['band']} />} />
          <Area dataKey="band" fill="var(--accent)" fillOpacity={0.3} stroke="none" isAnimationActive={false} />
          <Line dataKey="revenue_cf" name="Svět bez příčin" stroke="var(--text-tertiary)" strokeDasharray="5 4" strokeWidth={2} dot={false} isAnimationActive={false} />
          <Line dataKey="revenue_actual" name="Skutečný běh" stroke="var(--text-primary)" strokeWidth={2} dot={false} isAnimationActive={false} />
        </ComposedChart>
      </ResponsiveContainer>
      <div className="row between">
        <Legend items={[{ label: 'Skutečný běh', color: 'var(--text-primary)' }, { label: 'Svět bez příčin (falešná stopa zůstává)', color: 'var(--text-tertiary)' }, { label: 'Rozdíl', color: 'var(--accent)' }]} />
        <span className="hint">Jen celé týdny. Osa nezačíná od nuly.</span>
      </div>
    </Panel>
  )
}
