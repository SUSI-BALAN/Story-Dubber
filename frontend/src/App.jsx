import { useRef, useState } from 'react'
import {
  AudioLines, BookOpen, Check, ChevronDown, CircleAlert, CircleHelp, Clapperboard, Download,
  FileAudio2, FileImage, FileText, Film, FolderOpen, ImagePlus, LoaderCircle,
  Mic2, Minus, MoreHorizontal, Pause, Play, Plus, RotateCcw, Settings2, SlidersHorizontal,
  Smile, Sparkles, Upload, Volume2, WandSparkles, X, Zap,
} from 'lucide-react'

const API = import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000'
const signed = value => `${Number(value) > 0 ? '+' : ''}${Number(value || 0)}`
const SUBTITLE_COLORS = [
  { key: 'white', label: 'White', swatch: '#ffffff' },
  { key: 'yellow', label: 'Yellow', swatch: '#ffe066' },
  { key: 'cyan', label: 'Cyan', swatch: '#66e0ff' },
]
const MUSIC_MOODS = ['none', 'calm', 'action', 'suspense']
const EMOTIONS = ['Neutral', 'Excited', 'Angry', 'Sad', 'Whisper', 'Question']
const normalizeEmotion = (value, fallback = 'Neutral') => EMOTIONS.find(emotion => emotion.toLowerCase() === String(value || '').trim().toLowerCase()) || EMOTIONS.find(emotion => emotion.toLowerCase() === String(fallback || '').trim().toLowerCase()) || 'Neutral'
const RENDER_STEPS = ['Translating to Tamil…', 'Generating Male/Female voices…', 'Rendering MP4 video…']
const starter = [
  { id: 1, original_text: 'The city slept beneath a sky full of stars.', tamil_text: 'நட்சத்திரங்கள் நிறைந்த வானத்தின் கீழ் நகரம் உறங்கியது.', speaker: 'Narrator', emotion: 'Neutral', pitch: 0, speed: 0 },  { id: 2, original_text: '“We have to keep moving. They are close.”', tamil_text: '“நாம் தொடர்ந்து செல்ல வேண்டும். அவர்கள் அருகில் இருக்கிறார்கள்.”', speaker: 'Female', emotion: 'Neutral', pitch: 4, speed: 2 },
  { id: 3, original_text: 'He tightened his grip and looked ahead.', tamil_text: 'அவன் பிடியை இறுக்கி முன்னே பார்த்தான்.', speaker: 'Deep Male', emotion: 'Neutral', pitch: -10, speed: -6 },
]

function IconButton({ children, onClick, className = '', title, disabled }) {
  return <button title={title} disabled={disabled} onClick={onClick} className={`grid h-9 w-9 place-items-center rounded-lg border border-white/[.08] bg-white/[.025] text-zinc-400 transition hover:border-white/15 hover:bg-white/[.07] hover:text-white disabled:opacity-40 ${className}`}>{children}</button>
}

function App() {
  const [mode, setMode] = useState('manhwa')
  const [blocks, setBlocks] = useState(starter)
  const [fileList, setFileList] = useState([])
  const [chapterUrl, setChapterUrl] = useState('')
  const [ocrLanguage, setOcrLanguage] = useState('en')
  const [cover, setCover] = useState(null)
  const [coverPath, setCoverPath] = useState('')
  const [coverBusy, setCoverBusy] = useState(false)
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
  const [musicMood, setMusicMood] = useState('none')
  const [musicVolume, setMusicVolume] = useState(15)
  const [renderStep, setRenderStep] = useState(0)
  const [renderError, setRenderError] = useState('')
  const imageInput = useRef(null)
  const bookInput = useRef(null)
  const coverInput = useRef(null)

  const setBlock = (id, key, value) => setBlocks(current => current.map(block => block.id === id ? { ...block, [key]: value } : block))
  const toast = (message) => { setNotice(message); window.setTimeout(() => setNotice(''), 3200) }

  async function uploadCover(file) {
    if (!file) { setCover(null); setCoverPath(''); return }
    setCover(file); setCoverPath(''); setCoverBusy(true); setError('')
    try {
      const form = new FormData()
      form.append('file', file)
      const response = await fetch(`${API}/api/upload/cover`, { method: 'POST', body: form })
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Could not upload the cover image.')
      setCoverPath(data.cover_path || '')
      toast('Cover image uploaded')
    } catch (err) {
      setCover(null); setCoverPath('')
      setError(err.message || 'Could not upload the cover image.')
    } finally { setCoverBusy(false) }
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
        form.append('file', fileList[0])
        if (workspaceDir.trim()) form.append('workspace_dir', workspaceDir.trim())
        response = await fetch(`${API}/api/extract/book`, { method: 'POST', body: form })
      }
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Could not extract text from that source.')
      const next = (data.blocks || []).map((block, index) => ({ ...(block.emotion === undefined ? { emotion: 'Neutral' } : {}), pitch: 0, speed: 0, tamil_text: '', ...block, id: block.id ?? index + 1, emotion: normalizeEmotion(block.emotion) }))
      if (!next.length) throw new Error('No readable text was found. Try a clearer image or another document.')
      if (data.workspace_dir) setWorkspaceDir(data.workspace_dir)
      setCachedHit(mode === 'manhwa' && data.cached === true)
      setBlocks(next); setActiveId(next[0].id); setVideoUrl(''); setAudioUrl('')
      toast(data.cached === true ? `${next.length} ${next.length === 1 ? 'line' : 'lines'} loaded from local cache` : `${next.length} script ${next.length === 1 ? 'line' : 'lines'} extracted`)
    } catch (err) { setError(err.message || 'Could not connect to the local backend. Is it running on port 8000?') }
    finally { setBusy('') }
  }

  async function translateBlocks(limit = 0) {
    if (!blocks.length) return
    const target = limit ? blocks.slice(0, limit) : blocks
    setError(''); setBusy(limit ? 'translate-top' : 'translate')
    try {
      const response = await fetch(`${API}/api/translate`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ blocks: target }) })
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Translation failed.')
      const byId = new Map(blocks.map(block => [block.id, block]))
      const returned = data.blocks.map(block => { const previous = byId.get(block.id); return { ...previous, ...block, pitch: block.pitch ?? previous?.pitch ?? 0, speed: block.speed ?? previous?.speed ?? 0, emotion: normalizeEmotion(block.emotion, previous?.emotion) } })
      if (limit) {
        const translated = new Map(returned.map(block => [block.id, block]))
        setBlocks(current => current.map(block => translated.get(block.id) || block))
      } else setBlocks(returned)
      toast(data.untranslated_count ? `${data.untranslated_count} ${data.untranslated_count === 1 ? 'line' : 'lines'} could not be translated` : limit ? `First ${target.length} ${target.length === 1 ? 'line' : 'lines'} translated to Tamil` : 'Tamil translation is ready to review')
    } catch (err) { setError(err.message || 'Could not connect to the local backend.') }
    finally { setBusy('') }
  }

  async function preview(block) {
    if (!block.tamil_text?.trim()) return setError('Add a Tamil translation before playing a voice sample.')
    setError(''); setBusy(`preview-${block.id}`)
    try {
      const response = await fetch(`${API}/api/preview-voice`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text: block.tamil_text, speaker: block.speaker, emotion: normalizeEmotion(block.emotion), pitch: `${signed(block.pitch)}Hz`, rate: `${signed(block.speed)}%` }) })
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Voice preview failed.')
      const audio = new Audio(data.audio_url)
      setPlaying(block.id); audio.onended = () => setPlaying(null); audio.onerror = () => setPlaying(null)
      await audio.play()
    } catch (err) { setError(err.message || 'Could not generate the voice sample.') }
    finally { setBusy('') }
  }

  async function generate() {
    if (coverBusy) return setError('Wait for the cover image to finish uploading.')
    setError(''); setRenderError(''); setRenderStep(0); setBusy('render'); setVideoUrl(''); setAudioUrl('')
    const stepTimers = [
      window.setTimeout(() => setRenderStep(1), 1500),
      window.setTimeout(() => setRenderStep(2), 4500),
    ]
    try {
      const response = await fetch(`${API}/api/render`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ blocks: blocks.map(({ pitch, speed, ...block }) => ({ ...block, emotion: normalizeEmotion(block.emotion), pitch: `${signed(pitch)}Hz`, rate: `${signed(speed)}%` })), mode, aspect_ratio: ratio, cover_path: mode === 'book' && coverPath ? coverPath : null, output_name: 'kadhai-studio', subtitle_size: subtitleSize, subtitle_color: subtitleColor, music_mood: musicMood, music_volume: musicVolume, workspace_dir: workspaceDir.trim() || null }) })
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Video rendering failed.')
      setVideoUrl(data.video_url); setAudioUrl(data.audio_url); toast('Your Tamil dub is ready to preview and download')
    } catch (err) { setRenderError(err.message || 'Rendering failed. Check that the local backend and FFmpeg are available.') }
    finally { stepTimers.forEach(timer => window.clearTimeout(timer)); setBusy('') }
  }

  function bulkVoice(action) {
    if (!blocks.length) return
    setBlocks(current => current.map(block => {
      if (action === 'narrator') return { ...block, speaker: 'Narrator' }
      if (action === 'female') return /["“”'‘’]/.test(block.original_text || '') ? { ...block, speaker: 'Female' } : block
      return { ...block, speaker: 'Narrator', emotion: 'Neutral', pitch: 0, speed: 0 }
    }))
    toast(action === 'narrator' ? 'All lines set to Narrator' : action === 'female' ? 'Quoted lines tagged as Female' : 'Voice tones reset')
  }

  function changeMode(next) { setMode(next); setFileList([]); setError('') }
  const totalWords = blocks.reduce((sum, block) => sum + (block.original_text || '').trim().split(/\s+/).filter(Boolean).length, 0)

  return (
    <div className="min-h-screen bg-[#0b0c10] text-zinc-100">
      <header className="sticky top-0 z-20 flex h-[68px] items-center justify-between border-b border-white/[.07] bg-[#0b0c10]/90 px-5 backdrop-blur-xl md:px-9">
        <div className="flex items-center gap-3">
          <div className="grid h-9 w-9 place-items-center rounded-xl bg-[#b7f34a] text-[#171b0f]"><AudioLines size={19} strokeWidth={2.5} /></div>
          <div className="leading-tight"><div className="font-[Manrope] text-[15px] font-extrabold tracking-[-.04em]">kadhai<span className="text-[#b7f34a]">.</span></div><div className="mt-1 text-[9px] font-semibold uppercase tracking-[.2em] text-zinc-500">Tamil story studio</div></div>
          <span className="ml-3 hidden h-5 w-px bg-white/10 sm:block" /><span className="hidden text-xs text-zinc-500 sm:block">Untitled project</span>
        </div>
        <div className="flex items-center gap-2 sm:gap-3">
          <span className="hidden items-center gap-1.5 rounded-full border border-[#b7f34a]/15 bg-[#b7f34a]/[.06] px-2.5 py-1.5 text-[10px] font-medium text-[#b7f34a] sm:flex"><span className="h-1.5 w-1.5 rounded-full bg-[#b7f34a]" /> LOCAL PROCESSING</span>
          <IconButton title="Help"><CircleHelp size={16} /></IconButton>
          <button onClick={generate} disabled={busy === 'render' || !blocks.length} className="flex h-9 items-center gap-2 rounded-lg bg-[#b7f34a] px-3.5 text-xs font-bold text-[#14180e] transition hover:bg-[#c8ff62] disabled:opacity-50 sm:px-4">{busy === 'render' ? <LoaderCircle className="animate-spin" size={15} /> : <Film size={15} />}<span className="hidden sm:inline">Export video</span><span className="sm:hidden">Export</span></button>
        </div>
      </header>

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
              <div className="flex gap-2"><div className="flex h-10 min-w-0 flex-1 items-center gap-2 rounded-lg border border-white/[.08] bg-[#0d0e12] px-3 text-zinc-600"><span className="text-xs">↗</span><input value={chapterUrl} onChange={e => setChapterUrl(e.target.value)} placeholder="Paste a direct chapter/episode URL..." className="w-full bg-transparent text-xs text-zinc-200 outline-none placeholder:text-zinc-600" /></div><button onClick={extract} disabled={!!busy} className="h-10 rounded-lg border border-white/[.09] bg-white/[.045] px-3 text-xs font-semibold text-zinc-300 transition hover:bg-white/[.08] disabled:opacity-50">Import</button></div>
              <p className="mt-2 text-[10px] leading-relaxed text-zinc-600">Paste a direct chapter/episode URL from Webtoons, Tapas, Toonsutra, Manta, ManhuaTop, or any reader site from EverythingMoe (avoid directory homepages).</p>
              <div className="mt-3 flex items-center justify-between rounded-lg border border-white/[.06] bg-[#0d0e12] px-3 py-2"><span className="flex items-center gap-2 text-[10px] text-zinc-400"><FileText size={12} className="text-zinc-500" /> OCR language</span><div className="relative"><select aria-label="OCR source language" value={ocrLanguage} onChange={e => setOcrLanguage(e.target.value)} className="h-7 appearance-none rounded-md border border-white/[.07] bg-[#0b0c10] pl-2 pr-6 text-[10px] text-zinc-300 outline-none focus:border-white/15"><option value="en">English</option><option value="ko">Korean + English</option></select><ChevronDown size={11} className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 text-zinc-600" /></div></div>
            </> : <>
              <button onClick={() => bookInput.current?.click()} onDragOver={e => e.preventDefault()} onDrop={e => { e.preventDefault(); const dropped = Array.from(e.dataTransfer.files).filter(file => /\.(pdf|epub|docx|txt)$/i.test(file.name)); if (dropped.length) { setFileList(dropped.slice(0, 1)); setError('') } else setError('Drop a PDF, EPUB, DOCX, or TXT file.') }} className="group flex min-h-[144px] w-full flex-col items-center justify-center rounded-xl border border-dashed border-white/[.13] bg-[#0d0e12] px-4 text-center transition hover:border-[#b7f34a]/40 hover:bg-[#b7f34a]/[.025]"><span className="mb-3 grid h-10 w-10 place-items-center rounded-xl border border-white/[.08] bg-white/[.035] text-zinc-400 group-hover:text-[#b7f34a]"><FileText size={17} /></span><span className="text-xs font-semibold text-zinc-300">Drop your book here <span className="font-normal text-zinc-600">or browse</span></span><span className="mt-1.5 text-[10px] text-zinc-600">PDF, EPUB, DOCX, TXT · Up to 100 MB</span></button>
              <input ref={bookInput} type="file" accept=".pdf,.epub,.docx,.txt" className="hidden" onChange={e => setFileList(Array.from(e.target.files || []))} />
              <div className="mt-3 flex items-center gap-3 rounded-lg border border-white/[.06] bg-[#0d0e12] p-2.5"><div className="grid h-8 w-8 place-items-center rounded-md bg-[#b7f34a]/[.08] text-[#b7f34a]">{coverBusy ? <LoaderCircle size={15} className="animate-spin" /> : <ImagePlus size={15} />}</div><div className="min-w-0 flex-1"><div className="text-[10px] font-medium text-zinc-300">Add a cover image <span className="text-zinc-600">· optional</span></div><div className="mt-0.5 truncate text-[9px] text-zinc-600">{coverBusy ? 'Uploading cover…' : cover?.name || 'JPG or PNG for your video background'}</div></div><button onClick={() => coverInput.current?.click()} disabled={coverBusy} className="text-[10px] font-semibold text-zinc-400 hover:text-white disabled:opacity-40">Browse</button><input ref={coverInput} type="file" accept="image/*" className="hidden" onChange={e => uploadCover(e.target.files?.[0] || null)} /></div>
            </>}
            {fileList.length > 0 && <div className="mt-3 flex items-center justify-between rounded-lg border border-[#b7f34a]/15 bg-[#b7f34a]/[.04] px-3 py-2"><span className="flex min-w-0 items-center gap-2 text-[10px] text-zinc-300"><Check size={13} className="shrink-0 text-[#b7f34a]" /><span className="truncate">{fileList.length === 1 ? fileList[0].name : `${fileList.length} files selected`}</span></span><button onClick={() => setFileList([])} className="ml-2 text-zinc-500 hover:text-white"><X size={13} /></button></div>}
            {error && <p className="mt-3 rounded-lg border border-red-400/15 bg-red-400/[.05] px-3 py-2 text-[10px] leading-4 text-red-300">{error}</p>}
            <button onClick={extract} disabled={!!busy} className="mt-4 flex h-10 w-full items-center justify-center gap-2 rounded-lg bg-[#b7f34a] text-xs font-bold text-[#14180e] transition hover:bg-[#c8ff62] disabled:cursor-wait disabled:opacity-65">{busy === 'extract' ? <><LoaderCircle size={15} className="animate-spin" />Reading your story...</> : <><WandSparkles size={15} />Extract script</>}</button>
            <p className="mt-3 text-center text-[9px] text-zinc-600">Your files stay on this device. Processing runs locally.</p>
          </div>

          <div className="overflow-hidden rounded-2xl border border-white/[.075] bg-[#111217]">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-white/[.06] px-5 py-4 sm:px-6"><div className="flex items-center gap-2.5"><div className="grid h-8 w-8 place-items-center rounded-lg bg-[#9f8bff]/[.10] text-[#b3a5ff]"><SlidersHorizontal size={16} /></div><div><h2 className="text-sm font-semibold">Script & voice</h2><p className="mt-0.5 text-[11px] text-zinc-500">Edit each line and make every voice yours</p></div></div><div className="flex items-center gap-2"><span className="hidden text-[10px] text-zinc-600 sm:inline">{blocks.length} lines · {totalWords} words</span><button onClick={() => translateBlocks(50)} disabled={!!busy || !blocks.length} title="Translate only the first 50 lines. Fast for testing a scene in a long chapter." className="flex h-8 items-center gap-1.5 rounded-lg border border-white/[.09] bg-white/[.03] px-2.5 text-[10px] font-semibold text-zinc-300 hover:bg-white/[.08] disabled:opacity-45">{busy === 'translate-top' ? <LoaderCircle size={12} className="animate-spin" /> : <Zap size={12} />} Translate Top 50</button><button onClick={() => translateBlocks(0)} disabled={!!busy || !blocks.length} className="flex h-8 items-center gap-1.5 rounded-lg border border-[#b7f34a]/20 bg-[#b7f34a]/[.06] px-2.5 text-[10px] font-semibold text-[#b7f34a] hover:bg-[#b7f34a]/[.12] disabled:opacity-45">{busy === 'translate' ? <LoaderCircle size={12} className="animate-spin" /> : <Sparkles size={12} />} Translate all</button><IconButton title="Add a line" onClick={() => { const id = Math.max(0, ...blocks.map(b => Number(b.id) || 0)) + 1; setBlocks([...blocks, { id, original_text: '', tamil_text: '', speaker: 'Narrator', emotion: 'Neutral', pitch: 0, speed: 0 }]); setActiveId(id) }}><Plus size={15} /></IconButton></div></div>
            <div className="flex flex-wrap items-center gap-2 border-b border-white/[.06] bg-[#0f1014] px-4 py-2.5 sm:px-5">
              <span className="mr-1 text-[9px] font-semibold uppercase tracking-[.16em] text-zinc-600">Bulk assign voice</span>
              <button onClick={() => bulkVoice('narrator')} disabled={!blocks.length || !!busy} className="flex h-7 items-center gap-1.5 rounded-md border border-white/[.09] bg-white/[.03] px-2.5 text-[10px] font-semibold text-zinc-300 transition hover:border-white/20 hover:text-white disabled:opacity-40"><Mic2 size={11} /> Set all Narrator</button>
              <button onClick={() => bulkVoice('female')} disabled={!blocks.length || !!busy} className="flex h-7 items-center gap-1.5 rounded-md border border-white/[.09] bg-white/[.03] px-2.5 text-[10px] font-semibold text-zinc-300 transition hover:border-white/20 hover:text-white disabled:opacity-40"><Sparkles size={11} /> Auto-tag quotes as Female</button>
              <button onClick={() => bulkVoice('reset')} disabled={!blocks.length || !!busy} className="flex h-7 items-center gap-1.5 rounded-md border border-white/[.09] bg-white/[.03] px-2.5 text-[10px] font-semibold text-zinc-400 transition hover:border-white/20 hover:text-white disabled:opacity-40"><X size={11} /> Reset</button>
            </div>
            <div className="studio-scroll max-h-[484px] space-y-3 overflow-y-auto p-4 sm:p-5">
              {blocks.map((block, index) => <article key={block.id} onClick={() => setActiveId(block.id)} className={`rounded-xl border p-3.5 transition sm:p-4 ${activeId === block.id ? 'border-[#b7f34a]/25 bg-[#17191c]' : 'border-white/[.06] bg-[#0e0f13] hover:border-white/[.11]'}`}>
                <div className="mb-3 flex items-center justify-between"><div className="flex items-center gap-2"><span className="font-mono text-[9px] tracking-wider text-zinc-600">LINE {String(index + 1).padStart(2, '0')}</span><span className="h-1 w-1 rounded-full bg-zinc-700" /><span className="text-[9px] text-zinc-600">{(block.original_text || '').trim().split(/\s+/).filter(Boolean).length} words</span>{block.translated === false && <span title="Translation failed; the source text was kept" className="flex items-center gap-1 rounded-full border border-amber-400/25 bg-amber-400/[.08] px-1.5 py-0.5 text-[8px] font-semibold text-amber-300"><CircleAlert size={9} /> Untranslated</span>}</div><div className="flex items-center gap-1"><IconButton title="Play Tamil sample" className="h-7 w-7" disabled={!!busy} onClick={e => { e?.stopPropagation?.(); preview(block) }}>{busy === `preview-${block.id}` ? <LoaderCircle size={13} className="animate-spin" /> : playing === block.id ? <Pause size={13} /> : <Play size={12} fill="currentColor" />}</IconButton><IconButton title="Remove line" className="h-7 w-7" onClick={() => setBlocks(blocks.filter(item => item.id !== block.id))}><Minus size={13} /></IconButton></div></div>
                <div className="grid gap-3 sm:grid-cols-2"><label className="block"><span className="mb-1.5 block text-[9px] font-semibold uppercase tracking-[.15em] text-zinc-600">Original text</span><textarea value={block.original_text || ''} onChange={e => setBlock(block.id, 'original_text', e.target.value)} rows={2} placeholder="Extracted text appears here..." className="w-full rounded-lg border border-white/[.06] bg-[#0b0c10] px-3 py-2 text-[11px] leading-[1.65] text-zinc-300 outline-none transition placeholder:text-zinc-700 focus:border-white/15" /></label><label className="block"><span className="mb-1.5 flex items-center justify-between text-[9px] font-semibold uppercase tracking-[.15em] text-zinc-600"><span>Tamil translation</span><span className="font-normal normal-case tracking-normal text-[#b7f34a]/65">editable</span></span><textarea value={block.tamil_text || ''} onChange={e => setBlock(block.id, 'tamil_text', e.target.value)} rows={2} placeholder="தமிழ் மொழிபெயர்ப்பு..." lang="ta" className="w-full rounded-lg border border-white/[.06] bg-[#0b0c10] px-3 py-2 text-[11px] leading-[1.65] text-zinc-200 outline-none transition placeholder:text-zinc-700 focus:border-[#b7f34a]/25" /></label></div>
                <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-[minmax(120px,.7fr)_minmax(120px,.7fr)_1fr_1fr]"><label><span className="mb-1.5 block text-[9px] font-semibold uppercase tracking-[.13em] text-zinc-600">Voice tone</span><div className="relative"><Mic2 size={12} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-zinc-500" /><select value={block.speaker || 'Narrator'} onChange={e => setBlock(block.id, 'speaker', e.target.value)} className="h-8 w-full appearance-none rounded-lg border border-white/[.07] bg-[#0b0c10] pl-8 pr-7 text-[10px] text-zinc-300 outline-none focus:border-white/15">{['Male', 'Deep Male', 'Female', 'Narrator'].map(voice => <option key={voice}>{voice}</option>)}</select><ChevronDown size={12} className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 text-zinc-600" /></div></label><label><span className="mb-1.5 block text-[9px] font-semibold uppercase tracking-[.13em] text-zinc-600">Emotion</span><div className="relative"><Smile size={12} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-zinc-500" /><select aria-label="Line emotion" value={normalizeEmotion(block.emotion)} onChange={e => setBlock(block.id, 'emotion', e.target.value)} className="h-8 w-full appearance-none rounded-lg border border-white/[.07] bg-[#0b0c10] pl-8 pr-7 text-[10px] text-zinc-300 outline-none focus:border-white/15">{EMOTIONS.map(emotion => <option key={emotion}>{emotion}</option>)}</select><ChevronDown size={12} className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 text-zinc-600" /></div></label><label className="pt-0.5"><span className="mb-1 flex items-center justify-between text-[9px] text-zinc-600"><span>Pitch</span><span className="font-mono text-zinc-400">{Number(block.pitch || 0) > 0 ? '+' : ''}{block.pitch || 0} Hz</span></span><input aria-label="Voice pitch" type="range" min="-20" max="20" value={block.pitch || 0} onChange={e => setBlock(block.id, 'pitch', Number(e.target.value))} className="h-1 w-full cursor-pointer" /></label><label className="pt-0.5"><span className="mb-1 flex items-center justify-between text-[9px] text-zinc-600"><span>Speed</span><span className="font-mono text-zinc-400">{Number(block.speed || 0) > 0 ? '+' : ''}{block.speed || 0}%</span></span><input aria-label="Voice speed" type="range" min="-30" max="30" value={block.speed || 0} onChange={e => setBlock(block.id, 'speed', Number(e.target.value))} className="h-1 w-full cursor-pointer" /></label></div>
              </article>)}
              {!blocks.length && <div className="grid min-h-44 place-items-center rounded-xl border border-dashed border-white/[.08] text-center"><div><FileText size={22} className="mx-auto mb-2 text-zinc-700" /><p className="text-xs text-zinc-400">Your extracted script will appear here</p><p className="mt-1 text-[10px] text-zinc-600">Add a source on the left to begin</p></div></div>}
            </div>
            <div className="flex items-center justify-between border-t border-white/[.06] px-5 py-3"><span className="flex items-center gap-1.5 text-[9px] text-zinc-600"><Check size={11} className="text-[#b7f34a]" /> All edits saved locally</span><button onClick={() => translateBlocks(0)} disabled={!!busy || !blocks.length} className="flex items-center gap-1 text-[10px] font-semibold text-zinc-500 transition hover:text-white disabled:opacity-40"><WandSparkles size={12} /> Translate script</button></div>
          </div>
        </section>

        <section className="grid gap-4 xl:grid-cols-[.88fr_1.12fr]">
          <div className="rounded-2xl border border-white/[.075] bg-[#111217] p-5 sm:p-6"><div className="mb-5 flex items-center gap-2.5"><div className="grid h-8 w-8 place-items-center rounded-lg bg-[#ff9f7a]/[.09] text-[#ffac8c]"><Settings2 size={16} /></div><div><h2 className="text-sm font-semibold">Export settings</h2><p className="mt-0.5 text-[11px] text-zinc-500">Set the frame for your next story</p></div></div>
            <div className="mb-5"><div className="mb-2.5 text-[10px] font-medium text-zinc-400">Aspect ratio</div><div className="grid grid-cols-2 gap-2"><button onClick={() => setRatio('9:16')} className={`flex items-center gap-3 rounded-xl border p-3 text-left transition ${ratio === '9:16' ? 'border-[#b7f34a]/35 bg-[#b7f34a]/[.055]' : 'border-white/[.07] bg-[#0d0e12] hover:border-white/[.13]'}`}><span className={`h-[31px] w-[18px] rounded-[4px] border ${ratio === '9:16' ? 'border-[#b7f34a] bg-[#b7f34a]/[.08]' : 'border-zinc-600'}`} /><span><b className={`block text-[10px] ${ratio === '9:16' ? 'text-zinc-100' : 'text-zinc-400'}`}>9:16 <span className="font-normal text-zinc-600">Vertical</span></b><span className="mt-0.5 block text-[9px] text-zinc-600">Reels, Shorts, TikTok</span></span>{ratio === '9:16' && <Check size={13} className="ml-auto text-[#b7f34a]" />}</button><button onClick={() => setRatio('16:9')} className={`flex items-center gap-3 rounded-xl border p-3 text-left transition ${ratio === '16:9' ? 'border-[#b7f34a]/35 bg-[#b7f34a]/[.055]' : 'border-white/[.07] bg-[#0d0e12] hover:border-white/[.13]'}`}><span className={`h-[19px] w-[31px] rounded-[4px] border ${ratio === '16:9' ? 'border-[#b7f34a] bg-[#b7f34a]/[.08]' : 'border-zinc-600'}`} /><span><b className={`block text-[10px] ${ratio === '16:9' ? 'text-zinc-100' : 'text-zinc-400'}`}>16:9 <span className="font-normal text-zinc-600">Wide</span></b><span className="mt-0.5 block text-[9px] text-zinc-600">YouTube, desktop</span></span>{ratio === '16:9' && <Check size={13} className="ml-auto text-[#b7f34a]" />}</button></div></div>
            <div className="mb-5 rounded-xl border border-white/[.06] bg-[#0d0e12] p-3.5"><div className="mb-3 flex items-center justify-between"><span className="flex items-center gap-2 text-[10px] font-medium text-zinc-300"><Volume2 size={13} className="text-zinc-500" /> Output formats</span><span className="text-[9px] text-zinc-600">Included</span></div><div className="flex gap-2"><span className="flex items-center gap-1.5 rounded-md border border-white/[.07] px-2 py-1.5 text-[9px] text-zinc-400"><Film size={11} className="text-[#ffac8c]" /> MP4 video</span><span className="flex items-center gap-1.5 rounded-md border border-white/[.07] px-2 py-1.5 text-[9px] text-zinc-400"><FileAudio2 size={11} className="text-[#b3a5ff]" /> MP3 audio</span></div></div>
            <div className="mb-5 space-y-4 rounded-xl border border-white/[.06] bg-[#0d0e12] p-3.5">
              <div className="flex items-center gap-2 text-[10px] font-medium text-zinc-300"><SlidersHorizontal size={13} className="text-zinc-500" /> Subtitle &amp; visual settings</div>
              <div>
                <div className="mb-1.5 text-[9px] font-semibold uppercase tracking-[.13em] text-zinc-600">Subtitle font size</div>
                <div className="grid grid-cols-3 gap-1.5">{['small', 'medium', 'large'].map(size => <button key={size} onClick={() => setSubtitleSize(size)} className={`h-7 rounded-md border text-[10px] font-semibold capitalize transition ${subtitleSize === size ? 'border-[#b7f34a]/35 bg-[#b7f34a]/[.08] text-[#b7f34a]' : 'border-white/[.07] text-zinc-500 hover:text-zinc-300'}`}>{size}</button>)}</div>
              </div>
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
            {renderError && <div role="alert" className="mb-4 rounded-xl border border-red-400/20 bg-red-400/[.06] p-3"><div className="flex items-start gap-2"><CircleAlert size={14} className="mt-0.5 shrink-0 text-red-300" /><div className="min-w-0"><p className="text-[11px] font-semibold text-red-300">Could not create the video</p><p className="mt-1 break-words text-[10px] leading-4 text-red-200/80">{renderError}</p></div></div><button onClick={generate} disabled={!!busy || !blocks.length} className="mt-2.5 flex h-8 w-full items-center justify-center gap-1.5 rounded-md border border-red-300/25 bg-red-300/[.08] text-[10px] font-semibold text-red-200 transition hover:bg-red-300/[.15] disabled:cursor-wait disabled:opacity-40"><RotateCcw size={11} /> Retry render</button></div>}
            {busy === 'render' && <div className="mb-4 rounded-xl border border-[#b7f34a]/15 bg-[#b7f34a]/[.04] p-3"><div className="space-y-1.5">{RENDER_STEPS.map((label, index) => { const done = index < renderStep; const active = index === renderStep; return <div key={label} className={`flex items-center gap-2 text-[10px] ${done ? 'text-zinc-400' : active ? 'font-medium text-zinc-100' : 'text-zinc-600'}`}><span className={`grid h-4 w-4 shrink-0 place-items-center rounded-full border ${done ? 'border-[#b7f34a]/40 bg-[#b7f34a]/15 text-[#b7f34a]' : active ? 'border-[#b7f34a]/40 text-[#b7f34a]' : 'border-white/10 text-zinc-600'}`}>{done ? <Check size={9} /> : active ? <LoaderCircle size={9} className="animate-spin" /> : <span className="h-1 w-1 rounded-full bg-current" />}</span>{label}</div> })}</div><div className="mt-2.5 h-1 overflow-hidden rounded bg-white/[.07]"><div className="h-full rounded bg-[#b7f34a] transition-[width] duration-700" style={{ width: `${((renderStep + 1) / RENDER_STEPS.length) * 100}%` }} /></div><p className="mt-2 text-[9px] text-zinc-600">Runs on your device. A long story can take a few minutes.</p></div>}
            <button onClick={generate} disabled={!!busy || !blocks.length} className="flex h-11 w-full items-center justify-center gap-2 rounded-lg bg-[#b7f34a] text-xs font-bold text-[#14180e] transition hover:bg-[#c8ff62] disabled:opacity-50">{busy === 'render' ? <><LoaderCircle size={15} className="animate-spin" />Creating your video...</> : <><Clapperboard size={15} />Generate Tamil video</>}</button><div className="mt-3 flex items-center justify-center gap-1.5 text-[9px] text-zinc-600"><Sparkles size={10} className="text-[#b7f34a]/65" />Free, local rendering · no API keys required</div>
          </div>

          <div className="overflow-hidden rounded-2xl border border-white/[.075] bg-[#111217]"><div className="flex items-center justify-between border-b border-white/[.06] px-5 py-4 sm:px-6"><div className="flex items-center gap-2.5"><div className="grid h-8 w-8 place-items-center rounded-lg bg-[#64c9db]/[.09] text-[#75d1df]"><Play size={15} /></div><div><h2 className="text-sm font-semibold">Video preview</h2><p className="mt-0.5 text-[11px] text-zinc-500">Your story, ready for the screen</p></div></div><span className="rounded-md border border-white/[.07] px-2 py-1 font-mono text-[9px] text-zinc-500">{ratio}</span></div>
            <div className={`glass-grid relative flex min-h-[242px] items-center justify-center overflow-hidden bg-[#0b0c10] ${ratio === '16:9' ? 'aspect-video' : 'aspect-[16/7]'}`}>
              {videoUrl ? <video key={videoUrl} src={videoUrl} controls className="relative z-10 max-h-[340px] w-full bg-black" /> : <><div className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_center,#b7f34a0c_0%,transparent_60%)]" /><div className="relative z-10 text-center"><div className="mx-auto mb-4 grid h-14 w-14 place-items-center rounded-2xl border border-white/[.08] bg-[#15161b] text-zinc-600 shadow-xl"><Film size={22} strokeWidth={1.4} /></div><p className="text-xs font-medium text-zinc-400">The scene is yours to make</p><p className="mt-1.5 text-[10px] text-zinc-600">Generate your dub to preview it here</p></div><div className="absolute bottom-3 left-4 right-4 flex items-center gap-3 text-[9px] text-zinc-700"><span>00:00</span><span className="h-px flex-1 bg-white/[.08]" /><span>00:00</span><Volume2 size={12} /></div></>}
            </div>
            <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-3.5 sm:px-6"><div className="flex items-center gap-2 text-[9px] text-zinc-600"><span className="h-1.5 w-1.5 rounded-full bg-zinc-700" />{videoUrl ? 'Render complete' : 'Waiting for your first render'}</div><div className="flex gap-2"><a href={videoUrl || undefined} download="kadhai-tamil-dub.mp4" aria-disabled={!videoUrl} onClick={e => !videoUrl && e.preventDefault()} className={`flex h-8 items-center gap-1.5 rounded-lg border px-2.5 text-[9px] font-semibold transition ${videoUrl ? 'border-white/[.12] bg-white/[.045] text-zinc-300 hover:bg-white/[.09]' : 'pointer-events-none border-white/[.05] text-zinc-700'}`}><Download size={12} />MP4</a><a href={audioUrl || undefined} download="kadhai-tamil-audio.mp3" aria-disabled={!audioUrl} onClick={e => !audioUrl && e.preventDefault()} className={`flex h-8 items-center gap-1.5 rounded-lg border px-2.5 text-[9px] font-semibold transition ${audioUrl ? 'border-white/[.12] bg-white/[.045] text-zinc-300 hover:bg-white/[.09]' : 'pointer-events-none border-white/[.05] text-zinc-700'}`}><Download size={12} />MP3</a></div></div>
          </div>
        </section>
        <footer className="mt-6 flex flex-wrap items-center justify-between gap-2 border-t border-white/[.05] pt-4 text-[9px] text-zinc-700"><span className="flex items-center gap-1.5"><span className="h-1.5 w-1.5 rounded-full bg-[#b7f34a]" />Kadhai Studio <span className="text-zinc-800">·</span> Made for stories that deserve a voice</span><span>Local tools · Tamil voices · Your creative space</span></footer>
      </main>
      {notice && <div role="status" className="fixed bottom-5 right-5 z-50 flex items-center gap-2 rounded-xl border border-[#b7f34a]/20 bg-[#171a14] px-4 py-3 text-xs text-zinc-200 shadow-2xl"><Check size={15} className="text-[#b7f34a]" />{notice}</div>}
    </div>
  )
}

export default App
