import type { PublicConfig } from '../api/google'

/** The notice an administrator wrote in Admin > Settings (maintenance, an exam date, news). Plain text, shown above every page. */
export function Announcement({ cfg }: { cfg: PublicConfig | null }) {
  const a = cfg?.announcement
  if (!a?.text) return null
  return <div className={`alert ${a.tone === 'warn' ? 'warn' : ''}`} role="status" style={{ margin: 0, borderRadius: 0, textAlign: 'center' }} dir="auto">{a.text}</div>
}
