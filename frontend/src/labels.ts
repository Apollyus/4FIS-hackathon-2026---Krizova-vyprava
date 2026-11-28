// Jediný zdroj českých popisků, které se zobrazují na víc stránkách. Změna tady se propíše všude.
// (Bez importů: používá ho format.ts, events.ts, names.ts i stránky.)

/** Typ události / příčiny (scénář, vyšetřování, agent, pravda, Lab). */
export const EVENT_LABEL: Record<string, string> = {
  supplier_delay: 'Zpoždění dodavatele',
  competitor_price_war: 'Cenová válka konkurence',
  marketing_campaign: 'Reklamní kampaň',
  demand_shift: 'Posun poptávky',
  price_change: 'Změna naší ceny',
  none: 'Nic mimořádného',
  other: 'Jiná příčina',
}

/** Obtížnost (šum v datech). */
export const DIFFICULTY_LABEL: Record<string, string> = { easy: 'Lehká', medium: 'Střední', hard: 'Těžká' }
export const DIFFICULTY_OPTIONS = Object.entries(DIFFICULTY_LABEL).map(([value, label]) => ({ value, label }))

/** Vzorové scénáře a vlastní příběh (výběr běhu, Scénář, Lab, Agent). */
export const SCENARIO_LABEL: Record<string, string> = {
  supplier_delay: 'Zpoždění dodavatele', price_war: 'Cenová válka', combo: 'Kombinace událostí',
  no_event: 'Nic se nestalo', pribeh: 'Vlastní příběh',
}
