import { createContext, useContext, useEffect, useMemo, type ReactNode } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useSearchParams } from 'react-router-dom'
import { api, setMockRun, USE_MOCK } from './api/client.ts'

type RunStateValue = { runId: string; setRunId: (id: string) => void; clearRun: () => void; compareRunId: string; setCompareRunId: (id: string) => void }
const RunState = createContext<RunStateValue | null>(null)

export function RunStateProvider({ children }: { children: ReactNode }) {
  const [params, setParams] = useSearchParams()
  const runs = useQuery({ queryKey:['runs'], queryFn:api.listRuns })
  useEffect(()=>{
    if(!params.get('run')&&runs.data?.[0])setParams((current)=>{const next=new URLSearchParams(current);next.set('run',runs.data![0].run_id);return next},{replace:true})
    if(USE_MOCK&&params.get('run'))setMockRun(params.get('run')!)
  },[params,runs.data,setParams])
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
