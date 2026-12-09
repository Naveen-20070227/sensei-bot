import React, { useState } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import remarkMath from 'remark-math'
import rehypeHighlight from 'rehype-highlight'
import rehypeKatex from 'rehype-katex'
import { Check, Copy } from 'lucide-react'

interface CodeBlockProps {
  language: string
  children: React.ReactNode
  rawText: string
}

const CodeBlock: React.FC<CodeBlockProps> = ({ language, children, rawText }) => {
  const [copied, setCopied] = useState(false)

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(rawText)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1800)
    } catch {
      // Ignore clipboard failure
    }
  }

  return (
    <div className="my-3 rounded-xl overflow-hidden border border-white/[0.09] bg-[#090B0A]">
      <div className="flex items-center justify-between px-3.5 py-2 bg-[#111512] border-b border-white/[0.07]">
        <span className="text-[11px] font-mono uppercase tracking-wider text-[#9AA39B]">
          {language || 'code'}
        </span>
        <button
          type="button"
          onClick={handleCopy}
          className="inline-flex items-center gap-1.5 text-[11px] text-[#9AA39B] hover:text-[#F3F5F2] transition-colors"
        >
          {copied ? (
            <>
              <Check className="w-3.5 h-3.5 text-[#B8FF5C]" />
              <span className="text-[#B8FF5C]">Copied</span>
            </>
          ) : (
            <>
              <Copy className="w-3.5 h-3.5" />
              <span>Copy</span>
            </>
          )}
        </button>
      </div>
      <pre className="p-3.5 overflow-x-auto text-[13px] leading-relaxed font-mono text-[#F3F5F2]">
        {children}
      </pre>
    </div>
  )
}

function extractText(node: React.ReactNode): string {
  if (typeof node === 'string' || typeof node === 'number') return String(node)
  if (Array.isArray(node)) return node.map(extractText).join('')
  if (React.isValidElement(node) && node.props) {
    return extractText((node.props as { children?: React.ReactNode }).children)
  }
  return ''
}

function isSafeHref(href?: string): boolean {
  if (!href) return false
  return /^https?:\/\//i.test(href) || href.startsWith('/') || href.startsWith('#')
}

export const MarkdownMessage: React.FC<{ content: string }> = ({ content }) => {
  return (
    <div className="sensei-prose">
      <ReactMarkdown
        remarkPlugins={[remarkGfm, remarkMath]}
        rehypePlugins={[rehypeHighlight, rehypeKatex]}
        components={{
          a({ href, children, ...props }) {
            if (!isSafeHref(href)) {
              return <span className="text-[#9AA39B]">{children}</span>
            }
            return (
              <a href={href} target="_blank" rel="noopener noreferrer" {...props}>
                {children}
              </a>
            )
          },
          table({ children, ...props }) {
            return (
              <div className="overflow-x-auto my-3">
                <table {...props}>{children}</table>
              </div>
            )
          },
          code({ className, children, ...props }) {
            const match = /language-([\w-]+)/.exec(className || '')
            const rawText = extractText(children).replace(/\n$/, '')
            const isBlock = Boolean(match) || className?.includes('hljs') || rawText.includes('\n')
            if (isBlock) {
              return (
                <CodeBlock language={match?.[1] || ''} rawText={rawText}>
                  <code className={className} {...props}>
                    {children}
                  </code>
                </CodeBlock>
              )
            }
            return (
              <code
                className="px-1.5 py-0.5 rounded-md bg-white/[0.07] border border-white/[0.06] font-mono text-[0.85em] text-[#B8FF5C]"
                {...props}
              >
                {children}
              </code>
            )
          },
          pre({ children }) {
            return <>{children}</>
          },
        }}
      >
        {content}
      </ReactMarkdown>
    </div>
  )
}
