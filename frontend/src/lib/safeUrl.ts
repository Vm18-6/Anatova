/**
 * The address to put in an external link, or undefined when it is not a plain web address.
 * Links come from data that people or other sites wrote (a lesson, a source, a reference); a `javascript:` or `data:` address in an href runs code
 * when clicked, so only http(s) is ever used.
 */
export const safeHref = (u: string | null | undefined): string | undefined => (u && /^https?:\/\//i.test(u.trim()) ? u.trim() : undefined)
