import { lazy, Suspense, useEffect, type ReactNode } from 'react'
import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import Layout from './components/Layout'
import { Gate, Loading } from './components/ui'
import { usePublicConfig } from './api/usePublicConfig'
import type { Key } from './i18n/dictionary'
import { useAuth } from './state/app'
import Landing from './pages/Landing'
import { ForgotPassword, Login, Register, ResetPassword } from './pages/Auth'
import NotFound from './pages/NotFound'
import Dashboard from './pages/Dashboard'
import Tutor from './pages/Tutor'
import VerifyEmail, { VerifyPending } from './pages/VerifyEmail'
import { SlowNotice } from './components/SlowNotice'
import { chatEnabled, setChatFromServer } from './features'
import { Announcement } from './components/Announcement'

const Legal = import.meta.env.VITE_LEGAL_PUBLIC === 'true' ? lazy(() => import('./pages/Legal')) : null
const Preview = lazy(() => import('./pages/Preview'))
const SearchPage = lazy(() => import('./pages/SearchResearch').then((m) => ({ default: m.SearchPage })))
const ResearchPage = lazy(() => import('./pages/SearchResearch').then((m) => ({ default: m.ResearchPage })))
const Conversations = lazy(() => import('./pages/Conversations'))
const Subjects = lazy(() => import('./pages/Subjects'))
const Mcq = lazy(() => import('./pages/Mcq'))
const McqSession = lazy(() => import('./pages/McqSession'))
const Exams = lazy(() => import('./pages/Exams'))
const Cases = lazy(() => import('./pages/Cases'))
const Osce = lazy(() => import('./pages/Osce'))
const Fsp = lazy(() => import('./pages/Fsp'))
const Challenge = lazy(() => import('./pages/Challenge'))
const Daily = lazy(() => import('./pages/Daily'))
const Groups = lazy(() => import('./pages/Groups'))
const Invite = lazy(() => import('./pages/Invite'))
const Notebook = lazy(() => import('./pages/Notebook'))
const Flashcards = lazy(() => import('./pages/Flashcards'))
const StudyPlan = lazy(() => import('./pages/StudyPlan'))
const Progress = lazy(() => import('./pages/Progress'))
const Drugs = lazy(() => import('./pages/Drugs'))
const Lessons = lazy(() => import('./pages/Lessons'))
const Guide = lazy(() => import('./pages/Guide'))
const Feedback = lazy(() => import('./pages/Feedback'))
const Account = lazy(() => import('./pages/Account'))
const Welcome = lazy(() => import('./pages/Welcome'))
const Subscription = lazy(() => import('./pages/Subscription'))
const Admin = lazy(() => import('./pages/Admin'))
const EditorTools = lazy(() => import('./pages/EditorTools'))

function Protected({ children, admin, editor }: { children: ReactNode; admin?: boolean; editor?: boolean }) {
  const { user, loading } = useAuth()
  const loc = useLocation()
  const cfg = usePublicConfig()
  if (loading) return <Loading />
  if (!user) return <Navigate to="/login" state={{ from: loc.pathname }} replace />
  if (!user.auth.email_verified && user.role !== 'admin') {  // the server may require a confirmed e-mail address before anything else works
    if (!cfg) return <Loading />
    if (cfg.email_verification_required) return <VerifyPending />
  }
  if (user.profile?.preferences.onboarded === false && loc.pathname !== '/welcome') return <Navigate to="/welcome" replace />  // new Google accounts finish a short setup first
  if (admin && user.role !== 'admin') return <Navigate to="/dashboard" replace />
  if (editor && user.role !== 'admin' && user.role !== 'editor') return <Navigate to="/dashboard" replace />
  return <>{children}</>
}

const G = (feature: string, plan: 'PRO' | 'PREMIUM', labelKey: Key, el: ReactNode) => <Gate feature={feature} plan={plan} labelKey={labelKey}>{el}</Gate>

export default function App() {
  const cfg = usePublicConfig()
  setChatFromServer(cfg?.chat_enabled === true)  // the page then renders again with the setting the administrator chose
  const chatRoute = (el: ReactNode) => (chatEnabled() ? el : cfg ? <Navigate to="/dashboard" replace /> : <Loading />)
  useEffect(() => {  // a link with ?ref=CODE: keep the code until the learner has an account (Layout sends it)
    try { const r = new URLSearchParams(window.location.search).get('ref'); if (r && /^[A-Za-z0-9]{4,12}$/.test(r)) localStorage.setItem('anatova-ref', r) } catch { /* no storage */ }
  }, [])
  return (
    <Suspense fallback={<Loading />}>
      <SlowNotice />
      <Announcement cfg={cfg} />
      <Routes>
        <Route path="/" element={<Landing />} />
        <Route path="/preview" element={<Preview />} />
        <Route path="/login" element={<Login />} />
        <Route path="/register" element={<Register />} />
        <Route path="/forgot-password" element={<ForgotPassword />} />
        <Route path="/reset-password" element={<ResetPassword />} />
        <Route path="/verify-email" element={<VerifyEmail />} />
        {Legal && <Route path="/privacy" element={<Legal kind="privacy" />} />}
        {Legal && <Route path="/terms" element={<Legal kind="terms" />} />}
        <Route path="/welcome" element={<Protected><Welcome /></Protected>} />
        <Route element={<Protected><Layout /></Protected>}>
          <Route path="/dashboard" element={<Dashboard />} />
          <Route path="/tutor" element={chatRoute(<Tutor />)} />
          <Route path="/tutor/:id" element={chatRoute(<Tutor />)} />
          <Route path="/search" element={G('search', 'PRO', 'nav.search', <SearchPage />)} />
          <Route path="/research" element={G('research', 'PRO', 'nav.research', <ResearchPage />)} />
          <Route path="/conversations" element={chatRoute(<Conversations />)} />
          <Route path="/subjects" element={<Subjects />} />
          <Route path="/mcq" element={G('question_bank', 'PRO', 'nav.mcq', <Mcq />)} />
          <Route path="/mcq/session/:id" element={G('question_bank', 'PRO', 'nav.mcq', <McqSession />)} />
          <Route path="/exams" element={G('exams', 'PRO', 'nav.exams', <Exams />)} />
          <Route path="/cases" element={G('cases', 'PREMIUM', 'nav.cases', <Cases />)} />
          <Route path="/osce" element={G('osce', 'PREMIUM', 'nav.osce', <Osce />)} />
          <Route path="/fsp" element={<Fsp />} />
          <Route path="/challenge" element={<Challenge />} />
          <Route path="/daily" element={<Daily />} />
          <Route path="/groups" element={<Groups />} />
          <Route path="/invite" element={<Invite />} />
          <Route path="/editor" element={<Protected editor><EditorTools /></Protected>} />
          <Route path="/notebook" element={G('notebook', 'PRO', 'nav.notebook', <Notebook />)} />
          <Route path="/flashcards" element={G('flashcards', 'PRO', 'nav.flashcards', <Flashcards />)} />
          <Route path="/plan" element={G('study_plan', 'PRO', 'nav.plan', <StudyPlan />)} />
          <Route path="/progress" element={G('progress', 'PRO', 'nav.progress', <Progress />)} />
          <Route path="/feedback" element={<Feedback />} />
          <Route path="/guides/:subject/:topic" element={<Guide />} />
          <Route path="/lessons" element={<Lessons />} />
          <Route path="/lessons/:slug" element={<Lessons />} />
          <Route path="/drugs" element={G('sources', 'PRO', 'nav.drugs', <Drugs />)} />
          <Route path="/profile" element={<Account mode="profile" />} />
          <Route path="/settings" element={<Account mode="settings" />} />
          <Route path="/subscription" element={<Subscription />} />
          <Route path="/admin" element={<Protected admin><Admin /></Protected>} />
        </Route>
        <Route path="*" element={<NotFound />} />
      </Routes>
    </Suspense>
  )
}
