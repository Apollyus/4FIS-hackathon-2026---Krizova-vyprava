// Sdílené formátování a pomocné výpočty pro grafy (česká čísla, týdenní agregace, popisky příčin).
import type { CounterfactualRow } from './api/types.ts'

export const money = (v: number) =>
  new Intl.NumberFormat('cs-CZ', { style: 'currency', currency: 'CZK', maximumFractionDigits: 0 }).format(v)
export const pct = (v: number) => v.toLocaleString('cs-CZ', { maximumFractionDigits: 1 })
export const thousands = (v: number) => `${Math.round(v / 1000).toLocaleString('cs-CZ')} tis.`
export const dateLabel = (value: string) =>
  new Date(`${value}T00:00:00`).toLocaleDateString('cs-CZ', { day: 'numeric', month: 'numeric' })

export const CAUSE_LABEL: Record<string, string> = {
  supplier_delay: 'Zpoždění dodavatele', competitor_price_war: 'Cenová válka konkurence',
  marketing_campaign: 'Marketingová kampaň', none: 'Nic mimořádného', other: 'Jiná příčina',
}
export const causeLabel = (c: string) => CAUSE_LABEL[c] ?? c

/** Denní řady kontrafaktuálu -> týdny (od pondělí), ať víkendové špičky nepřehluší rozdíl. */
export function weekly(rows: CounterfactualRow[]) {
  const byWeek = new Map<string, { date: string; revenue_actual: number; revenue_cf: number }>()
  for (const r of rows) {
    const d = new Date(`${r.date}T00:00:00Z`)
    d.setUTCDate(d.getUTCDate() - ((d.getUTCDay() + 6) % 7))
    const key = d.toISOString().slice(0, 10)
    const w = byWeek.get(key) ?? { date: key, revenue_actual: 0, revenue_cf: 0 }
    w.revenue_actual += r.revenue_actual
    w.revenue_cf += r.revenue_cf
    byWeek.set(key, w)
  }
  return [...byWeek.values()].sort((a, b) => a.date.localeCompare(b.date))
}
