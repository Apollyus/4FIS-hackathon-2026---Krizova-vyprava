// Úprava jedné události scénáře a společná časová osa všech událostí.
import { Accordion, Button, NumberInput, SegmentedControl, Select, Slider, TextInput } from '@mantine/core'
import { Trash2 } from 'lucide-react'
import { useState } from 'react'
import type { BaselineSummary, Scenario, ScenarioEvent } from '../api/types.ts'
import { longDate } from '../format.ts'
import { EVENT_KINDS, ROLE_LABEL, dayToDate, dateToDay, entityLabel, isValidDate, strengthLabel } from '../events.ts'
import { Tag } from './ui.tsx'

const ALL = '__all__'

export function Timeline({ scenario, baseline }: { scenario: Scenario; baseline?: BaselineSummary }) {
  const { days, start } = scenario.period
  return (
    <div className="stack tight">
      <div className="timeline">
        {scenario.events.map((event) => {
          const left = (event.start_day / days) * 100
          const end = Math.min(days, event.start_day + (event.duration_days ?? days))
          const label = `${EVENT_KINDS[event.type].label}, ${entityLabel(event, baseline)}`
          const range = `${longDate(dayToDate(scenario, event.start_day))} až ${longDate(dayToDate(scenario, end - 1))}`
          return [
            <span key={`${event.event_id}-name`}>{label}</span>,
            <div className="timeline-track" key={`${event.event_id}-track`} role="img" aria-label={`${label}: ${range}`} title={range}>
              <div className={`timeline-bar ${event.role === 'cause' ? '' : event.role}`} style={{ left: `${left}%`, width: `${Math.max(1.5, (end / days) * 100 - left)}%` }} />
            </div>,
          ]
        })}
      </div>
      <div className="row between hint"><span>{longDate(start)}</span><span>modrá = skutečná příčina, šedá = falešná stopa, světlá = kulisa</span><span>{longDate(dayToDate(scenario, days - 1))}</span></div>
    </div>
  )
}

export default function EventEditor({ event, scenario, baseline, onChange, onRemove }: {
  event: ScenarioEvent; scenario: Scenario; baseline?: BaselineSummary
  onChange: (next: ScenarioEvent) => void; onRemove: () => void
}) {
  // rozepsané datum se drží zvlášť, do scénáře jde jen platné (jinak by neplatná hodnota shodila stránku)
  const [dateDraft, setDateDraft] = useState<string | null>(null)
  const kind = EVENT_KINDS[event.type]
  const value = Number(event.params[kind.param] ?? kind.initial)
  const entities = event.type === 'supplier_delay'
    ? baseline?.suppliers.map((x) => ({ value: x.supplier_id, label: `${x.name} (${x.supplier_id})` }))
    : [...(kind.wholeNetwork ? [{ value: ALL, label: 'Celá síť' }] : []),
      ...(baseline?.regions.map((x) => ({ value: x.region_id, label: `${x.name} (${x.region_id})` })) ?? [])]
  const entity = event.params[kind.entity] == null && kind.wholeNetwork ? ALL : String(event.params[kind.entity] ?? '')
  const categories = [{ value: ALL, label: 'Všechny kategorie' },
    ...(baseline?.categories.map((x) => ({ value: x.category_id, label: `${x.name} (${x.category_id})` })) ?? [])]
  const category = event.params.category_id == null ? ALL : String(event.params.category_id)

  const end = event.duration_days ? Math.min(scenario.period.days, event.start_day + event.duration_days) - 1 : scenario.period.days - 1
  const Icon = kind.icon

  return (
    <Accordion.Item value={event.event_id} className="event-item">
      <Accordion.Control icon={<Icon size={16} color="var(--accent-ink)" aria-hidden />}>
        <div className="row between">
          <div>
            <div className="event-title">{kind.label}: {entityLabel(event, baseline)}</div>
            <div className="hint">{strengthLabel(event)}, od {longDate(dayToDate(scenario, event.start_day))} do {event.duration_days ? longDate(dayToDate(scenario, end)) : 'konce období'}</div>
          </div>
          <Tag tone={event.role === 'cause' ? 'accent' : 'neutral'}>{ROLE_LABEL[event.role]}</Tag>
        </div>
      </Accordion.Control>
      <Accordion.Panel>
      <div className="stack">
      <div className="grid-fields wide">
        <Select label="Typ události" allowDeselect={false} value={event.type}
          data={Object.entries(EVENT_KINDS).map(([type, k]) => ({ value: type, label: k.label }))}
          onChange={(type) => type && onChange({ ...event, type: type as ScenarioEvent['type'], params: { ...EVENT_KINDS[type as ScenarioEvent['type']].defaults } })} />
        <Select label={kind.entityName} data={entities ?? []} value={entity} allowDeselect={false} placeholder="Načítám…"
          onChange={(v) => v && onChange({ ...event, params: { ...event.params, [kind.entity]: v === ALL ? null : v } })} />
        {kind.category && (
          <Select label="Kategorie" data={categories} value={category} allowDeselect={false}
            onChange={(v) => v && onChange({ ...event, params: { ...event.params, category_id: v === ALL ? null : v } })} />
        )}
        <TextInput label="Začátek" type="date" value={dateDraft ?? dayToDate(scenario, event.start_day)}
          error={dateDraft !== null && !isValidDate(dateDraft) ? 'Zadejte platné datum' : undefined}
          onChange={(e) => {
            const next = e.currentTarget.value
            setDateDraft(next)
            if (isValidDate(next)) onChange({ ...event, start_day: dateToDay(scenario, next) })
          }}
          onBlur={() => setDateDraft(null)} />
        <NumberInput label="Náběh do plné síly (dny)" min={0} value={event.ramp_days}
          onChange={(v) => onChange({ ...event, ramp_days: Number(v) || 0 })} />
        <NumberInput label="Trvání (dny, 0 = do konce)" min={0} value={event.duration_days ?? 0}
          onChange={(v) => onChange({ ...event, duration_days: Number(v) > 0 ? Number(v) : null })} />
        <div className="stack tight">
          <span className="field-label">Role v příběhu</span>
          <SegmentedControl size="xs" value={event.role} onChange={(role) => onChange({ ...event, role: role as ScenarioEvent['role'] })}
            data={[{ value: 'cause', label: 'Skutečná příčina' }, { value: 'decoy', label: 'Falešná stopa' }, { value: 'background', label: 'Kulisa' }]} />
        </div>
      </div>
      <div className="stack tight">
        <div className="row between"><span className="field-label">{kind.strength}</span><b className="body-text">{strengthLabel(event)}</b></div>
        {kind.hint && <span className="hint">{kind.hint}</span>}
        <Slider aria-label={kind.strength} min={Math.min(kind.min, value)} max={Math.max(kind.max, value)} value={value} label={(v) => `${kind.signed && v > 0 ? '+' : ''}${v} ${kind.unit}`}
          onChange={(v) => onChange({ ...event, params: { ...event.params, [kind.param]: v } })} />
      </div>
      <div className="row end">
        <Button variant="default" size="compact-sm" leftSection={<Trash2 size={13} />} onClick={onRemove}>Odebrat událost</Button>
      </div>
      </div>
      </Accordion.Panel>
    </Accordion.Item>
  )
}
