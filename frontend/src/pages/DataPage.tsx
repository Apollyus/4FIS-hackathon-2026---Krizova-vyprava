// Data – kontroly konzistence, prohlížeč tabulek a ER diagram (React Flow).  Vlastník: David.  Zadání: docs/tasks/03_david_ui.md
import { Accordion, Button, Pagination, Table, Tabs } from '@mantine/core'
import { useMutation, useQuery } from '@tanstack/react-query'
import { Background, Controls, Handle, Position, ReactFlow, type Edge, type Node, type NodeProps } from '@xyflow/react'
import { Database, Download, Network, ShieldAlert, ShieldCheck, Table2, Waypoints } from 'lucide-react'
import { useCallback, useMemo, useState } from 'react'
import { api } from '../api/client.ts'
import { worldApi, worldRunId } from '../api/world.ts'
import type { Row, SchemaTable, TableInfo } from '../api/types.ts'
import DataMap from '../components/map/DataMap.tsx'
import { Empty, ErrorNote, Loading, Note, PageHeader, Panel, Tag } from '../components/ui.tsx'
import { decimal, integer } from '../format.ts'
import { useRunState } from '../RunState.tsx'

const PAGE_SIZE = 25
const CSV_LIMIT = 20000 // API vrací nejvýš 1000 řádků na dotaz, celé miliony by se stahovaly desítky minut

const LAYERS: { key: SchemaTable['layer']; label: string; color: string }[] = [
  { key: 'dim', label: 'Číselníky', color: 'var(--series-1)' },
  { key: 'master', label: 'Kmenová data', color: 'var(--series-3)' },
  { key: 'event', label: 'Události', color: 'var(--series-2)' },
  { key: 'derived', label: 'Odvozené', color: 'var(--series-7)' },
]

const TABLE_NAME: Record<string, string> = {
  regions: 'Regiony', categories: 'Kategorie', stores: 'Prodejny', suppliers: 'Dodavatelé', products: 'Produkty', customers: 'Zákazníci',
  store_visits_daily: 'Návštěvnost po dnech', inventory_daily: 'Zásoby po dnech', purchase_orders: 'Objednávky', deliveries: 'Dodávky',
  transactions: 'Účtenky', transaction_items: 'Položky účtenek', complaints: 'Stížnosti', competitor_price_checks: 'Ceny konkurence',
  marketing_campaigns: 'Reklamní kampaně', price_changes: 'Naše slevy a zdražení', supplier_invoices: 'Faktury dodavatelů', nps_surveys: 'Průzkumy spokojenosti',
}
const tableName = (id: string) => TABLE_NAME[id] ?? id

// Svět z jiného oboru (?run=world:<id>) má vlastní tabulky a schéma; stránka je stejná, jen data jdou z /api/world.
type Source = {
  run: () => Promise<{ meta: { timings: Record<string, number> }; checks: { name: string; passed: boolean; detail: string }[] }>
  tables: () => Promise<(TableInfo & { label?: string | null })[]>
  schema: () => Promise<Record<string, SchemaTable>>
  tableRows: (table: string, limit: number, offset: number) => Promise<Row[]>
  exportAll: () => Promise<Blob>
}
function dataSource(runId: string): Source {
  const world = worldRunId(runId)
  if (world) return {
    run: () => worldApi.run(world), tables: () => worldApi.tables(world), schema: () => worldApi.schema(world),
    tableRows: (table, limit, offset) => worldApi.rows(world, table, limit, offset), exportAll: () => worldApi.exportAll(world),
  }
  return {
    run: () => api.run(runId), tables: () => api.tables(runId), schema: api.schema,
    tableRows: (table, limit, offset) => api.tableRows(runId, table, limit, offset), exportAll: () => api.exportAll(runId),
  }
}

type TableNodeData = { id: string; spec: SchemaTable; label: string }

function TableNode({ data }: NodeProps<Node<TableNodeData>>) {
  const { id, spec, label } = data
  const keys = Object.keys(spec.columns).filter((column) => spec.pk.includes(column) || column in spec.fks)
  const rest = Object.keys(spec.columns).length - keys.length
  const color = LAYERS.find((layer) => layer.key === spec.layer)?.color
  return (
    <div style={{ width: 210, background: 'var(--bg-card)', border: '1px solid var(--border-strong)', borderTop: `3px solid ${color}`, borderRadius: 8, padding: '8px 10px', cursor: 'pointer' }}>
      <Handle type="target" position={Position.Left} />
      <div style={{ fontSize: 14, fontWeight: 600 }}>{label}</div>
      <div className="hint" style={{ marginBottom: 4 }}>{id}</div>
      {keys.map((column) => (
        <div key={column} style={{ fontSize: 12, fontWeight: spec.pk.includes(column) ? 600 : 400 }}>
          {column} <span className="hint">{spec.pk.includes(column) ? 'klíč' : 'odkaz'}</span>
        </div>
      ))}
      {rest > 0 && <div className="hint">a dalších sloupců: {rest}</div>}
      <Handle type="source" position={Position.Right} />
    </div>
  )
}
const nodeTypes = { table: TableNode }

function Schema({ schema, onOpen, label }: { schema: Record<string, SchemaTable>; onOpen: (table: string) => void; label: (id: string) => string }) {
  const nodes = useMemo<Node<TableNodeData>[]>(() => {
    // sloupce podle vrstvy; nejvýš 4 tabulky pod sebou, aby se diagram vešel čitelně na obrazovku
    const ROWS = 4, COL_W = 260, ROW_H = 160
    const out: Node<TableNodeData>[] = []
    let column = 0
    for (const layer of LAYERS) {
      const inLayer = Object.entries(schema).filter(([, spec]) => spec.layer === layer.key)
      inLayer.forEach(([id, spec], i) => out.push({ id, type: 'table', data: { id, spec, label: label(id) }, position: { x: (column + Math.floor(i / ROWS)) * COL_W, y: (i % ROWS) * ROW_H } }))
      column += Math.max(1, Math.ceil(inLayer.length / ROWS))
    }
    return out
  }, [schema, label])
  const edges = useMemo<Edge[]>(() => Object.entries(schema).flatMap(([table, spec]) => Object.entries(spec.fks).map(([column, ref]) => ({
    id: `${table}-${column}`, source: ref.split('.')[0], target: table, style: { stroke: 'var(--series-muted)' },
  }))), [schema])
  return (
    <Panel icon={Network} title="Jak spolu tabulky souvisejí" subtitle="Kolečkem přiblížíte, tažením posunete. Kliknutím na tabulku otevřete její řádky.">
      <div className="legend">{LAYERS.map((layer) => <span key={layer.key}><i className="dot" style={{ background: layer.color }} />{layer.label}</span>)}</div>
      <div style={{ height: 640 }}>
        <ReactFlow nodes={nodes} edges={edges} nodeTypes={nodeTypes} fitView fitViewOptions={{ padding: 0.04 }} minZoom={0.25}
          nodesConnectable={false} onNodeClick={(_, node) => onOpen(node.id)}>
          <Background /><Controls showInteractive={false} />
        </ReactFlow>
      </div>
    </Panel>
  )
}

function saveFile(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = name
  link.click()
  URL.revokeObjectURL(url)
}

function ExportAll({ runId, source }: { runId: string; source: Source }) {
  const download = useMutation({ mutationFn: source.exportAll, onSuccess: (blob) => saveFile(blob, `${runId}-csv.zip`) })
  return (
    <div className="stack tight">
      <Button fullWidth leftSection={<Download size={14} />} loading={download.isPending} onClick={() => download.mutate()}>Stáhnout vše v CSV</Button>
      {download.isPending && <p className="hint">Balím všechny tabulky, napoprvé to může trvat minutu.</p>}
      {download.isError && <ErrorNote title="Export se nepodařil" error={download.error} />}
    </div>
  )
}

const csvCell = (value: unknown) => {
  const text = String(value ?? '')
  return /[",\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text
}

function Preview({ runId, table, info, schema, source, label }: { runId: string; table: string; info?: TableInfo; schema?: SchemaTable; source: Source; label: string }) {
  const [page, setPage] = useState(1)
  const rows = useQuery({ queryKey: ['tableRows', runId, table, PAGE_SIZE, page], queryFn: () => source.tableRows(table, PAGE_SIZE, (page - 1) * PAGE_SIZE) })
  const count = info?.rows ?? 0
  const download = useMutation({
    mutationFn: async () => {
      const all: Row[] = []
      for (let offset = 0; offset < Math.min(count, CSV_LIMIT); offset += 1000) all.push(...await source.tableRows(table, 1000, offset))
      const columns = Object.keys(all[0] ?? {})
      const csv = [columns.join(','), ...all.map((row) => columns.map((column) => csvCell(row[column])).join(','))].join('\r\n')
      // BOM, aby Excel poznal UTF-8 a nerozbil češtinu
      saveFile(new Blob(['\uFEFF', csv], { type: 'text/csv;charset=utf-8' }), `${table}.csv`)
    },
  })
  const columns = Object.keys(rows.data?.[0] ?? {})
  const numeric = (column: string) => /INT|REAL/i.test(schema?.columns[column] ?? '')
  return (
    <Panel icon={Table2} title={label} subtitle={`${table}, ${integer(count)} řádků`}
      actions={<Button variant="default" size="compact-sm" leftSection={<Download size={13} />} loading={download.isPending} disabled={!count} onClick={() => download.mutate()}>
        {count > CSV_LIMIT ? `CSV: prvních ${integer(CSV_LIMIT)} řádků` : 'Stáhnout CSV'}
      </Button>}>
      {download.isError && <ErrorNote title="CSV se nepodařilo stáhnout" error={download.error} />}
      {rows.isError ? <ErrorNote title="Řádky se nepodařilo načíst" error={rows.error} onRetry={() => void rows.refetch()} />
        : !rows.data ? <p className="hint">Načítám řádky…</p>
        : rows.data.length === 0 ? <p className="hint">Tabulka neobsahuje žádné řádky.</p>
        : (
          <Table.ScrollContainer minWidth={420}>
            <Table className="data-table" highlightOnHover>
              <Table.Thead><Table.Tr>{columns.map((c) => <Table.Th key={c} className={numeric(c) ? 'num' : ''}>{c}</Table.Th>)}</Table.Tr></Table.Thead>
              <Table.Tbody>{rows.data.map((row, i) => <Table.Tr key={i}>{columns.map((c) => <Table.Td key={c} className={numeric(c) ? 'num' : ''}>{String(row[c] ?? '')}</Table.Td>)}</Table.Tr>)}</Table.Tbody>
            </Table>
          </Table.ScrollContainer>
        )}
      {count > PAGE_SIZE && <div className="row end"><Pagination size="sm" total={Math.ceil(count / PAGE_SIZE)} value={page} onChange={setPage} /></div>}
    </Panel>
  )
}

export default function DataPage() {
  const { runId } = useRunState()
  const [tab, setTab] = useState<string | null>('tables')
  const world = !!worldRunId(runId)
  const source = useMemo(() => dataSource(runId), [runId])
  const schema = useQuery({ queryKey: world ? ['schema', runId] : ['schema'], queryFn: source.schema })
  // svět má jiný tvar odpovědi než api.run, nesmí sdílet klíč ['run', id] se Scénářem, Labem a Agentem
  const run = useQuery({ queryKey: world ? ['world-run-data', runId] : ['run', runId], queryFn: source.run, enabled: !!runId })
  const tables = useQuery({ queryKey: ['tables', runId], queryFn: source.tables, enabled: !!runId })
  const [picked, setSelected] = useState<string | null>(null)
  // síť prodejen začíná zásobami, svět z jiného oboru první tabulkou událostí
  const selected = picked ?? (world ? tables.data?.find((t) => t.layer === 'event')?.name ?? tables.data?.[0]?.name ?? '' : 'inventory_daily')
  const label = useCallback((id: string) => tables.data?.find((t) => t.name === id)?.label ?? tableName(id), [tables.data])
  if (!runId) return <Empty icon={Database} title="Není vybraný žádný běh">Vyberte dataset v horní liště.</Empty>

  const checks = run.data?.checks ?? []
  const passed = checks.filter((check) => check.passed).length
  const allPassed = checks.length > 0 && passed === checks.length
  const totalRows = (tables.data ?? []).reduce((sum, table) => sum + table.rows, 0)
  const seconds = run.data?.meta.timings.total
  const open = (table: string) => { setSelected(table); setTab('tables') }

  return (
    <>
      <PageHeader icon={Database} title="Data" subtitle="Vygenerovaný dataset firmy. Nejdřív ověření, že tabulky do sebe sedí, potom jejich obsah.">
        <div className="row">
          {tables.data && <><Tag>{tables.data.length} tabulek</Tag><Tag>{integer(totalRows)} řádků</Tag></>}
          {seconds !== undefined && <Tag>vytvořeno za {decimal(seconds, 1)} s</Tag>}
        </div>
      </PageHeader>

      {run.isError ? <ErrorNote title="Běh se nepodařilo načíst" error={run.error} onRetry={() => void run.refetch()} />
        : !run.data ? <Loading title="Načítám kontroly" />
        : (
          <Panel icon={allPassed ? ShieldCheck : ShieldAlert} title={`Prošlo ${passed} z ${checks.length} kontrol konzistence`}
            subtitle={allPassed ? (world ? 'Klíče, odkazy, období, časy i vzorce si navzájem odpovídají.' : 'Sklady, účtenky, dodávky i ceny si navzájem odpovídají.') : 'Některé kontroly neprošly, podrobnosti najdete níže.'}>
            {!allPassed && <Note tone="red" title="Neprošlo">{checks.filter((c) => !c.passed).map((c) => c.name).join(', ')}</Note>}
            <Accordion variant="default" chevronPosition="left">
              <Accordion.Item value="checks">
                <Accordion.Control><span className="body-text">Zobrazit jednotlivé kontroly</span></Accordion.Control>
                <Accordion.Panel>
                  <div className="stack tight">{checks.map((check) => (
                    <div className="row" key={check.name}><Tag tone={check.passed ? 'green' : 'red'}>{check.passed ? 'v pořádku' : 'chyba'}</Tag><b className="body-text">{check.name}</b><span className="hint">{check.detail}</span></div>
                  ))}</div>
                </Accordion.Panel>
              </Accordion.Item>
            </Accordion>
          </Panel>
        )}

      <Tabs value={tab} onChange={setTab} keepMounted={false}>
        <Tabs.List mb="sm">
          <Tabs.Tab value="tables" leftSection={<Table2 size={14} />}>Tabulky</Tabs.Tab>
          <Tabs.Tab value="schema" leftSection={<Network size={14} />}>Schéma</Tabs.Tab>
          {!world && <Tabs.Tab value="map" leftSection={<Waypoints size={14} />}>Mapa</Tabs.Tab>}
        </Tabs.List>
        <Tabs.Panel value="tables">
          {tables.isError ? <ErrorNote title="Seznam tabulek se nepodařilo načíst" error={tables.error} onRetry={() => void tables.refetch()} />
            : !tables.data ? <Loading title="Načítám tabulky" />
            : (
              <div className="master-detail">
                <div className="stack">
                <ExportAll runId={runId} source={source} />
                <nav className="panel" aria-label="Seznam tabulek" style={{ padding: 8, gap: 2 }}>
                  {LAYERS.map((layer) => {
                    const inLayer = tables.data.filter((table) => table.layer === layer.key)
                    if (!inLayer.length) return null
                    return (
                      <div key={layer.key}>
                        <h3 className="section-title" style={{ padding: '8px 10px 4px' }}>{layer.label}</h3>
                        {inLayer.map((table) => (
                          <button type="button" key={table.name} className="list-item" aria-current={selected === table.name} onClick={() => setSelected(table.name)}>
                            <span>{label(table.name)}</span><small>{integer(table.rows)}</small>
                          </button>
                        ))}
                      </div>
                    )
                  })}
                </nav>
                </div>
                <Preview key={selected} runId={runId} table={selected} info={tables.data.find((t) => t.name === selected)} schema={schema.data?.[selected]} source={source} label={label(selected)} />
              </div>
            )}
        </Tabs.Panel>
        <Tabs.Panel value="schema">
          {schema.isError ? <ErrorNote title="Schéma se nepodařilo načíst" error={schema.error} onRetry={() => void schema.refetch()} />
            : !schema.data ? <Loading title="Načítám schéma" />
            : <Schema schema={schema.data} onOpen={open} label={label} />}
        </Tabs.Panel>
        <Tabs.Panel value="map">
          <DataMap runId={runId} onOpenTable={open} />
        </Tabs.Panel>
      </Tabs>
    </>
  )
}
