// Mock data se stejnými tvary jako REST API (src/api/types.ts). Vlastník: David.
// TODO(David): naplnit věrohodnými daty (pokles tržeb od března, rozklad, body zlomu…),
// ideálně zkopírovat reálné JSON odpovědi backendu po milníku M1 do src/mocks/*.json.
import type {
  AgentRun, BaselineSummary, CompareResult, CounterfactualRow, DecompRow, Findings,
  GroundTruth, Row, RunMeta, RunResult, Scenario, SchemaTable, TableInfo,
} from '../api/types.ts'

const delay = <T,>(v: T) => new Promise<T>((r) => setTimeout(() => r(v), 150))

const META: RunMeta = {
  run_id: 'supplier_delay-s42-mock', scenario_id: 'supplier_delay', created: '2026-11-27T18:00:00',
  seed: 42, scale: 'demo', timings: { total: 0 }, row_counts: {},
}

export const examples = () => delay<Scenario[]>([])
export const baseline = () => delay<BaselineSummary>({ regions: [], categories: [], suppliers: [], stores: [] })
export const interpret = (text: string) => Promise.reject<Scenario>(new Error(`mock interpret není hotový: ${text}`))
export const createRun = () => delay<RunResult>({ run_id: META.run_id, checks: [], timings: {} })
export const listRuns = () => delay<RunMeta[]>([META])
export const run = () => Promise.reject<{ meta: RunMeta; scenario: Scenario; checks: RunResult['checks'] }>(new Error('TODO mock'))
export const schema = () => delay<Record<string, SchemaTable>>({})
export const tables = () => delay<TableInfo[]>([])
export const tableRows = () => delay<Row[]>([])
export const decompose = () => delay<DecompRow[]>([])
export const investigate = () => delay<Findings>({ symptom: null, localized: [], mechanisms: [], hypotheses: [], series: {} })
export const truth = () => delay<GroundTruth>({ events: [], propagation: [], counterfactual: {} })
export const counterfactual = () => delay<CounterfactualRow[]>([])
export const compare = () => delay<CompareResult>({ metrics: [], revenue: [] })
export const agent = () => delay<AgentRun>({ log: [], answer: null, score: null })
