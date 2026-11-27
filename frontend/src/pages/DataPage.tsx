// Data – 13/13 kontrol, ER diagram (React Flow), seznam tabulek, náhled řádků.  Vlastník: David.  Zadání: docs/tasks/03_david_ui.md
import { Accordion, Alert, Badge, Button, Card, Group, Loader, Pagination, Select, Stack, Table, Text, Title } from '@mantine/core'
import { Background, Controls, Handle, Position, ReactFlow, type Edge, type Node, type NodeProps } from '@xyflow/react'
import { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api } from '../api/client.ts'
import type { Row, SchemaTable } from '../api/types.ts'
import { useRunState } from '../RunState.tsx'

type TableNodeData = { title: string; spec: SchemaTable }
function TableNode({ data }: NodeProps<Node<TableNodeData>>) {
  return <><Handle type="target" position={Position.Left}/><Card withBorder padding="xs" w={220} shadow="sm"><Text fw={700} size="sm">{data.title}</Text>{Object.entries(data.spec.columns).map(([name,type])=><Text key={name} size="xs" fw={data.spec.pk.includes(name)?700:400}>{data.spec.pk.includes(name)?'🔑 ':''}{name}: {type}</Text>)}</Card><Handle type="source" position={Position.Right}/></>
}
const nodeTypes = { table: TableNode }
const layerLabel: Record<SchemaTable['layer'],string> = {dim:'Číselníky',master:'Kmenová data',event:'Události',derived:'Odvozené'}
const layerColor: Record<SchemaTable['layer'],string> = {dim:'#e7f5ff',master:'#e6fcf5',event:'#fff4e6',derived:'#f3f0ff'}

export default function DataPage() {
  const { runId } = useRunState()
  const [selected, setSelected] = useState('inventory_daily')
  const [page, setPage] = useState(1)
  const schema = useQuery({queryKey:['schema'],queryFn:api.schema})
  const run = useQuery({queryKey:['run',runId],queryFn:()=>api.run(runId),enabled:!!runId})
  const tables = useQuery({queryKey:['tables',runId],queryFn:()=>api.tables(runId),enabled:!!runId})
  const rows = useQuery({queryKey:['tableRows',runId,selected,page],queryFn:()=>api.tableRows(runId,selected,25,(page-1)*25),enabled:!!runId})
  const nodes = useMemo<Node<TableNodeData>[]>(()=>{
    if(!schema.data)return []
    // sloupce podle vrstvy (číselníky | kmenová | události | odvozené); max 3 tabulky pod sebou,
    // jinak by vrstva událostí byla vysoký sloupec a fitView by diagram zmenšil k nečitelnosti
    const ROWS=3, COL_W=260, ROW_H=215
    const layers: SchemaTable['layer'][]=['dim','master','event','derived']
    const byLayer=layers.map(layer=>Object.entries(schema.data!).filter(([,spec])=>spec.layer===layer))
    const out: Node<TableNodeData>[]=[]
    let col=0
    byLayer.forEach(tablesInLayer=>{
      tablesInLayer.forEach(([name,spec],i)=>out.push({id:name,type:'table',position:{x:(col+Math.floor(i/ROWS))*COL_W,y:(i%ROWS)*ROW_H},data:{title:name,spec},style:{background:layerColor[spec.layer],border:`1px solid #ced4da`,borderRadius:8,width:230}}))
      col+=Math.max(1,Math.ceil(tablesInLayer.length/ROWS))+0.3
    })
    return out
  },[schema.data])
  const edges = useMemo<Edge[]>(()=>schema.data?Object.entries(schema.data).flatMap(([table,spec])=>Object.entries(spec.fks).map(([column,ref])=>({id:`${table}-${column}`,source:table,target:ref.split('.')[0],label:column,animated:false,style:{stroke:'#868e96'}}))):[],[schema.data])
  const downloadCsv = async () => {
    const all: Row[]=[]
    const count=tables.data?.find(t=>t.name===selected)?.rows ?? 0
    for(let offset=0;offset<count;offset+=500) all.push(...await api.tableRows(runId,selected,500,offset))
    const cols=Object.keys(all[0]??{})
    const csv=[cols.join(','),...all.map(row=>cols.map(col=>JSON.stringify(row[col]??'')).join(','))].join('\n')
    const url=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}));const link=document.createElement('a');link.href=url;link.download=`${selected}.csv`;link.click();URL.revokeObjectURL(url)
  }
  if(schema.isLoading)return <Stack><Title order={2}>Data</Title><Loader aria-label="Načítám schéma"/></Stack>
  if(schema.isError)return <Alert color="red">Schéma se nepodařilo načíst: {schema.error.message}</Alert>
  const passed=run.data?.checks.filter(check=>check.passed).length??0
  return (
    <Stack>
      <Title order={2}>Data</Title>
      {!runId ? <Alert color="yellow">Nejprve vyberte nebo vytvořte běh.</Alert> : run.isError ? <Alert color="red">{run.error.message}</Alert> : !run.data ? <Loader/> : <>
        <Alert color={passed===13&&run.data.checks.length===13?'green':'orange'} title={<Group><Badge color={passed===13&&run.data.checks.length===13?'green':'orange'} size="lg">{passed}/{run.data.checks.length} kontrol</Badge><Text>kontroly konzistence</Text></Group>}>
          {run.data.checks.length===13&&passed===13?'Všech 13 kontrol konzistence je v pořádku.':'Ne všechny kontroly prošly; výsledky zobrazuje seznam níže.'}
        </Alert>
        <Text size="sm" c="dimmed">Běh {run.data.meta.run_id} · celkem {run.data.meta.timings.total?.toFixed(2) ?? '—'} s</Text>
        <Accordion variant="separated"><Accordion.Item value="checks"><Accordion.Control>Výsledky kontrol</Accordion.Control><Accordion.Panel><Stack gap="xs">{run.data.checks.map(check=><Group key={check.name}><Badge color={check.passed?'green':'red'}>{check.passed?'OK':'CHYBA'}</Badge><Text fw={600}>{check.name}</Text><Text size="sm" c="dimmed">{check.detail}</Text></Group>)}</Stack></Accordion.Panel></Accordion.Item></Accordion>
        <Group gap="md">{(['dim','master','event','derived'] as const).map(layer=><Badge key={layer} style={{background:layerColor[layer],color:'#212529'}}>{layerLabel[layer]}</Badge>)}</Group>
        <Card withBorder h={560} p={0}><ReactFlow nodes={nodes} edges={edges} nodeTypes={nodeTypes} fitView minZoom={0.25} onNodeClick={(_,node)=>{setSelected(node.id);setPage(1)}}><Background/><Controls/></ReactFlow></Card>
        <Title order={3}>Tabulky</Title>
        {tables.isError?<Alert color="red">{tables.error.message}</Alert>:!tables.data?<Loader/>:<Table.ScrollContainer minWidth={520}><Table striped highlightOnHover><Table.Thead><Table.Tr><Table.Th>Tabulka</Table.Th><Table.Th>Vrstva</Table.Th><Table.Th>Řádků</Table.Th><Table.Th/></Table.Tr></Table.Thead><Table.Tbody>{tables.data.map(table=><Table.Tr key={table.name} onClick={()=>{setSelected(table.name);setPage(1)}} style={{cursor:'pointer'}}><Table.Td>{table.name}</Table.Td><Table.Td>{layerLabel[table.layer]}</Table.Td><Table.Td>{table.rows.toLocaleString('cs-CZ')}</Table.Td><Table.Td><Button size="xs" variant="light" onClick={(e)=>{e.stopPropagation();setSelected(table.name);setPage(1)}}>Náhled</Button></Table.Td></Table.Tr>)}</Table.Tbody></Table></Table.ScrollContainer>}
        <Card withBorder><Stack><Group justify="space-between"><Title order={4}>Náhled: {selected}</Title><Button variant="light" onClick={()=>void downloadCsv()}>Stáhnout CSV</Button></Group>
          {rows.isError?<Alert color="red">{rows.error.message}</Alert>:!rows.data?<Loader/>:rows.data.length===0?<Text c="dimmed">Tabulka neobsahuje řádky.</Text>:<Table.ScrollContainer minWidth={500}><Table striped><Table.Thead><Table.Tr>{Object.keys(rows.data[0]).map(key=><Table.Th key={key}>{key}</Table.Th>)}</Table.Tr></Table.Thead><Table.Tbody>{rows.data.map((row,i)=><Table.Tr key={i}>{Object.values(row).map((value,j)=><Table.Td key={j}>{String(value??'')}</Table.Td>)}</Table.Tr>)}</Table.Tbody></Table></Table.ScrollContainer>}
          <Group justify="space-between"><Select label="Tabulka" value={selected} onChange={(v)=>{if(v){setSelected(v);setPage(1)}}} data={(tables.data??[]).map(t=>({value:t.name,label:t.name}))}/><Pagination total={Math.max(1,Math.ceil((tables.data?.find(t=>t.name===selected)?.rows??0)/25))} value={page} onChange={setPage}/></Group>
        </Stack></Card>
      </>}
    </Stack>
  )
}
