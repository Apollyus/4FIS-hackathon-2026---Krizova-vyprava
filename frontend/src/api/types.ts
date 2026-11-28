// TypeScript zrcadlo kontraktu (docs/CONTRACT.md §7). Měnit jen spolu s backendem (story2data/api/main.py).

export type EventType = 'supplier_delay' | 'competitor_price_war' | 'marketing_campaign' | 'demand_shift' | 'price_change'
export type EventRole = 'cause' | 'decoy' | 'background'

export interface ScenarioEvent {
  event_id: string
  type: EventType
  role: EventRole
  start_day: number
  ramp_days: number
  duration_days: number | null
  params: Record<string, string | number | null>
}

export interface Scenario {
  scenario_id: string
  seed: number
  period: { start: string; days: number }
  scale: 'demo' | 'full'
  difficulty: 'easy' | 'medium' | 'hard'
  company: {
    name: string
    n_regions: number
    n_stores: number
    n_suppliers: number
    n_categories: number
    n_products: number
    n_customers: number
    // kontext z příběhu (null/chybí = výchozí číselníky baseline)
    regions?: { name: string; store_cities: string[] }[] | null
    categories?: string[] | null
    suppliers?: { name: string; categories: string[] }[] | null
  }
  events: ScenarioEvent[]
  /** záměrné chyby v exportovaných datech; null/chybí = čistá data */
  data_issues?: { duplicate_customers_pct: number; missing_values_pct: number; typos_pct: number } | null
  interpretation: {
    status: 'supported' | 'partial' | 'unsupported'
    source_text: string
    notes: string[]
    unsupported_parts: string[]
  }
}

export interface BaselineSummary {
  regions: { region_id: string; name: string }[]
  categories: { category_id: string; name: string; price_sensitivity: string }[]
  suppliers: { supplier_id: string; name: string; category_ids: string[] }[]
  stores: { store_id: string; name: string; region_id: string }[]
}

export interface CheckResult { name: string; passed: boolean; detail: string }

export interface SpeechStatus {
  available: boolean
  reason: string | null          // jak diktování zapnout, když dostupné není
  model: string
  device: 'cpu' | 'cuda' | null  // známé až po prvním přepisu
}
export interface Transcript { text: string; seconds: number; took: number; device: string; model: string }

export interface GraphNode {
  id: string
  type: 'region' | 'store' | 'category' | 'supplier' | 'product'
  name: string
  category: string | null       // jen u kategorie a produktu (určuje barvu)
  revenue: number
}
export interface GraphLink {
  source: string
  target: string
  type: 'store_region' | 'product_category' | 'product_supplier' | 'store_category' | 'region_category'
  revenue: number
}
export interface DataGraph {
  nodes: GraphNode[]; links: GraphLink[]
  // jen svět z jiného oboru: co znamenají typy uzlů (region = pobočky, product = knihy…), jejich tabulky a metrika
  labels?: Partial<Record<GraphNode['type'], string>>; tables?: Partial<Record<GraphNode['type'], string>>; metric?: string; money?: boolean
}

export interface CleanupResult { deleted: number; failed: string[]; freed_bytes: number }

export interface RunResult {
  run_id: string
  checks: CheckResult[]
  timings: Record<string, number>
}

export interface BlindRun extends RunMeta {
  has_answer: boolean            // agent už odpověděl (agent_answer.json existuje)
}

export interface StoryResult {
  scenario: Scenario
  run: RunResult
}

export interface RunMeta {
  run_id: string
  scenario_id: string
  created: string
  seed: number
  scale: string
  timings: Record<string, number>
  row_counts: Record<string, number>
  n_checks?: number
  n_checks_passed?: number
  // verze generátoru dat: outdated = běh vznikl starší verzí (data zůstala, nový generátor by dal jiná)
  data_version?: number
  current_data_version?: number
  outdated?: boolean
}

export interface SchemaTable {
  layer: 'dim' | 'master' | 'event' | 'derived'
  priority: 'MUST' | 'SHOULD'
  pk: string[]
  columns: Record<string, string>
  fks: Record<string, string> // sloupec -> "tabulka.sloupec"
}

export interface TableInfo { name: string; layer: SchemaTable['layer']; rows: number }

export type Row = Record<string, string | number | null>

export type GroupBy = 'total' | 'region' | 'store' | 'category' | 'region_category'

export interface DecompRow {
  period: string
  group: string
  revenue: number
  visitors: number
  transactions: number
  conversion: number
  avg_basket: number
}

export interface Changepoint {
  metric: string
  group: string
  date: string
  direction: 'down' | 'up'
  magnitude_pct: number
  score: number
}

export interface Hypothesis {
  cause: string
  entity: string | null
  support: string[]
  against: string[]
  score: number
  date?: string                 // jen svět z jiného oboru: kdy začal zlom, ze kterého hypotéza vychází
}

export interface Findings {
  symptom: Changepoint | null
  localized: Changepoint[]
  mechanisms: Changepoint[]
  hypotheses: Hypothesis[]
  series: Record<string, { date: string; value: number }[]> // doplňkové řady pro grafy mechanismu, klíč = "metric|group"
}

export interface GroundTruth {
  events: Record<string, unknown>[]
  propagation: Record<string, unknown>[]
  counterfactual: Record<string, unknown>
}

export interface CounterfactualRow {
  date: string
  group: string
  revenue_actual: number
  revenue_cf: number
  gap_abs: number
  gap_pct: number
}

export interface CompareResult {
  metrics: { name: string; a: number; b: number; diff: number; diff_pct: number }[]
  revenue: { period: string; a: number; b: number }[]
}

export interface AgentStatus {
  state: 'idle' | 'running' | 'done' | 'error'
  model?: string
  started?: string
  turns?: number
  seconds?: number
  error?: string | null
  input_tokens?: number
  output_tokens?: number
  cache_read_tokens?: number
  cache_write_tokens?: number
  cost_usd?: number              // odhad podle ceníku, jen u výchozího modelu
}

export interface AgentRun {
  status?: AgentStatus
  log: { ts: string; tool: string; args: Record<string, unknown>; result_preview: string }[]
  answer: Record<string, unknown> | null
  score: { total: number; breakdown: Record<string, number>; notes: string[] } | null
}

// ---------- grafy na míru (GET /views, GET /runs/{id}/views/{role}, POST /runs/{id}/chart) ----------
export interface RoleInfo {
  role: string
  label: string
  charts: { id: string; title: string }[]
}

export interface ChartResult {
  id: string
  title: string
  description: string
  chart_type: 'line' | 'bar' | 'area'
  sql: string
  x: string                      // sloupec na ose X
  y: string[]                    // 1–3 číselné sloupce
  series: string | null          // sloupec pro rozdělení do čar (dlouhý formát)
  y_label: string
  rows: Row[]
  error: string | null           // SQL grafu selhalo (graf se nevykreslí, ukáže se hláška)
}

// ---------- Lab: křivka dopadu (POST /runs/{id}/sweep) ----------
export interface SweepPoint {
  value: number
  impact_pct: { p10: number; p50: number; p90: number }   // změna tržeb proti světu bez této události, %
  metrics: { revenue: number; visitors: number; conversion: number; avg_basket: number; stockout_days: number; complaints: number }
}
export interface SweepResult {
  event_id: string
  field: string
  original: number | null
  seeds: number
  points: SweepPoint[]
}

// ---------- ukázkový případ (GET/POST /demo) ----------
export interface DemoInfo {
  run_id: string
  ready: boolean               // už je vygenerovaný (jinak ho POST /demo jednou vytvoří)
}
