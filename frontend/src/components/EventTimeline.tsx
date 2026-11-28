// Časová osa událostí pod grafem tržeb: každá událost má svůj řádek a barvu, zarovnané s osou X grafu.
import { ROLE_LABEL } from '../events.ts'
import { longDate } from '../format.ts'
import type { useNames } from '../names.ts'
import { eventAreas, eventEntity } from './eventAreas.ts'

type Area = ReturnType<typeof eventAreas>[number]

/** plotLeft/plotRight = šířka osy Y a pravý okraj grafu v px, aby pruhy seděly přesně pod týdny. */
export default function EventTimeline({ areas, weeks, names, active, onActive, plotLeft, plotRight }: {
  areas: Area[]; weeks: string[]; names: ReturnType<typeof useNames>
  active: string | null; onActive: (key: string | null) => void; plotLeft: number; plotRight: number
}) {
  if (!areas.length || weeks.length < 2) return null
  // osa X v LineChart je bodová: týden i leží na i / (n - 1) šířky grafu
  const at = (week: string) => (weeks.indexOf(week) / (weeks.length - 1)) * 100

  return (
    <div className="event-timeline" style={{ paddingLeft: plotLeft, paddingRight: plotRight }} onMouseLeave={() => onActive(null)}>
      {areas.map((area) => {
        const left = at(area.x1), width = at(area.x2) - left
        const entity = eventEntity(area.event)
        const role = ROLE_LABEL[area.event.role as keyof typeof ROLE_LABEL] ?? area.event.role
        const dates = `${longDate(String(area.event.start_date))}${area.event.end_date ? ` až ${longDate(area.event.end_date)}` : ', trvá do konce'}`
        // popisek: za pruhem, když je vpravo místo; jinak před ním; dlouhý pruh přes celou osu ho nese uvnitř
        const place = left + width < 72 ? { left: `calc(${left + width}% + 10px)` }
          : left > 28 ? { right: `calc(${100 - left}% + 8px)`, textAlign: 'right' as const }
          : { left: `calc(${left}% + 26px)`, maxWidth: `calc(${width}% - 32px)`, color: 'var(--bg-card)', overflow: 'hidden', textOverflow: 'ellipsis' }
        return (
          <div key={area.key} className="event-lane" data-dim={active !== null && active !== area.key}
            onMouseEnter={() => onActive(area.key)} title={`${area.label}${entity ? `: ${names.name(entity)}` : ''}\n${dates}\n${role}`}>
            <div className="event-bar" style={{ left: `${left}%`, width: `max(${width}%, 6px)`, background: area.color }}>
              <b>{area.number}</b>
            </div>
            <span className="event-label" style={place}>
              {area.label}{entity ? `: ${names.name(entity)}` : ''}{area.event.role !== 'cause' && <span className={'color' in place ? undefined : 'hint'}> · {role}</span>}
            </span>
          </div>
        )
      })}
    </div>
  )
}
