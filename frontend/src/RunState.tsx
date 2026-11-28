import { createContext, useContext, useEffect, useMemo, type ReactNode } from 'react'
import { useSearchParams } from 'react-router-dom'
import { setMockRun, USE_MOCK } from './api/client.ts'

// compareRunIds = běhy porovnávané v Labu s hlavním během (v URL ?compare=a,b,c)
type RunStateValue = { runId: string; setRunId: (id: string) => void; clearRun: () => void; compareRunIds: string[]; setCompareRunIds: (ids: string[]) => void
  /** Pokus v Labu doběhl: přidat jeho běh k porovnání, ale jen když je pořád vybraný stejný běh A (čte aktuální URL, ne stav z doby spuštění). */
  addCompareRun: (baseRunId: string, id: string, max: number) => void }
const RunState = createContext<RunStateValue | null>(null)

export function RunStateProvider({ children }: { children: ReactNode }) {
  const [params, setParams] = useSearchParams()
  useEffect(()=>{
    // záměrně žádný automatický výběr: aplikace začíná od nuly, případ si uživatel vytvoří nebo otevře ukázku
    if(USE_MOCK&&params.get('run'))setMockRun(params.get('run')!)
  },[params])
  const value = useMemo<RunStateValue>(() => ({
    runId: params.get('run') ?? '', compareRunIds: (params.get('compare') ?? '').split(',').filter(Boolean),
    // jiný hlavní běh -> staré porovnání s ním nesouvisí
    setRunId: (id) => setParams((current) => { const next = new URLSearchParams(current); if (next.get('run') !== id) next.delete('compare'); next.set('run', id); return next }),
    clearRun: () => setParams((current) => { const next = new URLSearchParams(current); next.delete('run'); next.delete('compare'); return next }, { replace: true }),
    setCompareRunIds: (ids) => setParams((current) => { const next = new URLSearchParams(current); if (ids.length) next.set('compare', [...new Set(ids)].join(',')); else next.delete('compare'); return next }),
    addCompareRun: (baseRunId, id, max) => setParams((current) => {
      if (current.get('run') !== baseRunId || id === baseRunId) return current
      const ids = (current.get('compare') ?? '').split(',').filter((x) => x && x !== id)
      const next = new URLSearchParams(current)
      next.set('compare', [...ids, id].slice(-max).join(','))
      return next
    }),
  }), [params, setParams])
  return <RunState.Provider value={value}>{children}</RunState.Provider>
}

export function useRunState() {
  const value = useContext(RunState)
  if (!value) throw new Error('RunStateProvider chybí')
  return value
}
