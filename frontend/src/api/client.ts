// Jediné místo, odkud frontend volá backend. REST kontrakt: docs/CONTRACT.md §7.
// VITE_USE_MOCK=1 -> všechna volání jdou do src/mocks (práce bez backendu).
import * as mocks from '../mocks/index.ts'
import type {
  AgentStatus, BlindRun, ChartResult, CleanupResult, DataGraph, DemoInfo, RoleInfo, SpeechStatus, SweepResult, Transcript,
  AgentRun, BaselineSummary, CompareResult, CounterfactualRow, DecompRow, Findings,
  GroundTruth, GroupBy, Row, RunMeta, RunResult, Scenario, SchemaTable, StoryResult, TableInfo,
} from './types.ts'

export const USE_MOCK = import.meta.env.VITE_USE_MOCK === '1'

export function setMockRun(id: string): void {
  mocks.selectRun(id)
}

async function http<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...init?.headers },
  })
  if (!res.ok) {
    let message = `${res.status} ${res.statusText}`
    try { const body = await res.json() as { detail?: string }; if (body.detail) message = body.detail } catch { /* response is not JSON */ }
    throw new Error(message)
  }
  return res.json() as Promise<T>
}

const post = <T,>(path: string, body: unknown) => http<T>(path, { method: 'POST', body: JSON.stringify(body) })

// Běh světa z jiného oboru (?run=world:<id>) má analytiku ve stejném tvaru pod /api/world/runs/<id>/…,
// takže Průzkum dat i Mapa ho zobrazí stejnými komponentami.
const runPath = (id: string) => (id.startsWith('world:') ? `/world/runs/${encodeURIComponent(id.slice(6))}` : `/runs/${encodeURIComponent(id)}`)

export const api = {
  demo: (): Promise<DemoInfo> => (USE_MOCK ? mocks.demo() : http('/demo')),
  openDemo: (): Promise<DemoInfo> => (USE_MOCK ? mocks.demo() : post('/demo', {})),
  examples: (): Promise<Scenario[]> => (USE_MOCK ? mocks.examples() : http('/examples')),
  baseline: (scenario: Scenario): Promise<BaselineSummary> =>
    USE_MOCK ? mocks.baseline() : post('/baseline', scenario),
  interpret: (text: string, base?: Scenario): Promise<Scenario> =>
    USE_MOCK ? mocks.interpret(text) : post('/interpret', { text, base }),
  /** Krok po kroku: pár vět -> celý scénář (firma, období, události), nic nespouští. */
  scenarioFromText: (text: string, base?: Scenario): Promise<Scenario> =>
    USE_MOCK ? mocks.interpret(text) : post('/scenario/from-text', { text, base }),
  /** Krok po kroku: současný scénář + věta, co změnit -> nový scénář. */
  editScenario: (instruction: string, scenario: Scenario): Promise<Scenario> =>
    USE_MOCK ? mocks.editScenario(instruction, scenario) : post('/scenario/edit', { instruction, scenario }),
  // pár vět -> scénář + hotový běh (POST /api/story)
  story: (text: string, force = false): Promise<StoryResult> =>
    USE_MOCK
      ? mocks.interpret(text).then(async (scenario) => ({ scenario, run: await mocks.createRun(scenario) }))
      : post('/story', { text, force }),
  createRun: (scenario: Scenario, force = false): Promise<RunResult> =>
    USE_MOCK ? mocks.createRun(scenario) : post('/runs', { scenario, force }),
  listRuns: (): Promise<RunMeta[]> => (USE_MOCK ? mocks.listRuns() : http('/runs')),
  // diktování (GET /speech, POST /transcribe s nahrávkou v těle)
  speechStatus: (): Promise<SpeechStatus> => (USE_MOCK
    ? Promise.resolve({ available: false, reason: 'S ukázkovými daty diktování nefunguje.', model: '', device: null })
    : http('/speech')),
  transcribe: (audio: Blob): Promise<Transcript> => (USE_MOCK
    ? Promise.reject(new Error('S ukázkovými daty diktování nefunguje.'))
    : http('/transcribe', { method: 'POST', body: audio, headers: { 'Content-Type': audio.type || 'application/octet-stream' } })),
  graph: (id: string): Promise<DataGraph> => (USE_MOCK ? mocks.graph() : http(`${runPath(id)}/graph`)),
  /** Úklid: smaže všechny běhy ze seznamu (DELETE /runs). */
  deleteRuns: (): Promise<CleanupResult> =>
    USE_MOCK ? Promise.reject(new Error('S ukázkovými daty není co mazat.')) : http('/runs', { method: 'DELETE' }),
  views: (id = ''): Promise<RoleInfo[]> => (USE_MOCK ? mocks.views() : http(id.startsWith('world:') ? `${runPath(id)}/views` : '/views')),
  roleViews: (id: string, role: string): Promise<ChartResult[]> =>
    USE_MOCK ? mocks.roleViews(role) : http(`${runPath(id)}/views/${encodeURIComponent(role)}`),
  sweep: (id: string, body: { event_id: string; field: string; values: number[]; seeds: number }): Promise<SweepResult> =>
    USE_MOCK ? mocks.sweep(body) : post(`${runPath(id)}/sweep`, body),
  aiChart: (id: string, question: string): Promise<ChartResult> =>
    USE_MOCK ? mocks.aiChart(question) : post(`${runPath(id)}/chart`, { question }),
  blind: (): Promise<BlindRun[]> => (USE_MOCK ? mocks.blind() : http('/blind')),
  run: (id: string): Promise<{ meta: RunMeta; scenario: Scenario; checks: RunResult['checks']; interpretations?: (Scenario['interpretation'] & { at?: string })[] }> =>
    USE_MOCK ? mocks.run(id) : http(`/runs/${encodeURIComponent(id)}`),
  schema: (): Promise<Record<string, SchemaTable>> => (USE_MOCK ? mocks.schema() : http('/schema')),
  tables: (id: string): Promise<TableInfo[]> => (USE_MOCK ? mocks.tables() : http(`/runs/${encodeURIComponent(id)}/tables`)),
  tableRows: (id: string, name: string, limit = 200, offset = 0): Promise<Row[]> =>
    USE_MOCK ? mocks.tableRows(id, name, limit, offset) : http(`${runPath(id)}/tables/${encodeURIComponent(name)}?limit=${limit}&offset=${offset}`),
  /** Všechny tabulky jako CSV v ZIPu (GET /runs/{id}/export.zip). */
  exportAll: async (id: string): Promise<Blob> => {
    if (USE_MOCK) throw new Error('S ukázkovými daty export všech tabulek není k dispozici.')
    const res = await fetch(`/api/runs/${encodeURIComponent(id)}/export.zip`)
    if (!res.ok) throw new Error(`${res.status} ${res.statusText}`)
    return res.blob()
  },
  decompose: (id: string, by: GroupBy = 'total', freq: 'D' | 'W' = 'W'): Promise<DecompRow[]> =>
    USE_MOCK ? mocks.decompose(id, by) : http(`${runPath(id)}/decompose?by=${by}&freq=${freq}`),
  investigate: (id: string): Promise<Findings> => (USE_MOCK ? mocks.investigate(id) : http(`${runPath(id)}/investigate`)),
  truth: (id: string): Promise<GroundTruth> => (USE_MOCK ? mocks.truth(id) : http(`${runPath(id)}/truth`)),
  counterfactual: (id: string, by: GroupBy = 'total'): Promise<CounterfactualRow[]> =>
    USE_MOCK ? mocks.counterfactual(id) : http(`${runPath(id)}/counterfactual?by=${by}`),
  compare: (a: string, b: string): Promise<CompareResult> =>
    USE_MOCK ? mocks.compare(a, b) : http(a.startsWith('world:') && b.startsWith('world:') ? `${runPath(a)}/compare/${encodeURIComponent(b.slice(6))}` : `/runs/${encodeURIComponent(a)}/compare/${encodeURIComponent(b)}`),
  /** Spustí AI agenta na pozadí (POST /runs/{id}/agent); průběh čte `agent(id)`. */
  startAgent: (id: string): Promise<AgentStatus> =>
    USE_MOCK ? Promise.reject(new Error('S ukázkovými daty agenta spustit nejde.')) : post(`${runPath(id)}/agent`, {}),
  agent: (id: string): Promise<AgentRun> => (USE_MOCK ? mocks.agent(id) : http(`${runPath(id)}/agent`)),
}
