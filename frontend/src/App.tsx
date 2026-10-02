import { lazy, Suspense, type ReactNode } from 'react'
import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import Layout from './components/Layout'
import { Gate, Loading } from './components/ui'
import { useAuth } from './state/app'
import Landing from './pages/Landing'
import { Login, Register } from './pages/Auth'
import Dashboard from './pages/Dashboard'
import Tutor from './pages/Tutor'

const SearchPage = lazy(() => import('./pages/SearchResearch').then((m) => ({ default: m.SearchPage })))
const ResearchPage = lazy(() => import('./pages/SearchResearch').then((m) => ({ default: m.ResearchPage })))
const Conversations = lazy(() => import('./pages/Conversations'))
const Subjects = lazy(() => import('./pages/Subjects'))
const Mcq = lazy(() => import('./pages/Mcq'))
const McqSession = lazy(() => import('./pages/McqSession'))
const Exams = lazy(() => import('./pages/Exams'))
const Cases = lazy(() => import('./pages/Cases'))
const Osce = lazy(() => import('./pages/Osce'))
const Flashcards = lazy(() => import('./pages/Flashcards'))
const StudyPlan = lazy(() => import('./pages/StudyPlan'))
const Progress = lazy(() => import('./pages/Progress'))
const Drugs = lazy(() => import('./pages/Drugs'))
const Account = lazy(() => import('./pages/Account'))
const Welcome = lazy(() => import('./pages/Welcome'))
const Subscription = lazy(() => import('./pages/Subscription'))
const Admin = lazy(() => import('./pages/Admin'))

function Protected({ children, admin }: { children: ReactNode; admin?: boolean }) {
  const { user, loading } = useAuth()
  const loc = useLocation()
  if (loading) return <Loading />
  if (!user) return <Navigate to="/login" state={{ from: loc.pathname }} replace />
  if (user.profile?.preferences.onboarded === false && loc.pathname !== '/welcome') return <Navigate to="/welcome" replace />  // new Google accounts finish a short setup first
  if (admin && user.role !== 'admin') return <Navigate to="/dashboard" replace />
  return <>{children}</>
}

const G = (feature: string, plan: 'PRO' | 'PREMIUM', label: string, el: ReactNode) => <Gate feature={feature} plan={plan} label={label}>{el}</Gate>

export default function App() {
  return (
    <Suspense fallback={<Loading />}>
      <Routes>
        <Route path="/" element={<Landing />} />
        <Route path="/login" element={<Login />} />
        <Route path="/register" element={<Register />} />
        <Route path="/welcome" element={<Protected><Welcome /></Protected>} />
        <Route element={<Protected><Layout /></Protected>}>
          <Route path="/dashboard" element={<Dashboard />} />
          <Route path="/tutor" element={<Tutor />} />
          <Route path="/tutor/:id" element={<Tutor />} />
          <Route path="/search" element={G('search', 'PRO', 'Medical Search', <SearchPage />)} />
          <Route path="/research" element={G('research', 'PRO', 'Research Mode', <ResearchPage />)} />
          <Route path="/conversations" element={<Conversations />} />
          <Route path="/subjects" element={<Subjects />} />
          <Route path="/mcq" element={G('question_bank', 'PRO', 'Question banks', <Mcq />)} />
          <Route path="/mcq/session/:id" element={G('question_bank', 'PRO', 'Question banks', <McqSession />)} />
          <Route path="/exams" element={G('exams', 'PRO', 'Exam preparation', <Exams />)} />
          <Route path="/cases" element={G('cases', 'PREMIUM', 'Clinical cases', <Cases />)} />
          <Route path="/osce" element={G('osce', 'PREMIUM', 'OSCE', <Osce />)} />
          <Route path="/flashcards" element={G('flashcards', 'PREMIUM', 'Flashcards', <Flashcards />)} />
          <Route path="/plan" element={G('study_plan', 'PREMIUM', 'Study plans', <StudyPlan />)} />
          <Route path="/progress" element={G('progress', 'PREMIUM', 'Progress analytics', <Progress />)} />
          <Route path="/drugs" element={G('sources', 'PRO', 'Drug information', <Drugs />)} />
          <Route path="/profile" element={<Account mode="profile" />} />
          <Route path="/settings" element={<Account mode="settings" />} />
          <Route path="/subscription" element={<Subscription />} />
          <Route path="/admin" element={<Protected admin><Admin /></Protected>} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Suspense>
  )
}
