// Pojistka „nikdy bílá obrazovka“: chyba v jedné stránce ukáže hlášku místo pádu celé aplikace.
import { Alert, Button, Stack, Text } from '@mantine/core'
import { Component, type ErrorInfo, type ReactNode } from 'react'

type Props = { children: ReactNode; resetKey: string }
type State = { error: Error | null }

export default class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null }

  static getDerivedStateFromError(error: Error): State {
    return { error }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('Chyba stránky:', error, info.componentStack)
  }

  componentDidUpdate(prev: Props) {
    // přechod na jinou stránku chybu zapomene
    if (prev.resetKey !== this.props.resetKey && this.state.error) this.setState({ error: null })
  }

  render() {
    if (!this.state.error) return this.props.children
    return (
      <Alert color="red" title="Na této stránce se něco pokazilo">
        <Stack gap="xs">
          <Text size="sm">{this.state.error.message}</Text>
          <Button variant="light" color="red" w="fit-content" onClick={() => this.setState({ error: null })}>Zkusit znovu</Button>
        </Stack>
      </Alert>
    )
  }
}
