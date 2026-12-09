import React, { useState } from 'react'
import { motion } from 'framer-motion'
import {
  Activity,
  Check,
  ChevronLeft,
  ChevronRight,
  Copy,
  FileText,
  Image as ImageIcon,
  Pencil,
  RefreshCw,
  X,
} from 'lucide-react'
import type { Message } from '../../types'
import { MarkdownMessage } from './MarkdownMessage'
import { SenseiLogo } from '../ui/SenseiLogo'

interface MessageBubbleProps {
  message: Message
  isStreaming?: boolean
  isLastAssistant?: boolean
  onRegenerate?: (parentUserMessageId: string) => void
  onEditUserMessage?: (messageId: string, newContent: string) => Promise<void>
  onSwitchBranch?: (messageId: string) => Promise<void>
}

function formatLocalTime(isoUtc: string): string {
  try {
    return new Date(isoUtc).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
  } catch {
    return ''
  }
}

export const MessageBubble: React.FC<MessageBubbleProps> = ({
  message,
  isStreaming = false,
  onRegenerate,
  onEditUserMessage,
  onSwitchBranch,
}) => {
  const [copied, setCopied] = useState(false)
  const [editing, setEditing] = useState(false)
  const [editDraft, setEditDraft] = useState(message.content)
  const [savingEdit, setSavingEdit] = useState(false)
  const [showDiag, setShowDiag] = useState(false)

  const isUser = message.role === 'user'
  const siblings = message.siblings || []
  const currentIdx = Math.max(
    0,
    siblings.findIndex((s) => s.message_id === message.id)
  )
  const hasBranches = siblings.length > 1

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(message.content)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1800)
    } catch {
      // Clipboard blocked
    }
  }

  const handleSaveEdit = async () => {
    const trimmed = editDraft.trim()
    if (!trimmed || !onEditUserMessage) return
    setSavingEdit(true)
    try {
      await onEditUserMessage(message.id, trimmed)
      setEditing(false)
    } finally {
      setSavingEdit(false)
    }
  }

  const renderBranchNav = () => {
    if (!hasBranches || !onSwitchBranch || isStreaming) return null
    const prevSib = currentIdx > 0 ? siblings[currentIdx - 1] : null
    const nextSib = currentIdx < siblings.length - 1 ? siblings[currentIdx + 1] : null

    return (
      <div className="inline-flex items-center gap-1 rounded-lg bg-[#111512] border border-white/[0.08] px-1.5 py-0.5 text-[11px] font-mono text-[#9AA39B]">
        <button
          type="button"
          disabled={!prevSib}
          onClick={() => prevSib && void onSwitchBranch(prevSib.message_id)}
          aria-label="Previous branch"
          className="p-0.5 hover:text-[#F3F5F2] disabled:opacity-30"
        >
          <ChevronLeft className="w-3.5 h-3.5" />
        </button>
        <span className="px-1 text-[#F3F5F2]">
          {currentIdx + 1}/{siblings.length}
        </span>
        <button
          type="button"
          disabled={!nextSib}
          onClick={() => nextSib && void onSwitchBranch(nextSib.message_id)}
          aria-label="Next branch"
          className="p-0.5 hover:text-[#F3F5F2] disabled:opacity-30"
        >
          <ChevronRight className="w-3.5 h-3.5" />
        </button>
      </div>
    )
  }

  if (isUser) {
    return (
      <motion.div
        initial={{ opacity: 0, y: 8 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.16 }}
        className="flex justify-end group"
      >
        <div className="max-w-[85%] sm:max-w-[72%]">
          {message.attachments?.length > 0 && (
            <div className="mb-1.5 flex flex-wrap justify-end gap-1.5">
              {message.attachments.map((att) => (
                <span
                  key={att.file_id}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-[#111512] border border-white/[0.09] px-2.5 py-1 text-[11px] text-[#9AA39B]"
                >
                  {att.file_kind === 'image' ? (
                    <ImageIcon className="w-3 h-3 text-[#66E5B5]" />
                  ) : (
                    <FileText className="w-3 h-3 text-[#B8FF5C]" />
                  )}
                  <span className="max-w-[160px] truncate text-[#F3F5F2]">{att.filename}</span>
                </span>
              ))}
            </div>
          )}

          {editing ? (
            <div className="rounded-2xl bg-[#171C18] border border-[#B8FF5C]/40 p-3 shadow-soft space-y-2.5">
              <textarea
                value={editDraft}
                onChange={(e) => setEditDraft(e.target.value)}
                rows={3}
                aria-label="Edit message content"
                className="w-full min-w-[260px] sm:min-w-[380px] resize-y bg-[#090B0A] border border-white/[0.09] rounded-xl p-2.5 text-sm text-[#F3F5F2] focus:outline-none focus:border-[#B8FF5C]/60"
              />
              <div className="flex items-center justify-end gap-2">
                <button
                  type="button"
                  disabled={savingEdit}
                  onClick={() => {
                    setEditing(false)
                    setEditDraft(message.content)
                  }}
                  className="inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs text-[#9AA39B] hover:text-[#F3F5F2]"
                >
                  <X className="w-3.5 h-3.5" />
                  <span>Cancel</span>
                </button>
                <button
                  type="button"
                  disabled={savingEdit || !editDraft.trim()}
                  onClick={() => void handleSaveEdit()}
                  className="inline-flex items-center gap-1 rounded-lg bg-[#B8FF5C] text-[#090B0A] px-3 py-1.5 text-xs font-semibold hover:bg-[#c8ff7a] disabled:opacity-50"
                >
                  <Check className="w-3.5 h-3.5" />
                  <span>{savingEdit ? 'Branching...' : 'Save & Branch'}</span>
                </button>
              </div>
            </div>
          ) : (
            <div className="rounded-2xl rounded-br-sm bg-[#171C18] border border-white/[0.09] px-4 py-3 text-[15px] leading-relaxed text-[#F3F5F2] whitespace-pre-wrap shadow-soft">
              {message.content}
            </div>
          )}

          <div className="mt-1.5 flex items-center justify-end gap-2 text-[11px] text-[#9AA39B]">
            {renderBranchNav()}
            {message.is_edited && <span className="text-[#66E5B5]">Edited</span>}
            {!editing && onEditUserMessage && !isStreaming && (
              <button
                type="button"
                onClick={() => {
                  setEditDraft(message.content)
                  setEditing(true)
                }}
                className="opacity-70 group-hover:opacity-100 hover:text-[#F3F5F2] inline-flex items-center gap-1 transition-opacity"
                aria-label="Edit message"
                title="Edit and create branch"
              >
                <Pencil className="w-3 h-3" />
                <span>Edit</span>
              </button>
            )}
            <span>{formatLocalTime(message.created_at)}</span>
          </div>
        </div>
      </motion.div>
    )
  }

  const diag = message.context_diagnostics

  return (
    <motion.div
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.16 }}
      className="flex items-start gap-3 sm:gap-4 group"
    >
      <div className="shrink-0 mt-0.5">
        <SenseiLogo size={28} showWordmark={false} />
      </div>
      <div className="flex-1 min-w-0 max-w-[760px]">
        <div className="text-[#F3F5F2]">
          {message.content ? (
            <MarkdownMessage content={message.content} />
          ) : (
            <div className="flex items-center gap-1.5 py-2" aria-label="Generating response">
              <span className="w-1.5 h-1.5 rounded-full bg-[#B8FF5C] animate-bounce [animation-delay:-0.2s]" />
              <span className="w-1.5 h-1.5 rounded-full bg-[#66E5B5] animate-bounce [animation-delay:-0.1s]" />
              <span className="w-1.5 h-1.5 rounded-full bg-[#B8FF5C] animate-bounce" />
            </div>
          )}
          {isStreaming && message.content && (
            <span className="inline-block w-1.5 h-4 ml-1 align-middle bg-[#B8FF5C] animate-pulse rounded-sm" />
          )}
        </div>

        {!isStreaming && message.content && (
          <div className="mt-2.5 space-y-2">
            <div className="flex flex-wrap items-center gap-1.5 text-xs text-[#9AA39B]">
              {renderBranchNav()}

              <button
                type="button"
                onClick={handleCopy}
                className="inline-flex items-center gap-1 rounded-lg px-2 py-1 hover:bg-white/[0.06] hover:text-[#F3F5F2] transition-colors"
                title="Copy response"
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

              {onRegenerate && message.parent_message_id && (
                <button
                  type="button"
                  onClick={() => onRegenerate(message.parent_message_id!)}
                  className="inline-flex items-center gap-1 rounded-lg px-2 py-1 hover:bg-white/[0.06] hover:text-[#F3F5F2] transition-colors"
                  title="Generate alternate response branch"
                >
                  <RefreshCw className="w-3.5 h-3.5" />
                  <span>Regenerate</span>
                </button>
              )}

              {diag && (
                <button
                  type="button"
                  onClick={() => setShowDiag((v) => !v)}
                  className={`inline-flex items-center gap-1 rounded-lg px-2 py-1 transition-colors ${
                    showDiag
                      ? 'bg-[#B8FF5C]/10 text-[#B8FF5C]'
                      : 'hover:bg-white/[0.06] hover:text-[#F3F5F2]'
                  }`}
                  title="Inspect assembled context & token budget"
                >
                  <Activity className="w-3.5 h-3.5" />
                  <span>Context ({diag.total_input_tokens} tok)</span>
                </button>
              )}

              <span className="ml-auto text-[11px] font-mono text-[#9AA39B]/75">
                {message.model_id ? `${message.model_id.split('/').pop()} · ` : ''}
                {formatLocalTime(message.created_at)}
              </span>
            </div>

            {showDiag && diag && (
              <div className="rounded-xl bg-[#111512] border border-white/[0.09] p-3 text-xs space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/[0.06] pb-2">
                  <span className="font-medium text-[#F3F5F2]">Context Assembly Diagnostics</span>
                  <span className="font-mono text-[11px] text-[#66E5B5]">
                    Strategy: {diag.strategy_version}
                  </span>
                </div>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-[11px]">
                  <div className="rounded-lg bg-[#090B0A] border border-white/[0.06] p-2">
                    <div className="text-[#9AA39B]">Input / Budget</div>
                    <div className="font-mono text-[#F3F5F2] mt-0.5">
                      {diag.total_input_tokens} / {diag.available_input_budget}
                    </div>
                  </div>
                  <div className="rounded-lg bg-[#090B0A] border border-white/[0.06] p-2">
                    <div className="text-[#9AA39B]">Recent / Historical</div>
                    <div className="font-mono text-[#F3F5F2] mt-0.5">
                      {diag.recent_message_ids.length} / {diag.historical_message_ids.length}
                    </div>
                  </div>
                  <div className="rounded-lg bg-[#090B0A] border border-white/[0.06] p-2">
                    <div className="text-[#9AA39B]">Memories Applied</div>
                    <div className="font-mono text-[#B8FF5C] mt-0.5">
                      {diag.memories_used.length} ({diag.memory_tokens} tok)
                    </div>
                  </div>
                  <div className="rounded-lg bg-[#090B0A] border border-white/[0.06] p-2">
                    <div className="text-[#9AA39B]">TTFT / Total</div>
                    <div className="font-mono text-[#F3F5F2] mt-0.5">
                      {diag.ttft_ms != null ? `${Math.round(diag.ttft_ms)}ms` : 'N/A'} /{' '}
                      {(diag.request_latency_ms ?? diag.latency_ms) != null
                        ? `${Math.round((diag.request_latency_ms ?? diag.latency_ms)!)}ms`
                        : '-'}
                    </div>
                  </div>
                </div>
                {(diag.tokens_per_second != null || diag.token_count_source) && (
                  <div className="text-[11px] text-[#9AA39B] font-mono">
                    {diag.tokens_per_second != null ? `Speed: ${diag.tokens_per_second} tok/s` : ''}
                    {diag.tokens_per_second != null && diag.token_count_source ? ' · ' : ''}
                    {diag.token_count_source ? `Tokens: ${diag.token_count_source}` : ''}
                    {diag.prepare_turn_ms != null ? ` · App prep: ${diag.prepare_turn_ms}ms` : ''}
                  </div>
                )}
                {diag.summary_used && (
                  <div className="text-[11px] text-[#66E5B5]">
                    Summary active: compressed {diag.summary_covered_count} earlier messages ({diag.summary_tokens} tokens).
                  </div>
                )}
                {diag.memories_used.length > 0 && (
                  <div className="text-[11px] text-[#9AA39B]">
                    <span className="text-[#F3F5F2]">Memories: </span>
                    {diag.memories_used.join(' · ')}
                  </div>
                )}
                {diag.image_limitation_note && (
                  <div className="text-[11px] text-amber-300 bg-amber-500/10 border border-amber-400/25 rounded-lg px-2.5 py-1.5">
                    {diag.image_limitation_note}
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </div>
    </motion.div>
  )
}
