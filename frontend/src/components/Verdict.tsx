// Verdikt: závěr analýzy z dat nahoře na stránce Průzkum dat (co se stalo, kdy, kde a proč).
import { Accordion } from '@mantine/core'
import { Check, TriangleAlert } from 'lucide-react'
import { useState } from 'react'
import type { Findings, Hypothesis } from '../api/types.ts'
import { longDate, signedPct } from '../format.ts'
import type { useNames } from '../names.ts'
import { Panel, Tag } from './ui.tsx'

type Names = ReturnType<typeof useNames>

// hlavní stopa každého typu příčiny (vyprodané zboží u dodavatele může být jen přelitá poptávka od jiného)
const PRIMARY_TRACE: Record<string, string> = { supplier_delay: 'delivery_delay', competitor_price_war: 'competitor_price_index' }
// hlavní lokální příznak (cenová válka odvádí zákazníky ke konkurenci); jinak by vyhrál první zlom místa z jiné příčiny
const PRIMARY_LOCAL: Record<string, string> = { competitor_price_war: 'visitors' }
const METRIC_LABEL: Record<string, string> = { revenue: 'tržby', visitors: 'návštěvnost', conversion: 'konverze', avg_basket: 'průměrný košík' }

/** Kdy se v datech objevila první stopa dané příčiny. */
export function detectedDate(finding: Findings, hypothesis?: Hypothesis) {
  if (hypothesis?.date) return hypothesis.date      // svět z jiného oboru: hypotéza nese datum svého zlomu
  const primary = hypothesis && PRIMARY_TRACE[hypothesis.cause]
  return finding.mechanisms.find((m) => m.group === hypothesis?.entity && m.metric === primary)?.date
    ?? finding.mechanisms.find((m) => m.group === hypothesis?.entity)?.date
    ?? finding.localized.find((m) => m.group === hypothesis?.entity)?.date
    ?? finding.symptom?.date ?? finding.localized[0]?.date
}

function Score({ value, strong }: { value: number; strong: boolean }) {
  const percent = Math.round(value * 100)
  return (
    <span className="row" title="Jak dobře data odpovídají této příčině (není to pravděpodobnost)">
      <span className={`meter ${strong ? '' : 'muted'}`} aria-hidden><span style={{ width: `${percent}%` }} /></span>
      <span className="hint">shoda s daty {percent} %</span>
    </span>
  )
}

function Evidence({ hypothesis, names }: { hypothesis: Hypothesis; names: Names }) {
  return (
    <ul className="evidence">
      {hypothesis.support.map((text) => (
        <li className="pro" key={text}><Check size={15} aria-label="Svědčí pro" />{names.sentence(text)}</li>
      ))}
      {hypothesis.against.map((text) => (
        <li className="con" key={text}><TriangleAlert size={15} aria-label="Svědčí proti" />{names.sentence(text)}</li>
      ))}
    </ul>
  )
}

const hypothesisTitle = (h: Hypothesis, names: Names) => `${names.labels.causeLabel(h.cause)}${h.entity ? `: ${names.name(h.entity)}` : ''}`

/** Hlavní závěr, případné souběžné příčiny a zbytek prověřených hypotéz. */
function split(finding: Findings) {
  const top = finding.hypotheses[0]
  const nothing = !top || top.cause === 'none'
  // další příčina se stejně silnou shodou (kombinace událostí) patří do verdiktu, ne mezi slabší;
  // i stejného typu – dva zpožďující dodavatelé nebo cenové války ve dvou regionech jsou dvě příčiny
  const also = nothing ? [] : finding.hypotheses.slice(1).filter((h) => h.cause !== 'none' && h.score >= 0.8 && h.entity !== top.entity)
  return { top, nothing, also, others: finding.hypotheses.slice(1).filter((h) => !also.includes(h)) }
}

export function OtherHypotheses({ finding, names }: { finding: Findings; names: Names }) {
  const { others } = split(finding)
  if (!others.length) return null
  return (
    <Panel title="Další prověřené možnosti" subtitle="Co analýza také zkoumala a proč jim věří méně. Rozbalením zobrazíte důkazy pro a proti.">
      <Accordion variant="default" chevronPosition="left">
        {others.map((h) => (
          <Accordion.Item key={`${h.cause}-${h.entity}`} value={`${h.cause}-${h.entity}`}>
            <Accordion.Control>
              <div className="row between"><span className="body-text">{hypothesisTitle(h, names)}</span><Score value={h.score} strong={false} /></div>
            </Accordion.Control>
            <Accordion.Panel><Evidence hypothesis={h} names={names} /></Accordion.Panel>
          </Accordion.Item>
        ))}
      </Accordion>
    </Panel>
  )
}

export default function Verdict({ finding, names }: { finding: Findings; names: Names }) {
  const { top: strongest, nothing, also } = split(finding)
  // všechny silné příčiny jdou přepínat; vybraná vyplní celý verdikt
  const causes = nothing ? [] : [strongest, ...also]
  const [picked, setPicked] = useState(0)
  const top = causes[Math.min(picked, causes.length - 1)] ?? strongest
  const symptom = finding.symptom
  const local = finding.localized.find((m) => m.group === top?.entity && m.metric === PRIMARY_LOCAL[top.cause])
    ?? finding.localized.find((m) => m.group === top?.entity)
  const since = nothing ? symptom?.date : detectedDate(finding, top)
  // jedno místo může mít zlom ve víc metrikách – ukážeme jen ten nejsilnější
  const unique = finding.localized.filter((m, i) => finding.localized.findIndex((x) => x.group === m.group) === i)
  const places = unique.slice(0, 6)
  const title = (h: Hypothesis) => hypothesisTitle(h, names)

  return (
      <section className="panel verdict" aria-labelledby="verdict-title">
        <div>
          <p className="verdict-lead">Závěr z dat. Skrytou pravdu analýza nevidí.</p>
          {causes.length > 1 && (
            <div className="row" role="group" aria-label="Nalezené příčiny" style={{ margin: '6px 0 12px' }}>
              <span className="hint">Nalezené příčiny ({causes.length}):</span>
              {causes.map((h, i) => (
                <button type="button" className="pill" key={`${h.cause}-${h.entity}`} aria-pressed={h === top} onClick={() => setPicked(i)}>
                  {names.labels.causeLabel(h.cause)}: {h.entity ? names.name(h.entity) : ''}
                </button>
              ))}
            </div>
          )}
          <h2 id="verdict-title">
            {nothing ? 'V datech není trvalý zlom, který by ukazoval na konkrétní příčinu' : title(top)}
          </h2>
          {!nothing && top.entity && <div className="row" style={{ marginTop: 8 }}><Tag tone="accent">{top.entity}</Tag><Score value={top.score} strong /></div>}
        </div>
        <dl className="facts" style={{ margin: 0 }}>
          <div className="fact">
            <dt>{nothing ? (names.labels.world ? `Zlom v hlavní metrice (${names.labels.metric.toLowerCase()})` : 'Zlom v celkových tržbách') : 'První stopa v datech'}</dt>
            <dd>{since ? longDate(since) : 'nenalezen'}</dd>
          </div>
          <div className="fact">
            <dt>{names.labels.world ? `${names.labels.metric} celkem` : 'Celkové tržby'}</dt>
            <dd>{symptom ? signedPct(symptom.magnitude_pct) : 'bez trvalého zlomu'}
              {symptom && <small>zlom {longDate(symptom.date)}</small>}</dd>
          </div>
          {local && (
            <div className="fact">
              <dt>Zasažené místo ({local.group})</dt>
              <dd>{signedPct(local.magnitude_pct)}<small>{names.labels.world ? names.labels.metricLabel(local.metric) : METRIC_LABEL[local.metric] ?? local.metric} · {names.name(local.group)}, od {longDate(local.date)}</small></dd>
            </div>
          )}
        </dl>
        {places.length > 0 && (
          <div className="row">
            <span className="hint">Kde se data zlomila:</span>
            {places.map((m) => <Tag key={`${m.metric}-${m.group}`}>{names.name(m.group)} {signedPct(m.magnitude_pct)}</Tag>)}
            {unique.length > places.length && <span className="hint">a dalších {unique.length - places.length}</span>}
          </div>
        )}
        {top && <Evidence hypothesis={top} names={names} />}
      </section>
  )
}
