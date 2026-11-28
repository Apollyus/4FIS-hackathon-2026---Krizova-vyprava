// Kruhová mapa: dodavatelé → kategorie → regiony. Šířka stuhy = tržby, tečky = jednotlivé produkty.
import { chord, ribbon } from 'd3-chord'
import { arc } from 'd3-shape'
import { useMemo, useState } from 'react'
import type { DataGraph, GraphNode } from '../../api/types.ts'
import { colorOf, MAP_BACKGROUND, typeLabel, valueText } from './model.ts'

const R = 250        // poloměr oblouků
const BAND = 12

type Flow = { a: string; b: string; revenue: number; category: string }

/** Toky mezi skupinami: dodavatel–kategorie ze součtu produktů, kategorie–region ze součtu prodejen. */
function flows(graph: DataGraph): Flow[] {
  const regionOf = new Map(graph.links.filter((l) => l.type === 'store_region').map((l) => [l.source, l.target]))
  const supplierOf = new Map(graph.links.filter((l) => l.type === 'product_supplier').map((l) => [l.source, l.target]))
  const sums = new Map<string, Flow>()
  const add = (a: string, b: string, category: string, revenue: number) => {
    const key = `${a}|${b}`
    const flow = sums.get(key) ?? { a, b, category, revenue: 0 }
    flow.revenue += revenue
    sums.set(key, flow)
  }
  for (const link of graph.links) {
    // svět z jiného oboru nemusí mít dodavatele: produkt bez dodavatele do kruhu nepřispívá
    if (link.type === 'product_category' && supplierOf.has(link.source)) add(supplierOf.get(link.source)!, link.target, link.target, link.revenue)
    if (link.type === 'store_category') add(link.target, regionOf.get(link.source)!, link.target, link.revenue)
    if (link.type === 'region_category') add(link.target, link.source, link.target, link.revenue)   // svět: pobočka – kategorie přímo
  }
  return [...sums.values()]
}

const polar = (angle: number, radius: number) => [Math.sin(angle) * radius, -Math.cos(angle) * radius]

const LABEL_GAP = 15

/** Pozice popisků kolem kruhu; na každé straně drží mezi sousedy aspoň LABEL_GAP, aby se nepřekrývaly. */
function labelPositions(groups: readonly { index: number; startAngle: number; endAngle: number }[]) {
  const labels = groups.map((group) => {
    const middle = (group.startAngle + group.endAngle) / 2
    const [x, y] = polar(middle, R + 14)
    return { index: group.index, x, y, right: middle < Math.PI }
  })
  for (const right of [true, false]) {
    const side = labels.filter((label) => label.right === right).sort((a, b) => a.y - b.y)
    // odshora dolů odtlačit dolů, potom odspodu zpět, aby nic nevyjelo z plátna
    for (let i = 1; i < side.length; i++) side[i].y = Math.max(side[i].y, side[i - 1].y + LABEL_GAP)
    const bottom = R + 40
    for (let i = side.length - 1; i >= 0; i--) side[i].y = Math.min(side[i].y, i === side.length - 1 ? bottom : side[i + 1].y - LABEL_GAP)
    // posunutý popisek zůstane vně kruhu
    for (const label of side) {
      const outside = Math.sqrt(Math.max(0, (R + 14) ** 2 - label.y ** 2))
      label.x = right ? Math.max(label.x, outside, 8) : Math.min(label.x, -outside, -8)
    }
  }
  return new Map(labels.map((label) => [label.index, label]))
}

export default function ChordMap({ graph, selected, onSelect }: { graph: DataGraph; selected: string; onSelect: (id: string) => void }) {
  const [hover, setHover] = useState('')
  const layout = useMemo(() => {
    const order: GraphNode['type'][] = ['supplier', 'category', 'region']
    const ring = order.flatMap((type) => graph.nodes.filter((n) => n.type === type))
    const index = new Map(ring.map((n, i) => [n.id, i]))
    const matrix = ring.map(() => ring.map(() => 0))
    for (const flow of flows(graph)) {
      const a = index.get(flow.a)!, b = index.get(flow.b)!
      matrix[a][b] = flow.revenue
      matrix[b][a] = flow.revenue
    }
    return { ring, chords: chord().padAngle(0.025)(matrix) }
  }, [graph])
  const color = useMemo(() => colorOf(graph), [graph])
  const labels = useMemo(() => labelPositions(layout.chords.groups), [layout])
  const arcPath = arc<{ startAngle: number; endAngle: number }>().innerRadius(R - BAND).outerRadius(R).cornerRadius(3)
  const ribbonPath = ribbon().radius(R - BAND - 22) as unknown as (d: unknown) => string

  // produkt nebo prodejna nemá v kruhu vlastní oblouk – zvýrazní se jejich kategorie
  const chosen = graph.nodes.find((n) => n.id === selected)
  const focus = hover || (chosen && ['supplier', 'category', 'region'].includes(chosen.type) ? chosen.id : chosen?.category ?? '')
  const focusNode = graph.nodes.find((n) => n.id === focus)
  const touches = (i: number) => layout.ring[i].id === focus
  const products = useMemo(() => {
    const out = new Map<string, GraphNode[]>()
    for (const n of graph.nodes) if (n.type === 'product') out.set(n.category!, [...(out.get(n.category!) ?? []), n])
    return out
  }, [graph])

  return (
    <div className="map-stage">
      <svg viewBox="-420 -310 840 620" role="img" aria-label="Kruhová mapa toků tržeb mezi dodavateli, kategoriemi a regiony" onClick={() => onSelect('')}>
        <rect x={-420} y={-310} width={840} height={620} fill={MAP_BACKGROUND} />
        {layout.chords.map((link) => {
          const category = [link.source.index, link.target.index].map((i) => layout.ring[i]).find((n) => n.type === 'category')!
          const active = !focus || touches(link.source.index) || touches(link.target.index)
          return <path key={`${link.source.index}-${link.target.index}`} d={ribbonPath(link)} fill={color(category)}
            fillOpacity={active ? (focus ? 0.62 : 0.3) : 0.04} stroke="none" style={{ transition: 'fill-opacity 0.15s ease' }} />
        })}
        {layout.chords.groups.map((group) => {
          const node = layout.ring[group.index]
          const { x, y, right } = labels.get(group.index)!
          const own = products.get(node.id) ?? []
          return (
            <g key={node.id} style={{ cursor: 'pointer' }} opacity={!focus || focus === node.id ? 1 : 0.45}
              onMouseEnter={() => setHover(node.id)} onMouseLeave={() => setHover('')}
              onClick={(event) => { event.stopPropagation(); onSelect(node.id) }}>
              <path d={arcPath(group) ?? ''} fill={color(node)} />
              {own.map((product, i) => {
                const angle = group.startAngle + ((i + 0.5) / own.length) * (group.endAngle - group.startAngle)
                const [px, py] = polar(angle, R - BAND - 6 - (i % 3) * 5)
                return <circle key={product.id} cx={px} cy={py} r={2.2} fill={color(node)}><title>{product.name}</title></circle>
              })}
              <text x={x} y={y} textAnchor={right ? 'start' : 'end'} dominantBaseline="middle" fill="#e6ecf7" fontSize={11.5} fontWeight={600}>{node.name}</text>
            </g>
          )
        })}
        {focusNode && (
          <g pointerEvents="none">
            <circle r={78} fill={MAP_BACKGROUND} fillOpacity={0.86} />
            <text textAnchor="middle" y={-14} fill="#9fb0c9" fontSize={11}>{typeLabel(graph, focusNode.type)}</text>
            <text textAnchor="middle" y={6} fill="#ffffff" fontSize={13} fontWeight={600}>{focusNode.name.length > 22 ? `${focusNode.name.slice(0, 21)}…` : focusNode.name}</text>
            <text textAnchor="middle" y={26} fill="#e6ecf7" fontSize={12}>{valueText(graph, focusNode.revenue)}</text>
          </g>
        )}
      </svg>
      <div className="map-help">{graph.labels
        ? `${typeLabel(graph, 'category')} dole, ${typeLabel(graph, 'region').toLowerCase()} nahoře. Šířka stuhy odpovídá metrice ${(graph.metric ?? '').toLowerCase()}, tečky jsou ${typeLabel(graph, 'product').toLowerCase()}.`
        : 'Dodavatelé vpravo nahoře, kategorie dole, regiony vlevo nahoře. Šířka stuhy odpovídá tržbám, tečky jsou produkty.'}</div>
    </div>
  )
}
