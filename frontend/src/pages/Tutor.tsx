import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { ApiError, api, errorMessage, stream, type StreamEvent } from '../api/client'
import type { Message, Source } from '../api/types'
import { INTENT_TO_MODE, LANG_NAMES, detectScriptLang, loadPrefs, prefsBody, savePrefs, type AnswerPrefs } from '../api/answerPrefs'
import { AnswerOptions } from '../components/AnswerOptions'
import { Markdown } from '../components/Markdown'
import { SourceList, scrollToSource } from '../components/Sources'
import { PatientDataNotice } from '../components/LegalLinks'
import { Alert, Badge, Icon, Spinner, useToast } from '../components/ui'
import { useAuth, useT, useUi } from '../state/app'
import { EXAMPLES, MODE_EXAMPLES } from '../i18n/examples'
import type { Key } from '../i18n/dictionary'

interface Live { text: string; stage: Key | ''; sources: Source[]; intent?: string }

function speak(text: string, lang: string) {
  if (!('speechSynthesis' in window)) return
  window.speechSynthesis.cancel()
  const u = new SpeechSynthesisUtterance(text.replace(/\[S\d+\]/g, '').replace(/[#*_`>|]/g, ''))
  u.lang = { en: 'en-US', ar: 'ar-SA', ru: 'ru-RU', de: 'de-DE' }[lang] ?? 'en-US'
  window.speechSynthesis.speak(u)
}

type SR = { start: () => void; stop: () => void; onresult: ((e: { results: { 0: { transcript: string } }[] }) => void) | null; onend: (() => void) | null; lang: string; interimResults: boolean }

export default function Tutor() {
  const [optsOpen, setOptsOpen] = useState(false)  // on a phone the four answer options sit behind one button
  const t = useT()
  const { lang } = useUi()
  const { has, reload, user } = useAuth()
  const toast = useToast()
  const { id } = useParams()
  const nav = useNavigate()
  const [params] = useSearchParams()
  const [convId, setConvId] = useState<string | null>(id ?? null)
  const [messages, setMessages] = useState<Message[]>([])
  const [input, setInput] = useState('')
  const typed = detectScriptLang(input)
  const [live, setLive] = useState<Live | null>(null)
  const [err, setErr] = useState<ApiError | string | null>(null)
  const [listening, setListening] = useState(false)
  const [openSources, setOpenSources] = useState<string | null>(null)
  const [prefs, setPrefs] = useState<AnswerPrefs>(loadPrefs)
  const [lastQ, setLastQ] = useState('')
  const bottom = useRef<HTMLDivElement>(null)
  const abort = useRef<AbortController | null>(null)
  const rec = useRef<SR | null>(null)

  useEffect(() => {
    setConvId(id ?? null); setErr(null)
    if (!id) { setMessages([]); return }
    void api.get<{ messages: Message[] }>(`/conversations/${id}`).then((c) => setMessages(c.messages)).catch((e) => setErr(errorMessage(e)))
  }, [id])
  useEffect(() => { const a = params.get('ask'); if (a && !id) setInput(t('chat.overviewPrompt', { topic: a.slice(0, 120) })) }, [])  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { bottom.current?.scrollIntoView({ behavior: 'smooth', block: 'end' }) }, [messages, live?.text])

  const handle = useCallback((ev: StreamEvent, ctx: { tmpUser?: string }) => {
    switch (ev.type) {
      case 'meta': setConvId(ev.conversation_id as string); if (!id) nav(`/tutor/${ev.conversation_id as string}`, { replace: true }); break
      case 'answer_plan': setLive((l) => l && { ...l, intent: (ev.answer as { intent?: string } | undefined)?.intent }); break
      case 'status': setLive((l) => l && { ...l, stage: `stage.${ev.stage as string}` as Key }); break
      case 'sources': setLive((l) => l && { ...l, sources: ev.sources as Source[] }); break
      case 'token': setLive((l) => l && { ...l, text: l.text + (ev.text as string), stage: '' }); break
      case 'error': setErr(new ApiError(429, ev.error)); break
      case 'done': {
        const m = ev.message as Message
        setMessages((prev) => [...prev.filter((x) => x.id !== ctx.tmpUser && !(x.role === 'assistant' && x.id === 'live')), m])
        break
      }
    }
  }, [id, nav])

  const run = useCallback(async (path: string, body: Record<string, unknown>, tmpUser?: Message) => {
    setErr(null); setLive({ text: '', stage: 'stage.analyzing', sources: [] })
    abort.current = new AbortController()
    try {
      await stream(path, body, (e) => handle(e, { tmpUser: tmpUser?.id }), abort.current.signal)
      void reload()
    } catch (e) {
      if (!(e instanceof DOMException && e.name === 'AbortError')) setErr(e instanceof ApiError ? e : errorMessage(e))
    } finally { setLive(null) }
  }, [handle, reload])

  const send = async (text: string) => {
    const q = text.trim()
    if (!q || live) return
    setLastQ(q)
    setInput('')
    const tmp: Message = { id: `tmp-${Date.now()}`, conversation_id: convId ?? '', role: 'user', content: q, provider: '', model: '', created_at: new Date().toISOString() }
    setMessages((m) => [...m, tmp])
    await run('/chat/stream', { message: q, conversation_id: convId, ...prefsBody(prefs) }, tmp)
  }
  const regenerate = async (m: Message) => {
    if (!convId || live) return
    setMessages((prev) => prev.filter((x) => x.id !== m.id))
    await run('/chat/regenerate/stream', { conversation_id: convId, message_id: m.id, ...prefsBody(prefs) })
  }
  const feedback = async (m: Message, rating: number) => { await api.post(`/messages/${m.id}/feedback`, { rating }); setMessages((p) => p.map((x) => x.id === m.id ? { ...x, feedback: rating } : x)) }
  const bookmark = async (m: Message) => {
    if (m.bookmarked) await api.del('/bookmarks', { kind: 'message', ref_id: m.id }); else await api.post('/bookmarks', { kind: 'message', ref_id: m.id })
    setMessages((p) => p.map((x) => x.id === m.id ? { ...x, bookmarked: !m.bookmarked } : x))
  }
  const dictate = () => {
    const W = window as unknown as { SpeechRecognition?: new () => SR; webkitSpeechRecognition?: new () => SR }
    const Ctor = W.SpeechRecognition ?? W.webkitSpeechRecognition
    if (!Ctor) { toast(t('chat.speechUnsupported')); return }
    if (listening) { rec.current?.stop(); return }
    const r = new Ctor(); r.lang = { en: 'en-US', ar: 'ar-SA', ru: 'ru-RU', de: 'de-DE' }[lang] ?? 'en-US'; r.interimResults = false
    r.onresult = (e) => setInput((v) => `${v} ${e.results[0][0].transcript}`.trim()); r.onend = () => setListening(false)
    rec.current = r; setListening(true); r.start()
  }

  const quota = err instanceof ApiError && err.code === 'quota_exceeded'
  const upgrade = err instanceof ApiError && err.code === 'upgrade_required'
  return (
    <div className="chat-wrap">
      <div className="row between" style={{ marginBottom: '.5rem' }}>
        <h1 style={{ margin: 0, fontSize: '1.3rem' }}>{t('nav.tutor')}</h1>
        <div className="row"><Link className="btn sm" to="/conversations">{t('nav.conversations')}</Link><button className="btn sm primary" onClick={() => { setMessages([]); setConvId(null); nav('/tutor') }}><Icon name="plus" size={14} /> {t('chat.new')}</button></div>
      </div>
      <div className="messages" aria-live="polite">
        {messages.length === 0 && !live && (
          <div className="card center" style={{ margin: 'auto', maxWidth: 640 }}>
            <div className="logo" style={{ margin: '0 auto 1rem' }}><Icon name="stetho" size={20} /></div>
            <h2>{t('app.tagline')}</h2><p className="muted small">{t('chat.disclaimer')}</p>
            <div className="muted small mb">{t('chat.examples')}</div>
            <div className="col">{(MODE_EXAMPLES[lang][prefs.mode] ?? EXAMPLES[lang]).map((x) => <button key={x} className="btn" onClick={() => void send(x)} dir="auto">{x}</button>)}</div>
          </div>
        )}
        {messages.map((m) => (
          <div key={m.id} className={`msg ${m.role}`}>
            {m.role === 'user' ? <div className="bubble" dir="auto">{m.content}</div> : (
              <>
                <div className="bubble">
                  {m.meta?.emergency && <Alert tone="error">{t('emergency')}</Alert>}
                  {m.meta?.degraded && <Alert tone="warn">{t('chat.degraded')}</Alert>}
                  {m.meta?.source_verified === false && !m.meta?.degraded && <Alert tone="warn">{t('chat.unverified')}</Alert>}
                  <Markdown text={m.content} onCite={(n) => { setOpenSources(m.id); setTimeout(() => scrollToSource(`m-${m.id}`, n), 60) }} />
                  {openSources === m.id && m.citations && <><h4 className="mt">{t('chat.sourcesTitle')}</h4><SourceList sources={m.citations} prefix={`m-${m.id}`} prov={{ messageId: m.id }} /></>}
                </div>
                <div className="actions">
                  <button className="btn sm ghost" onClick={() => { void navigator.clipboard.writeText(m.content); toast(t('common.copied')) }} title={t('common.copy')}><Icon name="copy" size={15} /></button>
                  <button className="btn sm ghost" onClick={() => void regenerate(m)} title={t('chat.regenerate')}><Icon name="refresh" size={15} /></button>
                  <button className="btn sm ghost" onClick={() => void feedback(m, 1)} aria-pressed={m.feedback === 1} title={t('chat.helpful')} style={{ color: m.feedback === 1 ? 'var(--ok)' : undefined }}><Icon name="thumbup" size={15} /></button>
                  <button className="btn sm ghost" onClick={() => void feedback(m, -1)} aria-pressed={m.feedback === -1} title={t('chat.notHelpful')} style={{ color: m.feedback === -1 ? 'var(--bad)' : undefined }}><Icon name="thumbdown" size={15} /></button>
                  <button className="btn sm ghost" onClick={() => void bookmark(m)} title={t('chat.bookmark')} style={{ color: m.bookmarked ? 'var(--warn)' : undefined }}><Icon name="bookmark" size={15} /></button>
                  {has('voice') && <button className="btn sm ghost" onClick={() => speak(m.content, lang)} title={t('chat.listen')}><Icon name="speaker" size={15} /></button>}
                  {m.citations && m.citations.length > 0 && <button className="btn sm ghost" onClick={() => setOpenSources(openSources === m.id ? null : m.id)}><Icon name="link" size={15} /> {m.citations.length} {t('common.sources')}</button>}
                  {m.meta?.answer && INTENT_TO_MODE[m.meta.answer.intent] && <Badge tone="blue">{t(`mode.${INTENT_TO_MODE[m.meta.answer.intent]}` as Key)}</Badge>}
                  {m.provider === 'extractive' ? <Badge>{t('chat.summaryBadge')}</Badge> : user?.role === 'admin' && m.provider !== 'none' ? <Badge>{`${m.model || m.provider}`}</Badge> : null}
                </div>
              </>
            )}
          </div>
        ))}
        {live && (
          <div className="msg assistant">
            <div className="bubble">
              {live.intent && INTENT_TO_MODE[live.intent] && <div className="tiny muted">{t('chat.detectedMode')}: {t(`mode.${INTENT_TO_MODE[live.intent]}` as Key)}</div>}
              {live.stage && <div className="stage"><Spinner /> {t(live.stage as Key)}</div>}
              {live.text && <Markdown text={live.text} />}
            </div>
          </div>
        )}
        <div ref={bottom} />
      </div>
      {err && (
        <Alert tone="error">
          {quota || upgrade ? <>{errorMessage(err)} <Link to="/subscription">{t('common.upgrade')}</Link></> : <>{typeof err === 'string' ? err : errorMessage(err)} {lastQ && !live && <button type="button" className="btn sm" onClick={() => void send(lastQ)}>{t('common.retry')}</button>}</>}
        </Alert>
      )}
      {prefs.lang && (prefs.lang !== lang || (typed && typed !== prefs.lang)) && (
        <Alert tone="warn">
          {typed && typed !== prefs.lang ? t('chat.langWarnQuestion', { a: LANG_NAMES[prefs.lang], b: LANG_NAMES[typed] }) : t('chat.langWarnUi', { a: LANG_NAMES[prefs.lang], b: LANG_NAMES[lang] })}{' '}
          <button type="button" className="btn sm" onClick={() => { const p = { ...prefs, lang: '' as const }; setPrefs(p); savePrefs(p) }}>{t('chat.langSwitchAuto')}</button>
        </Alert>
      )}
      <button type="button" className="btn sm ghost opts-toggle" aria-expanded={optsOpen} onClick={() => setOptsOpen((v) => !v)}><Icon name="list" size={16} /> {t('chat.options')}</button>
      <div className={`opts-body ${optsOpen ? 'open' : ''}`}><AnswerOptions value={prefs} onChange={(p) => { setPrefs(p); savePrefs(p) }} disabled={!!live} /></div>
      <form className="composer" onSubmit={(e) => { e.preventDefault(); void send(input) }}>
        <textarea className="input" dir="auto" rows={1} placeholder={t('chat.placeholder')} value={input} maxLength={8000} aria-label={t('chat.placeholder')}
          onChange={(e) => setInput(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); void send(input) } }} />
        {has('voice') && <button type="button" className="btn icon" onClick={dictate} aria-pressed={listening} title={t('chat.dictate')} style={{ color: listening ? 'var(--bad)' : undefined }}><Icon name="mic" /></button>}
        {live ? <button type="button" className="btn" onClick={() => abort.current?.abort()}>{t('chat.stop')}</button> : <button className="btn primary" disabled={!input.trim()}><Icon name="send" size={16} /> <span className="hide-sm">{t('chat.send')}</span></button>}
      </form>
      <PatientDataNotice />
    </div>
  )
}
