// Průzkum dat – verdikt, tržby se zlomem, důkazy (rozklad, stopy, vlastní grafy) a odhalení pravdy.  Vlastník: David.  Zadání: docs/tasks/03_david_ui.md
import { SegmentedControl, Tabs } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { ChartLine, Footprints, Search, Split } from 'lucide-react'
import { useState } from 'react'
import { CartesianGrid, Line, LineChart, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '../api/client.ts'
import { eventAreas, type TruthEvent } from '../components/eventAreas.ts'
import EventTimeline from '../components/EventTimeline.tsx'
import { ChartTooltip, paddedDomain } from '../components/charts.tsx'
import CustomCharts from '../components/CustomCharts.tsx'
import Decomposition from '../components/Decomposition.tsx'
import Traces from '../components/Traces.tsx'
import Truth from '../components/Truth.tsx'
import { Empty, ErrorNote, Loading, PageHeader, Panel } from '../components/ui.tsx'
import Verdict, { OtherHypotheses } from '../components/Verdict.tsx'
import { dateLabel, longDate, signedPct } from '../format.ts'
import { useNames } from '../names.ts'
import { useRunState } from '../RunState.tsx'

let lastView = 'verdict'

export default function InvestigationPage() {
  const { runId } = useRunState()
  const [view, setView] = useState(() => lastView)
  const [activeEvent, setActiveEvent] = useState<string | null>(null)
  const changeView = (next: string) => { lastView = next; setView(next) }
  const names = useNames(runId)
  const labels = names.labels        // co je metrika (tržby / výpůjčky…), u sítě prodejen beze změny
  const investigation = useQuery({ queryKey: ['investigate', runId], queryFn: () => api.investigate(runId), enabled: !!runId })
  const total = useQuery({ queryKey: ['decompose', runId, 'total'], queryFn: () => api.decompose(runId, 'total'), enabled: !!runId })
  // kampaně z dat (tabulka marketing_campaigns) – pozorovatelný údaj, ne skrytá pravda
  const campaigns = useQuery({ queryKey: ['tableRows', runId, 'marketing_campaigns'], queryFn: () => api.tableRows(runId, 'marketing_campaigns', 50, 0), enabled: !!runId && !labels.world })
  // všechny události ze scénáře (skrytá pravda) – v grafu tržeb jsou vidět hned, aby šlo porovnat příběh s daty
  const truth = useQuery({ queryKey: ['truth', runId], queryFn: () => api.truth(runId), enabled: !!runId })
  if (!runId) return <Empty icon={Search} title="Není vybraný žádný běh">Vyberte dataset v horní liště.</Empty>

  const finding = investigation.data
  const metricLower = labels.metric.toLowerCase()
  const revenue = (total.data ?? []).map((row) => ({ period: row.period, revenue: row.revenue }))
  const periods = revenue.map((row) => row.period)
  const areas = eventAreas((truth.data?.events ?? []) as TruthEvent[], periods)
  const symptom = finding?.symptom
  // zlom přijde jako den; na týdenní ose ho přiřadíme k týdnu, do kterého spadá
  const symptomWeek = symptom ? [...periods].reverse().find((period) => period <= symptom.date) : undefined

  return (
    <>
      <PageHeader icon={Search} title="Průzkum dat" subtitle="Co se ve firmě stalo, kdy a proč. Všechno se počítá jen z dat, která by měl i skutečný analytik.">
        <SegmentedControl value={view} onChange={changeView} data={[{ value: 'verdict', label: 'Závěr a důkazy' }, { value: 'custom', label: 'Vlastní pohled' }]} />
      </PageHeader>

      {view === 'custom' ? <CustomCharts runId={runId} /> : <>

      {investigation.isError ? <ErrorNote title="Analýzu se nepodařilo spočítat" error={investigation.error} onRetry={() => void investigation.refetch()} />
        : !finding ? <Loading timer title="Prohledávám data a ověřuji hypotézy" text="Obvykle to trvá asi 12 sekund. Grafy níže jsou k dispozici hned." />
        : <Verdict finding={finding} names={names} />}

      <Panel icon={ChartLine} title={`Týdenní ${metricLower}`}
        subtitle={[symptom ? `Svislá čára je zlom, který našla detekce (${longDate(symptom.date)}, ${signedPct(symptom.magnitude_pct)}).` : finding ? (labels.world ? `Detekce v hlavní metrice (${metricLower}) žádný trvalý zlom nenašla.` : 'Detekce v celkových tržbách žádný trvalý zlom nenašla.') : '',
          labels.world ? 'Hodnoty jsou očištěné o běžnou sezónnost oboru, zlom se hledá proti normálu.' : '',
          areas.length ? 'Pod grafem jsou události ze scénáře (falešné stopy a kulisy jsou označené). Najeďte na událost myší: zvýrazní se v grafu a ukáže se, kdy trvala.' : ''].join(' ')}>
        {total.isError ? <ErrorNote title={`${labels.metric} se nepodařilo načíst`} error={total.error} onRetry={() => void total.refetch()} />
          : !total.data ? <Loading title={`Načítám: ${metricLower}`} />
          : <>
            <ResponsiveContainer width="100%" height={240}>
              <LineChart data={revenue} margin={{ top: 18, right: 12, left: 0, bottom: 0 }}>
                <CartesianGrid vertical={false} />
                <XAxis dataKey="period" tickFormatter={dateLabel} minTickGap={24} />
                <YAxis width={72} tickFormatter={labels.axis} domain={paddedDomain(revenue.map((row) => row.revenue))} />
                <Tooltip content={<ChartTooltip format={labels.format} title={(period) => `týden od ${dateLabel(period)}`} />} />
                {areas.filter((area) => area.key === activeEvent && area.x2 > area.x1).map((area) =>
                  <ReferenceArea key={area.key} x1={area.x1} x2={area.x2} fill={area.color} fillOpacity={0.15} />)}
                {areas.map((area) => <ReferenceLine key={`${area.key}-start`} x={area.x1} stroke={area.color}
                  strokeOpacity={activeEvent === null || activeEvent === area.key ? 0.7 : 0.15} />)}
                <Line dataKey="revenue" name={labels.metric} stroke="var(--text-secondary)" strokeWidth={2} dot={false} isAnimationActive={false} />
                {symptomWeek && <ReferenceLine x={symptomWeek} stroke="var(--accent-ink)" strokeWidth={2} strokeDasharray="5 4"
                  label={{ value: `zlom ${dateLabel(symptom!.date)}`, position: 'top', fill: 'var(--accent-ink)', fontSize: 11 }} />}
              </LineChart>
            </ResponsiveContainer>
            <EventTimeline areas={areas} weeks={periods} names={names} active={activeEvent} onActive={setActiveEvent} plotLeft={72} plotRight={12} />
            <span className="hint">Osa nezačíná od nuly, aby byla změna vidět.</span>
          </>}
      </Panel>

      <Tabs defaultValue="decomposition" keepMounted={false}>
        <Tabs.List mb="sm">
          <Tabs.Tab value="decomposition" leftSection={<Split size={14} />}>{labels.world ? `Rozklad: ${metricLower}` : 'Rozklad tržeb'}</Tabs.Tab>
          <Tabs.Tab value="traces" leftSection={<Footprints size={14} />}>Stopy v datech</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="decomposition">
          <Decomposition runId={runId} affected={new Set(finding?.localized.map((m) => m.group))} names={names} />
        </Tabs.Panel>
        <Tabs.Panel value="traces">
          <div className="stack">
            {finding ? <Traces finding={finding} campaigns={campaigns.data ?? []} names={names} />
              : <Loading title="Stopy se objeví po dokončení analýzy" />}
          </div>
        </Tabs.Panel>
      </Tabs>

      {finding && <OtherHypotheses finding={finding} names={names} />}
      {finding && <Truth runId={runId} finding={finding} names={names} />}
      </>}
    </>
  )
}
