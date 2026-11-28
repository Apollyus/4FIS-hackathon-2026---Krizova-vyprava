// Události ze scénáře (skrytá pravda) -> pruhy na týdenní ose grafu tržeb.
import { EVENT_LABEL } from '../labels.ts'
import { seriesColor } from './charts.tsx'

export type TruthEvent = {
  event_id?: string; type?: string; role?: string; start_date?: string; end_date?: string | null
  entity?: string | null; params?: Record<string, unknown>
}

/** Kdo nebo co je událostí zasažené: dodavatel, region nebo kategorie (prázdné = celá síť). */
export const eventEntity = (event: TruthEvent) =>
  String(event.entity ?? event.params?.supplier_id ?? event.params?.region_id ?? event.params?.category_id ?? '')

/**
 * Pruh od týdne, do kterého spadá začátek, po týden, do kterého spadá konec.
 * Událost bez konce (end_date = null) trvá do konce dat. Jednotýdenní událost má x1 === x2.
 */
export function eventAreas(events: TruthEvent[], weeks: string[]) {
  if (!weeks.length) return []
  const weekOf = (date: string) => [...weeks].reverse().find((week) => week <= date) ?? weeks[0]
  return events
    .filter((event) => event.start_date && event.start_date <= weeks[weeks.length - 1])
    .sort((a, b) => String(a.start_date).localeCompare(String(b.start_date)))
    .map((event, i) => ({
      key: String(event.event_id ?? i),
      number: i + 1,
      x1: weekOf(String(event.start_date)),
      x2: event.end_date ? weekOf(event.end_date) : weeks[weeks.length - 1],
      label: EVENT_LABEL[String(event.type)] ?? String(event.type),
      // barva patří události (pořadí podle začátku), role je v popisku
      color: seriesColor(i),
      event,
    }))
}
