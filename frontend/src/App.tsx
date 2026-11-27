// Kostra aplikace. Vlastník: David. Zadání: docs/tasks/03_david_ui.md
import { AppShell, Badge, Group, NavLink, Title } from '@mantine/core'
import { NavLink as RouterLink, Navigate, Route, Routes, useLocation } from 'react-router-dom'

import { USE_MOCK } from './api/client.ts'
import AgentPage from './pages/AgentPage.tsx'
import DataPage from './pages/DataPage.tsx'
import InvestigationPage from './pages/InvestigationPage.tsx'
import LabPage from './pages/LabPage.tsx'
import ScenarioPage from './pages/ScenarioPage.tsx'

const NAV = [
  { to: '/scenario', label: '1. Scénář' },
  { to: '/data', label: '2. Data' },
  { to: '/investigation', label: '3. Vyšetřování' },
  { to: '/lab', label: '4. Lab' },
  { to: '/agent', label: '5. Agent' },
]

export default function App() {
  const { pathname } = useLocation()
  return (
    <AppShell header={{ height: 56 }} navbar={{ width: 220, breakpoint: 'sm' }} padding="md">
      <AppShell.Header>
        <Group h="100%" px="md" justify="space-between">
          <Title order={3}>Story2Data</Title>
          {USE_MOCK && <Badge color="orange">mock data</Badge>}
        </Group>
      </AppShell.Header>
      <AppShell.Navbar p="xs">
        {NAV.map((n) => (
          <NavLink key={n.to} component={RouterLink} to={n.to} label={n.label} active={pathname.startsWith(n.to)} />
        ))}
      </AppShell.Navbar>
      <AppShell.Main>
        <Routes>
          <Route path="/" element={<Navigate to="/scenario" replace />} />
          <Route path="/scenario" element={<ScenarioPage />} />
          <Route path="/data" element={<DataPage />} />
          <Route path="/investigation" element={<InvestigationPage />} />
          <Route path="/lab" element={<LabPage />} />
          <Route path="/agent" element={<AgentPage />} />
        </Routes>
      </AppShell.Main>
    </AppShell>
  )
}
