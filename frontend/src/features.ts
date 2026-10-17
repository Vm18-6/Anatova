/**
 * Feature switches decided when the web app is built (Vite replaces `import.meta.env.VITE_*` at build time).
 *
 * `VITE_ENABLE_CHAT`: the AI chat (the "AI Tutor" page, the conversation history and every shortcut to them). Off unless the value is exactly `true`.
 * Nothing of the chat is removed from the code; with the switch off its routes redirect, its menu items, buttons and marketing texts are not shown, and
 * the page that calls the chat API is never mounted, so the browser makes no chat request.
 *
 * The chat is also shown when an administrator turns it on in Admin > Settings (the server's public config says `chat_enabled`), with no rebuild; App.tsx passes that
 * value here. So the chat is shown when either the build switch or the setting is on.
 */
let fromServer = false
export const setChatFromServer = (on: boolean): void => { fromServer = on }
export const chatEnabled = (): boolean => import.meta.env.VITE_ENABLE_CHAT === 'true' || fromServer
