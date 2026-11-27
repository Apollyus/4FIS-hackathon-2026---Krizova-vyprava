// Agent – MCP detektiv naslepo: log volání, závěr, skóre (SHOULD).  Vlastník: David.  Zadání: docs/tasks/03_david_ui.md
// Slepé runy B1..B4 (scripts/make_blind_set.py -> runs/blind/) z GET /api/blind; ID mají tvar "blind/B1-…".
import { Accordion, Button, CopyButton } from '@mantine/core'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Bot, Check, Copy, Eye, FileSearch, Gauge, ScrollText } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { api } from '../api/client.ts'
import AgentRunner from '../components/AgentRunner.tsx'
import { Empty, ErrorNote, Loading, Note, PageHeader, Panel, Tag } from '../components/ui.tsx'
import { causeLabel, longDate, pct } from '../format.ts'

const SCORE_PART: Record<string, { label: string; max: number }> = {
  cause_type: { label: 'Druh příčiny', max: 30 }, entity: { label: 'Kdo nebo kde', max: 20 }, timing: { label: 'Načasování', max: 15 },
  scope: { label: 'Rozsah dopadu', max: 20 }, evidence: { label: 'Důkazy', max: 15 },
}

type Answer = {
  primary_cause?: { type?: string; entity?: string | null }
  start_date?: string | null
  affected?: Record<string, string[] | undefined>
  impact_estimate_pct?: number | null
  evidence?: { claim?: string; sql?: string }[]
  alternatives_rejected?: { hypothesis?: string; reason?: string }[]
  confidence?: number
}

const COMMAND = 'python scripts/make_blind_set.py'

function AgentAnswer({ answer }: { answer: Answer }) {
  const affected = Object.values(answer.affected ?? {}).flatMap((list) => list ?? [])
  const facts = [
    ['Příčina', `${causeLabel(answer.primary_cause?.type ?? 'none')}${answer.primary_cause?.entity ? ` (${answer.primary_cause.entity})` : ''}`],
    ['Začátek', answer.start_date ? longDate(answer.start_date) : 'neuveden'],
    ['Zasaženo', affected.length ? affected.join(', ') : 'neuvedeno'],
    ['Odhad dopadu', answer.impact_estimate_pct != null ? `${pct(answer.impact_estimate_pct)} %` : 'neuveden'],
    ['Jistota agenta', answer.confidence != null ? `${pct(answer.confidence * 100)} %` : 'neuvedena'],
  ]
  return (
    <>
      <dl className="facts" style={{ margin: 0 }}>{facts.map(([label, value]) => <div className="fact" key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
      {!!answer.evidence?.length && <div className="stack"><h3 className="section-title">Důkazy</h3>{answer.evidence.map((item, i) => (
        <div className="stack tight" key={i}><p className="body-text">{item.claim}</p>{item.sql && <pre className="code-block">{item.sql}</pre>}</div>
      ))}</div>}
      {!!answer.alternatives_rejected?.length && <div className="stack tight"><h3 className="section-title">Co agent vyloučil</h3>{answer.alternatives_rejected.map((item, i) => (
        <p className="body-text" key={i}><b>{causeLabel(item.hypothesis ?? '')}:</b> {item.reason}</p>
      ))}</div>}
    </>
  )
}

function Detail({ runId }: { runId: string }) {
  const [revealed, setRevealed] = useState(false)
  const queryClient = useQueryClient()
  const agent = useQuery({
    queryKey: ['agent', runId], queryFn: () => api.agent(runId),
    refetchInterval: (query) => (query.state.data?.status?.state === 'running' ? 2000 : false),
  })
  // po doběhnutí se musí obnovit i štítky u dlaždic scénářů
  const state = agent.data?.status?.state
  const previous = useRef(state)
  useEffect(() => {
    if (previous.current === 'running' && state !== 'running') void queryClient.invalidateQueries({ queryKey: ['blind'] })
    previous.current = state
  }, [state, queryClient])
  const truth = useQuery({ queryKey: ['agentTruth', runId], queryFn: () => api.truth(runId), enabled: revealed })
  if (agent.isError) return <ErrorNote title="Výsledek agenta není dostupný" error={agent.error} onRetry={() => void agent.refetch()} />
  if (!agent.data) return <Loading title="Načítám výsledek agenta" />
  const { answer, score, log, status } = agent.data
  const running = status?.state === 'running'
  const causes = (truth.data?.events ?? []).filter((e) => e.role === 'cause')
  return (
    <>
      <AgentRunner runId={runId} status={status} log={log} hasAnswer={!!answer} />
      {answer ? <Panel icon={FileSearch} title="Závěr agenta"><AgentAnswer answer={answer as Answer} /></Panel>
        : !running && <Empty icon={FileSearch} title="Agent tenhle scénář ještě neřešil">Spusťte ho tlačítkem výše. Stejné nástroje nabízí i MCP server, takže jde připojit i vlastního agenta.</Empty>}
      {score && (
        <Panel icon={Gauge} title={`Skóre ${score.total} ze 100`} subtitle="Hodnocení proti skryté pravdě.">
          <div className="stack tight">{Object.entries(score.breakdown).map(([name, value]) => {
            const part = SCORE_PART[name]
            return (
              <div className="row" key={name}>
                <span className="body-text" style={{ width: 150 }}>{part?.label ?? name}</span>
                {part && <span className="meter" aria-hidden><span style={{ width: `${(value / part.max) * 100}%` }} /></span>}
                <span className="hint">{pct(value)}{part ? ` z ${part.max}` : ''}</span>
              </div>
            )
          })}</div>
          {score.notes.map((note) => <p className="hint" key={note}>{note}</p>)}
        </Panel>
      )}
      {log.length > 0 && !running && (
        <Panel icon={ScrollText} title="Jak agent postupoval">
          <Accordion chevronPosition="left"><Accordion.Item value="log">
            <Accordion.Control><span className="body-text">Zobrazit volání nástrojů ({log.length})</span></Accordion.Control>
            <Accordion.Panel><div className="stack">{log.map((item, i) => (
              <div className="stack tight" key={`${item.ts}-${i}`}><span className="hint">{i + 1}. {item.tool}</span><pre className="code-block">{typeof item.args.sql === 'string' ? item.args.sql : JSON.stringify(item.args, null, 2)}</pre><span className="hint">{item.result_preview}</span></div>
            ))}</div></Accordion.Panel>
          </Accordion.Item></Accordion>
        </Panel>
      )}
      {!revealed ? <div><Button variant="default" leftSection={<Eye size={14} />} onClick={() => setRevealed(true)}>Odkrýt správnou odpověď</Button></div>
        : truth.isError ? <ErrorNote title="Pravdu se nepodařilo načíst" error={truth.error} onRetry={() => void truth.refetch()} />
        : !truth.data ? <Loading title="Odkrývám pravdu" />
        : (
          <Note tone="blue" title="Skrytá pravda">
            {causes.length === 0 && 'Nic mimořádného se nestalo.'}
            {causes.map((event) => {
              const params = (event.params ?? {}) as Record<string, unknown>
              const entity = String(event.entity ?? params.supplier_id ?? params.region_id ?? '')
              return <div key={String(event.event_id)}>{causeLabel(String(event.type))}{entity ? ` (${entity})` : ''}, od {event.start_date ? longDate(String(event.start_date)) : 'neuvedeno'}</div>
            })}
          </Note>
        )}
    </>
  )
}

export default function AgentPage() {
  const blind = useQuery({ queryKey: ['blind'], queryFn: api.blind })
  const [picked, setPicked] = useState('')
  const selected = picked || blind.data?.[0]?.run_id || ''
  return (
    <>
      <PageHeader icon={Bot} title="Agent" subtitle="AI agent dostane datasety naslepo, bez skryté pravdy, a hledá příčinu. Jeden ze scénářů může být i „nic se nestalo“." />
      {blind.isError ? <ErrorNote title="Slepé scénáře se nepodařilo načíst" error={blind.error} onRetry={() => void blind.refetch()} />
        : !blind.data ? <Loading title="Načítám slepé scénáře" />
        : blind.data.length === 0 ? (
          <Empty icon={Bot} title="Slepé scénáře zatím neexistují"
            action={<CopyButton value={COMMAND}>{({ copied, copy }) => <Button variant="default" leftSection={copied ? <Check size={14} /> : <Copy size={14} />} onClick={copy}>{copied ? 'Zkopírováno' : COMMAND}</Button>}</CopyButton>}>
            Spusťte v kořeni projektu tento příkaz a potom nad nimi nechte pracovat agenta přes MCP.
          </Empty>
        ) : <>
          <div className="tiles">{blind.data.map((run) => (
            <button type="button" className="tile" key={run.run_id} aria-pressed={run.run_id === selected} onClick={() => setPicked(run.run_id)}>
              <b>Scénář {run.scenario_id}</b>
              <span><Tag tone={run.has_answer ? 'green' : 'neutral'}>{run.has_answer ? 'agent odpověděl' : 'čeká na agenta'}</Tag></span>
            </button>
          ))}</div>
          <Detail key={selected} runId={selected} />
        </>}
    </>
  )
}
