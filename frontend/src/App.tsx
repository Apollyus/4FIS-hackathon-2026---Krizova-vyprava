// Kostra aplikace. Vlastník: David. Zadání: docs/tasks/03_david_ui.md
import { Alert, AppShell, Badge, Group, NavLink, Select, Title } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { NavLink as RouterLink, Navigate, Route, Routes, useLocation } from 'react-router-dom'

import AgentPage from './pages/AgentPage.tsx'
import DataPage from './pages/DataPage.tsx'
import InvestigationPage from './pages/InvestigationPage.tsx'
import LabPage from './pages/LabPage.tsx'
import ScenarioPage from './pages/ScenarioPage.tsx'
import { RunStateProvider, useRunState } from './RunState.tsx'
import ErrorBoundary from './ErrorBoundary.tsx'
import { api, setMockRun, USE_MOCK } from './api/client.ts'

const NAV = [
  { to: '/scenario', label: '1. Scénář' },
  { to: '/data', label: '2. Data' },
  { to: '/investigation', label: '3. Vyšetřování' },
  { to: '/lab', label: '4. Lab' },
  { to: '/agent', label: '5. Agent' },
]

export default function App() {
  return <RunStateProvider><Shell /></RunStateProvider>
}

function Shell() {
  const { pathname } = useLocation()
  const { runId, setRunId } = useRunState()
  const runs = useQuery({ queryKey: ['runs'], queryFn: api.listRuns })
  const selectRun = (id: string | null) => { if (id) { setRunId(id); if (USE_MOCK) setMockRun(id) } }
  return (
    <AppShell header={{ height: 56 }} navbar={{ width: 220, breakpoint: 'sm' }} padding="md">
      <AppShell.Header>
        <Group h="100%" px="md" justify="space-between">
          <Title order={3}>Story2Data</Title>
          <Group>
            {USE_MOCK && <Badge color="orange">demo data</Badge>}
            <Select aria-label="Vybraný běh" placeholder="Vyberte běh" value={runId || null} onChange={selectRun}
              data={(runs.data ?? []).map((run) => ({ value: run.run_id, label: run.scenario_id }))} w={210} searchable />
          </Group>
        </Group>
      </AppShell.Header>
      <AppShell.Navbar p="xs">
        {NAV.map((n) => (
          <NavLink key={n.to} component={RouterLink} to={n.to} label={n.label} active={pathname.startsWith(n.to)} />
        ))}
      </AppShell.Navbar>
      <AppShell.Main>
        {runs.isError&&<Alert color="red" mb="md">Seznam běhů nelze načíst: {runs.error.message}</Alert>}
        <ErrorBoundary resetKey={pathname}>
        <Routes>
          <Route path="/" element={<Navigate to="/scenario" replace />} />
          <Route path="/scenario" element={<ScenarioPage />} />
          <Route path="/data" element={<DataPage />} />
          <Route path="/investigation" element={<InvestigationPage />} />
          <Route path="/lab" element={<LabPage />} />
          <Route path="/agent" element={<AgentPage />} />
          <Route path="*" element={<Alert color="yellow">Tato stránka neexistuje. Vyberte obrazovku v navigaci.</Alert>} />
        </Routes>
        </ErrorBoundary>
      </AppShell.Main>
    </AppShell>
  )
}
