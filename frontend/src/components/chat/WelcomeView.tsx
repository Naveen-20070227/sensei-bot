import React from 'react'
import { motion } from 'framer-motion'
import { Sparkles } from 'lucide-react'
import { SenseiLogo } from '../ui/SenseiLogo'

interface WelcomeViewProps {
  onSelectPrompt: (prompt: string) => void
  modelId?: string
  activeStrategy?: string
}

const STARTER_PROMPTS = [
  {
    tag: 'Context',
    title: 'Architecture Tradeoff',
    prompt:
      'Compare SQLite WAL mode vs PostgreSQL for a stateful single-node conversational platform, in a concise table.',
  },
  {
    tag: 'Memory',
    title: 'Save a Preference',
    prompt:
      'I prefer TypeScript with strict types and concise code blocks. Explain React Error Boundaries with an example.',
  },
  {
    tag: 'Reasoning',
    title: 'Token Budgeting',
    prompt:
      'Explain how deterministic context assembly prioritizes system rules, recent turns, summaries, and retrieval under a strict token cap.',
  },
  {
    tag: 'Code',
    title: 'SSE Stream Parser',
    prompt:
      'Write a clean TypeScript helper that reads Server-Sent Events via fetch ReadableStream with AbortController cancellation.',
  },
]

export const WelcomeView: React.FC<WelcomeViewProps> = ({
  onSelectPrompt,
  modelId,
  activeStrategy,
}) => {
  return (
    <div className="flex-1 flex flex-col items-center justify-center px-4 py-10">
      <motion.div
        initial={{ opacity: 0, y: 12 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.25 }}
        className="w-full max-w-2xl text-center"
      >
        <div className="inline-flex justify-center mb-5">
          <SenseiLogo size={56} showWordmark={false} />
        </div>

        <h1 className="text-2xl sm:text-3xl font-semibold tracking-[-0.03em] text-[#F3F5F2]">
          Stateful clarity, every turn.
        </h1>
        <p className="mt-3 text-sm sm:text-[15px] text-[#9AA39B] max-w-lg mx-auto leading-relaxed">
          Converse with frozen <span className="text-[#F3F5F2]">NVIDIA Nemotron 3 Ultra</span> backed
          by deterministic token budgeting, branchable threads, and user-controlled memory.
        </p>

        {(modelId || activeStrategy) && (
          <div className="mt-4 inline-flex flex-wrap items-center justify-center gap-2 text-[11px] font-mono text-[#9AA39B]">
            {modelId && (
              <span className="rounded-lg bg-[#111512] border border-white/[0.08] px-2.5 py-1">
                Model: <span className="text-[#F3F5F2]">{modelId}</span>
              </span>
            )}
            {activeStrategy && (
              <span className="rounded-lg bg-[#111512] border border-white/[0.08] px-2.5 py-1">
                Strategy: <span className="text-[#B8FF5C]">{activeStrategy}</span>
              </span>
            )}
          </div>
        )}

        <div className="mt-8 grid grid-cols-1 sm:grid-cols-2 gap-3 text-left">
          {STARTER_PROMPTS.map((item) => (
            <button
              key={item.title}
              type="button"
              onClick={() => onSelectPrompt(item.prompt)}
              className="group rounded-2xl bg-[#111512] hover:bg-[#171C18] border border-white/[0.08] hover:border-white/[0.16] p-4 transition-all text-left"
            >
              <div className="flex items-center justify-between mb-1.5">
                <span className="text-[11px] font-medium uppercase tracking-wider text-[#66E5B5]">
                  {item.tag}
                </span>
                <Sparkles className="w-3.5 h-3.5 text-[#9AA39B]/50 group-hover:text-[#B8FF5C] transition-colors" />
              </div>
              <div className="text-sm font-medium text-[#F3F5F2] mb-1">{item.title}</div>
              <p className="text-xs text-[#9AA39B] line-clamp-2 leading-relaxed">{item.prompt}</p>
            </button>
          ))}
        </div>
      </motion.div>
    </div>
  )
}
