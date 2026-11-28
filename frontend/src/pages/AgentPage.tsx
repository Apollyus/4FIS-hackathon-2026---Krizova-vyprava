// Agent – MCP detektiv naslepo: log volání, závěr, skóre (SHOULD).  Vlastník: David.  Zadání: docs/tasks/03_david_ui.md
// Slepé runy B1..B4 (scripts/make_blind_set.py -> runs/blind/) z GET /api/blind; ID mají tvar "blind/B1-…".
import { Accordion, Button, CopyButton, SegmentedControl } from '@mantine/core'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Bot, Check, Copy, Eye, FileSearch, Gauge, MessageSquareText, ScrollText } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { api } from '../api/client.ts'
import { worldApi, worldRunId } from '../api/world.ts'
import AgentRunner from '../components/AgentRunner.tsx'
import { NoCaseYet, useDemo } from '../components/Demo.tsx'
import { SHOW_BLIND_SCENARIOS } from '../features.ts'
import { Empty, ErrorNote, Loading, Note, PageHeader, Panel, Tag } from '../components/ui.tsx'
import { causeLabel, longDate, pct } from '../format.ts'
import { runLabel, useNames } from '../names.ts'
import { useRunState } from '../RunState.tsx'

const SCORE_PART: Record<string, { label: string; max: number }> = {
  cause_type: { label: 'Druh příčiny', max: 30 }, entity: { label: 'Kdo nebo kde', max: 20 }, timing: { label: 'Načasování', max: 15 },
  scope: { label: 'Rozsah dopadu', max: 20 }, evidence: { label: 'Důkazy', max: 15 },
}

type Answer = {
  primary_cause?: { type?: string; entity?: string | null; description?: string }   // description jen u světa z jiného oboru
  start_date?: string | null
  affected?: Record<string, string[] | undefined>
  impact_estimate_pct?: number | null
  evidence?: { claim?: string; sql?: string }[]
  alternatives_rejected?: { hypothesis?: string; reason?: string }[]
  confidence?: number
}

const COMMAND = 'python scripts/make_blind_set.py'

/** Agent má kladné číslo jako pokles tržeb (viz prompt v story2data/agent.py); ukážeme to slovy. */
const impactText = (pctDrop: number) => (pctDrop >= 0 ? `pokles o ${pct(pctDrop)} %` : `nárůst o ${pct(-pctDrop)} %`)

/** „Drogerie a nápoje Vltava (SUP01)“ – název z dat běhu, ID v závorce (agent pracuje s ID). */
const withName = (name: (id: string) => string) => (id: string) => (name(id) === id ? id : `${name(id)} (${id})`)

function AgentAnswer({ answer, name, metric }: { answer: Answer; name: (id: string) => string; metric?: string }) {
  const label = withName(name)
  const affected = Object.values(answer.affected ?? {}).flatMap((list) => list ?? [])
  const description = answer.primary_cause?.type === 'none' ? causeLabel('none') : answer.primary_cause?.description
  const facts = [
    ['Příčina', `${description ?? causeLabel(answer.primary_cause?.type ?? 'none')}${answer.primary_cause?.entity ? `: ${label(answer.primary_cause.entity)}` : ''}`],
    ['Začátek', answer.start_date ? longDate(answer.start_date) : 'neuveden'],
    ['Zasaženo', affected.length ? affected.map(label).join(', ') : 'neuvedeno'],
    [metric ? `Odhadovaný dopad (${metric.toLowerCase()})` : 'Odhadovaná ztráta tržeb', answer.impact_estimate_pct != null ? impactText(answer.impact_estimate_pct) : 'neuveden'],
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
  const names = useNames(runId)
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
  const truth = useQuery({ queryKey: ['truth', runId], queryFn: () => api.truth(runId), enabled: revealed })   // stejný klíč jako Odhalit pravdu
  if (agent.isError) return <ErrorNote title="Výsledek agenta není dostupný" error={agent.error} onRetry={() => void agent.refetch()} />
  if (!agent.data) return <Loading title="Načítám výsledek agenta" />
  const { answer, score, log, status } = agent.data
  const running = status?.state === 'running'
  const causes = (truth.data?.events ?? []).filter((e) => e.role === 'cause')
  return (
    <>
      <AgentRunner runId={runId} status={status} log={log} hasAnswer={!!answer} />
      {answer ? <Panel icon={FileSearch} title="Závěr agenta"><AgentAnswer answer={answer as Answer} name={names.name} metric={names.labels.world ? names.labels.metric : undefined} /></Panel>
        : !running && <Empty icon={FileSearch} title="Agent tenhle případ ještě neřešil">Spusťte ho tlačítkem výše. Stejné nástroje nabízí i MCP server, takže jde připojit i vlastního agenta.</Empty>}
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
              return <div key={String(event.event_id)}>{causeLabel(String(event.type))}{entity ? `: ${withName(names.name)(entity)}` : ''}, od {event.start_date ? longDate(String(event.start_date)) : 'neuvedeno'}</div>
            })}
          </Note>
        )}
    </>
  )
}

/** Příběh vybraného případu. Vidí ho jen uživatel – agentovi se neposílá, jinak by dostal řešení. */
function CaseStory({ runId }: { runId: string }) {
  if (worldRunId(runId)) return <WorldStory runId={runId} />
  return <RetailStory runId={runId} />
}

/** Svět z jiného oboru: popis firmy, ze kterého AI navrhla datový model (agent ho nedostane). */
function WorldStory({ runId }: { runId: string }) {
  const run = useQuery({ queryKey: ['world-run', worldRunId(runId)], queryFn: () => worldApi.run(worldRunId(runId)!) })
  if (run.isError) return <ErrorNote title="Případ se nepodařilo načíst" error={run.error} onRetry={() => void run.refetch()} />
  if (!run.data) return <Loading title="Načítám případ" />
  const story = run.data.spec.source_text.trim() || run.data.spec.description
  return (
    <Panel icon={MessageSquareText} title={`${run.data.meta.name} (${run.data.meta.domain})`} subtitle="Tenhle popis vidíte jen vy. Agent dostane pouze data, která z něj vznikla, a musí příčinu v nich sám najít.">
      {story ? <blockquote className="story-quote">{story}</blockquote> : <p className="hint">Svět nemá uložený popis.</p>}
    </Panel>
  )
}

function RetailStory({ runId }: { runId: string }) {
  const run = useQuery({ queryKey: ['run', runId], queryFn: () => api.run(runId) })
  const runs = useQuery({ queryKey: ['runs'], queryFn: api.listRuns })
  const demo = useDemo()
  if (run.isError) return <ErrorNote title="Případ se nepodařilo načíst" error={run.error} onRetry={() => void run.refetch()} />
  if (!run.data) return <Loading title="Načítám případ" />
  const meta = runs.data?.find((item) => item.run_id === runId) ?? run.data.meta
  const name = runLabel(meta, { demoRunId: demo.data?.run_id })
  const story = run.data.scenario.interpretation.source_text.trim()
  // stejný svět mohl vzniknout i z jiného zadání (cache podle run_id); ukážeme i ta dřívější
  const earlier = (run.data.interpretations ?? []).map((i) => i.source_text.trim()).filter((text) => text && text !== story)
  return (
    <Panel icon={MessageSquareText} title={name} subtitle="Tenhle příběh vidíte jen vy. Agent dostane pouze data, která z něj vznikla, a musí ho v nich sám najít.">
      {story ? <blockquote className="story-quote">{story}</blockquote>
        : <p className="hint">Tento případ nemá uložený text příběhu (byl sestaven z parametrů).</p>}
      {earlier.length > 0 && (
        <div className="stack tight">
          <span className="hint">Stejný svět vznikl i z dřívějšího zadání (data jsou totožná):</span>
          {earlier.map((text) => <blockquote className="story-quote" key={text}>{text}</blockquote>)}
        </div>
      )}
    </Panel>
  )
}

function CurrentCase() {
  const { runId } = useRunState()
  const runs = useQuery({ queryKey: ['runs'], queryFn: api.listRuns })
  if (!runId) return <NoCaseYet hasRuns={(runs.data?.length ?? 0) > 0} />
  return (
    <>
      <CaseStory key={`story-${runId}`} runId={runId} />
      <Detail key={runId} runId={runId} />
    </>
  )
}

function BlindSet() {
  const blind = useQuery({ queryKey: ['blind'], queryFn: api.blind })
  const [picked, setPicked] = useState('')
  const selected = picked || blind.data?.[0]?.run_id || ''
  if (blind.isError) return <ErrorNote title="Slepé scénáře se nepodařilo načíst" error={blind.error} onRetry={() => void blind.refetch()} />
  if (!blind.data) return <Loading title="Načítám slepé scénáře" />
  if (blind.data.length === 0) {
    return (
      <Empty icon={Bot} title="Slepé scénáře zatím neexistují"
        action={<CopyButton value={COMMAND}>{({ copied, copy }) => <Button variant="default" leftSection={copied ? <Check size={14} /> : <Copy size={14} />} onClick={copy}>{copied ? 'Zkopírováno' : COMMAND}</Button>}</CopyButton>}>
        Spusťte v kořeni projektu tento příkaz a potom nad nimi nechte pracovat agenta.
      </Empty>
    )
  }
  return (
    <>
      <p className="hint">Čtyři datasety, u kterých příběh nezná ani divák. Jeden z nich může být i „nic se nestalo“.</p>
      <div className="tiles">{blind.data.map((run) => (
        <button type="button" className="tile" key={run.run_id} aria-pressed={run.run_id === selected} onClick={() => setPicked(run.run_id)}>
          <b>Scénář {run.scenario_id}</b>
          <span><Tag tone={run.has_answer ? 'green' : 'neutral'}>{run.has_answer ? 'agent odpověděl' : 'čeká na agenta'}</Tag></span>
        </button>
      ))}</div>
      <Detail key={selected} runId={selected} />
    </>
  )
}

export default function AgentPage() {
  const { runId } = useRunState()
  const [mode, setMode] = useState('case')
  // přepnutí případu v záhlaví = agent se přepne na něj, i když byly otevřené slepé scénáře
  const [followed, setFollowed] = useState(runId)
  if (followed !== runId) {
    setFollowed(runId)
    setMode('case')
  }
  return (
    <>
      <PageHeader icon={Bot} title="Agent" subtitle={`AI agent hledá v datech, co se ve firmě stalo. Pracuje s případem vybraným vpravo nahoře${SHOW_BLIND_SCENARIOS ? ', nebo se slepými scénáři' : ''}.`}>
        {SHOW_BLIND_SCENARIOS && <SegmentedControl value={mode} onChange={setMode} data={[{ value: 'case', label: 'Vybraný případ' }, { value: 'blind', label: 'Slepé scénáře' }]} />}
      </PageHeader>
      {SHOW_BLIND_SCENARIOS && mode === 'blind' ? <BlindSet /> : <CurrentCase />}
    </>
  )
}
