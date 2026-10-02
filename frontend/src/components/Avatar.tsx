import { useState } from 'react'

const initials = (name: string, email: string) => {
  const parts = (name || email.split('@')[0] || '?').trim().split(/[\s._-]+/).filter(Boolean)
  return ((parts[0]?.[0] ?? '?') + (parts.length > 1 ? parts[parts.length - 1][0] : '')).toUpperCase()
}

/** Profile picture (only ever Google's own image host, enforced by the server) with an initials fallback. */
export function Avatar({ name, email, src, size = 36 }: { name: string; email: string; src?: string; size?: number }) {
  const [broken, setBroken] = useState<string | null>(null)
  const showImg = !!src && broken !== src
  return (
    <span className="avatar" style={{ width: size, height: size, fontSize: size * 0.4 }} aria-hidden="true">
      {showImg ? <img src={src} alt="" referrerPolicy="no-referrer" onError={() => setBroken(src ?? null)} /> : initials(name, email)}
    </span>
  )
}
