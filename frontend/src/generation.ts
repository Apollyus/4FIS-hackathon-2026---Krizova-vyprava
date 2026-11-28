// Generování dat běží i po odchodu ze stránky Scénář: stav drží MutationCache (globální), ne komponenta.
import { useIsMutating, useMutationState, type MutationState } from '@tanstack/react-query'
import { useEffect } from 'react'

export const STORY_KEY = ['generate', 'story'] as const
export const CREATE_KEY = ['generate', 'create'] as const
export const RECREATE_KEY = ['generate', 'recreate'] as const     // starý běh znovu aktuální verzí generátoru
export const LAB_KEY = (runId: string) => ['generate', 'lab', runId] as const   // pokus v Labu = běh k porovnání
const ANY_KEY = ['generate'] as const
// po těchto generováních se nový běh rovnou vybere (pokus v Labu ne: přidá se k porovnání, hlavní běh zůstává)
const SELECTS_RUN = new Set(['story', 'create', 'recreate'])

let followedAt = Date.now()   // starší výsledky (z doby před načtením stránky) nevybírat

/** Kostra aplikace: jakmile doběhne nové generování, vybere jeho běh, ať je uživatel na kterékoli stránce.
 *  (Dřív to dělala jen stránka Scénář, a jen když na ní uživatel pořád byl.) */
export function useFollowGenerated(select: (runId: string) => void) {
  const done = useMutationState({
    filters: { mutationKey: ANY_KEY, status: 'success' },
    select: (m) => ({ kind: String(m.options.mutationKey?.[1]), at: m.state.submittedAt, data: m.state.data as { run_id?: string; run?: { run_id: string } } }),
  })
  const latest = done.filter((m) => SELECTS_RUN.has(m.kind)).sort((a, b) => a.at - b.at).at(-1)
  useEffect(() => {
    if (!latest || latest.at <= followedAt) return
    followedAt = latest.at
    const runId = latest.data?.run?.run_id ?? latest.data?.run_id
    if (runId) select(runId)
  }, [latest, select])
}

/** Poslední spuštění dané mutace (i když ji spustila už odmontovaná stránka). */
export function useLastMutation<TData, TVars>(key: readonly unknown[]) {
  const states = useMutationState({ filters: { mutationKey: key }, select: (m) => m.state as MutationState<TData, Error, TVars> })
  return states.at(-1)
}

/** Běží teď nějaké generování dat? (pro indikátor v menu) */
export function useGenerating() {
  return useIsMutating({ mutationKey: ANY_KEY }) > 0
}

/** Jak dopadlo poslední generování (kterékoli cesty). */
export function useLastGenerationFailed() {
  return useMutationState({ filters: { mutationKey: ANY_KEY }, select: (m) => m.state }).at(-1)?.status === 'error'
}
