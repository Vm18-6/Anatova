import { Link } from 'react-router-dom'
import { Icon } from '../components/ui'
import { useT } from '../state/app'

export default function NotFound() {
  const t = useT()
  return (
    <div className="auth-wrap">
      <div className="auth-card center">
        <Link to="/" className="brand" style={{ padding: 0, justifyContent: 'center' }}><span className="logo"><Icon name="stetho" size={20} /></span>{t('app.name')}</Link>
        <div className="card mt">
          <h1 style={{ fontSize: '1.4rem' }}>{t('nf.title')}</h1>
          <p className="muted">{t('nf.text')}</p>
          <Link className="btn primary" to="/">{t('nf.home')}</Link>
        </div>
      </div>
    </div>
  )
}
