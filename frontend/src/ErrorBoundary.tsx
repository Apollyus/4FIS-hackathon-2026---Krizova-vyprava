// Pojistka „nikdy bílá obrazovka“: chyba v jedné stránce ukáže hlášku místo pádu celé aplikace.
import { Component, type ErrorInfo, type ReactNode } from 'react'
import { ErrorNote } from './components/ui.tsx'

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
    // přechod na jinou stránku nebo běh chybu zapomene
    if (prev.resetKey !== this.props.resetKey && this.state.error) this.setState({ error: null })
  }

  render() {
    if (!this.state.error) return this.props.children
    return <ErrorNote title="Na této stránce se něco pokazilo" error={this.state.error} onRetry={() => this.setState({ error: null })} />
  }
}
