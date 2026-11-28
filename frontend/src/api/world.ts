// Obecný svět z libovolného oboru (backend story2data/world, REST /api/world). Typy zrcadlí world/spec.py.

export type ColumnKind = 'ref' | 'category' | 'number' | 'integer' | 'bool' | 'date' | 'text' | 'copy' | 'time' | 'end_time' | 'formula'

export interface WorldColumn {
  name: string; kind: ColumnKind; label?: string | null
  ref_table?: string | null; choices?: { value: string; weight: number }[] | null
  mean?: number | null; sd?: number | null; min?: number | null; max?: number | null
  p_true?: number | null; text?: string | null; source?: string | null; formula?: string | null
  cycle_values?: string[] | null; after?: string | null; null_pct?: number | null
}

export interface WorldTable {
  name: string; label?: string | null; kind: 'entity' | 'fact'; id_column: string; id_prefix: string
  columns: WorldColumn[]; rows?: number | null; active_from?: string | null; active_to?: string | null
  daily_rows?: number | null; per_table?: string | null; per_row_daily_rate?: number | null
  weekday_profile?: number[] | null; month_profile?: number[] | null; hour_profile?: number[] | null
  parent_table?: string | null; per_parent_mean?: number | null
}

export interface WorldCondition { column: string; op: 'eq' | 'ne' | 'in' | 'lt' | 'lte' | 'gt' | 'gte' | 'between'; value?: string | null; values?: string[] | null }

export interface WorldEffect {
  id: string; label: string; role: 'cause' | 'background' | 'decoy'; table: string; kind: 'rate' | 'value' | 'share'
  start?: string | null; end?: string | null; ramp_days: number; where: WorldCondition[]
  factor?: number | null; column?: string | null; share_value?: string | null; share?: number | null
}

export interface WorldSpec {
  world_id: string; name: string; domain: string; description: string; seed: number; start: string; days: number
  tables: WorldTable[]; effects: WorldEffect[]
  data_issues: { table: string; column?: string | null; kind: 'missing' | 'typo' | 'duplicate'; pct: number }[]
  notes: string[]; unsupported_parts: string[]; source_text: string
}

export interface WorldCheck { name: string; passed: boolean; detail: string }
export interface WorldMeta {
  run_id: string; world_id: string; name: string; domain: string; created: string; seed: number
  start: string; days: number; rows: Record<string, number>; n_checks: number; n_checks_passed: number
  timings: Record<string, number>
}
export interface WorldRun { meta: WorldMeta; spec: WorldSpec; checks: WorldCheck[] }
export interface WorldTableInfo {
  name: string; label?: string | null; kind: 'entity' | 'fact'; layer: 'master' | 'event'; rows: number; parent?: string | null
  columns: { name: string; label?: string | null }[]; refs: { column: string; table: string }[]
}
export interface WorldTruth {
  effects: WorldEffect[]; causes: string[]
  counterfactual: Record<string, { rows_actual: number; rows_cf: number; rows_gap_pct: number; sums: Record<string, { actual: number; cf: number; gap_pct: number }> }>
  data_issues: { table: string; column?: string; kind: string; count: number }[]
  weekly: { table: string; week: string; rows_actual: number; rows_cf: number; metric?: string; sum_actual?: number; sum_cf?: number }[]
}
export type Row = Record<string, string | number | null>

/** Běh obecného světa ve výběru případu (URL ?run=world:<id>), aby se nepletl s běhy sítě prodejen. */
export const WORLD_PREFIX = 'world:'
export const worldRunId = (runId: string) => (runId.startsWith(WORLD_PREFIX) ? runId.slice(WORLD_PREFIX.length) : null)


async function http<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api/world${path}`, { ...init, headers: { 'Content-Type': 'application/json', ...init?.headers } })
  if (!res.ok) {
    let message = `${res.status} ${res.statusText}`
    try {
      const body = await res.json() as { detail?: unknown }
      if (typeof body.detail === 'string') message = body.detail
      else if (Array.isArray(body.detail)) message = body.detail.map((d: { loc?: unknown[]; msg?: string }) => `${(d.loc ?? []).slice(1).join('.')}: ${d.msg}`).join('; ')
    } catch { /* odpověď není JSON */ }
    throw new Error(message)
  }
  return res.json() as Promise<T>
}
const post = <T,>(path: string, body: unknown) => http<T>(path, { method: 'POST', body: JSON.stringify(body) })
const enc = encodeURIComponent

export const worldApi = {
  examples: () => http<WorldSpec[]>('/examples'),
  classify: (text: string) => post<{ retail: boolean; domain: string; source: string }>('/classify', { text }),
  interpret: (text: string) => post<WorldSpec>('/interpret', { text }),
  edit: (instruction: string, spec: WorldSpec) => post<WorldSpec>('/edit', { instruction, spec }),
  validate: (spec: WorldSpec) => post<{ problems: string[]; expected_rows: Record<string, number> }>('/validate', { spec }),
  createRun: (spec: WorldSpec, force = false) => post<WorldRun>('/runs', { spec, force }),
  runs: () => http<WorldMeta[]>('/runs'),
  run: (id: string) => http<WorldRun>(`/runs/${enc(id)}`),
  tables: (id: string) => http<WorldTableInfo[]>(`/runs/${enc(id)}/tables`),
  rows: (id: string, table: string, limit: number, offset: number) => http<Row[]>(`/runs/${enc(id)}/tables/${enc(table)}?limit=${limit}&offset=${offset}`),
  weekly: (id: string) => http<{ table: string; week: string; n: number }[]>(`/runs/${enc(id)}/weekly`),
  sql: (id: string, query: string) => post<{ columns: string[]; rows: (string | number | null)[][]; truncated: boolean }>(`/runs/${enc(id)}/sql`, { query }),
  truth: (id: string) => http<WorldTruth>(`/runs/${enc(id)}/truth`),
  exportUrl: (id: string) => `/api/world/runs/${enc(id)}/export.zip`,
  /** Popisky analýzy (co je metrika, skupiny, stopy, příčiny) – analysisLabels.ts. */
  labels: (id: string) => http<{ metric: string; money: boolean; table: string; count_label: string; groups: { value: string; label: string }[]
    metric_labels: Record<string, string>; causes: Record<string, string>; traces: { key: string; title: string }[] }>(`/runs/${enc(id)}/labels`),
  /** ID -> název z kmenových tabulek světa (names.ts). */
  names: (id: string) => http<Record<string, string>>(`/runs/${enc(id)}/names`),
  /** Schéma ve tvaru GET /api/schema sítě prodejen (stránka Data). */
  schema: (id: string) => http<Record<string, { layer: 'dim' | 'master' | 'event' | 'derived'; priority: 'MUST' | 'SHOULD'; pk: string[]; columns: Record<string, string>; fks: Record<string, string> }>>(`/runs/${enc(id)}/schema`),
  exportAll: async (id: string): Promise<Blob> => {
    const res = await fetch(`/api/world/runs/${enc(id)}/export.zip`)
    if (!res.ok) throw new Error(`${res.status} ${res.statusText}`)
    return res.blob()
  },
}
