// Úvod – první obrazovka: co Story2Data dělá, jak začít a co kde najdu (4 kroky podle zadání FIS).
import { Button, SimpleGrid } from '@mantine/core'
import { ArrowRight, Bot, Database, FlaskConical, PenLine, PlayCircle, Search, SearchCheck } from 'lucide-react'
import type { LucideIcon } from 'lucide-react'
import { Link, useLocation } from 'react-router-dom'
import { PageHeader, Panel, Tag } from '../components/ui.tsx'
import { OpenDemoButton } from '../components/Demo.tsx'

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
  ['Skrytá pravda', 'Co se ve světě doopravdy stalo. Automatická analýza ji nevidí; s jejím závěrem ji porovná tlačítko „Vyhodnotit analýzu“.'],
  ['Falešná stopa', 'Událost, která běží ve stejné době (třeba reklamní kampaň), ale propad nevysvětluje. Ověřuje, že se analýza nenechá zmást.'],
  ['Svět bez příčin', 'Stejná firma se stejnou náhodou, jen bez skutečných příčin (falešná stopa v něm zůstává). Z rozdílu je vidět, kolik příčiny stály. Křivka dopadu v Labu naproti tomu odebírá jen jednu vybranou událost.'],
]

export default function HomePage() {
  const { search } = useLocation()   // odkazy si nesou vybraný běh (?run=…), jinak by se ztratil
  return (
    <>
      <PageHeader icon={SearchCheck} title="Story2Data: od příběhu k datům"
        subtitle="Napíšete, co se ve firmě stane. My vytvoříme realistická data, ve kterých se to opravdu stalo, a pak to z dat zkusíme zpětně odhalit, stejně jako by to dělal analytik." />

      <SimpleGrid cols={{ base: 1, md: 2 }}>
        <Panel icon={PenLine} title="Začít vlastním příběhem" subtitle="Aplikace začíná prázdná. Popíšete firmu a co se v ní stane, vytvoření dat trvá asi 30 sekund.">
          <p className="body-text">
            Například: „Síť 15 prodejen ve 4 regionech, data za první pololetí 2026. Od dubna začne dodavatel mléčných výrobků dodávat pozdě, až o 7 dní.“
          </p>
          <div className="row end">
            <Button component={Link} to={{ pathname: '/scenario', search }} rightSection={<ArrowRight size={15} />}>Napsat příběh</Button>
          </div>
        </Panel>
        <Panel icon={PlayCircle} title="Nebo se nejdřív podívat na ukázku" subtitle="Předpřipravený příběh, jen pro představu, co aplikace umí. Je v aplikaci označený jako ukázka.">
          <p className="body-text">
            Síť 12 prodejen. Od března začne jeden z dodavatelů dodávat pozdě a ve stejné době běží reklamní kampaň.
            Podívejte se, jak analýza z dat najde skutečnou příčinu.
          </p>
          <div className="row end">
            <OpenDemoButton variant="default" />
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
                <Link to={{ pathname: to, search }} className="pill">{page} <ArrowRight size={13} aria-hidden /></Link>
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
          <Link to={{ pathname: '/agent', search }} className="pill">Agent <ArrowRight size={13} aria-hidden /></Link>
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
