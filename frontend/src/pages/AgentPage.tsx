// Slepé hodnocení MCP agenta. Vzhled odpovídá ostatním stránkám aplikace.
import { Accordion, Alert, Badge, Button, Card, CopyButton, Group, Loader, SimpleGrid, Stack, Text, Title, Tooltip } from '@mantine/core'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Activity, Bot, Check, CheckCircle2, Copy, Eye, EyeOff, FileSearch, Gauge, RefreshCw, ShieldCheck, Sparkles, TriangleAlert } from 'lucide-react'
import { useMemo, useState, type CSSProperties } from 'react'
import type { BlindRun, GroundTruth } from '../api/types.ts'
import { api } from '../api/client.ts'
import './AgentPage.css'

const SCORE_PART: Record<string, { label: string; max: number; help: string }> = {
  cause_type: { label: 'Typ příčiny', max: 30, help: 'Rozpoznal agent, co se stalo?' },
  entity: { label: 'Dodavatel nebo region', max: 20, help: 'Určil správný subjekt nebo místo?' },
  timing: { label: 'Načasování', max: 15, help: 'Jak přesně určil začátek?' },
  scope: { label: 'Rozsah dopadu', max: 20, help: 'Zasáhl správné kategorie a regiony?' },
  evidence: { label: 'Ověřitelné důkazy', max: 15, help: 'Vrátily jeho SQL dotazy skutečná data?' },
}
type Answer = {
  primary_cause?: { type?: string; entity?: string | null }; start_date?: string | null
  affected?: { categories?: string[]; regions?: string[]; stores?: string[] }
  impact_estimate_pct?: number | null; confidence?: number
  evidence?: { claim?: string; sql?: string }[]
  alternatives_rejected?: { hypothesis?: string; reason?: string }[]
}
type TruthEvent = { event_id?: string; type?: string; role?: string; entity?: string | null; start_date?: string | null; params?: Record<string, unknown>; affected_categories?: string[] }
const MAKE_BLIND = 'python scripts/make_blind_set.py'
const pct = (n: number) => n.toLocaleString('cs-CZ', { maximumFractionDigits: 1 })
const longDate = (value: string) => new Date(`${value.slice(0, 10)}T00:00:00`).toLocaleDateString('cs-CZ', { day: 'numeric', month: 'long', year: 'numeric' })
const causeLabel = (value?: string | null) => ({ supplier_delay: 'Zpoždění dodavatele', competitor_price_war: 'Cenová válka konkurence', marketing_campaign: 'Marketingová kampaň', none: 'Nic mimořádného', other: 'Jiná příčina' }[value ?? ''] ?? value ?? 'Neurčeno')
const causeName = (type?: string | null, entity?: string | null) => `${causeLabel(type)}${entity ? ` · ${entity}` : ''}`
const eventEntity = (event: TruthEvent) => String(event.entity ?? event.params?.supplier_id ?? event.params?.region_id ?? '')
const formatTimestamp = (value: string) => { const date = new Date(value); return Number.isNaN(date.getTime()) ? value : date.toLocaleString('cs-CZ') }

function Panel({ title, subtitle, icon: Icon, children }: { title: string; subtitle?: string; icon?: typeof Bot; children: React.ReactNode }) {
  return <Card withBorder radius="md" p="lg"><Stack gap="md">
    <Group gap="sm" align="flex-start">{Icon && <Icon size={18} aria-hidden />}<div><Text fw={650}>{title}</Text>{subtitle && <Text size="sm" c="dimmed">{subtitle}</Text>}</div></Group>
    {children}
  </Stack></Card>
}

function ScorePanel({ score }: { score: NonNullable<Awaited<ReturnType<typeof api.agent>>['score']> }) {
  const tone = score.total >= 80 ? 'green' : score.total >= 50 ? 'yellow' : 'red'
  return <Panel title="Jak si agent vedl" subtitle="Pět pevných kritérií porovnaných se skrytou pravdou." icon={Gauge}>
    <div className="agent-score-summary"><div className={`agent-score-ring score-${tone}`} style={{ '--agent-progress': `${Math.max(0, Math.min(100, score.total))}%` } as CSSProperties}><b>{pct(score.total)}</b><small>ze 100</small></div><div><Badge color={tone} variant="light" mb={6}>{score.total >= 80 ? 'Silný výsledek' : score.total >= 50 ? 'Částečně správně' : 'Je co zlepšit'}</Badge><Text size="sm" c="dimmed">Body odměňují správnou příčinu, rozsah, načasování a ověřitelné důkazy.</Text></div></div>
    <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="md">{Object.entries(score.breakdown).map(([key, value]) => { const part = SCORE_PART[key]; const max = part?.max ?? 100; return <div className="agent-rubric-row" key={key}><Group justify="space-between" gap="xs"><Text size="sm" fw={600}>{part?.label ?? key}</Text><Text size="sm" c="dimmed">{pct(value)}{part ? ` / ${max}` : ''} b.</Text></Group><div className="agent-rubric-track"><span style={{ width: `${Math.max(0, Math.min(100, value / max * 100))}%` }} /></div>{part && <Text size="xs" c="dimmed">{part.help}</Text>}</div> })}</SimpleGrid>
    {!!score.notes.length && <Alert color="gray" title="Co skóre vysvětluje">{score.notes.map((note) => <Text size="sm" key={note}>{note}</Text>)}</Alert>}
  </Panel>
}

function AnswerPanel({ answer }: { answer: Answer }) {
  const affected = [...(answer.affected?.categories ?? []).map((id) => `Kategorie ${id}`), ...(answer.affected?.regions ?? []).map((id) => `Region ${id}`), ...(answer.affected?.stores ?? []).map((id) => `Prodejna ${id}`)]
  return <Panel title="Závěr agenta" subtitle="Odpověď odeslaná nástrojem submit_answer." icon={FileSearch}>
    <SimpleGrid cols={{ base: 1, sm: 2, md: 4 }}><Fact label="Odhad příčiny" value={causeName(answer.primary_cause?.type, answer.primary_cause?.entity)} /><Fact label="Začátek" value={answer.start_date ? longDate(answer.start_date) : 'Bez konkrétního data'} /><Fact label="Odhad dopadu" value={answer.impact_estimate_pct != null ? `${pct(answer.impact_estimate_pct)} %` : 'Neuveden'} /><Fact label="Jistota agenta" value={answer.confidence != null ? `${pct(answer.confidence * 100)} %` : 'Neuvedena'} /></SimpleGrid>
    <Stack gap="xs"><Text size="xs" fw={700} tt="uppercase" c="dimmed">Rozsah uvedený agentem</Text><Group gap="xs">{affected.length ? affected.map((item) => <Badge key={item} variant="light" color="gray">{item}</Badge>) : <Text size="sm" c="dimmed">Žádný rozsah neuveden</Text>}</Group></Stack>
    <Stack gap="xs"><Text size="xs" fw={700} tt="uppercase" c="dimmed">Důkazy ({answer.evidence?.length ?? 0})</Text>{answer.evidence?.length ? answer.evidence.map((item, i) => <Card withBorder p="sm" key={`${i}-${item.claim}`}><Group align="flex-start" wrap="nowrap"><Badge circle variant="light">{i + 1}</Badge><Stack gap="xs" style={{ minWidth: 0 }}><Text size="sm">{item.claim || 'Bez slovního vysvětlení.'}</Text>{item.sql && <pre className="code-block">{item.sql}</pre>}</Stack></Group></Card>) : <Text size="sm" c="dimmed">Agent nepřiložil žádné důkazy.</Text>}</Stack>
    {!!answer.alternatives_rejected?.length && <Stack gap="xs"><Text size="xs" fw={700} tt="uppercase" c="dimmed">Zvážené alternativy</Text>{answer.alternatives_rejected.map((item, i) => <Text size="sm" key={`${i}-${item.hypothesis}`}><b>{causeLabel(item.hypothesis)}:</b> {item.reason}</Text>)}</Stack>}
  </Panel>
}
function Fact({ label, value }: { label: string; value: string }) { return <div><Text size="xs" c="dimmed">{label}</Text><Text fw={600}>{value}</Text></div> }

function MatchRow({ label, correct, detail }: { label: string; correct: boolean | null; detail: string }) {
  const Icon = correct === null ? TriangleAlert : correct ? CheckCircle2 : EyeOff
  return <Group className={`agent-match ${correct === null ? 'is-unknown' : correct ? 'is-correct' : 'is-miss'}`} justify="space-between"><Text size="sm"><Icon size={15} /> {label}</Text><Text size="sm" fw={600}>{detail}</Text></Group>
}
function TruthPanel({ truth, answer }: { truth: GroundTruth; answer: Answer | null }) {
  const causes = (truth.events as TruthEvent[]).filter((event) => event.role === 'cause')
  const decoys = (truth.events as TruthEvent[]).filter((event) => event.role === 'decoy')
  const impact = (truth.counterfactual as Record<string, unknown> | undefined)?.gap_pct
  const noEvent = causes.length === 0
  const matching = causes.find((event) => event.type === answer?.primary_cause?.type && eventEntity(event) === (answer?.primary_cause?.entity ?? '')) ?? causes[0]
  const delta = answer?.start_date && matching?.start_date ? Math.abs((Date.parse(answer.start_date) - Date.parse(matching.start_date)) / 86_400_000) : null
  const typeCorrect = answer ? (noEvent ? answer.primary_cause?.type === 'none' : causes.some((event) => event.type === answer.primary_cause?.type)) : null
  const entityCorrect = answer && !noEvent ? causes.some((event) => event.type === answer.primary_cause?.type && eventEntity(event) === (answer.primary_cause?.entity ?? '')) : null
  const timingCorrect = answer ? (noEvent ? !answer.start_date : delta != null ? delta <= 7 : null) : null
  const timingDetail = noEvent ? (answer?.start_date ? 'uvedl zbytečné datum' : 'správně bez data') : delta == null ? 'nelze porovnat' : delta === 0 ? 'přesně' : `odchylka ${pct(delta)} dní`
  return <Panel title="Skrytá pravda" subtitle="Porovnání odpovědi s tím, co se v simulovaném světě skutečně stalo." icon={ShieldCheck}>
    <SimpleGrid cols={{ base: 1, md: 2 }}>
      <Stack gap="sm"><Text size="xs" fw={700} tt="uppercase" c="dimmed">Skutečná příčina</Text>{noEvent ? <Alert color="green" icon={<CheckCircle2 size={16} />}>V tomto scénáři nebyla žádná příčina. Správný závěr je „nic se nestalo“.</Alert> : causes.map((event, i) => { const params = event.params ?? {}; return <Card withBorder p="sm" key={String(event.event_id ?? i)}><Text fw={600}>{causeName(event.type, eventEntity(event))}</Text><Text size="sm">Začátek {event.start_date ? longDate(event.start_date) : 'neuveden'}</Text>{!!event.affected_categories?.length && <Text size="sm">Kategorie: {event.affected_categories.join(', ')}</Text>}{typeof params.price_cut_pct === 'number' && <Text size="sm">Snížení cen konkurence: {params.price_cut_pct} %</Text>}{typeof params.max_delay_days === 'number' && <Text size="sm">Zpoždění až o {params.max_delay_days} dní</Text>}</Card> })}
        {!!decoys.length && <Alert color="gray" title="Falešná stopa">{decoys.map((event, i) => <Text size="sm" key={String(event.event_id ?? i)}>{causeName(event.type, eventEntity(event))} · od {event.start_date ? longDate(event.start_date) : 'neuvedeno'} — nebyla skutečnou příčinou.</Text>)}</Alert>}
      </Stack>
      <Stack gap="sm"><Text size="xs" fw={700} tt="uppercase" c="dimmed">Porovnání odhadu</Text>{!answer ? <Text size="sm" c="dimmed">Agent neodevzdal odpověď.</Text> : <Stack gap="xs"><MatchRow label="Typ příčiny" correct={typeCorrect} detail={causeName(answer.primary_cause?.type)} />{!noEvent && <MatchRow label="Dodavatel nebo region" correct={entityCorrect} detail={answer.primary_cause?.entity || 'neuveden'} />}<MatchRow label="Začátek události" correct={timingCorrect} detail={timingDetail} /></Stack>}
        {impact != null && <Alert color="blue" icon={<Activity size={16} />}>Skutečný dopad proti světu bez události: <b>{pct(Number(impact))} %</b></Alert>}
        {!!truth.propagation.length && <Text size="xs" c="dimmed">Simulace zaznamenala {truth.propagation.length} měřených projevů události v datech.</Text>}</Stack>
    </SimpleGrid>
  </Panel>
}

function ToolLog({ log }: { log: Awaited<ReturnType<typeof api.agent>>['log'] }) {
  if (!log.length) return <Alert color="gray" title="Zatím bez záznamů">Volání MCP nástrojů se objeví tady. Agent může prohlížet tabulky a spouštět pouze čtecí SQL dotazy.</Alert>
  return <Accordion variant="separated">{log.map((item, i) => { const args = item.args; const query = typeof args.query === 'string' ? args.query : typeof args.sql === 'string' ? args.sql : JSON.stringify(args, null, 2); return <Accordion.Item value={`${item.ts}-${i}`} key={`${item.ts}-${i}`}><Accordion.Control><Group justify="space-between"><Text fw={600} size="sm">{i + 1}. {item.tool}</Text><Text size="xs" c="dimmed">{formatTimestamp(item.ts)}</Text></Group></Accordion.Control><Accordion.Panel><Stack gap="sm"><pre className="code-block">{query}</pre><Text size="xs" fw={700} tt="uppercase" c="dimmed">Výsledek nástroje</Text><pre className="code-block">{item.result_preview || 'Prázdný výsledek'}</pre></Stack></Accordion.Panel></Accordion.Item> })}</Accordion>
}

function SetupPanel({ runId }: { runId: string }) {
  const command = `python -m story2data.mcp_server --run runs/${runId}`
  return <Alert color="yellow" title="Agent na tomto běhu ještě nepracoval"><Stack gap="sm"><Text size="sm">Připojte MCP server k vybranému datasetu. Agent dostane jen tabulky, jejich strukturu a read-only SQL nástroje. Skrytá pravda zůstane zavřená.</Text><Group><code>{command}</code><CopyButton value={command}>{({ copied, copy }) => <Button size="compact-sm" variant="default" leftSection={copied ? <Check size={14} /> : <Copy size={14} />} onClick={copy}>{copied ? 'Zkopírováno' : 'Kopírovat příkaz'}</Button>}</CopyButton></Group></Stack></Alert>
}

function CaseDetail({ run, onRefresh }: { run: BlindRun; onRefresh: () => void }) {
  const [revealed, setRevealed] = useState(false)
  const agent = useQuery({ queryKey: ['agent', run.run_id], queryFn: () => api.agent(run.run_id) })
  const truth = useQuery({ queryKey: ['agentTruth', run.run_id], queryFn: () => api.truth(run.run_id), enabled: revealed })
  const answer = (agent.data?.answer ?? null) as Answer | null
  if (agent.isError) return <Alert color="red" title="Výsledek agenta se nepodařilo načíst">{agent.error.message}<Button ml="sm" size="compact-sm" onClick={() => void agent.refetch()}>Zkusit znovu</Button></Alert>
  if (!agent.data) return <Group justify="center" p="xl"><Loader /><Text>Načítám scénář {run.scenario_id}</Text></Group>
  const tableCount = Object.keys(run.row_counts ?? {}).length
  const rowCount = Object.values(run.row_counts ?? {}).reduce((sum, value) => sum + value, 0)
  return <Stack>
    <Card withBorder radius="md"><Group justify="space-between" align="center"><div><Text size="xs" fw={700} tt="uppercase" c="blue">Vybraný případ</Text><Title order={3}>Scénář {run.scenario_id}</Title><Text size="sm" c="dimmed">Dataset připravený k nezávislému vyšetření.</Text></div><Group gap="lg"><Fact label="Tabulek" value={String(tableCount || '—')} /><Fact label="Řádků" value={rowCount ? rowCount.toLocaleString('cs-CZ') : '—'} /><Fact label="MCP volání" value={String(agent.data.log.length)} /></Group></Group></Card>
    <Group><Badge color={answer ? 'green' : 'gray'} variant="light">{answer ? 'Odpověď odevzdána' : 'Čeká na odpověď'}</Badge>{run.created && <Text size="xs" c="dimmed">Dataset vytvořen {formatTimestamp(run.created)}</Text>}<Tooltip label="Načíst nové MCP záznamy a odpověď"><Button ml="auto" size="compact-sm" variant="subtle" leftSection={<RefreshCw size={14} />} onClick={onRefresh}>Obnovit výsledek</Button></Tooltip></Group>
    {answer ? <><AnswerPanel answer={answer} />{agent.data.score && <ScorePanel score={agent.data.score} />}</> : <SetupPanel runId={run.run_id} />}
    <Panel title="Průběh vyšetřování" subtitle="Auditovatelný záznam čtení a dotazů nad daty." icon={Activity}><ToolLog log={agent.data.log} /></Panel>
    {!revealed ? <Card withBorder radius="md"><Group justify="space-between"><Group><Eye size={18} /><div><Text fw={600}>Nejdřív závěr, potom pravda</Text><Text size="sm" c="dimmed">Odhalte skutečnou příčinu a porovnejte ji s odpovědí agenta.</Text></div></Group><Button leftSection={<Eye size={15} />} onClick={() => setRevealed(true)}>Odkrýt pravdu</Button></Group></Card> : truth.isError ? <Alert color="red" title="Skrytou pravdu se nepodařilo načíst">{truth.error.message}<Button ml="sm" size="compact-sm" onClick={() => void truth.refetch()}>Zkusit znovu</Button></Alert> : !truth.data ? <Group justify="center" p="xl"><Loader /><Text>Odkrývám pravdu simulace</Text></Group> : <TruthPanel truth={truth.data} answer={answer} />}
  </Stack>
}

export default function AgentPage() {
  const queryClient = useQueryClient()
  const blind = useQuery({ queryKey: ['blind'], queryFn: api.blind })
  const [picked, setPicked] = useState('')
  const selected = useMemo(() => blind.data?.find((run) => run.run_id === picked) ?? blind.data?.[0], [blind.data, picked])
  const answered = blind.data?.filter((run) => run.has_answer).length ?? 0
  const refresh = () => { void queryClient.invalidateQueries({ queryKey: ['blind'] }); if (selected) void queryClient.invalidateQueries({ queryKey: ['agent', selected.run_id] }) }
  if (blind.isError) return <Alert color="red" title="Slepé scénáře se nepodařilo načíst">{blind.error.message}<Button ml="sm" onClick={() => void blind.refetch()}>Zkusit znovu</Button></Alert>
  if (!blind.data) return <Stack><Title order={2}>Agent</Title><Group justify="center" p="xl"><Loader /><Text>Načítám slepé scénáře</Text></Group></Stack>
  return <div className="agent-page"><Group align="flex-start"><Bot size={26} /><div><Title order={2}>Agent</Title><Text c="dimmed">Slepá zkouška: AI vyšetřovatel dostane jen data, hledá příčinu a své závěry musí doložit dotazy. Pak je porovnáme se skrytou pravdou.</Text></div></Group>
    <Alert color="blue" icon={<Sparkles size={16} />} title="Jak zkouška funguje">Vyberte anonymní dataset → prohlédněte si důkazy a postup agenta → odhalte pravdu a bodové hodnocení.</Alert>
    {!blind.data.length ? <Alert color="yellow" title="Slepé scénáře zatím nejsou připravené"><Stack gap="sm"><Text>V kořeni projektu spusťte příkaz. Vytvoří anonymní případy s různými příčinami i případ bez příčiny; potom stránku obnovte.</Text><CopyButton value={MAKE_BLIND}>{({ copied, copy }) => <Button w="fit-content" variant="default" leftSection={copied ? <Check size={14} /> : <Copy size={14} />} onClick={copy}>{copied ? 'Zkopírováno' : MAKE_BLIND}</Button>}</CopyButton></Stack></Alert> : <>
      <Card withBorder radius="md"><Group justify="space-between" mb="md"><div><Text fw={650}>Vyšetřovací případy</Text><Text size="sm" c="dimmed">Skutečný typ scénáře zůstává skrytý až do odhalení pravdy.</Text></div><Group gap={5} align="baseline"><Text size="xl" fw={700} c="blue">{answered}</Text><Text size="sm" c="dimmed">/ {blind.data.length} odpovědí</Text></Group></Group>
        <SimpleGrid cols={{ base: 1, xs: 2, md: 4 }} spacing="sm">{blind.data.map((run, index) => <button className="agent-case-button" type="button" aria-pressed={run.run_id === selected?.run_id} key={run.run_id} onClick={() => setPicked(run.run_id)}><span className="agent-case-index">{String(index + 1).padStart(2, '0')}</span><span><b>{run.scenario_id}</b><small>{run.has_answer ? 'Výsledek připraven' : 'Čeká na vyšetření'}</small></span>{run.has_answer ? <CheckCircle2 size={16} color="var(--mantine-color-green-6)" /> : <span className="agent-case-status" />}</button>)}</SimpleGrid>
      </Card>
      {selected && <CaseDetail key={selected.run_id} run={selected} onRefresh={refresh} />}
    </>}
  </div>
}
