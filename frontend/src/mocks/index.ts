// Deterministické demo odpovědi odpovídající REST typům. Vlastník: David.
import type {
  AgentRun, BaselineSummary, BlindRun, ChartResult, DataGraph, DemoInfo, RoleInfo, SweepResult, CompareResult, CounterfactualRow, DecompRow, Findings,
  GroundTruth, Row, RunMeta, RunResult, Scenario, SchemaTable, TableInfo,
} from '../api/types.ts'

const delay = <T,>(v: T) => new Promise<T>((resolve) => setTimeout(() => resolve(v), 80))
let activeRun = 'supplier_delay-s42-mock'
export const selectRun = (id: string) => { activeRun = id }
const meta = (id: string, scenarioId: string, seed: number): RunMeta => ({
  run_id: id, scenario_id: scenarioId, created: '2026-11-27T18:00:00Z', seed, scale: 'demo',
  timings: { baseline: 0.1, sim: 0.8, total: 1.4 }, row_counts: { stores: 12, products: 120, transactions: 24000 },
  n_checks: 13, n_checks_passed: 13, data_version: 1, current_data_version: 1, outdated: false,   // jako /api/runs
})
const SUPPLIER_ID = 'supplier_delay-s42-mock'
const PRICE_ID = 'price_war-s42-mock'
const BASE_META = meta(SUPPLIER_ID, 'supplier_delay', 42)
const PRICE_META = meta(PRICE_ID, 'price_war', 42)
const checks = Array.from({ length: 13 }, (_, i) => ({ name: ['primary_keys','foreign_keys','delivery_chronology','stock_balance','stock_continuity','received_matches_deliveries','sales_match_receipts','receipt_totals','prices','visitors','period','complaints','invoices'][i], passed: true, detail: 'Kontrola prošla bez rozdílů.' }))
const baseScenario = (scenario_id: string, type?: Scenario['events'][number]['type']): Scenario => ({
  scenario_id, seed: 42, period: { start: '2026-01-01', days: 180 }, scale: 'demo', difficulty: 'medium',
  company: { name: 'Krámeček s.r.o.', n_regions: 4, n_stores: 12, n_suppliers: 8, n_categories: 8, n_products: 120, n_customers: 6000 },
  events: type ? [{ event_id: 'E1', type, role: 'cause', start_day: 59, ramp_days: 7, duration_days: null,
    params: type === 'supplier_delay' ? { supplier_id: 'SUP03', max_delay_days: 6 } : type === 'competitor_price_war' ? { region_id: 'REG2', price_cut_pct: 15 } : { traffic_uplift_pct: 12 } }] : [],
  interpretation: { status: 'supported', source_text: '', notes: ['Příběh odpovídá podporovanému typu události.'], unsupported_parts: [] },
})
const EXAMPLES = [baseScenario('supplier_delay', 'supplier_delay'), baseScenario('price_war', 'competitor_price_war'), baseScenario('no_event'), { ...baseScenario('combo', 'supplier_delay'), events: [...baseScenario('combo','supplier_delay').events, { event_id:'E2', type:'marketing_campaign' as const, role:'decoy' as const, start_day:65, ramp_days:0, duration_days:21, params:{traffic_uplift_pct:12,region_id:'REG2'} }] }]
const weeks = Array.from({ length: 26 }, (_, i) => {
  const date = new Date(Date.UTC(2026, 0, 5 + i * 7)).toISOString().slice(0, 10)
  const fall = Math.max(0, i - 8)
  return { date, revenue: Math.round(1_180_000 + 24_000 * Math.sin(i / 2) - fall * 15_200), visitors: Math.round(7200 + 100 * Math.sin(i / 3)), transactions: Math.round(2100 - fall * 25), conversion: Number((0.292 - fall * 0.0035).toFixed(3)), avg_basket: Math.round(562 - fall * 1.2) }
})
const isPriceRun=(id?:string)=>id===PRICE_ID||id==='B2'
const isLabRun=(id?:string)=>id===LAB_ID
const isNoEvent=(id?:string)=>id===NONE_ID||id==='B3'
const weekValues=(id?:string)=>weeks.map((w,i)=>{const naturalRevenue=1_180_000+24_000*Math.sin(i/2);if(isPriceRun(id))return {...w,revenue:Math.round(naturalRevenue-(i>=9?(i-8)*12_500:0)),visitors:Math.round(w.visitors*(i>=9?1-(i-8)*.022:1)),transactions:Math.round(w.transactions*(i>=9?1-(i-8)*.015:1)),conversion:.29,avg_basket:580};if(isLabRun(id))return {...w,revenue:Math.round(naturalRevenue-(i>=9?(i-8)*4_500:0)),conversion:i<9?.30:Math.max(.26,.30-(i-8)*.003)};if(isNoEvent(id))return {...w,revenue:Math.round(naturalRevenue),transactions:2100,conversion:.29,avg_basket:580};return w})
const decompRows = (id?:string,by='category'): DecompRow[] => {
  const price=isPriceRun(id)
  const rows=weekValues(id).flatMap((w, i) => [
    { period:w.date, group:'CAT01', revenue:Math.round(w.revenue*.26), visitors:Math.round(w.visitors*.27), transactions:Math.round(w.transactions*.27), conversion:price ? .30 : isLabRun(id) ? i<9?.30:Math.max(.26,.30-(i-8)*.003) : isNoEvent(id) ? .30 : i < 9 ? .30 : Math.max(.2,.30-(i-8)*.008), avg_basket:570 },
    { period:w.date, group:'CAT02', revenue:Math.round(w.revenue*.22), visitors:Math.round(w.visitors*.23), transactions:Math.round(w.transactions*.23), conversion:price ? .29 : isLabRun(id) ? i<9?.29:Math.max(.25,.29-(i-8)*.003) : isNoEvent(id) ? .29 : i < 9 ? .29 : Math.max(.19,.29-(i-8)*.009), avg_basket:540 },
    { period:w.date, group:'Ostatní', revenue:Math.round(w.revenue*.52), visitors:Math.round(w.visitors*.50), transactions:Math.round(w.transactions*.50), conversion:.29, avg_basket:580 },
  ])
  if(by==='category')return rows
  const dates=[...new Set(rows.map(row=>row.period))]
  if(by==='total')return dates.map(period=>{const dayRows=rows.filter(row=>row.period===period);return {period,group:'total',revenue:dayRows.reduce((sum,row)=>sum+row.revenue,0),visitors:dayRows.reduce((sum,row)=>sum+row.visitors,0),transactions:dayRows.reduce((sum,row)=>sum+row.transactions,0),conversion:dayRows.reduce((sum,row)=>sum+row.conversion*row.visitors,0)/Math.max(1,dayRows.reduce((sum,row)=>sum+row.visitors,0)),avg_basket:dayRows.reduce((sum,row)=>sum+row.avg_basket*row.transactions,0)/Math.max(1,dayRows.reduce((sum,row)=>sum+row.transactions,0))}})
  const buckets=by==='region'?['REG1','REG2','REG3','REG4']:['ST01','ST02','ST03']
  return dates.flatMap(period=>{const total=rows.filter(row=>row.period===period).reduce((sum,row)=>sum+row.revenue,0);return buckets.map((group)=>{const weekIndex=weeks.findIndex(week=>week.date===period);const affected=price&&group==='REG2';const visitorRate=affected&&weekIndex>=9?1-(weekIndex-8)*.07:1;const share=1/buckets.length;return {period,group,revenue:Math.round(total*share*(affected&&weekIndex>=9?1-(weekIndex-8)*.08:1)),visitors:Math.round(7200*share*visitorRate),transactions:Math.round(2100*share*visitorRate),conversion:.29,avg_basket:570}})})
}
const SERIES = Object.fromEntries([
  ['stockout_share|SUP03',weeks.map((w,i)=>({date:w.date,value:i<9?.04:Math.min(.48,.04+(i-8)*.05)}))],
  ['stockout_share|SUP05',weeks.map((w,i)=>({date:w.date,value:i<9?.05:.05+.01*Math.sin(i)}))],
  ['delivery_delay|SUP03',weeks.map((w,i)=>({date:w.date,value:i<9?1:Math.min(8,1+(i-8)*.8)}))],
  ['competitor_price_index|REG2',weeks.map((w,i)=>({date:w.date,value:i<9?1:Math.max(.83,1-(i-8)*.018)}))],
  ['complaints|out_of_stock',weeks.map((w,i)=>({date:w.date,value:i<9?4:4+(i-8)*2}))],
])
const finding: Findings = { symptom:{metric:'revenue',group:'total',date:'2026-03-02',direction:'down',magnitude_pct:-14,score:.91}, localized:[{metric:'conversion',group:'CAT01',date:'2026-03-02',direction:'down',magnitude_pct:-18,score:.87},{metric:'conversion',group:'CAT02',date:'2026-03-02',direction:'down',magnitude_pct:-16,score:.84}], mechanisms:[{metric:'stockout_share',group:'SUP03',date:'2026-03-02',direction:'up',magnitude_pct:-38,score:.9},{metric:'delivery_delay',group:'SUP03',date:'2026-03-02',direction:'up',magnitude_pct:240,score:.93}], hypotheses:[{cause:'supplier_delay',entity:'SUP03',support:['Zpoždění dodávek SUP03 vzrostlo.','Dostupnost dvou kategorií klesá.'],against:['Kampaň proběhla ve stejném období, ale zvýšila návštěvnost.'],score:.91},{cause:'marketing_campaign',entity:'REG2',support:['Kampaň časově souhlasí s poklesem.'],against:['Nevysvětluje výpadky zásob ani zpoždění SUP03.'],score:.28},{cause:'competitor_price_war',entity:'REG2',support:['Index cen konkurence mírně klesl.'],against:['Pokles je napříč regiony.'],score:.17}],series:SERIES }
const schemaData: Record<string, SchemaTable> = {
 regions:{layer:'dim',priority:'MUST',pk:['region_id'],columns:{region_id:'TEXT',name:'TEXT'},fks:{}}, categories:{layer:'dim',priority:'MUST',pk:['category_id'],columns:{category_id:'TEXT',name:'TEXT',price_sensitivity:'TEXT'},fks:{}},
 stores:{layer:'master',priority:'MUST',pk:['store_id'],columns:{store_id:'TEXT',name:'TEXT',region_id:'TEXT',city:'TEXT'},fks:{region_id:'regions.region_id'}}, suppliers:{layer:'master',priority:'MUST',pk:['supplier_id'],columns:{supplier_id:'TEXT',name:'TEXT',base_lead_time_days:'INTEGER'},fks:{}}, products:{layer:'master',priority:'MUST',pk:['product_id'],columns:{product_id:'TEXT',name:'TEXT',category_id:'TEXT',supplier_id:'TEXT',unit_price:'REAL'},fks:{category_id:'categories.category_id',supplier_id:'suppliers.supplier_id'}}, customers:{layer:'master',priority:'MUST',pk:['customer_id'],columns:{customer_id:'TEXT',home_store_id:'TEXT',segment:'TEXT'},fks:{home_store_id:'stores.store_id'}},
 store_visits_daily:{layer:'event',priority:'MUST',pk:['date','store_id'],columns:{date:'DATE',store_id:'TEXT',visitors:'INTEGER'},fks:{store_id:'stores.store_id'}}, inventory_daily:{layer:'event',priority:'MUST',pk:['date','store_id','product_id'],columns:{date:'DATE',store_id:'TEXT',product_id:'TEXT',stock_open:'INTEGER',received:'INTEGER',sold:'INTEGER',stock_close:'INTEGER'},fks:{store_id:'stores.store_id',product_id:'products.product_id'}}, purchase_orders:{layer:'event',priority:'MUST',pk:['po_id'],columns:{po_id:'TEXT',supplier_id:'TEXT',store_id:'TEXT',product_id:'TEXT',order_date:'DATE',qty_ordered:'INTEGER'},fks:{supplier_id:'suppliers.supplier_id',store_id:'stores.store_id',product_id:'products.product_id'}}, deliveries:{layer:'event',priority:'MUST',pk:['delivery_id'],columns:{delivery_id:'TEXT',po_id:'TEXT',delivered_date:'DATE',qty_delivered:'INTEGER'},fks:{po_id:'purchase_orders.po_id'}}, transactions:{layer:'event',priority:'MUST',pk:['transaction_id'],columns:{transaction_id:'TEXT',date:'DATE',store_id:'TEXT',customer_id:'TEXT',total_amount:'REAL'},fks:{store_id:'stores.store_id',customer_id:'customers.customer_id'}}, transaction_items:{layer:'event',priority:'MUST',pk:['transaction_id','line_no'],columns:{transaction_id:'TEXT',line_no:'INTEGER',product_id:'TEXT',qty:'INTEGER',unit_price:'REAL'},fks:{transaction_id:'transactions.transaction_id',product_id:'products.product_id'}}, complaints:{layer:'event',priority:'MUST',pk:['complaint_id'],columns:{complaint_id:'TEXT',date:'DATE',store_id:'TEXT',reason:'TEXT'},fks:{store_id:'stores.store_id'}}, competitor_price_checks:{layer:'event',priority:'MUST',pk:['check_date','region_id','category_id'],columns:{check_date:'DATE',region_id:'TEXT',category_id:'TEXT',competitor_price_index:'REAL'},fks:{region_id:'regions.region_id',category_id:'categories.category_id'}}, marketing_campaigns:{layer:'event',priority:'MUST',pk:['campaign_id'],columns:{campaign_id:'TEXT',name:'TEXT',region_id:'TEXT'},fks:{region_id:'regions.region_id'}}, supplier_invoices:{layer:'derived',priority:'SHOULD',pk:['invoice_id'],columns:{invoice_id:'TEXT',delivery_id:'TEXT',amount:'REAL'},fks:{delivery_id:'deliveries.delivery_id'}}, nps_surveys:{layer:'derived',priority:'SHOULD',pk:['survey_id'],columns:{survey_id:'TEXT',store_id:'TEXT',score:'INTEGER'},fks:{store_id:'stores.store_id'}},
 }
// číselníky s názvy jako v datasetu (useNames z nich skládá názvy SUP03 -> …)
const NAMED: Record<string, Row[]> = {
  suppliers: ['Pekárna a mlékárna Morava s.r.o.', 'Nápoje a drogerie Vltava s.r.o.', 'Mlékárna a nápoje Bohemia a.s.', 'Masna a pekárna Šumava s.r.o.', 'Zelinářství a masna Haná s.r.o.'].map((name, i) => ({ supplier_id: `SUP0${i + 1}`, name, base_lead_time_days: 3, reliability_rating: 0.95 })),
  regions: ['Praha', 'Jižní Morava', 'Severní Morava', 'Západní Čechy'].map((name, i) => ({ region_id: `REG${i + 1}`, name })),
  categories: ['Pečivo', 'Mléčné', 'Nápoje', 'Ovoce a zelenina'].map((name, i) => ({ category_id: `CAT0${i + 1}`, name, price_sensitivity: i % 2 ? 'high' : 'low' })),
}
const tableRowsData = (name: string): Row[] => NAMED[name] ? NAMED[name] : name==='marketing_campaigns' ? [{campaign_id:'CMP0001',name:'Jarní slevy – Jižní Morava',region_id:'REG2',start_date:'2026-03-16',end_date:'2026-04-05',channel:'leták',budget_czk:420000}] : name==='stores' ? Array.from({length:8},(_,i)=>({store_id:`ST${String(i+1).padStart(2,'0')}`,name:`Krámek ${['Praha-Smíchov','Brno','Plzeň','Ostrava'][i%4]}${i>3?' 2':''}`,region_id:`REG${i%4+1}`,city:['Praha','Brno','Plzeň','Ostrava'][i%4]})) : name==='products' ? Array.from({length:8},(_,i)=>({product_id:`P${String(i+1).padStart(4,'0')}`,name:`Produkt ${i+1}`,category_id:`CAT0${i%4+1}`,supplier_id:`SUP0${i%5+1}`,unit_price:49+i*17})) : [{date:'2026-03-02',store_id:'ST01',product_id:'P0001',stock_open:12,received:0,sold:8,stock_close:4}]
const checksResult = () => checks
export const examples = () => delay<Scenario[]>(EXAMPLES)
export const baseline = () => delay<BaselineSummary>({ regions:[1,2,3,4].map(i=>({region_id:`REG${i}`,name:`Region ${i}`})),categories:Array.from({length:8},(_,i)=>({category_id:`CAT${String(i+1).padStart(2,'0')}`,name:`Kategorie ${i+1}`,price_sensitivity:i<3?'high':'medium'})),suppliers:Array.from({length:8},(_,i)=>({supplier_id:`SUP${String(i+1).padStart(2,'0')}`,name:`Dodavatel ${i+1}`,category_ids:[`CAT${String(i%8+1).padStart(2,'0')}`]})),stores:Array.from({length:12},(_,i)=>({store_id:`ST${String(i+1).padStart(2,'0')}`,name:`Prodejna ${i+1}`,region_id:`REG${i%4+1}`})) })
// bez backendu umí mock jen počet prodejen („30 prodejen“), zbytek nechá a řekne to
export const editScenario = (instruction: string, scenario: Scenario) => {
  const stores = /(\d+)\s*prodej/i.exec(instruction)
  const next = structuredClone(scenario)
  if (stores) next.company.n_stores = Math.min(60, Math.max(2, Number(stores[1])))
  next.interpretation = { ...next.interpretation, status: stores ? 'partial' : 'unsupported', notes: ['Ukázková data: úprava větou umí jen počet prodejen.'], unsupported_parts: stores ? [] : [instruction] }
  return delay<Scenario>(next)
}
export const interpret = (text: string) => delay<Scenario>(text.toLowerCase().includes('cenov') ? baseScenario('price_war','competitor_price_war') : text.toLowerCase().includes('nic se nestalo') ? baseScenario('no_event') : baseScenario('supplier_delay','supplier_delay'))
const LAB_ID='supplier_delay-s42-delay2'
const LAB_META=meta(LAB_ID,'supplier_delay_delay2',42)
const NONE_ID='no_event-s42-mock'
const NONE_META=meta(NONE_ID,'no_event',42)
const generatedRuns=new Map<string,{meta:RunMeta;scenario:Scenario}>()
export const createRun = (scenario?: Scenario) => { const event=scenario?.events.find(e=>e.type==='supplier_delay'); const id=!scenario?.events.length?NONE_ID:scenario?.events.some(e=>e.type==='competitor_price_war') ? PRICE_ID : event&&Number(event.params.max_delay_days)<=2 ? LAB_ID : `supplier_delay-s${scenario?.seed ?? 42}-mock`; activeRun=id; if(scenario)generatedRuns.set(id,{meta:meta(id,scenario.scenario_id,scenario.seed),scenario:structuredClone(scenario)}); return delay<RunResult>({run_id:id,checks:checksResult(),timings:{baseline:.1,sim:.8,total:1.4}}) }
export const blind = () => delay<BlindRun[]>(['B1','B2','B3','B4'].map(id=>({...meta(id,id,2026),has_answer:true})))
export const listRuns = () => delay<RunMeta[]>([BASE_META,PRICE_META,LAB_META,NONE_META,...[...generatedRuns.values()].map(value=>value.meta)])
export const run = (id = activeRun) => delay(generatedRuns.has(id)?{...generatedRuns.get(id)!,checks:checksResult()}:{meta:id===PRICE_ID?PRICE_META:id===LAB_ID?LAB_META:id===NONE_ID?NONE_META:BASE_META,scenario:id===PRICE_ID?EXAMPLES[1]:id===LAB_ID?{...structuredClone(EXAMPLES[0]),events:EXAMPLES[0].events.map(e=>({...e,params:{...e.params,max_delay_days:2}}))}:id===NONE_ID?EXAMPLES[2]:EXAMPLES[0],checks:checksResult()})
export const schema = () => delay<Record<string,SchemaTable>>(schemaData)
export const tables = () => delay<TableInfo[]>(Object.entries(schemaData).map(([name,s])=>({name,layer:s.layer,rows:tableRowsData(name).length})))
export const tableRows = (_id?:string,name='inventory_daily',limit=100,offset=0) => delay<Row[]>(tableRowsData(name).slice(offset,offset+limit))
export const decompose = (id?:string,by='category') => delay<DecompRow[]>(decompRows(id,by))
export const investigate = (id?:string) => delay<Findings>(isNoEvent(id)?{symptom:null,localized:[],mechanisms:[],hypotheses:[{cause:'none',entity:null,support:['Nebyl zjištěn statisticky významný bod zlomu.'],against:[],score:.84}],series:{}}:isPriceRun(id)?{...finding,symptom:{...finding.symptom!,group:'REG2',magnitude_pct:-12},localized:[{metric:'visitors',group:'REG2',date:'2026-03-02',direction:'down',magnitude_pct:-18,score:.88}],mechanisms:[{metric:'competitor_price_index',group:'REG2',date:'2026-03-02',direction:'down',magnitude_pct:-16,score:.9}],hypotheses:[{cause:'competitor_price_war',entity:'REG2',support:['Návštěvnost v REG2 po březnu klesá.','Index cen konkurence se snížil.'],against:['Pokles cenové konkurence nezasahuje ostatní regiony.'],score:.9},{cause:'supplier_delay',entity:'SUP03',support:['Dodávky se zpozdily.'],against:['Dostupnost zásob zůstává stabilní.'],score:.18}],series:{...SERIES,'stockout_share|SUP03':weeks.map(w=>({date:w.date,value:.04}))}}:finding)
export const truth = (id?:string) => delay<GroundTruth>(id==='B3'||id===NONE_ID?{events:[],propagation:[],counterfactual:{revenue_actual:1,revenue_cf:1,gap_pct:0}}:isPriceRun(id)?{events:[{event_id:'E1',type:'competitor_price_war',role:'cause',entity:'REG2',start_day:59,start_date:'2026-03-01',params:{region_id:'REG2',price_cut_pct:15}}],propagation:[{region_id:'REG2'}],counterfactual:{revenue_actual:0.879,revenue_cf:1,gap_pct:-12.1}}:{events:[{event_id:'E1',type:'supplier_delay',role:'cause',entity:'SUP03',start_day:59,start_date:'2026-03-01',params:{supplier_id:'SUP03',max_delay_days:6}}],propagation:[{category_id:'CAT01'},{category_id:'CAT02'}],counterfactual:{revenue_actual:0.862,revenue_cf:1,gap_pct:-13.8}})
export const counterfactual = (id?:string) => delay<CounterfactualRow[]>(weekValues(id).map((w,i)=>{const cf=Math.round(w.revenue*(isNoEvent(id)||i<9?1:isPriceRun(id)?1.12:isLabRun(id)?1.04:1.14));return {date:w.date,group:'total',revenue_actual:w.revenue,revenue_cf:cf,gap_abs:cf-w.revenue,gap_pct:cf?(cf-w.revenue)/cf*100:0}}))
export const compare = (aId?:string,bId?:string) => { const aWeeks=weekValues(aId),bWeeks=weekValues(bId);const revenue=aWeeks.map((a,index)=>({period:a.date,a:a.revenue,b:bWeeks[index]?.revenue??a.revenue}));const aRevenue=revenue.reduce((sum,row)=>sum+row.a,0),bRevenue=revenue.reduce((sum,row)=>sum+row.b,0);const metrics=[{name:'Tržby celkem',a:aRevenue,b:bRevenue},{name:'Návštěvnost',a:aWeeks.reduce((sum,row)=>sum+row.visitors,0),b:bWeeks.reduce((sum,row)=>sum+row.visitors,0)},{name:'Konverze',a:.26,b:isPriceRun(bId) ? .29 : .28},{name:'Průměrný košík',a:558,b:565},{name:'Dny bez zásob (store×produkt×den)',a:1920,b:810},{name:'Průměrné zpoždění dodávek (dny)',a:0.42,b:isPriceRun(bId)?0.4:0.2},{name:'Počet stížností',a:6400,b:isPriceRun(bId)?6900:5500}].map(item=>({name:item.name,a:item.a,b:item.b,diff:item.b-item.a,diff_pct:item.a?(item.b-item.a)/item.a*100:0}));return delay<CompareResult>({metrics,revenue}) }
export const agent = (id = 'B1') => delay<AgentRun>({log:[{ts:'2026-11-27T18:00:01Z',tool:'query_dataset',args:{sql:id==='B2'?'SELECT region_id, AVG(competitor_price_index) FROM competitor_price_checks GROUP BY region_id':'SELECT supplier_id, AVG(delay_days) FROM deliveries GROUP BY supplier_id'},result_preview:id==='B2'?'REG2: index cen 0.84':'SUP03: 7.8 dne'}],answer:{primary_cause:{type:id==='B2'?'competitor_price_war':id==='B3'?'none':'supplier_delay',entity:id==='B2'?'REG2':id==='B3'?null:'SUP03'},confidence:.84},score:{total:id==='B4'?94:82,breakdown:{cause_type:28,entity:18,timing:13,scope:15,evidence:8},notes:['Důkazy jsou podložené dotazy nad datasetem.']}})

// ---------- grafy na míru (mock) ----------
const ROLE_MOCK: RoleInfo[] = [
  { role: 'sales', label: 'Obchod', charts: [{ id: 'm_rev', title: 'Denní tržby podle regionu' }] },
  { role: 'logistics', label: 'Nákup a logistika', charts: [{ id: 'm_delay', title: 'Průměrné zpoždění dodávek podle dodavatele' }] },
  { role: 'care', label: 'Zákaznická péče', charts: [{ id: 'm_nps', title: 'NPS celé sítě po týdnech' }] },
  { role: 'management', label: 'Vedení', charts: [{ id: 'm_store', title: 'Tržby podle prodejny' }] },
]
const mockChart = (id: string, title: string, rows: Row[], x: string, y: string[], series: string | null, chart_type: ChartResult['chart_type'], y_label: string): ChartResult =>
  ({ id, title, description: 'Ukázková data (bez backendu).', chart_type, sql: 'SELECT …', x, y, series, y_label, rows, error: null })
export const views = () => delay<RoleInfo[]>(ROLE_MOCK)
export const roleViews = (role: string) => delay<ChartResult[]>(
  role === 'logistics' ? [mockChart('m_delay', 'Průměrné zpoždění dodávek podle dodavatele', weeks.flatMap((w, i) => ['SUP03', 'SUP05'].map(s => ({ tyden: w.date, dodavatel: s, zpozdeni_dny: s === 'SUP03' && i > 8 ? Math.min(6, (i - 8) * 0.6) : 0.2 }))), 'tyden', ['zpozdeni_dny'], 'dodavatel', 'line', 'dny')]
  : role === 'care' ? [mockChart('m_nps', 'NPS celé sítě po týdnech', weeks.map((w, i) => ({ tyden: w.date, nps: i > 9 ? 12 : 38 })), 'tyden', ['nps'], null, 'line', 'NPS')]
  : role === 'management' ? [mockChart('m_store', 'Tržby podle prodejny', ['Praha-Smíchov', 'Brno', 'Ostrava', 'Plzeň'].map((p, i) => ({ prodejna: p, trzby: 28_000_000 - i * 3_000_000 })), 'prodejna', ['trzby'], null, 'bar', 'Kč')]
  : [mockChart('m_rev', 'Denní tržby podle regionu', weeks.flatMap(w => ['Praha', 'Jižní Morava'].map(r => ({ tyden: w.date, region: r, trzby: Math.round(w.revenue / 14) }))), 'tyden', ['trzby'], 'region', 'line', 'Kč za den')])
export const aiChart = (question: string) => delay<ChartResult>(mockChart('ai', `AI: ${question}`, weeks.map(w => ({ tyden: w.date, trzby: Math.round(w.revenue / 7) })), 'tyden', ['trzby'], null, 'area', 'Kč za den'))

// ---------- Lab: křivka dopadu (mock) – tvar S: malé hodnoty skoro nic, pak zlom, pak zploštění ----------
export const sweep = (body: { event_id: string; field: string; values: number[]; seeds: number }) => delay<SweepResult>({
  event_id: body.event_id, field: body.field, original: 6, seeds: body.seeds,
  points: body.values.map((v) => {
    const p50 = -9 / (1 + Math.exp(-(v - 6) / 2)) + 9 / (1 + Math.exp(3))
    const spread = body.seeds > 1 ? 0.4 : 0
    return { value: v, impact_pct: { p10: p50 - spread, p50, p90: p50 + spread },
      metrics: { revenue: 186_000_000 * (1 + p50 / 100), visitors: 1_730_000, conversion: 0.64 + p50 / 400, avg_basket: 169, stockout_days: 1000 + v * 1000, complaints: 4500 + v * 260 } }
  }),
})

// ---------- mapa dat (mock) ----------
export const graph = () => {
  const nodes: DataGraph['nodes'] = []
  const links: DataGraph['links'] = []
  const add = (id: string, type: DataGraph['nodes'][number]['type'], name: string, revenue: number, category: string | null = null) => nodes.push({ id, type, name, category, revenue })
  const link = (source: string, target: string, type: DataGraph['links'][number]['type'], revenue: number) => links.push({ source, target, type, revenue })
  const num = (i: number) => String(i + 1).padStart(2, '0')
  for (let i = 0; i < 4; i++) add(`REG${i + 1}`, 'region', `Region ${i + 1}`, 3_000_000)
  for (let i = 0; i < 8; i++) add(`CAT${num(i)}`, 'category', `Kategorie ${i + 1}`, 1_500_000, `CAT${num(i)}`)
  for (let i = 0; i < 8; i++) add(`SUP${num(i)}`, 'supplier', `Dodavatel ${i + 1}`, 1_500_000)
  for (let i = 0; i < 12; i++) {
    add(`ST${num(i)}`, 'store', `Prodejna ${i + 1}`, 1_000_000)
    link(`ST${num(i)}`, `REG${(i % 4) + 1}`, 'store_region', 1_000_000)
    for (let c = 0; c < 8; c++) link(`ST${num(i)}`, `CAT${num(c)}`, 'store_category', 125_000)
  }
  for (let i = 0; i < 48; i++) {
    const category = `CAT${num(i % 8)}`
    add(`P${num(i)}`, 'product', `Produkt ${i + 1}`, 100_000 + (i % 7) * 30_000, category)
    link(`P${num(i)}`, category, 'product_category', 250_000)
    link(`P${num(i)}`, `SUP${num((i + Math.floor(i / 8)) % 8)}`, 'product_supplier', 250_000)
  }
  return delay<DataGraph>({ nodes, links })
}

export const demo = () => delay<DemoInfo>({ run_id: SUPPLIER_ID, ready: true })
