export type Plan = 'FREE' | 'PRO' | 'PREMIUM'
export type Lang = 'en' | 'ar' | 'ru' | 'de'

export interface Entitlements { plan: Plan; features: string[]; planned: string[]; quotas: Record<string, { limit: number | null; used: number }> }
export interface Profile {
  full_name: string; level: string; specialty: string; language: Lang; learning_style: string; country: string; target_exam: string
  exam_date: string | null; theme: 'light' | 'dark' | 'system'; daily_goal_minutes: number; preferences: Record<string, unknown>
  university: string; avatar_url: string
}
export interface AuthInfo { has_password: boolean; google_linked: boolean; email_verified: boolean }
export interface User { id: string; email: string; role: 'student' | 'editor' | 'admin'; profile: Profile | null; auth: AuthInfo; entitlements: Entitlements }
export interface AuthResponse { access_token: string; user: User }

export interface Source {
  id: string; title: string; source_type: string; evidence_label: string; evidence_rank: number; authority_tier: number; authority_score: number
  publisher: string; journal: string; authors: string[]; published_date: string; url: string; doi: string; pmid: string; origin: string; is_trusted: boolean
  marker?: number; relevance?: number; snippets?: string[]; cited?: boolean | null; quote?: string; abstract?: string; excerpts?: string[]; times_cited?: number
  language?: string; country?: string; source_kind?: string; evidence_type?: string; updated_date?: string; retrieved_at?: string; pmcid?: string; citation_id?: string
}
export interface Conflict { topic: string; explanation: string; positions: { marker: number; title: string; published_date: string; publisher: string; stance: string }[] }
export type AnswerMode = 'auto' | 'disease' | 'pharmacology' | 'clinical_case' | 'emergency' | 'oral_exam' | 'osce' | 'lab_interpretation' | 'evidence_based_medicine' | 'mind_map' | 'active_recall'
export type AnswerDepth = 'quick' | 'exam' | 'deep'
export type AnswerFormat = 'balanced' | 'visual' | 'concise' | 'detailed' | 'clinical'
export interface AnswerMeta { requested_mode: string; intent: string; secondary?: string[]; templates?: string[]; depth?: string | null; prompt_version?: string; source?: string }
export interface Message {
  id: string; conversation_id: string; role: 'user' | 'assistant'; content: string; provider: string; model: string; created_at: string
  citations?: Source[]; bookmarked?: boolean; feedback?: number
  meta?: { answer?: AnswerMeta | null; quality?: { warnings?: string[] } | null; source_verified?: boolean; degraded?: string | null; emergency?: boolean; role?: string; citation?: { citation_coverage?: number; invalid_markers_removed?: string[]; unverified_identifiers_removed?: string[] } }
}
export interface ConversationItem { id: string; title: string; language: string; updated_at: string; created_at: string; archived: boolean }

export interface ResearchResult {
  id: string; query: string; mode: string; answer: string; sources: Source[]; groups: { guidelines: Source[]; papers: Source[]; other: Source[] }
  evidence: { marker: number; quote: string; evidence_label: string; published_date: string; title: string }[]; conflicts: Conflict[]
  plan: { english_query?: string; needs_research?: boolean; analyzer?: string; language?: string; original_query?: string; variants?: { text: string; lang: string; purpose: string }[] }; provider?: string; model?: string; source_verified?: boolean
  diagnostics: { timings?: Record<string, number>; citation?: { citation_coverage?: number; invalid_markers_removed?: string[]; unverified_identifiers_removed?: string[]; cited_markers?: number[] }; retrieval?: Record<string, unknown>; degraded?: string }
}

export interface Option { key: string; text: string }
export interface CitationReference { title?: string; url?: string; pmid?: string; section?: string; [extra: string]: unknown }
export interface Question { id: string; stem: string; options: Option[]; difficulty: number; subject_id: string | null; topic_id: string | null; specialty: string; language: string; status: string; origin: string; correct_key?: string; explanation?: string; references?: CitationReference[] }
export interface CurriculumGuidance { title: string; title_ru?: string; url: string }
export interface Subject { id: string; slug: string; name: string; name_en: string; description: string; icon: string; question_count: number; guidance?: CurriculumGuidance[]; topics: { id: string; name: string; name_ru?: string | null; slug: string; question_count?: number; lesson_slug?: string | null ; has_guide?: boolean; has_guide_ar?: boolean}[] }
export interface Exam { id: string; code: string; name: string; category: string; region: string; description: string; config: { question_count?: number; minutes?: number }; question_count: number; accessible: boolean }

export interface Flashcard { id: string; front: string; back: string; tags: string[]; bookmarked: boolean; origin: string; interval_days: number; repetitions: number; lapses: number; due_at: string; subject_id: string | null }

export interface Dashboard {
  totals: { questions: number; correct: number; accuracy: number | null; minutes: number; cards_total: number; cards_due: number; card_reviews: number; cases_completed: number; avg_case_score: number | null; osce_completed: number; avg_osce_score: number | null; streak_days: number }
  timeline: { date: string; questions: number; correct: number; accuracy: number | null; minutes: number; cards: number }[]
  subjects: { subject_id: string; name: string; answered: number; accuracy: number | null; mastery: number; cards: number; minutes: number }[]
  weak_topics: { topic_id: string; name: string; answered: number; accuracy: number }[]
  goals: { id: string; kind: string; period: string; target: number; current: number; achieved: boolean }[]
  today: { tasks: { id: string; kind: string; title: string; minutes: number; target_count: number; done: boolean }[]; daily_goal_minutes: number; minutes_today: number }
  exam: { name: string; date: string | null; days_left: number | null }
}

export const FEATURE_PLAN: Record<string, Plan> = {
  chat: 'FREE', search: 'PRO', research: 'PRO', sources: 'PRO', exams: 'PRO', question_bank: 'PRO', mcq: 'PREMIUM', cases: 'PREMIUM', osce: 'PREMIUM', flashcards: 'PREMIUM', study_plan: 'PREMIUM', progress: 'PREMIUM', voice: 'PREMIUM', personalization: 'PREMIUM',
}
