// Úvod – první obrazovka: co Story2Data dělá, jak začít a co kde najdu (4 kroky podle zadání FIS).
import { Button, SimpleGrid } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { ArrowRight, Bot, Database, FlaskConical, PenLine, PlayCircle, Search, SearchCheck } from 'lucide-react'
import type { LucideIcon } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import { api, setMockRun, USE_MOCK } from '../api/client.ts'
import { PageHeader, Panel, Tag } from '../components/ui.tsx'
import { useRunState } from '../RunState.tsx'

type Step = { n: string; icon: LucideIcon; title: string; page: string; to: string; what: string; proves: string }

const STEPS: Step[] = [
  { n: '1', icon: PenLine, title: 'Příběh', page: 'Scénář', to: '/scenario',
    what: 'Popíšete firmu a co se v ní stane, třeba „od března začne dodavatel mléka dodávat pozdě“. AI to převede na parametry, které můžete upravit.',
    proves: 'zadání příběhu' },
  { n: '2', icon: Database, title: 'Data', page: 'Data', to: '/data',
    what: 'Simulace odehraje firmu den po dni a vytvoří propojené tabulky: účtenky, zásoby, objednávky, dodávky, stížnosti, faktury. Kontroly ověří, že všechno sedí.',
    proves: 'generovaná data' },
  { n: '3', icon: Search, title: 'Důkaz', page: 'Vyšetřování dat', to: '/investigation',
    what: 'Analýza dostane jen data, ne příběh, a sama najde, co se stalo, kdy a proč. Nakonec odkryjete pravdu a porovnáte.',
    proves: 'důkaz v datech' },
  { n: '4', icon: FlaskConical, title: 'Změna', page: 'Lab', to: '/lab',
    what: 'Změníte jednu věc (třeba zpoždění 6 → 2 dny) a svět se odehraje znovu se stejnou náhodou. Rozdíl je čistý dopad vaší změny.',
    proves: 'změna parametru' },
]

const GLOSSARY: [string, string][] = [
  ['Případ', 'Jeden vygenerovaný svět: firma, příběh a všechna data. Vybíráte ho vpravo nahoře.'],
  ['Skrytá pravda', 'Co se ve světě doopravdy stalo. Analýza ji nevidí, ukáže se až tlačítkem „Odhalit pravdu“.'],
  ['Falešná stopa', 'Událost, která běží ve stejné době (třeba reklamní kampaň), ale propad nevysvětluje. Ověřuje, že se analýza nenechá zmást.'],
  ['Svět bez události', 'Stejná firma se stejnou náhodou, jen bez příčiny. Z rozdílu je vidět, kolik příčina stála.'],
]

export default function HomePage() {
  const navigate = useNavigate()
  const { setRunId } = useRunState()
  const runs = useQuery({ queryKey: ['runs'], queryFn: api.listRuns })
  // hotový případ: nejstarší vzorové zpoždění dodavatele, jinak cokoli, co existuje
  const example = [...(runs.data ?? [])].reverse().find((r) => r.scenario_id === 'supplier_delay') ?? runs.data?.[0]
  const openExample = () => {
    if (!example) return
    setRunId(example.run_id)
    if (USE_MOCK) setMockRun(example.run_id)
    navigate({ pathname: '/investigation', search: `?run=${encodeURIComponent(example.run_id)}` })
  }

  return (
    <>
      <PageHeader icon={SearchCheck} title="Story2Data: od příběhu k datům"
        subtitle="Napíšete, co se ve firmě stane. My vytvoříme realistická data, ve kterých se to opravdu stalo, a pak to z dat zkusíme zpětně odhalit, stejně jako by to dělal analytik." />

      <SimpleGrid cols={{ base: 1, md: 2 }}>
        <Panel icon={PlayCircle} title="Prohlédnout hotový případ" subtitle="Nejrychlejší způsob, jak pochopit, co aplikace umí. Nic nepíšete, nic nečekáte.">
          <p className="body-text">
            Síť 12 prodejen. Od března začne dodavatel FreshFarm dodávat pozdě a ve stejné době běží reklamní kampaň.
            Podívejte se, jak analýza z dat najde skutečnou příčinu.
          </p>
          <div className="row end">
            <Button rightSection={<ArrowRight size={15} />} onClick={openExample} disabled={!example} loading={runs.isLoading}>
              {example ? 'Otevřít hotový případ' : 'Zatím žádný případ'}
            </Button>
          </div>
        </Panel>
        <Panel icon={PenLine} title="Napsat vlastní příběh" subtitle="Popíšete firmu a co se v ní stane. Vytvoření dat trvá asi 30 sekund.">
          <p className="body-text">
            Například: „Síť 15 prodejen ve 4 regionech, data za první pololetí 2026. Od dubna začne dodavatel mléčných výrobků dodávat pozdě, až o 7 dní.“
          </p>
          <div className="row end">
            <Button variant="default" component={Link} to="/scenario" rightSection={<ArrowRight size={15} />}>Napsat příběh</Button>
          </div>
        </Panel>
      </SimpleGrid>

      <Panel title="Jak to funguje" subtitle="Čtyři kroky, které odpovídají zadání: příběh, data, důkaz v datech a změna parametru.">
        <SimpleGrid cols={{ base: 1, sm: 2, lg: 4 }}>
          {STEPS.map(({ n, icon: Icon, title, page, to, what, proves }) => (
            <div key={n} className="stack tight home-step">
              <div className="row">
                <span className="icon-square" style={{ width: 30, height: 30 }}><Icon size={16} aria-hidden /></span>
                <b className="body-text">{n}. {title}</b>
              </div>
              <p className="body-text">{what}</p>
              <div className="row between">
                <Tag tone="neutral">{proves}</Tag>
                <Link to={to} className="pill">{page} <ArrowRight size={13} aria-hidden /></Link>
              </div>
            </div>
          ))}
        </SimpleGrid>
        <div className="row">
          <span className="icon-square" style={{ width: 30, height: 30 }}><Bot size={16} aria-hidden /></span>
          <p className="body-text grow">
            <b>Bonus: Agent.</b> AI agent dostane čtyři případy naslepo a přes datový nástroj hledá příčinu.
            Protože pravdu známe, jde jeho odpověď přesně obodovat.
          </p>
          <Link to="/agent" className="pill">Agent <ArrowRight size={13} aria-hidden /></Link>
        </div>
      </Panel>

      <SimpleGrid cols={{ base: 1, md: 2 }}>
        <Panel title="Slovníček">
          <div className="stack tight">
            {GLOSSARY.map(([term, text]) => <p key={term} className="body-text"><b>{term}:</b> {text}</p>)}
          </div>
        </Panel>
        <Panel title="Co aplikace umí a co ne">
          <div className="stack tight">
            <p className="body-text"><b>Obor:</b> maloobchodní síť (prodejny, zboží, dodavatelé, zákazníci). Zadání FIS chce jednu doménu dobře, ne všechny.</p>
            <p className="body-text"><b>Události:</b> zpoždění dodavatele, cenová válka konkurence a reklamní kampaň. Libovolně kombinované, s vlastním začátkem, délkou a silou.</p>
            <p className="body-text"><b>Co do toho nezapadá</b> (krádež, stávka, porucha…), AI poctivě označí jako nepodporované a nic si nevymyslí.</p>
          </div>
        </Panel>
      </SimpleGrid>
    </>
  )
}
