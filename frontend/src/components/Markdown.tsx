import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

/** Renders model output as Markdown; [S3] markers become clickable citation chips (never raw links). */
export function Markdown({ text, onCite }: { text: string; onCite?: (marker: number) => void }) {
  const prepared = text.replace(/\[S(\d+)\]/g, (_m, n: string) => `[S${n}](cite:${n})`)
  return (
    <div className="md" dir="auto">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        urlTransform={(u) => (u.startsWith('cite:') || /^https?:/i.test(u) ? u : '')}
        components={{
          a: ({ href, children }) => {
            if (href?.startsWith('cite:')) {
              const n = Number(href.slice(5))
              return <button className="cite" onClick={() => onCite?.(n)} aria-label={`source ${n}`}>{n}</button>
            }
            return <a href={href} target="_blank" rel="noopener noreferrer">{children}</a>
          },
        }}
      >
        {prepared}
      </ReactMarkdown>
    </div>
  )
}
