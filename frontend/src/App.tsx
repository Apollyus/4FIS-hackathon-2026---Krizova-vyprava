// Kostra aplikace. Vlastník: David. Zadání: docs/tasks/03_david_ui.md
import { ActionIcon, AppShell, Badge, Burger, Button, Group, Loader, Select, useComputedColorScheme, useMantineColorScheme } from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { useQuery } from '@tanstack/react-query'
import { Bot, Database, FlaskConical, House, Moon, PenLine, Search, SearchCheck, Settings, Sun } from 'lucide-react'
import { useEffect, useRef, useState, useCallback } from 'react'
import { Link, NavLink, Route, Routes, useLocation, useNavigate } from 'react-router-dom'

import AgentPage from './pages/AgentPage.tsx'
import HomePage from './pages/HomePage.tsx'
import DataPage from './pages/DataPage.tsx'
import InvestigationPage from './pages/InvestigationPage.tsx'
import LabPage from './pages/LabPage.tsx'
import ScenarioPage from './pages/ScenarioPage.tsx'
import SettingsPage from './pages/SettingsPage.tsx'
import { WorldData } from './components/World.tsx'
import { worldApi, worldRunId, WORLD_PREFIX } from './api/world.ts'
import { RunStateProvider, useRunState } from './RunState.tsx'
import ErrorBoundary from './ErrorBoundary.tsx'
import { Empty, ErrorNote } from './components/ui.tsx'
import { DemoBanner, NoCaseYet, useDemo } from './components/Demo.tsx'
import { OutdatedBanner } from './components/Outdated.tsx'
import { runLabel } from './names.ts'
import { api, setMockRun, USE_MOCK } from './api/client.ts'
import { useFollowGenerated, useGenerating, useLastGenerationFailed } from './generation.ts'

const NAV = [
  { to: '/', label: 'Úvod', icon: House },
  { to: '/scenario', label: 'Scénář', icon: PenLine },
  { to: '/data', label: 'Data', icon: Database },
  { to: '/investigation', label: 'Vyšetřování dat', icon: Search },
  { to: '/lab', label: 'Lab', icon: FlaskConical },
  { to: '/agent', label: 'Agent', icon: Bot },
  { to: '/settings', label: 'Nastavení', icon: Settings },
]

export default function App() {
  return <RunStateProvider><Shell /></RunStateProvider>
}

function ThemeToggle() {
  const { setColorScheme } = useMantineColorScheme()
  const scheme = useComputedColorScheme('light')
  useEffect(() => { document.documentElement.dataset.theme = scheme }, [scheme])
  const dark = scheme === 'dark'
  return (
    <ActionIcon variant="default" size={32} radius="sm" onClick={() => setColorScheme(dark ? 'light' : 'dark')}
      aria-label={dark ? 'Přepnout na světlý režim' : 'Přepnout na tmavý režim'} title={dark ? 'Světlý režim' : 'Tmavý režim'}>
      {dark ? <Sun size={15} /> : <Moon size={15} />}
    </ActionIcon>
  )
}

/** Generování běží na pozadí: kolečko u „Scénář“, po doběhnutí mimo stránku tečka, dokud se tam uživatel nevrátí. */
function useGenerationBadge(onScenario: boolean): 'running' | 'done' | 'failed' | null {
  const generating = useGenerating()
  const failed = useLastGenerationFailed()
  const was = useRef(generating)
  const [done, setDone] = useState(false)
  useEffect(() => {
    if (was.current && !generating && !onScenario) setDone(true)
    was.current = generating
  }, [generating, onScenario])
  if (onScenario && done) setDone(false) // návrat na Scénář tečku zhasne (úprava stavu během renderu)
  return generating ? 'running' : done ? (failed ? 'failed' : 'done') : null
}

function Shell() {
  const location = useLocation()
  const { runId, setRunId } = useRunState()
  const runs = useQuery({ queryKey: ['runs'], queryFn: api.listRuns })
  const [menuOpen, menu] = useDisclosure(false)
  // mock umí vrátit stejný běh dvakrát a Select na duplicitě spadne
  const demo = useDemo()
  const isDemo = (id: string) => !!demo.data && id === demo.data.run_id
  const retailOptions = [...new Map((runs.data ?? []).map((run) => [run.run_id, run])).values()].map((run) => ({ value: run.run_id, label: runLabel(run, { demoRunId: demo.data?.run_id }) }))
  // světy z jiného oboru (Scénář → Jiný obor) jsou ve stejném výběru, jen s předponou world: v URL
  const worldRuns = useQuery({ queryKey: ['world-runs'], queryFn: worldApi.runs, enabled: !USE_MOCK })
  const worldOptions = (worldRuns.data ?? []).map((run) => ({ value: `${WORLD_PREFIX}${run.run_id}`, label: `${run.name} (${run.domain})` }))
  const options = worldOptions.length ? [{ group: 'Síť prodejen', items: retailOptions }, { group: 'Jiný obor', items: worldOptions }] : retailOptions
  const worldId = worldRunId(runId)
  const selectRun = (id: string | null) => { if (id) { setRunId(id); if (USE_MOCK) setMockRun(id) } }
  // po dokončeném generování vybrat nový běh, ať je uživatel kdekoli. Čte SKUTEČNOU aktuální adresu
  // (window.location), ne tu z posledního vykreslení: když Scénář mezitím přešel na Data, zůstane se na Datech
  // (setRunId by adresu složil vůči staré stránce a vrátil uživatele zpět na Scénář).
  const navigate = useNavigate()
  const followRun = useCallback((id: string) => {
    const params = new URLSearchParams(window.location.search)
    if (params.get('run') === id) return
    params.set('run', id)
    params.delete('compare')
    navigate({ pathname: window.location.pathname, search: `?${params}` })
  }, [navigate])
  useFollowGenerated(followRun)
  const generation = useGenerationBadge(location.pathname.startsWith('/scenario'))
  const needsRun = ['/data', '/investigation', '/lab'].some((path) => location.pathname.startsWith(path))
  return (
    <AppShell header={{ height: 56 }} navbar={{ width: 232, breakpoint: 'sm', collapsed: { mobile: !menuOpen } }} padding="md">
      <AppShell.Header className="shell-header">
        <Group h="100%" px="md" justify="space-between" wrap="nowrap" gap="sm">
          <Group gap="sm" wrap="nowrap">
            <Burger opened={menuOpen} onClick={menu.toggle} hiddenFrom="sm" size="sm" aria-label="Menu" />
            <Link to={{ pathname: '/', search: location.search }} className="brand" onClick={menu.close} aria-label="Story2Data, přejít na úvod"><span className="icon-square" style={{ width: 30, height: 30 }}><SearchCheck size={17} aria-hidden /></span><Group component="span" visibleFrom="xs">Story2Data</Group></Link>
          </Group>
          <Group gap="xs" wrap="nowrap">
            {USE_MOCK && <Badge color="orange" variant="light">Ukázková data</Badge>}
            <Select aria-label="Vybraný běh (dataset)" placeholder={runs.isLoading ? 'Načítám případy…' : options.length ? 'Vyberte případ' : 'Zatím žádný případ'}
              value={runId || null} onChange={selectRun} data={options} w={{ base: 190, sm: 300 }} allowDeselect={false}
              leftSection={<Database size={14} />}
              // běžný posuvník prohlížeče: je vidět hned a nic neuřezává
              withScrollArea={false} classNames={{ dropdown: 'run-dropdown' }}
              renderOption={({ option }) => {
                const run = runs.data?.find((item) => item.run_id === option.value)
                const world = worldRuns.data?.find((item) => `${WORLD_PREFIX}${item.run_id}` === option.value)
                if (world) return <div><div>{option.label}</div><div className="hint">seed {world.seed}, {world.created.slice(0, 16).replace('T', ' ')}</div></div>
                return (
                  <div>
                    <div>{option.label}</div>
                    {run && <div className="hint">seed {run.seed}, kód {run.run_id.split('-').pop()}</div>}
                  </div>
                )
              }} />
            <ThemeToggle />
          </Group>
        </Group>
      </AppShell.Header>
      <AppShell.Navbar p="xs" className="shell-nav">
        <nav className="nav-list" aria-label="Hlavní navigace">
          {NAV.map(({ to, label, icon: Icon }) => (
            // `search` se zachovává, jinak by se po přepnutí stránky ztratil vybraný běh
            <NavLink key={to} to={{ pathname: to, search: location.search }} end={to === '/'} className="nav-item" onClick={menu.close}>
              <Icon size={16} aria-hidden />
              <span>{label}</span>
              {to === '/scenario' && generation === 'running' && <Loader size={12} ml="auto" aria-label="Vytvářím data na pozadí" />}
              {to === '/scenario' && generation === 'done' && <span className="nav-dot" role="status" aria-label="Data jsou hotová" title="Data jsou hotová" />}
              {to === '/scenario' && generation === 'failed' && <span className="nav-dot failed" role="status" aria-label="Data se nepodařilo vytvořit" title="Data se nepodařilo vytvořit" />}
            </NavLink>
          ))}
        </nav>
      </AppShell.Navbar>
      <AppShell.Main className="shell-main">
        <div className="page">
          {runs.isError && <ErrorNote title="Backend neodpovídá, seznam běhů nelze načíst" error={runs.error} onRetry={() => void runs.refetch()} />}
          <ErrorBoundary resetKey={location.pathname + location.search}>
            {needsRun && runId && isDemo(runId) && <DemoBanner />}
            {needsRun && runId && !worldId && <OutdatedBanner runId={runId} />}
            {worldId && WORLD_LIMITED.some((path) => location.pathname.startsWith(path)) ? (
              <WorldLimited search={location.search} />
            ) : needsRun && !runId ? (
              <NoCaseYet hasRuns={(runs.data?.length ?? 0) > 0} />
            ) : (
              <Routes>
                <Route path="/" element={<HomePage />} />
                <Route path="/scenario" element={<ScenarioPage />} />
                <Route path="/data" element={worldId ? <WorldData key={worldId} runId={worldId} /> : <DataPage key={runId} />} />
                <Route path="/investigation" element={<InvestigationPage key={runId} />} />
                <Route path="/lab" element={<LabPage key={runId} />} />
                <Route path="/agent" element={<AgentPage />} />
                <Route path="/settings" element={<SettingsPage />} />
                <Route path="*" element={<Empty icon={Search} title="Tato stránka neexistuje">Vyberte obrazovku v menu.</Empty>} />
              </Routes>
            )}
          </ErrorBoundary>
        </div>
      </AppShell.Main>
    </AppShell>
  )
}

// U světa z jiného oboru zatím běží jen Data (tabulky, SQL, odhalení pravdy); analýzy počítají s modelem sítě prodejen.
const WORLD_LIMITED = ['/investigation', '/lab', '/agent']
function WorldLimited({ search }: { search: string }) {
  return (
    <Empty icon={Search} title="Pro jiný obor tahle stránka zatím není"
      action={<Link to={{ pathname: '/data', search }}><Button>Prozkoumat data</Button></Link>}>
      Vybraný případ je z jiného oboru než síť prodejen a má vlastní datový model. Vyšetřování, Lab a Agent zatím umí jen síť prodejen.
      Na stránce Data jsou tabulky, průběh v čase, vlastní SQL a odhalení skutečné příčiny.
    </Empty>
  )
}
