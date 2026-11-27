// Agent – MCP detektiv naslepo: log volání, závěr, skóre (SHOULD).  Vlastník: David.  Zadání: docs/tasks/03_david_ui.md
import { Accordion, Alert, Badge, Button, Card, Group, Loader, Select, SimpleGrid, Stack, Table, Text, Title } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { api, USE_MOCK } from '../api/client.ts'
import { useRunState } from '../RunState.tsx'

export default function AgentPage() {
  const {runId}=useRunState()
  const runs=useQuery({queryKey:['runs'],queryFn:api.listRuns})
  const [blind,setBlind]=useState('')
  const [revealed,setRevealed]=useState(false)
  const selectedRun=USE_MOCK?(blind||'B1'):(blind||runId)
  const agent=useQuery({queryKey:['agent',selectedRun],queryFn:()=>api.agent(selectedRun),enabled:!!selectedRun})
  const truth=useQuery({queryKey:['agentTruth',selectedRun],queryFn:()=>api.truth(selectedRun),enabled:revealed&&!!selectedRun})
  if(runs.isLoading)return <Loader aria-label="Načítám běhy"/>
  if(runs.isError)return <Alert color="red">Seznam běhů se nepodařilo načíst: {runs.error.message}</Alert>
  const options=USE_MOCK?['B1','B2','B3','B4'].map(id=>({value:id,label:`Scénář ${id}`})):(runs.data??[]).map((run,index)=>({value:run.run_id,label:`Scénář B${index+1} · ${run.scenario_id}`}))
  return (
    <Stack>
      <Title order={2}>Agent</Title>
      <Text>Výsledky slepého testu agenta nad čtyřmi scénáři.</Text>
      <Table.ScrollContainer minWidth={500}><Table striped highlightOnHover><Table.Thead><Table.Tr><Table.Th>Scénář</Table.Th><Table.Th>Stav</Table.Th><Table.Th>Výsledek</Table.Th></Table.Tr></Table.Thead><Table.Tbody>{options.map((option,index)=><Table.Tr key={option.value} onClick={()=>{setBlind(USE_MOCK?option.value:option.value);setRevealed(false)}} style={{cursor:'pointer'}}><Table.Td>{option.label}</Table.Td><Table.Td><Badge color="blue">Dostupný</Badge></Table.Td><Table.Td>{index===0?'Otevřít detail':'Zobrazit'}</Table.Td></Table.Tr>)}</Table.Tbody></Table></Table.ScrollContainer>
      <Select label="Vybraný scénář" data={options} value={blind||options[0]?.value||null} onChange={value=>{if(value){setBlind(value);setRevealed(false)}}}/>
      {agent.isLoading?<Loader/>:agent.isError?<Alert color="red">Výsledek agenta není dostupný: {agent.error.message}</Alert>:agent.data&&<>
        <Card withBorder><Stack><Group justify="space-between"><Title order={3}>Odpověď agenta</Title>{agent.data.score&&<Badge size="lg" color="blue">Skóre {agent.data.score.total}/100</Badge>}</Group>
          {agent.data.answer?<Text component="pre" style={{whiteSpace:'pre-wrap',fontFamily:'inherit'}}>{JSON.stringify(agent.data.answer,null,2)}</Text>:<Text c="dimmed">Závěr agenta chybí.</Text>}
        </Stack></Card>
        {agent.data.score&&<SimpleGrid cols={{base:2,md:5}}>{Object.entries(agent.data.score.breakdown).map(([name,value])=><Card withBorder key={name}><Text size="sm">{name}</Text><Text fw={700}>{value}</Text></Card>)}</SimpleGrid>}
        {agent.data.score&&<Card withBorder><Title order={4}>Hodnocení</Title>{agent.data.score.notes.map(note=><Text key={note} size="sm">• {note}</Text>)}</Card>}
        <Accordion variant="separated"><Accordion.Item value="log"><Accordion.Control>Log SQL nástrojů ({agent.data.log.length})</Accordion.Control><Accordion.Panel><Stack>{agent.data.log.map((item,index)=><Card withBorder key={`${item.ts}-${index}`}><Text size="xs" c="dimmed">{item.ts} · {item.tool}</Text><Text component="pre" style={{whiteSpace:'pre-wrap'}}>{JSON.stringify(item.args,null,2)}</Text><Text>{item.result_preview}</Text></Card>)}</Stack></Accordion.Panel></Accordion.Item></Accordion>
        {!revealed?<Button variant="light" onClick={()=>setRevealed(true)}>Odkryt správnou odpověď</Button>:truth.isLoading?<Loader/>:truth.isError?<Alert color="red">Pravdu se nepodařilo načíst: {truth.error.message}</Alert>:<Alert color="orange" title="Ground truth · skrytá pravda">{JSON.stringify(truth.data?.events,null,2)}</Alert>}
      </>}
    </Stack>
  )
}
