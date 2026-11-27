// Scénář – dvě cesty: „z pár vět“ (rovnou dataset) nebo krok po kroku (text → interpretace → úprava → generování).  Vlastník: David.  Zadání: docs/tasks/03_david_ui.md
import { Accordion, Button, NumberInput, SegmentedControl, Select, TextInput, Textarea } from '@mantine/core'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowRight, CalendarRange, MessageSquareText, PenLine, Plus, Settings2, Sparkles } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api/client.ts'
import type { RunResult, Scenario, ScenarioEvent, StoryResult } from '../api/types.ts'
import EventEditor, { Timeline } from '../components/EventEditor.tsx'
import { ErrorNote, Loading, Note, PageHeader, Panel, Tag } from '../components/ui.tsx'
import { EVENT_KINDS, isValidDate } from '../events.ts'
import { CREATE_KEY, STORY_KEY, useLastMutation } from '../generation.ts'
import { useRunState } from '../RunState.tsx'

const QUICK_EXAMPLES = [
  { label: 'Pozdní dodávky', text: 'Síť 20 prodejen v 5 regionech, data za rok 2025. Od května začne dodavatel mléčných výrobků postupně dodávat pozdě, až o 8 dní. Zároveň běží reklamní kampaň.' },
  { label: 'Cenová válka', text: '12 prodejen ve 4 regionech, půl roku 2026. Od března konkurence v Brně zlevní o 15 %.' },
  { label: 'Dvě příčiny najednou', text: '12 prodejen ve 4 regionech, půl roku 2026. Od března dodavatel nápojů dodává o 6 dní později. V dubnu navíc konkurence v Praze zlevní o 12 %.' },
  { label: 'Nic se nestalo', text: '12 prodejen ve 4 regionech, půl roku 2026. Nic mimořádného se nestalo.' },
]

const EXAMPLE_LABEL: Record<string, string> = { supplier_delay: 'Zpoždění dodavatele', price_war: 'Cenová válka', combo: 'Kombinace', no_event: 'Nic se nestalo' }
const STATUS = {
  supported: { tone: 'green', label: 'Rozumím celému zadání' },
  partial: { tone: 'amber', label: 'Rozumím jen části, zkontrolujte parametry' },
  unsupported: { tone: 'red', label: 'Tomuto zadání nerozumím' },
} as const

// rozepsaná práce přežije přechod na jinou stránku a zpět i přenačtení (F5, HMR) – drží ji sessionStorage
type Draft = { mode: string; quick: string; story: string; scenario: Scenario | null }
const DRAFT_KEY = 'story2data.scenario-draft'
const draft: Draft = { mode: 'quick', quick: '', story: '', scenario: null, ...loadDraft() }   // začíná prázdné, příklady jsou na kliknutí
function loadDraft(): Partial<Draft> {
  try { return JSON.parse(sessionStorage.getItem(DRAFT_KEY) ?? '{}') as Partial<Draft> } catch { return {} }
}
function saveDraft(next: Partial<Draft>) {
  Object.assign(draft, next)
  try { sessionStorage.setItem(DRAFT_KEY, JSON.stringify(draft)) } catch { /* plné úložiště: zůstane aspoň v paměti */ }
}

function Interpretation({ scenario }: { scenario: Scenario }) {
  const { status, notes, unsupported_parts: unsupported } = scenario.interpretation
  const info = STATUS[status]
  return (
    <Note tone={info.tone} title={info.label}>
      {notes.map((note) => <div key={note}>{note}</div>)}
      {unsupported.length > 0 && <div><b>Tohle simulace neumí a vynechala:</b> {unsupported.join(', ')}</div>}
    </Note>
  )
}

export default function ScenarioPage() {
  const navigate = useNavigate()
  const { setRunId } = useRunState()
  const queryClient = useQueryClient()
  const examples = useQuery({ queryKey: ['examples'], queryFn: api.examples })
  const [mode, setMode] = useState(draft.mode)
  const [quickText, setQuickText] = useState(draft.quick)
  const [story, setStory] = useState(draft.story)
  const [scenario, setScenario] = useState<Scenario | null>(draft.scenario)
  const [interpreted, setInterpreted] = useState(false)
  const [revision, setRevision] = useState(0) // po výměně scénáře se editory událostí založí znovu
  const [openEvent, setOpenEvent] = useState<string | null>(null)
  useEffect(() => { saveDraft({ mode, quick: quickText, story, scenario }) }, [mode, quickText, story, scenario])

  const replaceScenario = (next: Scenario) => { setScenario(next); setOpenEvent(null); setRevision((r) => r + 1) }
  useEffect(() => {
    if (scenario || !examples.data?.length) return
    const first = examples.data.find((s) => s.scenario_id === 'supplier_delay') ?? examples.data[0]
    setScenario(structuredClone(first))
    setStory(first.interpretation.source_text)
  }, [examples.data, scenario])

  const baseline = useQuery({ queryKey: ['baseline', scenario?.seed, scenario?.company], queryFn: () => api.baseline(scenario!), enabled: !!scenario && mode === 'manual' })
  const openRun = (runId: string, page: 'data' | 'investigation') => { setRunId(runId); navigate(`/${page}?run=${encodeURIComponent(runId)}`) }
  const refreshRuns = () => queryClient.invalidateQueries({ queryKey: ['runs'] })

  const interpret = useMutation({ mutationFn: () => api.interpret(story, scenario ?? undefined), onSuccess: (next) => { replaceScenario(next); setInterpreted(true) } })
  // Generování přežije odchod ze stránky: výsledek se zapíše do draftu a seznamu běhů vždy (callback mutace),
  // ale přesměrování jen když uživatel na stránce pořád je (callback z mutate() se po odmontování nevolá).
  const quick = useMutation({
    mutationKey: STORY_KEY, gcTime: Infinity,
    mutationFn: (text: string) => api.story(text),
    onSuccess: (result) => { saveDraft({ scenario: result.scenario }); void refreshRuns() },
  })
  const create = useMutation({ mutationKey: CREATE_KEY, gcTime: Infinity, mutationFn: (s: Scenario) => api.createRun(s), onSuccess: () => void refreshRuns() })
  const quickState = useLastMutation<StoryResult, string>(STORY_KEY)
  const createState = useLastMutation<RunResult, Scenario>(CREATE_KEY)
  const quickPending = quickState?.status === 'pending'
  const createPending = createState?.status === 'pending'
  const quickResult = quickState?.status === 'success' ? quickState.data : undefined
  const runQuick = (text: string) => quick.mutate(text, {
    onSuccess: (result) => {
      replaceScenario(result.scenario)
      // když aplikace pochopila všechno, jde se rovnou vyšetřovat; jinak nejdřív ukážeme, co pochopila
      if (result.scenario.interpretation.status === 'supported') openRun(result.run.run_id, 'investigation')
    },
  })
  const runCreate = (s: Scenario) => create.mutate(s, { onSuccess: (run) => openRun(run.run_id, 'data') })

  const update = (change: (current: Scenario) => Scenario) => setScenario((current) => (current ? change(current) : current))
  const addEvent = () => {
    if (!scenario) return
    const used = new Set(scenario.events.map((e) => e.event_id))
    let n = 1
    while (used.has(`E${n}`)) n++
    const event: ScenarioEvent = { event_id: `E${n}`, type: 'supplier_delay', role: 'cause', start_day: Math.min(59, scenario.period.days - 1), ramp_days: 7, duration_days: null, params: { ...EVENT_KINDS.supplier_delay.defaults } }
    update((s) => ({ ...s, events: [...s.events, event] }))
    setOpenEvent(event.event_id) // novou událost rovnou rozbalíme
  }

  return (
    <>
      <PageHeader icon={PenLine} title="Scénář" subtitle="Popište, co se ve firmě stalo. Aplikace nasimuluje firmu den po dni a vytvoří propojená data, ve kterých ten příběh jde dohledat.">
        <SegmentedControl value={mode} onChange={setMode} data={[{ value: 'quick', label: 'Z pár vět' }, { value: 'manual', label: 'Krok po kroku' }]} />
      </PageHeader>

      {mode === 'quick' && <>
        <Panel icon={Sparkles} title="Co se ve firmě stalo?" subtitle="Napište velikost sítě, období a události. Co neuvedete, doplníme.">
          <Textarea aria-label="Popis firmy a událostí" autosize minRows={4} placeholder="Popište firmu (kolik prodejen, regionů, za jaké období) a co se v ní stane. Nebo klikněte na jeden z příkladů níže." value={quickText} onChange={(e) => setQuickText(e.currentTarget.value)} disabled={quickPending} />
          <div className="row">
            <span className="hint">Vyzkoušejte:</span>
            {QUICK_EXAMPLES.map((example) => (
              <button type="button" className="pill" key={example.label} aria-pressed={quickText === example.text} disabled={quickPending} onClick={() => setQuickText(example.text)}>{example.label}</button>
            ))}
          </div>
          <div className="row between">
            <span className="hint">Trvá 10 až 40 sekund podle velikosti firmy. Stejný text se podruhé načte hned.</span>
            <Button loading={quickPending} disabled={!quickText.trim()} onClick={() => runQuick(quickText)} rightSection={<ArrowRight size={15} />}>Vytvořit data</Button>
          </div>
        </Panel>
        {quickPending && <Loading timer since={quickState?.submittedAt} title="Simuluji firmu a vytvářím dataset" text="Počítá se i svět bez událostí a 13 kontrol konzistence. Můžete mezitím přejít jinam, generování poběží dál." />}
        {quickState?.status === 'error' && <ErrorNote title="Data se nepodařilo vytvořit" error={quickState.error} onRetry={() => runQuick(quickState.variables ?? quickText)} />}
        {quickResult && !quickPending && (
          <Panel title="Data jsou vytvořená" subtitle="Takhle jsme zadání pochopili:">
            <Interpretation scenario={quickResult.scenario} />
            {quickResult.scenario.events.length > 0 ? <Timeline scenario={quickResult.scenario} /> : <p className="body-text">Žádná událost, vznikl klidný svět bez zásahů.</p>}
            <div className="row end">
              <Button variant="default" onClick={() => setMode('manual')}>Upravit parametry</Button>
              <Button variant="default" onClick={() => openRun(quickResult.run.run_id, 'data')}>Prohlédnout data</Button>
              <Button onClick={() => openRun(quickResult.run.run_id, 'investigation')} rightSection={<ArrowRight size={15} />}>Začít vyšetřovat</Button>
            </div>
          </Panel>
        )}
      </>}

      {mode === 'manual' && (
        examples.isError ? <ErrorNote title="Vzorové scénáře se nepodařilo načíst" error={examples.error} onRetry={() => void examples.refetch()} />
          : !examples.data || !scenario ? <Loading title="Načítám scénáře" />
          : <>
            <Panel icon={MessageSquareText} title="1. Příběh" subtitle="Vyberte vzor, nebo popište vlastní situaci a nechte ji převést na parametry.">
              <div className="row">
                <span className="hint">Vzory:</span>
                {examples.data.map((example) => (
                  <button type="button" className="pill" key={example.scenario_id} aria-pressed={scenario.scenario_id === example.scenario_id}
                    onClick={() => { replaceScenario(structuredClone(example)); setStory(example.interpretation.source_text); setInterpreted(false) }}>
                    {EXAMPLE_LABEL[example.scenario_id] ?? example.scenario_id}
                  </button>
                ))}
              </div>
              <Textarea aria-label="Příběh firmy" autosize minRows={3} value={story} onChange={(e) => setStory(e.currentTarget.value)} />
              <div className="row end"><Button variant="default" leftSection={<Sparkles size={14} />} loading={interpret.isPending} disabled={!story.trim()} onClick={() => interpret.mutate()}>Převést na parametry</Button></div>
              {interpret.isError && <ErrorNote title="Text se nepodařilo převést" error={interpret.error} />}
              {interpreted && !interpret.isPending && <Interpretation scenario={scenario} />}
            </Panel>

            <Panel icon={Settings2} title="2. Firma a období">
              <div className="grid-fields">
                <TextInput label="Název firmy" value={scenario.company.name} onChange={(e) => { const name = e.currentTarget.value; update((s) => ({ ...s, company: { ...s.company, name } })) }} />
                <PeriodStart key={revision} value={scenario.period.start} onCommit={(start) => update((s) => ({ ...s, period: { ...s.period, start } }))} />
                <NumberInput label="Délka období (dny)" min={28} max={730} value={scenario.period.days} onChange={(v) => update((s) => ({ ...s, period: { ...s.period, days: Number(v) || 180 } }))} />
                <Select label="Obtížnost" allowDeselect={false} value={scenario.difficulty}
                  data={[{ value: 'easy', label: 'Lehká' }, { value: 'medium', label: 'Střední' }, { value: 'hard', label: 'Těžká' }]}
                  onChange={(v) => v && update((s) => ({ ...s, difficulty: v as Scenario['difficulty'] }))} />
                <NumberInput label="Číslo náhody (seed)" value={scenario.seed} onChange={(v) => update((s) => ({ ...s, seed: Number(v) || 0 }))} />
              </div>
              <p className="hint">Vyšší obtížnost znamená víc šumu v datech. Stejné číslo náhody dá pokaždé stejná data.</p>
            </Panel>

            <Panel icon={CalendarRange} title="3. Události" subtitle="Co se stane a kdy. Kliknutím na událost ji upravíte."
              actions={<Button variant="default" size="compact-sm" leftSection={<Plus size={14} />} onClick={addEvent}>Přidat událost</Button>}>
              {scenario.events.length > 0 ? <Timeline scenario={scenario} baseline={baseline.data} />
                : <p className="body-text">Žádná událost. Vznikne klidný svět, na kterém jde ověřit, že analýza nehlásí falešný poplach.</p>}
              {baseline.isError && <ErrorNote title="Seznam dodavatelů a regionů se nepodařilo načíst" error={baseline.error} onRetry={() => void baseline.refetch()} />}
              {scenario.events.length > 0 && (
                <Accordion variant="separated" chevronPosition="right" value={openEvent} onChange={setOpenEvent}>
                  {scenario.events.map((event, index) => (
                    <EventEditor key={`${revision}-${event.event_id}`} event={event} scenario={scenario} baseline={baseline.data}
                      onChange={(next) => update((s) => ({ ...s, events: s.events.map((e, i) => (i === index ? next : e)) }))}
                      onRemove={() => update((s) => ({ ...s, events: s.events.filter((_, i) => i !== index) }))} />
                  ))}
                </Accordion>
              )}
            </Panel>

            {createPending && <Loading timer since={createState?.submittedAt} title="Simuluji firmu a vytvářím dataset" text="Obvykle to trvá kolem 20 sekund. Můžete mezitím přejít jinam, generování poběží dál." />}
            {createState?.status === 'error' && <ErrorNote title="Data se nepodařilo vytvořit" error={createState.error} onRetry={() => runCreate(createState.variables ?? scenario)} />}
            <div className="panel action-bar">
              <div className="row">
                <Tag>{scenario.company.n_stores} prodejen</Tag><Tag>{scenario.period.days} dní</Tag><Tag>událostí: {scenario.events.length}</Tag>
              </div>
              <Button loading={createPending} onClick={() => runCreate(scenario)} rightSection={<ArrowRight size={15} />}>Vytvořit data</Button>
            </div>
          </>
      )}
    </>
  )
}

function PeriodStart({ value, onCommit }: { value: string; onCommit: (value: string) => void }) {
  const [typed, setTyped] = useState<string | null>(null)
  return (
    <TextInput label="Začátek období" type="date" value={typed ?? value}
      error={typed !== null && !isValidDate(typed) ? 'Zadejte platné datum (rok 2000–2100)' : undefined}
      onChange={(e) => { const next = e.currentTarget.value; setTyped(next); if (isValidDate(next)) onCommit(next) }}
      onBlur={() => setTyped(null)} />
  )
}
