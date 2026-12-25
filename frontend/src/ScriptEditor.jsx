import { CircleAlert, Copy, FileText, LoaderCircle, Pause, Play, SlidersHorizontal, Sparkles } from 'lucide-react'

const control = 'min-h-9 rounded-md border border-white/10 bg-[#111217] px-2.5 text-sm text-zinc-100'
export const editorButton = 'inline-flex min-h-9 items-center justify-center gap-1.5 rounded-md border border-white/10 bg-white/[.04] px-2.5 text-xs font-semibold text-zinc-200 hover:bg-white/[.09] aria-pressed:border-[#b7f34a]/40 aria-pressed:bg-[#b7f34a]/10 aria-pressed:text-[#b7f34a] disabled:opacity-45'

function ScriptPane({ label, icon: Icon, value, onChange, onCopy, tall, narration, children }) {
  return (
    <section className={`flex min-w-0 flex-col overflow-hidden rounded-xl border bg-[#0b0c10] ${narration ? 'border-[#b7f34a]/25' : 'border-white/10'}`}>
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/10 px-3 py-2">
        <h3 className="flex items-center gap-2 text-sm font-semibold text-zinc-100">
          <Icon size={15} className={narration ? 'text-[#b7f34a]' : 'text-zinc-400'} /> {label}
        </h3>
        <button type="button" className={editorButton} disabled={!value.trim()} onClick={() => onCopy(value, label)} aria-label={`Copy ${label.toLowerCase()}`}><Copy size={13} /> Copy</button>
      </div>
      <textarea
        aria-label={label}
        className={`studio-scroll w-full min-w-0 flex-1 resize-y bg-transparent p-3 text-sm leading-7 text-zinc-100 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-[#b7f34a] ${tall ? 'min-h-64' : 'min-h-28'}`}
        value={value}
        readOnly={!onChange}
        onChange={onChange ? event => onChange(event.target.value) : undefined}
        lang={narration ? 'ta' : undefined}
        spellCheck={false}
      />
      {children && <div className="border-t border-white/10 px-3 py-2.5">{children}</div>}
    </section>
  )
}

export function ScriptColumns({ source = '', narration = '', onSourceChange, onNarrationChange, onCopy, tall = false, children }) {
  return (
    <div className="@container">
      <div className="grid grid-cols-1 gap-3 @min-[34rem]:grid-cols-2">
        <ScriptPane label="Original source" icon={FileText} value={source} onChange={onSourceChange} onCopy={onCopy} tall={tall} />
        <ScriptPane label="Tanglish narration" icon={Sparkles} value={narration} onChange={onNarrationChange} onCopy={onCopy} tall={tall} narration>{children}</ScriptPane>
      </div>
    </div>
  )
}

export function NarrationApproval({ block, onChange }) {
  const status = block.narration_approved ? 'Approved' : block.translation_failed ? 'Failed' : block.translation_review?.length ? 'Needs review' : 'Unreviewed'
  return <div className="flex flex-wrap items-center gap-3 text-xs text-zinc-300"><span role="status">{status}</span>{block.tamil_text?.trim() && <label className="flex items-center gap-2"><input type="checkbox" className="accent-[#b7f34a]" checked={block.narration_approved === true} onChange={event => onChange(event.target.checked)} /> Approve after comparing with the original</label>}</div>
}

export function hasTranslationWarning(block) {
  return !block.narration_approved && (block.translation_failed || block.translated === false || block.translation_review?.length || Boolean(block.narration_approved === false && block.tamil_text?.trim()))
}

export function TranslationWarning({ block }) {
  if (!hasTranslationWarning(block)) return null
  const failed = block.translation_failed || block.translated === false
  const reasons = block.translation_review || []
  return (
    <div role="status" className={`mb-3 flex items-start gap-2 rounded-lg border p-3 text-xs leading-relaxed ${failed ? 'border-red-400/25 bg-red-400/[.08] text-red-200' : 'border-amber-400/25 bg-amber-400/[.08] text-amber-200'}`}>
      <CircleAlert size={16} className="mt-0.5 shrink-0" />
      <div className="min-w-0 break-words">
        <p className="font-semibold">{failed ? 'Translation failed' : 'Translation needs review'}</p>
        {reasons.length > 0 ? <ul className="mt-1 list-disc ps-4">{reasons.map((reason, index) => <li key={index}>{reason}</li>)}</ul> : <p>{failed ? 'The source and any existing narration are still available.' : 'Compare the draft with the original and approve it before final export.'}</p>}
      </div>
    </div>
  )
}

function VoiceField({ label, children }) {
  return <label className="grid min-w-0 gap-1.5 text-xs text-zinc-300">{label}{children}</label>
}

function VoiceSlider({ label, value, min, max, unit, onChange }) {
  return (
    <VoiceField label={<span className="flex justify-between gap-2">{label}<output className="font-mono text-zinc-300">{value > 0 ? '+' : ''}{value}{unit}</output></span>}>
      <input aria-label={label} type="range" min={min} max={max} value={value} onChange={event => onChange(Number(event.target.value))} className="w-full" />
    </VoiceField>
  )
}

export function VoiceSettings({ block, characters, roles, engines, genders, emotions, engine, emotion, onSpeaker, onEngine, onField, onPreview, previewing, playing, disabled, children }) {
  return (
    <section className="@container rounded-xl border border-white/10 bg-[#101116] p-3">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h3 className="flex items-center gap-2 text-sm font-semibold text-zinc-100"><SlidersHorizontal size={15} className="text-[#c4b5fd]" /> Voice settings</h3>
        {children}
        <button type="button" onClick={onPreview} disabled={disabled || !block.tamil_text?.trim()} className={editorButton}>
          {previewing ? <LoaderCircle size={14} className="animate-spin" /> : playing ? <Pause size={14} /> : <Play size={14} />}
          {previewing ? 'Loading preview…' : playing ? 'Pause preview' : 'Preview voice'}
        </button>
      </div>
      <div className="grid gap-3 @min-[20rem]:grid-cols-2 @min-[36rem]:grid-cols-3">
        <VoiceField label="Speaker">
          <select aria-label="Speaker" className={control} value={block.character_id ? `char:${block.character_id}` : block.speaker || 'Narrator'} onChange={event => onSpeaker(event.target.value)}>
            {characters.length > 0 && <optgroup label="Saved characters">{characters.map(character => <option key={character.id} value={`char:${character.id}`}>{character.name}</option>)}</optgroup>}
            <optgroup label="Voice presets">{roles.map(role => <option key={role}>{role}</option>)}</optgroup>
          </select>
        </VoiceField>
        <VoiceField label="Voice engine"><select aria-label="Voice engine" className={control} value={engine} onChange={event => onEngine(event.target.value)}>{engines.map(item => <option key={item.key} value={item.key}>{item.label}</option>)}</select></VoiceField>
        <VoiceField label="Voice gender"><select aria-label="Voice gender" className={control} value={block.gender || (block.speaker === 'Female' ? 'female' : 'male')} onChange={event => onField('gender', event.target.value)}>{genders.map(item => <option key={item.key} value={item.key}>{item.label}</option>)}</select></VoiceField>
        <VoiceField label="Emotion"><select aria-label="Emotion" className={control} value={emotion} onChange={event => onField('emotion', event.target.value)}>{emotions.map(item => <option key={item}>{item}</option>)}</select></VoiceField>
        <VoiceSlider label="Pitch" value={Number(block.pitch || 0)} min={-20} max={20} unit=" Hz" onChange={value => onField('pitch', value)} />
        <VoiceSlider label="Speed" value={Number(block.speed || 0)} min={-30} max={30} unit="%" onChange={value => onField('speed', value)} />
      </div>
    </section>
  )
}
