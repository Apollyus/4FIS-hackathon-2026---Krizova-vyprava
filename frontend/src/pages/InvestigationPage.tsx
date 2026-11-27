// Vyšetřování – Tržby + body zlomu z investigate(), rozklad návštěvnost × konverze × košík, mechanismy, hypotézy, Odhalit pravdu.  Vlastník: David.  Zadání: docs/tasks/03_david_ui.md
import { Accordion, Alert, Badge, Button, Card, Group, Loader, SegmentedControl, SimpleGrid, Stack, Text, Title } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Area, CartesianGrid, ComposedChart, Legend, Line, LineChart, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '../api/client.ts'
import type { DecompRow, GroupBy, Row } from '../api/types.ts'
import { causeLabel, dateLabel, money, pct, thousands, weekly } from '../format.ts'
import { useRunState } from '../RunState.tsx'
import CustomCharts from '../components/CustomCharts.tsx'

export default function InvestigationPage() {
  const {runId}=useRunState()
  const [by,setBy]=useState<GroupBy>('category')
  const [revealed,setRevealed]=useState(false)
  const investigation=useQuery({queryKey:['investigate',runId],queryFn:()=>api.investigate(runId),enabled:!!runId})
  const decomposition=useQuery({queryKey:['decompose',runId,by],queryFn:()=>api.decompose(runId,by),enabled:!!runId})
  const truth=useQuery({queryKey:['truth',runId],queryFn:()=>api.truth(runId),enabled:!!runId&&revealed})
  // kampaně z dat (tabulka marketing_campaigns) – pozorovatelný údaj, ne skrytá pravda
  const campaigns=useQuery({queryKey:['tableRows',runId,'marketing_campaigns'],queryFn:()=>api.tableRows(runId,'marketing_campaigns',50,0),enabled:!!runId})
  const counterfactual=useQuery({queryKey:['counterfactual',runId],queryFn:()=>api.counterfactual(runId),enabled:!!runId&&revealed})
  if(!runId)return <Alert color="yellow">Vyberte běh v horní části aplikace.</Alert>
  const finding=investigation.data
  // Vlastní pohled je rychlý (~1 s), ukážeme ho hned; detailní rozbor čeká na investigate (~7 s)
  if(!finding)return <Stack><Title order={2}>Vyšetřování</Title><CustomCharts runId={runId}/>{investigation.isError?<Alert color="red">Analýzu se nepodařilo načíst: {investigation.error.message}</Alert>:<Group gap="xs"><Loader size="sm" aria-label="Načítám analýzu"/><Text size="sm" c="dimmed">Počítám detailní rozbor a hypotézy…</Text></Group>}</Stack>
  const groups=new Map<string,DecompRow[]>()
  for(const row of decomposition.data??[]){groups.set(row.period,[...(groups.get(row.period)??[]),row])}
  const series=[...groups.entries()].map(([period,rows])=>({period,label:dateLabel(period),revenue:rows.reduce((a,r)=>a+r.revenue,0),visitors:rows.reduce((a,r)=>a+r.visitors,0),conversion:rows.length?rows.reduce((a,r)=>a+r.conversion,0)/rows.length:0,avg_basket:rows.length?rows.reduce((a,r)=>a+r.avg_basket,0)/rows.length:0}))
  const groupNames=[...new Set((decomposition.data??[]).map(row=>row.group))]
  const groupedChart=[...new Set((decomposition.data??[]).map(row=>row.period))].sort().map(period=>{const item:Record<string,string|DecompRow|null>={period};groupNames.forEach(name=>{item[name]=decomposition.data?.find(row=>row.period===period&&row.group===name)??null});return item})
  const cfRows=weekly(counterfactual.data??[])
  const cfChartRows=cfRows.map(row=>({ ...row,lower:Math.min(row.revenue_actual,row.revenue_cf),gap:Math.abs(row.revenue_actual-row.revenue_cf) }))
  const actualTotal=cfRows.reduce((a,row)=>a+row.revenue_actual,0)
  const cfTotal=cfRows.reduce((a,row)=>a+row.revenue_cf,0)
  const impact=cfTotal>0?(cfTotal-actualTotal)/cfTotal*100:0
  const truthEvent=truth.data?.events.find(event=>event.role==='cause')
  const truthType=String(truthEvent?.type??'none')
  const truthEntity=String((truthEvent?.params as Record<string,unknown>|undefined)?.supplier_id??(truthEvent?.params as Record<string,unknown>|undefined)?.region_id??'')
  const detected=finding.hypotheses[0]
  const truthDate=String(truthEvent?.start_date??'')
  const detectedDate=finding.mechanisms.find(m=>m.group===detected?.entity)?.date??finding.localized.find(m=>m.group===detected?.entity)?.date??finding.symptom?.date??finding.localized[0]?.date
  const dateDifference=truthDate&&detectedDate?Math.round((Date.parse(detectedDate)-Date.parse(truthDate))/86400000):null
  const categories: {value:GroupBy;label:string}[]=[{value:'total',label:'Celkem'},{value:'region',label:'Region'},{value:'category',label:'Kategorie'},{value:'store',label:'Prodejna'}]
  const affected=new Set(finding.localized.map(x=>x.group))
  const mechanismKeys=[['stockout_share','Podíl vyprodaných položek podle dodavatele'],['delivery_delay','Průměrné zpoždění dodávek (dny)'],['competitor_price_index','Index cen konkurence (1 = stejné ceny)'],['complaints','Stížnosti podle důvodu']] as const
  return (
    <Stack>
      <Title order={2}>Vyšetřování</Title>
      <CustomCharts runId={runId}/>
      <Accordion variant="separated" defaultValue={null}><Accordion.Item value="detail"><Accordion.Control><Group gap="xs"><Title order={4}>Detailní rozbor</Title><Text size="sm" c="dimmed">tržby s detekovaným zlomem, rozklad návštěvnost × konverze × košík, stopy v datech</Text></Group></Accordion.Control><Accordion.Panel><Stack>
      {!decomposition.isError&&decomposition.isLoading&&<Loader/>}{decomposition.isError&&<Alert color="red">Rozklad se nepodařilo načíst: {decomposition.error.message}</Alert>}
      <Card withBorder><Stack><Group justify="space-between"><Title order={3}>Týdenní tržby</Title><Badge color="blue">Detekce z dat</Badge></Group>
        <ResponsiveContainer width="100%" height={280}><LineChart data={series}><CartesianGrid strokeDasharray="3 3"/><XAxis dataKey="label"/><YAxis width={80} tickFormatter={thousands}/><Tooltip formatter={(v)=>money(Number(v))}/>
          <Line dataKey="revenue" name="Tržby" stroke="#4263eb" strokeWidth={3} dot={false}/>
          {finding.symptom&&<ReferenceLine x={dateLabel(finding.symptom.date)} stroke="#f03e3e" strokeDasharray="5 4" label={{value:`Detekováno ${dateLabel(finding.symptom.date)}, ${finding.symptom.magnitude_pct}%`,fill:'#c92a2a',position:'insideTopRight'}}/>}
        </LineChart></ResponsiveContainer>
      </Stack></Card>
      <Card withBorder><Stack><Group justify="space-between"><Title order={3}>Rozklad tržeb</Title><SegmentedControl value={by} onChange={(value)=>setBy(value as GroupBy)} data={categories}/></Group>
        <Text size="sm" c="dimmed">Skupiny se zjištěným zlomem jsou modře zvýrazněné.</Text>
        {([['visitors','Návštěvnost'],['conversion','Konverze'],['avg_basket','Průměrný košík']] as const).map(([metric,title])=><Stack gap={4} key={metric}><Text fw={600} size="sm">{title}</Text><ResponsiveContainer width="100%" height={210}><LineChart data={groupedChart}><CartesianGrid strokeDasharray="3 3"/><XAxis dataKey="period" tickFormatter={dateLabel}/><YAxis/><Tooltip/><LineChartLines groups={groupNames} metric={metric} affected={affected}/></LineChart></ResponsiveContainer></Stack>)}
        <Text size="xs" c="dimmed">Zasažené skupiny: {[...affected].join(', ')||'nebyla určena'}</Text>
      </Stack></Card>
      <Title order={3}>Stopy v datech</Title>
      {mechanismKeys.map(([prefix,title])=>{const entries=Object.entries(finding.series).filter(([key])=>key.startsWith(`${prefix}|`));const chartData=entries[0]?.[1].map(point=>{const row:Record<string,string|number|null>={date:point.date};entries.forEach(([key,values])=>{row[key]=values.find(item=>item.date===point.date)?.value??null});return row})??[];return <Card withBorder key={prefix}><Stack><Title order={4}>{title}</Title>{entries.length===0?<Text c="dimmed">Pro tento běh nejsou k dispozici řady.</Text>:<ResponsiveContainer width="100%" height={220}><LineChart data={chartData}><CartesianGrid strokeDasharray="3 3"/><XAxis dataKey="date" type="category" allowDuplicatedCategory={false} tickFormatter={dateLabel}/><YAxis/><Tooltip/><Legend/>{campaignAreas(campaigns.data??[],chartData.map(r=>String(r.date))).map(c=><ReferenceArea key={c.key} x1={c.x1} x2={c.x2} fill="#adb5bd" fillOpacity={.18} label={c.label}/>)}{entries.map(([key],i)=><Line key={key} dataKey={key} name={key.split('|')[1]} stroke={['#4263eb','#12b886','#f08c00'][i%3]} dot={false}/>)}</LineChart></ResponsiveContainer>}</Stack></Card>})}
      </Stack></Accordion.Panel></Accordion.Item></Accordion>
      <Title order={3}>Hypotézy</Title>
      <SimpleGrid cols={{base:1,md:3}}>{finding.hypotheses.map(h=><Card withBorder key={`${h.cause}-${h.entity}`}><Stack><Group justify="space-between"><Text fw={700}>{causeLabel(h.cause)}</Text><Badge color={h.score>.7?'blue':'gray'}>{Math.round(h.score*100)} %</Badge></Group><Text>Entita: {h.entity??'neurčena'}</Text><Text fw={600}>Důkazy pro</Text>{h.support.map(x=><Text size="sm" key={x}>• {x}</Text>)}<Text fw={600}>Důkazy proti</Text>{h.against.map(x=><Text size="sm" key={x}>• {x}</Text>)}</Stack></Card>)}</SimpleGrid>
      <Accordion variant="separated"><Accordion.Item value="truth"><Accordion.Control><Group><Title order={4}>Odhalit pravdu světa</Title><Badge color="orange">Načte skrytou pravdu</Badge></Group></Accordion.Control><Accordion.Panel>
        {!revealed?<Button onClick={()=>setRevealed(true)}>Odhalit pravdu</Button>:truth.isLoading||counterfactual.isLoading?<Loader/>:truth.isError||counterfactual.isError?<Alert color="red">Pravdu se nepodařilo načíst: {truth.error?.message??counterfactual.error?.message}</Alert>:<Stack>
          <Alert color={truthType===detected?.cause&&(!truthEntity||truthEntity===detected?.entity)?'green':'orange'} title="Srovnání detekce s pravdou">Pravda: {causeLabel(truthType)}{truthEntity?` · ${truthEntity}`:''}. Detekce: {detected?causeLabel(detected.cause):'bez hypotézy'}{detected?.entity?` · ${detected.entity}`:''}. Začátek podle pravdy {truthDate?dateLabel(truthDate):'—'}, detekovaný zlom {detectedDate?dateLabel(detectedDate):'—'} ({dateDifference===null?'nelze určit':dateDifference===0?'stejný týden':`${Math.abs(dateDifference)} dní ${dateDifference>0?'později':'dříve'}`}).</Alert>
          <Text>Ve světě, který jsme vytvořili, způsobila událost pokles tržeb o {pct(impact)} % oproti stejnému světu bez události.</Text>
          <ResponsiveContainer width="100%" height={280}><ComposedChart data={cfChartRows}><CartesianGrid strokeDasharray="3 3"/><XAxis dataKey="date" tickFormatter={dateLabel}/><YAxis width={80} tickFormatter={thousands}/><Tooltip formatter={(v)=>money(Number(v))} labelFormatter={(l)=>`týden od ${dateLabel(String(l))}`}/><Legend/><Area dataKey="lower" stackId="impact" stroke="none" fill="transparent" legendType="none"/><Area dataKey="gap" stackId="impact" name="Rozdíl" fill="#d0ebff" stroke="none" fillOpacity={.75}/><Line dataKey="revenue_cf" name="Svět bez události" stroke="#74c0fc" dot={false}/><Line dataKey="revenue_actual" name="Skutečný běh" stroke="#4263eb" strokeWidth={2} dot={false}/></ComposedChart></ResponsiveContainer>
        </Stack>}
      </Accordion.Panel></Accordion.Item></Accordion>
    </Stack>
  )
}
function LineChartLines({groups,metric,affected}:{groups:string[];metric:'visitors'|'conversion'|'avg_basket';affected:Set<string>}) {
  return <>{groups.map((group)=><Line key={group} dataKey={`${group}.${metric}`} name={group} stroke={affected.has(group)?'#4263eb':'#adb5bd'} strokeWidth={affected.has(group)?3:1.5} dot={false} />)}</>
}

// Kampaň (start_date..end_date) -> šedá oblast na týdenní ose: od týdne, do kterého spadá začátek, po poslední týden před koncem.
function campaignAreas(rows:Row[],dates:string[]) {
  return rows.flatMap(row=>{
    const start=String(row.start_date??''),end=String(row.end_date??'')
    const x1=[...dates].reverse().find(d=>d<=start)??dates.find(d=>d>=start)
    const x2=[...dates].reverse().find(d=>d<=end)
    if(!x1||!x2||x2<x1)return []
    return [{key:String(row.campaign_id),x1,x2,label:`Kampaň${row.region_id?` ${row.region_id}`:''}`}]
  })
}

