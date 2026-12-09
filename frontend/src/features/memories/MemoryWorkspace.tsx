import React, { useCallback, useEffect, useState } from 'react'
import { Brain, Check, Pencil, Plus, Search, Trash2, X } from 'lucide-react'
import { memoriesApi, ApiError } from '../../services/api'
import type { MemoryRecord } from '../../types'
import { useToast } from '../../contexts/ToastContext'
import { Button } from '../../components/ui/Button'
import { ScoreBadge } from '../../components/ui/ScoreBadge'

const CATEGORIES = ['preference', 'project', 'fact', 'profile']

export const MemoryWorkspace: React.FC = () => {
  const { pushToast } = useToast()
  const [memories, setMemories] = useState<MemoryRecord[]>([])
  const [loading, setLoading] = useState(true)
  const [filter, setFilter] = useState<'all' | 'approved' | 'pending' | 'rejected'>('all')

  const [newContent, setNewContent] = useState('')
  const [newCategory, setNewCategory] = useState('preference')
  const [creating, setCreating] = useState(false)

  const [editingId, setEditingId] = useState<string | null>(null)
  const [editContent, setEditContent] = useState('')

  const [previewQuery, setPreviewQuery] = useState('')
  const [previewResults, setPreviewResults] = useState<
    { memory: MemoryRecord; relevance_score: number }[] | null
  >(null)
  const [previewLoading, setPreviewLoading] = useState(false)

  const loadMemories = useCallback(async () => {
    setLoading(true)
    try {
      const list = await memoriesApi.list(filter === 'all' ? undefined : filter)
      setMemories(list)
    } catch (err) {
      pushToast(err instanceof ApiError ? err.message : 'Failed to load memories.', 'error')
    } finally {
      setLoading(false)
    }
  }, [filter, pushToast])

  useEffect(() => {
    void loadMemories()
  }, [loadMemories])

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!newContent.trim()) return
    setCreating(true)
    try {
      await memoriesApi.create({
        content: newContent.trim(),
        category: newCategory,
        status: 'approved',
      })
      setNewContent('')
      pushToast('Memory saved.', 'success')
      await loadMemories()
    } catch (err) {
      pushToast(err instanceof ApiError ? err.message : 'Could not save memory.', 'error')
    } finally {
      setCreating(false)
    }
  }

  const handleSaveEdit = async (id: string) => {
    if (!editContent.trim()) return
    try {
      await memoriesApi.update(id, { content: editContent.trim() })
      setEditingId(null)
      pushToast('Memory updated.', 'success')
      await loadMemories()
    } catch (err) {
      pushToast(err instanceof ApiError ? err.message : 'Failed to update memory.', 'error')
    }
  }

  const handleApprove = async (id: string) => {
    try {
      await memoriesApi.approve(id)
      pushToast('Suggested memory approved.', 'success')
      await loadMemories()
    } catch (err) {
      pushToast(err instanceof ApiError ? err.message : 'Failed to approve memory.', 'error')
    }
  }

  const handleReject = async (id: string) => {
    try {
      await memoriesApi.reject(id)
      pushToast('Suggested memory rejected.', 'info')
      await loadMemories()
    } catch (err) {
      pushToast(err instanceof ApiError ? err.message : 'Failed to reject memory.', 'error')
    }
  }

  const handleDelete = async (id: string) => {
    try {
      await memoriesApi.remove(id)
      pushToast('Memory deleted.', 'info')
      await loadMemories()
    } catch (err) {
      pushToast(err instanceof ApiError ? err.message : 'Failed to delete memory.', 'error')
    }
  }

  const runPreview = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!previewQuery.trim()) return
    setPreviewLoading(true)
    try {
      const res = await memoriesApi.previewRetrieval(previewQuery.trim(), 5)
      setPreviewResults(res.matches)
    } catch (err) {
      pushToast(err instanceof ApiError ? err.message : 'Preview failed.', 'error')
    } finally {
      setPreviewLoading(false)
    }
  }

  return (
    <div className="flex-1 overflow-y-auto px-4 sm:px-6 py-6">
      <div className="max-w-4xl mx-auto space-y-6">
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
          <div>
            <h1 className="text-xl font-semibold tracking-[-0.02em] text-[#F3F5F2]">
              Memory &amp; Personalization
            </h1>
            <p className="text-xs text-[#9AA39B] mt-1">
              User-isolated preferences and facts. Only approved memories enter context assembly.
            </p>
          </div>
          <ScoreBadge
            label="Approved"
            value={memories.filter((m) => m.status === 'approved').length}
            tone="lime"
          />
        </div>

        {/* Add explicit memory */}
        <form
          onSubmit={(e) => void handleCreate(e)}
          className="rounded-2xl bg-[#111512] border border-white/[0.09] p-4 space-y-3"
        >
          <div className="text-xs font-medium text-[#F3F5F2]">Add persistent memory</div>
          <div className="flex flex-col sm:flex-row gap-2.5">
            <input
              type="text"
              value={newContent}
              onChange={(e) => setNewContent(e.target.value)}
              placeholder="e.g., I prefer TypeScript with strict interfaces and concise explanations."
              aria-label="New memory content"
              className="flex-1 rounded-xl bg-[#090B0A] border border-white/[0.1] px-3.5 py-2 text-sm text-[#F3F5F2] placeholder:text-[#9AA39B]/55 focus:border-[#B8FF5C]/60 focus:outline-none"
            />
            <select
              value={newCategory}
              onChange={(e) => setNewCategory(e.target.value)}
              aria-label="Memory category"
              className="rounded-xl bg-[#090B0A] border border-white/[0.1] px-3 py-2 text-xs text-[#F3F5F2] focus:border-[#B8FF5C]/60 focus:outline-none"
            >
              {CATEGORIES.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
            <Button type="submit" variant="primary" size="md" disabled={creating || !newContent.trim()}>
              <Plus className="w-4 h-4" />
              <span>{creating ? 'Saving...' : 'Save memory'}</span>
            </Button>
          </div>
        </form>

        {/* Retrieval Preview Tester */}
        <form
          onSubmit={(e) => void runPreview(e)}
          className="rounded-2xl bg-[#111512] border border-white/[0.09] p-4 space-y-3"
        >
          <div className="flex items-center justify-between">
            <div className="text-xs font-medium text-[#F3F5F2]">Inspect Memory Retrieval</div>
            <span className="text-[11px] text-[#9AA39B]">Tests strict approved-only scoring</span>
          </div>
          <div className="flex flex-col sm:flex-row gap-2.5">
            <div className="relative flex-1">
              <Search className="w-3.5 h-3.5 text-[#9AA39B] absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={previewQuery}
                onChange={(e) => setPreviewQuery(e.target.value)}
                placeholder="Enter a sample prompt to inspect which memories match..."
                aria-label="Retrieval preview query"
                className="w-full rounded-xl bg-[#090B0A] border border-white/[0.1] pl-8 pr-3 py-2 text-xs text-[#F3F5F2] placeholder:text-[#9AA39B]/55 focus:border-[#B8FF5C]/60 focus:outline-none"
              />
            </div>
            <Button type="submit" variant="secondary" size="sm" disabled={previewLoading || !previewQuery.trim()}>
              {previewLoading ? 'Testing...' : 'Test retrieval'}
            </Button>
          </div>
          {previewResults !== null && (
            <div className="pt-1 space-y-1.5">
              {previewResults.length === 0 ? (
                <p className="text-xs text-[#9AA39B]">No approved memories matched this query above threshold.</p>
              ) : (
                previewResults.map((item) => (
                  <div
                    key={item.memory.id}
                    className="flex items-center justify-between gap-2 rounded-xl bg-[#090B0A] border border-[#66E5B5]/25 px-3 py-2 text-xs"
                  >
                    <span className="text-[#F3F5F2]">{item.memory.content}</span>
                    <span className="font-mono text-[11px] text-[#66E5B5] shrink-0">
                      score {item.relevance_score.toFixed(2)}
                    </span>
                  </div>
                ))
              )}
            </div>
          )}
        </form>

        {/* Filter & List */}
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-1.5">
            {(['all', 'approved', 'pending', 'rejected'] as const).map((tab) => (
              <button
                key={tab}
                type="button"
                onClick={() => setFilter(tab)}
                className={`rounded-xl px-3 py-1.5 text-xs font-medium capitalize transition-colors ${
                  filter === tab
                    ? 'bg-[#B8FF5C]/15 text-[#B8FF5C] border border-[#B8FF5C]/30'
                    : 'bg-[#111512] text-[#9AA39B] border border-white/[0.08] hover:text-[#F3F5F2]'
                }`}
              >
                {tab}
              </button>
            ))}
          </div>

          {loading ? (
            <div className="space-y-2">
              {[1, 2, 3].map((i) => (
                <div key={i} className="h-16 rounded-2xl bg-white/[0.04] animate-pulse" />
              ))}
            </div>
          ) : memories.length === 0 ? (
            <div className="rounded-2xl bg-[#111512] border border-white/[0.08] p-8 text-center">
              <Brain className="w-6 h-6 text-[#9AA39B]/40 mx-auto mb-2" />
              <p className="text-sm text-[#F3F5F2]">No memories in this view.</p>
              <p className="text-xs text-[#9AA39B] mt-1">
                Add a memory above or approve suggestions detected during chat.
              </p>
            </div>
          ) : (
            <div className="space-y-2">
              {memories.map((mem) => (
                <div
                  key={mem.id}
                  className="rounded-2xl bg-[#111512] border border-white/[0.09] p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
                >
                  <div className="flex-1 min-w-0 space-y-1.5">
                    <div className="flex flex-wrap items-center gap-2 text-[11px]">
                      <span className="font-mono uppercase tracking-wider text-[#66E5B5]">
                        {mem.category}
                      </span>
                      <span
                        className={`rounded-md px-2 py-0.5 font-medium ${
                          mem.status === 'approved'
                            ? 'bg-[#B8FF5C]/15 text-[#B8FF5C]'
                            : mem.status === 'pending'
                            ? 'bg-amber-500/15 text-amber-300'
                            : 'bg-rose-500/15 text-rose-300'
                        }`}
                      >
                        {mem.status}
                      </span>
                      <span className="text-[#9AA39B]">{mem.source}</span>
                    </div>

                    {editingId === mem.id ? (
                      <div className="flex items-center gap-2 pt-1">
                        <input
                          type="text"
                          value={editContent}
                          onChange={(e) => setEditContent(e.target.value)}
                          className="flex-1 rounded-xl bg-[#090B0A] border border-[#B8FF5C]/50 px-3 py-1.5 text-sm text-[#F3F5F2] focus:outline-none"
                        />
                        <Button size="sm" variant="primary" onClick={() => void handleSaveEdit(mem.id)}>
                          Save
                        </Button>
                        <Button size="sm" variant="ghost" onClick={() => setEditingId(null)}>
                          Cancel
                        </Button>
                      </div>
                    ) : (
                      <p className="text-sm text-[#F3F5F2] leading-relaxed">{mem.content}</p>
                    )}
                  </div>

                  {editingId !== mem.id && (
                    <div className="flex items-center gap-1.5 shrink-0">
                      {mem.status !== 'approved' && (
                        <button
                          type="button"
                          onClick={() => void handleApprove(mem.id)}
                          className="inline-flex items-center gap-1 rounded-lg bg-[#B8FF5C]/15 hover:bg-[#B8FF5C]/25 text-[#B8FF5C] px-2.5 py-1.5 text-xs font-medium"
                        >
                          <Check className="w-3.5 h-3.5" />
                          <span>Approve</span>
                        </button>
                      )}
                      {mem.status === 'pending' && (
                        <button
                          type="button"
                          onClick={() => void handleReject(mem.id)}
                          className="inline-flex items-center gap-1 rounded-lg bg-white/[0.06] hover:bg-white/10 text-[#9AA39B] hover:text-[#F3F5F2] px-2.5 py-1.5 text-xs"
                        >
                          <X className="w-3.5 h-3.5" />
                          <span>Reject</span>
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => {
                          setEditingId(mem.id)
                          setEditContent(mem.content)
                        }}
                        aria-label="Edit memory"
                        className="p-2 rounded-lg text-[#9AA39B] hover:text-[#F3F5F2] hover:bg-white/[0.06]"
                      >
                        <Pencil className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleDelete(mem.id)}
                        aria-label="Delete memory"
                        className="p-2 rounded-lg text-[#9AA39B] hover:text-rose-400 hover:bg-rose-500/10"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
