// Stopy v datech: řady z Findings.series (zásoby, zpoždění, ceny konkurence, stížnosti), kampaň šedě.
import { Footprints } from 'lucide-react'
import { CartesianGrid, Line, LineChart, ReferenceArea, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { Findings, Row } from '../api/types.ts'
import { dateLabel, decimal, integer, pct } from '../format.ts'
import type { useNames } from '../names.ts'
import { campaignAreas } from './campaigns.ts'
import { ChartTooltip, Legend, paddedDomain, seriesColor } from './charts.tsx'
import { Empty, Panel } from './ui.tsx'

const REASONS: Record<string, string> = { out_of_stock: 'Není skladem', price: 'Cena', quality: 'Kvalita', service: 'Obsluha' }

const TRACES = [
  { key: 'delivery_delay', title: 'Zpoždění dodávek podle dodavatele', unit: 'průměr ve dnech za týden', format: (v: number) => `${decimal(v)} dne`, axis: (v: number) => decimal(v, 1), fromZero: true },
  { key: 'stockout_share', title: 'Vyprodané zboží podle dodavatele', unit: 'podíl položek s nulovou zásobou', format: (v: number) => `${pct(v * 100)} %`, axis: (v: number) => `${pct(v * 100)} %`, fromZero: true },
  { key: 'competitor_price_index', title: 'Ceny konkurence', unit: 'index, 1 = stejné ceny jako naše', format: (v: number) => decimal(v, 3), axis: (v: number) => decimal(v, 2), fromZero: false },
  { key: 'complaints', title: 'Stížnosti zákazníků', unit: 'počet za týden podle důvodu', format: integer, axis: integer, fromZero: true },
] as const

// svět z jiného oboru: stopy = ostatní tabulky událostí a průměry číselných sloupců (popisky z modelu)
const worldTraces = (names: ReturnType<typeof useNames>) => names.labels.traces.map((t) => ({
  key: t.key, title: t.title, unit: 'týdně, očištěno o běžnou sezónnost oboru', format: (v: number) => decimal(v, 1), axis: (v: number) => decimal(v, 0), fromZero: false,
}))

export default function Traces({ finding, campaigns, names }: { finding: Findings; campaigns: Row[]; names: ReturnType<typeof useNames> }) {
  const available = (names.labels.world ? worldTraces(names) : TRACES).map((trace) => ({ ...trace, entries: Object.entries(finding.series).filter(([key]) => key.startsWith(`${trace.key}|`)) }))
  const shown = available.filter((trace) => trace.entries.length > 0)
  const missing = available.filter((trace) => trace.entries.length === 0)
  if (!shown.length) return <Empty icon={Footprints} title="Žádné podezřelé stopy">Analýza u tohoto běhu nevrátila žádné doplňkové řady.</Empty>
  return (
    <>
      <div className="grid-2">
        {shown.map((trace) => {
          const dates = [...new Set(trace.entries.flatMap(([, points]) => points.map((p) => p.date)))].sort()
          const data = dates.map((date) => {
            const row: Record<string, string | number | null> = { date }
            for (const [key, points] of trace.entries) row[key] = points.find((p) => p.date === date)?.value ?? null
            return row
          })
          const lines = trace.entries.map(([key], index) => {
            const id = key.split('|')[1]
            return { key, label: trace.key === 'complaints' ? REASONS[id] ?? id : names.name(id), color: seriesColor(index) }
          })
          const values = trace.entries.flatMap(([, points]) => points.map((p) => p.value))
          const areas = campaignAreas(campaigns, dates)
          return (
            <Panel key={trace.key} title={trace.title} subtitle={`${trace.unit}${areas.length ? '. Šedý pruh je naše reklamní kampaň.' : ''}`}>
              <ResponsiveContainer width="100%" height={210}>
                <LineChart data={data} margin={{ top: 6, right: 12, left: 0, bottom: 0 }}>
                  <CartesianGrid vertical={false} />
                  <XAxis dataKey="date" tickFormatter={dateLabel} minTickGap={24} />
                  <YAxis width={52} tickFormatter={trace.axis} domain={trace.fromZero ? [0, 'auto'] : paddedDomain(values)} />
                  <Tooltip content={<ChartTooltip format={trace.format} title={(date) => `týden od ${dateLabel(date)}`} />} />
                  {areas.map((area) => <ReferenceArea key={area.key} x1={area.x1} x2={area.x2} fill="var(--text-tertiary)" fillOpacity={0.12} />)}
                  {lines.map((line) => <Line key={line.key} dataKey={line.key} name={line.label} stroke={line.color} strokeWidth={2} dot={false} isAnimationActive={false} />)}
                </LineChart>
              </ResponsiveContainer>
              <Legend items={lines} />
            </Panel>
          )
        })}
      </div>
      {missing.length > 0 && <p className="hint">Bez nálezu: {missing.map((trace) => trace.title.toLowerCase()).join(', ')}.</p>}
    </>
  )
}
