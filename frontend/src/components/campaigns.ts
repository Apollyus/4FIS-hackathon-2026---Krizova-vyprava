import type { Row } from '../api/types.ts'

/** Kampaň (start_date..end_date) -> šedá oblast na týdenní ose: od týdne, do kterého spadá začátek, po poslední týden před koncem. */
export function campaignAreas(rows: Row[], dates: string[]) {
  return rows.flatMap((row) => {
    const start = String(row.start_date ?? ''), end = String(row.end_date ?? '')
    const x1 = [...dates].reverse().find((d) => d <= start) ?? dates.find((d) => d >= start)
    const x2 = [...dates].reverse().find((d) => d <= end)
    if (!x1 || !x2 || x2 < x1) return []
    return [{ key: String(row.campaign_id), x1, x2, name: String(row.name ?? row.campaign_id) }]
  })
}
