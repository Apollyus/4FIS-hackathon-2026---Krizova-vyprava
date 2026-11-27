// Sdílené stavební prvky podle design.md: záhlaví stránky, karta, štítek, hláška a stavy obsahu.
import { Button } from '@mantine/core'
import { AlertTriangle, CheckCircle2, CircleAlert, Info, type LucideIcon } from 'lucide-react'
import { useEffect, useState, type ReactNode } from 'react'

export type Tone = 'accent' | 'green' | 'amber' | 'red' | 'blue' | 'neutral'

export function PageHeader({ icon: Icon, title, subtitle, children }: {
  icon: LucideIcon; title: string; subtitle: ReactNode; children?: ReactNode
}) {
  return (
    <header className="panel page-header">
      <span className="icon-square"><Icon size={20} aria-hidden /></span>
      <div className="grow">
        <h1>{title}</h1>
        <p>{subtitle}</p>
      </div>
      {children}
    </header>
  )
}

export function Panel({ icon: Icon, title, subtitle, actions, children, className = '' }: {
  icon?: LucideIcon; title?: ReactNode; subtitle?: ReactNode; actions?: ReactNode; children?: ReactNode; className?: string
}) {
  return (
    <section className={`panel ${className}`}>
      {(title || actions) && (
        <div className="panel-head">
          <div>
            {title && <h2 className="panel-title">{Icon && <Icon size={16} aria-hidden />}{title}</h2>}
            {subtitle && <p className="panel-sub">{subtitle}</p>}
          </div>
          {actions}
        </div>
      )}
      {children}
    </section>
  )
}

export function Tag({ tone = 'neutral', children }: { tone?: Tone; children: ReactNode }) {
  return <span className={`tag tone-${tone}`}>{children}</span>
}

const NOTE_ICON: Record<Tone, LucideIcon> = { accent: Info, green: CheckCircle2, amber: AlertTriangle, red: CircleAlert, blue: Info, neutral: Info }

export function Note({ tone = 'blue', title, children }: { tone?: Tone; title?: ReactNode; children?: ReactNode }) {
  const Icon = NOTE_ICON[tone]
  return (
    <div className={`note tone-${tone}`} role={tone === 'red' ? 'alert' : 'status'}>
      <Icon size={16} aria-hidden />
      <div>{title && <strong>{title}</strong>}{children}</div>
    </div>
  )
}

export function ErrorNote({ title, error, onRetry }: { title: string; error: unknown; onRetry?: () => void }) {
  return (
    <Note tone="red" title={title}>
      <div className="row">
        <span>{error instanceof Error ? error.message : String(error ?? 'Neznámá chyba')}</span>
        {onRetry && <Button variant="default" size="compact-sm" onClick={onRetry}>Zkusit znovu</Button>}
      </div>
    </Note>
  )
}

/** Načítání se spinnerem; u delších výpočtů ukazuje uplynulý čas, aby bylo vidět, že aplikace žije. */
export function Loading({ title, text, timer = false, since }: { title: string; text?: string; timer?: boolean; since?: number }) {
  const [seconds, setSeconds] = useState(() => (since ? Math.max(0, Math.floor((Date.now() - since) / 1000)) : 0))
  useEffect(() => {
    if (!timer) return
    const started = since || Date.now() // `since`: čas spuštění, aby se po návratu na stránku nepočítalo od nuly
    const id = setInterval(() => setSeconds(Math.floor((Date.now() - started) / 1000)), 500)
    return () => clearInterval(id)
  }, [timer, since])
  return (
    <div className="panel state loading" role="status">
      <div className="spinner" aria-hidden />
      <div className="state-title">{title}</div>
      {(text || timer) && <p className="state-text">{text}{timer ? ` Uplynulo ${seconds} s.` : ''}</p>}
    </div>
  )
}

export function Empty({ icon: Icon, title, children, action }: { icon: LucideIcon; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="panel state">
      <Icon size={28} aria-hidden />
      <div className="state-title">{title}</div>
      {children && <p className="state-text">{children}</p>}
      {action}
    </div>
  )
}
