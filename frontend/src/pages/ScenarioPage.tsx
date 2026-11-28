// Scénář – dvě cesty: „z pár vět“ (rovnou dataset) a krok po kroku (text → interpretace → úprava → generování).
// Obor uživatel nevolí: „z pár vět“ nejdřív pozná, jestli jde o síť prodejen (hotový model), nebo jiný obor
// (posilovna, e-shop…, AI navrhne vlastní datový model, components/World.tsx). Krok po kroku pak upravuje to, co vzniklo.  Vlastník: David.  Zadání: docs/tasks/03_david_ui.md
import { Accordion, Button, NumberInput, SegmentedControl, Select, TextInput, Textarea } from '@mantine/core'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowRight, CalendarRange, MessageSquareText, PenLine, Plus, Settings2, Sparkles, Undo2, Wand2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, USE_MOCK } from '../api/client.ts'
import type { RunResult, Scenario, ScenarioEvent, StoryResult } from '../api/types.ts'
import { worldApi, WORLD_PREFIX, type WorldRun, type WorldSpec } from '../api/world.ts'
import Dictation, { joinText } from '../components/Dictation.tsx'
import EventEditor, { Timeline } from '../components/EventEditor.tsx'
import { ErrorNote, Loading, Note, PageHeader, Panel, Tag } from '../components/ui.tsx'
import { WorldBuilder, saveWorldDraft } from '../components/World.tsx'
import { worldRunId } from '../api/world.ts'
import { COMPANY_FIELDS, EVENT_KINDS, brokenEvents, describeChanges, entityLabel, isValidDate } from '../events.ts'
import { CREATE_KEY, STORY_KEY, useLastMutation } from '../generation.ts'
import { useRunState } from '../RunState.tsx'
import { sameJson } from '../scenarioDiff.ts'
import { DIFFICULTY_OPTIONS, SCENARIO_LABEL } from '../labels.ts'

const QUICK_EXAMPLES = [
  { label: 'Pozdní dodávky', text: 'Síť 20 prodejen v 5 regionech, data za rok 2025. Od května začne dodavatel mléčných výrobků postupně dodávat pozdě, až o 8 dní. Zároveň běží reklamní kampaň.' },
  { label: 'Cenová válka', text: '12 prodejen ve 4 regionech, půl roku 2026. Od března konkurence v Brně zlevní o 15 %.' },
  { label: 'Dvě příčiny najednou', text: '12 prodejen ve 4 regionech, půl roku 2026. Od března dodavatel nápojů dodává o 6 dní později. V dubnu navíc konkurence v Praze zlevní o 12 %.' },
  { label: 'Nic se nestalo', text: '12 prodejen ve 4 regionech, půl roku 2026. Nic mimořádného se nestalo.' },
  // jiný obor: aplikace ho pozná sama a navrhne vlastní datový model
  { label: 'Posilovna', text: 'Síť posiloven ve 3 městech, asi 2 000 členů s měsíční nebo roční permanentkou, rok 2025. Špička ve všední dny 17–19 h, v lednu nápor nových členů. Od září zdražila měsíční permanentka o 20 % a začali odcházet studenti.' },
]

// úprava větou v režimu krok po kroku – co jde říct (firma, období, obtížnost i události)
const EDIT_EXAMPLES = [
  '30 prodejen v 6 regionech',
  'Celý rok 2025, těžká obtížnost',
  'Přidej reklamní kampaň v dubnu na 3 týdny',
  'Zpoždění ať je jen 4 dny a začne v únoru',
  'Odeber všechny události',
]

const STATUS = {
  supported: { tone: 'green', label: 'Rozumím celému zadání' },
  partial: { tone: 'amber', label: 'Rozumím jen části, zkontrolujte parametry' },
  unsupported: { tone: 'red', label: 'Tomuto zadání nerozumím' },
} as const

// rozepsaná práce přežije přechod na jinou stránku a zpět i přenačtení (F5, HMR) – drží ji sessionStorage
// kind: co vzniklo naposledy z „z pár vět“ – podle toho Krok po kroku ukáže síť prodejen, nebo datový model jiného oboru
type Draft = { mode: string; kind: 'retail' | 'world'; quick: string; story: string; edit: string; scenario: Scenario | null }
const DRAFT_KEY = 'story2data.scenario-draft'
let appliedQuickAt = 0   // který výsledek „z pár vět“ už formulář převzal (přežije odchod ze stránky)
const draft: Draft = { mode: 'quick', kind: 'retail', quick: '', story: '', edit: '', scenario: null, ...loadDraft() }   // začíná prázdné, příklady jsou na kliknutí
function loadDraft(): Partial<Draft> {
  try { return JSON.parse(sessionStorage.getItem(DRAFT_KEY) ?? '{}') as Partial<Draft> } catch { return {} }
}
function saveDraft(next: Partial<Draft>) {
  Object.assign(draft, next)
  try { sessionStorage.setItem(DRAFT_KEY, JSON.stringify(draft)) } catch { /* plné úložiště: zůstane aspoň v paměti */ }
}

// výsledek „z pár vět“: síť prodejen (StoryResult), nebo svět jiného oboru; run.run_id nese u světa předponu world:,
// takže ho kostra aplikace (useFollowGenerated) vybere stejně jako běh sítě prodejen
type QuickResult =
  | ({ kind: 'retail' } & StoryResult)
  | { kind: 'world'; domain: string; spec: WorldSpec; world: WorldRun; run: { run_id: string } }
type QuickInput = { text: string; as?: 'world' }

async function generateFromText({ text, as }: QuickInput): Promise<QuickResult> {
  // bez backendu (ukázková data) jen síť prodejen
  const domain = as === 'world' ? null : USE_MOCK ? { retail: true, domain: 'síť prodejen' } : await worldApi.classify(text)
  if (domain?.retail) return { kind: 'retail', ...(await api.story(text)) }
  const spec = await worldApi.interpret(text)
  const world = await worldApi.createRun(spec)
  return { kind: 'world', domain: domain?.domain || spec.domain, spec, world, run: { run_id: `${WORLD_PREFIX}${world.meta.run_id}` } }
}

function dataIssuesText(d: NonNullable<Scenario['data_issues']>) {
  return [
    d.duplicate_customers_pct ? `duplicitní zákazníci ${d.duplicate_customers_pct} %` : '',
    d.missing_values_pct ? `chybějící hodnoty (město, segment) ${d.missing_values_pct} %` : '',
    d.typos_pct ? `překlepy v názvech ${d.typos_pct} %` : '',
  ].filter(Boolean).join(', ')
}

function Interpretation({ scenario }: { scenario: Scenario }) {
  const { status, notes, unsupported_parts: unsupported } = scenario.interpretation
  const info = STATUS[status]
  return (
    <Note tone={info.tone} title={info.label}>
      {notes.map((note) => <div key={note}>{note}</div>)}
      {unsupported.length > 0 && <div><b>Tohle simulace neumí a vynechala:</b> {unsupported.join(', ')}</div>}
      {scenario.data_issues && <div><b>Záměrné chyby v datech:</b> {dataIssuesText(scenario.data_issues)}</div>}
    </Note>
  )
}

export default function ScenarioPage() {
  const navigate = useNavigate()
  const { runId, setRunId } = useRunState()
  const queryClient = useQueryClient()
  const examples = useQuery({ queryKey: ['examples'], queryFn: api.examples })
  const [mode, setMode] = useState(draft.mode === 'world' ? 'manual' : draft.mode)
  const [kind, setKind] = useState(draft.kind)
  const [quickText, setQuickText] = useState(draft.quick)
  const [story, setStory] = useState(draft.story)
  const [scenario, setScenario] = useState<Scenario | null>(draft.scenario)
  const [interpreted, setInterpreted] = useState(false)
  const [revision, setRevision] = useState(0) // po výměně scénáře se editory událostí založí znovu
  const [openEvent, setOpenEvent] = useState<string | null>(null)
  const [instruction, setInstruction] = useState(draft.edit)
  // poslední úprava větou: co se změnilo + předchozí scénář pro „Vrátit zpět“
  const [lastEdit, setLastEdit] = useState<{ text: string; prev: Scenario; changes: string[] } | null>(null)
  useEffect(() => { saveDraft({ mode, kind, quick: quickText, story, edit: instruction, scenario }) }, [mode, kind, quickText, story, instruction, scenario])

  const replaceScenario = (next: Scenario) => { setScenario(next); setOpenEvent(null); setRevision((r) => r + 1) }
  // vybraný případ (horní lišta): prázdný formulář začne jeho scénářem; rozpracovaný koncept se nepřepisuje,
  // jen se nabídne načtení (viz upozornění v režimu Krok po kroku)
  const selected = useQuery({ queryKey: ['run', runId], queryFn: () => api.run(runId), enabled: !!runId && !worldRunId(runId) })
  useEffect(() => {
    if (scenario || !examples.data?.length) return
    if (runId && !worldRunId(runId) && !selected.data && !selected.isError) return          // počkat na scénář vybraného případu
    const first = selected.data?.scenario ?? examples.data.find((s) => s.scenario_id === 'supplier_delay') ?? examples.data[0]
    setScenario(structuredClone(first))
    setStory(first.interpretation.source_text)
  }, [examples.data, scenario, runId, selected.data, selected.isError])
  const differsFromSelected = !!scenario && !!selected.data && !sameScenario(scenario, selected.data.scenario)
  const loadSelected = () => { if (selected.data) { replaceScenario(structuredClone(selected.data.scenario)); setStory(selected.data.scenario.interpretation.source_text); setInterpreted(false); setLastEdit(null) } }

  const baseline = useQuery({ queryKey: ['baseline', scenario?.seed, scenario?.company], queryFn: () => api.baseline(scenario!), enabled: !!scenario && mode === 'manual' })
  const openRun = (runId: string, page: 'data' | 'investigation') => { setRunId(runId); navigate(`/${page}?run=${encodeURIComponent(runId)}`) }
  const refreshRuns = () => queryClient.invalidateQueries({ queryKey: ['runs'] })

  // text -> celý scénář (firma, období, obtížnost i události); co text neuvádí, zůstane z formuláře
  const interpret = useMutation({ mutationFn: () => api.scenarioFromText(story, scenario ?? undefined), onSuccess: (next) => { replaceScenario(next); setInterpreted(true); setLastEdit(null) } })
  // věta -> úprava současného scénáře (co věta nezmíní, zůstane)
  const edit = useMutation({
    mutationFn: ({ text, current }: { text: string; current: Scenario }) => api.editScenario(text, current),
    onSuccess: (next, { text, current }) => {
      replaceScenario(next)
      setInterpreted(false)
      setLastEdit({ text, prev: current, changes: describeChanges(current, next, baseline.data) })
      if (next.interpretation.status !== 'unsupported') setInstruction('')
    },
  })
  const runEdit = (text: string) => { if (scenario && text.trim() && !edit.isPending) edit.mutate({ text: text.trim(), current: scenario }) }
  const undoEdit = () => { if (lastEdit) { replaceScenario(lastEdit.prev); setLastEdit(null) } }
  // Generování přežije odchod ze stránky: výsledek se zapíše do draftu a seznamu běhů vždy (callback mutace),
  // ale přesměrování jen když uživatel na stránce pořád je (callback z mutate() se po odmontování nevolá).
  const quick = useMutation({
    mutationKey: STORY_KEY, gcTime: Infinity,
    mutationFn: generateFromText,
    onSuccess: (result, { text }) => {
      if (result.kind === 'retail') { saveDraft({ kind: 'retail', scenario: result.scenario }); void refreshRuns() }
      else { saveDraft({ kind: 'world' }); saveWorldDraft({ text, spec: result.spec }); void queryClient.invalidateQueries({ queryKey: ['world-runs'] }) }
    },
  })
  const create = useMutation({ mutationKey: CREATE_KEY, gcTime: Infinity, mutationFn: (s: Scenario) => api.createRun(s), onSuccess: () => void refreshRuns() })
  const quickState = useLastMutation<QuickResult, QuickInput>(STORY_KEY)
  const createState = useLastMutation<RunResult, Scenario>(CREATE_KEY)
  const quickPending = quickState?.status === 'pending'
  const createPending = createState?.status === 'pending'
  const quickResult = quickState?.status === 'success' ? quickState.data : undefined
  // výsledek „z pár vět“ převezme formulář i tehdy, když generování doběhlo, zatímco byl uživatel jinde
  // (dřív zůstal starý scénář a „Upravit parametry“ otevřelo předchozí zadání)
  useEffect(() => {
    if (!quickResult || !quickState || quickState.submittedAt === appliedQuickAt) return
    appliedQuickAt = quickState.submittedAt
    setKind(quickResult.kind)
    if (quickResult.kind === 'world') return     // datový model si WorldBuilder načte ze svého draftu
    replaceScenario(quickResult.scenario)
    setStory(quickResult.scenario.interpretation.source_text)
    setLastEdit(null)
  }, [quickResult, quickState])
  const runQuick = (input: QuickInput) => quick.mutate(input, {
    onSuccess: (result) => {
      // formulář převezme výsledek efekt výše, vybraný běh přepne kostra aplikace (useFollowGenerated)
      // jiný obor: průzkum dat zatím umí jen síť prodejen, takže rovnou na Data
      if (result.kind === 'world') openRun(result.run.run_id, 'data')
      // když aplikace pochopila všechno, jde se rovnou na průzkum dat; jinak nejdřív ukážeme, co pochopila
      else if (result.scenario.interpretation.status === 'supported') openRun(result.run.run_id, 'investigation')
    },
  })
  const runCreate = (s: Scenario) => create.mutate(s, { onSuccess: (run) => openRun(run.run_id, 'data') })

  const broken = scenario ? brokenEvents(scenario, baseline.data) : []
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
      <PageHeader icon={PenLine} title="Scénář" subtitle="Popište, co se ve firmě stalo. Aplikace nasimuluje firmu den po dni a vytvoří propojená data, ve kterých ten příběh jde dohledat. Funguje pro síť prodejen i jiný obor (posilovna, e-shop, servis…), obor pozná sama.">
        <SegmentedControl value={mode} onChange={setMode} data={[{ value: 'quick', label: 'Z pár vět' }, { value: 'manual', label: 'Krok po kroku' }]} />
      </PageHeader>

      {mode === 'quick' && <>
        <Panel icon={Sparkles} title="Co se ve firmě stalo?" subtitle="Napište, o jakou firmu jde, jak je velká, za jaké období a co se v ní stane. Co neuvedete, doplníme.">
          <Textarea aria-label="Popis firmy a událostí" autosize minRows={4} placeholder="Síť prodejen, posilovna, e-shop, autoservis… Popište firmu (velikost, období) a co se v ní stane. Nebo klikněte na jeden z příkladů níže." value={quickText} onChange={(e) => setQuickText(e.currentTarget.value)} disabled={quickPending} />
          <Dictation disabled={quickPending} onText={(text) => setQuickText((before) => joinText(QUICK_EXAMPLES.some((example) => example.text === before) ? '' : before, text))} />
          <div className="row">
            <span className="hint">Vyzkoušejte:</span>
            {QUICK_EXAMPLES.map((example) => (
              <button type="button" className="pill" key={example.label} aria-pressed={quickText === example.text} disabled={quickPending} onClick={() => setQuickText(example.text)}>{example.label}</button>
            ))}
          </div>
          <div className="row between">
            <span className="hint">Síť prodejen trvá 10 až 40 sekund, jiný obor kolem minuty (AI navrhuje tabulky). Stejný text se podruhé načte hned.</span>
            <Button loading={quickPending} disabled={!quickText.trim()} onClick={() => runQuick({ text: quickText })} rightSection={<ArrowRight size={15} />}>Vytvořit data</Button>
          </div>
        </Panel>
        {quickPending && <Loading timer since={quickState?.submittedAt} title="Simuluji firmu a vytvářím dataset" text="Pozná obor, nasimuluje firmu den po dni a spočítá i svět bez příčin a kontroly konzistence. Můžete mezitím přejít jinam, generování poběží dál." />}
        {quickState?.status === 'error' && <ErrorNote title="Data se nepodařilo vytvořit" error={quickState.error} onRetry={() => runQuick(quickState.variables ?? { text: quickText })} />}
        {quickResult?.kind === 'world' && !quickPending && (
          <Panel title="Data jsou vytvořená" subtitle={`Rozpoznaný obor: ${quickResult.domain}. AI pro něj navrhla vlastní tabulky a vzorce chování.`}>
            {(quickResult.spec.notes.length > 0 || quickResult.spec.unsupported_parts.length > 0) && (
              <Note tone={quickResult.spec.unsupported_parts.length ? 'amber' : 'blue'} title="Takhle jsme zadání pochopili:">
                {quickResult.spec.notes.map((n) => <div key={n}>{n}</div>)}
                {quickResult.spec.unsupported_parts.length > 0 && <div><b>Vynecháno:</b> {quickResult.spec.unsupported_parts.join(' · ')}</div>}
              </Note>
            )}
            <div className="row">
              <Tag>{quickResult.spec.tables.length} tabulek</Tag><Tag>{quickResult.spec.days} dní</Tag><Tag>změn: {quickResult.spec.effects.length}</Tag>
            </div>
            <div className="row end">
              <Button variant="default" onClick={() => setMode('manual')}>Upravit datový model</Button>
              <Button onClick={() => openRun(quickResult.run.run_id, 'data')} rightSection={<ArrowRight size={15} />}>Prohlédnout data</Button>
            </div>
          </Panel>
        )}
        {quickResult?.kind === 'retail' && !quickPending && (
          <Panel title="Data jsou vytvořená" subtitle="Takhle jsme zadání pochopili:">
            <Interpretation scenario={quickResult.scenario} />
            {quickResult.scenario.interpretation.status !== 'supported' && (
              <Note tone="blue" title="Nejde o síť prodejen?">
                <div className="row between">
                  <span>AI může navrhnout tabulky a vzorce přímo pro tuhle firmu, pak se nic nevynechá.</span>
                  <Button size="compact-sm" variant="default" onClick={() => runQuick({ text: quickResult.scenario.interpretation.source_text, as: 'world' })} rightSection={<ArrowRight size={13} />}>Navrhnout vlastní datový model</Button>
                </div>
              </Note>
            )}
            {quickResult.scenario.events.length > 0 ? <Timeline scenario={quickResult.scenario} /> : <p className="body-text">Žádná událost, vznikl klidný svět bez zásahů.</p>}
            <div className="row end">
              <Button variant="default" onClick={() => setMode('manual')}>Upravit parametry</Button>
              <Button variant="default" onClick={() => openRun(quickResult.run.run_id, 'data')}>Prohlédnout data</Button>
              <Button onClick={() => openRun(quickResult.run.run_id, 'investigation')} rightSection={<ArrowRight size={15} />}>Prozkoumat data</Button>
            </div>
          </Panel>
        )}
      </>}

      {mode === 'manual' && kind === 'world' && <>
        <div className="row end">
          <span className="hint">Upravujete datový model jiného oboru z „Z pár vět“.</span>
          <Button size="compact-xs" variant="subtle" onClick={() => setKind('retail')}>Přepnout na síť prodejen</Button>
        </div>
        <WorldBuilder />
      </>}

      {mode === 'manual' && kind === 'retail' && (
        examples.isError ? <ErrorNote title="Vzorové scénáře se nepodařilo načíst" error={examples.error} onRetry={() => void examples.refetch()} />
          : !examples.data || !scenario ? <Loading title="Načítám scénáře" />
          : <>
            <Panel icon={MessageSquareText} title="1. Příběh" subtitle="Vyberte vzor, nebo popište vlastní situaci a nechte ji převést na parametry.">
              {/* nenápadně: psát nový scénář, když je nahoře vybraný jiný případ, je běžné; jakmile uživatel
                  na formuláři pracuje (převod textu, úprava větou), nabídka zmizí */}
              {differsFromSelected && !interpreted && !lastEdit && (
                <div className="row">
                  <span className="hint">Formulář je nový scénář, ne případ vybraný vpravo nahoře.</span>
                  <Button size="compact-xs" variant="subtle" onClick={loadSelected}>Načíst scénář vybraného případu</Button>
                </div>
              )}
              <div className="row">
                <span className="hint">Vzory:</span>
                {examples.data.map((example) => (
                  <button type="button" className="pill" key={example.scenario_id} aria-pressed={sameScenario(scenario, example)}
                    onClick={() => { replaceScenario(structuredClone(example)); setStory(example.interpretation.source_text); setInterpreted(false); setLastEdit(null) }}>
                    {SCENARIO_LABEL[example.scenario_id] ?? example.scenario_id}
                  </button>
                ))}
              </div>
              <Textarea aria-label="Příběh firmy" autosize minRows={3} value={story} onChange={(e) => setStory(e.currentTarget.value)} />
              <Dictation disabled={interpret.isPending} onText={(text) => setStory((before) => joinText(examples.data.some((example) => example.interpretation.source_text === before) ? '' : before, text))} />
              <div className="row between">
                <span className="hint">Nastaví firmu, období, obtížnost i události. Firmu bere jen z textu, co neuvede, je výchozí. Seed, období a obtížnost zůstanou z formuláře, pokud je text neurčí.</span>
                <Button variant="default" leftSection={<Sparkles size={14} />} loading={interpret.isPending} disabled={!story.trim() || edit.isPending} onClick={() => interpret.mutate()}>Převést na parametry</Button>
              </div>
              {interpret.isError && <ErrorNote title="Text se nepodařilo převést" error={interpret.error} />}
              {interpreted && !interpret.isPending && <Interpretation scenario={scenario} />}
            </Panel>

            <Panel icon={Wand2} title="Upravit větou" subtitle="Napište, co změnit: velikost firmy, období, obtížnost, přidat, upravit nebo odebrat událost. Co nezmíníte, zůstane.">
              <form className="row" onSubmit={(e) => { e.preventDefault(); runEdit(instruction) }}>
                <TextInput style={{ flex: 1 }} aria-label="Co změnit" placeholder="Např. 30 prodejen, celý rok 2025 a přidej kampaň v Praze v dubnu"
                  value={instruction} onChange={(e) => setInstruction(e.currentTarget.value)} disabled={edit.isPending || interpret.isPending} />
                <Button type="submit" leftSection={<Wand2 size={14} />} loading={edit.isPending} disabled={!instruction.trim() || interpret.isPending}>Upravit</Button>
              </form>
              <Dictation disabled={edit.isPending || interpret.isPending} onText={(text) => setInstruction((before) => joinText(before, text))} />
              <div className="row">
                <span className="hint">Zkuste:</span>
                {EDIT_EXAMPLES.map((text) => (
                  <button type="button" className="pill" key={text} disabled={edit.isPending || interpret.isPending} onClick={() => { setInstruction(text); runEdit(text) }}>{text}</button>
                ))}
              </div>
              {edit.isError && <ErrorNote title="Úpravu se nepodařilo provést" error={edit.error} onRetry={() => runEdit(edit.variables?.text ?? instruction)} />}
              {lastEdit && !edit.isPending && (
                <div className="stack tight">
                  <Interpretation scenario={scenario} />
                  {lastEdit.changes.length > 0
                    ? <Note tone="neutral" title={`Změněno podle „${lastEdit.text}“:`}><ul className="change-list">{lastEdit.changes.map((c) => <li key={c}>{c}</li>)}</ul></Note>
                    : <Note tone="neutral" title={`„${lastEdit.text}“`}>Parametry zůstaly beze změny.</Note>}
                  <div className="row end"><Button variant="default" size="compact-sm" leftSection={<Undo2 size={13} />} onClick={undoEdit}>Vrátit zpět</Button></div>
                </div>
              )}
            </Panel>

            <Panel icon={Settings2} title="2. Firma a období">
              <div className="grid-fields">
                <TextInput label="Název firmy" value={scenario.company.name} onChange={(e) => { const name = e.currentTarget.value; update((s) => ({ ...s, company: { ...s.company, name } })) }} />
                <PeriodStart key={revision} value={scenario.period.start} onCommit={(start) => update((s) => ({ ...s, period: { ...s.period, start } }))} />
                <NumberInput label="Délka období (dny)" min={28} max={730} value={scenario.period.days} onChange={(v) => update((s) => ({ ...s, period: { ...s.period, days: Number(v) || 180 } }))} />
                <Select label="Obtížnost" allowDeselect={false} value={scenario.difficulty}
                  data={DIFFICULTY_OPTIONS}
                  onChange={(v) => v && update((s) => ({ ...s, difficulty: v as Scenario['difficulty'] }))} />
                <NumberInput label="Číslo náhody (seed)" value={scenario.seed} onChange={(v) => update((s) => ({ ...s, seed: Number(v) || 0 }))} />
                {COMPANY_FIELDS.map((f) => (
                  <NumberInput key={f.key} label={f.label} min={f.min} max={f.max} thousandSeparator=" " value={scenario.company[f.key]}
                    onChange={(v) => { if (typeof v === 'number') update((s) => ({ ...s, company: { ...s.company, [f.key]: Math.min(f.max, Math.max(f.min, v)) } })) }} />
                ))}
              </div>
              <p className="hint">Vyšší obtížnost znamená víc šumu v datech. Stejné číslo náhody dá pokaždé stejná data. Na každý region připadá aspoň jedna prodejna.</p>
            </Panel>

            <Panel icon={CalendarRange} title="3. Události" subtitle="Co se stane a kdy. Kliknutím na událost ji upravíte."
              actions={<Button variant="default" size="compact-sm" leftSection={<Plus size={14} />} onClick={addEvent}>Přidat událost</Button>}>
              {scenario.events.length > 0 ? <Timeline scenario={scenario} baseline={baseline.data} />
                : <p className="body-text">Žádná událost. Vznikne klidný svět, na kterém jde ověřit, že analýza nehlásí falešný poplach.</p>}
              {baseline.isError && <ErrorNote title="Seznam dodavatelů a regionů se nepodařilo načíst" error={baseline.error} onRetry={() => void baseline.refetch()} />}
              {broken.length > 0 && (
                <Note tone="amber" title="Některé události odkazují na něco, co ve firmě po změně velikosti není">
                  {broken.map((e) => <div key={e.event_id}>{EVENT_KINDS[e.type].label}: {entityLabel(e, baseline.data)}. Vyberte v události jiného dodavatele nebo region.</div>)}
                </Note>
              )}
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
              <Button loading={createPending} disabled={broken.length > 0 || edit.isPending || interpret.isPending} onClick={() => runCreate(scenario)} rightSection={<ArrowRight size={15} />}>Vytvořit data</Button>
            </div>
          </>
      )}
    </>
  )
}

/** Stejný svět? (firma, období, seed, obtížnost, události; text a ID scénáře nerozhodují) */
function sameScenario(a: Scenario, b: Scenario) {
  return sameJson([a.seed, a.difficulty, a.period, a.company, a.events], [b.seed, b.difficulty, b.period, b.company, b.events])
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
