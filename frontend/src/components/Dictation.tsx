// Diktování hlasem: nahraje mikrofon, backend ho přepíše lokálním modelem a text vrátí do pole.
// Zvuk jde jen na vlastní backend a nikam se neukládá.
import { Button } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { Check, Mic, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { api } from '../api/client.ts'

const MAX_SECONDS = 120
// Chrome, Edge a Firefox nahrávají webm, Safari (Mac, iPhone) jen mp4 – backend umí obojí
const FORMATS = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg;codecs=opus']

/** Připojí nadiktovaný text za to, co už v poli je. */
export const joinText = (before: string, added: string) => (before.trim() ? `${before.trimEnd()} ${added}` : added)

let cancelActive: (() => void) | null = null      // nahrává se vždy jen do jednoho pole

type State = 'idle' | 'starting' | 'recording' | 'transcribing'

function microphoneError(error: unknown) {
  const name = error instanceof DOMException ? error.name : ''
  if (name === 'NotAllowedError') return 'Prohlížeč nemá povolený mikrofon. Povolte ho u adresy stránky (na Macu i v Nastavení systému → Soukromí → Mikrofon).'
  if (name === 'NotFoundError') return 'Nenašel se žádný mikrofon.'
  if (name === 'NotReadableError') return 'Mikrofon používá jiná aplikace.'
  return error instanceof Error ? error.message : 'Nahrávání se nepodařilo spustit.'
}

export default function Dictation({ onText, disabled = false }: { onText: (text: string) => void; disabled?: boolean }) {
  const speech = useQuery({ queryKey: ['speech'], queryFn: api.speechStatus, staleTime: 30_000 })
  const [state, setState] = useState<State>('idle')
  const [seconds, setSeconds] = useState(0)
  const [message, setMessage] = useState('')
  const session = useRef<{ recorder: MediaRecorder; stream: MediaStream; audio: AudioContext; timer: number; frame: number; send: boolean } | null>(null)
  const meter = useRef<HTMLSpanElement>(null)
  const alive = useRef(true)
  const callback = useRef(onText)
  callback.current = onText

  const stop = (send: boolean) => {
    const current = session.current
    if (!current) return
    current.send = send
    if (current.recorder.state !== 'inactive') current.recorder.stop()
  }

  useEffect(() => {
    alive.current = true
    return () => { alive.current = false; stop(false) }   // odchod ze stránky nahrávání zahodí a mikrofon uvolní
  }, [])

  const transcribe = async (blob: Blob) => {
    setState('transcribing')
    try {
      const result = await api.transcribe(blob)
      if (!alive.current) return
      if (result.text) callback.current(result.text)
      else setMessage('V nahrávce jsem nezaslechl žádnou řeč. Zkuste to znovu blíž k mikrofonu.')
    } catch (error) {
      if (alive.current) setMessage(error instanceof Error ? error.message : 'Přepis se nepodařil.')
    } finally {
      if (alive.current) setState('idle')
    }
  }

  const start = async () => {
    setMessage('')
    if (!speech.data?.available) {
      const fresh = await speech.refetch()              // mezitím mohl někdo model stáhnout
      if (!fresh.data?.available) { setMessage(fresh.data?.reason ?? fresh.error?.message ?? 'Diktování teď není dostupné.'); return }
    }
    if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
      setMessage('Tento prohlížeč neumí nahrávat zvuk (nebo stránka neběží na localhost či https).')
      return
    }
    cancelActive?.()
    setState('starting')
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } })
      if (!alive.current) { stream.getTracks().forEach((track) => track.stop()); return }
      const mimeType = FORMATS.find((format) => MediaRecorder.isTypeSupported(format))
      const recorder = new MediaRecorder(stream, mimeType ? { mimeType } : undefined)
      const chunks: Blob[] = []
      // ukazatel hlasitosti, aby bylo vidět, že mikrofon opravdu slyší
      const audio = new AudioContext()
      const analyser = audio.createAnalyser()
      analyser.fftSize = 512
      audio.createMediaStreamSource(stream).connect(analyser)
      const samples = new Uint8Array(analyser.fftSize)
      const began = Date.now()
      const current = { recorder, stream, audio, timer: 0, frame: 0, send: true }
      const level = () => {
        analyser.getByteTimeDomainData(samples)
        const peak = samples.reduce((max, value) => Math.max(max, Math.abs(value - 128)), 0)
        if (meter.current) meter.current.style.width = `${Math.min(100, (peak / 64) * 100)}%`
        current.frame = requestAnimationFrame(level)
      }
      recorder.ondataavailable = (event) => { if (event.data.size) chunks.push(event.data) }
      recorder.onstop = () => {
        window.clearInterval(current.timer)
        cancelAnimationFrame(current.frame)
        stream.getTracks().forEach((track) => track.stop())
        void audio.close()
        if (session.current === current) session.current = null
        if (!alive.current) return
        if (current.send && chunks.length) void transcribe(new Blob(chunks, { type: recorder.mimeType || mimeType }))
        else setState('idle')
      }
      session.current = current
      cancelActive = () => stop(false)
      recorder.start(1000)
      setSeconds(0)
      setState('recording')
      current.timer = window.setInterval(() => {
        const elapsed = Math.floor((Date.now() - began) / 1000)
        setSeconds(elapsed)
        if (elapsed >= MAX_SECONDS) stop(true)
      }, 250)
      level()
    } catch (error) {
      if (alive.current) { setState('idle'); setMessage(microphoneError(error)) }
    }
  }

  return (
    <div className="dictation">
      {state === 'recording' ? (
        <div className="row" onKeyDown={(event) => { if (event.key === 'Escape') stop(false) }}>
          <span className="record-dot" aria-hidden />
          <span className="body-text" role="status">Nahrávám {Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, '0')}</span>
          <span className="meter" aria-hidden><span ref={meter} style={{ width: 0 }} /></span>
          <Button size="compact-sm" leftSection={<Check size={13} />} onClick={() => stop(true)} autoFocus>Hotovo</Button>
          <Button size="compact-sm" variant="default" leftSection={<X size={13} />} onClick={() => stop(false)}>Zrušit</Button>
        </div>
      ) : (
        <div className="row">
          <Button type="button" size="compact-sm" variant="default" leftSection={<Mic size={13} />} disabled={disabled}
            loading={state !== 'idle'} onClick={() => void start()}>Diktovat</Button>
          {state === 'transcribing' && <span className="hint" role="status">Přepisuji nahrávku… napoprvé se načítá model, chvíli to potrvá.</span>}
        </div>
      )}
      {message && <p className="hint dictation-message" role="alert">{message}</p>}
    </div>
  )
}
