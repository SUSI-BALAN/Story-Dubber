import { Download, Film, FolderOpen, X } from 'lucide-react'
import { editorButton } from './ScriptEditor'

const resolutions = {
  '9:16': ['1080 × 1920', '720 × 1280'],
  '16:9': ['1920 × 1080', '1280 × 720'],
  '1:1': ['1080 × 1080', '720 × 720'],
}
const optionClass = 'w-full rounded-lg border border-white/15 bg-[#0b0c10] p-2.5 text-sm text-zinc-100'

function SelectField({ label, value, onChange, children, disabled }) {
  return <label className="grid gap-1.5 text-xs text-zinc-300">{label}
    <select aria-label={label} value={value} onChange={event => onChange(event.target.value)} disabled={disabled} className={optionClass}>{children}</select>
  </label>
}

function ProgressRow({ label, finished, total }) {
  if (!(total > 0)) return null
  const done = Math.min(total, Math.max(0, Number(finished) || 0))
  return <div className="space-y-1">
    <p>{label}: {done} completed · {total - done} remaining · {total} total</p>
    <progress aria-label={label} value={done} max={total} className="block w-full accent-[#b7f34a]" />
  </div>
}

export default function ExportPanel({ options, setOption, presets, colors, moods, status, rendering, cancelling, failure, outcome, locked, blocked, onRender, onCancel, onOpenFolder, outputs, downloadHref, resourceSummary, lowMemory, onToggleLowMemory, unresolvedCount = 0, onReviewFlagged, children }) {
  const { ratio, resolution, purpose, preset, pacingPreset, dialogueGapMs, sceneTransitionMs, mode, coverOnly, burnSubtitles, silentPanels, subtitleSize, subtitleColor, musicMood, musicVolume } = options
  const sizes = resolutions[ratio]
  return (
    <section id="export-studio" aria-labelledby="export-title" className="mb-5 min-w-0 scroll-mt-28 rounded-2xl border border-white/10 bg-[#111217] p-4 sm:p-5">
      <h2 id="export-title" className="mb-4 flex items-center gap-2 text-base font-semibold"><Film size={17} className="text-[#b7f34a]" /> Export Studio</h2>
      <div className="grid min-w-0 gap-4 lg:grid-cols-2">
        <div className="min-w-0 space-y-4">
          <fieldset disabled={rendering} className="grid min-w-0 gap-3 rounded-xl border border-white/10 p-3 sm:grid-cols-2">
            <legend className="px-1 text-sm font-semibold">Video</legend>
            <SelectField label="Rendering preset" value={preset} onChange={value => setOption('preset', value)}>{presets.map(item => <option key={item.key} value={item.key}>{item.label}</option>)}</SelectField>
            <SelectField label="Aspect ratio" value={ratio} disabled={preset !== 'default'} onChange={value => setOption('ratio', value)}>{Object.keys(resolutions).map(value => <option key={value}>{value}</option>)}</SelectField>
            <SelectField label="Export purpose" value={purpose} onChange={value => setOption('purpose', value)}><option value="draft_preview">Draft Preview</option><option value="reviewed_final">Reviewed Final</option></SelectField>
            <SelectField label="Resolution" value={resolution} onChange={value => setOption('resolution', value)}><option value="full">Full · {sizes[0]}</option><option value="draft">Draft · {sizes[1]}</option></SelectField>
            <SelectField label="Voice pacing" value={pacingPreset} onChange={value => setOption('pacingPreset', value)}><option value="original">Original project timing</option><option value="natural">Natural pauses</option></SelectField>
            {pacingPreset === 'natural' && <><label className="grid gap-1 text-xs text-zinc-300">Dialogue gap (ms)<input type="number" min="0" max="5000" value={dialogueGapMs} onChange={event => setOption('dialogueGapMs', Number(event.target.value))} className="rounded bg-zinc-900 p-2" /></label><label className="grid gap-1 text-xs text-zinc-300">Scene transition (ms)<input type="number" min="0" max="10000" value={sceneTransitionMs} onChange={event => setOption('sceneTransitionMs', Number(event.target.value))} className="rounded bg-zinc-900 p-2" /></label></>}
            <p className="self-end text-xs text-zinc-400">MP4 · 24 fps · H.264 encoder selected by the renderer</p>
            {mode === 'manhwa' && <label className="flex items-center gap-2 text-xs text-zinc-300"><input type="checkbox" checked={silentPanels} onChange={event => setOption('silentPanels', event.target.checked)} /> Include silent art panels</label>}
          </fieldset>
          <fieldset disabled={rendering} className="grid min-w-0 gap-3 rounded-xl border border-white/10 p-3 sm:grid-cols-2">
            <legend className="px-1 text-sm font-semibold">Subtitles & music</legend>
            <SelectField label="Subtitle size" value={subtitleSize} onChange={value => setOption('subtitleSize', value)}>{['small', 'medium', 'large'].map(value => <option key={value}>{value}</option>)}</SelectField>
            <SelectField label="Subtitle color" value={subtitleColor} onChange={value => setOption('subtitleColor', value)}>{colors.map(item => <option key={item.key} value={item.key}>{item.label}</option>)}</SelectField>
            {mode === 'book' && coverOnly && <label className="flex items-center gap-2 text-xs text-zinc-300"><input type="checkbox" checked={burnSubtitles} onChange={event => setOption('burnSubtitles', event.target.checked)} /> Burn subtitles into cover video</label>}
            <SelectField label="Background music" value={musicMood} onChange={value => setOption('musicMood', value)}>{moods.map(value => <option key={value} value={value}>{value.charAt(0).toUpperCase() + value.slice(1)}</option>)}</SelectField>
            <label className="grid gap-1.5 self-end text-xs text-zinc-300">Music volume · {musicVolume}%<input aria-label="Music volume" type="range" min="0" max="30" value={musicVolume} disabled={musicMood === 'none'} onChange={event => setOption('musicVolume', Number(event.target.value))} /></label>
          </fieldset>
          {blocked && <p role="alert" className="rounded-lg bg-red-400/10 p-3 text-sm text-red-200">{blocked}</p>}
          {unresolvedCount > 0 && <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-400/25 bg-amber-400/[.06] p-3 text-sm text-amber-200"><span>{unresolvedCount} unresolved narration {unresolvedCount === 1 ? 'line' : 'lines'}</span><button type="button" className={editorButton} onClick={onReviewFlagged}>Review flagged lines</button></div>}
          {purpose === 'draft_preview' && unresolvedCount > 0 && <p role="note" className="rounded-lg border border-amber-400/20 p-3 text-xs text-amber-200">Draft Preview can use the existing generated audio, but unreviewed narration will be included after confirmation.</p>}
          <div className="flex flex-wrap items-center gap-2 text-xs text-zinc-400 sm:hidden">
            <span>{resourceSummary}</span>
            <button className={editorButton} type="button" aria-pressed={lowMemory} onClick={onToggleLowMemory}>Low memory {lowMemory ? 'on' : 'off'}</button>
          </div>
          {failure && <p role="alert" className="break-words rounded-lg bg-red-400/10 p-3 text-sm text-red-200">{failure}</p>}
          {rendering && <div role="status" className="space-y-2 rounded-lg border border-[#b7f34a]/25 p-3 text-sm text-zinc-200">
            <p className="font-semibold">{cancelling ? 'Cancellation requested' : status?.active ? status.message || 'Rendering' : 'Starting render…'}</p>
            {status?.active && <>
              <ProgressRow label="Preparation" finished={status.prepare_completed} total={status.prepare_total} />
              <ProgressRow label="Rendering" finished={status.completed_segments} total={status.total_segments} />
            </>}
            <button type="button" className={editorButton} disabled={cancelling || !status?.can_cancel} onClick={onCancel}><X size={14} /> Cancel render</button>
          </div>}
          {!rendering && outcome && <p role="status" className="text-sm text-zinc-300">{outcome}</p>}
          <button type="button" disabled={locked} onClick={onRender} className="inline-flex min-h-10 items-center gap-2 rounded-lg bg-[#b7f34a] px-4 text-sm font-bold text-[#14180e] disabled:opacity-45"><Film size={15} /> {rendering ? 'Rendering…' : failure ? 'Retry render' : 'Render video'}</button>
        </div>
        <div className="min-w-0 space-y-3">
          {children}
          <section className="rounded-xl border border-white/10 p-3" aria-label="Export outputs">
            <h3 className="mb-2 text-sm font-semibold">Output files</h3>
            <div className="grid gap-2">
              {outputs.map(({ label, url, filename }) => <div key={label} className="flex flex-wrap items-center justify-between gap-2 rounded bg-white/[.035] px-2.5 py-2 text-sm">
                <span>{label}</span>
                {url ? <a className={editorButton} href={downloadHref(url)} download={filename} aria-label={`Download ${label}`}><Download size={14} /> Download</a> : <span className="text-xs text-zinc-400">Unavailable</span>}
              </div>)}
            </div>
            <button type="button" className={`${editorButton} mt-3`} onClick={onOpenFolder}><FolderOpen size={14} /> Open output folder</button>
          </section>
        </div>
      </div>
    </section>
  )
}
