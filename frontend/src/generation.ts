// Generování dat běží i po odchodu ze stránky Scénář: stav drží MutationCache (globální), ne komponenta.
import { useIsMutating, useMutationState, type MutationState } from '@tanstack/react-query'

export const STORY_KEY = ['generate', 'story'] as const
export const CREATE_KEY = ['generate', 'create'] as const
const ANY_KEY = ['generate'] as const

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
