// Popisky analýzy podle běhu: u sítě prodejen pevné (tržby, regiony, kategorie…), u světa z jiného oboru
// (?run=world:<id>) z jeho datového modelu (GET /api/world/runs/<id>/labels). Komponenty Průzkumu dat a Mapy
// tak zobrazí oba druhy běhů stejně. Dostávají je přes useNames(runId).labels.
import { useQuery } from '@tanstack/react-query'
import { useMemo } from 'react'
import { worldApi, worldRunId } from './api/world.ts'
import { causeLabel, integer, money, thousands } from './format.ts'

export type AnalysisLabels = {
  world: boolean
  /** hlavní metrika s velkým písmenem („Tržby“, „Výpůjčky“) */
  metric: string
  money: boolean
  format: (v: number) => string
  axis: (v: number) => string
  /** členění rozkladu (bez „Celkem“) */
  groups: { value: string; label: string }[]
  metricLabel: (key: string) => string
  causeLabel: (cause: string) => string
  /** stopy v datech u světa (u sítě prodejen má Traces vlastní pevný seznam) */
  traces: { key: string; title: string }[]
  countLabel: string
}

const RETAIL_METRIC: Record<string, string> = { revenue: 'tržby', visitors: 'návštěvnost', conversion: 'konverze', avg_basket: 'průměrný košík' }

export const RETAIL_LABELS: AnalysisLabels = {
  world: false, metric: 'Tržby', money: true, format: money, axis: thousands,
  groups: [{ value: 'region', label: 'Regiony' }, { value: 'category', label: 'Kategorie' }, { value: 'store', label: 'Prodejny' }],
  metricLabel: (key) => RETAIL_METRIC[key] ?? key, causeLabel, traces: [], countLabel: 'Návštěvnost',
}

const compactAxis = (v: number) => (Math.abs(v) >= 10000 ? thousands(v) : integer(v))

export function useAnalysisLabels(runId: string): AnalysisLabels {
  const world = worldRunId(runId)
  const query = useQuery({ queryKey: ['world-labels', world], queryFn: () => worldApi.labels(world!), enabled: !!world, staleTime: Infinity })
  return useMemo(() => {
    if (!world) return RETAIL_LABELS
    const d = query.data
    return {
      world: true, metric: d?.metric ?? 'Hodnota', money: !!d?.money,
      format: d?.money ? money : integer, axis: d?.money ? thousands : compactAxis,
      groups: d?.groups ?? [],
      metricLabel: (key) => d?.metric_labels[key] ?? key,
      causeLabel: (cause) => d?.causes[cause] ?? cause,
      traces: d?.traces ?? [], countLabel: d?.count_label ?? 'Počet záznamů',
    }
  }, [world, query.data])
}
