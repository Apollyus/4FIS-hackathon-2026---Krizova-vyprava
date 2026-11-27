import { createContext, useContext, useEffect, useMemo, type ReactNode } from 'react'
import { useSearchParams } from 'react-router-dom'
import { setMockRun, USE_MOCK } from './api/client.ts'

type RunStateValue = { runId: string; setRunId: (id: string) => void; clearRun: () => void; compareRunId: string; setCompareRunId: (id: string) => void }
const RunState = createContext<RunStateValue | null>(null)

export function RunStateProvider({ children }: { children: ReactNode }) {
  const [params, setParams] = useSearchParams()
  useEffect(()=>{
    // záměrně žádný automatický výběr: aplikace začíná od nuly, případ si uživatel vytvoří nebo otevře ukázku
    if(USE_MOCK&&params.get('run'))setMockRun(params.get('run')!)
  },[params])
  const value = useMemo<RunStateValue>(() => ({
    runId: params.get('run') ?? '', compareRunId: params.get('compare') ?? '',
    // jiný hlavní běh -> staré porovnání s ním nesouvisí
    setRunId: (id) => setParams((current) => { const next = new URLSearchParams(current); if (next.get('run') !== id) next.delete('compare'); next.set('run', id); return next }),
    clearRun: () => setParams((current) => { const next = new URLSearchParams(current); next.delete('run'); next.delete('compare'); return next }, { replace: true }),
    setCompareRunId: (id) => setParams((current) => { const next = new URLSearchParams(current); if (id) next.set('compare', id); else next.delete('compare'); return next }),
  }), [params, setParams])
  return <RunState.Provider value={value}>{children}</RunState.Provider>
}

export function useRunState() {
  const value = useContext(RunState)
  if (!value) throw new Error('RunStateProvider chybí')
  return value
}
