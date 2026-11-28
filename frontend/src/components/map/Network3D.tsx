// Prostorová síť: rozložení spočítá d3-force-3d, kreslí se na plátno s perspektivou. Tažení otáčí, kolečko přibližuje.
import { forceCenter, forceLink, forceManyBody, forceSimulation, forceCollide } from 'd3-force-3d'
import { useEffect, useMemo, useRef, useState } from 'react'
import type { DataGraph, GraphNode } from '../../api/types.ts'
import { colorOf, MAP_BACKGROUND, neighbours, typeLabel, valueText } from './model.ts'

type Placed = GraphNode & { x: number; y: number; z: number; radius: number; color: string }
type Drawn = { node: Placed; sx: number; sy: number; scale: number; depth: number }

const SIZE: Record<GraphNode['type'], [number, number]> = {
  region: [13, 6], category: [10, 7], supplier: [8, 5], store: [5, 4], product: [2.5, 4.5],
}
const LINKS = {
  product_category: { distance: 34, strength: 0.75, alpha: 0.2 },
  product_supplier: { distance: 90, strength: 0.12, alpha: 0.07 },
  store_region: { distance: 40, strength: 0.9, alpha: 0.35 },
  store_category: { distance: 190, strength: 0.012, alpha: 0 }, // 96 čar by síť zahltilo; ukážou se u vybraného uzlu
  region_category: { distance: 170, strength: 0.03, alpha: 0.1 }, // svět z jiného oboru: pobočka – kategorie
}
const FOCAL = 1300 // vzdálenost kamery; větší = slabší perspektiva
const START = { yaw: 0.6, pitch: -0.25, zoom: 1 }

function layout(graph: DataGraph): Placed[] {
  const color = colorOf(graph)
  const largest = new Map<string, number>()
  for (const n of graph.nodes) largest.set(n.type, Math.max(largest.get(n.type) ?? 1, n.revenue))
  const nodes = graph.nodes.map((n) => {
    const [base, extra] = SIZE[n.type]
    return { ...n, x: undefined, y: undefined, z: undefined, radius: base + extra * Math.sqrt(n.revenue / largest.get(n.type)!), color: color(n) }
  }) as unknown as Placed[]
  // simulace běží naráz a je deterministická: stejná data = stejná mapa
  const simulation = forceSimulation(nodes, 3)
    .force('link', forceLink(graph.links.map((l) => ({ ...l }))).id((n: Placed) => n.id)
      .distance((l: { type: keyof typeof LINKS }) => LINKS[l.type].distance)
      .strength((l: { type: keyof typeof LINKS }) => LINKS[l.type].strength))
    .force('charge', forceManyBody().strength((n: Placed) => (n.type === 'product' ? -45 : -260)))
    .force('collide', forceCollide((n: Placed) => n.radius + 3))
    .force('center', forceCenter())
    .stop()
  simulation.tick(320)
  return nodes
}

export default function Network3D({ graph, selected, onSelect }: { graph: DataGraph; selected: string; onSelect: (id: string) => void }) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const nodes = useMemo(() => layout(graph), [graph])
  const near = useMemo(() => neighbours(graph), [graph])
  const view = useRef({ ...START })
  const drawn = useRef<Drawn[]>([])
  const [hover, setHover] = useState<{ node: Placed; x: number; y: number } | null>(null)
  const state = useRef({ selected, hover: '', spinning: !window.matchMedia('(prefers-reduced-motion: reduce)').matches, dirty: true })
  state.current.selected = selected
  state.current.hover = hover?.node.id ?? ''

  useEffect(() => { state.current.dirty = true }, [selected, hover, nodes])

  useEffect(() => {
    const element = canvas.current!
    const context = element.getContext('2d')!
    const extent = Math.max(...nodes.map((n) => Math.hypot(n.x, n.y, n.z)), 1)
    let frame = 0

    const draw = () => {
      const { width, height } = element.getBoundingClientRect()
      const ratio = window.devicePixelRatio || 1
      if (element.width !== Math.round(width * ratio) || element.height !== Math.round(height * ratio)) {
        element.width = Math.round(width * ratio)
        element.height = Math.round(height * ratio)
      }
      context.setTransform(ratio, 0, 0, ratio, 0, 0)
      context.fillStyle = MAP_BACKGROUND
      context.fillRect(0, 0, width, height)
      const { yaw, pitch, zoom } = view.current
      // uzel ve vzdálenosti r od středu se při žádném natočení nepromítne dál než r·F/√(F²−r²) – tak se vejde vždy
      const reach = Math.min(extent, FOCAL * 0.9)
      const fit = ((Math.max(60, Math.min(width, height) / 2 - 22) * Math.sqrt(FOCAL ** 2 - reach ** 2)) / (FOCAL * extent)) * zoom
      const projected = new Map<string, Drawn>()
      for (const node of nodes) {
        const x1 = node.x * Math.cos(yaw) + node.z * Math.sin(yaw)
        const z1 = -node.x * Math.sin(yaw) + node.z * Math.cos(yaw)
        const y1 = node.y * Math.cos(pitch) - z1 * Math.sin(pitch)
        const depth = node.y * Math.sin(pitch) + z1 * Math.cos(pitch)
        const perspective = FOCAL / (FOCAL + depth)
        projected.set(node.id, { node, depth, scale: perspective * fit, sx: width / 2 + x1 * perspective * fit, sy: height / 2 + y1 * perspective * fit })
      }
      const focus = state.current.hover || state.current.selected
      const lit = focus ? new Set([focus, ...(near.get(focus) ?? []).map((n) => n.id)]) : null

      context.lineWidth = 1
      for (const link of graph.links) {
        const a = projected.get(link.source)!, b = projected.get(link.target)!
        const active = focus !== '' && (link.source === focus || link.target === focus)
        const alpha = active ? 0.85 : lit ? LINKS[link.type].alpha * 0.25 : LINKS[link.type].alpha
        if (alpha < 0.01) continue
        context.strokeStyle = active ? `rgba(255,255,255,${alpha})` : `rgba(160,178,208,${alpha})`
        context.beginPath()
        context.moveTo(a.sx, a.sy)
        context.lineTo(b.sx, b.sy)
        context.stroke()
      }

      const order = [...projected.values()].sort((a, b) => b.depth - a.depth)
      for (const item of order) {
        const { node, sx, sy, scale, depth } = item
        const radius = Math.max(1.2, node.radius * scale)
        // vzdálenější uzly jsou tmavší, což dává dojem hloubky
        const fade = Math.min(1, Math.max(0.45, 0.8 - depth / (extent * 3)))
        context.globalAlpha = lit && !lit.has(node.id) ? 0.13 : fade
        const shine = context.createRadialGradient(sx - radius * 0.35, sy - radius * 0.35, radius * 0.1, sx, sy, radius)
        shine.addColorStop(0, '#ffffff')
        shine.addColorStop(0.28, node.color)
        shine.addColorStop(1, node.color)
        context.fillStyle = shine
        context.beginPath()
        if (node.type === 'store') context.roundRect(sx - radius, sy - radius, radius * 2, radius * 2, radius * 0.35)
        else if (node.type === 'supplier') {
          context.moveTo(sx, sy - radius * 1.25); context.lineTo(sx + radius * 1.25, sy)
          context.lineTo(sx, sy + radius * 1.25); context.lineTo(sx - radius * 1.25, sy); context.closePath()
        } else context.arc(sx, sy, radius, 0, Math.PI * 2)
        context.fill()
        if (node.type === 'region' || node.id === state.current.selected) {
          context.strokeStyle = node.id === state.current.selected ? '#ffffff' : 'rgba(242,245,250,0.5)'
          context.lineWidth = node.id === state.current.selected ? 2.5 : 1.5
          context.beginPath(); context.arc(sx, sy, radius + 4, 0, Math.PI * 2); context.stroke()
          context.lineWidth = 1
        }
      }

      // popisky: velké celky vždy, ostatní jen u zvýrazněných
      context.textAlign = 'center'
      context.font = '600 11px -apple-system, "Segoe UI", sans-serif'
      for (const { node, sx, sy, scale } of order) {
        const major = node.type === 'region' || node.type === 'category' || node.type === 'supplier'
        if (lit ? !lit.has(node.id) || (node.type === 'product' && node.id !== focus) : !major) continue
        context.globalAlpha = 0.95
        context.lineWidth = 3
        context.strokeStyle = MAP_BACKGROUND
        const y = sy + node.radius * scale + 13
        context.strokeText(node.name, sx, y)
        context.fillStyle = '#e6ecf7'
        context.fillText(node.name, sx, y)
        context.lineWidth = 1
      }
      context.globalAlpha = 1
      drawn.current = order
    }

    const loop = () => {
      if (state.current.spinning && !state.current.hover && !state.current.selected) {
        view.current.yaw += 0.0016
        state.current.dirty = true
      }
      if (state.current.dirty) {
        state.current.dirty = false
        draw()
      }
      frame = requestAnimationFrame(loop)
    }
    draw()
    frame = requestAnimationFrame(loop)
    const resize = new ResizeObserver(() => { state.current.dirty = true })
    resize.observe(element)
    // kolečko přibližuje mapu, ne stránku (proto nepasivní posluchač)
    const wheel = (event: WheelEvent) => {
      event.preventDefault()
      view.current.zoom = Math.min(4, Math.max(0.4, view.current.zoom * Math.exp(-event.deltaY * 0.0012)))
      state.current.dirty = true
    }
    element.addEventListener('wheel', wheel, { passive: false })
    return () => { cancelAnimationFrame(frame); resize.disconnect(); element.removeEventListener('wheel', wheel) }
  }, [graph, nodes, near])

  const drag = useRef<{ x: number; y: number; moved: number } | null>(null)
  const point = (event: React.PointerEvent) => {
    const box = canvas.current!.getBoundingClientRect()
    return { x: event.clientX - box.left, y: event.clientY - box.top }
  }
  const hit = (x: number, y: number) => [...drawn.current].reverse()
    .find((d) => Math.hypot(d.sx - x, d.sy - y) <= Math.max(7, d.node.radius * d.scale + 3))

  return (
    <div className="map-stage">
      <canvas ref={canvas} role="img" aria-label="Prostorová síť regionů, prodejen, kategorií, produktů a dodavatelů. Podrobnosti zobrazíte výběrem v poli nad mapou."
        style={{ cursor: hover ? 'pointer' : 'grab' }}
        onPointerDown={(event) => { drag.current = { ...point(event), moved: 0 }; event.currentTarget.setPointerCapture(event.pointerId) }}
        onPointerMove={(event) => {
          const at = point(event)
          if (drag.current) {
            const dx = at.x - drag.current.x, dy = at.y - drag.current.y
            drag.current = { ...at, moved: drag.current.moved + Math.abs(dx) + Math.abs(dy) }
            if (drag.current.moved > 4) {
              state.current.spinning = false
              view.current.yaw += dx * 0.006
              view.current.pitch = Math.min(1.4, Math.max(-1.4, view.current.pitch + dy * 0.006))
              state.current.dirty = true
              setHover(null)
            }
            return
          }
          const found = hit(at.x, at.y)
          setHover(found ? { node: found.node, ...at } : null)
        }}
        onPointerUp={(event) => {
          const clicked = drag.current && drag.current.moved <= 4
          drag.current = null
          if (clicked) { const at = point(event); onSelect(hit(at.x, at.y)?.node.id ?? '') }
        }}
        onPointerLeave={() => setHover(null)}
        onDoubleClick={() => { view.current = { ...START }; state.current.dirty = true }} />
      {hover && (
        <div className="map-tooltip" style={{ left: hover.x + 14, top: hover.y + 14 }}>
          <b>{hover.node.name}</b>
          <span>{typeLabel(graph, hover.node.type)}, {valueText(graph, hover.node.revenue)}</span>
        </div>
      )}
      <div className="map-help">Tažením otáčíte, kolečkem přibližujete, kliknutím vyberete. Dvojklik vrátí výchozí pohled.</div>
    </div>
  )
}
