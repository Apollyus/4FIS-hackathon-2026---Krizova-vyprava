// Spuštění AI agenta z webu a živý průběh (co zrovna zkoumá, kolik to stojí).
import { Button, Modal } from '@mantine/core'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Bot, Play } from 'lucide-react'
import { useState } from 'react'
import { api } from '../api/client.ts'
import type { AgentRun, AgentStatus } from '../api/types.ts'
import { decimal, integer } from '../format.ts'
import { ErrorNote, Note, Panel, Tag } from './ui.tsx'

const VISIBLE_STEPS = 6

const stepText = (item: AgentRun['log'][number]) => {
  if (typeof item.args.query === 'string') return item.args.query
  if (item.tool === 'describe_table') return `struktura tabulky ${String(item.args.name)}`
  if (item.tool === 'submit_answer') return 'odevzdává odpověď'
  return item.tool === 'list_tables' ? 'prohlíží seznam tabulek' : 'zjišťuje období a velikost datasetu'
}

function Usage({ status, steps }: { status: AgentStatus; steps: number }) {
  const tokens = (status.input_tokens ?? 0) + (status.output_tokens ?? 0) + (status.cache_read_tokens ?? 0) + (status.cache_write_tokens ?? 0)
  return (
    <div className="row">
      {status.model && <Tag>{status.model}</Tag>}
      <Tag>volání nástrojů: {steps}</Tag>
      {tokens > 0 && <Tag>tokenů: {integer(tokens)}</Tag>}
      {status.cost_usd !== undefined && <Tag>cena zhruba {decimal(status.cost_usd)} USD</Tag>}
      {status.seconds !== undefined && <Tag>trvalo {integer(status.seconds)} s</Tag>}
    </div>
  )
}

export default function AgentRunner({ runId, status, log, hasAnswer }: {
  runId: string; status?: AgentStatus; log: AgentRun['log']; hasAnswer: boolean
}) {
  const queryClient = useQueryClient()
  const [asking, setAsking] = useState(false)
  const start = useMutation({
    mutationFn: () => api.startAgent(runId),
    onSuccess: async () => { setAsking(false); await queryClient.invalidateQueries({ queryKey: ['agent', runId] }) },
  })
  const running = status?.state === 'running'
  const close = () => { if (!start.isPending) { setAsking(false); start.reset() } }
  return (
    <Panel icon={Bot} title="Spuštění agenta"
      subtitle="Agent dostane jen nástroje pro čtení dat. Scénář ani skrytou pravdu nevidí. Běh obvykle trvá jednu až dvě minuty."
      actions={!running && <Button leftSection={<Play size={14} />} onClick={() => { start.reset(); setAsking(true) }}>{hasAnswer ? 'Spustit znovu' : 'Spustit agenta'}</Button>}>
      {running && (
        <>
          <div className="row" role="status"><span className="spinner small" aria-hidden /><b className="body-text">Agent zkoumá data…</b></div>
          <ol className="agent-steps">
            {log.slice(-VISIBLE_STEPS).map((item, i) => (
              <li key={`${item.ts}-${log.length - i}`}><code>{stepText(item)}</code></li>
            ))}
          </ol>
        </>
      )}
      {status?.state === 'error' && <Note tone="red" title="Agent nedoběhl">{status.error}{hasAnswer ? ' Níže je odpověď z předchozího úspěšného běhu.' : ''}</Note>}
      {status && status.state !== 'idle' && <Usage status={status} steps={log.length} />}
      <Modal opened={asking} onClose={close} centered radius="xl" title="Spustit AI agenta?" withCloseButton={!start.isPending}>
        <div className="stack">
          <p className="body-text">Agent bude volat Claude API přes klíč nastavený na serveru, takže <b>každý běh stojí peníze</b>.{hasAnswer ? ' Předchozí odpověď se nahradí, až nový běh úspěšně skončí.' : ''}</p>
          {start.isError && <ErrorNote title="Agenta se nepodařilo spustit" error={start.error} />}
          <div className="row end">
            <Button variant="default" onClick={close} disabled={start.isPending}>Zrušit</Button>
            <Button loading={start.isPending} onClick={() => start.mutate()}>Spustit agenta</Button>
          </div>
        </div>
      </Modal>
    </Panel>
  )
}
