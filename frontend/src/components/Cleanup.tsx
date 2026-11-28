// Údržba: smazání všech vygenerovaných běhů (s potvrzením).
import { Button, Modal } from '@mantine/core'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Trash2 } from 'lucide-react'
import { useState } from 'react'
import { clearSavedCharts } from './CustomCharts.tsx'
import { api } from '../api/client.ts'
import type { CleanupResult } from '../api/types.ts'
import { SHOW_BLIND_SCENARIOS } from '../features.ts'
import { decimal } from '../format.ts'
import { useRunState } from '../RunState.tsx'
import { ErrorNote, Note, Panel } from './ui.tsx'

function CleanupNote({ result }: { result: CleanupResult }) {
  if (result.failed.length > 0) {
    return (
      <Note tone="amber" title={`Smazáno běhů: ${result.deleted}, nepodařilo se: ${result.failed.length}`}>
        Soubory nejspíš právě něco používá. Zkuste to za chvíli znovu. Zůstaly: {result.failed.join(', ')}
      </Note>
    )
  }
  return <Note tone="green" title={`Smazáno běhů: ${result.deleted}`}>Uvolněno {decimal(result.freed_bytes / 1e9, 1)} GB.</Note>
}

/** Výsledek posledního úklidu. Neleží v komponentě, protože ta se po zrušení výběru běhu založí znovu. */
function useCleanupResult() {
  return useQuery<CleanupResult | null>({ queryKey: ['cleanup'], queryFn: () => null, initialData: null, gcTime: Infinity }).data
}

export default function Cleanup() {
  const result = useCleanupResult()
  const queryClient = useQueryClient()
  const { clearRun } = useRunState()
  const [asking, setAsking] = useState(false)
  const runs = useQuery({ queryKey: ['runs'], queryFn: api.listRuns })
  const count = runs.data?.length ?? 0
  const remove = useMutation({
    mutationFn: api.deleteRuns,
    onSuccess: async (done) => {
      setAsking(false)
      queryClient.setQueryData(['cleanup'], done)
      clearRun()
      // data smazaných běhů nesmí zůstat v paměti prohlížeče (stejný scénář dostane stejné ID)
      queryClient.removeQueries({ predicate: (query) => !['runs', 'cleanup'].includes(String(query.queryKey[0])) })
      // i výsledky generování, křivek dopadu a pokusů (odkazovaly by na smazané běhy) a AI grafy
      queryClient.getMutationCache().clear()
      clearSavedCharts()
      await queryClient.invalidateQueries({ queryKey: ['runs'] })
    },
  })
  const close = () => { if (!remove.isPending) { setAsking(false); remove.reset() } }
  return (
    <Panel icon={Trash2} title="Údržba" subtitle={`Smaže všechny vygenerované běhy a jejich exporty.${SHOW_BLIND_SCENARIOS ? ' Slepé scénáře pro stránku Agent zůstanou.' : ''}`}>
      {result && <CleanupNote result={result} />}
      <div><Button variant="light" color="red" leftSection={<Trash2 size={14} />} disabled={!count} onClick={() => { remove.reset(); setAsking(true) }}>Smazat vše</Button></div>
      <Modal opened={asking} onClose={close} centered radius="xl" title="Smazat všechny běhy?" withCloseButton={!remove.isPending}>
        <div className="stack">
          <p className="body-text">Nenávratně se smaže běhů: <b>{count}</b>, včetně jejich dat a exportů.{SHOW_BLIND_SCENARIOS ? ' Slepé scénáře zůstanou.' : ''} Nová data si můžete kdykoli vygenerovat na stránce Scénář.</p>
          {remove.isError && <ErrorNote title="Mazání se nepodařilo" error={remove.error} />}
          <div className="row end">
            <Button variant="default" onClick={close} disabled={remove.isPending}>Zrušit</Button>
            <Button color="red.7" loading={remove.isPending} onClick={() => remove.mutate()}>Smazat vše</Button>
          </div>
        </div>
      </Modal>
    </Panel>
  )
}
