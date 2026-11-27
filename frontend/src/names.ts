// Lidské názvy místo ID. Názvy se berou z číselníků v datasetu (pozorovatelná data, ne skrytá pravda).
import { useQuery } from '@tanstack/react-query'
import { useCallback, useMemo } from 'react'
import { api } from './api/client.ts'
import type { RunMeta } from './api/types.ts'
import { longDate } from './format.ts'

const SOURCES = [['suppliers', 'supplier_id'], ['regions', 'region_id'], ['categories', 'category_id'], ['stores', 'store_id'], ['marketing_campaigns', 'campaign_id']] as const

export function useNames(runId: string) {
  const query = useQuery({
    queryKey: ['names', runId],
    enabled: !!runId,
    queryFn: async () => {
      const map: Record<string, string> = {}
      await Promise.all(SOURCES.map(async ([table, key]) => {
        for (const row of await api.tableRows(runId, table, 200, 0)) {
          if (row[key] && row.name) map[String(row[key])] = String(row.name)
        }
      }))
      return map
    },
  })
  const map = query.data
  /** "SUP03" -> "Mlékárny Sever", "REG2|CAT05" -> "Brno, Nápoje"; bez názvu vrátí ID. */
  const name = useCallback((id: string) => id.split('|').map((part) => map?.[part] ?? part).join(', '), [map])
  /** Věta z analytiky: ISO datumy česky a za každé ID doplní název. */
  const sentence = useCallback((text: string) => text
    .replace(/\+999 % oproti normálu/g, 'mnohonásobně nad běžným stavem')
    .replace(/\d{4}-\d{2}-\d{2}/g, (date) => longDate(date))
    .replace(/\b(?:SUP\d{2}|REG\d|CAT\d{2}|ST\d{2})\b/g, (id) => (map?.[id] ? `${id} (${map[id]})` : id)), [map])
  return useMemo(() => ({ name, sentence }), [name, sentence])
}

export const SCENARIO_LABEL: Record<string, string> = {
  supplier_delay: 'Zpoždění dodavatele', price_war: 'Cenová válka', combo: 'Kombinace událostí', no_event: 'Bez události', pribeh: 'Vlastní příběh',
}

export const scenarioLabel = (id: string) => SCENARIO_LABEL[id] ?? id.replace(/_/g, ' ')

export function runTime(meta: RunMeta) {
  const date = new Date(meta.created)
  return Number.isNaN(date.getTime()) ? '' : date.toLocaleString('cs-CZ', { day: 'numeric', month: 'numeric', hour: '2-digit', minute: '2-digit' })
}
