// Popis typů událostí (české názvy, jednotky, výchozí hodnoty) a převody den <-> datum.
import { Megaphone, Tags, Truck, type LucideIcon } from 'lucide-react'
import type { BaselineSummary, EventType, Scenario, ScenarioEvent } from './api/types.ts'

type EventKind = {
  label: string; icon: LucideIcon; param: string; strength: string; unit: string; max: number; initial: number
  entity: 'supplier_id' | 'region_id'; entityName: string; defaults: ScenarioEvent['params']
}

export const EVENT_KINDS: Record<EventType, EventKind> = {
  supplier_delay: {
    label: 'Zpoždění dodavatele', icon: Truck, param: 'max_delay_days', strength: 'Největší zpoždění dodávek', unit: 'dní', max: 14, initial: 6,
    entity: 'supplier_id', entityName: 'Dodavatel', defaults: { supplier_id: 'SUP03', max_delay_days: 6 },
  },
  competitor_price_war: {
    label: 'Cenová válka', icon: Tags, param: 'price_cut_pct', strength: 'O kolik zlevní konkurence', unit: '%', max: 40, initial: 15,
    entity: 'region_id', entityName: 'Region', defaults: { region_id: 'REG2', price_cut_pct: 15 },
  },
  marketing_campaign: {
    label: 'Reklamní kampaň', icon: Megaphone, param: 'traffic_uplift_pct', strength: 'O kolik zvedne návštěvnost', unit: '%', max: 40, initial: 12,
    entity: 'region_id', entityName: 'Kde běží', defaults: { traffic_uplift_pct: 12, region_id: null },
  },
}

export function entityLabel(event: ScenarioEvent, baseline?: BaselineSummary) {
  const id = event.params[EVENT_KINDS[event.type].entity]
  if (id == null) return 'celá síť'
  const found = event.type === 'supplier_delay'
    ? baseline?.suppliers.find((x) => x.supplier_id === id)?.name
    : baseline?.regions.find((x) => x.region_id === id)?.name
  return found ?? String(id)
}

const startMs = (scenario: Scenario) => Date.parse(`${scenario.period.start}T00:00:00Z`)

export function dayToDate(scenario: Scenario, day: number) {
  const start = startMs(scenario)
  return Number.isFinite(start) ? new Date(start + day * 86400000).toISOString().slice(0, 10) : ''
}

/** Začátek události jako pořadí dne, oříznutý do období (scénář vyžaduje 0 <= start_day < days). */
export function dateToDay(scenario: Scenario, date: string) {
  return Math.min(scenario.period.days - 1, Math.max(0, Math.round((Date.parse(`${date}T00:00:00Z`) - startMs(scenario)) / 86400000)))
}

/** Platné datum z <input type="date">: celé YYYY-MM-DD a rozumný rok (při psaní roku chodí i "0002-01-01"). */
export function isValidDate(value: string) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false
  const year = Number(value.slice(0, 4))
  return year >= 2000 && year <= 2100 && Number.isFinite(Date.parse(`${value}T00:00:00Z`))
}
