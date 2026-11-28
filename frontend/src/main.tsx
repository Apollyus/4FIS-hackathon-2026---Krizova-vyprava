import '@mantine/core/styles.css'
import '@xyflow/react/dist/style.css'
import './theme.css'

import { MantineProvider } from '@mantine/core'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'

import App from './App.tsx'
import { cssVariables, theme } from './theme.ts'

// Data jednoho běhu se pro dané run_id nemění -> cache napořád. Seznamy a stav agenta ale můžou změnit
// i jiné záložky, CLI nebo MCP: po 5 s zastarají a obnoví se při návratu do okna / dalším otevření.
const queryClient = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity, retry: 1 } } })
for (const key of [['runs'], ['blind'], ['agent'], ['demo']]) queryClient.setQueryDefaults(key, { staleTime: 5_000 })

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <MantineProvider theme={theme} cssVariablesResolver={cssVariables} defaultColorScheme="light">
      <QueryClientProvider client={queryClient}>
        <BrowserRouter>
          <App />
        </BrowserRouter>
      </QueryClientProvider>
    </MantineProvider>
  </StrictMode>,
)
