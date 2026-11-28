// Popis typů událostí (české názvy, jednotky, výchozí hodnoty) a převody den <-> datum.
import { BadgePercent, Megaphone, Tags, TrendingUp, Truck, type LucideIcon } from 'lucide-react'
import type { BaselineSummary, EventRole, EventType, Scenario, ScenarioEvent } from './api/types.ts'
import { longDate } from './format.ts'
import { EVENT_LABEL } from './labels.ts'

type EventKind = {
  label: string; icon: LucideIcon; param: string; strength: string; unit: string; min: number; max: number; initial: number
  entity: 'supplier_id' | 'region_id'; entityName: string; defaults: ScenarioEvent['params']
  /** region smí být null = celá síť */
  wholeNetwork?: boolean
  /** obecné mechaniky: volitelně jen jedna kategorie (category_id, null = všechny) */
  category?: boolean
  /** síla se zobrazuje se znaménkem (+400 %, −20 %) */
  signed?: boolean
  hint?: string
}

export const ROLE_LABEL: Record<EventRole, string> = { cause: 'skutečná příčina', decoy: 'falešná stopa', background: 'kulisa' }

export const EVENT_KINDS: Record<EventType, EventKind> = {
  supplier_delay: {
    label: EVENT_LABEL.supplier_delay, icon: Truck, param: 'max_delay_days', strength: 'Největší zpoždění dodávek', unit: 'dní', min: 0, max: 14, initial: 6,
    entity: 'supplier_id', entityName: 'Dodavatel', defaults: { supplier_id: 'SUP03', max_delay_days: 6 },
  },
  competitor_price_war: {
    label: EVENT_LABEL.competitor_price_war, icon: Tags, param: 'price_cut_pct', strength: 'O kolik zlevní konkurence', unit: '%', min: 0, max: 40, initial: 15,
    entity: 'region_id', entityName: 'Region', defaults: { region_id: 'REG2', price_cut_pct: 15 },
  },
  marketing_campaign: {
    label: EVENT_LABEL.marketing_campaign, icon: Megaphone, param: 'traffic_uplift_pct', strength: 'O kolik zvedne návštěvnost', unit: '%', min: 0, max: 40, initial: 12,
    entity: 'region_id', entityName: 'Kde běží', defaults: { traffic_uplift_pct: 12, region_id: null }, wholeNetwork: true,
  },
  demand_shift: {
    label: EVENT_LABEL.demand_shift, icon: TrendingUp, param: 'change_pct', strength: 'O kolik se změní poptávka', unit: '%', min: -90, max: 500, initial: 20,
    entity: 'region_id', entityName: 'Kde', defaults: { change_pct: 20, region_id: null, category_id: null },
    wholeNetwork: true, category: true, signed: true,
    hint: 'Sezóna, svátky, Black Friday, počasí. Bez kategorie mění návštěvnost, s kategorií jen nákupy v ní.',
  },
  price_change: {
    label: EVENT_LABEL.price_change, icon: BadgePercent, param: 'change_pct', strength: 'Změna ceny (sleva záporně)', unit: '%', min: -70, max: 100, initial: -20,
    entity: 'region_id', entityName: 'Kde', defaults: { change_pct: -20, region_id: null, category_id: null },
    wholeNetwork: true, category: true, signed: true,
    hint: 'Výprodej, akční sleva nebo zdražení. Poptávka zareaguje podle cenové citlivosti kategorie.',
  },
}

export function entityLabel(event: ScenarioEvent, baseline?: BaselineSummary) {
  const kind = EVENT_KINDS[event.type]
  const id = event.params[kind.entity]
  const where = id == null ? 'celá síť' : (event.type === 'supplier_delay'
    ? baseline?.suppliers.find((x) => x.supplier_id === id)?.name
    : baseline?.regions.find((x) => x.region_id === id)?.name) ?? String(id)
  const cat = kind.category ? event.params.category_id : null
  if (cat == null) return where
  return `${baseline?.categories.find((x) => x.category_id === cat)?.name ?? String(cat)}, ${where}`
}

/** Síla události s jednotkou, u obecných mechanik se znaménkem: „+400 %“, „−20 %“. */
export function strengthLabel(event: ScenarioEvent) {
  const kind = EVENT_KINDS[event.type]
  const v = Number(event.params[kind.param] ?? kind.initial)
  return `${kind.signed && v > 0 ? '+' : ''}${v.toLocaleString('cs-CZ')} ${kind.unit}`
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

/** Pole firmy, která jdou nastavit (popisek, meze podle scenario.Company). */
export const COMPANY_FIELDS = [
  { key: 'n_regions', label: 'Regiony', min: 1, max: 8 },
  { key: 'n_stores', label: 'Prodejny', min: 2, max: 60 },
  { key: 'n_suppliers', label: 'Dodavatelé', min: 2, max: 30 },
  { key: 'n_categories', label: 'Kategorie zboží', min: 3, max: 20 },
  { key: 'n_products', label: 'Produkty', min: 20, max: 1000 },
  { key: 'n_customers', label: 'Zákazníci', min: 100, max: 200000 },
] as const

const DIFFICULTY: Record<Scenario['difficulty'], string> = { easy: 'lehká', medium: 'střední', hard: 'těžká' }

/** Událost jednou větou: „Cenová válka, Jižní Morava: 20 %, od 1. 4. 2026 do konce období“. */
export function describeEvent(scenario: Scenario, event: ScenarioEvent, baseline?: BaselineSummary) {
  const kind = EVENT_KINDS[event.type]
  const end = event.duration_days ? longDate(dayToDate(scenario, Math.min(scenario.period.days, event.start_day + event.duration_days) - 1)) : 'konce období'
  const role = event.role === 'cause' ? '' : ` (${ROLE_LABEL[event.role]})`
  return `${kind.label}, ${entityLabel(event, baseline)}: ${strengthLabel(event)}, od ${longDate(dayToDate(scenario, event.start_day))} do ${end}${role}`
}

/** Co se mezi dvěma scénáři změnilo, česky po řádcích (pro shrnutí po „Upravit větou“). */
export function describeChanges(before: Scenario, after: Scenario, baseline?: BaselineSummary): string[] {
  const out: string[] = []
  const diff = (label: string, a: string | number, b: string | number) => { if (a !== b) out.push(`${label}: ${a} → ${b}`) }
  diff('Název firmy', before.company.name, after.company.name)
  for (const f of COMPANY_FIELDS) diff(f.label, before.company[f.key], after.company[f.key])
  diff('Začátek období', longDate(before.period.start), longDate(after.period.start))
  diff('Délka období (dny)', before.period.days, after.period.days)
  diff('Obtížnost', DIFFICULTY[before.difficulty], DIFFICULTY[after.difficulty])
  diff('Číslo náhody', before.seed, after.seed)
  // události párujeme podle typu a dodavatele/regionu (ID se po úpravě přečíslují), pak podle pořadí v typu
  const left = [...after.events]
  const take = (e: ScenarioEvent) => {
    const entity = (x: ScenarioEvent) => `${x.params[EVENT_KINDS[x.type].entity] ?? ''}|${x.params.category_id ?? ''}`
    const i = left.findIndex((x) => x.type === e.type && entity(x) === entity(e))
    const j = i >= 0 ? i : left.findIndex((x) => x.type === e.type)
    return j >= 0 ? left.splice(j, 1)[0] : undefined
  }
  for (const old of before.events) {
    const next = take(old)
    if (!next) { out.push(`− ${describeEvent(before, old, baseline)}`); continue }
    const parts = eventParts(before, old, baseline)
    const nextParts = eventParts(after, next, baseline)
    const changed = (Object.keys(parts) as (keyof typeof parts)[]).filter((k) => parts[k] !== nextParts[k]).map((k) => `${k} ${parts[k]} → ${nextParts[k]}`)
    if (changed.length) out.push(`${EVENT_KINDS[old.type].label}: ${changed.join(', ')}`)
  }
  left.forEach((e) => out.push(`+ ${describeEvent(after, e, baseline)}`))
  return out
}

function eventParts(scenario: Scenario, event: ScenarioEvent, baseline?: BaselineSummary) {
  const kind = EVENT_KINDS[event.type]
  const end = event.duration_days ? longDate(dayToDate(scenario, Math.min(scenario.period.days, event.start_day + event.duration_days) - 1)) : 'konec období'
  return {
    [kind.entityName.toLowerCase()]: entityLabel(event, baseline),
    síla: strengthLabel(event),
    začátek: longDate(dayToDate(scenario, event.start_day)),
    konec: end,
    náběh: `${event.ramp_days} d`,
    role: ROLE_LABEL[event.role],
  }
}

/** Události, které odkazují na dodavatele/region, který ve firmě (po změně velikosti) není. */
export function brokenEvents(scenario: Scenario, baseline?: BaselineSummary) {
  if (!baseline) return []
  return scenario.events.filter((e) => {
    const id = e.params[EVENT_KINDS[e.type].entity]
    const cat = EVENT_KINDS[e.type].category ? e.params.category_id : null
    if (cat != null && !baseline.categories.some((x) => x.category_id === cat)) return true
    if (id == null) return false
    return e.type === 'supplier_delay' ? !baseline.suppliers.some((x) => x.supplier_id === id) : !baseline.regions.some((x) => x.region_id === id)
  })
}
