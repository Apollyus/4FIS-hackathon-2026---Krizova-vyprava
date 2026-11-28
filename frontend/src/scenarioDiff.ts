// Čím se scénář B liší od A, česky a krátce („zpoždění Drogerie a nápoje Vltava 6 → 2 dní“). Pro popisky v Labu.
import type { Scenario, ScenarioEvent } from './api/types.ts'
import { dayToDate, EVENT_KINDS } from './events.ts'
import { longDate } from './format.ts'
import { DIFFICULTY_LABEL } from './labels.ts'

/** Porovnání bez ohledu na pořadí klíčů a na prázdná pole (starší běhy nemají pole, která novější mají jako null). */
function canon(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(canon)
  if (value && typeof value === 'object') {
    return Object.fromEntries(Object.entries(value as Record<string, unknown>)
      .filter(([, v]) => v !== null && v !== undefined).sort(([a], [b]) => a.localeCompare(b)).map(([k, v]) => [k, canon(v)]))
  }
  return value
}
export const sameJson = (a: unknown, b: unknown) => JSON.stringify(canon(a)) === JSON.stringify(canon(b))

const ROLE: Record<string, string> = { cause: 'skutečná příčina', decoy: 'falešná stopa' }

const entityOf = (e: ScenarioEvent) => e.params[EVENT_KINDS[e.type].entity]
const strengthOf = (e: ScenarioEvent) => e.params[EVENT_KINDS[e.type].param]

function eventLabel(e: ScenarioEvent, name: (id: string) => string) {
  const entity = entityOf(e)
  return `${EVENT_KINDS[e.type].label} (${entity == null ? 'celá síť' : name(String(entity))})`
}

function eventSummary(e: ScenarioEvent, sc: Scenario, name: (id: string) => string) {
  const kind = EVENT_KINDS[e.type]
  return `${eventLabel(e, name)}, ${strengthOf(e)} ${kind.unit}, od ${longDate(dayToDate(sc, e.start_day))}`
}

const duration = (d: number | null) => (d == null ? 'do konce' : `${d} dní`)

/** Seznam rozdílů B proti A. Prázdný seznam = stejné parametry. */
export function scenarioDiff(a: Scenario, b: Scenario, nameA: (id: string) => string, nameB: (id: string) => string = nameA): string[] {
  // entity každého běhu podle jeho vlastních dat: SUP01 může být v jiné firmě jiný dodavatel
  const out: string[] = []
  if (!sameJson(a.company, b.company)) out.push('jiná firma')
  if (!sameJson(a.period, b.period)) out.push('jiné období')
  if (a.seed !== b.seed) out.push(`náhoda (seed) ${a.seed} → ${b.seed}`)
  if (a.difficulty !== b.difficulty) out.push(`obtížnost ${DIFFICULTY_LABEL[a.difficulty].toLowerCase()} → ${DIFFICULTY_LABEL[b.difficulty].toLowerCase()}`)

  const inA = new Map(a.events.map((e) => [e.event_id, e]))
  const inB = new Map(b.events.map((e) => [e.event_id, e]))
  for (const ea of a.events) {
    const eb = inB.get(ea.event_id)
    if (!eb || eb.type !== ea.type) { out.push(`bez: ${eventLabel(ea, nameA)}`); continue }
    const kind = EVENT_KINDS[ea.type]
    const changes: string[] = []
    const n = (e: ScenarioEvent, name: (id: string) => string) => (entityOf(e) == null ? 'celá síť' : name(String(entityOf(e))))
    if (n(ea, nameA) !== n(eb, nameB)) changes.push(`${kind.entityName.toLowerCase()} ${n(ea, nameA)} → ${n(eb, nameB)}`)
    if (strengthOf(ea) !== strengthOf(eb)) changes.push(`${strengthOf(ea)} → ${strengthOf(eb)} ${kind.unit}`)
    if (ea.start_day !== eb.start_day) changes.push(`začátek ${longDate(dayToDate(a, ea.start_day))} → ${longDate(dayToDate(b, eb.start_day))}`)
    if (ea.ramp_days !== eb.ramp_days) changes.push(`náběh ${ea.ramp_days} → ${eb.ramp_days} dní`)
    if (ea.duration_days !== eb.duration_days) changes.push(`délka ${duration(ea.duration_days)} → ${duration(eb.duration_days)}`)
    if (ea.role !== eb.role) changes.push(`${ROLE[ea.role]} → ${ROLE[eb.role]}`)
    if (changes.length) out.push(`${eventLabel(ea, nameA)}: ${changes.join(', ')}`)
  }
  for (const eb of b.events) {
    const ea = inA.get(eb.event_id)
    if (!ea || ea.type !== eb.type) out.push(`navíc: ${eventSummary(eb, b, nameB)}`)
  }
  return out
}
