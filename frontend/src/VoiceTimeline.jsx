import { useEffect, useRef, useState } from 'react'
import { ArrowLeft, ArrowRight } from 'lucide-react'
import { editorButton } from './ScriptEditor'

export const timestamp = value => {
  const hundredths = Math.round(Math.max(0, Number(value) || 0) * 100)
  return `${Math.floor(hundredths / 6000)}:${((hundredths % 6000) / 100).toFixed(2).padStart(5, '0')}`
}

export function voiceTrackCues(blocks, pageNumber, measured = []) {
  if (measured.length) {
    const byId = new Map(blocks.map(block => [String(block.id), block]))
    return measured.filter(cue => byId.has(String(cue.id))).map(cue => ({
      ...cue, text: byId.get(String(cue.id)).tamil_text || '',
    }))
  }
  const clips = blocks.filter(block => (block.audio_path || block.audio_url) && Number(block.duration) > 0)
  let time = 0
  return clips.map((block, index) => {
    const previous = clips[index - 1]
    if (previous) {
      const a = pageNumber(previous)
      const b = pageNumber(block)
      time += a != null && b != null && a !== b ? 0.95 : previous.speaker && block.speaker && previous.speaker !== block.speaker ? 0.75 : 0.35
    }
    const start = time
    time += Number(block.duration)
    return { id: block.id, start, end: time, text: block.tamil_text || block.text || '' }
  })
}

export function VoiceTimeline({ clips, activeId, onSelect, onResizeStart, onMove, playback, onSeek, children }) {
  const [zoom, setZoom] = useState(64)
  const viewport = useRef(null)
  const selected = useRef(null)
  useEffect(() => {
    if (!selected.current || !viewport.current) return
    const clip = selected.current
    const container = viewport.current
    const left = clip.offsetLeft
    if (left < container.scrollLeft || left + clip.offsetWidth > container.scrollLeft + container.clientWidth) {
      container.scrollLeft = Math.max(0, left - container.clientWidth / 3)
    }
  }, [activeId, zoom])

  const length = clips.at(-1)?.end || 0
  const active = clips.find(clip => clip.block.id === activeId)
  const playedClip = clips.find(clip => String(clip.block.id) === String(playback?.id))
  const playhead = Number.isFinite(playback?.time) ? playback.time :
    playedClip ? playedClip.start + Math.min(playedClip.duration, playback.offset) : null
  const interval = Math.max(1, Math.ceil(100 / zoom), Math.ceil(length / 120))
  const ticks = Array.from({ length: Math.floor(length / interval) + 1 }, (_, index) => index * interval)
  return (
    <section aria-label="Story timeline" className="min-w-0 border-b border-white/10 bg-[#0f1014] p-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-semibold">Story timeline <span className="ml-1 font-mono text-xs text-zinc-400">{timestamp(length)}</span></h3>
        <label className="flex items-center gap-2 text-xs text-zinc-300">Timeline zoom
          <input aria-label="Timeline zoom" type="range" min="24" max="160" step="4" value={zoom} onChange={event => setZoom(Number(event.target.value))} />
        </label>
      </div>
      <p className="mb-2 text-xs text-zinc-400">Solid bars use generated audio. Dashed bars are estimates. Manual durations set the clip width.</p>
      <div ref={viewport} tabIndex={0} aria-label="Scrollable timeline clips" className="overflow-x-auto rounded-lg border border-white/10 bg-[#0b0c10]">
        <div className="relative min-w-full" style={{ width: Math.max(1, length * zoom) }}>
          <div className="relative h-7 border-b border-white/10 font-mono text-[10px] text-zinc-400">
            {ticks.map(time => <span key={time} className="absolute inset-y-0 border-l border-white/15 pl-1 pt-1" style={{ left: time * zoom }}>{timestamp(time)}</span>)}
          </div>
          <div className="relative h-18">
            {clips.map(clip => {
              const chosen = clip.block.id === activeId
              return <div key={clip.block.id} ref={chosen ? selected : null} className="absolute top-0 h-full" style={{ left: clip.start * zoom, width: clip.duration * zoom }}>
                <button type="button" aria-pressed={chosen} aria-label={clip.label} title={`${clip.label} · ${timestamp(clip.start)}–${timestamp(clip.end)} · ${clip.duration.toFixed(2)} s`}
                  onClick={() => onSelect(clip.block)}
                  className={`h-full w-full overflow-hidden rounded border px-1 text-left text-xs ${clip.generated ? '' : 'border-dashed'} ${chosen ? 'border-[#b7f34a] bg-[#b7f34a]/20 text-[#e6f8cd]' : 'border-white/25 bg-[#242331] text-zinc-200'}`}>
                  <span className="block truncate font-semibold">{clip.label}</span>
                  <span className="block truncate font-mono">{clip.duration.toFixed(2)} s</span>
                </button>
                <span onPointerDown={event => onResizeStart(event, clip.block, clip.duration, zoom)} title="Drag to trim this clip" className="absolute inset-y-0 right-0 w-2 cursor-ew-resize touch-none border-r border-white/25" />
              </div>
            })}
          </div>
          {playhead != null && <span aria-label="Playback position" className="pointer-events-none absolute inset-y-0 w-0.5 bg-[#b7f34a]" style={{ left: playhead * zoom }} />}
        </div>
      </div>
      {onSeek && <label className="mt-2 flex flex-wrap items-center gap-2 text-xs text-zinc-300">Audio position
        <input aria-label="Seek full voice audio" type="range" min="0" max={playback.total} step="0.01" value={Math.min(playback.time, playback.total)} onChange={event => onSeek(Number(event.target.value))} className="min-w-20 flex-1" />
        <span className="font-mono">{timestamp(playback.time)} / {timestamp(playback.total)}</span>
      </label>}
      {playback?.text && <p lang="ta" className="mt-2 rounded bg-black/35 p-2 text-sm text-zinc-100">{playback.text}</p>}
      {active && <div className="mt-3 flex flex-wrap items-center gap-2 text-xs text-zinc-300">
        <span>{active.label} · {timestamp(active.start)}–{timestamp(active.end)} · {active.generated ? `Audio ${active.generated.toFixed(2)} s` : 'Estimated audio'}{active.manual ? ' · Manual trim' : ''}</span>
        <button type="button" className={editorButton} disabled={active.index === 0} onClick={() => onMove(active.index, -1)}><ArrowLeft size={13} /> Move earlier</button>
        <button type="button" className={editorButton} disabled={active.index === clips.length - 1} onClick={() => onMove(active.index, 1)}><ArrowRight size={13} /> Move later</button>
      </div>}
      <div className="mt-3">{children}</div>
    </section>
  )
}
