// Běh ze starší verze generátoru dat: zůstává uložený přesně tak, jak vznikl, ale uživatel musí vidět,
// že současný generátor by ze stejného scénáře vytvořil jiná data. Nabídne vytvořit běh znovu aktuální verzí
// (dostane nové run_id, starý běh se nepřepíše).
import { Button } from '@mantine/core'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { RefreshCw } from 'lucide-react'
import { api } from '../api/client.ts'
import { useRunState } from '../RunState.tsx'
import { Note } from './ui.tsx'

const RECREATE_KEY = ['generate', 'recreate'] as const   // skupina 'generate' -> indikátor generování v menu

export function OutdatedBanner({ runId }: { runId: string }) {
  const queryClient = useQueryClient()
  const { setRunId } = useRunState()
  const runs = useQuery({ queryKey: ['runs'], queryFn: api.listRuns })
  const meta = runs.data?.find((run) => run.run_id === runId)
  const recreate = useMutation({
    mutationKey: RECREATE_KEY, gcTime: Infinity,
    mutationFn: async (id: string) => api.createRun((await api.run(id)).scenario),
    onSuccess: async (result) => { await queryClient.invalidateQueries({ queryKey: ['runs'] }); setRunId(result.run_id) },
  })
  if (!meta?.outdated) return null
  return (
    <Note tone="amber" title={`Případ vznikl starší verzí generátoru dat (verze ${meta.data_version}, teď ${meta.current_data_version})`}>
      Data zůstávají přesně taková, jak tehdy vznikla, ale současný generátor by ze stejného scénáře vytvořil jiná.
      Výsledky, které se počítají znovu (Křivka dopadu, nové pokusy v Labu), proto s tímto během nemusí souhlasit.
      <div className="row" style={{ marginTop: 8 }}>
        <Button size="compact-sm" variant="default" leftSection={<RefreshCw size={14} />} loading={recreate.isPending}
          onClick={() => recreate.mutate(runId)}>Vytvořit znovu aktuální verzí</Button>
        <span className="hint">Vznikne nový případ, tento zůstane uložený.</span>
      </div>
      {recreate.isError && <span className="hint">Nepodařilo se: {String(recreate.error)}</span>}
    </Note>
  )
}

/** Přípona k názvu běhu v seznamech. */
export const outdatedSuffix = (meta?: { outdated?: boolean; data_version?: number }) =>
  meta?.outdated ? ` · zastaralý (v${meta.data_version})` : ''
