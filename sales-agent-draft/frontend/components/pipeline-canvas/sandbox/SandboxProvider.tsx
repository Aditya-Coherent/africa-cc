'use client'
import { useEffect, useRef, useState } from 'react'
import PipelineCanvas from '../index'
import { loadRecording, type ReplayMeta } from './replay-loader'
import type { PipelineData } from '../types'

const RECORDING_URL = '/recordings/0a27200bfd514d64b86c437f110b4d36.jsonl'

export function SandboxProvider() {
  const [frames, setFrames] = useState<PipelineData[]>([])
  const [meta, setMeta] = useState<ReplayMeta | null>(null)
  const [loading, setLoading] = useState(false)
  const [loadError, setLoadError] = useState<string | null>(null)

  const [frameIdx, setFrameIdx] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [speed, setSpeed] = useState(1)
  const intervalRef = useRef<ReturnType<typeof setInterval> | null>(null)

  useEffect(() => {
    setLoading(true)
    setLoadError(null)
    loadRecording(RECORDING_URL)
      .then(({ frames, meta }) => {
        setFrames(frames)
        setMeta(meta)
      })
      .catch(err => setLoadError(String(err.message || err)))
      .finally(() => setLoading(false))
  }, [])

  const totalFrames = frames.length

  useEffect(() => {
    if (!playing || totalFrames === 0) {
      if (intervalRef.current) clearInterval(intervalRef.current)
      return
    }
    intervalRef.current = setInterval(() => {
      setFrameIdx((idx) => {
        if (idx >= totalFrames - 1) {
          setPlaying(false)
          return idx
        }
        return idx + 1
      })
    }, 600 / speed)
    return () => { if (intervalRef.current) clearInterval(intervalRef.current) }
  }, [playing, speed, totalFrames])

  const frame = totalFrames > 0 ? frames[Math.min(frameIdx, totalFrames - 1)] : null

  return (
    <div style={{ display: 'flex', flexDirection: 'column', width: '100%', height: '100vh' }}>
      <div style={{
        display: 'flex',
        alignItems: 'center',
        gap: 12,
        padding: '10px 16px',
        background: 'var(--surface)',
        borderBottom: '1px solid var(--border)',
        fontFamily: 'var(--font-sans, ui-sans-serif, system-ui)',
      }}>
        <button
          onClick={() => setPlaying(p => !p)}
          disabled={totalFrames === 0}
          style={{ padding: '6px 14px', background: playing ? 'var(--red)' : 'var(--accent)', color: 'white', border: 'none', borderRadius: 6, fontSize: 12, fontWeight: 600, cursor: 'pointer', opacity: totalFrames === 0 ? 0.5 : 1 }}
        >
          {playing ? 'Pause' : 'Play'}
        </button>
        <button
          onClick={() => { setPlaying(false); setFrameIdx(0) }}
          style={{ padding: '6px 14px', background: 'var(--surface-2)', color: 'var(--text)', border: '1px solid var(--border)', borderRadius: 6, fontSize: 12, fontWeight: 600, cursor: 'pointer' }}
        >
          Reset
        </button>
        <input
          type="range"
          min={0}
          max={Math.max(0, totalFrames - 1)}
          value={frameIdx}
          onChange={e => setFrameIdx(parseInt(e.target.value, 10))}
          style={{ flex: 1, maxWidth: 400 }}
          disabled={totalFrames === 0}
        />
        <span style={{ fontSize: 12, color: 'var(--text-muted)', minWidth: 90 }}>
          Frame {Math.min(frameIdx + 1, totalFrames)}/{totalFrames}
        </span>
        <select
          value={speed}
          onChange={e => setSpeed(parseFloat(e.target.value))}
          style={{ padding: '4px 8px', borderRadius: 4, border: '1px solid var(--border)', fontSize: 12, background: 'var(--surface)', color: 'var(--text)' }}
        >
          <option value={0.5}>0.5×</option>
          <option value={1}>1×</option>
          <option value={2}>2×</option>
          <option value={4}>4×</option>
          <option value={8}>8×</option>
        </select>
        {meta && (
          <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>
            run {meta.runId.slice(0, 8)}… · {meta.totalEvents} events · {Math.round(meta.durationMs / 1000)}s real time
          </span>
        )}
        {loading && (
          <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>loading recording…</span>
        )}
        {loadError && (
          <span style={{ fontSize: 12, color: 'var(--red)' }}>error: {loadError}</span>
        )}
        {frame && (
          <span style={{ fontSize: 12, color: 'var(--text-muted)', marginLeft: 'auto' }}>{frame.current_step}</span>
        )}
      </div>
      <div style={{ flex: 1, position: 'relative' }}>
        {frame ? (
          <PipelineCanvas pipeline={frame} />
        ) : (
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100%', color: 'var(--text-muted)', fontFamily: 'var(--font-sans, ui-sans-serif, system-ui)', fontSize: 13 }}>
            {loading ? 'Loading pipeline recording…' : loadError ? `Failed to load: ${loadError}` : 'No frames'}
          </div>
        )}
      </div>
    </div>
  )
}
