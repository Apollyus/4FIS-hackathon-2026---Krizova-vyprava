// Lidské názvy místo ID. Názvy se berou z číselníků v datasetu (pozorovatelná data, ne skrytá pravda).
import { useQuery } from '@tanstack/react-query'
import { useCallback, useMemo } from 'react'
import { api } from './api/client.ts'
import type { RunMeta } from './api/types.ts'
import { longDate } from './format.ts'
import { SCENARIO_LABEL } from './labels.ts'
import { worldApi, worldRunId } from './api/world.ts'
import { useAnalysisLabels } from './analysisLabels.ts'

const SOURCES = [['suppliers', 'supplier_id'], ['regions', 'region_id'], ['categories', 'category_id'], ['stores', 'store_id'], ['marketing_campaigns', 'campaign_id']] as const

/** Názvy entit jednoho běhu z jeho vlastních číselníků (ID -> název). Stejné ID může mít v jiném běhu
 *  (jiná firma) jiný název, proto se názvy berou vždy z běhu, ke kterému ID patří. */
export async function fetchNames(runId: string): Promise<Record<string, string>> {
  const world = worldRunId(runId)
  if (world) return worldApi.names(world)            // svět z jiného oboru: názvy z jeho kmenových tabulek
  const map: Record<string, string> = {}
  await Promise.all(SOURCES.map(async ([table, key]) => {
    for (const row of await api.tableRows(runId, table, 200, 0)) {
      if (row[key] && row.name) map[String(row[key])] = String(row.name)
    }
  }))
  return map
}

/** "SUP03" -> "Mlékárny Sever", "REG2|CAT05" -> "Brno, Nápoje"; bez názvu vrátí ID. */
export const nameFrom = (map?: Record<string, string>) => (id: string) => id.split('|').map((part) => map?.[part] ?? part).join(', ')

export const namesQuery = (runId: string) => ({ queryKey: ['names', runId], queryFn: () => fetchNames(runId), enabled: !!runId })

export function useNames(runId: string) {
  const query = useQuery(namesQuery(runId))
  const map = query.data
  const labels = useAnalysisLabels(runId)
  const name = useCallback((id: string) => nameFrom(map)(id), [map])
  /** Věta z analytiky: ISO datumy česky a za každé ID doplní název. */
  const sentence = useCallback((text: string) => text
    .replace(/\+999 % oproti normálu/g, 'mnohonásobně nad běžným stavem')
    .replace(/\d{4}-\d{2}-\d{2}/g, (date) => longDate(date))
    .replace(/\b(?:SUP\d{2}|REG\d|CAT\d{2}|ST\d{2})\b/g, (id) => (map?.[id] ? `${id} (${map[id]})` : id)), [map])
  /** labels = co je metrika, skupiny a stopy (síť prodejen pevně, svět z jiného oboru podle modelu) */
  return useMemo(() => ({ name, sentence, labels }), [name, sentence, labels])
}

export { SCENARIO_LABEL }   // jeden zdroj: labels.ts

export const scenarioLabel = (id: string) => SCENARIO_LABEL[id] ?? id.replace(/_/g, ' ')

export function runTime(meta: RunMeta) {
  const date = new Date(meta.created)
  return Number.isNaN(date.getTime()) ? '' : date.toLocaleString('cs-CZ', { day: 'numeric', month: 'numeric', hour: '2-digit', minute: '2-digit' })
}

/** Název běhu všude stejně (výběr běhu, Lab, Agent): „Ukázka: …“ pro demo, jinak scénář a čas.
 *  withCode přidá kód běhu (kde je potřeba rozlišit varianty), zastaralé běhy dostanou příponu. */
export function runLabel(meta: RunMeta, opts: { demoRunId?: string; withCode?: boolean } = {}) {
  const base = meta.run_id === opts.demoRunId ? `Ukázka: ${scenarioLabel(meta.scenario_id)}` : `${scenarioLabel(meta.scenario_id)}, ${runTime(meta)}`
  return base + (opts.withCode ? `, kód ${meta.run_id.split('-').pop()}` : '') + (meta.outdated ? ` · zastaralý (v${meta.data_version})` : '')
}
