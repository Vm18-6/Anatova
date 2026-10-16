import { api } from '../api/client'
import { Alert, Badge, Bar, Loading, PageHeader, useAsync, useToast } from '../components/ui'
import { useT } from '../state/app'
import { shareLinks } from './Groups'

interface Info {
  code: string; path: string; reward_days: number; min_answers: number; invited: number; rewarded: number; days_earned: number; cap: number; cap_reached: boolean
  invited_by_a_friend: boolean; my_status: { status: string; answered: number; needed: number } | null
}

export default function Invite() {
  const t = useT()
  const toast = useToast()
  const { data, loading, error } = useAsync(() => api.get<Info>('/referrals'), [])
  if (loading && !data) return <Loading />
  if (!data) return <Alert tone="error">{error}</Alert>
  const link = `${window.location.origin}${data.path}`
  const s = shareLinks(t('invite.shareText', { days: data.reward_days }), link)
  return (
    <>
      <PageHeader title={t('invite.title')} sub={t('invite.sub', { days: data.reward_days, n: data.min_answers })} />
      {data.my_status && (
        <div className="card mb">
          <div className="row between"><strong>{t('invite.you')}</strong><Badge tone={data.my_status.status === 'rewarded' ? 'ok' : 'warn'}>{data.my_status.status === 'rewarded' ? t('invite.done') : t('invite.pending')}</Badge></div>
          {data.my_status.status !== 'rewarded' && <><p className="small muted">{t('invite.progress', { a: Math.min(data.my_status.answered, data.my_status.needed), b: data.my_status.needed })}</p><Bar value={Math.min(1, data.my_status.answered / data.my_status.needed)} /></>}
        </div>
      )}
      <div className="card mb">
        <p style={{ marginTop: 0 }}>{t('invite.code')}: <code style={{ fontSize: '1.1rem', letterSpacing: '.1em' }}>{data.code}</code></p>
        <div className="row" style={{ flexWrap: 'wrap' }}>
          <a className="btn" href={s.whatsapp} target="_blank" rel="noopener noreferrer">WhatsApp</a>
          <a className="btn" href={s.telegram} target="_blank" rel="noopener noreferrer">Telegram</a>
          <button className="btn" onClick={() => { void navigator.clipboard.writeText(link); toast(t('common.copied')) }}>{t('groups.copyLink')}</button>
        </div>
        <p className="tiny muted mt-s" dir="ltr">{link}</p>
      </div>
      <div className="grid g3">
        <div className="card stat"><span className="v">{data.invited}</span><span className="l">{t('invite.invited')}</span></div>
        <div className="card stat"><span className="v">{data.rewarded}</span><span className="l">{t('invite.rewarded')}</span></div>
        <div className="card stat"><span className="v">{data.days_earned}</span><span className="l">{t('invite.days')}</span></div>
      </div>
      {data.cap_reached && <Alert tone="warn">{t('invite.cap', { n: data.cap })}</Alert>}
    </>
  )
}
