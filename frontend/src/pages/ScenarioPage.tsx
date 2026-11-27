// Scénář – Text příběhu → AI interpretace (status) → editovatelné parametry + časová osa → Generovat.  Vlastník: David.  Zadání: docs/tasks/03_david_ui.md
import { Alert, Badge, Button, Card, Group, Loader, NumberInput, Select, Slider, Stack, Text, TextInput, Textarea, Title } from '@mantine/core'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState, type ChangeEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api/client.ts'
import type { Scenario, ScenarioEvent } from '../api/types.ts'
import { useRunState } from '../RunState.tsx'

export default function ScenarioPage() {
  const navigate = useNavigate()
  const { setRunId } = useRunState()
  const examples = useQuery({ queryKey: ['examples'], queryFn: api.examples })
  const queryClient=useQueryClient()
  const [scenario, setScenario] = useState<Scenario | null>(null)
  const [dateDrafts, setDateDrafts] = useState<Record<string, string>>({})
  const [story, setStory] = useState('Od března dodavatel SUP03 dodává se zpožděním a v kategoriích CAT01 a CAT02 dochází zboží.')
  const baseline = useQuery({ queryKey: ['baseline', scenario?.seed, scenario?.company], queryFn: () => api.baseline(scenario!), enabled: !!scenario })
  const interpret = useMutation({ mutationFn: () => api.interpret(story, scenario ?? undefined), onSuccess: setScenario })
  const [quickText, setQuickText] = useState('Síť 20 prodejen v 5 regionech, data za rok 2025. Od května začne dodavatel mléčných výrobků postupně dodávat pozdě, až o 8 dní. Zároveň běží reklamní kampaň.')
  const quick = useMutation({ mutationFn: () => api.story(quickText), onSuccess: (res) => { setScenario(res.scenario); void queryClient.invalidateQueries({queryKey:['runs']}); setRunId(res.run.run_id); navigate(`/investigation?run=${encodeURIComponent(res.run.run_id)}`) } })
  const create = useMutation({ mutationFn: () => api.createRun(scenario!), onSuccess: (run) => { void queryClient.invalidateQueries({queryKey:['runs']}); setRunId(run.run_id); navigate(`/data?run=${encodeURIComponent(run.run_id)}`) } })
  useEffect(() => { if (!scenario && examples.data?.length) setScenario(examples.data[0]) }, [examples.data, scenario])
  const update = (change: (current: Scenario) => Scenario) => setScenario((current) => current ? change(current) : current)
  const addEvent = () => update((s) => ({ ...s, events: [...s.events, { event_id:`E${s.events.length+1}`, type:'supplier_delay', role:'cause', start_day:59, ramp_days:7, duration_days:null, params:{supplier_id:'SUP03',max_delay_days:6} }] }))
  const updateEvent = (index: number, change: (event: ScenarioEvent) => ScenarioEvent) => update((s) => ({ ...s, events:s.events.map((event,i)=>i===index?change(event):event) }))
  if (examples.isError) return <Alert color="red" title="Scénáře se nepodařilo načíst">{examples.error.message}</Alert>
  if (!examples.data || !scenario) return <Stack><Title order={2}>Scénář</Title><Loader aria-label="Načítám scénáře" /></Stack>
  const statusColor = scenario.interpretation.status === 'supported' ? 'green' : scenario.interpretation.status === 'partial' ? 'orange' : 'red'
  const statusLabel = scenario.interpretation.status === 'supported' ? 'podporováno' : scenario.interpretation.status === 'partial' ? 'částečně' : 'nepodporováno'
  const periodStart = Date.parse(`${scenario.period.start}T00:00:00Z`)
  const dayDate = (day:number) => Number.isFinite(periodStart) ? new Date(periodStart + day*86400000).toISOString().slice(0,10) : ''
  // začátek události jako offset dne, oříznutý do období (scénář vyžaduje 0 <= start_day < days)
  const dateDay = (date:string) => Math.min(scenario.period.days-1, Math.max(0, Math.round((Date.parse(`${date}T00:00:00Z`)-periodStart)/86400000)))
  const dateInput = (key:string, committed:string, commit:(value:string)=>void) => ({
    value: dateDrafts[key] ?? committed,
    onChange: (e: ChangeEvent<HTMLInputElement>) => { const v=e.currentTarget.value; setDateDrafts(d=>({...d,[key]:v})); if(isValidDate(v)) commit(v) },
    onBlur: () => setDateDrafts(d=>{ const next={...d}; delete next[key]; return next }),
    error: dateDrafts[key]!==undefined && !isValidDate(dateDrafts[key]) ? 'Zadejte platné datum (rok 2000–2100)' : undefined,
  })
  return (
    <Stack>
      <Title order={2}>Scénář</Title>
      <Card withBorder bg="blue.0"><Stack>
        <Title order={3}>Vytvořit data z pár vět</Title>
        <Text size="sm" c="dimmed">Popiš firmu (počet prodejen, regionů, období) a co se v ní stalo. Zbytek doplníme a rovnou vygenerujeme celý dataset.</Text>
        <Textarea aria-label="Pár vět o firmě a příběhu" minRows={3} autosize value={quickText} onChange={(e)=>setQuickText(e.currentTarget.value)} />
        <Group justify="space-between">
          <Text size="xs" c="dimmed">Trvá 10–40 s podle velikosti firmy a délky období (simulace, kontrafaktuál, kontroly). Stejný text podruhé = okamžitě z cache.</Text>
          <Button size="md" loading={quick.isPending} disabled={!quickText.trim()} onClick={()=>quick.mutate()}>Vytvořit data</Button>
        </Group>
        {quick.isError && <Alert color="red" title="Data se nepodařilo vytvořit">{quick.error.message}</Alert>}
      </Stack></Card>
      <Text fw={600} mt="sm">Nebo krok po kroku: interpretace → úprava parametrů → generování</Text>
      <Textarea label="Příběh firmy" minRows={3} value={story} onChange={(e)=>setStory(e.currentTarget.value)} />
      <Group>
        <Select label="Vzorový příběh" placeholder="Vyberte příklad" data={examples.data.map((s)=>({value:s.scenario_id,label:s.scenario_id==='no_event'?'Nic se nestalo':s.scenario_id==='price_war'?'Cenová válka':s.scenario_id==='combo'?'Kombinace':'Dodavatelské zpoždění'}))}
          value={scenario.scenario_id} onChange={(id)=>{const selected=examples.data.find((s)=>s.scenario_id===id); if(selected){setScenario(structuredClone(selected));setStory(selected.interpretation.source_text || (id==='no_event'?'Nic se nestalo.':`Událost ${selected.events[0]?.type ?? ''} od března.`))}}} />
        <Button mt="xl" loading={interpret.isPending} onClick={()=>interpret.mutate()}>Interpretovat</Button>
      </Group>
      {interpret.isError && <Alert color="red">{interpret.error.message}</Alert>}
      <Alert color={statusColor} title={<Group gap="xs">Interpretace <Badge color={statusColor}>{statusLabel}</Badge></Group>}>
        {scenario.interpretation.notes.join(' ') || 'Interpretace připravena.'}{scenario.interpretation.unsupported_parts.length>0 && <Text mt="xs">Nepodporované části: {scenario.interpretation.unsupported_parts.join(', ')}</Text>}
      </Alert>
      <Card withBorder><Stack>
        <Title order={3}>Parametry běhu</Title>
        <Group grow><TextInput label="Firma" value={scenario.company.name} onChange={(e)=>update(s=>({...s,company:{...s.company,name:e.currentTarget.value}}))}/><TextInput label="Začátek období" type="date" {...dateInput('period', scenario.period.start, v=>update(s=>({...s,period:{...s.period,start:v}})))}/><NumberInput label="Délka období (dny)" min={28} max={730} value={scenario.period.days} onChange={(v)=>update(s=>({...s,period:{...s.period,days:Number(v)||180}}))}/></Group>
        <Group grow><Select label="Obtížnost" data={['easy','medium','hard']} value={scenario.difficulty} onChange={(v)=>v&&update(s=>({...s,difficulty:v as Scenario['difficulty']}))}/><NumberInput label="Seed" value={scenario.seed} onChange={(v)=>update(s=>({...s,seed:Number(v)||0}))}/></Group>
      </Stack></Card>
      <Group justify="space-between"><Title order={3}>Události</Title><Button variant="light" onClick={addEvent}>Přidat událost</Button></Group>
      {baseline.isError && <Alert color="red">Výběr entit se nepodařilo načíst: {baseline.error.message}</Alert>}
      {scenario.events.map((event,index)=>{
        const param = event.type==='supplier_delay' ? 'max_delay_days' : event.type==='competitor_price_war' ? 'price_cut_pct' : 'traffic_uplift_pct'
        const entityKey = event.type==='supplier_delay'?'supplier_id':event.type==='competitor_price_war'?'region_id':'region_id'
        const ALL='__all__'
        const entities = event.type==='supplier_delay' ? baseline.data?.suppliers.map(x=>({value:x.supplier_id,label:`${x.supplier_id} · ${x.name}`})) : [...(event.type==='marketing_campaign'?[{value:ALL,label:'Celá síť'}]:[]),...(baseline.data?.regions.map(x=>({value:x.region_id,label:`${x.region_id} · ${x.name}`}))??[])]
        const currentValue = Number(event.params[param] ?? 6)
        const eventEnd = Math.min(100,((event.start_day+(event.duration_days ?? scenario.period.days))/scenario.period.days)*100)
        return <Card withBorder key={event.event_id}><Stack>
          <Group justify="space-between"><Text fw={700}>{event.event_id}</Text><Button color="red" variant="subtle" onClick={()=>update(s=>({...s,events:s.events.filter((_,i)=>i!==index)}))}>Odebrat</Button></Group>
          <Group grow><Select label="Typ události" data={[{value:'supplier_delay',label:'Zpoždění dodavatele'},{value:'competitor_price_war',label:'Cenová válka'},{value:'marketing_campaign',label:'Marketingová kampaň'}]} value={event.type} onChange={(v)=>v&&updateEvent(index,e=>({...e,type:v as ScenarioEvent['type'],params:(v==='supplier_delay'?{supplier_id:'SUP03',max_delay_days:6}:v==='competitor_price_war'?{region_id:'REG2',price_cut_pct:15}:{traffic_uplift_pct:12,region_id:null}) as ScenarioEvent['params']}))}/>
            <Select label="Entita" data={entities ?? []} value={event.params[entityKey]==null&&event.type==='marketing_campaign'?ALL:String(event.params[entityKey] ?? '')} onChange={(v)=>v&&updateEvent(index,e=>({...e,params:{...e.params,[entityKey]:v===ALL?null:v}}))}/>
            <TextInput label="Začátek" type="date" {...dateInput(`event-${event.event_id}`, dayDate(event.start_day), v=>updateEvent(index,x=>({...x,start_day:dateDay(v)})))}/></Group>
          <Group grow><NumberInput label="Náběh (dny)" min={0} value={event.ramp_days} onChange={(v)=>updateEvent(index,e=>({...e,ramp_days:Number(v)||0}))}/><NumberInput label="Trvání (dny, 0 = do konce)" min={0} value={event.duration_days ?? 0} onChange={(v)=>updateEvent(index,e=>({...e,duration_days:Number(v)>0?Number(v):null}))}/><Text fw={600}>{param}: {currentValue}</Text></Group>
          <Slider label="Síla události" min={0} max={event.type==='supplier_delay'?14:40} value={currentValue} onChange={(v)=>updateEvent(index,e=>({...e,params:{...e.params,[param]:v}}))}/>
          <Select label="Role" data={[{value:'cause',label:'Příčina'},{value:'decoy',label:'Falešná stopa'}]} value={event.role} onChange={(v)=>v&&updateEvent(index,e=>({...e,role:v as ScenarioEvent['role']}))}/>
          <div aria-label="Časová osa událostí" style={{height:18,background:'#edf0f3',borderRadius:9,overflow:'hidden'}}><div style={{marginLeft:`${event.start_day/scenario.period.days*100}%`,width:`${Math.max(2,eventEnd-event.start_day/scenario.period.days*100)}%`,height:'100%',background:event.role==='decoy'?'#adb5bd':'#4c6ef5'}}/></div>
        </Stack></Card>
      })}
      {create.isError && <Alert color="red">Běh se nepodařilo vytvořit: {create.error.message}</Alert>}
      <Group justify="flex-end"><Button size="md" loading={create.isPending} onClick={()=>create.mutate()}>Generovat data</Button></Group>
      {create.data && <Text size="sm">Běh: {create.data.run_id} · {Object.entries(create.data.timings).map(([k,v])=>`${k} ${v.toFixed(2)} s`).join(' · ')}</Text>}
    </Stack>
  )
}

// Platné datum z <input type="date">: celé YYYY-MM-DD a rozumný rok (při psaní roku chodí i "0002-01-01").
function isValidDate(v: string) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(v)) return false
  const year = Number(v.slice(0, 4))
  return year >= 2000 && year <= 2100 && Number.isFinite(Date.parse(`${v}T00:00:00Z`))
}
