import { useEffect, useRef, useState } from 'react'
import {
  ArrowDown, ArrowUp, AudioLines, BookA, BookOpen, Camera, Check, ChevronDown, ChevronLeft, ChevronRight, CircleAlert, CircleHelp, Clapperboard, Copy, Cpu, Download,
  FileAudio2, FileImage, FileText, Film, FolderKanban, FolderOpen, ImagePlus, ListMusic, LoaderCircle,
  Mic2, Minus, MoreHorizontal, Pause, Play, Plus, RotateCcw, Save, Settings2, SlidersHorizontal,
  Scissors, Smile, Sparkles, Trash2, Undo2, Redo2, Upload, Users, Volume2, WandSparkles, Wifi, WifiOff, X, Zap,
} from 'lucide-react'

const API = import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000'
const downloadHref = url => (url ? `${API}/api/download?path=${encodeURIComponent(url)}` : undefined)
const signed = value => `${Number(value) > 0 ? '+' : ''}${Number(value || 0)}`
const SUBTITLE_COLORS = [
  { key: 'white', label: 'White', swatch: '#ffffff' },
  { key: 'yellow', label: 'Yellow', swatch: '#ffe066' },
  { key: 'cyan', label: 'Cyan', swatch: '#66e0ff' },
]
const STYLE_PRESETS = [
  { key: 'default', label: 'Default Clean', hint: 'Keep the current settings' },
  { key: 'tamil_recap', label: 'Tamil Recap (16:9 YouTube Style)', hint: '16:9 · Yellow subtitles · 1.0s silent panels' },
  { key: 'shorts_vertical', label: 'Shorts / Reels (9:16 Punchy)', hint: '9:16 vertical · punchy cuts' },
]
const MUSIC_MOODS = ['none', 'calm', 'action', 'suspense']
const VOICE_ROLES = ['Male', 'Deep Male', 'Female', 'Narrator']
const CAMERA_FOCUS = [
  { key: 'bubble', label: 'Bubble Focus' },
  { key: 'center', label: 'Center Zoom' },
  { key: 'full', label: 'Full Panel' },
  { key: 'pan_down', label: 'Pan Down' },
]
const toNumber = value => { if (typeof value === 'number') return value; const n = parseFloat(String(value || '').replace(/[^0-9.+-]/g, '')); return Number.isFinite(n) ? n : 0 }
const CHARACTER_ENGINES = [{ key: 'edge-tts', label: 'Edge TTS (Natural)' }, { key: 'indicf5', label: 'IndicF5 clone' }, { key: 'mms-tamil', label: 'MMS Tamil (Offline)' }, { key: 'verba-tts', label: 'Verba TTS' }]
const DEFAULT_VOICE_ENGINES = [{ key: 'edge-tts', label: 'Edge TTS (Natural)' }, { key: 'verba-tts', label: 'Verba TTS' }, { key: 'mms-tamil', label: 'MMS Tamil (Offline)' }]
const normalizeVoiceEngine = value => {
  const raw = String(value || '').trim().toLowerCase().replace(/_/g, '-')
  if (['verba', 'verbatts', 'verba-tts', 'verba-tts-provider'].includes(raw)) return 'verba-tts'
  if (['mms', 'mms-tamil-offline'].includes(raw)) return 'mms-tamil'
  if (raw === 'indicf5') return 'indicf5'
  if (['edge', 'edge-tts', 'edge-tts-natural'].includes(raw)) return 'edge-tts'
  return 'edge-tts'
}
const voiceEngineLabel = value => (CHARACTER_ENGINES.find(engine => engine.key === normalizeVoiceEngine(value)) || CHARACTER_ENGINES[0]).label
const dominantVoiceEngine = list => {
  const counts = new Map()
  ;(list || []).forEach(block => { const key = normalizeVoiceEngine(block.engine); counts.set(key, (counts.get(key) || 0) + 1) })
  let best = 'edge-tts'
  let bestCount = 0
  counts.forEach((count, key) => { if (count > bestCount) { best = key; bestCount = count } })
  return best
}
const VOICE_GENDERS = [{ key: 'male', label: 'Male' }, { key: 'female', label: 'Female' }]
const parseDelta = (value, min, max) => { const n = parseFloat(String(value || '').replace(/[^0-9.+-]/g, '')); return Number.isFinite(n) ? Math.max(min, Math.min(max, n)) : 0 }
const emptyCharacter = () => ({ id: '', name: '', role: 'Male', gender: 'male', default_emotion: 'Neutral', pitch: '', rate: '', engine: 'edge-tts', ref_audio_path: null, ref_text: '' })
const EMOTIONS = ['Neutral', 'Excited', 'Angry', 'Sad', 'Whisper', 'Question']
const normalizeEmotion = (value, fallback = 'Neutral') => EMOTIONS.find(emotion => emotion.toLowerCase() === String(value || '').trim().toLowerCase()) || EMOTIONS.find(emotion => emotion.toLowerCase() === String(fallback || '').trim().toLowerCase()) || 'Neutral'
const starter = [
  { id: 1, original_text: 'The city slept beneath a sky full of stars.', tamil_text: 'நட்சத்திரங்கள் நிறைந்த வானத்தின் கீழ் நகரம் உறங்கியது.', speaker: 'Narrator', emotion: 'Neutral', pitch: 0, speed: 0 },  { id: 2, original_text: '“We have to keep moving. They are close.”', tamil_text: '“நாம் தொடர்ந்து செல்ல வேண்டும். அவர்கள் அருகில் இருக்கிறார்கள்.”', speaker: 'Female', emotion: 'Neutral', pitch: 4, speed: 2 },
  { id: 3, original_text: 'He tightened his grip and looked ahead.', tamil_text: 'அவன் பிடியை இறுக்கி முன்னே பார்த்தான்.', speaker: 'Deep Male', emotion: 'Neutral', pitch: -10, speed: -6 },
]

function IconButton({ children, onClick, className = '', title, disabled }) {
  return <button title={title} disabled={disabled} onClick={onClick} className={`grid h-9 w-9 place-items-center rounded-lg border border-white/[.08] bg-white/[.025] text-zinc-400 transition hover:border-white/15 hover:bg-white/[.07] hover:text-white disabled:opacity-40 ${className}`}>{children}</button>
}

const SPEAKER_COLORS = {
  'Male': { soft: 'rgba(59,130,246,.16)', text: '#93c5fd' },
  'Deep Male': { soft: 'rgba(139,92,246,.16)', text: '#c4b5fd' },
  'Female': { soft: 'rgba(236,72,153,.16)', text: '#f9a8d4' },
  'Narrator': { soft: 'rgba(183,243,74,.14)', text: '#d9ff8a' },
}
const EMOTION_COLORS = { Neutral: '#94a3b8', Excited: '#fbbf24', Angry: '#f87171', Sad: '#60a5fa', Whisper: '#a78bfa', Question: '#34d399' }
const speakerColor = block => SPEAKER_COLORS[block.speaker] || (block.character_id ? { soft: 'rgba(159,139,255,.16)', text: '#c4b5fd' } : SPEAKER_COLORS.Narrator)
const effectiveDuration = block => {
  const custom = toNumber(block.custom_duration)
  if (custom > 0) return custom
  const audio = toNumber(block.duration)
  if (audio > 0) return audio
  const words = (block.tamil_text || block.original_text || '').trim().split(/\s+/).filter(Boolean).length
  return Math.max(1.2, Math.round((words * 0.38 + 0.7) * 10) / 10)
}
const formatClock = seconds => `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, '0')}`
const SUBTITLE_SIZE_CLASS = { small: 'text-[11px]', medium: 'text-sm', large: 'text-lg' }
const isSilentBlock = block => !String(block.tamil_text || '').trim() && !String(block.original_text || '').trim()
const SCRIPT_LINE_RE = /^\s*\[L(\d+)\s*\|\s*P(\d+)\]\s?(.*)$/
const panelCode = (block, index) => `P${String(Number(block.panel_index) || index + 1).padStart(3, '0')}`
const lineMarker = (block, index) => `[L${String(index + 1).padStart(4, '0')} | ${panelCode(block, index)}]`
const oneLineText = value => String(value || '').replace(/\s+/g, ' ').trim()
const blockPageNumber = (block, index = 0) => {
  const raw = Number(block?.page_number)
  if (Number.isFinite(raw) && raw > 0) return raw
  const match = /^[Pp](\d+)$/.exec(String(block?.line_id || '').trim())
  if (match) return Number(match[1])
  return index + 1
}
const buildScriptText = (list, field, showSilent) => list
  .map((block, index) => ({ block, index }))
  .filter(({ block }) => showSilent || !isSilentBlock(block))
  .map(({ block, index }) => `${lineMarker(block, index)} ${oneLineText(block[field])}`.trimEnd())
  .join('\n')
const buildContinuousText = (list, field) => (list || [])
  .map(block => String(block?.[field] || '').trim())
  .filter(Boolean)
  .join('\n\n')
const splitTextForBlocks = (text, blocks) => {
  const raw = String(text || '').trim()
  if (!raw) return []
  const count = blocks.length
  if (count <= 1) return [raw]
  const paragraphs = raw.split(/\n\s*\n/).map(part => part.trim()).filter(Boolean)
  if (paragraphs.length === count) return paragraphs
  const lines = raw.split(/\r?\n/).map(part => part.trim()).filter(Boolean)
  if (lines.length === count) return lines
  const sentences = raw.split(/(?<=[.!?।])\s+/).map(part => part.trim()).filter(Boolean)
  if (sentences.length === count) return sentences
  if (sentences.length > count) {
    const words = raw.split(/\s+/).filter(Boolean)
    const weights = blocks.map(block => Math.max(1, String(block.original_text || block.tamil_text || '').trim().split(/\s+/).filter(Boolean).length))
    const total = weights.reduce((sum, weight) => sum + weight, 0)
    const parts = []
    let start = 0
    let accumulated = 0
    for (let index = 0; index < count; index += 1) {
      accumulated += weights[index]
      let end = index === count - 1 ? words.length : Math.round((words.length * accumulated) / total)
      if (index < count - 1) end = Math.max(start + 1, Math.min(end, words.length - (count - index - 1)))
      parts.push(words.slice(start, Math.max(start, end)).join(' '))
      start = Math.max(start, end)
    }
    return parts
  }
  const weights = blocks.map(block => Math.max(1, String(block.original_text || block.tamil_text || '').trim().split(/\s+/).filter(Boolean).length))
  const words = raw.split(/\s+/).filter(Boolean)
  const total = weights.reduce((sum, weight) => sum + weight, 0)
  const parts = []
  let start = 0
  let accumulated = 0
  for (let index = 0; index < count; index += 1) {
    accumulated += weights[index]
    let end = index === count - 1 ? words.length : Math.round((words.length * accumulated) / total)
    if (index < count - 1) end = Math.max(start + 1, Math.min(end, words.length - (count - index - 1)))
    parts.push(words.slice(start, Math.max(start, end)).join(' '))
    start = Math.max(start, end)
  }
  return parts
}

function ManualStage({ block, index, total, playing, busy, onPlay, onTrim, onSplit, onDeleteSilent, onUndo, onRedo, canUndo, canRedo, subtitleColor, subtitleSize, ratio, hasSilent }) {
  if (!block) return null
  const color = speakerColor(block)
  const emotion = normalizeEmotion(block.emotion)
  const duration = effectiveDuration(block)
  const swatch = SUBTITLE_COLORS.find(item => item.key === subtitleColor)?.swatch || '#ffffff'
  const text = (block.tamil_text || block.original_text || '').trim()
  const isPlaying = playing === block.id
  const previewing = busy === `preview-${block.id}`
  const toolButton = 'flex h-7 items-center gap-1 rounded-md border border-white/[.09] bg-white/[.03] px-2 text-[9px] font-semibold text-zinc-300 transition hover:bg-white/[.08] disabled:opacity-35'
  return (
    <div className="mb-3 rounded-xl border border-white/[.07] bg-[#0b0c10] p-3">
      <div className="flex flex-col gap-3 sm:flex-row">
        <div className={`relative mx-auto flex w-full max-w-[260px] shrink-0 items-center justify-center overflow-hidden rounded-lg border border-white/[.08] bg-black sm:mx-0 ${ratio === '16:9' ? 'aspect-video' : 'aspect-[9/14]'}`}>
          {block.panel_preview_url ? <img src={block.panel_preview_url} alt={`Stage panel ${block.panel_index || index + 1}`} className="h-full w-full object-contain" /> : <div className="flex flex-col items-center gap-1.5 text-zinc-700"><ImagePlus size={20} /><span className="text-[9px]">{block.image_path ? 'Panel image not available' : 'No panel matched'}</span></div>}
          {text && <div className="pointer-events-none absolute inset-x-2 bottom-2 rounded bg-black/70 px-2 py-1 text-center"><p lang="ta" style={{ color: swatch }} className={`font-semibold leading-snug ${SUBTITLE_SIZE_CLASS[subtitleSize] || SUBTITLE_SIZE_CLASS.medium}`}>{text}</p></div>}
        </div>
        <div className="flex min-w-0 flex-1 flex-col justify-between gap-2">
          <div>
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="rounded-md bg-[#b7f34a]/10 px-1.5 py-0.5 font-mono text-[9px] font-semibold text-[#b7f34a]">LINE {String(index + 1).padStart(2, '0')} / {total}</span>
              <span className="rounded-sm px-1.5 py-0.5 text-[8px] font-semibold" style={{ background: color.soft, color: color.text }}>{block.speaker || 'Narrator'}</span>
              <span className="text-[9px] text-zinc-500">{emotion} · {duration.toFixed(1)}s</span>
            </div>
            <p className="mt-2 line-clamp-3 text-[10px] leading-4 text-zinc-500">{block.original_text || 'No original text'}</p>
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            <button onClick={() => onPlay(block)} disabled={!!busy} title="Play the Tamil audio for this segment" className="flex h-8 items-center gap-1.5 rounded-lg bg-[#b7f34a] px-3 text-[10px] font-bold text-[#14180e] transition hover:bg-[#c8ff62] disabled:opacity-45">
              {previewing ? <LoaderCircle size={12} className="animate-spin" /> : isPlaying ? <Pause size={12} /> : <Play size={11} fill="currentColor" />}
              {previewing ? 'Preparing audio…' : isPlaying ? 'Playing segment' : 'Play segment'}
            </button>
            <span className="text-[9px] text-zinc-600">Subtitle: {subtitleSize} · {subtitleColor}</span>
          </div>
        </div>
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-1.5 border-t border-white/[.06] pt-2.5">
        <button onClick={onUndo} disabled={!canUndo} title="Undo the last timeline edit" className={toolButton}><Undo2 size={11} /> Undo</button>
        <button onClick={onRedo} disabled={!canRedo} title="Redo the last undone edit" className={toolButton}><Redo2 size={11} /> Redo</button>
        <span className="mx-0.5 h-4 w-px bg-white/[.07]" />
        <button onClick={onSplit} disabled={duration < 0.8} title="Split the selected segment into two equal parts" className={toolButton}><Scissors size={11} /> Split</button>
        <button onClick={() => onTrim(block, -0.2)} title="Shorten the selected segment by 0.2 seconds" className={toolButton}>-0.2s</button>
        <button onClick={() => onTrim(block, 0.2)} title="Lengthen the selected segment by 0.2 seconds" className={toolButton}>+0.2s</button>
        <button onClick={onDeleteSilent} disabled={!hasSilent} title="Remove the nearest silent beat (a segment with no text)" className={toolButton}><Trash2 size={11} /> Delete silent beat</button>
      </div>
    </div>
  )
}

function StoryTimeline({ blocks, activeId, onSelect, onResizeStart, totalDuration, stageProps }) {
  const trackRef = useRef(null)
  const activeIndex = blocks.findIndex(block => block.id === activeId)
  const active = activeIndex >= 0 ? blocks[activeIndex] : null
  return (
    <div className="border-b border-white/[.06] bg-[#0f1014] px-4 py-3 sm:px-5">
      <ManualStage block={active} index={activeIndex} total={blocks.length} {...stageProps} />
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="text-[9px] font-semibold uppercase tracking-[.16em] text-zinc-500">Visual story timeline</span>
          <span title="Total chapter runtime" className="rounded-full border border-[#b7f34a]/20 bg-[#b7f34a]/[.06] px-2 py-0.5 font-mono text-[9px] font-semibold text-[#b7f34a]">{formatClock(totalDuration)}</span>
        </div>
        {active && <div className="flex items-center gap-1.5">
          <span className="text-[9px] text-zinc-500">Line {String(activeIndex + 1).padStart(2, '0')} · {effectiveDuration(active).toFixed(1)}s</span>
        </div>}
      </div>
      <div ref={trackRef} className="studio-scroll flex gap-1.5 overflow-x-auto pb-1">
        {blocks.map((block, index) => {
          const duration = effectiveDuration(block)
          const color = speakerColor(block)
          const emotion = normalizeEmotion(block.emotion)
          const emotionColor = EMOTION_COLORS[emotion] || '#94a3b8'
          const selected = block.id === activeId
          const panelLabel = `P${block.panel_index || index + 1}`
          const preview = (block.tamil_text || block.original_text || '').trim() || '—'
          return (
            <div key={block.id} role="button" tabIndex={0} onClick={() => onSelect(block)} onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onSelect(block) } }} style={{ flex: `${duration} 0 0`, minWidth: 76 }} title={`${panelLabel} · ${block.speaker || 'Narrator'} · ${emotion} · ${duration.toFixed(1)}s`} className={`group relative shrink-0 cursor-pointer overflow-hidden rounded-lg border text-left transition ${selected ? 'border-[#b7f34a]/60 bg-[#17191c] ring-1 ring-[#b7f34a]/25' : 'border-white/[.07] bg-[#0d0e12] hover:border-white/[.16]'}`}>
              <div className="flex h-11 items-center gap-1.5 border-b border-white/[.05] bg-black/20 px-1.5">
                {block.panel_preview_url ? <img src={block.panel_preview_url} alt={`Panel ${panelLabel}`} loading="lazy" className="h-8 w-6 shrink-0 rounded object-cover" /> : <span className="grid h-8 w-6 shrink-0 place-items-center rounded bg-white/[.04] text-zinc-600"><ImagePlus size={11} /></span>}
                <span className="truncate font-mono text-[9px] font-semibold text-zinc-300">{panelLabel}</span>
              </div>
              <div className="px-1.5 py-1.5" style={{ background: color.soft }}>
                <div className="flex items-center justify-between gap-1">
                  <span className="truncate text-[8px] font-semibold" style={{ color: color.text }}>{block.speaker || 'Narrator'}</span>
                  <span className="shrink-0 rounded-sm px-1 text-[7px] font-semibold" style={{ background: `${emotionColor}22`, color: emotionColor }}>{emotion}</span>
                </div>
                <p lang="ta" className="mt-1 line-clamp-2 text-[9px] leading-3.5 text-zinc-300">{preview}</p>
                <div className="mt-1 font-mono text-[8px] text-zinc-500">{duration.toFixed(1)}s</div>
              </div>
              <div className="h-0.5 w-full" style={{ background: emotionColor }} />
              <div onPointerDown={e => onResizeStart(e, block, duration, totalDuration, trackRef)} onClick={e => e.stopPropagation()} title="Drag to change duration" className="absolute right-0 top-0 h-full w-2 cursor-ew-resize touch-none opacity-0 transition group-hover:opacity-100" style={{ background: 'linear-gradient(to right, transparent, rgba(183,243,74,.4))' }} />
            </div>
          )
        })}
      </div>
      <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-[8px] text-zinc-600">
        {Object.entries(SPEAKER_COLORS).map(([name, color]) => <span key={name} className="flex items-center gap-1"><span className="h-1.5 w-1.5 rounded-full" style={{ background: color.text }} />{name}</span>)}
        <span className="text-zinc-700">·</span>
        {Object.entries(EMOTION_COLORS).map(([name, color]) => <span key={name} className="flex items-center gap-1"><span className="h-1.5 w-1.5 rounded-full" style={{ background: color }} />{name}</span>)}
      </div>
    </div>
  )
}

function App() {
  const [mode, setMode] = useState('manhwa')
  const [blocks, setBlocks] = useState(starter)
  const [fileList, setFileList] = useState([])
  const [totalPages, setTotalPages] = useState(0)
  const [startPage, setStartPage] = useState('')
  const [endPage, setEndPage] = useState('')
  const [chapterUrl, setChapterUrl] = useState('')
  const [ocrLanguage, setOcrLanguage] = useState('en')
  const [cover, setCover] = useState(null)
  const [coverPath, setCoverPath] = useState('')
  const [coverPreview, setCoverPreview] = useState('')
  const [coverPage, setCoverPage] = useState(1)
  const [coverBusy, setCoverBusy] = useState(false)
  const [coverOnly, setCoverOnly] = useState(false)
  const [burnSubtitles, setBurnSubtitles] = useState(false)
  const [ratio, setRatio] = useState('9:16')
  const [activeId, setActiveId] = useState(1)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [videoUrl, setVideoUrl] = useState('')
  const [audioUrl, setAudioUrl] = useState('')
  const [workspaceDir, setWorkspaceDir] = useState('')
  const [forceRefetch, setForceRefetch] = useState(false)
  const [folderBusy, setFolderBusy] = useState(false)
  const [cachedHit, setCachedHit] = useState(false)
  const [playing, setPlaying] = useState(null)
  const [subtitleSize, setSubtitleSize] = useState('medium')
  const [subtitleColor, setSubtitleColor] = useState('white')
  const [stylePreset, setStylePreset] = useState('default')
  const [silentDuration, setSilentDuration] = useState(1.8)
  const [includeSilentPanels, setIncludeSilentPanels] = useState(true)

  function selectStylePreset(key) {
    setStylePreset(key)
    if (key === 'tamil_recap') { setRatio('16:9'); setSubtitleColor('yellow'); setSilentDuration(1.0) }
    if (key === 'shorts_vertical') { setRatio('9:16') }
  }
  const [musicMood, setMusicMood] = useState('none')
  const [musicVolume, setMusicVolume] = useState(15)
  const [renderStep, setRenderStep] = useState(0)
  const [renderStatus, setRenderStatus] = useState(null)
  const [cancelBusy, setCancelBusy] = useState(false)
  const [histTick, setHistTick] = useState(0)
  const [renderError, setRenderError] = useState('')
  const [srtUrl, setSrtUrl] = useState('')
  const [vttUrl, setVttUrl] = useState('')
  const [systemStatus, setSystemStatus] = useState(null)
  const [freeBusy, setFreeBusy] = useState(false)
  const [resourceStatus, setResourceStatus] = useState(null)
  const [engineMode, setEngineMode] = useState('online')
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [drawerTab, setDrawerTab] = useState('characters')
  const [characters, setCharacters] = useState([])
  const [charForm, setCharForm] = useState(emptyCharacter)
  const [charBusy, setCharBusy] = useState('')
  const [glossaryRows, setGlossaryRows] = useState([{ source: '', target: '' }])
  const [glossaryBusy, setGlossaryBusy] = useState(false)
  const [editorMode, setEditorMode] = useState('auto')
  const [defaultVoiceEngine, setDefaultVoiceEngine] = useState('edge-tts')
  const [scriptView, setScriptView] = useState('rows')
  const [bookScriptLayout, setBookScriptLayout] = useState('page')
  const [bookPage, setBookPage] = useState(1)
  const [pageJump, setPageJump] = useState('')
  const [singleTamil, setSingleTamil] = useState('')
  const [singleDirty, setSingleDirty] = useState(false)
  const [showSilentLines, setShowSilentLines] = useState(false)
  const [projectId, setProjectId] = useState('')
  const [projectTitle, setProjectTitle] = useState('Untitled project')
  const [projectsOpen, setProjectsOpen] = useState(false)
  const [projects, setProjects] = useState([])
  const [projectsBusy, setProjectsBusy] = useState('')
  const [saveBusy, setSaveBusy] = useState(false)
  const [panels, setPanels] = useState([])
  const [fullVoiceBusy, setFullVoiceBusy] = useState(false)
  const [fullVoiceUrl, setFullVoiceUrl] = useState('')
  const [fullVoicePath, setFullVoicePath] = useState('')
  const [fullVoiceDuration, setFullVoiceDuration] = useState(0)
  const fullAudioRef = useRef(null)
  const imageInput = useRef(null)
  const bookInput = useRef(null)
  const coverInput = useRef(null)
  const sampleInput = useRef(null)
  const undoRef = useRef([])
  const redoRef = useRef([])
  const blocksRef = useRef(blocks)
  blocksRef.current = blocks

  const wsQuery = workspaceDir.trim() ? `?workspace_dir=${encodeURIComponent(workspaceDir.trim())}` : ''
  const wsBody = () => (workspaceDir.trim() ? { workspace_dir: workspaceDir.trim() } : {})
  const continuousBook = mode === 'book' && coverOnly
  const bookPageView = mode === 'book' && bookScriptLayout === 'page'
  const translatedScriptText = (list = blocks) => (continuousBook ? buildContinuousText(list, 'tamil_text') : buildScriptText(list, 'tamil_text', showSilentLines))

  useEffect(() => {
    let alive = true
    const poll = async () => {
      try {
        const [sysResp, resResp] = await Promise.all([
          fetch(`${API}/api/system-status`),
          fetch(`${API}/api/resource-status`),
        ])
        if (sysResp.ok) {
          const data = await sysResp.json()
          if (alive) setSystemStatus(data)
        }
        if (resResp.ok) {
          const data = await resResp.json()
          if (alive) setResourceStatus(data)
        }
      } catch { /* backend offline; keep the last known status */ }
    }
    poll()
    const timer = window.setInterval(poll, 5000)
    return () => { alive = false; window.clearInterval(timer) }
  }, [])

  useEffect(() => {
    let alive = true
    fetch(`${API}/api/panels${wsQuery}`).then(r => r.ok ? r.json() : { panels: [] }).then(data => { if (alive) setPanels(data.panels || []) }).catch(() => {})
    return () => { alive = false }
  }, [workspaceDir])

  useEffect(() => {
    if (scriptView !== 'single' || singleDirty || bookPageView) return
    setSingleTamil(translatedScriptText(blocks))
  }, [scriptView, singleDirty, blocks, showSilentLines, continuousBook, bookPageView])

  useEffect(() => {
    if (mode !== 'book' || !blocks.length) return
    const entries = blocks.map((block, index) => blockPageNumber(block, index))
    if (!entries.includes(Number(bookPage))) {
      setBookPage(entries[0])
      setPageJump(String(entries[0]))
    }
  }, [blocks, mode, bookPage])

  useEffect(() => {
    if (busy !== 'render') return
    let alive = true
    let timer
    const poll = async () => {
      try {
        const response = await fetch(`${API}/api/render-status`)
        if (response.ok) {
          const data = await response.json()
          if (alive) setRenderStatus(data)
        }
      } catch { /* keep the last known progress */ }
      if (alive) timer = window.setTimeout(poll, 600)
    }
    poll()
    return () => { alive = false; window.clearTimeout(timer) }
  }, [busy])

  useEffect(() => {
    let alive = true
    fetch(`${API}/api/characters${wsQuery}`).then(r => r.ok ? r.json() : { characters: [] }).then(data => { if (alive) setCharacters(data.characters || []) }).catch(() => {})
    fetch(`${API}/api/glossary${wsQuery}`).then(r => r.ok ? r.json() : { glossary: {} }).then(data => {
      if (!alive) return
      const entries = Object.entries(data.glossary || {}).map(([source, target]) => ({ source, target }))
      setGlossaryRows(entries.length ? [...entries, { source: '', target: '' }] : [{ source: '', target: '' }])
    }).catch(() => {})
    return () => { alive = false }
  }, [workspaceDir])

  async function saveCharacter() {
    if (!charForm.name.trim()) return setError('Give the character a name first.')
    setError(''); setCharBusy('save')
    try {
      const response = await fetch(`${API}/api/characters`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ character: { ...charForm, name: charForm.name.trim() }, ...wsBody() }) })
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Could not save the character.')
      const saved = data.character
      setCharacters(current => current.some(item => item.id === saved.id) ? current.map(item => item.id === saved.id ? saved : item) : [...current, saved])
      setCharForm(emptyCharacter())
      toast(`${saved.name} saved`)
    } catch (err) { setError(err.message || 'Could not save the character.') }
    finally { setCharBusy('') }
  }

  async function deleteCharacter(id) {
    setCharBusy(id)
    try {
      const response = await fetch(`${API}/api/characters/${encodeURIComponent(id)}${wsQuery}`, { method: 'DELETE' })
      if (!response.ok) throw new Error((await response.json()).detail || 'Could not delete the character.')
      setCharacters(current => current.filter(item => item.id !== id))
      setBlocks(current => current.map(block => block.character_id === id ? { ...block, character_id: undefined } : block))
      toast('Character removed')
    } catch (err) { setError(err.message || 'Could not delete the character.') }
    finally { setCharBusy('') }
  }

  async function uploadSample(file) {
    if (!file) return
    setError(''); setCharBusy('sample')
    try {
      const form = new FormData()
      form.append('file', file)
      if (workspaceDir.trim()) form.append('workspace_dir', workspaceDir.trim())
      const response = await fetch(`${API}/api/characters/upload-sample`, { method: 'POST', body: form })
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Could not upload the voice sample.')
      setCharForm(current => ({ ...current, ref_audio_path: data.ref_audio_path, engine: 'indicf5' }))
      toast('Reference voice sample uploaded')
    } catch (err) { setError(err.message || 'Could not upload the voice sample.') }
    finally { setCharBusy(''); if (sampleInput.current) sampleInput.current.value = '' }
  }

  async function saveGlossary() {
    const glossary = {}
    glossaryRows.forEach(row => { if (row.source.trim() && row.target.trim()) glossary[row.source.trim()] = row.target.trim() })
    setError(''); setGlossaryBusy(true)
    try {
      const response = await fetch(`${API}/api/glossary`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ glossary, ...wsBody() }) })
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Could not save the glossary.')
      const entries = Object.entries(data.glossary || {}).map(([source, target]) => ({ source, target }))
      setGlossaryRows(entries.length ? [...entries, { source: '', target: '' }] : [{ source: '', target: '' }])
      toast('Glossary saved')
    } catch (err) { setError(err.message || 'Could not save the glossary.') }
    finally { setGlossaryBusy(false) }
  }

  const syncHistory = () => setHistTick(t => t + 1)
  const clearHistory = () => { undoRef.current = []; redoRef.current = []; syncHistory() }
  function commitBlocks(updater, message) {
    const current = blocksRef.current
    const next = typeof updater === 'function' ? updater(current) : updater
    if (!next || next === current) return null
    undoRef.current = [...undoRef.current.slice(-49), current]
    redoRef.current = []
    blocksRef.current = next
    setBlocks(next)
    syncHistory()
    if (message) toast(message)
    return next
  }
  function undo() {
    const previous = undoRef.current.pop()
    if (!previous) return
    redoRef.current = [...redoRef.current, blocksRef.current]
    blocksRef.current = previous
    setBlocks(previous)
    setActiveId(id => previous.some(block => block.id === id) ? id : previous[0]?.id ?? 1)
    syncHistory()
    toast('Undo')
  }
  function redo() {
    const next = redoRef.current.pop()
    if (!next) return
    undoRef.current = [...undoRef.current, blocksRef.current]
    blocksRef.current = next
    setBlocks(next)
    setActiveId(id => next.some(block => block.id === id) ? id : next[0]?.id ?? 1)
    syncHistory()
    toast('Redo')
  }

  function assignSpeaker(blockId, value) {
    if (value.startsWith('char:')) {
      const profile = characters.find(item => item.id === value.slice(5))
      if (!profile) return
      commitBlocks(current => current.map(block => block.id === blockId ? {
        ...block,
        character_id: profile.id,
        speaker: profile.role,
        gender: profile.gender || (profile.role === 'Female' ? 'female' : 'male'),
        emotion: normalizeEmotion(profile.default_emotion, block.emotion),
        pitch: parseDelta(profile.pitch, -20, 20),
        speed: parseDelta(profile.rate, -50, 50),
        engine: profile.engine,
        ref_audio_path: profile.ref_audio_path || undefined,
        ref_text: profile.ref_text || undefined,
      } : block))
      return
    }
    const nextGender = value === 'Female' ? 'female' : 'male'
    commitBlocks(current => current.map(block => block.id === blockId ? { ...block, speaker: value, gender: nextGender, character_id: undefined, engine: undefined, ref_audio_path: undefined, ref_text: undefined } : block))
  }

  const setBlock = (id, key, value) => commitBlocks(current => current.map(block => block.id === id ? { ...block, [key]: value } : block))
  const toast = (message) => { setNotice(message); window.setTimeout(() => setNotice(''), 3200) }

  function applyDefaultEngine(engine) {
    const normalized = normalizeVoiceEngine(engine)
    setDefaultVoiceEngine(normalized)
    const current = blocksRef.current
    const label = voiceEngineLabel(normalized)
    if (!current.length) return toast(`Default voice engine: ${label}`)
    let changed = 0
    const next = current.map(block => {
      const previous = normalizeVoiceEngine(block.engine)
      if (block.engine === normalized) return block
      changed += 1
      if (previous === normalized) return { ...block, engine: normalized }
      return { ...block, engine: normalized, audio_path: undefined, audio_url: undefined, duration: undefined }
    })
    if (!changed) return toast(`All ${current.length} lines already use ${label}`)
    commitBlocks(next)
    toast(`Switched ${changed} ${changed === 1 ? 'line' : 'lines'} to ${label}`)
    persistProjectBlocks(next)
  }

  function changeBlockEngine(id, engine) {
    const normalized = normalizeVoiceEngine(engine)
    commitBlocks(current => current.map(block => {
      if (block.id !== id || block.engine === normalized) return block
      if (normalizeVoiceEngine(block.engine) === normalized) return { ...block, engine: normalized }
      return { ...block, engine: normalized, audio_path: undefined, audio_url: undefined, duration: undefined }
    }))
  }

  async function persistProjectBlocks(nextBlocks) {
    if (!nextBlocks?.length) return
    try {
      const response = await fetch(`${API}/api/projects/save`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: projectId || undefined, title: projectTitle.trim() || 'Untitled project', mode, editor_mode: editorMode, source: chapterUrl.trim() || fileList[0]?.name || '', blocks: toApiBlocks(nextBlocks), outputs: { mp4_url: videoUrl || null, mp3_url: audioUrl || null, srt_url: srtUrl || null, vtt_url: vttUrl || null, full_voice_url: fullVoiceUrl || null, cover_path: coverPath || null, cover_url: coverPreview || null }, ...wsBody() }) })
      if (!response.ok) return
      const data = await response.json()
      if (data.project?.id) setProjectId(data.project.id)
    } catch { return }
  }

  async function uploadCover(file) {
    if (!file) { setCover(null); setCoverPath(''); setCoverPreview(''); return }
    setCover(file); setCoverPath(''); setCoverPreview(''); setCoverBusy(true); setError('')
    try {
      const form = new FormData()
      form.append('file', file)
      const response = await fetch(`${API}/api/upload/cover`, { method: 'POST', body: form })
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Could not upload the cover image.')
      setCoverPath(data.cover_path || '')
      setCoverPreview(data.cover_url || '')
      toast('Cover image uploaded')
    } catch (err) {
      setCover(null); setCoverPath(''); setCoverPreview('')
      setError(err.message || 'Could not upload the cover image.')
    } finally { setCoverBusy(false) }
  }

  async function pickBookCoverPage() {
    const book = fileList[0]
    if (!book) return setError('Choose a book first to pick a cover page.')
    const page = Math.max(1, Math.floor(Number(coverPage) || 1))
    setCoverBusy(true); setError('')
    try {
      const form = new FormData()
      form.append('file', book)
      form.append('page', String(page))
      if (workspaceDir.trim()) form.append('workspace_dir', workspaceDir.trim())
      const response = await fetch(`${API}/api/extract/book-cover`, { method: 'POST', body: form })
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Could not extract that cover page.')
      setCoverPath(data.cover_path || '')
      setCoverPreview(data.cover_url || '')
      setCover(null)
      toast(`Cover page ${page} selected`)
    } catch (err) { setError(err.message || 'Could not extract that cover page.') }
    finally { setCoverBusy(false) }
  }

  async function openOutputFolder() {
    try {
      const response = await fetch(`${API}/api/open-output-folder`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ path: videoUrl || audioUrl || srtUrl || vttUrl || null, workspace_dir: workspaceDir.trim() || null }) })
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Could not open the output folder.')
      toast('Opened the output folder')
    } catch (err) { setError(err.message || 'Could not open the output folder. Is the local backend running?') }
  }

  async function pickFolder() {
    setError(''); setFolderBusy(true)
    try {
      const response = await fetch(`${API}/api/select-folder`, { method: 'POST' })
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Could not open the folder picker.')
      if (data.cancelled) return
      setWorkspaceDir(data.workspace_dir || '')
      setCachedHit(false)
      toast('Storage folder selected')
    } catch (err) { setError(err.message || 'Could not open the folder picker. Is the local backend running?') }
    finally { setFolderBusy(false) }
  }

  async function handleBookFiles(files) {
    const dropped = Array.from(files || []).filter(file => /\.(pdf|epub|docx|txt)$/i.test(file.name || ''))
    if (!dropped.length) return setError('Drop a PDF, EPUB, DOCX, or TXT file.')
    const chosen = dropped.slice(0, 1)
    setFileList(chosen); setError(''); setTotalPages(0); setStartPage(''); setEndPage(''); setBookPage(1); setPageJump('')
    try {
      const form = new FormData()
      form.append('file', chosen[0])
      if (workspaceDir.trim()) form.append('workspace_dir', workspaceDir.trim())
      const response = await fetch(`${API}/api/book-info`, { method: 'POST', body: form })
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Could not read the book page count.')
      const total = Number(data.total_pages || 0)
      setTotalPages(total)
      if (total > 0) { setStartPage(1); setEndPage(total) }
    } catch (err) { setError(err.message || 'Could not inspect that book.') }
  }

  function clearFileList() {
    setFileList([])
    if (mode === 'book') { setTotalPages(0); setStartPage(''); setEndPage(''); setBookPage(1); setPageJump('') }
  }

  async function extract() {
    setError('')
    if (mode === 'manhwa' && !chapterUrl.trim() && !fileList.length) return setError('Add a chapter link or select at least one image to get started.')
    if (mode === 'book' && !fileList.length) return setError('Choose a PDF, EPUB, DOCX, or TXT book first.')
    setBusy('extract'); setCachedHit(false)
    try {
      const form = new FormData()
      let response
      if (mode === 'manhwa') {
        if (chapterUrl.trim()) form.append('chapter_url', chapterUrl.trim())
        form.append('source_language', ocrLanguage)
        if (workspaceDir.trim()) form.append('workspace_dir', workspaceDir.trim())
        form.append('force_refetch', forceRefetch ? 'true' : 'false')
        fileList.forEach(file => form.append('files', file))
        response = await fetch(`${API}/api/extract/manhwa`, { method: 'POST', body: form })
      } else {
        const isPdf = /\.pdf$/i.test(fileList[0].name || '')
        form.append('file', fileList[0])
        form.append('granularity', isPdf ? 'page' : 'chunk')
        if (isPdf) {
          if (String(startPage).trim()) form.append('start_page', String(startPage).trim())
          if (String(endPage).trim()) form.append('end_page', String(endPage).trim())
        }
        if (workspaceDir.trim()) form.append('workspace_dir', workspaceDir.trim())
        response = await fetch(`${API}/api/extract/book`, { method: 'POST', body: form })
      }
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Could not extract text from that source.')
      const next = (data.blocks || []).map((block, index) => ({ ...(block.emotion === undefined ? { emotion: 'Neutral' } : {}), pitch: 0, speed: 0, tamil_text: '', ...block, engine: normalizeVoiceEngine(block.engine || defaultVoiceEngine), id: block.id ?? index + 1, emotion: normalizeEmotion(block.emotion) }))
      if (!next.length) throw new Error('No readable text was found. Try a clearer image or another document.')
      if (data.workspace_dir) setWorkspaceDir(data.workspace_dir)
      setCachedHit(mode === 'manhwa' && data.cached === true)
      setBlocks(next); clearHistory(); setSingleDirty(false); setActiveId(next[0].id); setVideoUrl(''); setAudioUrl(''); setSrtUrl(''); setVttUrl('')
      setFullVoiceUrl(''); setFullVoicePath(''); setFullVoiceDuration(0)
      if (mode === 'book') {
        const firstPage = blockPageNumber(next[0], 0)
        setBookScriptLayout('page')
        setBookPage(firstPage)
        setPageJump(String(firstPage))
        if (data.total_pages) {
          const total = Number(data.total_pages) || 0
          setTotalPages(total)
          if (total > 0) {
            if (!String(startPage).trim()) setStartPage(1)
            if (!String(endPage).trim()) setEndPage(total)
          }
        }
        setCoverPage(1)
        if (data.cover_path && !coverPath) {
          setCoverPath(data.cover_path)
          setCoverPreview(data.cover_url || '')
          setCover(null)
        }
      }
      toast(data.cached === true ? `${next.length} ${next.length === 1 ? 'line' : 'lines'} loaded from local cache` : data.granularity === 'page' ? `${next.length} ${next.length === 1 ? 'page' : 'pages'} extracted (one script per page)` : `${next.length} script ${next.length === 1 ? 'line' : 'lines'} extracted`)
    } catch (err) { setError(err.message || 'Could not connect to the local backend. Is it running on port 8000?') }
    finally { setBusy('') }
  }

  async function cancelOcr() {
    try {
      const response = await fetch(`${API}/api/extract/manhwa/cancel`, { method: 'POST' })
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Could not cancel OCR.')
      toast('OCR will stop after the current panel')
    } catch (err) { setError(err.message || 'Could not cancel OCR.') }
  }

  async function translateBlocks(limit = 0) {
    if (!blocks.length) return
    const target = limit ? blocks.slice(0, limit) : blocks
    setError(''); setBusy(limit ? 'translate-top' : 'translate')
    try {
      const response = await fetch(`${API}/api/translate`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ blocks: target, engine: engineMode === 'offline' ? 'opus_mt_dra' : 'online', ...wsBody() }) })
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Translation failed.')
      const byId = new Map(blocks.map(block => [block.id, block]))
      const returned = data.blocks.map(block => { const previous = byId.get(block.id); return { ...previous, ...block, pitch: block.pitch ?? previous?.pitch ?? 0, speed: block.speed ?? previous?.speed ?? 0, emotion: normalizeEmotion(block.emotion, previous?.emotion) } })
      let merged
      if (limit) {
        const translated = new Map(returned.map(block => [block.id, block]))
        merged = blocksRef.current.map(block => translated.get(block.id) || block)
      } else merged = returned
      setBlocks(merged); setSingleDirty(false)
      toast(data.untranslated_count ? `${data.untranslated_count} ${data.untranslated_count === 1 ? 'line' : 'lines'} could not be translated` : limit ? `First ${target.length} ${target.length === 1 ? 'line' : 'lines'} translated to Tamil` : 'Tamil translation is ready to review')
      return merged
    } catch (err) { setError(err.message || 'Could not connect to the local backend.'); return null }
    finally { setBusy('') }
  }

  async function translateBookPage() {
    const block = currentPageBlock
    if (!block) return toast('Extract a book page first')
    if (busy) return
    setError(''); setBusy('translate-page')
    try {
      const response = await fetch(`${API}/api/translate`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ blocks: toApiBlocks([block]), engine: engineMode === 'offline' ? 'opus_mt_dra' : 'online', ...wsBody() }) })
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Translation failed.')
      const returned = (data.blocks || [])[0]
      if (!returned) throw new Error('No translation returned for this page.')
      const merged = blocksRef.current.map(item => item.id === block.id ? { ...item, ...returned, pitch: returned.pitch ?? item.pitch ?? 0, speed: returned.speed ?? item.speed ?? 0, emotion: normalizeEmotion(returned.emotion, item.emotion) } : item)
      commitBlocks(merged, `Page ${currentPageNumber} translated to Tamil`)
      toast(returned.translated === false ? `Page ${currentPageNumber} could not be fully translated` : `Page ${currentPageNumber} translated to Tamil`)
    } catch (err) { setError(err.message || 'Could not translate this page.') }
    finally { setBusy('') }
  }

  async function translateSingleAll() {
    if (!blocks.length || busy) return
    setSingleDirty(false); setSingleTamil(translatedScriptText(blocksRef.current))
    const merged = await translateBlocks(0)
    if (merged) { setSingleTamil(translatedScriptText(merged)); setSingleDirty(false) }
  }

  async function copyScriptText(text, label) {
    if (!String(text || '').trim()) return toast(`No ${label} text to copy`)
    try { await navigator.clipboard.writeText(text); toast(`${label} copied to clipboard`) }
    catch { toast('Clipboard is not available. Select the text and copy it manually.') }
  }

  function applySingleTamil() {
    const current = blocksRef.current
    if (continuousBook) {
      if (!current.length || !String(singleTamil || '').trim()) return toast('No Tamil script to apply')
      const parts = splitTextForBlocks(singleTamil, current)
      if (parts.length !== current.length) return toast('Could not match the Tamil script to the book lines')
      let changed = false
      const next = current.map((block, index) => {
        const text = String(parts[index] || '').trim()
        if (text === (block.tamil_text || '')) return block
        changed = true
        return { ...block, tamil_text: text }
      })
      if (!changed) return toast('Continuous Tamil script already matches the book')
      commitBlocks(next, 'Applied continuous Tamil script to the whole book')
      return
    }
    const byLine = new Map()
    const byPanel = new Map()
    String(singleTamil || '').split(/\r?\n/).forEach(line => {
      const match = SCRIPT_LINE_RE.exec(line)
      if (!match) return
      const text = match[3].trim()
      byLine.set(Number(match[1]), text)
      if (!byPanel.has(Number(match[2]))) byPanel.set(Number(match[2]), text)
    })
    if (!byLine.size && !byPanel.size) return toast('No [Lxxxx | Pxxx] lines found to apply')
    const panelCounts = new Map()
    current.forEach((block, index) => {
      const panel = Number(block.panel_index) || index + 1
      panelCounts.set(panel, (panelCounts.get(panel) || 0) + 1)
    })
    let matched = 0
    let changed = false
    const next = current.map((block, index) => {
      const panel = Number(block.panel_index) || index + 1
      let text
      if (byLine.has(index + 1)) text = byLine.get(index + 1)
      else if (panelCounts.get(panel) === 1 && byPanel.has(panel)) text = byPanel.get(panel)
      if (text === undefined) return block
      matched += 1
      if (text === (block.tamil_text || '')) return block
      changed = true
      return { ...block, tamil_text: text }
    })
    if (!matched) return toast('No matching lines found to apply')
    if (!changed) return toast(`Applied ${matched} ${matched === 1 ? 'line' : 'lines'} to panels (no text changed)`)
    commitBlocks(next, `Applied ${matched} ${matched === 1 ? 'line' : 'lines'} to panels`)
  }

  async function preview(block) {
    if (!block.tamil_text?.trim()) return setError('Add a Tamil translation before playing a voice sample.')
    setError(''); setBusy(`preview-${block.id}`)
    try {
      const response = await fetch(`${API}/api/preview-voice`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text: block.tamil_text, speaker: block.speaker, gender: block.gender || (block.speaker === 'Female' ? 'female' : 'male'), emotion: normalizeEmotion(block.emotion), pitch: `${signed(block.pitch)}Hz`, rate: `${signed(block.speed)}%`, engine: normalizeVoiceEngine(block.engine || defaultVoiceEngine), ref_audio_path: block.ref_audio_path || null, ref_text: block.ref_text || null }) })
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Voice preview failed.')
      const audio = new Audio(data.audio_url)
      setPlaying(block.id); audio.onended = () => setPlaying(null); audio.onerror = () => setPlaying(null)
      await audio.play()
    } catch (err) { setError(err.message || 'Could not generate the voice sample.') }
    finally { setBusy('') }
  }

  async function cancelRender() {
    setCancelBusy(true)
    try { await fetch(`${API}/api/render-cancel`, { method: 'POST' }) } catch { /* the render poll shows the final state */ }
    finally { setCancelBusy(false) }
  }

  async function generate() {
    if (coverBusy) return setError('Wait for the cover image to finish uploading.')
    setError(''); setRenderError(''); setRenderStep(0); setRenderStatus(null); setBusy('render'); setVideoUrl(''); setAudioUrl(''); setSrtUrl(''); setVttUrl('')
    const stepTimers = [
      window.setTimeout(() => setRenderStep(1), 1500),
      window.setTimeout(() => setRenderStep(2), 4500),
    ]
    try {
      const response = await fetch(`${API}/api/render`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ default_voice_engine: normalizeVoiceEngine(defaultVoiceEngine), blocks: blocks.map(({ pitch, speed, ...block }) => ({ ...block, engine: normalizeVoiceEngine(block.engine || defaultVoiceEngine), emotion: normalizeEmotion(block.emotion), pitch: `${signed(pitch)}Hz`, rate: `${signed(speed)}%` })), mode, aspect_ratio: ratio, cover_path: mode === 'book' && coverPath ? coverPath : null, cover_only: mode === 'book' && coverOnly, full_voice_path: mode === 'book' && coverOnly && fullVoicePath ? fullVoicePath : null, burned_subtitles: mode === 'book' && coverOnly ? burnSubtitles : true, output_name: 'kadhai-studio', subtitle_size: subtitleSize, subtitle_color: subtitleColor, style_preset: stylePreset, silent_duration: stylePreset === 'tamil_recap' ? 1.0 : silentDuration, music_mood: musicMood, music_volume: musicVolume, include_silent_panels: mode === 'manhwa' ? includeSilentPanels : false, workspace_dir: workspaceDir.trim() || null }) })
      const data = await response.json()
      if (!response.ok) {
        const detail = data.detail || 'Video rendering failed.'
        if (response.status === 409 || /cancel/i.test(detail)) throw Object.assign(new Error(detail), { cancelled: true })
        throw new Error(detail)
      }
      setVideoUrl(data.video_url); setAudioUrl(data.audio_url); setSrtUrl(data.srt_url || ''); setVttUrl(data.vtt_url || ''); toast('Your Tamil dub is ready to preview and download')
    } catch (err) {
      if (err.cancelled || /cancel/i.test(err.message || '')) toast('Render cancelled')
      else setRenderError(err.message || 'Rendering failed. Check that the local backend and FFmpeg are available.')
    }
    finally { stepTimers.forEach(timer => window.clearTimeout(timer)); setBusy('') }
  }

  function bulkVoice(action) {
    if (!blocks.length) return
    commitBlocks(current => current.map(block => {
      const base = { ...block, character_id: undefined, engine: undefined, ref_audio_path: undefined, ref_text: undefined }
      if (action === 'narrator') return { ...base, speaker: 'Narrator' }
      if (action === 'female') return /["“”'‘’]/.test(block.original_text || '') ? { ...base, speaker: 'Female' } : block
      return { ...base, speaker: 'Narrator', emotion: 'Neutral', pitch: 0, speed: 0 }
    }))
    toast(action === 'narrator' ? 'All lines set to Narrator' : action === 'female' ? 'Quoted lines tagged as Female' : 'Voice tones reset')
  }

  function changeMode(next) { setMode(next); setFileList([]); setError(''); setIncludeSilentPanels(next === 'manhwa'); setCoverOnly(next === 'book'); setBurnSubtitles(false); setVideoUrl(''); setAudioUrl(''); setSrtUrl(''); setVttUrl(''); setTotalPages(0); setStartPage(''); setEndPage(''); setBookPage(1); setPageJump(''); setBookScriptLayout('page') }
  async function freeMemory() {
    setError(''); setFreeBusy(true)
    try {
      const response = await fetch(`${API}/api/free-memory`, { method: 'POST' })
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Could not free memory.')
      if (data.system) setSystemStatus(data.system)
      toast(data.unloaded ? 'Cached models unloaded' : 'Memory cache cleared')
    } catch (err) { setError(err.message || 'Could not free memory.') }
    finally { setFreeBusy(false) }
  }
  const totalWords = blocks.reduce((sum, block) => sum + (block.original_text || '').trim().split(/\s+/).filter(Boolean).length, 0)
  const panelOptions = panels.length ? panels : Array.from(new Map(blocks.filter(block => block.image_path).map(block => [block.image_path, { index: Number(block.panel_index) || 0, image_path: block.image_path, preview_url: block.panel_preview_url }])).values()).sort((a, b) => a.index - b.index)
  const silentLineCount = blocks.filter(isSilentBlock).length
  const sourceScriptText = continuousBook ? buildContinuousText(blocks, 'original_text') : buildScriptText(blocks, 'original_text', showSilentLines)
  const visibleLineCount = blocks.filter(block => showSilentLines || !isSilentBlock(block)).length
  const bookPageEntries = blocks.map((block, index) => ({ block, pageNumber: blockPageNumber(block, index), index }))
  const currentBookPageEntry = bookPageEntries.find(entry => entry.pageNumber === Number(bookPage)) || bookPageEntries[0] || null
  const currentPageBlock = currentBookPageEntry?.block || null
  const currentPageNumber = currentBookPageEntry?.pageNumber || 0
  const currentBookPageIndex = currentBookPageEntry ? bookPageEntries.findIndex(entry => entry.pageNumber === currentBookPageEntry.pageNumber) : -1
  const hasPrevBookPage = currentBookPageIndex > 0
  const hasNextBookPage = currentBookPageIndex >= 0 && currentBookPageIndex < bookPageEntries.length - 1
  function goToBookPage(pageNumber) {
    const target = bookPageEntries.find(entry => entry.pageNumber === Number(pageNumber))
    if (!target) return toast(`Page ${pageNumber} is not loaded. Extract that page range first.`)
    setBookPage(target.pageNumber)
    setPageJump(String(target.pageNumber))
  }
  function jumpToBookPage() {
    const value = Number(String(pageJump).trim())
    if (!Number.isFinite(value) || value < 1) return toast('Enter a valid page number')
    goToBookPage(Math.floor(value))
  }

  const toApiBlocks = (list = blocksRef.current) => list.map(({ pitch, speed, ...block }) => ({ ...block, text: block.original_text || block.text || '', original_text: block.original_text || '', engine: normalizeVoiceEngine(block.engine || defaultVoiceEngine), emotion: normalizeEmotion(block.emotion), pitch: `${signed(pitch)}Hz`, rate: `${signed(speed)}%` }))
  const fromProjectBlocks = list => (list || []).map((block, index) => ({ ...block, id: Number(block.id) || index + 1, original_text: block.original_text ?? block.text ?? '', tamil_text: block.tamil_text || '', engine: normalizeVoiceEngine(block.engine || block.voice_engine || 'edge-tts'), pitch: toNumber(block.pitch), speed: toNumber(block.rate ?? block.speed), emotion: normalizeEmotion(block.emotion), panel_preview_url: block.panel_preview_url || null }))

  function moveBlock(index, direction) {
    commitBlocks(current => {
      const target = index + direction
      if (target < 0 || target >= current.length) return current
      const next = [...current]
      ;[next[index], next[target]] = [next[target], next[index]]
      return next
    })
  }

  function removeBlock(id) {
    const next = commitBlocks(current => current.filter(block => block.id !== id), 'Line removed')
    if (next && id === activeId) setActiveId(next[0]?.id ?? 1)
  }

  function splitSelected() {
    const current = blocksRef.current
    const block = current.find(item => item.id === activeId)
    if (!block) return toast('Select a timeline segment first')
    const duration = effectiveDuration(block)
    if (duration < 0.8) return toast('Segment is too short to split')
    const half = Math.max(0.4, Math.round((duration / 2) * 10) / 10)
    const splitWords = value => {
      const words = String(value || '').trim().split(/\s+/).filter(Boolean)
      if (words.length < 2) return [value || '', value || '']
      const cut = Math.ceil(words.length / 2)
      return [words.slice(0, cut).join(' '), words.slice(cut).join(' ')]
    }
    const [originalA, originalB] = splitWords(block.original_text)
    const [tamilA, tamilB] = splitWords(block.tamil_text)
    const nextId = Math.max(0, ...current.map(item => Number(item.id) || 0)) + 1
    const base = { ...block, custom_duration: half, audio_path: undefined, audio_url: undefined, duration: undefined }
    const first = { ...base, original_text: originalA, tamil_text: tamilA }
    const second = { ...base, id: nextId, original_text: originalB, tamil_text: tamilB }
    const index = current.findIndex(item => item.id === block.id)
    const next = [...current.slice(0, index), first, second, ...current.slice(index + 1)]
    undoRef.current = [...undoRef.current.slice(-49), current]
    redoRef.current = []
    blocksRef.current = next
    setBlocks(next); setActiveId(first.id); syncHistory()
    toast(`Line split into two ${half.toFixed(1)}s segments`)
  }

  function deleteSilentBeat() {
    const current = blocksRef.current
    const activeIndex = current.findIndex(item => item.id === activeId)
    let targetIndex = activeIndex >= 0 && isSilentBlock(current[activeIndex]) ? activeIndex : -1
    if (targetIndex < 0) targetIndex = current.findIndex((item, index) => index > activeIndex && isSilentBlock(item))
    if (targetIndex < 0) targetIndex = current.findIndex(isSilentBlock)
    if (targetIndex < 0) return toast('No silent beat to delete')
    const target = current[targetIndex]
    const next = commitBlocks(list => list.filter(item => item.id !== target.id), 'Silent beat deleted')
    if (next && target.id === activeId) setActiveId(next[Math.min(targetIndex, next.length - 1)]?.id ?? 1)
  }

  function selectTimelineBlock(block) {
    setActiveId(block.id)
    window.requestAnimationFrame(() => document.getElementById(`script-row-${block.id}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' }))
  }

  function stepDuration(block, delta) {
    commitBlocks(current => current.map(item => item.id === block.id ? { ...item, custom_duration: Math.max(0.4, Math.round((effectiveDuration(item) + delta) * 10) / 10) } : item), delta > 0 ? 'Segment lengthened by 0.2s' : 'Segment shortened by 0.2s')
  }

  function startDurationDrag(event, block, duration, totalDuration, trackRef) {
    event.stopPropagation(); event.preventDefault()
    const track = trackRef.current
    if (!track) return
    setActiveId(block.id)
    const snapshot = blocksRef.current
    const startX = event.clientX
    const pxPerSec = track.scrollWidth / Math.max(totalDuration, 0.1)
    let changed = false
    const move = moveEvent => {
      const next = Math.max(0.4, Math.round((duration + (moveEvent.clientX - startX) / pxPerSec) * 10) / 10)
      if (next === duration) return
      changed = true
      const updated = blocksRef.current.map(item => item.id === block.id ? { ...item, custom_duration: next } : item)
      blocksRef.current = updated
      setBlocks(updated)
    }
    const up = () => {
      window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up)
      if (changed) { undoRef.current = [...undoRef.current.slice(-49), snapshot]; redoRef.current = []; syncHistory() }
    }
    window.addEventListener('pointermove', move)
    window.addEventListener('pointerup', up)
  }

  function selectPanel(blockId, imagePath) {
    const panel = panelOptions.find(item => item.image_path === imagePath)
    commitBlocks(current => current.map(block => block.id === blockId ? { ...block, image_path: panel?.image_path || undefined, panel_index: panel?.index || undefined, panel_preview_url: panel?.preview_url || null } : block))
  }

  async function loadProjects() {
    setProjectsBusy('list')
    try {
      const response = await fetch(`${API}/api/projects${wsQuery}`)
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Could not load saved projects.')
      setProjects(data.projects || [])
    } catch (err) { setError(err.message || 'Could not load saved projects.') }
    finally { setProjectsBusy('') }
  }

  async function saveProject() {
    if (!blocks.length) return setError('Add or extract a script before saving the project.')
    setError(''); setSaveBusy(true)
    try {
      const response = await fetch(`${API}/api/projects/save`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: projectId || undefined, title: projectTitle.trim() || 'Untitled project', mode, editor_mode: editorMode, source: chapterUrl.trim() || fileList[0]?.name || '', blocks: toApiBlocks(), outputs: { mp4_url: videoUrl || null, mp3_url: audioUrl || null, srt_url: srtUrl || null, vtt_url: vttUrl || null, full_voice_url: fullVoiceUrl || null, cover_path: coverPath || null, cover_url: coverPreview || null }, ...wsBody() }) })
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Could not save the project.')
      setProjectId(data.project.id); setProjectTitle(data.project.title)
      toast(`Project saved: ${data.project.title}`)
      loadProjects()
    } catch (err) { setError(err.message || 'Could not save the project.') }
    finally { setSaveBusy(false) }
  }

  async function openProject(id) {
    setProjectsBusy(id); setError('')
    try {
      const response = await fetch(`${API}/api/projects/${encodeURIComponent(id)}${wsQuery}`)
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Could not open the project.')
      const project = data.project
      const next = fromProjectBlocks(project.blocks)
      setProjectId(project.id); setProjectTitle(project.title || 'Untitled project')
      setMode(project.mode === 'book' ? 'book' : 'manhwa')
      setCoverOnly(project.mode === 'book')
      setEditorMode(project.editor_mode === 'manual' ? 'manual' : 'auto')
      setDefaultVoiceEngine(dominantVoiceEngine(next))
      setBlocks(next); clearHistory(); setSingleDirty(false); setActiveId(next[0]?.id ?? 1)
      setVideoUrl(project.outputs?.mp4_url || ''); setAudioUrl(project.outputs?.mp3_url || ''); setSrtUrl(project.outputs?.srt_url || ''); setVttUrl(project.outputs?.vtt_url || '')
      setFullVoiceUrl(project.outputs?.full_voice_url || '')
      setFullVoicePath(project.full_voice_path || '')
      setCoverPath(project.outputs?.cover_path || '')
      setCoverPreview(project.outputs?.cover_url || '')
      if (project.mode === 'book' && next.length) {
        const pages = next.map((block, index) => blockPageNumber(block, index))
        const minPage = Math.min(...pages)
        const maxPage = Math.max(...pages)
        setTotalPages(maxPage); setStartPage(minPage); setEndPage(maxPage)
        setBookPage(minPage); setPageJump(String(minPage)); setBookScriptLayout('page')
      }
      setProjectsOpen(false)
      toast(`Loaded ${project.title || 'project'}`)
    } catch (err) { setError(err.message || 'Could not open the project.') }
    finally { setProjectsBusy('') }
  }

  async function deleteProject(id) {
    setProjectsBusy(id)
    try {
      const response = await fetch(`${API}/api/projects/${encodeURIComponent(id)}${wsQuery}`, { method: 'DELETE' })
      if (!response.ok) throw new Error((await response.json()).detail || 'Could not delete the project.')
      setProjects(current => current.filter(item => item.id !== id))
      if (projectId === id) setProjectId('')
      toast('Project deleted')
    } catch (err) { setError(err.message || 'Could not delete the project.') }
    finally { setProjectsBusy('') }
  }

  async function generateFullVoice() {
    if (!blocks.length) return setError('Add or extract a script before generating voices.')
    setError(''); setFullVoiceBusy(true)
    try {
      const response = await fetch(`${API}/api/generate-full-voice`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ title: projectTitle.trim() || 'Untitled project', mode, editor_mode: editorMode, default_voice_engine: normalizeVoiceEngine(defaultVoiceEngine), blocks: toApiBlocks(), ...wsBody() }) })
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Could not generate the full voice track.')
      setFullVoiceUrl(data.full_voice_url || '')
      setFullVoicePath(data.full_voice_path || '')
      setFullVoiceDuration(Number(data.total_duration || 0))
      if (data.project_id) setProjectId(data.project_id)
      const byId = new Map((data.lines || []).map(line => [String(line.id), line]))
      setBlocks(current => current.map(block => { const line = byId.get(String(block.id)); return line ? { ...block, audio_url: line.audio_url, audio_path: line.audio_path, duration: line.duration } : block }))
      toast(`Full voice track ready (${data.count} lines)`)
      loadProjects()
    } catch (err) { setError(err.message || 'Could not generate the full voice track.') }
    finally { setFullVoiceBusy(false) }
  }
  async function generatePageVoice() {
    const block = currentPageBlock
    if (!block) return setError('Extract a book page first.')
    if (!String(block.tamil_text || '').trim()) return setError('Add a Tamil translation for this page before generating voice.')
    if (fullVoiceBusy || busy) return
    setError(''); setBusy('page-voice')
    try {
      const response = await fetch(`${API}/api/generate-page-voice`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ page_number: currentPageNumber, title: projectTitle.trim() || 'Untitled project', mode, editor_mode: editorMode, default_voice_engine: normalizeVoiceEngine(defaultVoiceEngine), blocks: toApiBlocks(), ...wsBody() }) })
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Could not generate voice for this page.')
      if (data.full_voice_url) setFullVoiceUrl(data.full_voice_url)
      if (data.full_voice_path) setFullVoicePath(data.full_voice_path)
      if (data.total_duration !== undefined) setFullVoiceDuration(Number(data.total_duration || 0))
      if (data.project_id) setProjectId(data.project_id)
      const byId = new Map((data.lines || []).map(line => [String(line.id), line]))
      setBlocks(current => current.map(item => { const line = byId.get(String(item.id)); return line ? { ...item, audio_url: line.audio_url, audio_path: line.audio_path, duration: line.duration } : item }))
      toast(`Page ${currentPageNumber} voice ready${data.full_voice_url ? ' · full audio updated' : ''}`)
      loadProjects()
    } catch (err) { setError(err.message || 'Could not generate voice for this page.') }
    finally { setBusy('') }
  }
  const rs = renderStatus
  const totalSeg = Number(rs?.total_segments || 0)
  const doneSeg = Number(rs?.completed_segments || 0)
  const prepDone = Number(rs?.prepare_completed || 0)
  const prepTotal = Number(rs?.prepare_total || 0)
  const renderStage = rs?.stage || 'preparing'
  const cancelling = cancelBusy || rs?.cancel_requested
  const liveLabel = cancelling ? 'Cancelling the render…' : renderStage === 'cover' ? rs?.message || 'Rendering cover video with full voice…' : renderStage === 'segments' ? `Rendering panel ${Math.min(doneSeg + 1, Math.max(totalSeg, 1))} / ${totalSeg || '…'}…` : renderStage === 'concat' ? 'Merging video and audio…' : renderStage === 'subtitles' ? 'Writing subtitle files…' : renderStage === 'done' ? 'Finishing up…' : rs?.message || 'Preparing audio and panels…'
  const livePercent = renderStage === 'done' ? 100 : renderStage === 'cover' ? 60 : renderStage === 'segments' && totalSeg ? Math.round(4 + (doneSeg / totalSeg) * 88) : renderStage === 'concat' ? 93 : renderStage === 'subtitles' ? 98 : prepTotal ? Math.round(2 + Math.min(prepDone, prepTotal) / prepTotal * 2) : 2
  const gpu = systemStatus?.gpu
  const ram = systemStatus?.ram
  const gpuLabel = !systemStatus ? 'Checking GPU…' : gpu?.cuda_available ? `${String(gpu.name || 'GPU').replace(/^NVIDIA\s+/i, '').replace(/^GeForce\s+/i, '')} VRAM · ${Number(gpu.used_gb || 0).toFixed(1)} / ${Number(gpu.total_gb || 4).toFixed(0)} GB` : 'CPU mode (no CUDA GPU)'
  const ramLabel = !systemStatus ? 'Checking RAM…' : `RAM · ${Number(ram?.used_gb || 0).toFixed(1)} / ${Number(ram?.total_gb || 16).toFixed(0)} GB`
  const resourceWarnings = resourceStatus?.warnings || []
  const resourcesCritical = resourceWarnings.some(w => /critically|critical/i.test(w))
  const resourcesLow = resourceWarnings.some(w => /low/i.test(w))

  return (
    <div className="min-h-screen bg-[#0b0c10] text-zinc-100">
      <header className="sticky top-0 z-20 flex h-[68px] items-center justify-between border-b border-white/[.07] bg-[#0b0c10]/90 px-5 backdrop-blur-xl md:px-9">
        <div className="flex items-center gap-3">
          <div className="grid h-9 w-9 place-items-center rounded-xl bg-[#b7f34a] text-[#171b0f]"><AudioLines size={19} strokeWidth={2.5} /></div>
          <div className="leading-tight"><div className="font-[Manrope] text-[15px] font-extrabold tracking-[-.04em]">kadhai<span className="text-[#b7f34a]">.</span></div><div className="mt-1 text-[9px] font-semibold uppercase tracking-[.2em] text-zinc-500">Tamil story studio</div></div>
          <span className="ml-3 hidden h-5 w-px bg-white/10 sm:block" /><span className="hidden max-w-[160px] truncate text-xs text-zinc-500 sm:block">{projectTitle}</span>
        </div>
        <div className="flex items-center gap-2 sm:gap-3">
          <span title="System RAM usage from /api/system-status" className="hidden items-center gap-1.5 rounded-full border border-white/[.08] bg-white/[.03] px-2.5 py-1.5 text-[10px] font-medium text-zinc-400 sm:flex"><Cpu size={12} />{ramLabel}</span>
          <span title="GPU and VRAM usage from /api/system-status" className={`hidden items-center gap-1.5 rounded-full border px-2.5 py-1.5 text-[10px] font-medium sm:flex ${gpu?.cuda_available ? 'border-[#64c9db]/25 bg-[#64c9db]/[.07] text-[#8bdfeb]' : 'border-white/[.08] bg-white/[.03] text-zinc-400'}`}><Zap size={12} />{gpuLabel}</span>
          <button onClick={freeMemory} disabled={freeBusy} title="Unload cached models and free RAM and VRAM" className="hidden h-7 items-center gap-1.5 rounded-full border border-white/[.09] bg-white/[.03] px-2.5 text-[10px] font-semibold text-zinc-300 transition hover:bg-white/[.08] disabled:opacity-50 sm:flex">{freeBusy ? <LoaderCircle size={11} className="animate-spin" /> : <RotateCcw size={11} />} Free Memory</button>
          <div className="hidden items-center rounded-full border border-white/[.08] bg-[#111217] p-0.5 text-[9px] font-semibold sm:flex" role="group" aria-label="Engine mode">
            <button onClick={() => setEngineMode('online')} title="Fast online translation; the selected voice engine is kept" className={`flex items-center gap-1 rounded-full px-2 py-1 transition ${engineMode === 'online' ? 'bg-[#b7f34a] text-[#14180e]' : 'text-zinc-400 hover:text-zinc-200'}`}><Wifi size={10} /> Fast Online</button>
            <button onClick={() => setEngineMode('offline')} title="Translate with the locally cached Helsinki-NLP opus-mt-en-dra model; no online translation fallback" className={`flex items-center gap-1 rounded-full px-2 py-1 transition ${engineMode === 'offline' ? 'bg-[#b7f34a] text-[#14180e]' : 'text-zinc-400 hover:text-zinc-200'}`}><WifiOff size={10} /> Local Offline</button>
          </div>
          <button onClick={() => { setProjectsOpen(true); loadProjects() }} title="Saved Projects" className="flex h-9 items-center gap-1.5 rounded-lg border border-white/[.09] bg-white/[.03] px-2.5 text-[10px] font-semibold text-zinc-300 transition hover:bg-white/[.08]"><FolderKanban size={14} /><span className="hidden md:inline">Saved Projects</span></button>
          <button onClick={() => setDrawerOpen(true)} title="Character & Glossary" className="flex h-9 items-center gap-1.5 rounded-lg border border-white/[.09] bg-white/[.03] px-2.5 text-[10px] font-semibold text-zinc-300 transition hover:bg-white/[.08]"><Users size={14} /><span className="hidden md:inline">Cast &amp; Glossary</span></button>
          <IconButton title="Help"><CircleHelp size={16} /></IconButton>
          <button onClick={generate} disabled={busy === 'render' || !blocks.length || resourcesCritical} className="flex h-9 items-center gap-2 rounded-lg bg-[#b7f34a] px-3.5 text-xs font-bold text-[#14180e] transition hover:bg-[#c8ff62] disabled:opacity-50 sm:px-4">{busy === 'render' ? <LoaderCircle className="animate-spin" size={15} /> : <Film size={15} />}<span className="hidden sm:inline">Export video</span><span className="sm:hidden">Export</span></button>
        </div>
      </header>

      {resourcesCritical && (
        <div className="mx-auto max-w-[1440px] px-4 sm:px-8 py-2">
          <div className="rounded-lg border border-red-400/25 bg-red-400/[.08] p-3">
            <div className="flex items-start gap-2"><CircleAlert size={13} className="mt-0.5 shrink-0 text-red-300" /><div className="min-w-0"><p className="text-[10px] font-semibold text-red-300">System resources critically low</p><p className="mt-1 text-[9px] leading-4 text-red-200/80">{resourceWarnings.join(' · ')}. Heavy tasks (extract, translate, render) are paused until memory frees up. Click "Free Memory" above to unload cached models.</p></div></div>
          </div>
        </div>
      )}

      <div className="border-b border-white/[.07] bg-[#0d0e12]/95 backdrop-blur-xl">
        <div className="mx-auto flex max-w-[1440px] flex-wrap items-center gap-2 px-4 py-2 md:px-8">
          <span className="flex shrink-0 items-center gap-1.5 text-[9px] font-semibold uppercase tracking-[.15em] text-zinc-600"><FolderOpen size={12} /> Storage Folder</span>
          <span title={workspaceDir || 'Using the default output folder'} className="min-w-0 flex-1 truncate rounded-md border border-white/[.06] bg-[#0b0c10] px-2 py-1 font-mono text-[10px] text-zinc-400">{workspaceDir || 'output (default folder)'}</span>
          <button onClick={pickFolder} disabled={folderBusy} className="flex h-7 shrink-0 items-center gap-1.5 rounded-md border border-white/[.09] bg-white/[.045] px-2.5 text-[10px] font-semibold text-zinc-300 transition hover:bg-white/[.08] disabled:opacity-50">{folderBusy ? <LoaderCircle size={11} className="animate-spin" /> : <FolderOpen size={11} />} Browse Folder</button>
          <label className="flex shrink-0 cursor-pointer items-center gap-1.5 text-[10px] font-medium text-zinc-400"><input type="checkbox" checked={forceRefetch} onChange={e => setForceRefetch(e.target.checked)} className="h-3 w-3 accent-[#b7f34a]" /> Force Re-Fetch</label>
          {cachedHit && <span className="flex shrink-0 items-center gap-1.5 rounded-full border border-[#b7f34a]/25 bg-[#b7f34a]/[.08] px-2.5 py-1 text-[10px] font-semibold text-[#b7f34a]"><Check size={11} /> Loaded from Local Cache (Instant)</span>}
        </div>
      </div>

      <main className="mx-auto max-w-[1440px] px-4 pb-10 pt-7 md:px-8 md:pt-9">
        <section className="mb-7 flex flex-col justify-between gap-5 lg:flex-row lg:items-end">
          <div><div className="mb-3 flex items-center gap-2 text-[10px] font-semibold uppercase tracking-[.22em] text-[#b7f34a]"><Sparkles size={13} /> Your story, in Tamil</div><h1 className="font-[Manrope] text-[27px] font-bold tracking-[-.055em] text-white sm:text-[34px]">Make it <span className="text-zinc-500">sound like a story.</span></h1><p className="mt-2 max-w-lg text-sm leading-6 text-zinc-500">Turn your favorite panels and pages into a Tamil voiceover, one line at a time.</p></div>
          <div className="flex w-fit items-center rounded-xl border border-white/[.08] bg-[#111217] p-1">
            <button onClick={() => changeMode('manhwa')} className={`flex items-center gap-2 rounded-lg px-3.5 py-2.5 text-xs font-semibold transition ${mode === 'manhwa' ? 'bg-[#202128] text-white shadow-sm' : 'text-zinc-500 hover:text-zinc-300'}`}><FileImage size={15} /> Manhwa dubbing</button>
            <button onClick={() => changeMode('book')} className={`flex items-center gap-2 rounded-lg px-3.5 py-2.5 text-xs font-semibold transition ${mode === 'book' ? 'bg-[#202128] text-white shadow-sm' : 'text-zinc-500 hover:text-zinc-300'}`}><BookOpen size={15} /> Book to video</button>
          </div>
        </section>

        <section className="mb-5 grid gap-4 xl:grid-cols-[1.04fr_1.96fr]">
          <div className="rounded-2xl border border-white/[.075] bg-[#111217] p-5 sm:p-6">
            <div className="mb-5 flex items-center justify-between"><div className="flex items-center gap-2.5"><div className="grid h-8 w-8 place-items-center rounded-lg bg-[#b7f34a]/[.09] text-[#b7f34a]">{mode === 'manhwa' ? <ImagePlus size={16} /> : <BookOpen size={16} />}</div><div><h2 className="text-sm font-semibold text-zinc-100">{mode === 'manhwa' ? 'Add your manhwa' : 'Add your book'}</h2><p className="mt-0.5 text-[11px] text-zinc-500">{mode === 'manhwa' ? 'Upload panels or import a chapter' : 'Choose a story to bring to life'}</p></div></div><MoreHorizontal size={18} className="text-zinc-600" /></div>
            {mode === 'manhwa' ? <>
              <button onClick={() => imageInput.current?.click()} onDragOver={e => e.preventDefault()} onDrop={e => { e.preventDefault(); setFileList(Array.from(e.dataTransfer.files)) }} className="group flex min-h-[144px] w-full flex-col items-center justify-center rounded-xl border border-dashed border-white/[.13] bg-[#0d0e12] px-4 text-center transition hover:border-[#b7f34a]/40 hover:bg-[#b7f34a]/[.025]">
                <span className="mb-3 grid h-10 w-10 place-items-center rounded-xl border border-white/[.08] bg-white/[.035] text-zinc-400 transition group-hover:text-[#b7f34a]"><Upload size={17} /></span><span className="text-xs font-semibold text-zinc-300">Drop your panels here <span className="font-normal text-zinc-600">or browse</span></span><span className="mt-1.5 text-[10px] text-zinc-600">PNG, JPG, WEBP, ZIP · Multiple files supported</span>
              </button>
              <input ref={imageInput} type="file" accept="image/*,.zip" multiple className="hidden" onChange={e => setFileList(Array.from(e.target.files || []))} />
              <div className="my-4 flex items-center gap-3 text-[9px] font-medium uppercase tracking-[.18em] text-zinc-600"><span className="h-px flex-1 bg-white/[.07]" />or import from URL<span className="h-px flex-1 bg-white/[.07]" /></div>
              <div className="flex gap-2"><div className="flex h-10 min-w-0 flex-1 items-center gap-2 rounded-lg border border-white/[.08] bg-[#0d0e12] px-3 text-zinc-600"><span className="text-xs">↗</span><input value={chapterUrl} onChange={e => setChapterUrl(e.target.value)} placeholder="Paste a direct chapter/episode URL..." className="w-full bg-transparent text-xs text-zinc-200 outline-none placeholder:text-zinc-600" /></div><button onClick={extract} disabled={!!busy || resourcesCritical} className="h-10 rounded-lg border border-white/[.09] bg-white/[.045] px-3 text-xs font-semibold text-zinc-300 transition hover:bg-white/[.08] disabled:opacity-50">Import</button></div>
              <p className="mt-2 text-[10px] leading-relaxed text-zinc-600">Paste a direct chapter/episode URL from Webtoons, Tapas, Toonsutra, Manta, ManhuaTop, or any reader site from EverythingMoe (avoid directory homepages).</p>
              <div className="mt-3 flex items-center justify-between rounded-lg border border-white/[.06] bg-[#0d0e12] px-3 py-2"><span className="flex items-center gap-2 text-[10px] text-zinc-400"><FileText size={12} className="text-zinc-500" /> OCR language</span><div className="relative"><select aria-label="OCR source language" value={ocrLanguage} onChange={e => setOcrLanguage(e.target.value)} className="h-7 appearance-none rounded-md border border-white/[.07] bg-[#0b0c10] pl-2 pr-6 text-[10px] text-zinc-300 outline-none focus:border-white/15"><option value="en">English</option><option value="ko">Korean + English</option></select><ChevronDown size={11} className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 text-zinc-600" /></div></div>
            </> : <>
              <button onClick={() => bookInput.current?.click()} onDragOver={e => e.preventDefault()} onDrop={e => { e.preventDefault(); handleBookFiles(e.dataTransfer.files) }} className="group flex min-h-[144px] w-full flex-col items-center justify-center rounded-xl border border-dashed border-white/[.13] bg-[#0d0e12] px-4 text-center transition hover:border-[#b7f34a]/40 hover:bg-[#b7f34a]/[.025]"><span className="mb-3 grid h-10 w-10 place-items-center rounded-xl border border-white/[.08] bg-white/[.035] text-zinc-400 group-hover:text-[#b7f34a]"><FileText size={17} /></span><span className="text-xs font-semibold text-zinc-300">Drop your book here <span className="font-normal text-zinc-600">or browse</span></span><span className="mt-1.5 text-[10px] text-zinc-600">PDF, EPUB, DOCX, TXT · Up to 100 MB</span></button>
              <input ref={bookInput} type="file" accept=".pdf,.epub,.docx,.txt" className="hidden" onChange={e => handleBookFiles(e.target.files || [])} />
              <div className="mt-3 flex items-start justify-between gap-3 rounded-lg border border-[#b7f34a]/20 bg-[#b7f34a]/[.04] px-3 py-2.5">
                <div className="min-w-0">
                  <div className="text-[10px] font-semibold text-zinc-200">Cover page only (audiobook mode)</div>
                  <div className="mt-0.5 text-[9px] leading-4 text-zinc-500">Keep the front cover on screen while the continuous Tamil narration plays.</div>
                </div>
                <button role="switch" aria-checked={coverOnly} aria-label="Cover page only (audiobook mode)" onClick={() => setCoverOnly(value => !value)} className={`relative h-5 w-9 shrink-0 rounded-full border transition ${coverOnly ? 'border-[#b7f34a]/40 bg-[#b7f34a]/30' : 'border-white/[.1] bg-white/[.06]'}`}>
                  <span className={`absolute top-1/2 h-3.5 w-3.5 -translate-y-1/2 rounded-full transition-all ${coverOnly ? 'left-[18px] bg-[#b7f34a]' : 'left-[2px] bg-zinc-500'}`} />
                </button>
              </div>
              <div className="mt-3 flex items-center gap-3 rounded-lg border border-white/[.06] bg-[#0d0e12] p-2.5">
                {coverPreview ? <img src={coverPreview} alt="Selected book cover" className="h-14 w-10 shrink-0 rounded object-cover ring-1 ring-white/10" /> : <div className="grid h-8 w-8 shrink-0 place-items-center rounded-md bg-[#b7f34a]/[.08] text-[#b7f34a]">{coverBusy ? <LoaderCircle size={15} className="animate-spin" /> : <ImagePlus size={15} />}</div>}
                <div className="min-w-0 flex-1">
                  <div className="text-[10px] font-medium text-zinc-300">{coverOnly ? 'Front cover image' : 'Add a cover image'} <span className="text-zinc-600">· {coverOnly ? 'page 1 by default' : 'optional'}</span></div>
                  <div className="mt-0.5 truncate text-[9px] text-zinc-600">{coverBusy ? 'Preparing cover…' : cover?.name || (coverPreview ? 'Cover ready to preview' : 'JPG or PNG for your video background')}</div>
                </div>
                {coverPreview && <button onClick={() => uploadCover(null)} title="Remove cover image" className="text-zinc-500 transition hover:text-white"><X size={13} /></button>}
                <button onClick={() => coverInput.current?.click()} disabled={coverBusy} className="text-[10px] font-semibold text-zinc-400 hover:text-white disabled:opacity-40">Browse</button>
                <input ref={coverInput} type="file" accept="image/*" className="hidden" onChange={e => uploadCover(e.target.files?.[0] || null)} />
              </div>
              {coverOnly && fileList[0] && /\.pdf$/i.test(fileList[0].name || '') && (
                <div className="mt-2 flex flex-wrap items-center gap-2 rounded-lg border border-white/[.06] bg-[#0d0e12] px-2.5 py-2">
                  <span className="text-[10px] text-zinc-400">Cover page</span>
                  <input aria-label="Cover page number" type="number" min="1" value={coverPage} onChange={e => setCoverPage(e.target.value)} className="h-7 w-16 rounded-md border border-white/[.07] bg-[#0b0c10] px-2 text-[10px] text-zinc-200 outline-none focus:border-white/15" />
                  <button onClick={pickBookCoverPage} disabled={coverBusy} className="h-7 rounded-md border border-white/[.09] bg-white/[.04] px-2 text-[10px] font-semibold text-zinc-300 transition hover:bg-white/[.08] disabled:opacity-40">{coverBusy ? 'Loading…' : 'Use this page'}</button>
                  <span className="ml-auto text-[9px] text-zinc-600">Default: page 1</span>
                </div>
              )}
              <div className="mt-2 flex flex-wrap items-center gap-2 rounded-lg border border-white/[.06] bg-[#0d0e12] px-2.5 py-2">
                <span className="text-[10px] text-zinc-400">Start page</span>
                <input aria-label="Start page" type="number" min="1" value={startPage} onChange={e => setStartPage(e.target.value)} placeholder="1" className="h-7 w-16 rounded-md border border-white/[.07] bg-[#0b0c10] px-2 text-[10px] text-zinc-200 outline-none placeholder:text-zinc-700 focus:border-white/15" />
                <span className="text-[10px] text-zinc-500">to</span>
                <span className="text-[10px] text-zinc-400">End page</span>
                <input aria-label="End page" type="number" min="1" value={endPage} onChange={e => setEndPage(e.target.value)} placeholder={totalPages ? String(totalPages) : 'last'} className="h-7 w-16 rounded-md border border-white/[.07] bg-[#0b0c10] px-2 text-[10px] text-zinc-200 outline-none placeholder:text-zinc-700 focus:border-white/15" />
                <span className="ml-auto text-[9px] text-zinc-600">{totalPages > 0 ? `Total pages: ${totalPages}` : 'Total pages: choose a book'}</span>
                <span className="w-full text-[9px] text-zinc-600">One PDF page = one script block. Leave blank to extract the full book.</span>
              </div>
            </>}
            {fileList.length > 0 && <div className="mt-3 flex items-center justify-between rounded-lg border border-[#b7f34a]/15 bg-[#b7f34a]/[.04] px-3 py-2"><span className="flex min-w-0 items-center gap-2 text-[10px] text-zinc-300"><Check size={13} className="shrink-0 text-[#b7f34a]" /><span className="truncate">{fileList.length === 1 ? fileList[0].name : `${fileList.length} files selected`}</span></span><button onClick={clearFileList} className="ml-2 text-zinc-500 hover:text-white"><X size={13} /></button></div>}
            {error && <p className="mt-3 rounded-lg border border-red-400/15 bg-red-400/[.05] px-3 py-2 text-[10px] leading-4 text-red-300">{error}</p>}
            <div className="mt-4 flex gap-2"><button onClick={extract} disabled={!!busy || resourcesCritical} className="flex h-10 flex-1 items-center justify-center gap-2 rounded-lg bg-[#b7f34a] text-xs font-bold text-[#14180e] transition hover:bg-[#c8ff62] disabled:cursor-wait disabled:opacity-65">{busy === 'extract' ? <><LoaderCircle size={15} className="animate-spin" />Reading your story...</> : <><WandSparkles size={15} />Extract script</>}</button>{busy === 'extract' && mode === 'manhwa' && <button onClick={cancelOcr} className="flex h-10 items-center justify-center gap-1.5 rounded-lg border border-red-300/25 bg-red-300/[.08] px-3 text-xs font-semibold text-red-200 transition hover:bg-red-300/[.15]"><X size={13} />Cancel OCR</button>}</div>
            <p className="mt-3 text-center text-[9px] text-zinc-600">Your files stay on this device. Processing runs locally.</p>
          </div>

          <div className="overflow-hidden rounded-2xl border border-white/[.075] bg-[#111217]">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-white/[.06] px-5 py-4 sm:px-6"><div className="flex items-center gap-2.5"><div className="grid h-8 w-8 place-items-center rounded-lg bg-[#9f8bff]/[.10] text-[#b3a5ff]"><SlidersHorizontal size={16} /></div><div><h2 className="text-sm font-semibold">Script & voice</h2><p className="mt-0.5 text-[11px] text-zinc-500">Edit each line and make every voice yours</p></div><div className="flex items-center rounded-full border border-white/[.08] bg-[#0d0e12] p-0.5 text-[9px] font-semibold" role="group" aria-label="Editor mode"><button onClick={() => setEditorMode('auto')} title="Streamlined script rows" className={`rounded-full px-2.5 py-1 transition ${editorMode === 'auto' ? 'bg-[#b7f34a] text-[#14180e]' : 'text-zinc-400 hover:text-zinc-200'}`}>Auto</button><button onClick={() => setEditorMode('manual')} title="Show panel, camera, duration and order controls" className={`rounded-full px-2.5 py-1 transition ${editorMode === 'manual' ? 'bg-[#b7f34a] text-[#14180e]' : 'text-zinc-400 hover:text-zinc-200'}`}>Manual</button></div><div className="flex items-center rounded-full border border-white/[.08] bg-[#0d0e12] p-0.5 text-[9px] font-semibold" role="group" aria-label="Script view"><button onClick={() => setScriptView('rows')} title="Show the line-by-line card editor" className={`rounded-full px-2.5 py-1 transition ${scriptView === 'rows' ? 'bg-[#b7f34a] text-[#14180e]' : 'text-zinc-400 hover:text-zinc-200'}`}>Cards / Rows</button><button onClick={() => setScriptView('single')} title="Edit the whole chapter on one page" className={`rounded-full px-2.5 py-1 transition ${scriptView === 'single' ? 'bg-[#b7f34a] text-[#14180e]' : 'text-zinc-400 hover:text-zinc-200'}`}>Single-Page Script</button></div><div className="flex items-center gap-1 rounded-full border border-[#b7f34a]/25 bg-[#b7f34a]/[.06] p-0.5 text-[9px] font-semibold" role="group" aria-label="Default voice engine"><span className="flex items-center gap-1 pl-1.5 pr-1 text-[#b7f34a]"><Volume2 size={10} /> Default engine</span>{DEFAULT_VOICE_ENGINES.map(nextEngine => <button key={nextEngine.key} onClick={() => applyDefaultEngine(nextEngine.key)} aria-pressed={normalizeVoiceEngine(defaultVoiceEngine) === nextEngine.key} title={`Use ${nextEngine.label} for every line`} className={`rounded-full px-2.5 py-1 transition ${normalizeVoiceEngine(defaultVoiceEngine) === nextEngine.key ? 'bg-[#b7f34a] text-[#14180e]' : 'text-zinc-400 hover:text-zinc-200'}`}>{nextEngine.label}</button>)}<button onClick={() => applyDefaultEngine(normalizeVoiceEngine(defaultVoiceEngine))} title="Apply the selected engine to all lines" className="rounded-full border border-white/[.08] px-2 py-0.5 text-[9px] text-zinc-300 transition hover:bg-white/[.08]">Apply to all</button></div></div><div className="flex items-center gap-2"><span className="hidden text-[10px] text-zinc-600 sm:inline">{blocks.length} lines · {totalWords} words</span><button onClick={() => translateBlocks(50)} disabled={!!busy || !blocks.length} title="Translate only the first 50 lines. Fast for testing a scene in a long chapter." className="flex h-8 items-center gap-1.5 rounded-lg border border-white/[.09] bg-white/[.03] px-2.5 text-[10px] font-semibold text-zinc-300 hover:bg-white/[.08] disabled:opacity-45">{busy === 'translate-top' ? <LoaderCircle size={12} className="animate-spin" /> : <Zap size={12} />} Translate Top 50</button><button onClick={() => translateBlocks(0)} disabled={!!busy || !blocks.length} className="flex h-8 items-center gap-1.5 rounded-lg border border-[#b7f34a]/20 bg-[#b7f34a]/[.06] px-2.5 text-[10px] font-semibold text-[#b7f34a] hover:bg-[#b7f34a]/[.12] disabled:opacity-45">{busy === 'translate' ? <LoaderCircle size={12} className="animate-spin" /> : <Sparkles size={12} />} Translate all</button><IconButton title="Add a line" onClick={() => { const id = Math.max(0, ...blocks.map(b => Number(b.id) || 0)) + 1; setBlocks([...blocks, { id, original_text: '', tamil_text: '', speaker: 'Narrator', emotion: 'Neutral', pitch: 0, speed: 0 }]); setActiveId(id) }}><Plus size={15} /></IconButton></div></div>
            <div className="border-b border-white/[.06] bg-[#0f1014] px-4 py-3 sm:px-5">
              <div className="flex flex-wrap items-center gap-2">
                <button onClick={generateFullVoice} disabled={!!busy || fullVoiceBusy || !blocks.length} title="Generate the Tamil voiceover for every line and join it into one MP3" className="flex h-8 items-center gap-1.5 rounded-lg border border-[#b7f34a]/25 bg-[#b7f34a]/[.07] px-3 text-[10px] font-semibold text-[#b7f34a] transition hover:bg-[#b7f34a]/[.14] disabled:opacity-45">{fullVoiceBusy ? <LoaderCircle size={12} className="animate-spin" /> : <ListMusic size={12} />} {fullVoiceBusy ? 'Generating all voices…' : continuousBook ? 'Generate All Voices (Full Book)' : 'Generate All Voices'}</button>
                {fullVoiceUrl && <button onClick={() => { const audio = fullAudioRef.current; if (!audio) return; if (audio.paused) audio.play().catch(() => {}); else audio.pause() }} title="Play or pause the full Tamil voice track" className="flex h-8 items-center gap-1.5 rounded-lg border border-[#b7f34a]/25 bg-[#b7f34a]/[.07] px-2.5 text-[10px] font-semibold text-[#b7f34a] transition hover:bg-[#b7f34a]/[.14]"><Play size={12} /> Play Full Audio</button>}
                {continuousBook && <button onClick={generate} disabled={!!busy || !blocks.length || resourcesCritical} title="Export the cover-page audiobook video with the full voice track" className="flex h-8 items-center gap-1.5 rounded-lg border border-white/[.12] bg-white/[.045] px-2.5 text-[10px] font-semibold text-zinc-300 transition hover:bg-white/[.09] disabled:opacity-45">{busy === 'render' ? <LoaderCircle size={12} className="animate-spin" /> : <Film size={12} />} Export Cover Video</button>}
                {fullVoiceUrl && <a href={downloadHref(fullVoiceUrl)} download="kadhai-full-voice.mp3" className="flex h-8 items-center gap-1.5 rounded-lg border border-white/[.12] bg-white/[.045] px-2.5 text-[10px] font-semibold text-zinc-300 transition hover:bg-white/[.09]"><Download size={12} /> Download Full Voice (.MP3)</a>}
                {fullVoiceUrl && fullVoiceDuration > 0 && <span className="text-[9px] text-zinc-600">{Math.floor(fullVoiceDuration / 60)}:{String(Math.round(fullVoiceDuration % 60)).padStart(2, '0')} total</span>}
              </div>
              {fullVoiceUrl && <audio ref={fullAudioRef} key={fullVoiceUrl} controls src={fullVoiceUrl} className="mt-2 h-9 w-full" />}
            </div>
            <div className="flex flex-wrap items-center gap-2 border-b border-white/[.06] bg-[#0f1014] px-4 py-2.5 sm:px-5">
              <span className="mr-1 text-[9px] font-semibold uppercase tracking-[.16em] text-zinc-600">Bulk assign voice</span>
              <button onClick={() => bulkVoice('narrator')} disabled={!blocks.length || !!busy} className="flex h-7 items-center gap-1.5 rounded-md border border-white/[.09] bg-white/[.03] px-2.5 text-[10px] font-semibold text-zinc-300 transition hover:border-white/20 hover:text-white disabled:opacity-40"><Mic2 size={11} /> Set all Narrator</button>
              <button onClick={() => bulkVoice('female')} disabled={!blocks.length || !!busy} className="flex h-7 items-center gap-1.5 rounded-md border border-white/[.09] bg-white/[.03] px-2.5 text-[10px] font-semibold text-zinc-300 transition hover:border-white/20 hover:text-white disabled:opacity-40"><Sparkles size={11} /> Auto-tag quotes as Female</button>
              <button onClick={() => bulkVoice('reset')} disabled={!blocks.length || !!busy} className="flex h-7 items-center gap-1.5 rounded-md border border-white/[.09] bg-white/[.03] px-2.5 text-[10px] font-semibold text-zinc-400 transition hover:border-white/20 hover:text-white disabled:opacity-40"><X size={11} /> Reset</button>
            </div>
            {scriptView === 'single' && (
              <div className="p-4 sm:p-5">
                {mode === 'book' && (
                  <div className="mb-3 flex flex-wrap items-center gap-2">
                    <span className="text-[9px] font-semibold uppercase tracking-[.16em] text-zinc-600">Book script view</span>
                    <div className="flex items-center rounded-full border border-white/[.08] bg-[#0d0e12] p-0.5 text-[9px] font-semibold" role="group" aria-label="Book script layout">
                      <button onClick={() => setBookScriptLayout('page')} className={`rounded-full px-2.5 py-1 transition ${bookPageView ? 'bg-[#b7f34a] text-[#14180e]' : 'text-zinc-400 hover:text-zinc-200'}`}>Page by Page</button>
                      <button onClick={() => setBookScriptLayout('continuous')} className={`rounded-full px-2.5 py-1 transition ${!bookPageView ? 'bg-[#b7f34a] text-[#14180e]' : 'text-zinc-400 hover:text-zinc-200'}`}>Continuous Book</button>
                    </div>
                    {bookPageView && totalPages > 0 && <span className="text-[9px] text-zinc-600">Loaded pages: {bookPageEntries.length} of {totalPages}</span>}
                  </div>
                )}
                {bookPageView ? (
                  <>
                    <div className="mb-3 flex flex-wrap items-center gap-2 rounded-xl border border-[#b7f34a]/15 bg-[#b7f34a]/[.035] px-3 py-2">
                      <span className="rounded-full border border-[#b7f34a]/30 bg-[#b7f34a]/[.10] px-2.5 py-1 font-mono text-[10px] font-semibold text-[#b7f34a]">Page {currentPageNumber || '—'} / {totalPages || bookPageEntries.length || '—'}</span>
                      <button onClick={() => goToBookPage(bookPageEntries[currentBookPageIndex - 1]?.pageNumber)} disabled={!hasPrevBookPage} className="flex h-7 items-center gap-1 rounded-md border border-white/[.09] bg-white/[.03] px-2 text-[10px] font-semibold text-zinc-300 transition hover:bg-white/[.08] disabled:opacity-35"><ChevronLeft size={12} /> Prev Page</button>
                      <button onClick={() => goToBookPage(bookPageEntries[currentBookPageIndex + 1]?.pageNumber)} disabled={!hasNextBookPage} className="flex h-7 items-center gap-1 rounded-md border border-white/[.09] bg-white/[.03] px-2 text-[10px] font-semibold text-zinc-300 transition hover:bg-white/[.08] disabled:opacity-35">Next Page <ChevronRight size={12} /></button>
                      <span className="ml-auto flex items-center gap-1.5">
                        <input aria-label="Jump to page" type="number" min="1" value={pageJump} onChange={e => setPageJump(e.target.value)} onKeyDown={e => { if (e.key === 'Enter') jumpToBookPage() }} placeholder="Page #" className="h-7 w-20 rounded-md border border-white/[.07] bg-[#0b0c10] px-2 text-[10px] text-zinc-200 outline-none placeholder:text-zinc-700 focus:border-white/15" />
                        <button onClick={jumpToBookPage} className="h-7 rounded-md border border-white/[.09] bg-white/[.04] px-2 text-[10px] font-semibold text-zinc-300 transition hover:bg-white/[.08]">Go</button>
                      </span>
                    </div>
                    <div className="mb-3 flex flex-wrap items-center gap-1.5">
                      <button onClick={translateBookPage} disabled={!!busy || !currentPageBlock} title="Translate only this page into Tamil" className="flex h-8 items-center gap-1.5 rounded-lg border border-[#b7f34a]/25 bg-[#b7f34a]/[.07] px-2.5 text-[10px] font-semibold text-[#b7f34a] transition hover:bg-[#b7f34a]/[.14] disabled:opacity-45">{busy === 'translate-page' ? <LoaderCircle size={12} className="animate-spin" /> : <Sparkles size={12} />} {busy === 'translate-page' ? 'Translating page…' : 'Translate This Page'}</button>
                      <button onClick={() => translateBlocks(0)} disabled={!!busy || !blocks.length} title="Translate every loaded page into Tamil" className="flex h-8 items-center gap-1.5 rounded-lg border border-white/[.09] bg-white/[.03] px-2.5 text-[10px] font-semibold text-zinc-300 transition hover:bg-white/[.08] disabled:opacity-45">{busy === 'translate' ? <LoaderCircle size={12} className="animate-spin" /> : <WandSparkles size={12} />} {busy === 'translate' ? 'Translating all…' : 'Translate All Pages'}</button>
                      <button onClick={generatePageVoice} disabled={!!busy || fullVoiceBusy || !currentPageBlock || !String(currentPageBlock.tamil_text || '').trim()} title="Generate Tamil voice only for this page and refresh the full audio" className="flex h-8 items-center gap-1.5 rounded-lg border border-[#9f8bff]/30 bg-[#9f8bff]/[.10] px-2.5 text-[10px] font-semibold text-[#c4b5fd] transition hover:bg-[#9f8bff]/[.18] disabled:opacity-45">{busy === 'page-voice' ? <LoaderCircle size={12} className="animate-spin" /> : <Mic2 size={12} />} {busy === 'page-voice' ? 'Generating page voice…' : 'Generate Voice for Page'}</button>
                      <button onClick={generateFullVoice} disabled={!!busy || fullVoiceBusy || !blocks.length} title="Generate Tamil voices for every loaded page and merge them in page order" className="flex h-8 items-center gap-1.5 rounded-lg border border-[#b7f34a]/25 bg-[#b7f34a]/[.07] px-2.5 text-[10px] font-semibold text-[#b7f34a] transition hover:bg-[#b7f34a]/[.14] disabled:opacity-45">{fullVoiceBusy ? <LoaderCircle size={12} className="animate-spin" /> : <ListMusic size={12} />} {fullVoiceBusy ? 'Generating all voices…' : 'Generate All Voices (Full Book)'}</button>
                      <button onClick={() => copyScriptText(currentPageBlock?.tamil_text || '', `Page ${currentPageNumber} Tamil`)} disabled={!String(currentPageBlock?.tamil_text || '').trim()} title="Copy this page's Tamil script" className="ml-auto flex h-8 items-center gap-1.5 rounded-lg border border-white/[.09] bg-white/[.03] px-2.5 text-[10px] font-semibold text-zinc-300 transition hover:bg-white/[.08] disabled:opacity-45"><Copy size={12} /> Copy Tamil</button>
                    </div>
                    {currentPageBlock ? (
                      <div className="grid gap-3 lg:grid-cols-2">
                        <section className="flex min-w-0 flex-col overflow-hidden rounded-xl border border-white/[.07] bg-[#0b0c10]">
                          <div className="flex items-center justify-between border-b border-white/[.06] px-3 py-2">
                            <span className="flex items-center gap-1.5 text-[10px] font-semibold text-zinc-300"><FileText size={12} className="text-zinc-500" /> English Script (Full Page {currentPageNumber})</span>
                            <span className="font-mono text-[9px] text-zinc-600">{oneLineText(currentPageBlock.original_text).split(/\s+/).filter(Boolean).length} words</span>
                          </div>
                          <textarea readOnly aria-label={`English Script (Full Page ${currentPageNumber})`} spellCheck={false} value={currentPageBlock.original_text || ''} className="studio-scroll h-[60vh] min-h-[380px] w-full resize-y bg-transparent p-3 text-[12px] leading-6 text-zinc-300 outline-none" />
                        </section>
                        <section className="flex min-w-0 flex-col overflow-hidden rounded-xl border border-white/[.07] bg-[#0b0c10]">
                          <div className="flex items-center justify-between border-b border-white/[.06] px-3 py-2">
                            <span className="flex items-center gap-1.5 text-[10px] font-semibold text-zinc-300"><Sparkles size={12} className="text-[#b7f34a]" /> Tamil Script (Full Page {currentPageNumber})</span>
                            <span className="font-mono text-[9px] text-zinc-600">{currentPageBlock.audio_path ? 'Voice ready' : 'Editable'}</span>
                          </div>
                          <textarea lang="ta" aria-label={`Tamil Script (Full Page ${currentPageNumber})`} spellCheck={false} value={currentPageBlock.tamil_text || ''} onChange={event => setBlock(currentPageBlock.id, 'tamil_text', event.target.value)} placeholder="இந்தப் பக்கத்தின் முழு தமிழ் உரை…" className="studio-scroll h-[60vh] min-h-[380px] w-full resize-y bg-transparent p-3 text-[12px] leading-6 text-zinc-100 outline-none placeholder:text-zinc-700" />
                        </section>
                      </div>
                    ) : (
                      <div className="grid min-h-44 place-items-center rounded-xl border border-dashed border-white/[.08] text-center"><div><FileText size={22} className="mx-auto mb-2 text-zinc-700" /><p className="text-xs text-zinc-400">Extract a book page range to start</p><p className="mt-1 text-[10px] text-zinc-600">Each PDF page becomes one complete script block</p></div></div>
                    )}
                  </>
                ) : (
                  <>
                    <div className="mb-3 flex flex-wrap items-center gap-1.5">
                      <button onClick={translateSingleAll} disabled={!!busy || !blocks.length} title="Translate every line to Tamil and refresh this editor" className="flex h-8 items-center gap-1.5 rounded-lg border border-[#b7f34a]/25 bg-[#b7f34a]/[.07] px-2.5 text-[10px] font-semibold text-[#b7f34a] transition hover:bg-[#b7f34a]/[.14] disabled:opacity-45">{busy === 'translate' ? <LoaderCircle size={12} className="animate-spin" /> : <Sparkles size={12} />} {busy === 'translate' ? 'Translating…' : 'Translate All to Tamil'}</button>
                      <button onClick={() => copyScriptText(sourceScriptText, 'Source script')} disabled={!blocks.length} title="Copy the source script text" className="flex h-8 items-center gap-1.5 rounded-lg border border-white/[.09] bg-white/[.03] px-2.5 text-[10px] font-semibold text-zinc-300 transition hover:bg-white/[.08] disabled:opacity-45"><Copy size={12} /> Copy Source</button>
                      <button onClick={() => copyScriptText(singleTamil, 'Tamil script')} disabled={!singleTamil.trim()} title="Copy the Tamil script text" className="flex h-8 items-center gap-1.5 rounded-lg border border-white/[.09] bg-white/[.03] px-2.5 text-[10px] font-semibold text-zinc-300 transition hover:bg-white/[.08] disabled:opacity-45"><Copy size={12} /> Copy Tamil</button>
                      <button onClick={applySingleTamil} disabled={!blocks.length || !singleTamil.trim()} title={continuousBook ? 'Write the continuous Tamil script back into every book line' : 'Write each [Lxxxx | Pxxx] line back into its panel line without changing voice, emotion, image or audio'} className="flex h-8 items-center gap-1.5 rounded-lg border border-[#9f8bff]/30 bg-[#9f8bff]/[.10] px-2.5 text-[10px] font-semibold text-[#c4b5fd] transition hover:bg-[#9f8bff]/[.18] disabled:opacity-45"><Check size={12} /> {continuousBook ? 'Apply Tamil to Book' : 'Apply Tamil to Panels'}</button>
                      <button onClick={() => setShowSilentLines(value => !value)} aria-pressed={showSilentLines} title="Include panels with no text in the source script" className={`ml-auto flex h-8 items-center gap-1.5 rounded-lg border px-2.5 text-[10px] font-semibold transition ${showSilentLines ? 'border-[#b7f34a]/30 bg-[#b7f34a]/[.08] text-[#b7f34a]' : 'border-white/[.09] bg-white/[.03] text-zinc-400 hover:text-zinc-200'}`}>{showSilentLines ? 'Hide' : 'Show'} silent panels ({silentLineCount})</button>
                    </div>
                    {singleDirty && <p className="mb-2 rounded-lg border border-amber-400/20 bg-amber-400/[.06] px-3 py-1.5 text-[10px] text-amber-300">You have Tamil edits here. Click “{continuousBook ? 'Apply Tamil to Book' : 'Apply Tamil to Panels'}” to save them into the script lines.</p>}
                    {continuousBook && <p className="mb-2 rounded-lg border border-[#b7f34a]/20 bg-[#b7f34a]/[.05] px-3 py-1.5 text-[10px] text-[#b7f34a]">Full-book mode: translate the whole book here as one continuous Tamil script, then generate one continuous voice track with natural pauses.</p>}
                    <div className="grid gap-3 lg:grid-cols-2">
                      <section className="flex min-w-0 flex-col overflow-hidden rounded-xl border border-white/[.07] bg-[#0b0c10]">
                        <div className="flex items-center justify-between border-b border-white/[.06] px-3 py-2">
                          <span className="flex items-center gap-1.5 text-[10px] font-semibold text-zinc-300"><FileText size={12} className="text-zinc-500" /> {continuousBook ? 'Full Book Source (English)' : 'Source Script (English)'}</span>
                          <span className="font-mono text-[9px] text-zinc-600">{visibleLineCount} lines</span>
                        </div>
                        <textarea readOnly aria-label={continuousBook ? 'Full Book Source (English)' : 'Source Script (English)'} spellCheck={false} value={sourceScriptText} className="studio-scroll h-[60vh] min-h-[380px] w-full resize-y bg-transparent p-3 font-mono text-[11px] leading-5 text-zinc-400 outline-none" />
                      </section>
                      <section className="flex min-w-0 flex-col overflow-hidden rounded-xl border border-white/[.07] bg-[#0b0c10]">
                        <div className="flex items-center justify-between border-b border-white/[.06] px-3 py-2">
                          <span className="flex items-center gap-1.5 text-[10px] font-semibold text-zinc-300"><Sparkles size={12} className="text-[#b7f34a]" /> {continuousBook ? 'Full Book Tamil Script (Continuous)' : 'Translated Script (Tamil)'}</span>
                          <span className="font-mono text-[9px] text-zinc-600">Editable</span>
                        </div>
                        <textarea lang="ta" aria-label={continuousBook ? 'Full Book Tamil Script (Continuous)' : 'Translated Script (Tamil)'} spellCheck={false} value={singleTamil} onChange={event => { setSingleTamil(event.target.value); setSingleDirty(true) }} placeholder={continuousBook ? 'முழு புத்தகத்தின் தொடர் தமிழ் உரை…' : '[L0001 | P001] தமிழ் வரி…'} className="studio-scroll h-[60vh] min-h-[380px] w-full resize-y bg-transparent p-3 text-[12px] leading-6 text-zinc-100 outline-none placeholder:text-zinc-700" />
                      </section>
                    </div>
                  </>
                )}
              </div>
            )}
            {scriptView === 'rows' && editorMode === 'manual' && blocks.length > 0 && <StoryTimeline blocks={blocks} activeId={activeId} onSelect={selectTimelineBlock} onResizeStart={startDurationDrag} totalDuration={blocks.reduce((sum, block) => sum + effectiveDuration(block), 0)} stageProps={{ playing, busy, onPlay: preview, onTrim: stepDuration, onSplit: splitSelected, onDeleteSilent: deleteSilentBeat, onUndo: undo, onRedo: redo, canUndo: undoRef.current.length > 0, canRedo: redoRef.current.length > 0, subtitleColor, subtitleSize, ratio, hasSilent: blocks.some(isSilentBlock) }} />}
            {scriptView === 'rows' && <div className="studio-scroll max-h-[484px] space-y-3 overflow-y-auto p-4 sm:p-5">
              {blocks.map((block, index) => <article key={block.id} id={`script-row-${block.id}`} onClick={() => setActiveId(block.id)} className={`rounded-xl border p-3.5 transition sm:p-4 ${activeId === block.id ? 'border-[#b7f34a]/25 bg-[#17191c]' : 'border-white/[.06] bg-[#0e0f13] hover:border-white/[.11]'}`}>
                <div className={mode === 'manhwa' && block.panel_preview_url ? 'flex items-start gap-3' : ''}>
                {mode === 'manhwa' && block.panel_preview_url && <img src={block.panel_preview_url} alt={`Matched panel for line ${index + 1}`} loading="lazy" onClick={e => e.stopPropagation()} className="h-20 w-14 shrink-0 rounded-lg border border-white/[.08] bg-[#0b0c10] object-cover" />}
                <div className="min-w-0 flex-1">
                <div className="mb-3 flex items-center justify-between"><div className="flex items-center gap-2"><span className="font-mono text-[9px] tracking-wider text-zinc-600">LINE {String(index + 1).padStart(2, '0')}</span><span className="h-1 w-1 rounded-full bg-zinc-700" /><span className="text-[9px] text-zinc-600">{(block.original_text || '').trim().split(/\s+/).filter(Boolean).length} words</span>{block.translated === false && <span title="Translation failed; the source text was kept" className="flex items-center gap-1 rounded-full border border-amber-400/25 bg-amber-400/[.08] px-1.5 py-0.5 text-[8px] font-semibold text-amber-300"><CircleAlert size={9} /> Untranslated</span>}</div><div className="flex items-center gap-1"><IconButton title="Play Tamil sample" className="h-7 w-7" disabled={!!busy} onClick={e => { e?.stopPropagation?.(); preview(block) }}>{busy === `preview-${block.id}` ? <LoaderCircle size={13} className="animate-spin" /> : playing === block.id ? <Pause size={13} /> : <Play size={12} fill="currentColor" />}</IconButton><IconButton title="Remove line" className="h-7 w-7" onClick={() => removeBlock(block.id)}><Minus size={13} /></IconButton></div></div>
                <div className="grid gap-3 sm:grid-cols-2"><label className="block"><span className="mb-1.5 block text-[9px] font-semibold uppercase tracking-[.15em] text-zinc-600">Original text</span><textarea value={block.original_text || ''} onChange={e => setBlock(block.id, 'original_text', e.target.value)} rows={2} placeholder="Extracted text appears here..." className="w-full rounded-lg border border-white/[.06] bg-[#0b0c10] px-3 py-2 text-[11px] leading-[1.65] text-zinc-300 outline-none transition placeholder:text-zinc-700 focus:border-white/15" /></label><label className="block"><span className="mb-1.5 flex items-center justify-between text-[9px] font-semibold uppercase tracking-[.15em] text-zinc-600"><span>Tamil translation</span><span className="font-normal normal-case tracking-normal text-[#b7f34a]/65">editable</span></span><textarea value={block.tamil_text || ''} onChange={e => setBlock(block.id, 'tamil_text', e.target.value)} rows={2} placeholder="தமிழ் மொழிபெயர்ப்பு..." lang="ta" className="w-full rounded-lg border border-white/[.06] bg-[#0b0c10] px-3 py-2 text-[11px] leading-[1.65] text-zinc-200 outline-none transition placeholder:text-zinc-700 focus:border-[#b7f34a]/25" /></label></div>
                <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-[minmax(110px,.8fr)_minmax(110px,.8fr)_minmax(120px,.8fr)_82px_1fr_1fr]"><label><span className="mb-1.5 block text-[9px] font-semibold uppercase tracking-[.13em] text-zinc-600">Voice Role</span><div className="relative"><Mic2 size={12} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-zinc-500" /><select aria-label="Voice role or saved character" value={block.character_id ? `char:${block.character_id}` : (block.speaker || 'Narrator')} onChange={e => assignSpeaker(block.id, e.target.value)} className="h-8 w-full appearance-none rounded-lg border border-white/[.07] bg-[#0b0c10] pl-8 pr-7 text-[10px] text-zinc-300 outline-none focus:border-white/15">{characters.length > 0 && <optgroup label="Saved characters">{characters.map(character => <option key={character.id} value={`char:${character.id}`}>{character.name}{character.engine === 'indicf5' ? ' · clone' : ''}</option>)}</optgroup>}<optgroup label="Voice presets">{VOICE_ROLES.map(voice => <option key={voice} value={voice}>{voice}</option>)}</optgroup></select><ChevronDown size={12} className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 text-zinc-600" /></div></label><label><span className="mb-1.5 block text-[9px] font-semibold uppercase tracking-[.13em] text-zinc-600">Voice Engine</span><div className="relative"><Zap size={12} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-zinc-500" /><select aria-label="Voice engine" value={normalizeVoiceEngine(block.engine)} onChange={e => changeBlockEngine(block.id, e.target.value)} className="h-8 w-full appearance-none rounded-lg border border-white/[.07] bg-[#0b0c10] pl-8 pr-7 text-[10px] text-zinc-300 outline-none focus:border-white/15">{CHARACTER_ENGINES.map(engine => <option key={engine.key} value={engine.key}>{engine.label}</option>)}</select><ChevronDown size={12} className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 text-zinc-600" /></div></label><label><span className="mb-1.5 block text-[9px] font-semibold uppercase tracking-[.13em] text-zinc-600">Gender</span><select aria-label="Voice gender" value={block.gender || (block.speaker === 'Female' ? 'female' : 'male')} onChange={e => setBlock(block.id, 'gender', e.target.value)} className="h-8 w-full rounded-lg border border-white/[.07] bg-[#0b0c10] px-2 text-[10px] text-zinc-300 outline-none focus:border-white/15">{VOICE_GENDERS.map(gender => <option key={gender.key} value={gender.key}>{gender.label}</option>)}</select></label><label><span className="mb-1.5 block text-[9px] font-semibold uppercase tracking-[.13em] text-zinc-600">Emotion</span><div className="relative"><Smile size={12} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-zinc-500" /><select aria-label="Line emotion" value={normalizeEmotion(block.emotion)} onChange={e => setBlock(block.id, 'emotion', e.target.value)} className="h-8 w-full appearance-none rounded-lg border border-white/[.07] bg-[#0b0c10] pl-8 pr-7 text-[10px] text-zinc-300 outline-none focus:border-white/15">{EMOTIONS.map(emotion => <option key={emotion}>{emotion}</option>)}</select><ChevronDown size={12} className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 text-zinc-600" /></div></label><label className="pt-0.5"><span className="mb-1 flex items-center justify-between text-[9px] text-zinc-600"><span>Pitch</span><span className="font-mono text-zinc-400">{Number(block.pitch || 0) > 0 ? '+' : ''}{block.pitch || 0} Hz</span></span><input aria-label="Voice pitch" type="range" min="-20" max="20" value={block.pitch || 0} onChange={e => setBlock(block.id, 'pitch', Number(e.target.value))} className="h-1 w-full cursor-pointer" /></label><label className="pt-0.5"><span className="mb-1 flex items-center justify-between text-[9px] text-zinc-600"><span>Speed</span><span className="font-mono text-zinc-400">{Number(block.speed || 0) > 0 ? '+' : ''}{block.speed || 0}%</span></span><input aria-label="Voice speed" type="range" min="-30" max="30" value={block.speed || 0} onChange={e => setBlock(block.id, 'speed', Number(e.target.value))} className="h-1 w-full cursor-pointer" /></label></div>
                {editorMode === 'manual' && <div className="mt-3 grid gap-3 rounded-lg border border-white/[.06] bg-[#0b0c10] p-3 sm:grid-cols-2 lg:grid-cols-[1.2fr_1fr_.7fr_auto]">
                  <label><span className="mb-1.5 block text-[9px] font-semibold uppercase tracking-[.13em] text-zinc-600">Panel</span><div className="relative"><ImagePlus size={12} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-zinc-500" /><select aria-label="Panel selector" value={block.image_path || ''} onChange={e => selectPanel(block.id, e.target.value)} className="h-8 w-full appearance-none rounded-lg border border-white/[.07] bg-[#0d0e12] pl-8 pr-7 text-[10px] text-zinc-300 outline-none focus:border-white/15"><option value="">Auto panel</option>{panelOptions.map(panel => <option key={panel.image_path} value={panel.image_path}>Panel {panel.index}</option>)}{block.image_path && !panelOptions.some(panel => panel.image_path === block.image_path) && <option value={block.image_path}>Panel {block.panel_index || '?'}</option>}</select><ChevronDown size={12} className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 text-zinc-600" /></div></label>
                  <label><span className="mb-1.5 block text-[9px] font-semibold uppercase tracking-[.13em] text-zinc-600">Camera Focus</span><div className="relative"><Camera size={12} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-zinc-500" /><select aria-label="Camera focus" value={block.zoom_preset || 'bubble'} onChange={e => setBlock(block.id, 'zoom_preset', e.target.value)} className="h-8 w-full appearance-none rounded-lg border border-white/[.07] bg-[#0d0e12] pl-8 pr-7 text-[10px] text-zinc-300 outline-none focus:border-white/15">{CAMERA_FOCUS.map(focus => <option key={focus.key} value={focus.key}>{focus.label}</option>)}</select><ChevronDown size={12} className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 text-zinc-600" /></div></label>
                  <label><span className="mb-1.5 block text-[9px] font-semibold uppercase tracking-[.13em] text-zinc-600">Duration (sec)</span><input aria-label="Duration override in seconds" type="number" min="0" step="0.1" value={block.custom_duration ?? ''} placeholder="Auto" onChange={e => setBlock(block.id, 'custom_duration', e.target.value === '' ? undefined : Math.max(0, Number(e.target.value)))} className="h-8 w-full rounded-lg border border-white/[.07] bg-[#0d0e12] px-2.5 text-[10px] text-zinc-300 outline-none placeholder:text-zinc-700 focus:border-white/15" /></label>
                  <div className="flex items-end gap-1"><IconButton title="Move line up" className="h-8 w-8" disabled={index === 0} onClick={e => { e.stopPropagation(); moveBlock(index, -1) }}><ArrowUp size={13} /></IconButton><IconButton title="Move line down" className="h-8 w-8" disabled={index === blocks.length - 1} onClick={e => { e.stopPropagation(); moveBlock(index, 1) }}><ArrowDown size={13} /></IconButton></div>
                </div>}
                </div></div>
              </article>)}
              {!blocks.length && <div className="grid min-h-44 place-items-center rounded-xl border border-dashed border-white/[.08] text-center"><div><FileText size={22} className="mx-auto mb-2 text-zinc-700" /><p className="text-xs text-zinc-400">Your extracted script will appear here</p><p className="mt-1 text-[10px] text-zinc-600">Add a source on the left to begin</p></div></div>}
            </div>}
            <div className="flex items-center justify-between border-t border-white/[.06] px-5 py-3"><span className="flex items-center gap-1.5 text-[9px] text-zinc-600"><Check size={11} className="text-[#b7f34a]" /> All edits saved locally</span><button onClick={() => translateBlocks(0)} disabled={!!busy || !blocks.length} className="flex items-center gap-1 text-[10px] font-semibold text-zinc-500 transition hover:text-white disabled:opacity-40"><WandSparkles size={12} /> Translate script</button></div>
          </div>
        </section>

        <section className="grid gap-4 xl:grid-cols-[.88fr_1.12fr]">
          <div className="rounded-2xl border border-white/[.075] bg-[#111217] p-5 sm:p-6"><div className="mb-5 flex items-center gap-2.5"><div className="grid h-8 w-8 place-items-center rounded-lg bg-[#ff9f7a]/[.09] text-[#ffac8c]"><Settings2 size={16} /></div><div><h2 className="text-sm font-semibold">Export settings</h2><p className="mt-0.5 text-[11px] text-zinc-500">Set the frame for your next story</p></div></div>
            <div className="mb-5"><div className="mb-2.5 text-[10px] font-medium text-zinc-400">Aspect ratio</div><div className="grid grid-cols-2 gap-2"><button onClick={() => setRatio('9:16')} className={`flex items-center gap-3 rounded-xl border p-3 text-left transition ${ratio === '9:16' ? 'border-[#b7f34a]/35 bg-[#b7f34a]/[.055]' : 'border-white/[.07] bg-[#0d0e12] hover:border-white/[.13]'}`}><span className={`h-[31px] w-[18px] rounded-[4px] border ${ratio === '9:16' ? 'border-[#b7f34a] bg-[#b7f34a]/[.08]' : 'border-zinc-600'}`} /><span><b className={`block text-[10px] ${ratio === '9:16' ? 'text-zinc-100' : 'text-zinc-400'}`}>9:16 <span className="font-normal text-zinc-600">Vertical</span></b><span className="mt-0.5 block text-[9px] text-zinc-600">Reels, Shorts, TikTok</span></span>{ratio === '9:16' && <Check size={13} className="ml-auto text-[#b7f34a]" />}</button><button onClick={() => setRatio('16:9')} className={`flex items-center gap-3 rounded-xl border p-3 text-left transition ${ratio === '16:9' ? 'border-[#b7f34a]/35 bg-[#b7f34a]/[.055]' : 'border-white/[.07] bg-[#0d0e12] hover:border-white/[.13]'}`}><span className={`h-[19px] w-[31px] rounded-[4px] border ${ratio === '16:9' ? 'border-[#b7f34a] bg-[#b7f34a]/[.08]' : 'border-zinc-600'}`} /><span><b className={`block text-[10px] ${ratio === '16:9' ? 'text-zinc-100' : 'text-zinc-400'}`}>16:9 <span className="font-normal text-zinc-600">Wide</span></b><span className="mt-0.5 block text-[9px] text-zinc-600">YouTube, desktop</span></span>{ratio === '16:9' && <Check size={13} className="ml-auto text-[#b7f34a]" />}</button></div></div>
            <div className="mb-5 rounded-xl border border-white/[.06] bg-[#0d0e12] p-3.5"><div className="mb-3 flex items-center justify-between"><span className="flex items-center gap-2 text-[10px] font-medium text-zinc-300"><Volume2 size={13} className="text-zinc-500" /> Output formats</span><span className="text-[9px] text-zinc-600">Included</span></div><div className="flex flex-wrap gap-2"><span className="flex items-center gap-1.5 rounded-md border border-white/[.07] px-2 py-1.5 text-[9px] text-zinc-400"><Film size={11} className="text-[#ffac8c]" /> MP4 video</span><span className="flex items-center gap-1.5 rounded-md border border-white/[.07] px-2 py-1.5 text-[9px] text-zinc-400"><FileAudio2 size={11} className="text-[#b3a5ff]" /> MP3 audio</span><span className="flex items-center gap-1.5 rounded-md border border-white/[.07] px-2 py-1.5 text-[9px] text-zinc-400"><FileText size={11} className="text-[#b7f34a]"/> SRT subtitles</span><span className="flex items-center gap-1.5 rounded-md border border-white/[.07] px-2 py-1.5 text-[9px] text-zinc-400"><FileText size={11} className="text-[#b7f34a]"/> VTT subtitles</span></div></div>
            <div className="mb-5 space-y-4 rounded-xl border border-white/[.06] bg-[#0d0e12] p-3.5">
              <div className="flex items-center gap-2 text-[10px] font-medium text-zinc-300"><SlidersHorizontal size={13} className="text-zinc-500" /> Subtitle &amp; visual settings</div>
              <div>
                <div className="mb-1.5 text-[9px] font-semibold uppercase tracking-[.13em] text-zinc-600">Video style preset</div>
                <div className="flex flex-wrap gap-1.5">{STYLE_PRESETS.map(({ key, label, hint }) => <button key={key} title={hint} onClick={() => selectStylePreset(key)} className={`h-7 rounded-full border px-3 text-[10px] font-semibold transition ${stylePreset === key ? 'border-[#b7f34a]/35 bg-[#b7f34a]/[.08] text-[#b7f34a]' : 'border-white/[.07] text-zinc-500 hover:text-zinc-300'}`}>{label}</button>)}</div>
                <p className="mt-1.5 text-[9px] leading-4 text-zinc-600">{STYLE_PRESETS.find(preset => preset.key === stylePreset)?.hint}</p>
              </div>
              <div>
                <div className="mb-1.5 text-[9px] font-semibold uppercase tracking-[.13em] text-zinc-600">Subtitle font size</div>
                <div className="grid grid-cols-3 gap-1.5">{['small', 'medium', 'large'].map(size => <button key={size} onClick={() => setSubtitleSize(size)} className={`h-7 rounded-md border text-[10px] font-semibold capitalize transition ${subtitleSize === size ? 'border-[#b7f34a]/35 bg-[#b7f34a]/[.08] text-[#b7f34a]' : 'border-white/[.07] text-zinc-500 hover:text-zinc-300'}`}>{size}</button>)}</div>
              </div>
              <div className="flex items-start justify-between gap-3 rounded-lg border border-white/[.06] bg-[#0b0c10] px-3 py-2.5">
                <div className="min-w-0">
                  <div className="text-[10px] font-medium text-zinc-300">Include silent art panels</div>
                  <div className="mt-0.5 text-[9px] leading-4 text-zinc-600">Full chapter sequence: panels without dialogue become short visual beats (Manhwa mode).</div>
                </div>
                <button role="switch" aria-checked={mode === 'manhwa' ? includeSilentPanels : false} aria-label="Include silent art panels" disabled={mode !== 'manhwa'} onClick={() => setIncludeSilentPanels(value => !value)} className={`relative h-5 w-9 shrink-0 rounded-full border transition ${mode === 'manhwa' && includeSilentPanels ? 'border-[#b7f34a]/40 bg-[#b7f34a]/30' : 'border-white/[.1] bg-white/[.06]'} disabled:opacity-40`}>
                  <span className={`absolute top-1/2 h-3.5 w-3.5 -translate-y-1/2 rounded-full transition-all ${mode === 'manhwa' && includeSilentPanels ? 'left-[18px] bg-[#b7f34a]' : 'left-[2px] bg-zinc-500'}`} />
                </button>
              </div>
              {continuousBook && <div className="flex items-start justify-between gap-3 rounded-lg border border-white/[.06] bg-[#0b0c10] px-3 py-2.5">
                <div className="min-w-0">
                  <div className="text-[10px] font-medium text-zinc-300">Burn subtitles on the cover video</div>
                  <div className="mt-0.5 text-[9px] leading-4 text-zinc-600">Off keeps a clean cover with narration only. SRT and VTT files are always exported separately.</div>
                </div>
                <button role="switch" aria-checked={burnSubtitles} aria-label="Burn subtitles on the cover video" onClick={() => setBurnSubtitles(value => !value)} className={`relative h-5 w-9 shrink-0 rounded-full border transition ${burnSubtitles ? 'border-[#b7f34a]/40 bg-[#b7f34a]/30' : 'border-white/[.1] bg-white/[.06]'}`}>
                  <span className={`absolute top-1/2 h-3.5 w-3.5 -translate-y-1/2 rounded-full transition-all ${burnSubtitles ? 'left-[18px] bg-[#b7f34a]' : 'left-[2px] bg-zinc-500'}`} />
                </button>
              </div>}
              <div>
                <div className="mb-1.5 text-[9px] font-semibold uppercase tracking-[.13em] text-zinc-600">Subtitle color</div>
                <div className="grid grid-cols-3 gap-1.5">{SUBTITLE_COLORS.map(({ key, label, swatch }) => <button key={key} onClick={() => setSubtitleColor(key)} className={`flex h-7 items-center justify-center gap-1.5 rounded-md border text-[10px] font-semibold transition ${subtitleColor === key ? 'border-[#b7f34a]/35 bg-[#b7f34a]/[.08] text-zinc-100' : 'border-white/[.07] text-zinc-500 hover:text-zinc-300'}`}><span className="h-2 w-2 rounded-full" style={{ background: swatch }} />{label}</button>)}</div>
              </div>
              <div>
                <div className="mb-1.5 text-[9px] font-semibold uppercase tracking-[.13em] text-zinc-600">Background music</div>
                <div className="relative"><Volume2 size={12} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-zinc-500" /><select value={musicMood} onChange={e => setMusicMood(e.target.value)} className="h-8 w-full appearance-none rounded-lg border border-white/[.07] bg-[#0b0c10] pl-8 pr-7 text-[10px] text-zinc-300 outline-none focus:border-white/15">{MUSIC_MOODS.map(mood => <option key={mood} value={mood}>{mood.charAt(0).toUpperCase() + mood.slice(1)}</option>)}</select><ChevronDown size={12} className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 text-zinc-600" /></div>
                <label className={`mt-2.5 block ${musicMood === 'none' ? 'opacity-40' : ''}`}><span className="mb-1 flex items-center justify-between text-[9px] text-zinc-600"><span>Music volume</span><span className="font-mono text-zinc-400">{musicVolume}%</span></span><input aria-label="Music volume" type="range" min="0" max="30" value={musicVolume} disabled={musicMood === 'none'} onChange={e => setMusicVolume(Number(e.target.value))} className="h-1 w-full cursor-pointer" /></label>
              </div>
            </div>
            {renderError && <div role="alert" className="mb-4 rounded-xl border border-red-400/20 bg-red-400/[.06] p-3"><div className="flex items-start gap-2"><CircleAlert size={14} className="mt-0.5 shrink-0 text-red-300" /><div className="min-w-0"><p className="text-[11px] font-semibold text-red-300">Could not create the video</p><p className="mt-1 break-words text-[10px] leading-4 text-red-200/80">{renderError}</p></div></div><button onClick={generate} disabled={!!busy || !blocks.length || resourcesCritical} className="mt-2.5 flex h-8 w-full items-center justify-center gap-1.5 rounded-md border border-red-300/25 bg-red-300/[.08] text-[10px] font-semibold text-red-200 transition hover:bg-red-300/[.15] disabled:cursor-wait disabled:opacity-40"><RotateCcw size={11} /> Retry render</button></div>}
            {busy === 'render' && <div className="mb-4 rounded-xl border border-[#b7f34a]/15 bg-[#b7f34a]/[.04] p-3" role="status" aria-live="polite">
              <div className="flex items-center justify-between gap-2">
                <span className="flex min-w-0 items-center gap-2 text-[10px] font-medium text-zinc-100">{cancelling ? <LoaderCircle size={11} className="shrink-0 animate-spin text-[#b7f34a]" /> : <Film size={11} className="shrink-0 text-[#b7f34a]" />}<span className="truncate">{liveLabel}</span></span>
                <span className="shrink-0 font-mono text-[9px] font-semibold text-[#b7f34a]">{livePercent}%</span>
              </div>
              <div className="mt-2.5 h-1.5 overflow-hidden rounded bg-white/[.07]"><div className="h-full rounded bg-[#b7f34a] transition-[width] duration-300" style={{ width: `${livePercent}%` }} /></div>
              <div className="mt-2 flex items-center justify-between gap-2">
                <p className="text-[9px] text-zinc-600">{totalSeg > 0 ? `${doneSeg} / ${totalSeg} segments done · ` : ''}{rs?.elapsed_seconds ? `${Math.round(rs.elapsed_seconds)}s elapsed · ` : ''}Runs on your device.</p>
                <button onClick={cancelRender} disabled={cancelling} title="Stop the active render" className="flex h-6 shrink-0 items-center gap-1 rounded-md border border-red-300/25 bg-red-300/[.08] px-2 text-[9px] font-semibold text-red-200 transition hover:bg-red-300/[.15] disabled:opacity-45">{cancelling ? <LoaderCircle size={10} className="animate-spin" /> : <X size={10} />} {cancelling ? 'Cancelling…' : 'Cancel'}</button>
              </div>
            </div>}
            <button onClick={generate} disabled={!!busy || !blocks.length || resourcesCritical} className="flex h-11 w-full items-center justify-center gap-2 rounded-lg bg-[#b7f34a] text-xs font-bold text-[#14180e] transition hover:bg-[#c8ff62] disabled:opacity-50">{busy === 'render' ? <><LoaderCircle size={15} className="animate-spin" />Creating your video...</> : <><Clapperboard size={15} />Generate Tamil video</>}</button><div className="mt-3 flex items-center justify-center gap-1.5 text-[9px] text-zinc-600"><Sparkles size={10} className="text-[#b7f34a]/65" />Free, local rendering · no API keys required</div>
          </div>

          <div className="overflow-hidden rounded-2xl border border-white/[.075] bg-[#111217]"><div className="flex items-center justify-between border-b border-white/[.06] px-5 py-4 sm:px-6"><div className="flex items-center gap-2.5"><div className="grid h-8 w-8 place-items-center rounded-lg bg-[#64c9db]/[.09] text-[#75d1df]"><Play size={15} /></div><div><h2 className="text-sm font-semibold">Video preview</h2><p className="mt-0.5 text-[11px] text-zinc-500">Your story, ready for the screen</p></div></div><span className="rounded-md border border-white/[.07] px-2 py-1 font-mono text-[9px] text-zinc-500">{ratio}</span></div>
            <div className={`glass-grid relative flex min-h-[242px] items-center justify-center overflow-hidden bg-[#0b0c10] ${ratio === '16:9' ? 'aspect-video' : 'aspect-[16/7]'}`}>
              {videoUrl ? <video key={videoUrl} src={videoUrl} controls className="relative z-10 max-h-[340px] w-full bg-black" /> : <><div className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_center,#b7f34a0c_0%,transparent_60%)]" /><div className="relative z-10 text-center"><div className="mx-auto mb-4 grid h-14 w-14 place-items-center rounded-2xl border border-white/[.08] bg-[#15161b] text-zinc-600 shadow-xl"><Film size={22} strokeWidth={1.4} /></div><p className="text-xs font-medium text-zinc-400">The scene is yours to make</p><p className="mt-1.5 text-[10px] text-zinc-600">Generate your dub to preview it here</p></div><div className="absolute bottom-3 left-4 right-4 flex items-center gap-3 text-[9px] text-zinc-700"><span>00:00</span><span className="h-px flex-1 bg-white/[.08]" /><span>00:00</span><Volume2 size={12} /></div></>}
            </div>
            <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-3.5 sm:px-6"><div className="flex items-center gap-2 text-[9px] text-zinc-600"><span className="h-1.5 w-1.5 rounded-full bg-zinc-700" />{videoUrl ? 'Render complete' : 'Waiting for your first render'}</div><div className="flex gap-2"><a href={downloadHref(videoUrl)} download="kadhai-tamil-dub.mp4" aria-disabled={!videoUrl} onClick={e => !videoUrl && e.preventDefault()} className={`flex h-8 items-center gap-1.5 rounded-lg border px-2.5 text-[9px] font-semibold transition ${videoUrl ? 'border-white/[.12] bg-white/[.045] text-zinc-300 hover:bg-white/[.09]' : 'pointer-events-none border-white/[.05] text-zinc-700'}`}><Download size={12} />MP4</a><a href={downloadHref(audioUrl)} download="kadhai-tamil-audio.mp3" aria-disabled={!audioUrl} onClick={e => !audioUrl && e.preventDefault()} className={`flex h-8 items-center gap-1.5 rounded-lg border px-2.5 text-[9px] font-semibold transition ${audioUrl ? 'border-white/[.12] bg-white/[.045] text-zinc-300 hover:bg-white/[.09]' : 'pointer-events-none border-white/[.05] text-zinc-700'}`}><Download size={12} />MP3</a><a href={downloadHref(srtUrl)} download="kadhai-tamil-dub.srt" aria-disabled={!srtUrl} onClick={e => !srtUrl && e.preventDefault()} className={`flex h-8 items-center gap-1.5 rounded-lg border px-2.5 text-[9px] font-semibold transition ${srtUrl ? 'border-white/[.12] bg-white/[.045] text-zinc-300 hover:bg-white/[.09]' : 'pointer-events-none border-white/[.05] text-zinc-700'}`}><Download size={12} />SRT</a><a href={downloadHref(vttUrl)} download="kadhai-tamil-dub.vtt" aria-disabled={!vttUrl} onClick={e => !vttUrl && e.preventDefault()} className={`flex h-8 items-center gap-1.5 rounded-lg border px-2.5 text-[9px] font-semibold transition ${vttUrl ? 'border-white/[.12] bg-white/[.045] text-zinc-300 hover:bg-white/[.09]' : 'pointer-events-none border-white/[.05] text-zinc-700'}`}><Download size={12} />VTT</a><button onClick={openOutputFolder} title="Open the folder that contains your exported files" className="flex h-8 items-center gap-1.5 rounded-lg border border-[#b7f34a]/25 bg-[#b7f34a]/[.07] px-2.5 text-[9px] font-semibold text-[#b7f34a] transition hover:bg-[#b7f34a]/[.14]"><FolderOpen size={12} />Open Folder</button></div></div>
          </div>
        </section>
        <footer className="mt-6 flex flex-wrap items-center justify-between gap-2 border-t border-white/[.05] pt-4 text-[9px] text-zinc-700"><span className="flex items-center gap-1.5"><span className="h-1.5 w-1.5 rounded-full bg-[#b7f34a]" />Kadhai Studio <span className="text-zinc-800">·</span> Made for stories that deserve a voice</span><span>Local tools · Tamil voices · Your creative space</span></footer>
      </main>
      {drawerOpen && (
        <div className="fixed inset-0 z-40 flex justify-end">
          <div className="absolute inset-0 bg-black/60 backdrop-blur-sm" onClick={() => setDrawerOpen(false)} />
          <aside className="relative z-10 flex h-full w-full max-w-[520px] flex-col border-l border-white/[.08] bg-[#111217] shadow-2xl">
            <div className="flex items-center justify-between border-b border-white/[.07] px-5 py-4">
              <div><h2 className="text-sm font-semibold text-zinc-100">Cast &amp; Glossary</h2><p className="mt-0.5 text-[10px] text-zinc-500">Save voice profiles and Tamil name translations for this project</p></div>
              <IconButton title="Close drawer" onClick={() => setDrawerOpen(false)}><X size={15} /></IconButton>
            </div>
            <div className="flex gap-1 border-b border-white/[.07] px-4 py-2">
              <button onClick={() => setDrawerTab('characters')} className={`flex h-8 items-center gap-1.5 rounded-lg px-3 text-[11px] font-semibold transition ${drawerTab === 'characters' ? 'bg-[#202128] text-white' : 'text-zinc-500 hover:text-zinc-300'}`}><Users size={13} /> Characters <span className="text-zinc-600">{characters.length}</span></button>
              <button onClick={() => setDrawerTab('glossary')} className={`flex h-8 items-center gap-1.5 rounded-lg px-3 text-[11px] font-semibold transition ${drawerTab === 'glossary' ? 'bg-[#202128] text-white' : 'text-zinc-500 hover:text-zinc-300'}`}><BookA size={13} /> Glossary</button>
            </div>
            <div className="studio-scroll flex-1 space-y-4 overflow-y-auto p-5">
              {drawerTab === 'characters' ? <>
                <div className="space-y-3 rounded-xl border border-white/[.07] bg-[#0d0e12] p-3.5">
                  <div className="text-[10px] font-semibold uppercase tracking-[.14em] text-zinc-500">New character</div>
                  <label className="block"><span className="mb-1 block text-[9px] text-zinc-500">Name</span><input value={charForm.name} onChange={e => setCharForm({ ...charForm, name: e.target.value })} placeholder="e.g. Hero, Heroine, Narrator" className="h-8 w-full rounded-lg border border-white/[.07] bg-[#0b0c10] px-2.5 text-[11px] text-zinc-200 outline-none placeholder:text-zinc-700 focus:border-white/15" /></label>
                  <div className="grid grid-cols-2 gap-2">
                    <label className="block"><span className="mb-1 block text-[9px] text-zinc-500">Voice preset</span><div className="relative"><select value={charForm.role} onChange={e => setCharForm({ ...charForm, role: e.target.value, gender: e.target.value === 'Female' ? 'female' : 'male' })} className="h-8 w-full appearance-none rounded-lg border border-white/[.07] bg-[#0b0c10] px-2.5 pr-6 text-[10px] text-zinc-300 outline-none focus:border-white/15">{VOICE_ROLES.map(voice => <option key={voice}>{voice}</option>)}</select><ChevronDown size={11} className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 text-zinc-600" /></div></label>
                    <label className="block"><span className="mb-1 block text-[9px] text-zinc-500">Voice gender</span><div className="relative"><select value={charForm.gender || 'male'} onChange={e => setCharForm({ ...charForm, gender: e.target.value })} className="h-8 w-full appearance-none rounded-lg border border-white/[.07] bg-[#0b0c10] px-2.5 pr-6 text-[10px] text-zinc-300 outline-none focus:border-white/15">{VOICE_GENDERS.map(gender => <option key={gender.key} value={gender.key}>{gender.label}</option>)}</select><ChevronDown size={11} className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 text-zinc-600" /></div></label>
                    <label className="block"><span className="mb-1 block text-[9px] text-zinc-500">Default emotion</span><div className="relative"><select value={charForm.default_emotion} onChange={e => setCharForm({ ...charForm, default_emotion: e.target.value })} className="h-8 w-full appearance-none rounded-lg border border-white/[.07] bg-[#0b0c10] px-2.5 pr-6 text-[10px] text-zinc-300 outline-none focus:border-white/15">{EMOTIONS.map(emotion => <option key={emotion}>{emotion}</option>)}</select><ChevronDown size={11} className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 text-zinc-600" /></div></label>
                    <label className="block"><span className="mb-1 block text-[9px] text-zinc-500">Pitch</span><input value={charForm.pitch} onChange={e => setCharForm({ ...charForm, pitch: e.target.value })} placeholder="+5Hz" className="h-8 w-full rounded-lg border border-white/[.07] bg-[#0b0c10] px-2.5 text-[10px] text-zinc-200 outline-none placeholder:text-zinc-700 focus:border-white/15" /></label>
                    <label className="block"><span className="mb-1 block text-[9px] text-zinc-500">Rate</span><input value={charForm.rate} onChange={e => setCharForm({ ...charForm, rate: e.target.value })} placeholder="+5%" className="h-8 w-full rounded-lg border border-white/[.07] bg-[#0b0c10] px-2.5 text-[10px] text-zinc-200 outline-none placeholder:text-zinc-700 focus:border-white/15" /></label>
                  </div>
                  <label className="block"><span className="mb-1 block text-[9px] text-zinc-500">TTS engine</span><div className="relative"><select value={charForm.engine} onChange={e => setCharForm({ ...charForm, engine: e.target.value })} className="h-8 w-full appearance-none rounded-lg border border-white/[.07] bg-[#0b0c10] px-2.5 pr-6 text-[10px] text-zinc-300 outline-none focus:border-white/15">{CHARACTER_ENGINES.map(engine => <option key={engine.key} value={engine.key}>{engine.label}</option>)}</select><ChevronDown size={11} className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 text-zinc-600" /></div></label>
                  <div className="rounded-lg border border-white/[.06] bg-[#0b0c10] p-2.5"><div className="flex items-center justify-between gap-2"><div className="min-w-0"><div className="text-[10px] font-medium text-zinc-300">Reference voice sample <span className="text-zinc-600">· .wav, optional</span></div><div className="mt-0.5 truncate text-[9px] text-zinc-600">{charBusy === 'sample' ? 'Uploading sample…' : charForm.ref_audio_path ? String(charForm.ref_audio_path).split(/[\\/]/).pop() : 'Used by IndicF5 for voice cloning'}</div></div><button onClick={() => sampleInput.current?.click()} disabled={charBusy === 'sample'} className="flex h-7 shrink-0 items-center gap-1 rounded-md border border-white/[.09] bg-white/[.04] px-2 text-[10px] font-semibold text-zinc-300 hover:bg-white/[.08] disabled:opacity-50">{charBusy === 'sample' ? <LoaderCircle size={11} className="animate-spin" /> : <Upload size={11} />} Upload</button></div><input ref={sampleInput} type="file" accept=".wav,.mp3,.m4a,.ogg,.flac,.aac,audio/*" className="hidden" onChange={e => uploadSample(e.target.files?.[0] || null)} /><label className="mt-2 block"><span className="mb-1 block text-[9px] text-zinc-500">Sample transcript (text spoken in the sample, for cloning)</span><input value={charForm.ref_text || ''} onChange={e => setCharForm({ ...charForm, ref_text: e.target.value })} placeholder="Optional transcript of the reference clip" className="h-8 w-full rounded-lg border border-white/[.07] bg-[#0d0e12] px-2.5 text-[10px] text-zinc-200 outline-none placeholder:text-zinc-700 focus:border-white/15" /></label></div>
                  <button onClick={saveCharacter} disabled={charBusy === 'save' || !charForm.name.trim()} className="flex h-9 w-full items-center justify-center gap-1.5 rounded-lg bg-[#b7f34a] text-[11px] font-bold text-[#14180e] transition hover:bg-[#c8ff62] disabled:opacity-45">{charBusy === 'save' ? <LoaderCircle size={13} className="animate-spin" /> : <Save size={13} />} Save character</button>
                </div>
                <div className="space-y-2">
                  <div className="text-[10px] font-semibold uppercase tracking-[.14em] text-zinc-500">Saved characters</div>
                  {!characters.length && <p className="rounded-lg border border-dashed border-white/[.08] p-3 text-center text-[10px] text-zinc-600">No characters yet. Create Hero, Heroine, or Narrator above.</p>}
                  {characters.map(character => <div key={character.id} className="flex items-center justify-between gap-2 rounded-lg border border-white/[.06] bg-[#0e0f13] px-3 py-2"><div className="min-w-0"><div className="truncate text-[11px] font-semibold text-zinc-200">{character.name}</div><div className="mt-0.5 truncate text-[9px] text-zinc-500">{character.role} · {character.gender === 'female' ? 'Female voice' : 'Male voice'} · {character.default_emotion}{character.pitch ? ` · ${character.pitch}` : ''}{character.rate ? ` · ${character.rate}` : ''} · {character.engine === 'indicf5' ? 'IndicF5 clone' : character.engine === 'mms-tamil' ? 'MMS Tamil' : character.engine === 'verba-tts' ? 'Verba TTS' : 'Edge TTS'}{character.ref_audio_path ? ' · sample' : ''}</div></div><div className="flex items-center gap-1"><IconButton title="Load into editor" className="h-7 w-7" onClick={() => setCharForm({ ...emptyCharacter(), ...character, ref_text: character.ref_text || '' })}><Settings2 size={12} /></IconButton><IconButton title="Delete character" className="h-7 w-7" disabled={charBusy === character.id} onClick={() => deleteCharacter(character.id)}>{charBusy === character.id ? <LoaderCircle size={12} className="animate-spin" /> : <Trash2 size={12} />}</IconButton></div></div>)}
                </div>
              </> : <>
                <p className="text-[10px] leading-4 text-zinc-500">Name and term translations (English to Tamil) are kept exactly as written during translation.</p>
                <div className="space-y-2">
                  {glossaryRows.map((row, index) => <div key={index} className="flex items-center gap-2"><input value={row.source} onChange={e => setGlossaryRows(rows => rows.map((item, i) => i === index ? { ...item, source: e.target.value } : item))} placeholder="English name or term" className="h-8 min-w-0 flex-1 rounded-lg border border-white/[.07] bg-[#0b0c10] px-2.5 text-[10px] text-zinc-200 outline-none placeholder:text-zinc-700 focus:border-white/15" /><span className="text-zinc-600">→</span><input value={row.target} onChange={e => setGlossaryRows(rows => rows.map((item, i) => i === index ? { ...item, target: e.target.value } : item))} placeholder="தமிழ்" lang="ta" className="h-8 min-w-0 flex-1 rounded-lg border border-white/[.07] bg-[#0b0c10] px-2.5 text-[10px] text-zinc-200 outline-none placeholder:text-zinc-700 focus:border-[#b7f34a]/25" /><IconButton title="Remove term" className="h-8 w-8" onClick={() => setGlossaryRows(rows => rows.length > 1 ? rows.filter((_, i) => i !== index) : [{ source: '', target: '' }])}><Minus size={12} /></IconButton></div>)}
                  <button onClick={() => setGlossaryRows(rows => [...rows, { source: '', target: '' }])} className="flex h-8 w-full items-center justify-center gap-1.5 rounded-lg border border-dashed border-white/[.12] text-[10px] font-semibold text-zinc-400 hover:border-white/25 hover:text-white"><Plus size={12} /> Add term</button>
                </div>
                <button onClick={saveGlossary} disabled={glossaryBusy} className="flex h-9 w-full items-center justify-center gap-1.5 rounded-lg bg-[#b7f34a] text-[11px] font-bold text-[#14180e] transition hover:bg-[#c8ff62] disabled:opacity-45">{glossaryBusy ? <LoaderCircle size={13} className="animate-spin" /> : <Save size={13} />} Save glossary</button>
              </>}
              {error && <p className="rounded-lg border border-red-400/15 bg-red-400/[.05] px-3 py-2 text-[10px] leading-4 text-red-300">{error}</p>}
            </div>
          </aside>
        </div>
      )}
      {projectsOpen && (
        <div className="fixed inset-0 z-40 flex justify-end">
          <div className="absolute inset-0 bg-black/60 backdrop-blur-sm" onClick={() => setProjectsOpen(false)} />
          <aside className="relative z-10 flex h-full w-full max-w-[480px] flex-col border-l border-white/[.08] bg-[#111217] shadow-2xl">
            <div className="flex items-center justify-between border-b border-white/[.07] px-5 py-4">
              <div><h2 className="text-sm font-semibold text-zinc-100">Saved Projects</h2><p className="mt-0.5 text-[10px] text-zinc-500">Save your script, voices and panel edits, or reload a project in one click</p></div>
              <IconButton title="Close drawer" onClick={() => setProjectsOpen(false)}><X size={15} /></IconButton>
            </div>
            <div className="studio-scroll flex-1 space-y-4 overflow-y-auto p-5">
              <div className="space-y-3 rounded-xl border border-white/[.07] bg-[#0d0e12] p-3.5">
                <div className="text-[10px] font-semibold uppercase tracking-[.14em] text-zinc-500">Save current project</div>
                <label className="block"><span className="mb-1 block text-[9px] text-zinc-500">Project title</span><input value={projectTitle} onChange={e => setProjectTitle(e.target.value)} placeholder="e.g. Chapter 12 — The Awakening" className="h-8 w-full rounded-lg border border-white/[.07] bg-[#0b0c10] px-2.5 text-[11px] text-zinc-200 outline-none placeholder:text-zinc-700 focus:border-white/15" /></label>
                <button onClick={saveProject} disabled={saveBusy || !blocks.length} className="flex h-9 w-full items-center justify-center gap-1.5 rounded-lg bg-[#b7f34a] text-[11px] font-bold text-[#14180e] transition hover:bg-[#c8ff62] disabled:opacity-45">{saveBusy ? <LoaderCircle size={13} className="animate-spin" /> : <Save size={13} />} {projectId ? 'Update saved project' : 'Save project'}</button>
                <p className="text-[9px] leading-4 text-zinc-600">Saves {blocks.length} {blocks.length === 1 ? 'line' : 'lines'}, voice settings, panel alignments and generated audio links.</p>
              </div>
              <div className="space-y-2">
                <div className="flex items-center justify-between"><div className="text-[10px] font-semibold uppercase tracking-[.14em] text-zinc-500">Your projects</div><button onClick={loadProjects} disabled={projectsBusy === 'list'} className="flex items-center gap-1 text-[9px] font-semibold text-zinc-500 hover:text-white disabled:opacity-40">{projectsBusy === 'list' ? <LoaderCircle size={10} className="animate-spin" /> : <RotateCcw size={10} />} Refresh</button></div>
                {!projects.length && <p className="rounded-lg border border-dashed border-white/[.08] p-3 text-center text-[10px] text-zinc-600">{projectsBusy === 'list' ? 'Loading projects…' : 'No saved projects yet. Save your current script above.'}</p>}
                {projects.map(project => <div key={project.id} className="flex items-center justify-between gap-2 rounded-lg border border-white/[.06] bg-[#0e0f13] px-3 py-2">
                  <div className="min-w-0"><div className="truncate text-[11px] font-semibold text-zinc-200">{project.title || 'Untitled Project'}</div><div className="mt-0.5 truncate text-[9px] text-zinc-500">{project.mode === 'book' ? 'Book' : 'Manhwa'} · {project.editor_mode === 'manual' ? 'Manual' : 'Auto'} · {project.block_count} lines{project.updated_at ? ` · ${String(project.updated_at).slice(0, 10)}` : ''}</div></div>
                  <div className="flex shrink-0 items-center gap-1"><button onClick={() => openProject(project.id)} disabled={!!projectsBusy} className="flex h-7 items-center gap-1 rounded-md border border-[#b7f34a]/25 bg-[#b7f34a]/[.07] px-2 text-[10px] font-semibold text-[#b7f34a] hover:bg-[#b7f34a]/[.14] disabled:opacity-45">{projectsBusy === project.id ? <LoaderCircle size={11} className="animate-spin" /> : <FolderOpen size={11} />} Load</button><IconButton title="Delete project" className="h-7 w-7" disabled={!!projectsBusy} onClick={() => deleteProject(project.id)}><Trash2 size={12} /></IconButton></div>
                </div>)}
              </div>
              {error && <p className="rounded-lg border border-red-400/15 bg-red-400/[.05] px-3 py-2 text-[10px] leading-4 text-red-300">{error}</p>}
            </div>
          </aside>
        </div>
      )}
      {notice && <div role="status" className="fixed bottom-5 right-5 z-50 flex items-center gap-2 rounded-xl border border-[#b7f34a]/20 bg-[#171a14] px-4 py-3 text-xs text-zinc-200 shadow-2xl"><Check size={15} className="text-[#b7f34a]" />{notice}</div>}
    </div>
  )
}

export default App
