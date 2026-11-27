// Společné prvky grafů: pevné pořadí barev, tooltip v barvách motivu a legenda mimo SVG.

export const SERIES_COLORS = [1, 2, 3, 4, 5, 6, 7, 8].map((i) => `var(--series-${i})`)
export const seriesColor = (index: number) => SERIES_COLORS[index % SERIES_COLORS.length]

type Entry = { dataKey?: unknown; name?: unknown; value?: unknown; color?: string }

/** Tooltip pro Recharts: <Tooltip content={<ChartTooltip format={…} title={…}/>}/> */
export function ChartTooltip({ active, payload, label, format, title, hide = [] }: {
  active?: boolean; payload?: readonly Entry[]; label?: unknown
  format: (value: number) => string; title?: (label: string) => string; hide?: string[]
}) {
  const items = (payload ?? []).filter((p) => p.value !== null && p.value !== undefined && !hide.includes(String(p.dataKey)))
  if (!active || items.length === 0) return null
  return (
    <div className="chart-tooltip">
      <b>{title ? title(String(label)) : String(label)}</b>
      {[...items].sort((a, b) => Number(b.value) - Number(a.value)).map((p) => (
        <div key={String(p.dataKey)}>
          <span><i className="dot" style={{ background: p.color }} />{String(p.name)}</span>
          <span>{format(Number(p.value))}</span>
        </div>
      ))}
    </div>
  )
}

export function Legend({ items }: { items: { label: string; color: string }[] }) {
  return (
    <div className="legend">
      {items.map((item) => <span key={item.label}><i className="dot" style={{ background: item.color }} />{item.label}</span>)}
    </div>
  )
}

/** Rozsah osy Y zaokrouhlený na „hezké“ meze s malou rezervou – u čar nemusí osa začínat nulou, jinak by změna nebyla vidět. */
export function paddedDomain(values: number[]): [number, number] {
  const finite = values.filter(Number.isFinite)
  if (!finite.length) return [0, 1]
  const min = Math.min(...finite), max = Math.max(...finite)
  const span = max - min || Math.abs(max) * 0.1 || 1
  const raw = (span * 1.2) / 4
  const magnitude = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 2.5, 5, 10].map((m) => m * magnitude).find((s) => s >= raw) ?? raw
  // toPrecision maže chyby plovoucí čárky (0.6000000000001)
  const clean = (v: number) => Number(v.toPrecision(12))
  const low = Math.floor((min - span * 0.05) / step) * step
  return [clean(min >= 0 ? Math.max(0, low) : low), clean(Math.ceil((max + span * 0.05) / step) * step)]
}
