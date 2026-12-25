import { useEffect, useRef, useState } from 'react'
import {
  ArrowDown, ArrowUp, AudioLines, BookA, BookOpen, Camera, Check, ChevronDown, ChevronLeft, ChevronRight, CircleAlert, CircleHelp, Copy, Cpu, Download,
  FileAudio2, FileImage, FileText, Film, FolderKanban, FolderOpen, ImagePlus, ListMusic, LoaderCircle,
  Mic2, Minus, MoreHorizontal, Pause, Play, Plus, RotateCcw, Save, Settings2, SlidersHorizontal,
  Scissors, Sparkles, Trash2, Undo2, Redo2, Upload, Users, Volume2, WandSparkles, Wifi, WifiOff, X, Zap,
} from 'lucide-react'

import { NarrationApproval, ScriptColumns, TranslationWarning, VoiceSettings, editorButton, hasTranslationWarning } from './ScriptEditor'

import { VoiceTimeline, voiceTrackCues } from './VoiceTimeline'
import VoiceJobPanel from './VoiceJobPanel'
import ProjectLibrary, { needsTranslation } from './ProjectLibrary'
import ExportPanel from './ExportPanel'

const API = '' // The built app and Vite proxy keep requests on the authenticated origin.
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
  if (['mms', 'mms-tamil', 'mms-tamil-offline'].includes(raw)) return 'mms-tamil'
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
const emptyCharacter = () => ({ id: '', name: '', aliases: [], pronunciation: '', role: 'Male', gender: 'male', default_emotion: 'Neutral', pitch: '', rate: '', engine: 'edge-tts', ref_audio_path: null, ref_text: '' })
const memoryDraft = (memory = {}) => ({ ...memory, glossary_text: Object.entries(memory.glossary || {}).map(([term, value]) => `${term} = ${value}`).join('\n') })
const manualNarration = (block, text) => ({ ...block, tamil_text: text, narration_approved: false, translation_failed: false, translated: Boolean(text.trim()) })
const mergeNarration = (block, result, requested) => {
  if (!result || block.narration_approved || block.original_text !== requested?.original_text) return block
  return {
    ...block,
    line_id: block.line_id || result.line_id,
    tamil_text: result.translation_failed ? block.tamil_text : result.tamil_text,
    narration_approved: result.narration_approved ?? block.narration_approved,
    translated: result.translated,
    translation_failed: result.translation_failed,
    translation_review: result.translation_review || [],
    translation_attempts: result.translation_attempts || [],
  }
}
const EMOTIONS = ['Neutral', 'Calm', 'Angry', 'Sad', 'Happy', 'Teasing', 'Whisper', 'Excited', 'Question']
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
const speakerColor = block => SPEAKER_COLORS[block.speaker] || (block.character_id ? { soft: 'rgba(159,139,255,.16)', text: '#c4b5fd' } : SPEAKER_COLORS.Narrator)
const effectiveDuration = block => {
  const custom = toNumber(block.custom_duration)
  if (custom > 0) return custom
  const audio = toNumber(block.duration)
  if (audio > 0) return audio
  const words = (block.tamil_text || block.original_text || '').trim().split(/\s+/).filter(Boolean).length
  return Math.max(1.2, Math.round((words * 0.38 + 0.7) * 10) / 10)
}
const SUBTITLE_SIZE_CLASS = { small: 'text-[11px]', medium: 'text-sm', large: 'text-lg' }
const isSilentBlock = block => !String(block.tamil_text || '').trim() && !String(block.original_text || '').trim()
const SCRIPT_LINE_RE = /^\s*\[L(\d+)\s*\|\s*P(\d+)\]\s?(.*)$/
const panelCode = (block, index) => `P${String(Number(block.panel_index) || index + 1).padStart(3, '0')}`
const stableLineNumber = (block, index) => Number(String(block.line_id || block.id || index + 1).replace(/^L/i, '')) || index + 1
const lineMarker = (block, index) => `[L${String(stableLineNumber(block, index)).padStart(4, '0')} | ${panelCode(block, index)}]`
const oneLineText = value => String(value || '').replace(/\s+/g, ' ').trim()
const explicitPageNumber = block => {
  const raw = Number(block?.page_number)
  if (Number.isFinite(raw) && raw > 0) return raw
  const match = /^[Pp](\d+)$/.exec(String(block?.line_id || '').trim())
  if (match) return Number(match[1])
  return null
}
const blockPageNumber = (block, index = 0) => explicitPageNumber(block) ?? index + 1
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
              {previewing ? 'Preparing audio…' : isPlaying ? 'Pause segment' : 'Play segment'}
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

function App() {
  const [sidebarOpen, setSidebarOpen] = useState(() => window.matchMedia('(min-width: 1024px)').matches)
  useEffect(() => {
    const desktop = window.matchMedia('(min-width: 1024px)')
    const collapse = event => { if (!event.matches) setSidebarOpen(false) }
    desktop.addEventListener('change', collapse)
    return () => desktop.removeEventListener('change', collapse)
  }, [])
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
  const [translationStatus, setTranslationStatus] = useState(null)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [importDraft, setImportDraft] = useState('')
  const [importPreview, setImportPreview] = useState(null)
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
  const [exportPurpose, setExportPurpose] = useState('draft_preview')
  const [exportResolution, setExportResolution] = useState('full')
  const [pacingPreset, setPacingPreset] = useState('original')
  const [dialogueGapMs, setDialogueGapMs] = useState(300)
  const [sceneTransitionMs, setSceneTransitionMs] = useState(800)
  const [renderOutcome, setRenderOutcome] = useState('')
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
  const [narrationStyle, setNarrationStyle] = useState('natural_tanglish')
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
  const [storyMemory, setStoryMemory] = useState(memoryDraft)
  const [savedSource, setSavedSource] = useState('')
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
  const renderedVideoRef = useRef(null)
  const [videoPlayback, setVideoPlayback] = useState(null)
  useEffect(() => setVideoPlayback(null), [videoUrl])
  const voiceAudioScope = useRef(null)
  const [voiceJob, setVoiceJob] = useState(null)
  const [voiceControlPending, setVoiceControlPending] = useState(false)
  const [voiceControlError, setVoiceControlError] = useState('')
  const [trackCues, setTrackCues] = useState([])
  const [fullPlayback, setFullPlayback] = useState({ time: 0, total: 0, playing: false })
  const [clipPlayback, setClipPlayback] = useState(null)
  const [generatedPreview, setGeneratedPreview] = useState(null)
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
  const storyMemoryPayload = () => {
    const { glossary_text, ...memory } = storyMemory
    const entries = glossary_text.split(/\r?\n/).map(line => /^([^=]+)=(.+)$/.exec(line))
    return { ...memory, glossary: Object.fromEntries(entries.filter(Boolean).map(([, term, value]) => [term.trim(), value.trim()])) }
  }
  const storyRequest = () => ({ project_id: projectId || undefined, story_memory: storyMemoryPayload() })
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
        const translationResp = await fetch(`${API}/api/translation-status`)
        if (sysResp.ok) {
          const data = await sysResp.json()
          if (alive) setSystemStatus(data)
        }
        if (resResp.ok) {
          const data = await resResp.json()
          if (alive) setResourceStatus(data)
        }
        if (translationResp.ok) {
          const data = await translationResp.json()
          if (alive) setTranslationStatus(data)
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
        speaker_confirmed: true,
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
    commitBlocks(current => current.map(block => block.id === blockId ? { ...block, speaker: value, gender: nextGender, character_id: undefined, speaker_confirmed: false, engine: undefined, ref_audio_path: undefined, ref_text: undefined } : block))
  }

  const setBlock = (id, key, value) => commitBlocks(current => current.map(block => {
    if (block.id !== id) return block
    return key === 'tamil_text' ? manualNarration(block, value) : { ...block, [key]: value }
  }))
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

  async function persistProjectBlocks(nextBlocks, outputOverride = null) {
    if (!nextBlocks?.length) return
    try {
      const response = await fetch(`${API}/api/projects/save`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: projectId || undefined, title: projectTitle.trim() || 'Untitled project', mode, editor_mode: editorMode, narration_style: narrationStyle, source: chapterUrl.trim() || fileList[0]?.name || savedSource, blocks: toApiBlocks(nextBlocks), story_memory: storyMemoryPayload(), outputs: outputOverride || { mp4_url: videoUrl || null, mp3_url: audioUrl || null, srt_url: srtUrl || null, vtt_url: vttUrl || null, full_voice_url: fullVoiceUrl || null, cover_path: coverPath || null, cover_url: coverPreview || null }, ...wsBody() }) })
      if (!response.ok) return
      const data = await response.json()
      if (data.project?.id) setProjectId(data.project.id)
      return data.project?.id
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
      setProjectId(''); setStoryMemory(memoryDraft())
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
    if (singleDirty) return toast('Apply or discard the narration draft before importing a source.')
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
      setFullVoiceUrl(''); setFullVoicePath(''); setFullVoiceDuration(0); setTrackCues([]); setGeneratedPreview(null)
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

  async function translateBlocks(limit = 0, unfinished = false) {
    if (singleDirty) return toast('Apply or discard the narration draft before translating.')
    if (!blocks.length || busy) return
    const target = limit ? blocks.slice(0, limit) : blocks
    const pending = new Set(target.filter(needsTranslation).map(block => block.id))
    if (!pending.size) return
    // Keep completed lines in the request for continuity, but mark them read-only.
    const submitted = target.map(block => pending.has(block.id) ? block : { ...block, narration_approved: true })
    setError(''); setBusy(limit ? 'translate-top' : 'translate')
    try {
      const response = await fetch(`${API}/api/translate`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ blocks: submitted, mode, engine: engineMode, narration_style: narrationStyle, ...storyRequest(), ...wsBody() }) })
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Translation failed.')
      const requested = new Map(target.map(block => [block.id, block]))
      const translated = new Map(data.blocks.filter(block => pending.has(block.id)).map(block => [block.id, block]))
      const merged = blocksRef.current.map(block => mergeNarration(block, translated.get(block.id), requested.get(block.id)))
      commitBlocks(merged); setSingleDirty(false)
      toast(data.review_count ? `${data.review_count} ${data.review_count === 1 ? 'line needs' : 'lines need'} translation review` : limit ? `First ${target.length} ${target.length === 1 ? 'line' : 'lines'} translated to Tamil` : 'Tamil translation is ready to review')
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
      const pageNumber = blockPageNumber(block, Math.max(0, blocksRef.current.findIndex(item => item.id === block.id)))
      const previous = blocksRef.current.find((item, index) => blockPageNumber(item, index) === pageNumber - 1)
      const page = { ...block, page_number: pageNumber }
      const previousBlock = previous ? { page_number: pageNumber - 1, original_text: previous.original_text, tamil_text: previous.tamil_text, narration_approved: previous.narration_approved } : undefined
      const response = await fetch(`${API}/api/translate`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ blocks: toApiBlocks([page]), mode, engine: engineMode, narration_style: narrationStyle, ...storyRequest(), previous_block: previousBlock, ...wsBody() }) })
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Translation failed.')
      const returned = (data.blocks || [])[0]
      if (!returned) throw new Error('No translation returned for this page.')
      const merged = blocksRef.current.map(item => item.id === block.id ? mergeNarration(item, returned, block) : item)
      commitBlocks(merged, returned.translation_failed ? `Page ${currentPageNumber} needs translation review` : `Page ${currentPageNumber} translated to Tamil`)
    } catch (err) { setError(err.message || 'Could not translate this page.') }
    finally { setBusy('') }
  }

  async function retrySelectedDialogue() {
    const block = blocksRef.current.find(item => item.id === activeId)
    if (!block || block.narration_approved || busy) return
    setBusy('translate-selected'); setError('')
    try {
      const response = await fetch(`${API}/api/translate`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ blocks: toApiBlocks([block]), mode, engine: engineMode, narration_style: narrationStyle, ...storyRequest(), ...wsBody() }) })
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Selected dialogue translation failed')
      const result = data.blocks?.[0]
      if (result) commitBlocks(blocksRef.current.map(item => item.id === block.id ? mergeNarration(item, result, block) : item))
    } catch (err) { setError(err.message || 'Selected dialogue translation failed') }
    finally { setBusy('') }
  }

  async function translateSingleAll() {
    if (!blocks.length || busy) return
    if (singleDirty) return toast('Apply or discard the narration draft before translating.')
    const merged = await translateBlocks(0)
    if (merged) { setSingleTamil(translatedScriptText(merged)); setSingleDirty(false) }
  }

  async function copyScriptText(text, label) {
    if (!String(text || '').trim()) return toast(`No ${label} text to copy`)
    try { await navigator.clipboard.writeText(text); toast(`${label} copied to clipboard`) }
    catch { toast('Clipboard is not available. Select the text and copy it manually.') }
  }

  const externalPrompt = `Translate the English script below into natural spoken Tanglish Tamil. Preserve meaning, emotion, names, numbers and punctuation. Keep familiar English words when natural. Return exactly one line for each [Lxxxx | Pxxx] ID, keep every ID unchanged, and return no commentary.\n\nSCRIPT:\n${buildScriptText(blocksRef.current, 'original_text', true)}`
  function copyExternalScript() { copyScriptText(buildScriptText(blocksRef.current, 'original_text', true), 'English script with line IDs') }
  function copyTranslationPrompt() { copyScriptText(externalPrompt, 'Tanglish translation prompt') }
  function previewImport() {
    const byId = new Map(blocksRef.current.map((block, index) => [stableLineNumber(block, index), { block, index }]))
    const seen = new Set()
    const entries = String(importDraft || '').split(/\r?\n/).map(line => {
      const match = SCRIPT_LINE_RE.exec(line)
      if (!match) return line.trim() ? { raw: line, error: 'Invalid line format or missing ID' } : null
      const id = Number(match[1]); const found = byId.get(id); const block = found?.block; const text = match[3].trim()
      if (seen.has(id)) return { id, text, error: 'Duplicate line ID' }
      seen.add(id)
      if (!found) return { id, text, error: 'Unknown line ID' }
      if (match[2] !== panelCode(block, found.index).slice(1)) return { id, text, error: 'Panel ID does not match this line' }
      if (!text) return { id, text, error: 'Empty narration' }
      if (block.narration_approved) return { id, text, skipped: true, error: 'Approved narration preserved' }
      return { id, text, block }
    }).filter(Boolean)
    setImportPreview({ entries, valid: entries.filter(entry => entry.block && !entry.error), invalid: entries.filter(entry => entry.error && !entry.skipped) })
  }
  function applyImport() {
    if (!importPreview) return
    const accepted = new Map(importPreview.valid.map(entry => [entry.id, entry.text]))
    if (!accepted.size) return toast('No valid unapproved line IDs to import')
    const next = blocksRef.current.map((block, index) => {
      const text = accepted.get(stableLineNumber(block, index))
      if (text === undefined) return block
      return { ...manualNarration(block, text), narration_approved: false, audio_path: undefined, audio_url: undefined, duration: undefined }
    })
    setImportPreview(null); setImportDraft(''); setVideoUrl(''); setAudioUrl(''); setSrtUrl(''); setVttUrl('')
    commitBlocks(next, 'Imported Tanglish narration')
    persistProjectBlocks(next, { mp4_url: null, mp3_url: null, srt_url: null, vtt_url: null, full_voice_url: null, cover_path: coverPath || null, cover_url: coverPreview || null })
    toast(`Imported ${accepted.size} narration ${accepted.size === 1 ? 'line' : 'lines'}; review before export`)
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
        return manualNarration(block, text)
      })
      setSingleDirty(false)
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
      return manualNarration(block, text)
    })
    if (!matched) return toast('No matching lines found to apply')
    setSingleDirty(false)
    if (!changed) return toast(`Applied ${matched} ${matched === 1 ? 'line' : 'lines'} to panels (no text changed)`)
    commitBlocks(next, `Applied ${matched} ${matched === 1 ? 'line' : 'lines'} to panels`)
  }

  const previewAudio = useRef(null)
  useEffect(() => () => previewAudio.current?.pause(), [])

  function playClip(block, url) {
    renderedVideoRef.current?.pause()
    setVideoPlayback(null)
    fullAudioRef.current?.pause()
    previewAudio.current?.pause()
    const audio = new Audio(url)
    previewAudio.current = audio
    const sync = () => {
      if (previewAudio.current !== audio) return
      setClipPlayback({ id: block.id, offset: audio.currentTime, text: block.tamil_text })
    }
    const finish = () => {
      if (previewAudio.current !== audio) return
      previewAudio.current = null
      setClipPlayback(null)
      setPlaying(null)
    }
    audio.ontimeupdate = sync
    audio.onended = finish
    audio.onerror = finish
    sync()
    setPlaying(block.id)
    return audio.play().catch(error => { finish(); throw error })
  }

  const voiceSignature = block => JSON.stringify([
    block.id, block.tamil_text, block.speaker, block.gender, block.emotion, block.pitch, block.speed,
    block.engine || defaultVoiceEngine, block.ref_audio_path, block.ref_text,
  ])

  async function preview(block, generateOnly = false) {
    if (playing === block.id && previewAudio.current) {
      previewAudio.current.pause()
      previewAudio.current = null
      setPlaying(null)
      setClipPlayback(null)
      if (!generateOnly) return
    }
    if (!block.tamil_text?.trim()) return setError('Add a Tamil translation before playing a voice sample.')
    previewAudio.current?.pause()
    setClipPlayback(null)
    setPlaying(null)
    setError(''); setBusy(`preview-${block.id}`)
    try {
      const response = await fetch(`${API}/api/preview-voice`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text: block.tamil_text, speaker: block.speaker, gender: block.gender || (block.speaker === 'Female' ? 'female' : 'male'), emotion: normalizeEmotion(block.emotion), pitch: `${signed(block.pitch)}Hz`, rate: `${signed(block.speed)}%`, engine: normalizeVoiceEngine(block.engine || defaultVoiceEngine), ref_audio_path: block.ref_audio_path || null, ref_text: block.ref_text || null }) })
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Voice preview failed.')
      setGeneratedPreview({ signature: voiceSignature(block), url: data.audio_url, duration: Number(data.duration || 0) })
      if (generateOnly) toast('Selected voice ready to play')
      else await playClip(block, data.audio_url)
    } catch (err) { previewAudio.current = null; setPlaying(null); setClipPlayback(null); setVoiceControlError(err.message || 'Could not generate the voice sample.'); setError(err.message || 'Could not generate the voice sample.') }
    finally { setBusy('') }
  }

  async function cancelRender() {
    setCancelBusy(true)
    try {
      const response = await fetch(`${API}/api/render-cancel`, { method: 'POST' })
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Could not cancel the render.')
      if (data.cancel_requested) setRenderStatus(current => ({ ...current, cancel_requested: true }))
    } catch (err) { setRenderError(err.message) }
    finally { setCancelBusy(false) }
  }

  async function generate() {
    if (coverBusy) return setError('Wait for the cover image to finish uploading.')
    if (busy || !blocks.length) return
    const unresolvedCount = blocks.filter(block => (block.original_text || block.text || block.tamil_text || '').trim() && block.narration_approved !== true).length
    if (exportPurpose === 'reviewed_final' && unresolvedCount) {
      return setRenderError('Final export needs narration review. Compare each flagged line with its source and approve it, or use Draft export for a preview.')
    }
    if (exportPurpose === 'draft_preview' && unresolvedCount && !window.confirm(`Draft Preview will export ${unresolvedCount} unreviewed narration ${unresolvedCount === 1 ? 'line' : 'lines'}. Continue?`)) return
    setError(''); setRenderError(''); setRenderOutcome(''); setRenderStatus(null); setBusy('render')
    try {
      const response = await fetch(`${API}/api/render`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ pacing_preset: pacingPreset, dialogue_gap_ms: dialogueGapMs, scene_transition_ms: sceneTransitionMs, default_voice_engine: normalizeVoiceEngine(defaultVoiceEngine), blocks: blocks.map(({ pitch, speed, ...block }) => ({ ...block, engine: normalizeVoiceEngine(block.engine || defaultVoiceEngine), emotion: normalizeEmotion(block.emotion), pitch: `${signed(pitch)}Hz`, rate: `${signed(speed)}%` })), mode, aspect_ratio: ratio, cover_path: mode === 'book' && coverPath ? coverPath : null, cover_only: mode === 'book' && coverOnly, full_voice_path: mode === 'book' && coverOnly && fullVoicePath ? fullVoicePath : null, full_voice_cues: mode === 'book' && coverOnly ? trackCues.filter(cue => cue.audio_path) : null, burned_subtitles: mode === 'book' && coverOnly ? burnSubtitles : true, output_name: projectId ? `kadhai-${projectId}` : 'kadhai-studio', draft: exportResolution === 'draft', export_purpose: exportPurpose, editor_mode: editorMode, subtitle_size: subtitleSize, subtitle_color: subtitleColor, style_preset: stylePreset, silent_duration: stylePreset === 'tamil_recap' ? 1.0 : silentDuration, music_mood: musicMood, music_volume: musicVolume, include_silent_panels: mode === 'manhwa' ? includeSilentPanels : false, workspace_dir: workspaceDir.trim() || null }) })
      const data = await response.json()
      if (!response.ok) {
        const detail = data.detail || 'Video rendering failed.'
        if (/cancel/i.test(detail)) throw Object.assign(new Error(detail), { cancelled: true })
        throw new Error(detail)
      }
      setVideoUrl(data.video_url); setAudioUrl(data.audio_url); setSrtUrl(data.srt_url || ''); setVttUrl(data.vtt_url || ''); setRenderOutcome('Render complete'); toast('Your Tamil dub is ready to preview and download')
    } catch (err) {
      if (err.cancelled || /cancel/i.test(err.message || '')) { setRenderOutcome('Render cancelled'); toast('Render cancelled') }
      else setRenderError(err.message || 'Rendering failed. Check that the local backend and FFmpeg are available.')
    }
    finally { setBusy('') }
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

  function changeMode(next) { setMode(next); setScriptView(next === 'book' ? 'single' : 'rows'); setFileList([]); setError(''); setIncludeSilentPanels(next === 'manhwa'); setCoverOnly(next === 'book'); setBurnSubtitles(false); setVideoUrl(''); setAudioUrl(''); setSrtUrl(''); setVttUrl(''); setTotalPages(0); setStartPage(''); setEndPage(''); setBookPage(1); setPageJump(''); setBookScriptLayout('page') }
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
  async function toggleLowMemory() {
    setError('')
    const next = !Boolean(resourceStatus?.low_memory_mode)
    try {
      const response = await fetch(`${API}/api/resource-mode`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ low_memory: next }) })
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Could not change memory mode.')
      setResourceStatus(prev => ({ ...(prev || {}), low_memory_mode: Boolean(data.low_memory_mode) }))
      toast(data.low_memory_mode ? 'Low-memory mode on: fewer workers, smaller batches' : 'Low-memory mode off: full speed')
    } catch (err) { setError(err.message || 'Could not change memory mode.') }
  }
  const totalWords = blocks.reduce((sum, block) => sum + (block.original_text || '').trim().split(/\s+/).filter(Boolean).length, 0)
  const panelOptions = panels.length ? panels : Array.from(new Map(blocks.filter(block => block.image_path).map(block => [block.image_path, { index: Number(block.panel_index) || 0, image_path: block.image_path, preview_url: block.panel_preview_url }])).values()).sort((a, b) => a.index - b.index)
  const silentLineCount = blocks.filter(isSilentBlock).length
  const sourceScriptText = continuousBook ? buildContinuousText(blocks, 'original_text') : buildScriptText(blocks, 'original_text', showSilentLines)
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

  function splitSelected(selected) {
    const current = blocksRef.current
    const block = selected || current.find(item => item.id === activeId)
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
    if (bookPageView && scriptView === 'single') goToBookPage(blockPageNumber(block, blocks.findIndex(item => item.id === block.id)))
    window.requestAnimationFrame(() => document.getElementById(`script-row-${block.id}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' }))
  }

  function stepDuration(block, delta) {
    commitBlocks(current => current.map(item => item.id === block.id ? { ...item, custom_duration: Math.max(0.4, Math.round((effectiveDuration(item) + delta) * 10) / 10) } : item), delta > 0 ? 'Segment lengthened by 0.2s' : 'Segment shortened by 0.2s')
  }

  function startDurationDrag(event, block, duration, pxPerSec) {
    event.stopPropagation(); event.preventDefault()
    setActiveId(block.id)
    const snapshot = blocksRef.current
    const startX = event.clientX
    let changed = false
    const move = moveEvent => {
      const next = Math.max(0.4, Math.round((duration + (moveEvent.clientX - startX) / pxPerSec) * 10) / 10)
      if (next === duration && !changed) return
      changed = true
      const updated = blocksRef.current.map(item => item.id === block.id ? { ...item, custom_duration: next } : item)
      blocksRef.current = updated
      setBlocks(updated)
    }
    const up = () => {
      window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); window.removeEventListener('pointercancel', up)
      if (changed) { undoRef.current = [...undoRef.current.slice(-49), snapshot]; redoRef.current = []; syncHistory() }
    }
    window.addEventListener('pointermove', move)
    window.addEventListener('pointerup', up)
    window.addEventListener('pointercancel', up)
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
    if (singleDirty) return setError('Apply or discard the narration draft in the script editor before saving.')
    setError(''); setSaveBusy(true)
    try {
      const response = await fetch(`${API}/api/projects/save`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: projectId || undefined, title: projectTitle.trim() || 'Untitled project', mode, editor_mode: editorMode, narration_style: narrationStyle, source: chapterUrl.trim() || fileList[0]?.name || savedSource, blocks: toApiBlocks(), story_memory: storyMemoryPayload(), outputs: { mp4_url: videoUrl || null, mp3_url: audioUrl || null, srt_url: srtUrl || null, vtt_url: vttUrl || null, full_voice_url: fullVoiceUrl || null, cover_path: coverPath || null, cover_url: coverPreview || null }, ...wsBody() }) })
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Could not save the project.')
      setProjectId(data.project.id); setProjectTitle(data.project.title)
      toast(`Project saved: ${data.project.title}`)
      loadProjects()
    } catch (err) { setError(err.message || 'Could not save the project.') }
    finally { setSaveBusy(false) }
  }

  async function openProject(id, destination) {
    if (singleDirty) return setError('Apply or discard the narration draft before opening another project.')
    setProjectsBusy(id); setError('')
    try {
      const response = await fetch(`${API}/api/projects/${encodeURIComponent(id)}${wsQuery}`)
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Could not open the project.')
      const project = data.project
      const next = fromProjectBlocks(project.blocks)
      setProjectId(project.id); setProjectTitle(project.title || 'Untitled project')
      setStoryMemory(memoryDraft(project.story_memory || {}))
      setSavedSource(project.source || ''); setFileList([]); setChapterUrl('')
      setRenderOutcome(''); setRenderError('')
      setMode(project.mode === 'book' ? 'book' : 'manhwa')
      setScriptView(project.mode === 'book' ? 'single' : 'rows')
      setCoverOnly(project.mode === 'book')
      setEditorMode(project.editor_mode === 'manual' ? 'manual' : 'auto')
      setNarrationStyle(project.narration_style || 'natural_tanglish')
      setDefaultVoiceEngine(dominantVoiceEngine(next))
      setBlocks(next); clearHistory(); setSingleDirty(false); setActiveId(next[0]?.id ?? 1)
      setVideoUrl(project.outputs?.mp4_url || ''); setAudioUrl(project.outputs?.mp3_url || ''); setSrtUrl(project.outputs?.srt_url || ''); setVttUrl(project.outputs?.vtt_url || '')
      setFullVoiceUrl(project.outputs?.full_voice_url || '')
      setFullVoicePath(project.full_voice_path || '')
      setFullVoiceDuration(Number(project.full_voice_duration || 0))
      setFullPlayback({ time: 0, total: 0, playing: false })
      setClipPlayback(null); previewAudio.current?.pause(); previewAudio.current = null; setPlaying(null)
      setTrackCues(voiceTrackCues(next, explicitPageNumber, project.full_voice_cues || [])); setGeneratedPreview(null)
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
      if (destination) window.requestAnimationFrame(() => document.getElementById(destination)?.scrollIntoView({ behavior: 'smooth' }))
    } catch (err) { setError(err.message || 'Could not open the project.') }
    finally { setProjectsBusy('') }
  }

  async function deleteProject(id) {
    setProjectsBusy(id)
    try {
      const response = await fetch(`${API}/api/projects/${encodeURIComponent(id)}${wsQuery}`, { method: 'DELETE' })
      if (!response.ok) throw new Error((await response.json()).detail || 'Could not delete the project.')
      setProjects(current => current.filter(item => item.id !== id))
      if (projectId === id) { setProjectId(''); setSavedSource(''); setStoryMemory(memoryDraft()) }
      toast('Project deleted')
    } catch (err) { setError(err.message || 'Could not delete the project.') }
    finally { setProjectsBusy('') }
  }

  const voiceStatusQuery = projectId ? `?${new URLSearchParams({ ...wsBody(), project_id: projectId })}` : ''
  voiceAudioScope.current = `${workspaceDir}|${projectId}`
  useEffect(() => {
    setVoiceJob(null)
    setVoiceControlError('')
  }, [voiceStatusQuery])
  useEffect(() => {
    if (!voiceStatusQuery) return
    const controller = new AbortController()
    let timer
    async function poll() {
      try {
        const response = await fetch(`${API}/api/generate-full-voice/status${voiceStatusQuery}`, { signal: controller.signal })
        if (!response.ok) throw new Error('Could not read voice job status.')
        const state = await response.json()
        if (controller.signal.aborted) return
        setVoiceJob(state)
      } catch {
        if (controller.signal.aborted) return
      }
      timer = window.setTimeout(poll, 1200)
    }
    poll()
    return () => { controller.abort(); window.clearTimeout(timer) }
  }, [voiceStatusQuery])

  function applyVoiceResult(data) {
    if (data.full_voice_url) {
      setFullVoiceUrl(data.full_voice_url)
      setFullVoicePath(data.full_voice_path || '')
      setFullVoiceDuration(Number(data.total_duration || 0))
      setFullPlayback({ time: 0, total: 0, playing: false })
      if (fullAudioRef.current && data.full_voice_url === fullVoiceUrl) fullAudioRef.current.load()
      setTrackCues(voiceTrackCues(data.blocks || data.lines || [], explicitPageNumber, data.full_voice_cues || []))
    }
    if (data.project_id) setProjectId(data.project_id)
    const byId = new Map((data.lines || []).map(line => [String(line.id), line]))
    setBlocks(current => current.map(block => {
      const line = byId.get(String(block.id))
      return line ? { ...block, audio_url: line.audio_url, audio_path: line.audio_path, duration: line.duration } : block
    }))
    if (data.job) setVoiceJob({ active: false, resumable: false, job: data.job })
  }

  async function generateFullVoice() {
    if (!blocks.length || fullVoiceBusy || voiceJob?.active) return
    setError(''); setVoiceControlError(''); setFullVoiceBusy(true)
    try {
      const id = projectId || await persistProjectBlocks(blocksRef.current)
      if (!id) throw new Error('Could not save the project before starting voice generation.')
      const response = await fetch(`${API}/api/generate-full-voice`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ title: projectTitle.trim() || 'Untitled project', mode, editor_mode: editorMode, default_voice_engine: normalizeVoiceEngine(defaultVoiceEngine), blocks: toApiBlocks(), ...storyRequest(), project_id: id, ...wsBody() }) })
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail?.message || data.detail || 'Could not generate the full voice track.')
      if (voiceAudioScope.current !== `${workspaceDir}|${id}`) return
      applyVoiceResult(data)
      toast(`Full voice track ready (${data.count} lines)`)
      loadProjects()
    } catch (err) { setVoiceControlError(err.message) }
    finally { setFullVoiceBusy(false) }
  }

  async function controlVoiceJob(action) {
    if (!projectId || voiceControlPending) return
    const scope = voiceAudioScope.current
    setVoiceControlPending(true); setVoiceControlError('')
    try {
      const response = await fetch(`${API}/api/generate-full-voice/${action}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ...wsBody(), project_id: projectId }) })
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail?.message || data.detail || 'Voice job control failed.')
      if (scope !== voiceAudioScope.current) return
      if (data.active) setVoiceJob({ active: true, job: data.job })
      else if (data.lines) applyVoiceResult(data)
    } catch (err) {
      if (scope === voiceAudioScope.current) setVoiceControlError(err.message || 'Voice job control failed.')
    } finally { setVoiceControlPending(false) }
  }

  async function generatePageVoice(block = currentPageBlock) {
    if (!block) return setError('Extract a book page first.')
    if (!String(block.tamil_text || '').trim()) return setError('Add a Tamil translation for this page before generating voice.')
    if (fullVoiceBusy || voiceJob?.active || busy) return
    setError(''); setBusy('page-voice')
    try {
      const pageNumber = blockPageNumber(block, blocksRef.current.findIndex(item => item.id === block.id))
      const response = await fetch(`${API}/api/generate-page-voice`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ page_number: pageNumber, title: projectTitle.trim() || 'Untitled project', mode, editor_mode: editorMode, default_voice_engine: normalizeVoiceEngine(defaultVoiceEngine), blocks: toApiBlocks(), ...storyRequest(), ...wsBody() }) })
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Could not generate voice for this page.')
      applyVoiceResult(data)
      toast(`Page ${pageNumber} voice ready${data.full_voice_url ? ' · full audio updated' : ''}`)
      loadProjects()
    } catch (err) { setError(err.message || 'Could not generate voice for this page.') }
    finally { setBusy('') }
  }
  const gpu = systemStatus?.gpu
  const ram = systemStatus?.ram
  const gpuLabel = !systemStatus ? 'Checking GPU…' : gpu?.cuda_available ? `${String(gpu.name || 'GPU').replace(/^NVIDIA\s+/i, '').replace(/^GeForce\s+/i, '')} VRAM · ${Number(gpu.used_gb || 0).toFixed(1)} / ${Number(gpu.total_gb || 4).toFixed(0)} GB` : 'CPU mode (no CUDA GPU)'
  const ramLabel = !systemStatus ? 'Checking RAM…' : `RAM · ${Number(ram?.used_gb || 0).toFixed(1)} / ${Number(ram?.total_gb || 16).toFixed(0)} GB`
  const resourceWarnings = resourceStatus?.warnings || []
  const resourcesCritical = resourceWarnings.some(w => /critically|critical/i.test(w))
  const resourcesLow = resourceWarnings.some(w => /low/i.test(w))

  const scriptVoiceSettings = (block, selector) => (
    <VoiceSettings
      block={block}
      characters={characters}
      roles={VOICE_ROLES}
      engines={CHARACTER_ENGINES}
      genders={VOICE_GENDERS}
      emotions={EMOTIONS}
      engine={normalizeVoiceEngine(block.engine || defaultVoiceEngine)}
      emotion={normalizeEmotion(block.emotion)}
      onSpeaker={value => assignSpeaker(block.id, value)}
      onEngine={value => changeBlockEngine(block.id, value)}
      onField={(key, value) => setBlock(block.id, key, value)}
      onPreview={() => preview(block)}
      previewing={busy === `preview-${block.id}`}
      playing={playing === block.id}
      disabled={Boolean(busy)}
    >{selector}</VoiceSettings>
  )
  const voiceBlock = blocks.find(block => block.id === activeId) || blocks[0]
  const reviewBlocks = scriptView === 'single' && !bookPageView ? blocks.filter(hasTranslationWarning) : []
  const timelineBlock = bookPageView && scriptView === 'single' ? currentPageBlock : voiceBlock
  const selectedVoice = timelineBlock && generatedPreview?.signature === voiceSignature(timelineBlock) ? generatedPreview : null
  const voiceRunning = fullVoiceBusy || Boolean(voiceJob?.active) || voiceControlPending
  let clipStart = 0
  const fullTrackCues = fullVoiceUrl && trackCues.some(cue => cue.audio_path) ? new Map(trackCues.map(cue => [String(cue.id), cue])) : null
  const timelineClips = blocks.map((block, index) => {
    const generated = Number(generatedPreview?.signature === voiceSignature(block) ? generatedPreview.duration : block.duration) || 0
    const manual = toNumber(block.custom_duration) > 0
    const duration = manual ? effectiveDuration(block) : generated || effectiveDuration(block)
    const label = mode === 'book' ? `Page ${blockPageNumber(block, index)}` : `Panel ${block.panel_index || index + 1} · Line ${index + 1}`
    const measured = fullTrackCues?.get(String(block.id))
    const measuredValid = measured && measured.audio_path === block.audio_path
    const start = measuredValid ? measured.start : clipStart
    const end = measuredValid ? measured.end : start + duration
    const clip = { block, index, start, end, label, manual, generated, duration: end - start }
    clipStart = clip.end
    return clip
  })
  const fullCue = fullPlayback.total > 0 && trackCues.find(cue => fullPlayback.time >= cue.start && fullPlayback.time < cue.end)
  const timelinePlayback = clipPlayback || videoPlayback || {
    ...fullPlayback,
    id: fullCue?.id,
    offset: fullCue ? fullPlayback.time - fullCue.start : 0,
    text: fullCue?.text,
  }
  const syncFullPlayback = event => {
    const audio = event.currentTarget
    setFullPlayback({ time: audio.currentTime, total: Number.isFinite(audio.duration) ? audio.duration : 0, playing: !audio.paused })
    const cue = trackCues.find(item => audio.currentTime >= item.start && audio.currentTime < item.end)
    if (cue && !audio.paused) setActiveId(cue.id)
  }
  const syncVideoPlayback = event => {
    const video = event.currentTarget
    const track = video.textTracks[0]
    const cue = track?.activeCues?.[0]
    const candidates = cue ? blocksRef.current.filter(block => oneLineText(block.tamil_text) === oneLineText(cue.text)) : []
    setVideoPlayback({
      id: candidates.length === 1 ? candidates[0].id : null,
      offset: cue ? Math.max(0, video.currentTime - cue.startTime) : 0,
      text: cue?.text,
      time: video.currentTime,
      total: Number.isFinite(video.duration) ? video.duration : 0,
    })
    if (candidates.length === 1 && !video.paused) setActiveId(candidates[0].id)
  }
  const playFullVoice = () => {
    const audio = fullAudioRef.current
    if (!audio) return
    if (audio.paused) audio.play().catch(error => setVoiceControlError(error.message))
    else audio.pause()
  }
  const playSelectedVoice = () => {
    if (!timelineBlock) return
    if (playing === timelineBlock.id) return preview(timelineBlock)
    const url = selectedVoice?.url || timelineBlock.audio_url
    if (url) playClip(timelineBlock, url).catch(error => setVoiceControlError(error.message))
  }


  return (
    <div className={`min-h-screen bg-[#0b0c10] pl-14 text-zinc-100 ${sidebarOpen ? 'lg:pl-56' : ''}`}>
      <aside className={`fixed left-0 top-0 z-30 ${sidebarOpen ? 'w-56' : 'w-14'} h-screen shrink-0 border-r border-white/[.07] bg-[#0b0c10] transition-all duration-200`}>
        <div className="flex h-[68px] items-center justify-between px-3">
          {sidebarOpen && <span className="text-xs font-semibold uppercase tracking-[.18em] text-zinc-500">Studio</span>}
          <button onClick={() => setSidebarOpen(v => !v)} className="grid h-8 w-8 place-items-center rounded-lg border border-white/[.08] text-zinc-400 hover:text-white" aria-label="Toggle sidebar"><ChevronLeft size={14} className={sidebarOpen ? '' : 'rotate-180'} /></button>
        </div>
        <nav aria-label="Studio navigation" className="space-y-1 px-2">
          {[
            ['Dashboard', AudioLines, () => window.scrollTo({ top: 0, behavior: 'smooth' })],
            ['Book Studio', BookOpen, () => { changeMode('book'); window.scrollTo(0, 0) }],
            ['Manhwa Studio', FileImage, () => { changeMode('manhwa'); window.scrollTo(0, 0) }],
            ['Voice Studio', Mic2, () => document.getElementById('voice-studio')?.scrollIntoView({ behavior: 'smooth' })],
            ['Project Library', FolderKanban, () => { setProjectsOpen(true); loadProjects() }],
            ['Settings', Settings2, () => document.getElementById('export-studio')?.scrollIntoView({ behavior: 'smooth' })],
          ].map(([label, Icon, action]) => (
            <button key={label} aria-label={label} title={label} disabled={!!busy && (label === 'Book Studio' || label === 'Manhwa Studio')} onClick={() => {
              if (!window.matchMedia('(min-width: 1024px)').matches) setSidebarOpen(false)
              action()
            }} className="flex min-h-9 w-full items-center gap-2 rounded-lg px-2 py-2 text-left text-xs text-zinc-300 hover:bg-white/[.06] hover:text-white"><Icon size={16} className="shrink-0" aria-hidden="true" />{sidebarOpen && label}</button>
          ))}
        </nav>
      </aside>
      <header className="sticky top-0 z-20 flex min-h-[68px] flex-wrap items-center justify-between gap-2 border-b border-white/[.07] bg-[#0b0c10]/90 px-3 py-2 backdrop-blur-xl md:px-6">
        <div className="flex items-center gap-3">
          <div className="grid h-9 w-9 place-items-center rounded-xl bg-[#b7f34a] text-[#171b0f]"><AudioLines size={19} strokeWidth={2.5} /></div>
          <div className="leading-tight"><div className="font-[Manrope] text-[15px] font-extrabold tracking-[-.04em]">kadhai<span className="text-[#b7f34a]">.</span></div><div className="mt-1 text-[9px] font-semibold uppercase tracking-[.2em] text-zinc-500">Tamil story studio</div></div>
          <span className="ml-3 hidden h-5 w-px bg-white/10 sm:block" /><span className="hidden max-w-[160px] truncate text-xs text-zinc-500 sm:block">{projectTitle}</span>
        </div>
        <div className="flex min-w-0 flex-wrap items-center gap-2 sm:gap-3">
          <span title="System RAM usage from /api/system-status" className="hidden items-center gap-1.5 rounded-full border border-white/[.08] bg-white/[.03] px-2.5 py-1.5 text-[10px] font-medium text-zinc-400 sm:flex"><Cpu size={12} />{ramLabel}</span>
          <span title="GPU and VRAM usage from /api/system-status" className={`hidden items-center gap-1.5 rounded-full border px-2.5 py-1.5 text-[10px] font-medium sm:flex ${gpu?.cuda_available ? 'border-[#64c9db]/25 bg-[#64c9db]/[.07] text-[#8bdfeb]' : 'border-white/[.08] bg-white/[.03] text-zinc-400'}`}><Zap size={12} />{gpuLabel}</span>
          <button onClick={freeMemory} disabled={freeBusy} title="Unload cached models and free RAM and VRAM" className="hidden h-7 items-center gap-1.5 rounded-full border border-white/[.09] bg-white/[.03] px-2.5 text-[10px] font-semibold text-zinc-300 transition hover:bg-white/[.08] disabled:opacity-50 sm:flex">{freeBusy ? <LoaderCircle size={11} className="animate-spin" /> : <RotateCcw size={11} />} Free Memory</button>
          <button onClick={toggleLowMemory} title="Low-memory mode: fewer workers, smaller batches, and local models unloaded between steps" className={`hidden h-7 items-center gap-1.5 rounded-full border px-2.5 text-[10px] font-semibold transition sm:flex ${resourceStatus?.low_memory_mode ? 'border-[#b7f34a]/40 bg-[#b7f34a]/[.10] text-[#b7f34a]' : 'border-white/[.09] bg-white/[.03] text-zinc-300 hover:bg-white/[.08]'}`}><SlidersHorizontal size={11} /> Low Memory {resourceStatus?.low_memory_mode ? 'On' : 'Off'}</button>
          <div className="hidden items-center rounded-full border border-white/[.08] bg-[#111217] p-0.5 text-[9px] font-semibold sm:flex" role="group" aria-label="Engine mode">
            <button onClick={() => setEngineMode('online')} title="Fast online translation; the selected voice engine is kept" className={`flex items-center gap-1 rounded-full px-2 py-1 transition ${engineMode === 'online' ? 'bg-[#b7f34a] text-[#14180e]' : 'text-zinc-400 hover:text-zinc-200'}`}><Wifi size={10} /> Fast Online</button>
            <button onClick={() => setEngineMode('offline')} title="Translate with configured loopback Ollama or cached local models" className={`flex items-center gap-1 rounded-full px-2 py-1 transition ${engineMode === 'offline' ? 'bg-[#b7f34a] text-[#14180e]' : 'text-zinc-400 hover:text-zinc-200'}`}><WifiOff size={10} /> Local Offline</button>
          </div>
          <label className="text-[10px] text-zinc-300">Narration style <select aria-label="Narration style" value={narrationStyle} onChange={event => setNarrationStyle(event.target.value)} className="ml-1 rounded border border-white/10 bg-[#111217] p-1 text-zinc-100"><option value="faithful_tamil">Faithful Tamil</option><option value="natural_tanglish">Natural Tanglish</option><option value="cinematic_storytelling">Cinematic storytelling</option></select></label>
          <span title={translationStatus?.capability || 'Translation provider status'} className="hidden max-w-[280px] truncate rounded-full border border-white/[.08] bg-white/[.03] px-2.5 py-1.5 text-[10px] text-zinc-400 lg:inline">Translation: {translationStatus?.configured_provider ? `${translationStatus.configured_provider}/${translationStatus.configured_model || 'model'}` : 'optional LLM not configured'} · {translationStatus?.offline_opus_cached ? 'OPUS cached' : 'offline OPUS unavailable'} · Google → fallback</span>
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

        <section className="mb-5 grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1.04fr)_minmax(0,1.96fr)]">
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
            {error && <div className="mt-3 rounded-lg border border-red-400/15 bg-red-400/[.05] px-3 py-2 text-[10px] leading-4 text-red-300"><p>{error}</p>{mode === 'manhwa' && /missing or incomplete story panels|missing or corrupt panels/i.test(error) && <button type="button" onClick={extract} disabled={!!busy} className="mt-2 rounded border border-red-300/30 px-2 py-1 font-semibold disabled:opacity-50">Retry missing panels</button>}</div>}
            <div className="mt-4 flex gap-2"><button onClick={extract} disabled={!!busy || resourcesCritical} className="flex h-10 flex-1 items-center justify-center gap-2 rounded-lg bg-[#b7f34a] text-xs font-bold text-[#14180e] transition hover:bg-[#c8ff62] disabled:cursor-wait disabled:opacity-65">{busy === 'extract' ? <><LoaderCircle size={15} className="animate-spin" />Reading your story...</> : <><WandSparkles size={15} />Extract script</>}</button>{busy === 'extract' && mode === 'manhwa' && <button onClick={cancelOcr} className="flex h-10 items-center justify-center gap-1.5 rounded-lg border border-red-300/25 bg-red-300/[.08] px-3 text-xs font-semibold text-red-200 transition hover:bg-red-300/[.15]"><X size={13} />Cancel OCR</button>}</div>
            <p className="mt-3 text-center text-[9px] text-zinc-600">Your files stay on this device. Processing runs locally.</p>
          </div>

          <div id="script-editor" className="min-w-0 overflow-hidden rounded-2xl border border-white/[.075] bg-[#111217]">
            <div className="space-y-3 border-b border-white/10 px-4 py-4 sm:px-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-base font-semibold">Script editor</h2>
                <span className="text-xs text-zinc-400">{blocks.length} lines ? {totalWords} words</span>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <div role="group" aria-label="Script view" className="flex flex-wrap gap-1">
                  <button className={editorButton} aria-pressed={scriptView === 'rows'} onClick={() => setScriptView('rows')}>Cards / Rows</button>
                  <button className={editorButton} aria-pressed={scriptView === 'single'} onClick={() => setScriptView('single')}>Single-Page Script</button>
                </div>
                <div role="group" aria-label="Editor mode" className="flex gap-1">
                  <button className={editorButton} aria-pressed={editorMode === 'auto'} onClick={() => setEditorMode('auto')}>Auto</button>
                  <button className={editorButton} aria-pressed={editorMode === 'manual'} onClick={() => setEditorMode('manual')}>Manual</button>
                </div>
                {!(scriptView === 'rows' && editorMode === 'manual') && <div role="group" aria-label="Edit history" className="flex gap-1">
                  <button className={editorButton} onClick={undo} disabled={!undoRef.current.length}><Undo2 size={14} /> Undo</button>
                  <button className={editorButton} onClick={redo} disabled={!redoRef.current.length}><Redo2 size={14} /> Redo</button>
                </div>}
              </div>
              <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Script actions">
                <button className={editorButton} onClick={copyExternalScript} disabled={!blocks.length}><Copy size={14} /> Copy English + IDs</button>
                <button className={editorButton} onClick={copyTranslationPrompt} disabled={!blocks.length}><Copy size={14} /> Copy Tanglish prompt</button>
                <button className={editorButton} onClick={() => setImportPreview({ entries: [], valid: [], invalid: [] })}><Upload size={14} /> Import Tanglish</button>
                <button className={editorButton} onClick={() => translateBlocks(50)} disabled={!!busy || !blocks.length}>{busy === 'translate-top' ? <LoaderCircle size={14} className="animate-spin" /> : <Zap size={14} />} Translate First 50</button>
                {scriptView === 'rows' && <button className={editorButton} onClick={() => translateBlocks(0)} disabled={!!busy || !blocks.length}>{busy === 'translate' ? <LoaderCircle size={14} className="animate-spin" /> : <Sparkles size={14} />} Translate All</button>}
                <button className={editorButton} onClick={() => {
                  const id = Math.max(0, ...blocks.map(block => Number(block.id) || 0)) + 1
                  commitBlocks(current => [...current, { id, original_text: '', tamil_text: '', speaker: 'Narrator', emotion: 'Neutral', pitch: 0, speed: 0 }])
                  setActiveId(id)
                }}><Plus size={14} /> Add Line</button>
              </div>
              <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Default voice engine">
                <span className="mr-1 text-xs text-zinc-300">Default engine</span>
                {DEFAULT_VOICE_ENGINES.map(engine => <button key={engine.key} className={editorButton} onClick={() => applyDefaultEngine(engine.key)} aria-pressed={normalizeVoiceEngine(defaultVoiceEngine) === engine.key}>{engine.label}</button>)}
                <button className={editorButton} onClick={() => applyDefaultEngine(normalizeVoiceEngine(defaultVoiceEngine))}>Apply to All</button>
              </div>
            </div>
            {importPreview && <div className="border-b border-[#9f8bff]/25 bg-[#9f8bff]/[.06] px-4 py-4 sm:px-5" role="dialog" aria-label="Import Tanglish narration">
              <div className="mb-2 flex items-center justify-between gap-2"><h3 className="text-sm font-semibold text-zinc-100">Import corrected Tanglish narration</h3><button className={editorButton} onClick={() => { setImportPreview(null); setImportDraft('') }}>Close</button></div>
              {!importPreview.entries.length && <textarea aria-label="Tanglish import" value={importDraft} onChange={event => setImportDraft(event.target.value)} placeholder="[L0001 | P001] Tamil narration..." className="min-h-32 w-full rounded-lg border border-white/10 bg-[#0b0c10] p-3 text-sm text-zinc-100" />}
              {!importPreview.entries.length && <button className={`${editorButton} mt-2`} onClick={previewImport} disabled={!importDraft.trim()}>Preview import</button>}
              {!!importPreview.entries.length && <>
                <div className="max-h-56 space-y-1 overflow-auto rounded-lg border border-white/10 bg-[#0b0c10] p-3 text-xs">{importPreview.entries.map((entry, index) => <div key={`${entry.id || 'invalid'}-${index}`} className={entry.error ? 'text-amber-300' : 'text-zinc-200'}>{entry.id ? `[L${String(entry.id).padStart(4, '0')}] ` : ''}{entry.text || entry.raw}{entry.error ? ` · ${entry.error}` : ''}</div>)}</div>
                <div className="mt-2 flex flex-wrap items-center gap-2"><span className="text-xs text-zinc-400">{importPreview.valid.length} ready · {importPreview.invalid.length} invalid</span><button className={editorButton} onClick={applyImport} disabled={!importPreview.valid.length}>Apply valid lines</button><button className={editorButton} onClick={() => { setImportPreview(null); setImportDraft('') }}>Cancel</button></div>
              </>}
            </div>}
            <div className="flex flex-wrap items-center gap-2 border-b border-white/[.06] bg-[#0f1014] px-4 py-2.5 sm:px-5">
              <span className="mr-1 text-[9px] font-semibold uppercase tracking-[.16em] text-zinc-600">Bulk assign voice</span>
              <button onClick={() => bulkVoice('narrator')} disabled={!blocks.length || !!busy} className="flex h-7 items-center gap-1.5 rounded-md border border-white/[.09] bg-white/[.03] px-2.5 text-[10px] font-semibold text-zinc-300 transition hover:border-white/20 hover:text-white disabled:opacity-40"><Mic2 size={11} /> Set all Narrator</button>
              <button onClick={() => bulkVoice('female')} disabled={!blocks.length || !!busy} className="flex h-7 items-center gap-1.5 rounded-md border border-white/[.09] bg-white/[.03] px-2.5 text-[10px] font-semibold text-zinc-300 transition hover:border-white/20 hover:text-white disabled:opacity-40"><Sparkles size={11} /> Auto-tag quotes as Female</button>
              <button onClick={() => bulkVoice('reset')} disabled={!blocks.length || !!busy} className="flex h-7 items-center gap-1.5 rounded-md border border-white/[.09] bg-white/[.03] px-2.5 text-[10px] font-semibold text-zinc-400 transition hover:border-white/20 hover:text-white disabled:opacity-40"><X size={11} /> Reset</button>
            </div>
            {projectId && blocks.some(needsTranslation) && <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/10 p-3 text-sm">
              <span>{blocks.filter(needsTranslation).length} lines need translation</span>
              <button type="button" className={editorButton} disabled={!!busy || voiceRunning || resourcesCritical} onClick={() => translateBlocks(0, true)}>Resume unfinished translation</button>
            </div>}
            {timelineClips.length > 0 && <VoiceTimeline clips={timelineClips} activeId={timelineBlock?.id} onSelect={selectTimelineBlock}
              onMove={moveBlock} onResizeStart={startDurationDrag} playback={timelinePlayback}
              onSeek={!clipPlayback && !videoPlayback && fullPlayback.total > 0 && fullVoiceUrl ? time => { if (fullAudioRef.current) fullAudioRef.current.currentTime = time } : undefined}>
              {editorMode === 'manual' && timelineBlock && <ManualStage block={timelineBlock} index={blocks.indexOf(timelineBlock)} total={blocks.length}
                playing={playing} busy={busy} onPlay={preview} onTrim={stepDuration} onSplit={() => splitSelected(timelineBlock)}
                onDeleteSilent={deleteSilentBeat} onUndo={undo} onRedo={redo} canUndo={undoRef.current.length > 0}
                canRedo={redoRef.current.length > 0} subtitleColor={subtitleColor} subtitleSize={subtitleSize} ratio={ratio} hasSilent={blocks.some(isSilentBlock)} />}
            </VoiceTimeline>}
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
                    <nav aria-label="Book page navigation" className="mb-3 flex flex-wrap items-center gap-2 rounded-xl border border-[#b7f34a]/15 bg-[#b7f34a]/[.035] px-3 py-2">
                      <span className="rounded-full border border-[#b7f34a]/30 bg-[#b7f34a]/[.10] px-2.5 py-1 font-mono text-[10px] font-semibold text-[#b7f34a]">Page {currentPageNumber || '—'} / {totalPages || bookPageEntries.length || '—'}</span>
                      <button onClick={() => goToBookPage(bookPageEntries[currentBookPageIndex - 1]?.pageNumber)} disabled={!hasPrevBookPage} className="flex h-7 items-center gap-1 rounded-md border border-white/[.09] bg-white/[.03] px-2 text-[10px] font-semibold text-zinc-300 transition hover:bg-white/[.08] disabled:opacity-35"><ChevronLeft size={12} /> Prev Page</button>
                      <button onClick={() => goToBookPage(bookPageEntries[currentBookPageIndex + 1]?.pageNumber)} disabled={!hasNextBookPage} className="flex h-7 items-center gap-1 rounded-md border border-white/[.09] bg-white/[.03] px-2 text-[10px] font-semibold text-zinc-300 transition hover:bg-white/[.08] disabled:opacity-35">Next Page <ChevronRight size={12} /></button>
                      <span className="ml-auto flex items-center gap-1.5">
                        <input aria-label="Jump to page" type="number" min="1" value={pageJump} onChange={e => setPageJump(e.target.value)} onKeyDown={e => { if (e.key === 'Enter') jumpToBookPage() }} placeholder="Page #" className="h-7 w-20 rounded-md border border-white/[.07] bg-[#0b0c10] px-2 text-[10px] text-zinc-200 outline-none placeholder:text-zinc-700 focus:border-white/15" />
                        <button onClick={jumpToBookPage} className="h-7 rounded-md border border-white/[.09] bg-white/[.04] px-2 text-[10px] font-semibold text-zinc-300 transition hover:bg-white/[.08]">Go</button>
                      </span>
                    </nav>
                    <div role="group" aria-label="Page translation and audio" className="mb-3 flex flex-wrap items-center gap-2">
                      <button onClick={translateBookPage} disabled={!!busy || !currentPageBlock} title="Translate only this page into Tamil" className="flex h-8 items-center gap-1.5 rounded-lg border border-[#b7f34a]/25 bg-[#b7f34a]/[.07] px-2.5 text-[10px] font-semibold text-[#b7f34a] transition hover:bg-[#b7f34a]/[.14] disabled:opacity-45">{busy === 'translate-page' ? <LoaderCircle size={12} className="animate-spin" /> : <Sparkles size={12} />} {busy === 'translate-page' ? 'Translating page…' : 'Translate This Page'}</button>
                      <button onClick={() => translateBlocks(0)} disabled={!!busy || !blocks.length} title="Translate every loaded page into Tamil" className="flex h-8 items-center gap-1.5 rounded-lg border border-white/[.09] bg-white/[.03] px-2.5 text-[10px] font-semibold text-zinc-300 transition hover:bg-white/[.08] disabled:opacity-45">{busy === 'translate' ? <LoaderCircle size={12} className="animate-spin" /> : <WandSparkles size={12} />} {busy === 'translate' ? 'Translating all…' : 'Translate All Pages'}</button>
                      <button onClick={() => generatePageVoice()} disabled={!!busy || voiceRunning || !currentPageBlock || !String(currentPageBlock.tamil_text || '').trim()} title="Generate Tamil voice only for this page and refresh the full audio" className="flex h-8 items-center gap-1.5 rounded-lg border border-[#9f8bff]/30 bg-[#9f8bff]/[.10] px-2.5 text-[10px] font-semibold text-[#c4b5fd] transition hover:bg-[#9f8bff]/[.18] disabled:opacity-45">{busy === 'page-voice' ? <LoaderCircle size={12} className="animate-spin" /> : <Mic2 size={12} />} {busy === 'page-voice' ? 'Generating page voice…' : 'Generate Voice for Page'}</button>
                    </div>
                    {currentPageBlock ? (
                      <div className="space-y-3">
                        <TranslationWarning block={currentPageBlock} />
                        <ScriptColumns
                          tall
                          source={currentPageBlock.original_text || ''}
                          narration={currentPageBlock.tamil_text || ''}
                          onNarrationChange={value => setBlock(currentPageBlock.id, 'tamil_text', value)}
                          onCopy={copyScriptText}
                        >
                          <NarrationApproval block={currentPageBlock} onChange={value => setBlock(currentPageBlock.id, 'narration_approved', value)} />
                        </ScriptColumns>
                        {scriptVoiceSettings(currentPageBlock)}
                      </div>
                    ) : (
                      <div className="grid min-h-44 place-items-center rounded-xl border border-dashed border-white/[.08] text-center"><div><FileText size={22} className="mx-auto mb-2 text-zinc-700" /><p className="text-xs text-zinc-400">Extract a book page range to start</p><p className="mt-1 text-[10px] text-zinc-600">Each PDF page becomes one complete script block</p></div></div>
                    )}
                  </>
                ) : (
                  <>
                    <div className="mb-3 flex flex-wrap items-center gap-1.5">
                      <button onClick={translateSingleAll} disabled={!!busy || !blocks.length} title="Translate every line to Tamil and refresh this editor" className="flex h-8 items-center gap-1.5 rounded-lg border border-[#b7f34a]/25 bg-[#b7f34a]/[.07] px-2.5 text-[10px] font-semibold text-[#b7f34a] transition hover:bg-[#b7f34a]/[.14] disabled:opacity-45">{busy === 'translate' ? <LoaderCircle size={12} className="animate-spin" /> : <Sparkles size={12} />} {busy === 'translate' ? 'Translating…' : 'Translate All to Tamil'}</button>
                      <button onClick={applySingleTamil} disabled={!blocks.length || !singleTamil.trim()} title={continuousBook ? 'Write the continuous Tamil script back into every book line' : 'Write each [Lxxxx | Pxxx] line back into its panel line without changing voice, emotion, image or audio'} className="flex h-8 items-center gap-1.5 rounded-lg border border-[#9f8bff]/30 bg-[#9f8bff]/[.10] px-2.5 text-[10px] font-semibold text-[#c4b5fd] transition hover:bg-[#9f8bff]/[.18] disabled:opacity-45"><Check size={12} /> {continuousBook ? 'Apply Tamil to Book' : 'Apply Tamil to Panels'}</button>
                      <button onClick={() => setShowSilentLines(value => !value)} aria-pressed={showSilentLines} title="Include panels with no text in the source script" className={`ml-auto flex h-8 items-center gap-1.5 rounded-lg border px-2.5 text-[10px] font-semibold transition ${showSilentLines ? 'border-[#b7f34a]/30 bg-[#b7f34a]/[.08] text-[#b7f34a]' : 'border-white/[.09] bg-white/[.03] text-zinc-400 hover:text-zinc-200'}`}>{showSilentLines ? 'Hide' : 'Show'} silent panels ({silentLineCount})</button>
                    </div>
                    {singleDirty && <div role="status" className="mb-2 flex flex-wrap items-center gap-2 rounded-lg border border-amber-400/20 p-2 text-xs text-amber-200">
                      <span>Apply your narration draft before saving the project.</span>
                      <button className={editorButton} type="button" onClick={() => { setSingleTamil(translatedScriptText(blocksRef.current)); setSingleDirty(false) }}>Discard draft</button>
                    </div>}
                    {reviewBlocks.length > 0 && (
                      <details className="mb-3 rounded-lg border border-amber-400/20 p-3 text-sm text-amber-200">
                        <summary className="cursor-pointer">{reviewBlocks.length} translation {reviewBlocks.length === 1 ? 'issue' : 'issues'}</summary>
                        <div className="mt-3">
                          {reviewBlocks.map(block => <div key={block.id} className="mb-3">
                            <p className="mb-1 text-xs">Line {blocks.indexOf(block) + 1}</p>
                            <TranslationWarning block={block} />
                            <NarrationApproval block={block} onChange={value => setBlock(block.id, 'narration_approved', value)} />
                          </div>)}
                        </div>
                      </details>
                    )}
                    <div className="space-y-3">
                      <ScriptColumns tall source={sourceScriptText} narration={singleTamil} onCopy={copyScriptText}
                        onNarrationChange={busy === 'translate' || busy === 'translate-top' || busy === 'extract' ? undefined : value => { setSingleTamil(value); setSingleDirty(true) }} />
                      {voiceBlock && scriptVoiceSettings(voiceBlock,
                        <label className="flex items-center gap-2 text-xs text-zinc-300">Line
                          <select className="min-h-9 rounded-md border border-white/10 bg-[#111217] px-2"
                            value={voiceBlock.id} onChange={event => setActiveId(blocks.find(block => String(block.id) === event.target.value).id)}>
                            {blocks.map((block, index) => <option key={block.id} value={block.id}>{index + 1}</option>)}
                          </select>
                        </label>
                      )}
                    </div>
                  </>
                )}
              </div>
            )}

            {scriptView === 'rows' && <div className="studio-scroll max-h-[min(75vh,56rem)] space-y-4 overflow-y-auto p-3 sm:p-5">
              {blocks.map((block, index) => <article key={block.id} id={`script-row-${block.id}`} onClick={() => setActiveId(block.id)} className={`rounded-xl border p-3.5 transition sm:p-4 ${activeId === block.id ? 'border-[#b7f34a]/25 bg-[#17191c]' : 'border-white/[.06] bg-[#0e0f13] hover:border-white/[.11]'}`}>
                <TranslationWarning block={block} />
                <div className={mode === 'manhwa' && block.panel_preview_url ? 'flex items-start gap-3' : ''}>
                {mode === 'manhwa' && block.panel_preview_url && <img src={block.panel_preview_url} alt={`Matched panel for line ${index + 1}`} loading="lazy" onClick={e => e.stopPropagation()} className="h-20 w-14 shrink-0 rounded-lg border border-white/[.08] bg-[#0b0c10] object-cover" />}
                <div className="min-w-0 flex-1">
                <div className="mb-3 flex items-center justify-between gap-2">
                  <h3 className="text-sm font-semibold text-zinc-200">Line {index + 1} {mode === 'manhwa' && <span className="ml-2 text-xs font-normal text-zinc-400">{block.source_kind || 'unclassified bubble'}</span>}</h3>
                  <IconButton title="Remove line" className="h-8 w-8" onClick={event => { event.stopPropagation(); removeBlock(block.id) }}><Minus size={14} /></IconButton>
                </div>
                <div className="space-y-3">
                  {!!block.ocr_review?.length && <p role="status" className="text-xs text-amber-300">{block.ocr_review.join(' ')}</p>}
                  {!!block.translation_attempts?.length && <details className="text-xs text-zinc-400">
                    <summary>Translation providers</summary>
                    <ul>{block.translation_attempts.map(({ provider, status, reason }) => <li key={provider}>{provider} · {status}{reason ? ` · ${reason}` : ''}</li>)}</ul>
                  </details>}
                  <ScriptColumns
                    source={block.original_text || ''}
                    narration={block.tamil_text || ''}
                    onSourceChange={value => setBlock(block.id, 'original_text', value)}
                    onNarrationChange={value => setBlock(block.id, 'tamil_text', value)}
                    onCopy={copyScriptText}
                  >
                    <NarrationApproval block={block} onChange={value => setBlock(block.id, 'narration_approved', value)} />
                  </ScriptColumns>
                  {scriptVoiceSettings(block)}
                </div>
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
            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-white/[.06] px-5 py-3"><button type="button" className={editorButton} onClick={() => { setProjectsOpen(true); loadProjects() }}><Save size={14} /> Open project save</button><button onClick={() => translateBlocks(0)} disabled={!!busy || !blocks.length} className={editorButton}><WandSparkles size={12} /> Translate script</button></div>
          </div>
        </section>

        <section id="voice-studio" aria-labelledby="voice-studio-title" className="mb-5 min-w-0 scroll-mt-28 space-y-3 rounded-2xl border border-white/10 bg-[#111217] p-4 sm:p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 id="voice-studio-title" className="flex items-center gap-2 text-base font-semibold"><Mic2 size={17} className="text-[#c4b5fd]" /> Voice Studio</h2>
            <button type="button" className={editorButton} onClick={() => setDrawerOpen(true)}><Users size={14} /> Character profiles & references</button>
          </div>
          {timelineBlock && scriptVoiceSettings(timelineBlock, <label className="flex items-center gap-2 text-xs text-zinc-300">Active clip
            <select aria-label="Active voice clip" className="min-h-9 max-w-40 rounded border border-white/10 bg-[#111217] px-2"
              value={timelineBlock.id} onChange={event => selectTimelineBlock(blocks.find(block => String(block.id) === event.target.value))}>
              {timelineClips.map(clip => <option key={clip.block.id} value={clip.block.id}>{clip.label}</option>)}
            </select>
          </label>)}
          <div className="flex flex-wrap gap-2" role="group" aria-label="Voice generation actions">
            <button type="button" className={editorButton} disabled={!!busy || voiceRunning || !timelineBlock?.tamil_text?.trim()} onClick={() => preview(timelineBlock, true)}>Generate selected voice</button>
            <button type="button" className={editorButton} disabled={!!busy || (!selectedVoice?.url && !timelineBlock?.audio_url)} onClick={playSelectedVoice}>{playing === timelineBlock?.id ? 'Pause selected audio' : 'Play selected audio'}</button>
            {mode === 'manhwa' && <button type="button" className={editorButton} disabled={!!busy || !timelineBlock || timelineBlock.narration_approved} onClick={retrySelectedDialogue}>Retry selected dialogue</button>}
            {mode === 'book' && <button type="button" className={editorButton} disabled={!!busy || voiceRunning || !timelineBlock?.tamil_text?.trim()} onClick={() => generatePageVoice(timelineBlock)}>Generate page voice</button>}
            <button type="button" className={editorButton} disabled={!!busy || voiceRunning || !blocks.length} onClick={generateFullVoice}>Generate full-script voice</button>
            {continuousBook && <button type="button" className={editorButton} disabled={!!busy || resourcesCritical || !blocks.length} onClick={generate}>Export cover video</button>}
          </div>
          {selectedVoice?.duration > 0 && <p className="text-xs text-zinc-400">Selected voice sample · {selectedVoice.duration.toFixed(2)} s</p>}
          {voiceControlError && <p role="alert" className="text-sm text-red-200">{voiceControlError}</p>}
          <VoiceJobPanel state={voiceJob} starting={fullVoiceBusy || voiceControlPending} pending={voiceControlPending} onControl={controlVoiceJob} />
          {fullVoiceUrl && <div className="space-y-2">
            <div className="flex flex-wrap gap-2">
              <button type="button" className={editorButton} onClick={playFullVoice}>{fullPlayback.playing ? 'Pause full voice' : 'Play full voice'}</button>
              <a href={downloadHref(fullVoiceUrl)} download="kadhai-full-voice.mp3" className={editorButton}><Download size={14} /> Download full voice</a>
            </div>
            <audio ref={fullAudioRef} key={fullVoiceUrl} aria-label="Full voice audio" controls src={fullVoiceUrl} className="h-9 w-full"
              onTimeUpdate={syncFullPlayback} onSeeked={syncFullPlayback} onLoadedMetadata={syncFullPlayback} onPause={syncFullPlayback}
              onPlay={event => { renderedVideoRef.current?.pause(); setVideoPlayback(null); previewAudio.current?.pause(); setPlaying(null); setClipPlayback(null); syncFullPlayback(event) }} />
            {!fullPlayback.total && fullVoiceDuration > 0 && <p className="text-xs text-zinc-400">{fullVoiceDuration.toFixed(2)} s of generated speech</p>}
            <p className="text-xs text-zinc-400">Full-track clip cues use generated durations and the merge pauses. Rendered subtitles are available in the video player.</p>
          </div>}
        </section>
        <ExportPanel options={{ ratio, resolution: exportResolution, purpose: exportPurpose, preset: stylePreset, pacingPreset, dialogueGapMs, sceneTransitionMs, mode, coverOnly, burnSubtitles, silentPanels: includeSilentPanels, subtitleSize, subtitleColor, musicMood, musicVolume }}
          setOption={(key, value) => ({
            ratio: setRatio, resolution: setExportResolution, purpose: setExportPurpose, preset: selectStylePreset, pacingPreset: setPacingPreset, dialogueGapMs: setDialogueGapMs, sceneTransitionMs: setSceneTransitionMs, burnSubtitles: setBurnSubtitles,
            silentPanels: setIncludeSilentPanels, subtitleSize: setSubtitleSize, subtitleColor: setSubtitleColor,
            musicMood: setMusicMood, musicVolume: setMusicVolume,
          })[key](value)}
          presets={STYLE_PRESETS} colors={SUBTITLE_COLORS} moods={MUSIC_MOODS}
          status={renderStatus} rendering={busy === 'render'} cancelling={cancelBusy || renderStatus?.cancel_requested}
          failure={renderError} outcome={renderOutcome} locked={!!busy || voiceRunning || !blocks.length || resourcesCritical || coverBusy}
          blocked={resourcesCritical ? resourceWarnings.join(' ') : voiceRunning ? 'Wait for the voice job to finish before rendering.' : ''}
          onRender={generate} onCancel={cancelRender} onOpenFolder={openOutputFolder} downloadHref={downloadHref}
          unresolvedCount={blocks.filter(block => (block.original_text || block.text || block.tamil_text || '').trim() && block.narration_approved !== true).length}
          onReviewFlagged={() => { setScriptView('rows'); document.getElementById('script-editor')?.scrollIntoView({ behavior: 'smooth', block: 'start' }) }}
          resourceSummary={`${ramLabel} · ${gpuLabel}`} lowMemory={!!resourceStatus?.low_memory_mode} onToggleLowMemory={toggleLowMemory}
          outputs={[
            { label: 'MP4 video', url: videoUrl, filename: 'kadhai-tamil-dub.mp4' },
            { label: 'MP3 audiobook', url: audioUrl || fullVoiceUrl, filename: 'kadhai-tamil-audio.mp3' },
            { label: 'SRT subtitles', url: srtUrl, filename: 'kadhai-tamil-dub.srt' },
            { label: 'VTT subtitles', url: vttUrl, filename: 'kadhai-tamil-dub.vtt' },
          ]}>
          <section aria-label="Video preview" className="overflow-hidden rounded-xl border border-white/10 bg-[#0b0c10]">
            <h3 className="border-b border-white/10 p-3 text-sm font-semibold">Video preview</h3>
            {videoUrl ? <video ref={renderedVideoRef} key={videoUrl} src={videoUrl} controls crossOrigin={vttUrl ? "anonymous" : undefined}
                onPlay={event => {
                  fullAudioRef.current?.pause(); previewAudio.current?.pause(); setPlaying(null); setClipPlayback(null)
                  const track = event.currentTarget.textTracks[0]
                  if (track?.mode === 'disabled') track.mode = 'hidden'
                  syncVideoPlayback(event)
                }}
                onTimeUpdate={event => { if (!event.currentTarget.paused) syncVideoPlayback(event) }}
                onSeeked={syncVideoPlayback}
                className="relative z-10 max-h-[340px] w-full bg-black">
                {vttUrl && <track kind="subtitles" src={vttUrl} srcLang="ta" label="Tamil" />}
              </video> : <p className="p-4 text-sm text-zinc-400">No video to preview. Render the script to create an MP4.</p>}
          </section>
        </ExportPanel>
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
                  <label className="block text-[10px] text-zinc-400">Aliases (comma-separated)<input className="mt-1 block w-full rounded border border-white/10 bg-[#0b0c10] p-2" value={Array.isArray(charForm.aliases) ? charForm.aliases.join(', ') : charForm.aliases} onChange={e => setCharForm({ ...charForm, aliases: e.target.value })} /></label>
                  <label className="block text-[10px] text-zinc-400">Spoken name or Tamil pronunciation<input className="mt-1 block w-full rounded border border-white/10 bg-[#0b0c10] p-2" value={charForm.pronunciation || ''} onChange={e => setCharForm({ ...charForm, pronunciation: e.target.value })} /></label>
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
        <ProjectLibrary projects={projects} busy={projectsBusy} locked={!!busy || fullVoiceBusy || saveBusy || voiceControlPending}
          error={error} detailsUrl={`${API}/api/projects/{id}${wsQuery}`}
          onClose={() => setProjectsOpen(false)} onRefresh={loadProjects} onOpen={openProject} onDelete={deleteProject}>
              <div className="space-y-3 rounded-xl border border-white/[.07] bg-[#0d0e12] p-3.5">
                <div className="text-[10px] font-semibold uppercase tracking-[.14em] text-zinc-500">Save or rename current project</div>
                <label className="block"><span className="mb-1 block text-[9px] text-zinc-500">Project title</span><input value={projectTitle} onChange={e => setProjectTitle(e.target.value)} placeholder="e.g. Chapter 12 — The Awakening" className="h-8 w-full rounded-lg border border-white/[.07] bg-[#0b0c10] px-2.5 text-[11px] text-zinc-200 outline-none placeholder:text-zinc-700 focus:border-white/15" /></label>
                <details className="space-y-2 rounded-lg border border-white/10 p-2 text-xs text-zinc-300">
                  <summary className="cursor-pointer">Story memory</summary>
                  {mode === 'book' && currentBookPageIndex > 0 && <p className="break-words text-zinc-400">Previous page ending · {(bookPageEntries[currentBookPageIndex - 1]?.block.tamil_text || bookPageEntries[currentBookPageIndex - 1]?.block.original_text || '').slice(-160)}</p>}
                  <label className="block">Current scene<input className="mt-1 block w-full rounded border border-white/10 bg-[#0b0c10] p-2" maxLength={160} value={storyMemory.scene || ''} onChange={e => setStoryMemory({ ...storyMemory, scene: e.target.value })} /></label>
                  {[
                    ['chapter_summary', 'Approved chapter summary', 1500],
                    ['scene_summary', 'Approved scene summary', 600],
                    ['relationships', 'Confirmed relationships (include character names)', 3000],
                    ['events', 'Relevant events (include names or terms)', 3000],
                    ['glossary_text', 'Project glossary (term = spoken form, one per line)', 12000],
                  ].map(([field, label, limit]) => <label className="block" key={field}>{label}<textarea rows={2} maxLength={limit} className="mt-1 block w-full rounded border border-white/10 bg-[#0b0c10] p-2" value={storyMemory[field] || ''} onChange={e => setStoryMemory({ ...storyMemory, [field]: e.target.value })} /></label>)}
                  {!!characters.length && <fieldset className="max-h-28 overflow-auto"><legend>Characters to remember</legend>{characters.map(character => <label key={character.id} className="block"><input type="checkbox" className="mr-2" checked={(storyMemory.character_ids || []).includes(character.id)} onChange={e => {
                    const ids = storyMemory.character_ids || []
                    setStoryMemory({ ...storyMemory, character_ids: e.target.checked ? [...ids, character.id] : ids.filter(id => id !== character.id) })
                  }} />{character.name}</label>)}</fieldset>}
                  <label className="block">Context budget in characters<input type="number" min={0} max={2000} className="ml-2 w-20 rounded border border-white/10 bg-[#0b0c10] p-1" value={storyMemory.context_budget ?? 800} onChange={e => setStoryMemory({ ...storyMemory, context_budget: e.target.value === '' ? undefined : Number(e.target.value) })} /></label>
                  <button type="button" onClick={() => setStoryMemory(memoryDraft())} className="text-zinc-400 underline">Reset memory draft</button>
                </details>
                <button onClick={saveProject} disabled={saveBusy} className="flex h-9 w-full items-center justify-center gap-1.5 rounded-lg bg-[#b7f34a] text-[11px] font-bold text-[#14180e] transition hover:bg-[#c8ff62] disabled:opacity-45">{saveBusy ? <LoaderCircle size={13} className="animate-spin" /> : <Save size={13} />} {projectId ? 'Save project changes' : 'Save project'}</button>
                {projectId && <button onClick={() => { setProjectId(''); setStoryMemory(memoryDraft()); setProjectTitle('Untitled project') }} className="text-xs text-zinc-400 underline">Start a separate project draft</button>}
                <p className="text-[9px] leading-4 text-zinc-600">Saves {blocks.length} {blocks.length === 1 ? 'line' : 'lines'}, voice settings, panel alignments and generated audio links.</p>
              </div>
        </ProjectLibrary>
      )}
      {notice && <div role="status" className="fixed bottom-5 right-5 z-50 flex items-center gap-2 rounded-xl border border-[#b7f34a]/20 bg-[#171a14] px-4 py-3 text-xs text-zinc-200 shadow-2xl"><Check size={15} className="text-[#b7f34a]" />{notice}</div>}
    </div>
  )
}

export default App
