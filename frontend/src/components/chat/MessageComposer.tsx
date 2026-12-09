import React, { useEffect, useRef } from 'react'
import { AlertTriangle, ArrowUp, FileText, Image as ImageIcon, Loader2, Paperclip, Square, X } from 'lucide-react'
import type { UploadedFileRecord } from '../../types'

interface MessageComposerProps {
  value: string
  onChange: (value: string) => void
  onSend: () => void
  onStop: () => void
  isGenerating: boolean
  attachments: UploadedFileRecord[]
  uploadingFile: boolean
  onUploadFile: (file: File) => Promise<void>
  onRemoveAttachment: (fileId: string) => void
  supportsImages?: boolean
  disabled?: boolean
}

export const MessageComposer: React.FC<MessageComposerProps> = ({
  value,
  onChange,
  onSend,
  onStop,
  isGenerating,
  attachments,
  uploadingFile,
  onUploadFile,
  onRemoveAttachment,
  supportsImages = false,
  disabled = false,
}) => {
  const textareaRef = useRef<HTMLTextAreaElement | null>(null)
  const fileInputRef = useRef<HTMLInputElement | null>(null)

  useEffect(() => {
    const el = textareaRef.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, 180)}px`
  }, [value])

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      if (!isGenerating && !disabled && value.trim()) {
        onSend()
      }
    }
  }

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    e.target.value = ''
    if (!file) return
    await onUploadFile(file)
  }

  const canSend = Boolean(value.trim()) && !isGenerating && !disabled && !uploadingFile

  return (
    <div className="w-full max-w-3xl mx-auto px-3 sm:px-4 pb-4 pt-2">
      {attachments.length > 0 && (
        <div className="mb-2 flex flex-wrap gap-2">
          {attachments.map((att) => (
            <div
              key={att.id}
              className="inline-flex items-center gap-2 rounded-xl bg-[#111512] border border-white/[0.1] px-2.5 py-1.5 text-xs"
            >
              {att.file_kind === 'image' ? (
                <ImageIcon className="w-3.5 h-3.5 text-[#66E5B5] shrink-0" />
              ) : (
                <FileText className="w-3.5 h-3.5 text-[#B8FF5C] shrink-0" />
              )}
              <span className="max-w-[180px] truncate text-[#F3F5F2]">{att.original_filename}</span>
              {att.extraction_status === 'unsupported_vision' && (
                <span
                  className="inline-flex items-center gap-1 text-[10px] text-amber-300"
                  title={att.error_message || 'Active model is text-only'}
                >
                  <AlertTriangle className="w-3 h-3" />
                  text-only model
                </span>
              )}
              <button
                type="button"
                onClick={() => onRemoveAttachment(att.id)}
                aria-label={`Remove ${att.original_filename}`}
                className="p-0.5 text-[#9AA39B] hover:text-[#F3F5F2]"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          ))}
        </div>
      )}

      <div className="relative rounded-2xl bg-[#111512] border border-white/[0.1] focus-within:border-[#B8FF5C]/45 transition-colors shadow-panel">
        <textarea
          ref={textareaRef}
          rows={1}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={handleKeyDown}
          disabled={disabled}
          placeholder="Message Sensei Bot..."
          aria-label="Message input"
          className="w-full resize-none bg-transparent px-4 pt-3.5 pb-14 text-[15px] leading-relaxed text-[#F3F5F2] placeholder:text-[#9AA39B]/65 focus:outline-none max-h-[180px]"
        />

        <input
          ref={fileInputRef}
          type="file"
          accept={
            supportsImages
              ? '.pdf,.docx,.txt,.md,.csv,.json,.png,.jpg,.jpeg,.webp'
              : '.pdf,.docx,.txt,.md,.csv,.json'
          }
          onChange={(e) => void handleFileChange(e)}
          className="hidden"
          aria-label="Upload attachment"
        />

        <div className="absolute bottom-2.5 left-3 right-3 flex items-center justify-between">
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => fileInputRef.current?.click()}
              disabled={isGenerating || uploadingFile || disabled}
              className="inline-flex items-center gap-1.5 rounded-xl px-2.5 py-1.5 text-xs font-medium text-[#9AA39B] hover:text-[#F3F5F2] hover:bg-white/[0.06] transition-colors disabled:opacity-40"
              title={
                supportsImages
                  ? 'Attach PDF, DOCX, TXT, or image'
                  : 'Attach PDF, DOCX, or TXT (images disabled on text-only model)'
              }
              aria-label="Attach file"
            >
              {uploadingFile ? (
                <Loader2 className="w-4 h-4 animate-spin text-[#B8FF5C]" />
              ) : (
                <Paperclip className="w-4 h-4" />
              )}
              <span className="hidden sm:inline">{uploadingFile ? 'Processing...' : 'Attach'}</span>
            </button>
          </div>

          <div className="flex items-center gap-2">
            <span className="hidden md:inline text-[11px] text-[#9AA39B]/60">
              Enter to send · Shift+Enter for newline
            </span>
            {isGenerating ? (
              <button
                type="button"
                onClick={onStop}
                className="inline-flex items-center justify-center w-9 h-9 rounded-xl bg-white/10 hover:bg-white/15 text-[#F3F5F2] transition-colors"
                title="Stop generating"
                aria-label="Stop generating"
              >
                <Square className="w-3.5 h-3.5 fill-current" />
              </button>
            ) : (
              <button
                type="button"
                onClick={onSend}
                disabled={!canSend}
                className="inline-flex items-center justify-center w-9 h-9 rounded-xl bg-[#B8FF5C] text-[#090B0A] hover:bg-[#c8ff7a] disabled:bg-white/10 disabled:text-[#9AA39B]/50 disabled:cursor-not-allowed transition-all"
                title="Send message"
                aria-label="Send message"
              >
                <ArrowUp className="w-4 h-4 stroke-[2.5]" />
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
