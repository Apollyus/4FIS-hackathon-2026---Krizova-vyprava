// Kostra aplikace. Vlastník: David. Zadání: docs/tasks/03_david_ui.md
import { ActionIcon, AppShell, Badge, Burger, Group, Select, useComputedColorScheme, useMantineColorScheme } from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { useQuery } from '@tanstack/react-query'
import { Bot, Database, FlaskConical, House, Moon, PenLine, Search, SearchCheck, Settings, Sun } from 'lucide-react'
import { useEffect } from 'react'
import { Link, NavLink, Route, Routes, useLocation } from 'react-router-dom'

import AgentPage from './pages/AgentPage.tsx'
import HomePage from './pages/HomePage.tsx'
import DataPage from './pages/DataPage.tsx'
import InvestigationPage from './pages/InvestigationPage.tsx'
import LabPage from './pages/LabPage.tsx'
import ScenarioPage from './pages/ScenarioPage.tsx'
import SettingsPage from './pages/SettingsPage.tsx'
import { RunStateProvider, useRunState } from './RunState.tsx'
import ErrorBoundary from './ErrorBoundary.tsx'
import { Empty, ErrorNote } from './components/ui.tsx'
import { runTime, scenarioLabel } from './names.ts'
import { api, setMockRun, USE_MOCK } from './api/client.ts'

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

function Shell() {
  const location = useLocation()
  const { runId, setRunId } = useRunState()
  const runs = useQuery({ queryKey: ['runs'], queryFn: api.listRuns })
  const [menuOpen, menu] = useDisclosure(false)
  // mock umí vrátit stejný běh dvakrát a Select na duplicitě spadne
  const options = [...new Map((runs.data ?? []).map((run) => [run.run_id, run])).values()].map((run) => ({ value: run.run_id, label: `${scenarioLabel(run.scenario_id)}, ${runTime(run)}` }))
  const selectRun = (id: string | null) => { if (id) { setRunId(id); if (USE_MOCK) setMockRun(id) } }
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
            <Select aria-label="Vybraný běh (dataset)" placeholder={runs.isLoading ? 'Načítám běhy…' : options.length ? 'Vyberte běh' : 'Zatím žádný běh'}
              value={runId || null} onChange={selectRun} data={options} w={{ base: 190, sm: 300 }} allowDeselect={false}
              leftSection={<Database size={14} />}
              // běžný posuvník prohlížeče: je vidět hned a nic neuřezává
              withScrollArea={false} classNames={{ dropdown: 'run-dropdown' }}
              renderOption={({ option }) => {
                const run = runs.data?.find((item) => item.run_id === option.value)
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
            </NavLink>
          ))}
        </nav>
      </AppShell.Navbar>
      <AppShell.Main className="shell-main">
        <div className="page">
          {runs.isError && <ErrorNote title="Backend neodpovídá, seznam běhů nelze načíst" error={runs.error} onRetry={() => void runs.refetch()} />}
          <ErrorBoundary resetKey={location.pathname + location.search}>
            {needsRun && runs.data?.length === 0 ? (
              <Empty icon={Database} title="Zatím tu není žádný dataset"
                action={<NavLink to="/scenario" className="pill">Vytvořit první data</NavLink>}>
                Nejdřív na stránce Scénář popište, co se ve firmě stalo, a nechte vygenerovat data.
              </Empty>
            ) : (
              <Routes>
                <Route path="/" element={<HomePage />} />
                <Route path="/scenario" element={<ScenarioPage />} />
                <Route path="/data" element={<DataPage key={runId} />} />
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
