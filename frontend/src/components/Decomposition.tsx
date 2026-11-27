// Rozklad tržeb: návštěvnost × konverze × průměrný košík. Zasažené skupiny modře, ostatní šedě.
import { SegmentedControl } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { Split } from 'lucide-react'
import { useState } from 'react'
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '../api/client.ts'
import type { DecompRow, GroupBy } from '../api/types.ts'
import { compact, dateLabel, integer, money, pct } from '../format.ts'
import type { useNames } from '../names.ts'
import { ChartTooltip, Legend, paddedDomain } from './charts.tsx'
import { ErrorNote, Loading, Note, Panel } from './ui.tsx'

const VIEWS: { value: GroupBy; label: string }[] = [
  { value: 'total', label: 'Celkem' }, { value: 'region', label: 'Regiony' }, { value: 'category', label: 'Kategorie' }, { value: 'store', label: 'Prodejny' },
]

const METRICS = [
  { key: 'visitors', title: 'Návštěvnost', explain: 'kolik lidí přišlo', axis: compact, value: integer },
  { key: 'conversion', title: 'Konverze', explain: 'kolik z nich nakoupilo', axis: (v: number) => `${pct(v * 100)} %`, value: (v: number) => `${pct(v * 100)} %` },
  { key: 'avg_basket', title: 'Průměrný košík', explain: 'kolik utratili za nákup', axis: compact, value: money },
] as const

export default function Decomposition({ runId, affected, names }: { runId: string; affected: Set<string>; names: ReturnType<typeof useNames> }) {
  const [by, setBy] = useState<GroupBy>('region')
  const [focus, setFocus] = useState('')
  const query = useQuery({ queryKey: ['decompose', runId, by], queryFn: () => api.decompose(runId, by) })

  const rows = query.data ?? []
  const groups = [...new Set(rows.map((row) => row.group))].sort()
  const periods = [...new Set(rows.map((row) => row.period))].sort()
  const byKey = new Map<string, DecompRow>(rows.map((row) => [`${row.period}~${row.group}`, row]))
  const hit = groups.filter((group) => affected.has(group))
  const selected = groups.includes(focus) ? focus : ''
  const highlighted = (group: string) => (selected ? group === selected : affected.has(group))
  const color = (group: string) => (by === 'total' ? 'var(--series-1)' : highlighted(group) ? 'var(--accent-ink)' : 'var(--series-muted)')
  // zvýrazněné čáry se kreslí poslední, aby ležely nahoře
  const drawOrder = [...groups].sort((a, b) => Number(highlighted(a)) - Number(highlighted(b)))

  return (
    <Panel icon={Split} title="Z čeho se tržby skládají"
      subtitle="Tržby = návštěvnost × konverze × průměrný košík. Podle toho, který z nich se zlomil, poznáte druh problému."
      actions={<SegmentedControl size="xs" value={by} onChange={(value) => { setBy(value as GroupBy); setFocus('') }} data={VIEWS} />}>
      {query.isError ? <ErrorNote title="Rozklad se nepodařilo načíst" error={query.error} onRetry={() => void query.refetch()} />
        : !query.data ? <Loading title="Počítám rozklad tržeb" text="U kategorií to trvá několik sekund." />
        : <>
          {by !== 'total' && (
            <div className="row" role="group" aria-label="Zvýraznit skupinu">
              <span className="hint">{hit.length ? 'Modře jsou skupiny se zjištěným zlomem. Kliknutím zvýrazníte jednu:' : 'V tomto členění není zlom. Kliknutím zvýrazníte skupinu:'}</span>
              {groups.map((group) => (
                <button type="button" key={group} className="pill" aria-pressed={selected === group} onClick={() => setFocus(selected === group ? '' : group)}>
                  {affected.has(group) && <i className="dot" style={{ background: 'var(--accent-ink)' }} aria-label="se zlomem" />}
                  {names.name(group)}
                </button>
              ))}
            </div>
          )}
          {by === 'category' && <Note tone="neutral">Návštěvnost se měří za celou prodejnu, takže se mezi kategoriemi neliší. Sledujte konverzi.</Note>}
          {METRICS.map((metric) => {
            const data = periods.map((period) => {
              const item: Record<string, string | number | null> = { period }
              for (const group of groups) item[group] = byKey.get(`${period}~${group}`)?.[metric.key] ?? null
              return item
            })
            return (
              <div className="stack tight" key={metric.key}>
                <div className="body-text"><b>{metric.title}</b> <span className="hint">{metric.explain}</span></div>
                <ResponsiveContainer width="100%" height={170}>
                  <LineChart data={data} syncId="decomposition" margin={{ top: 6, right: 12, left: 0, bottom: 0 }}>
                    <CartesianGrid vertical={false} />
                    <XAxis dataKey="period" tickFormatter={dateLabel} minTickGap={24} />
                    <YAxis width={64} tickFormatter={metric.axis} domain={paddedDomain(rows.map((row) => row[metric.key]))} />
                    <Tooltip content={<ChartTooltip format={metric.value} title={(period) => `týden od ${dateLabel(period)}`} />} />
                    {drawOrder.map((group) => (
                      <Line key={group} dataKey={group} name={names.name(group)} stroke={color(group)}
                        strokeWidth={by === 'total' || highlighted(group) ? 2 : 1.25} dot={false} isAnimationActive={false} />
                    ))}
                  </LineChart>
                </ResponsiveContainer>
              </div>
            )
          })}
          <div className="row between">
            {by !== 'total' && <Legend items={[{ label: selected ? names.name(selected) : 'Se zlomem', color: 'var(--accent-ink)' }, { label: 'Ostatní', color: 'var(--series-muted)' }]} />}
            <span className="hint">Osy nezačínají od nuly, aby byla změna vidět.</span>
          </div>
        </>}
    </Panel>
  )
}
