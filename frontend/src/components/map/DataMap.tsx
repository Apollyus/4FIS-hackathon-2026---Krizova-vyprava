// Záložka Mapa na stránce Data: prostorová síť nebo kruh + detail vybraného uzlu.
import { Button, SegmentedControl, Select } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { Table2, Waypoints, X } from 'lucide-react'
import { useMemo, useState } from 'react'
import { api } from '../../api/client.ts'
import type { GraphNode } from '../../api/types.ts'
import { ErrorNote, Loading, Panel, Tag } from '../ui.tsx'
import ChordMap from './ChordMap.tsx'
import { colorOf, neighbours, REGION_COLOR, STORE_COLOR, SUPPLIER_COLOR, typeLabel, valueText } from './model.ts'
import Network3D from './Network3D.tsx'

const TABLE_OF: Record<GraphNode['type'], string> = { region: 'regions', store: 'stores', category: 'categories', supplier: 'suppliers', product: 'products' }
const ORDER: GraphNode['type'][] = ['region', 'store', 'category', 'supplier', 'product']

export default function DataMap({ runId, onOpenTable }: { runId: string; onOpenTable: (table: string) => void }) {
  const query = useQuery({ queryKey: ['graph', runId], queryFn: () => api.graph(runId) })
  const [view, setView] = useState('network')
  const [selected, setSelected] = useState('')
  const graph = query.data
  const near = useMemo(() => (graph ? neighbours(graph) : null), [graph])

  if (query.isError) return <ErrorNote title="Mapu se nepodařilo sestavit" error={query.error} onRetry={() => void query.refetch()} />
  if (!graph || !near) return <Loading title="Sestavuji mapu dat" text={runId.startsWith('world:') ? 'Sčítají se záznamy podle poboček a položek.' : 'Sčítají se tržby prodejen a produktů.'} />

  const byId = new Map(graph.nodes.map((n) => [n.id, n]))
  const color = colorOf(graph)
  const node = byId.get(selected)
  const related = node ? ORDER.map((type) => ({
    type,
    items: (near.get(node.id) ?? []).map((link) => ({ other: byId.get(link.id)!, revenue: link.revenue }))
      .filter((item) => item.other.type === type).sort((a, b) => b.revenue - a.revenue),
  })).filter((group) => group.items.length) : []

  return (
    <Panel icon={Waypoints} title="Mapa dat" subtitle={graph.labels
      ? `Jak spolu v tomto běhu souvisejí ${Object.values(graph.labels).map((l) => l?.toLowerCase()).join(', ')}. Čím větší prvek, tím vyšší ${(graph.metric ?? '').toLowerCase()}.`
      : 'Jak spolu v tomto běhu souvisejí regiony, prodejny, kategorie, produkty a dodavatelé. Čím větší prvek, tím vyšší tržby.'}
      actions={<SegmentedControl size="xs" value={view} onChange={setView} data={[{ value: 'network', label: 'Síť' }, { value: 'chord', label: 'Kruh' }]} />}>
      <div className="row between">
        <Select aria-label="Najít v mapě" placeholder="Najít v mapě (název)" searchable clearable w={{ base: '100%', sm: 320 }}
          value={selected || null} onChange={(id) => setSelected(id ?? '')} limit={60} nothingFoundMessage="Nic nenalezeno"
          data={ORDER.filter((type) => graph.nodes.some((n) => n.type === type)).map((type) => ({ group: typeLabel(graph, type), items: graph.nodes.filter((n) => n.type === type).map((n) => ({ value: n.id, label: `${n.name} (${n.id})` })) }))} />
        <div className="legend">
          {view === 'network' && <>
            {graph.nodes.some((n) => n.type === 'region') && <span><i className="map-key ring" style={{ borderColor: REGION_COLOR }} />{graph.labels ? typeLabel(graph, 'region') : 'Region'}</span>}
            {graph.nodes.some((n) => n.type === 'store') && <span><i className="map-key square" style={{ background: STORE_COLOR }} />Prodejna</span>}
            {graph.nodes.some((n) => n.type === 'supplier') && <span><i className="map-key diamond" style={{ background: SUPPLIER_COLOR }} />Dodavatel</span>}
          </>}
          {graph.nodes.filter((n) => n.type === 'category').map((n) => <span key={n.id}><i className="dot" style={{ background: color(n) }} />{n.name}</span>)}
        </div>
      </div>
      <div className={`map-layout ${node ? 'with-detail' : ''}`}>
        {view === 'network' ? <Network3D graph={graph} selected={selected} onSelect={setSelected} />
          : <ChordMap graph={graph} selected={selected} onSelect={setSelected} />}
        {node && (
          <aside className="map-detail" aria-label="Detail vybraného prvku">
            <div className="row between">
              <Tag tone="accent">{typeLabel(graph, node.type)}</Tag>
              <button type="button" className="pill" onClick={() => setSelected('')} aria-label="Zrušit výběr"><X size={13} aria-hidden />Zavřít</button>
            </div>
            <div><b className="body-text">{node.name}</b><div className="hint">{node.id}, {valueText(graph, node.revenue)}</div></div>
            {related.map((group) => (
              <div key={group.type}>
                <h3 className="section-title">{typeLabel(graph, group.type)}: {group.items.length}</h3>
                {group.items.slice(0, 8).map(({ other }) => (
                  <button type="button" key={other.id} className="list-item" onClick={() => setSelected(other.id)}>
                    <span><i className="dot" style={{ background: color(other), marginRight: 6 }} />{other.name}</span>
                  </button>
                ))}
                {group.items.length > 8 && <p className="hint">a dalších {group.items.length - 8}</p>}
              </div>
            ))}
            <Button variant="default" size="compact-sm" leftSection={<Table2 size={13} />} onClick={() => onOpenTable(graph.tables?.[node.type] ?? TABLE_OF[node.type])}>Otevřít tabulku</Button>
          </aside>
        )}
      </div>
    </Panel>
  )
}
