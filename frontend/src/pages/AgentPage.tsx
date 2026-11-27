// Agent – MCP detektiv naslepo: log volání, závěr, skóre (SHOULD).  Vlastník: David.  Zadání: docs/tasks/03_david_ui.md
// Slepé runy B1..B4 (scripts/make_blind_set.py -> runs/blind/) z GET /api/blind; ID mají tvar "blind/B1-…".
import { Accordion, Alert, Badge, Button, Card, Group, Loader, SimpleGrid, Stack, Table, Text, Title } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '../api/client.ts'

const CAUSE_LABEL: Record<string, string> = {
  supplier_delay: 'Zpoždění dodavatele', competitor_price_war: 'Cenová válka konkurence',
  marketing_campaign: 'Marketingová kampaň', none: 'Nic mimořádného', other: 'Jiná příčina',
}

export default function AgentPage() {
  const blindRuns = useQuery({ queryKey: ['blind'], queryFn: api.blind })
  const [picked, setPicked] = useState('')
  const [revealed, setRevealed] = useState(false)
  const selected = picked || blindRuns.data?.[0]?.run_id || ''
  const agent = useQuery({ queryKey: ['agent', selected], queryFn: () => api.agent(selected), enabled: !!selected })
  const truth = useQuery({ queryKey: ['agentTruth', selected], queryFn: () => api.truth(selected), enabled: revealed && !!selected })

  if (blindRuns.isError) return <Alert color="red" title="Slepé scénáře se nepodařilo načíst">{blindRuns.error.message}</Alert>
  if (!blindRuns.data) return <Stack><Title order={2}>Agent</Title><Loader aria-label="Načítám slepé scénáře" /></Stack>
  if (blindRuns.data.length === 0) return (
    <Stack><Title order={2}>Agent</Title>
      <Alert color="yellow" title="Slepé scénáře zatím neexistují">Vygenerujte je příkazem <code>python scripts/make_blind_set.py</code> a nechte nad nimi běžet agenta přes MCP.</Alert>
    </Stack>
  )
  const pick = (id: string) => { setPicked(id); setRevealed(false) }
  const cause = (truth.data?.events.find(e => e.role === 'cause')?.type as string | undefined) ?? 'none'
  return (
    <Stack>
      <Title order={2}>Agent</Title>
      <Text>AI agent dostal přes MCP {blindRuns.data.length} datasety naslepo (včetně „nic se nestalo“) a hledal příčinu. Pravdu nevidí.</Text>
      <Table.ScrollContainer minWidth={500}><Table striped highlightOnHover>
        <Table.Thead><Table.Tr><Table.Th>Scénář</Table.Th><Table.Th>Stav agenta</Table.Th><Table.Th /></Table.Tr></Table.Thead>
        <Table.Tbody>{blindRuns.data.map(run => (
          <Table.Tr key={run.run_id} onClick={() => pick(run.run_id)} style={{ cursor: 'pointer', fontWeight: run.run_id === selected ? 700 : 400 }}>
            <Table.Td>Scénář {run.scenario_id}</Table.Td>
            <Table.Td>{run.has_answer ? <Badge color="blue">Odpověď k dispozici</Badge> : <Badge color="gray">Agent zatím neběžel</Badge>}</Table.Td>
            <Table.Td>{run.run_id === selected ? 'Zobrazeno' : 'Zobrazit'}</Table.Td>
          </Table.Tr>
        ))}</Table.Tbody>
      </Table></Table.ScrollContainer>
      {agent.isError ? <Alert color="red">Výsledek agenta není dostupný: {agent.error.message}</Alert> : !agent.data ? <Loader /> : <>
        <Card withBorder><Stack>
          <Group justify="space-between"><Title order={3}>Odpověď agenta</Title>{agent.data.score && <Badge size="lg" color="blue">Skóre {agent.data.score.total}/100</Badge>}</Group>
          {agent.data.answer
            ? <Text component="pre" style={{ whiteSpace: 'pre-wrap', fontFamily: 'inherit' }}>{JSON.stringify(agent.data.answer, null, 2)}</Text>
            : <Text c="dimmed">Agent nad tímto scénářem zatím neběžel.</Text>}
        </Stack></Card>
        {agent.data.score && <SimpleGrid cols={{ base: 2, md: 5 }}>{Object.entries(agent.data.score.breakdown).map(([name, value]) => <Card withBorder key={name}><Text size="sm">{name}</Text><Text fw={700}>{value}</Text></Card>)}</SimpleGrid>}
        {agent.data.score && <Card withBorder><Title order={4}>Hodnocení</Title>{agent.data.score.notes.map(note => <Text key={note} size="sm">• {note}</Text>)}</Card>}
        <Accordion variant="separated"><Accordion.Item value="log"><Accordion.Control>Log SQL nástrojů ({agent.data.log.length})</Accordion.Control><Accordion.Panel><Stack>
          {agent.data.log.length === 0 && <Text c="dimmed">Žádná volání.</Text>}
          {agent.data.log.map((item, index) => <Card withBorder key={`${item.ts}-${index}`}><Text size="xs" c="dimmed">{item.ts} · {item.tool}</Text><Text component="pre" style={{ whiteSpace: 'pre-wrap' }}>{JSON.stringify(item.args, null, 2)}</Text><Text>{item.result_preview}</Text></Card>)}
        </Stack></Accordion.Panel></Accordion.Item></Accordion>
        {!revealed ? <Button variant="light" onClick={() => setRevealed(true)}>Odkrýt správnou odpověď</Button>
          : truth.isError ? <Alert color="red">Pravdu se nepodařilo načíst: {truth.error.message}</Alert>
          : !truth.data ? <Loader />
          : <Alert color="orange" title="Skrytá pravda">
              Příčina: <b>{CAUSE_LABEL[cause] ?? cause}</b>
              {truth.data.events.filter(e => e.role === 'cause').map(e => <Text key={String(e.event_id)} size="sm">{String(e.event_id)}: {CAUSE_LABEL[String(e.type)] ?? String(e.type)} · {JSON.stringify(e.params)} · od {String(e.start_date ?? '—')}</Text>)}
            </Alert>}
      </>}
    </Stack>
  )
}
