import { useRef, useState } from 'react'
import { Mic, Square } from 'lucide-react'

function writeAscii(view: DataView, offset: number, str: string) {
  for (let i = 0; i < str.length; i += 1) {
    view.setUint8(offset + i, str.charCodeAt(i))
  }
}

function encodeMono16BitWav(samples: Float32Array, sampleRate: number): Blob {
  const numSamples = samples.length
  const buffer = new ArrayBuffer(44 + numSamples * 2)
  const view = new DataView(buffer)

  writeAscii(view, 0, 'RIFF')
  view.setUint32(4, 36 + numSamples * 2, true)
  writeAscii(view, 8, 'WAVE')
  writeAscii(view, 12, 'fmt ')
  view.setUint32(16, 16, true) // PCM chunk size
  view.setUint16(20, 1, true) // PCM format
  view.setUint16(22, 1, true) // Mono
  view.setUint32(24, sampleRate, true)
  view.setUint32(28, sampleRate * 2, true) // Byte rate
  view.setUint16(32, 2, true) // Block align
  view.setUint16(34, 16, true) // Bits per sample
  writeAscii(view, 36, 'data')
  view.setUint32(40, numSamples * 2, true)

  let offset = 44
  for (let i = 0; i < numSamples; i += 1) {
    const clamped = Math.max(-1, Math.min(1, samples[i]))
    view.setInt16(offset, clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff, true)
    offset += 2
  }

  return new Blob([buffer], { type: 'audio/wav' })
}

async function convertBlobToWavFile(blob: Blob): Promise<File> {
  const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
  if (!AudioCtx) {
    return new File([blob], 'recording.webm', { type: blob.type || 'audio/webm' })
  }

  const audioCtx = new AudioCtx()
  try {
    const arrayBuffer = await blob.arrayBuffer()
    const decoded = await audioCtx.decodeAudioData(arrayBuffer.slice(0))
    const targetRate = 16000
    const targetLength = Math.max(1, Math.ceil(decoded.duration * targetRate))

    let monoSamples: Float32Array
    if (typeof OfflineAudioContext !== 'undefined') {
      const offline = new OfflineAudioContext(1, targetLength, targetRate)
      const source = offline.createBufferSource()
      source.buffer = decoded
      source.connect(offline.destination)
      source.start(0)
      const rendered = await offline.startRendering()
      monoSamples = rendered.getChannelData(0)
    } else {
      // Linear resample fallback to 16kHz mono
      const input = decoded.getChannelData(0)
      monoSamples = new Float32Array(targetLength)
      const ratio = input.length / targetLength
      for (let i = 0; i < targetLength; i += 1) {
        monoSamples[i] = input[Math.min(input.length - 1, Math.floor(i * ratio))]
      }
    }

    const wavBlob = encodeMono16BitWav(monoSamples, targetRate)
    return new File([wavBlob], 'recording.wav', { type: 'audio/wav' })
  } catch {
    return new File([blob], 'recording.webm', { type: blob.type || 'audio/webm' })
  } finally {
    void audioCtx.close().catch(() => {})
  }
}

export function VoiceRecorder({ onRecording, label = 'Record a voice note', maxSeconds = 45 }: { onRecording: (file: File) => void; label?: string; maxSeconds?: number }) {
  const recorder = useRef<MediaRecorder | null>(null)
  const chunks = useRef<BlobPart[]>([])
  const [recording, setRecording] = useState(false)
  const [seconds, setSeconds] = useState(0)
  const timer = useRef<number | undefined>(undefined)

  const start = async () => {
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
      window.dispatchEvent(new CustomEvent('kharcha-toast', { detail: 'Microphone recording is unavailable here. Type a note or upload a WAV/MP3 recording instead.' }))
      return
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      const media = new MediaRecorder(stream)
      recorder.current = media
      chunks.current = []
      media.ondataavailable = (event) => { if (event.data.size) chunks.current.push(event.data) }
      media.onstop = () => {
        const blob = new Blob(chunks.current, { type: media.mimeType || 'audio/webm' })
        stream.getTracks().forEach((track) => track.stop())
        if (!blob.size) return
        void convertBlobToWavFile(blob).then((wavFile) => onRecording(wavFile))
      }
      media.start()
      setRecording(true)
      setSeconds(0)
      timer.current = window.setInterval(() => setSeconds((value) => {
        if (value + 1 >= maxSeconds) { window.clearInterval(timer.current); media.stop(); setRecording(false); return maxSeconds }
        return value + 1
      }), 1000)
    } catch {
      window.dispatchEvent(new CustomEvent('kharcha-toast', { detail: 'Microphone permission was not granted. You can still use the text fallback or upload a WAV file.' }))
    }
  }

  const stop = () => {
    window.clearInterval(timer.current)
    if (recorder.current?.state === 'recording') recorder.current.stop()
    setRecording(false)
  }

  return <button type="button" className={`mic-button ${recording ? 'is-recording' : ''}`} onClick={recording ? stop : start} aria-label={recording ? 'Stop recording' : label} title={recording ? 'Stop recording' : label}>
    {recording ? <Square size={19} fill="currentColor" /> : <Mic size={20} />}
    <span>{recording ? `Stop · 0:${String(seconds).padStart(2, '0')}` : label}</span>
  </button>
}
