// „Vyhodnotit analýzu“: porovnání závěru analýzy se scénářem a dopad proti světu bez příčin (falešné stopy v něm zůstávají).
import { Button, Table } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { ClipboardCheck, Scale } from 'lucide-react'
import { useState } from 'react'
import { Area, CartesianGrid, ComposedChart, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '../api/client.ts'
import type { Findings, Hypothesis } from '../api/types.ts'
import { dateLabel, daysText, fullWeeks, longDate, pct } from '../format.ts'
import type { useNames } from '../names.ts'
import { ChartTooltip, Legend, paddedDomain } from './charts.tsx'
import { ErrorNote, Loading, Panel, Tag } from './ui.tsx'
import { detectedDate } from './Verdict.tsx'

type TruthEvent = { event_id?: string; type?: string; role?: string; start_date?: string; entity?: string | null; params?: Record<string, unknown> }

const entityOf = (event: TruthEvent) => String(event.entity ?? event.params?.supplier_id ?? event.params?.region_id ?? '')

const sameCause = (event: TruthEvent, h: Hypothesis) => event.type === h.cause && (!entityOf(event) || entityOf(event) === h.entity)
// svět z jiného oboru: analýza příčinu nepojmenuje (zná jen zlomy), shoda = stejné místo / skupina
// (událost bez místa, např. zdražení všem, = zlom ve stejné metrice)
const sameWorldPlace = (event: TruthEvent & { metric?: string }, h: Hypothesis) => h.cause !== 'none'
  && (entityOf(event) ? entityOf(event) === h.entity : ['revenue', 'visitors'].includes(String(event.metric)) ? /:(revenue|visitors)$/.test(h.cause) : h.cause.endsWith(`:${event.metric}`))

/**
 * Páruje nálezy analýzy s událostmi 1:1. Jeden nález (např. jedna cenová válka v regionu) pokryje
 * jen jednu událost, a to tu se začátkem nejblíž nalezené stopě; druhá událost stejného druhu
 * zůstane „Nenalezeno“. Páry se berou od nejbližších, takže výsledek nezávisí na pořadí.
 */
function matchFindings(causes: TruthEvent[], found: Hypothesis[], dateOf: (h: Hypothesis) => string | undefined, same = sameCause) {
  const gap = (event: TruthEvent, h: Hypothesis) => {
    const a = Date.parse(String(event.start_date)), b = Date.parse(String(dateOf(h)))
    return Number.isFinite(a) && Number.isFinite(b) ? Math.abs(a - b) : Number.MAX_SAFE_INTEGER
  }
  const pairs = causes.flatMap((event, e) => found.map((h, i) => ({ e, i, d: gap(event, h) })).filter(({ i }) => same(event, found[i])))
  pairs.sort((x, y) => x.d - y.d)
  const byEvent = new Map<number, Hypothesis>(), used = new Set<number>()
  for (const { e, i } of pairs) {
    if (byEvent.has(e) || used.has(i)) continue
    byEvent.set(e, found[i]); used.add(i)
  }
  return { byEvent, extra: found.filter((_, i) => !used.has(i)) }
}

function timing(truth?: string, found?: string) {
  if (!truth || !found) return 'nelze určit'
  const days = Math.round((Date.parse(found) - Date.parse(truth)) / 86400000)
  return days === 0 ? 'na den přesně' : `o ${daysText(Math.abs(days))} ${days > 0 ? 'později' : 'dříve'}`
}

export default function Truth({ runId, finding, names }: { runId: string; finding: Findings; names: ReturnType<typeof useNames> }) {
  const labels = names.labels
  const causeLabel = labels.causeLabel
  const metricLower = labels.metric.toLowerCase()
  const [revealed, setRevealed] = useState(false)
  const truth = useQuery({ queryKey: ['truth', runId], queryFn: () => api.truth(runId), enabled: revealed })
  const counterfactual = useQuery({ queryKey: ['counterfactual', runId], queryFn: () => api.counterfactual(runId), enabled: revealed })

  if (!revealed) {
    return (
      <Panel icon={ClipboardCheck} title="Měla analýza pravdu?"
        subtitle={labels.world ? `Data jsme vytvořili podle datového modelu, takže víme, co se opravdu stalo. Vyhodnocení porovná závěr analýzy s příčinami ve světě a spočítá, o kolik se kvůli nim změnila metrika ${metricLower}.`
          : 'Data jsme vytvořili podle scénáře, takže víme, co se opravdu stalo. Vyhodnocení porovná závěr analýzy se scénářem a spočítá, kolik tržeb události stály.'}>
        <div><Button leftSection={<ClipboardCheck size={15} />} onClick={() => setRevealed(true)}>Vyhodnotit analýzu</Button></div>
      </Panel>
    )
  }
  if (truth.isError || counterfactual.isError) {
    return <ErrorNote title="Pravdu se nepodařilo načíst" error={truth.error ?? counterfactual.error}
      onRetry={() => { void truth.refetch(); void counterfactual.refetch() }} />
  }
  if (!truth.data || !counterfactual.data) return <Loading title="Vyhodnocuji analýzu" />

  const events = truth.data.events as TruthEvent[]
  const causes = events.filter((event) => event.role === 'cause')
  const decoys = events.filter((event) => event.role === 'decoy')
  const confident = finding.hypotheses.filter((h, i) => h.cause !== 'none' && (i === 0 || h.score >= 0.8))
  const { byEvent, extra } = matchFindings(causes, confident, (h) => detectedDate(finding, h), labels.world ? sameWorldPlace : sameCause)
  const weeks = fullWeeks(counterfactual.data).map((row) => ({
    ...row, band: [Math.min(row.revenue_actual, row.revenue_cf), Math.max(row.revenue_actual, row.revenue_cf)],
  }))
  // dopad se počítá ze všech dní, do grafu jdou jen celé týdny
  const actual = counterfactual.data.reduce((sum, row) => sum + row.revenue_actual, 0)
  const without = counterfactual.data.reduce((sum, row) => sum + row.revenue_cf, 0)
  const impact = without > 0 ? ((without - actual) / without) * 100 : 0

  return (
    <Panel icon={Scale} title="Vyhodnocení analýzy"
      subtitle={`Tabulka: pro každou skutečnou příčinu ze scénáře, jestli ji analýza našla a jak přesně trefila začátek. Graf: ${labels.world ? `skutečná metrika ${metricLower}` : 'skutečné tržby'} proti stejnému světu, ve kterém se příčiny nestaly.`}>
      <Table.ScrollContainer minWidth={560}>
        <Table className="data-table" verticalSpacing="xs">
          <Table.Thead><Table.Tr><Table.Th>Skutečná příčina</Table.Th><Table.Th>Začátek</Table.Th><Table.Th>Co našla analýza</Table.Th><Table.Th>Výsledek</Table.Th></Table.Tr></Table.Thead>
          <Table.Tbody>
            {causes.map((event, e) => {
              const entity = entityOf(event)
              const match = byEvent.get(e)
              return (
                <Table.Tr key={String(event.event_id)}>
                  <Table.Td>{causeLabel(String(event.type))}{entity ? `: ${names.name(entity)}` : ''}</Table.Td>
                  <Table.Td>{event.start_date ? longDate(event.start_date) : '—'}</Table.Td>
                  <Table.Td>{match ? `${labels.world ? `zlom na stejném místě (${causeLabel(match.cause).toLowerCase()})` : 'stejná příčina'}, stopa ${timing(event.start_date, detectedDate(finding, match))}` : 'tuto příčinu s jistotou neoznačila'}</Table.Td>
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
            {/* nález bez vlastní události: jiná příčina, nebo další nález téže příčiny, na který už událost nezbyla */}
            {causes.length > 0 && extra.map((h) => (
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
          ? `Ve stejném světě bez příčin by ${labels.world ? `metrika ${metricLower}` : 'tržby'} vyšl${labels.world ? 'a' : 'y'} prakticky stejně.`
          : <>Ve světě, který jsme vytvořili, {labels.world ? <>je metrika {metricLower}</> : 'jsou tržby'} kvůli událostem <b>o {pct(Math.abs(impact))} % {impact > 0 ? 'nižší' : 'vyšší'}</b> než ve stejném světě bez nich.</>}
      </p>
      <ResponsiveContainer width="100%" height={250}>
        <ComposedChart data={weeks} margin={{ top: 6, right: 12, left: 0, bottom: 0 }}>
          <CartesianGrid vertical={false} />
          <XAxis dataKey="date" tickFormatter={dateLabel} minTickGap={24} />
          <YAxis width={72} tickFormatter={labels.axis} domain={paddedDomain(weeks.flatMap((row) => row.band))} />
          <Tooltip content={<ChartTooltip format={labels.format} title={(date) => `týden od ${dateLabel(date)}`} hide={['band']} />} />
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
