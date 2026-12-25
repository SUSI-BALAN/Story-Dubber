import { editorButton } from './ScriptEditor'

export default function VoiceJobPanel({ state, starting, pending, onControl }) {
  const job = state?.job
  if (!job && !starting) return null
  const completed = Number(job?.completed || 0)
  const total = Number(job?.total || 0)
  const cancelling = job?.cancel_requested || job?.status === 'cancelling'
  const paused = job?.paused || job?.status === 'paused'
  return (
    <section aria-label="Voice generation progress" className="space-y-2 rounded-xl border border-white/10 bg-[#101116] p-3">
      <div role="status" className="space-y-1 text-sm text-zinc-200">
        <p className="font-semibold">Voice generation · {cancelling ? 'Cancelling' : paused && state.active ? 'Paused' : job?.status || 'Starting'}</p>
        {total > 0 && <p>{completed} completed · {Math.max(0, total - completed)} remaining · {total} total</p>}
        {job?.message && <p className="text-xs text-zinc-400">{job.message}</p>}
        {job?.error && <p className="text-xs text-red-200">{job.error}</p>}
      </div>
      {total > 0 && <progress aria-label="Voice job progress" value={completed} max={total} className="w-full accent-[#b7f34a]" />}
      <div className="flex flex-wrap gap-2">
        {state?.active && !cancelling && <>
          <button type="button" className={editorButton} disabled={pending} onClick={() => onControl(paused ? 'resume' : 'pause')}>{paused ? 'Resume job' : 'Pause job'}</button>
          <button type="button" className={editorButton} disabled={pending} onClick={() => onControl('cancel')}>Cancel job</button>
        </>}
        {!state?.active && state?.resumable && <button type="button" className={editorButton} disabled={pending || starting} onClick={() => onControl('resume')}>{job?.status === 'failed' ? 'Retry unfinished items' : 'Resume checkpoint'}</button>}
      </div>
    </section>
  )
}
