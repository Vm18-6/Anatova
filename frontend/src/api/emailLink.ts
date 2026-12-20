import { useLocation } from 'react-router-dom'

/** New links keep tokens in the fragment, which browsers never send with a page request.
 * Accept the query form too so already-issued links remain usable until they expire.
 */
export function useEmailLinkToken(): string {
  const { hash, search } = useLocation()
  return new URLSearchParams(hash.slice(1)).get('token') ?? new URLSearchParams(search).get('token') ?? ''
}
