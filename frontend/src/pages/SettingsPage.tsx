// Nastavení – údržba aplikace (mazání vygenerovaných dat).
import { Settings } from 'lucide-react'
import Cleanup from '../components/Cleanup.tsx'
import { PageHeader } from '../components/ui.tsx'

export default function SettingsPage() {
  return (
    <>
      <PageHeader icon={Settings} title="Nastavení" subtitle="Správa aplikace a vygenerovaných dat." />
      <Cleanup />
    </>
  )
}
