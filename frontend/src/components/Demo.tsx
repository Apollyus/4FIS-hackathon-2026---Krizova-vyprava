// Ukázkový případ: pevný vzorový příběh, který si uživatel může prohlédnout, než vytvoří vlastní data.
// Aplikace se otevírá bez vybraného případu; ukázka se otevře jen na vyžádání a je viditelně označená.
import { Button } from '@mantine/core'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowRight, PlayCircle } from 'lucide-react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { api, setMockRun, USE_MOCK } from '../api/client.ts'
import { Note } from './ui.tsx'

export function useDemo() {
  return useQuery({ queryKey: ['demo'], queryFn: api.demo, staleTime: Infinity })
}

/** Otevře ukázku (poprvé ji vygeneruje, pak z cache hned) a přejde na Vyšetřování dat. */
export function useOpenDemo() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: api.openDemo,
    onSuccess: async (demo) => {
      if (USE_MOCK) setMockRun(demo.run_id)
      queryClient.setQueryData(['demo'], demo)
      await queryClient.invalidateQueries({ queryKey: ['runs'] })
      navigate({ pathname: '/investigation', search: `?run=${encodeURIComponent(demo.run_id)}` })
    },
  })
}

export function OpenDemoButton({ variant = 'filled', label = 'Prohlédnout ukázku' }: { variant?: 'filled' | 'default'; label?: string }) {
  const open = useOpenDemo()
  const demo = useDemo()
  return (
    <Button variant={variant} leftSection={<PlayCircle size={15} />} loading={open.isPending} onClick={() => open.mutate()}
      title={demo.data?.ready === false ? 'Ukázka se při prvním otevření vygeneruje, trvá to asi 20 sekund.' : undefined}>
      {label}
    </Button>
  )
}

/** Pruh nahoře na Datech / Vyšetřování dat / Labu, když je otevřená ukázka. */
export function DemoBanner() {
  const { search } = useLocation()   // přechod na Scénář nesmí zahodit vybraný běh
  return (
    <Note tone="amber" title="Prohlížíte ukázkový případ">
      Jde o předpřipravený příběh (zpoždění dodavatele a souběžná reklamní kampaň), na kterém je vidět, co aplikace umí.
      Vlastní data vytvoříte na stránce <Link to={{ pathname: '/scenario', search }}>Scénář</Link>.
    </Note>
  )
}

export function NoCaseYet({ hasRuns }: { hasRuns: boolean }) {
  return (
    <div className="panel state">
      <div className="stack" style={{ alignItems: 'center', textAlign: 'center' }}>
        <h2 className="panel-title">Zatím není vybraný žádný případ</h2>
        <p className="body-text">
          Začněte vlastním příběhem: popište firmu a co se v ní stane, a aplikace z toho vytvoří data.
          {hasRuns ? ' Už vytvořený případ můžete vybrat vpravo nahoře.' : ''} Nebo si nejdřív prohlédněte ukázku.
        </p>
        <div className="row">
          <Button component={Link} to="/scenario" rightSection={<ArrowRight size={15} />}>Napsat příběh</Button>
          <OpenDemoButton variant="default" />
        </div>
      </div>
    </div>
  )
}
