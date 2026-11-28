// Společné věci obou pohledů mapy: barvy na tmavém plátně, popisky typů a sousednost uzlů.
import type { DataGraph, GraphNode } from '../../api/types.ts'
import { integer, money } from '../../format.ts'

/** Mapa má v obou motivech tmavé pozadí, proto pevné barvy (plátno neumí CSS proměnné). */
export const MAP_BACKGROUND = '#0f1729'
const CATEGORY_COLORS = ['#338ced', '#e76624', '#00a888', '#d28e05', '#e24d8b', '#0aac23', '#9887ef', '#eb6263']
export const REGION_COLOR = '#f2f5fa'
export const STORE_COLOR = '#9fb0c9'
export const SUPPLIER_COLOR = '#5fd4f4'

export const TYPE_LABEL: Record<GraphNode['type'], string> = {
  region: 'Region', store: 'Prodejna', category: 'Kategorie', supplier: 'Dodavatel', product: 'Produkt',
}

/** Popisek typu uzlu: u světa z jiného oboru z jeho modelu (Pobočky, Knihy, Žánr), jinak pevný. */
export const typeLabel = (graph: DataGraph, type: GraphNode['type']) => graph.labels?.[type] ?? TYPE_LABEL[type]

/** Velikost uzlu slovy: „tržby 12 000 Kč“, u světa bez peněz „výpůjčky 1 234“. */
export const valueText = (graph: DataGraph, v: number) =>
  `${(graph.metric ?? 'Tržby').toLowerCase()} ${graph.money === false ? integer(v) : money(v)}`

export function colorOf(graph: DataGraph) {
  const categories = graph.nodes.filter((n) => n.type === 'category').map((n) => n.id).sort()
  const byCategory = new Map(categories.map((id, i) => [id, CATEGORY_COLORS[i % CATEGORY_COLORS.length]]))
  return (node: GraphNode) => {
    if (node.category) return byCategory.get(node.category) ?? STORE_COLOR
    return node.type === 'region' ? REGION_COLOR : node.type === 'supplier' ? SUPPLIER_COLOR : STORE_COLOR
  }
}

export function neighbours(graph: DataGraph) {
  const out = new Map<string, { id: string; revenue: number }[]>()
  for (const link of graph.links) {
    for (const [from, to] of [[link.source, link.target], [link.target, link.source]]) {
      const list = out.get(from) ?? []
      list.push({ id: to, revenue: link.revenue })
      out.set(from, list)
    }
  }
  return out
}
