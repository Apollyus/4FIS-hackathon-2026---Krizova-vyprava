// Lab – Změna parametru → nový běh → srovnání A/B + kontrafaktuál.  Vlastník: David.  Zadání: docs/tasks/03_david_ui.md
import { Alert, Button, Card, Group, Loader, NumberInput, Stack, Table, Text, Title } from '@mantine/core'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Area, CartesianGrid, ComposedChart, Legend, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '../api/client.ts'
import type { Scenario } from '../api/types.ts'
import { useRunState } from '../RunState.tsx'
import { dateLabel, money, pct, thousands, weekly } from '../format.ts'


export default function LabPage() {
  const {runId,compareRunId,setCompareRunId}=useRunState()
  const [scenario,setScenario]=useState<Scenario|null>(null)
  const queryClient=useQueryClient()
  const [parameter,setParameter]=useState(2)
  const original=useQuery({queryKey:['run',runId],queryFn:()=>api.run(runId),enabled:!!runId})
  useEffect(()=>{if(original.data){setScenario(structuredClone(original.data.scenario));const value=original.data.scenario.events.find(e=>e.type==='supplier_delay')?.params.max_delay_days;if(value!==undefined)setParameter(Number(value))}},[original.data])
  const create=useMutation({mutationFn:()=>api.createRun(scenario!),onSuccess:result=>{void queryClient.invalidateQueries({queryKey:['runs']});setCompareRunId(result.run_id)}})
  const compare=useQuery({queryKey:['compare',runId,compareRunId],queryFn:()=>api.compare(runId,compareRunId),enabled:!!runId&&!!compareRunId&&runId!==compareRunId})
  const cfA=useQuery({queryKey:['counterfactual',runId],queryFn:()=>api.counterfactual(runId),enabled:!!runId&&!!compareRunId&&runId!==compareRunId})
  const cfB=useQuery({queryKey:['counterfactual',compareRunId],queryFn:()=>api.counterfactual(compareRunId),enabled:!!runId&&!!compareRunId&&runId!==compareRunId})
  if(!runId)return <Alert color="yellow">Vyberte běh v horní části aplikace.</Alert>
  if(original.isError)return <Alert color="red">Scénář se nepodařilo načíst: {original.error.message}</Alert>
  if(!original.data)return <Loader aria-label="Načítám scénář"/>
  const event=scenario?.events.find(e=>e.type==='supplier_delay')
  const changed=!!event&&parameter!==Number(original.data.scenario.events.find(e=>e.type==='supplier_delay')?.params.max_delay_days)
  const updateParameter=(value:number)=>{setParameter(value);setScenario(current=>current?({...current,events:current.events.map(e=>e.event_id===event?.event_id?{...e,params:{...e.params,max_delay_days:value}}:e)}):current)}
  const chartData=(compare.data?.revenue??[]).map(row=>({period:row.period,a:row.a,b:row.b}))
  const weekA=weekly(cfA.data??[]),weekB=weekly(cfB.data??[])
  const cfData=weekA.map((a,index)=>{const b=weekB[index];return {date:a.date,actualA:a.revenue_actual,withoutA:a.revenue_cf,lowerA:Math.min(a.revenue_actual,a.revenue_cf),gapA:Math.abs(a.revenue_cf-a.revenue_actual),actualB:b?.revenue_actual??null,withoutB:b?.revenue_cf??null,lowerB:b?Math.min(b.revenue_actual,b.revenue_cf):null,gapB:b?Math.abs(b.revenue_cf-b.revenue_actual):null}})
  return (
    <Stack>
      <Title order={2}>Lab</Title>
      {!event?<Alert color="yellow">Vybraný scénář nemá událost dodavatelského zpoždění. Vyberte běh se supplier_delay pro tento experiment.</Alert>:<Card withBorder><Stack><Title order={3}>Experiment s dodáním</Title><Text>Zachováváme stejný seed a ostatní parametry běhu.</Text><NumberInput label="Maximální zpoždění (dny)" min={0} max={30} value={parameter} onChange={v=>updateParameter(Number(v)||0)}/>
        <Button loading={create.isPending} disabled={!changed} onClick={()=>create.mutate()}>Spustit znovu</Button>{create.isError&&<Alert color="red">Nový běh se nepodařilo vytvořit: {create.error.message}</Alert>}{create.data&&<Text>Nový běh: {create.data.run_id} · celkem {create.data.timings.total?.toFixed(2)??'—'} s</Text>}</Stack></Card>}
      {compareRunId===runId&&<Alert color="orange">Pro experiment je potřeba vytvořit druhý, odlišný běh. Stejný běh nelze porovnat sám se sebou.</Alert>}
      {!compareRunId&&event&&<Alert color="blue">Změňte parametr události a spusťte nový běh. Potom zde uvidíte porovnání obou běhů.</Alert>}
      {!!compareRunId&&compareRunId!==runId&&<>
        {compare.isLoading?<Loader/>:compare.isError?<Alert color="red">Porovnání se nepodařilo načíst: {compare.error.message}</Alert>:compare.data&&<>
          <Card withBorder><Stack><Group justify="space-between"><Title order={3}>Metriky A/B</Title><Text size="sm">A: {runId} · B: {compareRunId}</Text></Group><Table.ScrollContainer minWidth={500}><Table striped><Table.Thead><Table.Tr><Table.Th>Metrika</Table.Th><Table.Th>A</Table.Th><Table.Th>B</Table.Th><Table.Th>Rozdíl</Table.Th><Table.Th>%</Table.Th></Table.Tr></Table.Thead><Table.Tbody>{compare.data.metrics.map(metric=><Table.Tr key={metric.name}><Table.Td>{metric.name}</Table.Td><Table.Td>{metric.a.toLocaleString('cs-CZ')}</Table.Td><Table.Td>{metric.b.toLocaleString('cs-CZ')}</Table.Td><Table.Td>{metric.diff.toLocaleString('cs-CZ')}</Table.Td><Table.Td>{pct(metric.diff_pct)} %</Table.Td></Table.Tr>)}</Table.Tbody></Table></Table.ScrollContainer>
            <ResponsiveContainer width="100%" height={300}><ComposedChart data={chartData}><CartesianGrid strokeDasharray="3 3"/><XAxis dataKey="period" tickFormatter={dateLabel}/><YAxis width={80} tickFormatter={thousands}/><Tooltip formatter={v=>money(Number(v))}/><Line dataKey="a" name="Běh A" stroke="#4263eb" strokeWidth={2} dot={false}/><Line dataKey="b" name="Běh B" stroke="#12b886" strokeWidth={2} dot={false}/></ComposedChart></ResponsiveContainer>
          </Stack></Card>
          <Card withBorder><Stack><Title order={3}>Kontrafaktuál obou běhů</Title>{cfA.isLoading||cfB.isLoading?<Loader/>:cfA.isError||cfB.isError?<Alert color="red">Kontrafaktuální řady se nepodařilo načíst: {cfA.error?.message??cfB.error?.message}</Alert>:<ResponsiveContainer width="100%" height={300}><ComposedChart data={cfData}><CartesianGrid strokeDasharray="3 3"/><XAxis dataKey="date" tickFormatter={dateLabel}/><YAxis width={80} tickFormatter={thousands}/><Tooltip formatter={v=>money(Number(v))} labelFormatter={l=>`týden od ${dateLabel(String(l))}`}/><Legend/><Area dataKey="lowerA" stackId="impactA" stroke="none" fill="transparent" legendType="none"/><Area dataKey="gapA" stackId="impactA" name="Rozdíl A" fill="#d0ebff" stroke="none"/><Line dataKey="withoutA" name="A: svět bez události" stroke="#74c0fc" dot={false}/><Line dataKey="actualA" name="A: skutečnost" stroke="#4263eb" dot={false}/><Area dataKey="lowerB" stackId="impactB" stroke="none" fill="transparent" legendType="none"/><Area dataKey="gapB" stackId="impactB" name="Rozdíl B" fill="#d3f9d8" stroke="none"/><Line dataKey="withoutB" name="B: svět bez události" stroke="#8ce99a" dot={false}/><Line dataKey="actualB" name="B: skutečnost" stroke="#12b886" dot={false}/></ComposedChart></ResponsiveContainer>}</Stack></Card>
          <Alert color="blue">Stejná náhoda v obou bězích → rozdíl je jen efekt změny parametru.</Alert>
        </>}
      </>}
    </Stack>
  )
}
