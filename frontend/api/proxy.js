// Proxy /api/* -> backend na VPS.  Vercel "external rewrite" utne spojení po ~120 s, ale generování
// velké firmy (LLM + simulace) trvá i přes 2 minuty. Funkce má maxDuration 300 s (vercel.json).
// Původní cesta přichází v ?__path=… (rewrite ve vercel.json), ostatní query parametry se předají dál.
const BACKEND = process.env.BACKEND_URL || 'http://51.210.148.80:8010'

async function handler(request) {
  const url = new URL(request.url)
  const path = url.searchParams.get('__path') || ''
  url.searchParams.delete('__path')
  const qs = url.searchParams.toString()
  const target = `${BACKEND}/api/${path}${qs ? `?${qs}` : ''}`

  const headers = new Headers(request.headers)
  for (const h of ['host', 'connection', 'content-length', 'accept-encoding']) headers.delete(h)

  const hasBody = !['GET', 'HEAD'].includes(request.method)
  const res = await fetch(target, {
    method: request.method,
    headers,
    body: hasBody ? await request.arrayBuffer() : undefined,
    signal: AbortSignal.timeout(295_000),
  })
  const out = new Headers(res.headers)
  for (const h of ['content-encoding', 'content-length', 'transfer-encoding', 'connection']) out.delete(h)
  return new Response(res.body, { status: res.status, headers: out })
}

export const GET = handler
export const POST = handler
export const PUT = handler
export const PATCH = handler
export const DELETE = handler
