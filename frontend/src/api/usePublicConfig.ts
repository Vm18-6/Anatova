import { useEffect, useState } from 'react'
import { getPublicConfig, type PublicConfig } from './google'

/** The server's public sign-in configuration, or null while it is being fetched. */
export function usePublicConfig(): PublicConfig | null {
  const [cfg, setCfg] = useState<PublicConfig | null>(null)
  useEffect(() => {
    let alive = true
    void getPublicConfig().then((c) => { if (alive) setCfg(c) })
    return () => { alive = false }
  }, [])
  return cfg
}
