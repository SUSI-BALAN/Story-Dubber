import { useEffect, useRef, useState } from 'react'
import { BookOpen, FolderOpen, Image, RotateCcw, Trash2, X } from 'lucide-react'
import { editorButton } from './ScriptEditor'

export const needsTranslation = block => Boolean(
  (block.original_text || block.text || '').trim() && !block.narration_approved &&
  (!block.tamil_text?.trim() || block.translation_failed || block.translated === false),
)

function ProjectCard({ summary, details, loading, locked, onOpen, onDelete }) {
  const [confirm, setConfirm] = useState(false)
  const book = summary.mode === 'book'
  const blocks = details?.blocks || []
  const units = new Set(blocks.map(block => book
    ? block.page_number || /^p(\d+)$/i.exec(block.line_id || '')?.[1]
    : block.panel_index || block.image_path).filter(Boolean).map(String))
  const outputs = details?.outputs || summary.outputs || {}
  const thumbnail = outputs.cover_url || blocks.find(block => block.panel_preview_url)?.panel_preview_url
  const formats = [['mp4_url', 'MP4'], ['mp3_url', 'MP3'], ['full_voice_url', 'Audiobook'], ['srt_url', 'SRT'], ['vtt_url', 'VTT']].filter(([key]) => outputs[key])
  const job = details?.voice_job
  const recoverVoice = job && ['running', 'paused', 'interrupted', 'cancelling', 'failed', 'cancelled'].includes(job.status)
  const pending = blocks.filter(needsTranslation).length
  const lineCount = details ? blocks.length : summary.block_count
  const checkpointAt = job?.updated_at && !Number.isNaN(Date.parse(job.updated_at)) ? new Date(job.updated_at) : null
  const modifiedAt = summary.updated_at && !Number.isNaN(Date.parse(summary.updated_at)) ? new Date(summary.updated_at) : null
  const title = summary.title || 'Untitled project'
  return (
    <article className="min-w-0 rounded-xl border border-white/10 bg-[#0d0e12] p-3">
      <div className="flex gap-3">
        {thumbnail ? <img src={thumbnail} alt="" loading="lazy" className="h-20 w-14 shrink-0 rounded-md bg-black object-cover" />
          : <div className="grid h-20 w-14 shrink-0 place-items-center rounded-md border border-white/10 text-zinc-500">{book ? <BookOpen size={20} /> : <Image size={20} />}</div>}
        <div className="min-w-0">
          <h3 className="break-words text-sm font-semibold text-white">{title}</h3>
          <p className="mt-1 text-xs text-zinc-400">{book ? 'Book' : 'Manhwa'}{units.size > 0 ? ` · ${units.size} identified ${book ? 'pages' : 'panels'}` : ''}{Number.isFinite(lineCount) ? ` · ${lineCount} script lines` : ''}</p>
          {details ? <p className="mt-1 text-xs text-zinc-300">{blocks.filter(block => block.tamil_text?.trim() && !needsTranslation(block)).length} translated · {blocks.filter(block => block.audio_path || block.audio_url).length} voiced</p>
            : <p className="mt-1 text-xs text-zinc-400">{loading ? 'Reading saved details…' : 'Detailed counts unavailable'}</p>}
          <p className="mt-1 text-xs text-zinc-400">{formats.length ? `Saved outputs: ${formats.map(([, label]) => label).join(', ')}` : 'No saved exports'}</p>
          {modifiedAt && <p className="mt-1 text-xs text-zinc-400">Modified <time dateTime={summary.updated_at}>{modifiedAt.toLocaleString()}</time></p>}
        </div>
      </div>
      {(pending > 0 || recoverVoice) && <div className="mt-2 space-y-1 text-xs text-amber-200">
        {pending > 0 && <p>{pending} lines need translation</p>}
        {recoverVoice && <p>Voice checkpoint: {job.status}{Number.isFinite(job.completed) && Number.isFinite(job.total) ? ` · ${job.completed} / ${job.total} completed` : ''}</p>}
        {recoverVoice && checkpointAt && <p>Checkpoint updated <time dateTime={job.updated_at}>{checkpointAt.toLocaleString()}</time></p>}
      </div>}
      <div className="mt-3 flex flex-wrap gap-2">
        <button className={editorButton} disabled={locked} onClick={() => onOpen(summary.id)} aria-label={`Open ${title}`}><FolderOpen size={14} /> Open</button>
        {recoverVoice && <button className={editorButton} disabled={locked} onClick={() => onOpen(summary.id, 'voice-studio')}>Open voice checkpoint</button>}
        <button className={editorButton} disabled={locked} onClick={() => setConfirm(true)} aria-label={`Delete ${title}`}><Trash2 size={14} /> Delete</button>
      </div>
      {confirm && <div role="group" aria-label="Confirm project deletion" className="mt-3 space-y-2 rounded-lg border border-red-400/40 p-3 text-xs text-red-100">
        <p>Delete “{title}” and its project files? This cannot be undone.</p>
        <div className="flex flex-wrap gap-2">
          <button className={editorButton} onClick={() => setConfirm(false)}>Keep project</button>
          <button className={editorButton} disabled={locked} onClick={() => onDelete(summary.id)}>Confirm deletion</button>
        </div>
      </div>}
    </article>
  )
}

export default function ProjectLibrary({ projects, busy, locked, error, onClose, onRefresh, onOpen, onDelete, detailsUrl, children }) {
  const dialog = useRef(null)
  const closeButton = useRef(null)
  const [query, setQuery] = useState('')
  const [mode, setMode] = useState('all')
  const [limit, setLimit] = useState(8)
  const [records, setRecords] = useState({})
  const normalized = query.trim().toLowerCase()
  const filtered = projects.filter(project => (mode === 'all' || project.mode === mode) && [project.title, project.source].join(' ').toLowerCase().includes(normalized))
  const visible = filtered.slice(0, limit)
  const ids = JSON.stringify(visible.map(project => project.id))
  useEffect(() => {
    const trigger = document.activeElement
    closeButton.current?.focus()
    return () => { if (trigger?.isConnected) trigger.focus() }
  }, [])
  useEffect(() => {
    const controller = new AbortController()
    setRecords({})
    async function load() {
      for (const id of JSON.parse(ids)) {
        let details = null
        try {
          const response = await fetch(detailsUrl.replace('{id}', encodeURIComponent(id)), { signal: controller.signal })
          if (response.ok) details = (await response.json()).project
        } catch { /* Summary metadata remains available. */ }
        if (controller.signal.aborted) break
        setRecords(current => ({ ...current, [id]: details }))
      }
    }
    load()
    return () => controller.abort()
  }, [detailsUrl, ids, projects])

  return (
    <div className="fixed inset-0 z-40 flex justify-end" onKeyDown={event => {
      if (event.key === 'Escape') return onClose()
      if (event.key !== 'Tab') return
      const controls = [...dialog.current.querySelectorAll('button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), summary')].filter(element => element.getClientRects().length)
      const boundary = event.shiftKey ? controls[0] : controls.at(-1)
      if (document.activeElement === boundary) {
        event.preventDefault()
        ;(event.shiftKey ? controls.at(-1) : controls[0])?.focus()
      }
    }}>
      <div className="absolute inset-0 bg-black/60 backdrop-blur-sm" onClick={onClose} />
      <aside ref={dialog} role="dialog" aria-modal="true" aria-labelledby="library-title" className="relative flex h-full w-full max-w-3xl min-w-0 flex-col border-l border-white/10 bg-[#111217]">
        <header className="flex flex-wrap items-center justify-between gap-2 border-b border-white/10 p-4">
          <h2 id="library-title" className="text-base font-semibold">Project Library</h2>
          <div className="flex gap-2"><button className={editorButton} disabled={!!busy} onClick={onRefresh}><RotateCcw size={14} /> Refresh</button><button ref={closeButton} className={editorButton} aria-label="Close Project Library" onClick={onClose}><X size={16} /></button></div>
        </header>
        <div className="studio-scroll min-h-0 flex-1 space-y-4 overflow-y-auto p-4">
          {children}
          {error && <p role="alert" className="rounded-lg bg-red-400/10 p-3 text-sm text-red-200">{error}</p>}
          <div className="grid gap-2 sm:grid-cols-[minmax(0,1fr)_10rem]">
            <label className="grid gap-1 text-xs text-zinc-300">Search projects<input type="search" value={query} onChange={event => { setQuery(event.target.value); setLimit(8) }} className="rounded-lg border border-white/15 bg-[#0b0c10] p-2.5 text-sm" /></label>
            <label className="grid gap-1 text-xs text-zinc-300">Project type<select value={mode} onChange={event => { setMode(event.target.value); setLimit(8) }} className="rounded-lg border border-white/15 bg-[#0b0c10] p-2.5 text-sm"><option value="all">All projects</option><option value="book">Book</option><option value="manhwa">Manhwa</option></select></label>
          </div>
          {busy === 'list' && <p role="status" className="text-sm text-zinc-400">Loading projects…</p>}
          {!visible.length && busy !== 'list' && <p className="text-sm text-zinc-400">{projects.length ? 'No projects match these filters.' : 'No saved projects yet.'}</p>}
          <div className="grid gap-3 md:grid-cols-2">
            {visible.map(project => <ProjectCard key={project.id} summary={project} details={records[project.id]} loading={!(project.id in records)} locked={locked || !!busy} onOpen={onOpen} onDelete={onDelete} />)}
          </div>
          {visible.length < filtered.length && <button className={editorButton} onClick={() => setLimit(value => value + 8)}>Show more projects</button>}
        </div>
      </aside>
    </div>
  )
}
