import React, { useCallback, useEffect, useRef, useState } from 'react'
import {
  AlertCircle,
  Brain,
  Check,
  Menu,
  PanelLeftOpen,
  RotateCcw,
  Settings,
  X,
} from 'lucide-react'
import { useAuth } from '../contexts/AuthContext'
import { useToast } from '../contexts/ToastContext'
import {
  ApiError,
  chatApi,
  conversationsApi,
  filesApi,
  healthApi,
  memoriesApi,
} from '../services/api'
import type {
  ConversationSummary,
  HealthInfo,
  MemoryRecord,
  Message,
  UploadedFileRecord,
} from '../types'
import { Sidebar, type ActiveWorkspace } from '../components/layout/Sidebar'
import { SettingsModal } from '../components/layout/SettingsModal'
import { WelcomeView } from '../components/chat/WelcomeView'
import { MessageBubble } from '../components/chat/MessageBubble'
import { MessageComposer } from '../components/chat/MessageComposer'
import { MemoryWorkspace } from '../features/memories/MemoryWorkspace'
import { OptimizationDashboard } from '../features/evaluation/OptimizationDashboard'

export const WorkspacePage: React.FC = () => {
  const { user, logout } = useAuth()
  const { pushToast } = useToast()

  const [workspace, setWorkspace] = useState<ActiveWorkspace>('chat')
  const [desktopSidebarOpen, setDesktopSidebarOpen] = useState(true)
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false)
  const [settingsOpen, setSettingsOpen] = useState(false)

  const [health, setHealth] = useState<HealthInfo | null>(null)
  const [conversations, setConversations] = useState<ConversationSummary[]>([])
  const [loadingConvs, setLoadingConvs] = useState(true)
  const [searchQuery, setSearchQuery] = useState('')
  const [activeConversationId, setActiveConversationId] = useState<string | null>(null)
  const [messages, setMessages] = useState<Message[]>([])
  const [loadingMessages, setLoadingMessages] = useState(false)

  const [composerValue, setComposerValue] = useState('')
  const [attachments, setAttachments] = useState<UploadedFileRecord[]>([])
  const [uploadingFile, setUploadingFile] = useState(false)

  const [isGenerating, setIsGenerating] = useState(false)
  const [streamingAssistantId, setStreamingAssistantId] = useState<string | null>(null)
  const [streamError, setStreamError] = useState<{ message: string; retryText: string } | null>(null)
  const [pendingSuggestions, setPendingSuggestions] = useState<MemoryRecord[]>([])

  const [convSettings, setConvSettings] = useState({
    temperature: 0.6,
    max_tokens: 1536,
    use_memories: true,
  })

  const abortRef = useRef<AbortController | null>(null)
  const bottomRef = useRef<HTMLDivElement | null>(null)

  const loadHealth = useCallback(async () => {
    try {
      const h = await healthApi.get()
      setHealth(h)
    } catch {
      // Non-fatal
    }
  }, [])

  const loadConversations = useCallback(
    async (query?: string) => {
      setLoadingConvs(true)
      try {
        const list = await conversationsApi.list(query)
        setConversations(list)
      } catch (err) {
        pushToast(err instanceof ApiError ? err.message : 'Failed to load conversations.', 'error')
      } finally {
        setLoadingConvs(false)
      }
    },
    [pushToast]
  )

  useEffect(() => {
    void loadHealth()
  }, [loadHealth])

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void loadConversations(searchQuery)
    }, 180)
    return () => window.clearTimeout(timer)
  }, [searchQuery, loadConversations])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages.length, streamingAssistantId])

  const selectConversation = useCallback(
    async (id: string) => {
      setWorkspace('chat')
      setActiveConversationId(id)
      setStreamError(null)
      setLoadingMessages(true)
      try {
        const detail = await conversationsApi.get(id)
        setMessages(detail.messages)
        const s = detail.conversation.settings_json || {}
        setConvSettings({
          temperature: typeof s.temperature === 'number' ? s.temperature : 0.6,
          max_tokens: typeof s.max_tokens === 'number' ? s.max_tokens : 1536,
          use_memories: typeof s.use_memories === 'boolean' ? s.use_memories : true,
        })
      } catch (err) {
        pushToast(err instanceof ApiError ? err.message : 'Could not open conversation.', 'error')
      } finally {
        setLoadingMessages(false)
      }
    },
    [pushToast]
  )

  const handleNewChat = () => {
    abortRef.current?.abort()
    setIsGenerating(false)
    setStreamingAssistantId(null)
    setWorkspace('chat')
    setActiveConversationId(null)
    setMessages([])
    setAttachments([])
    setStreamError(null)
    setPendingSuggestions([])
  }

  const handleRenameConversation = async (id: string, title: string) => {
    try {
      const updated = await conversationsApi.rename(id, title)
      setConversations((prev) => prev.map((c) => (c.id === id ? updated : c)))
    } catch (err) {
      pushToast(err instanceof ApiError ? err.message : 'Could not rename conversation.', 'error')
    }
  }

  const handleDeleteConversation = async (id: string) => {
    try {
      await conversationsApi.remove(id)
      setConversations((prev) => prev.filter((c) => c.id !== id))
      if (activeConversationId === id) {
        handleNewChat()
      }
      pushToast('Conversation deleted.', 'info')
    } catch (err) {
      pushToast(err instanceof ApiError ? err.message : 'Could not delete conversation.', 'error')
    }
  }

  const handleUploadFile = async (file: File) => {
    setUploadingFile(true)
    try {
      const rec = await filesApi.upload(file, activeConversationId)
      setAttachments((prev) => [...prev, rec])
      if (rec.extraction_status === 'unsupported_vision') {
        pushToast(rec.error_message || 'Image uploaded; active model is text-only.', 'info')
      } else {
        pushToast(`Attached "${rec.original_filename}".`, 'success')
      }
    } catch (err) {
      pushToast(err instanceof ApiError ? err.message : 'File upload failed.', 'error')
    } finally {
      setUploadingFile(false)
    }
  }

  const handleRemoveAttachment = async (fileId: string) => {
    setAttachments((prev) => prev.filter((a) => a.id !== fileId))
    try {
      await filesApi.remove(fileId)
    } catch {
      // Ignore cleanup error
    }
  }

  const sendMessageText = async (rawText: string) => {
    const text = rawText.trim()
    if (!text || isGenerating) return

    setStreamError(null)
    setComposerValue('')
    setIsGenerating(true)

    const tempUserId = `temp-user-${Date.now()}`
    const tempAsstId = `temp-asst-${Date.now()}`
    const nowIso = new Date().toISOString()

    const optimisticUser: Message = {
      id: tempUserId,
      conversation_id: activeConversationId || 'pending',
      role: 'user',
      content: text,
      branch_group_id: tempUserId,
      branch_index: 1,
      is_active_branch: true,
      is_edited: false,
      attachments: attachments.map((a) => ({
        file_id: a.id,
        filename: a.original_filename,
        file_kind: a.file_kind,
        size_bytes: a.size_bytes,
        extraction_status: a.extraction_status,
      })),
      siblings: [],
      created_at: nowIso,
      updated_at: nowIso,
    }
    const optimisticAsst: Message = {
      id: tempAsstId,
      conversation_id: activeConversationId || 'pending',
      parent_message_id: tempUserId,
      role: 'assistant',
      content: '',
      branch_group_id: tempAsstId,
      branch_index: 1,
      is_active_branch: true,
      is_edited: false,
      attachments: [],
      siblings: [],
      created_at: nowIso,
      updated_at: nowIso,
    }

    const attachmentIds = attachments.map((a) => a.id)
    setAttachments([])
    setMessages((prev) => [...prev, optimisticUser, optimisticAsst])
    setStreamingAssistantId(tempAsstId)

    const controller = new AbortController()
    abortRef.current = controller

    try {
      await chatApi.stream(
        {
          conversation_id: activeConversationId,
          message: text,
          attachment_file_ids: attachmentIds,
          use_memories: convSettings.use_memories,
          temperature: convSettings.temperature,
          max_tokens: convSettings.max_tokens,
        },
        {
          onMeta(meta) {
            setActiveConversationId(meta.conversation_id)
            setMessages((prev) =>
              prev.map((m) => (m.id === tempUserId ? meta.user_message : m))
            )
          },
          onToken(delta) {
            setMessages((prev) =>
              prev.map((m) => (m.id === tempAsstId ? { ...m, content: m.content + delta } : m))
            )
          },
          onDone(donePayload) {
            setActiveConversationId(donePayload.conversation_id)
            setMessages((prev) =>
              prev.map((m) => {
                if (m.id === donePayload.user_message.id || m.id === tempUserId) {
                  return donePayload.user_message
                }
                if (m.id === tempAsstId) return donePayload.assistant_message
                return m
              })
            )
            if (donePayload.memory_suggestions?.length > 0) {
              setPendingSuggestions((prev) => [...prev, ...donePayload.memory_suggestions])
            }
            void loadConversations(searchQuery)
          },
        },
        controller.signal
      )
    } catch (err) {
      if (controller.signal.aborted) {
        setMessages((prev) => prev.filter((m) => m.id !== tempAsstId || m.content.length > 0))
      } else {
        const msg = err instanceof ApiError ? err.message : 'Streaming failed. Please retry.'
        setMessages((prev) => prev.filter((m) => m.id !== tempAsstId))
        setStreamError({ message: msg, retryText: text })
        pushToast(msg, 'error')
      }
    } finally {
      setIsGenerating(false)
      setStreamingAssistantId(null)
      abortRef.current = null
    }
  }

  const handleStopGenerating = () => {
    abortRef.current?.abort()
  }

  const handleEditUserMessage = async (messageId: string, newContent: string) => {
    if (!activeConversationId || isGenerating) return
    setIsGenerating(true)
    try {
      const res = await chatApi.editMessage(activeConversationId, messageId, newContent, true)
      setMessages(res.messages)
      void loadConversations(searchQuery)
      pushToast('Created new conversation branch from edited message.', 'success')
    } catch (err) {
      pushToast(err instanceof ApiError ? err.message : 'Failed to edit message.', 'error')
    } finally {
      setIsGenerating(false)
    }
  }

  const handleRegenerate = async (parentUserMessageId: string) => {
    if (!activeConversationId || isGenerating) return
    setIsGenerating(true)
    try {
      const res = await chatApi.regenerate(activeConversationId, parentUserMessageId)
      setMessages(res.messages)
      void loadConversations(searchQuery)
      pushToast('Generated alternate response branch.', 'success')
    } catch (err) {
      pushToast(err instanceof ApiError ? err.message : 'Regeneration failed.', 'error')
    } finally {
      setIsGenerating(false)
    }
  }

  const handleSwitchBranch = async (messageId: string) => {
    if (!activeConversationId || isGenerating) return
    try {
      const updatedThread = await conversationsApi.activateBranch(activeConversationId, messageId)
      setMessages(updatedThread)
    } catch (err) {
      pushToast(err instanceof ApiError ? err.message : 'Could not switch branch.', 'error')
    }
  }

  const handleSuggestionAction = async (memId: string, approve: boolean) => {
    try {
      if (approve) {
        await memoriesApi.approve(memId)
        pushToast('Memory approved and saved.', 'success')
      } else {
        await memoriesApi.reject(memId)
      }
      setPendingSuggestions((prev) => prev.filter((m) => m.id !== memId))
    } catch (err) {
      pushToast(err instanceof ApiError ? err.message : 'Action failed.', 'error')
    }
  }

  const handleSaveSettings = async (patch: {
    temperature: number
    max_tokens: number
    use_memories: boolean
  }) => {
    setConvSettings(patch)
    if (activeConversationId) {
      await conversationsApi.updateSettings(activeConversationId, patch)
    }
    pushToast('Settings updated.', 'success')
  }

  if (!user) return null

  const activeConv = conversations.find((c) => c.id === activeConversationId)

  return (
    <div className="h-screen flex bg-[#090B0A] text-[#F3F5F2] overflow-hidden">
      <Sidebar
        user={user}
        activeWorkspace={workspace}
        onNavigateWorkspace={(ws) => setWorkspace(ws)}
        conversations={conversations}
        activeConversationId={activeConversationId}
        searchQuery={searchQuery}
        onSearchChange={setSearchQuery}
        onNewChat={handleNewChat}
        onSelectConversation={(id) => void selectConversation(id)}
        onRenameConversation={handleRenameConversation}
        onDeleteConversation={handleDeleteConversation}
        onOpenSettings={() => setSettingsOpen(true)}
        onLogout={logout}
        desktopOpen={desktopSidebarOpen}
        onToggleDesktop={() => setDesktopSidebarOpen((v) => !v)}
        mobileOpen={mobileSidebarOpen}
        onCloseMobile={() => setMobileSidebarOpen(false)}
        loadingList={loadingConvs}
      />

      <div className="flex-1 flex flex-col min-w-0 h-full relative">
        {/* Top bar */}
        <header className="h-14 shrink-0 border-b border-white/[0.08] px-3 sm:px-5 flex items-center justify-between gap-3 bg-[#090B0A]/90 backdrop-blur-md">
          <div className="flex items-center gap-2.5 min-w-0">
            <button
              type="button"
              onClick={() => setMobileSidebarOpen(true)}
              className="lg:hidden rounded-lg p-2 text-[#9AA39B] hover:text-[#F3F5F2] hover:bg-white/[0.06]"
              aria-label="Open navigation"
            >
              <Menu className="w-4 h-4" />
            </button>
            {!desktopSidebarOpen && (
              <button
                type="button"
                onClick={() => setDesktopSidebarOpen(true)}
                className="hidden lg:inline-flex rounded-lg p-2 text-[#9AA39B] hover:text-[#F3F5F2] hover:bg-white/[0.06]"
                aria-label="Expand sidebar"
              >
                <PanelLeftOpen className="w-4 h-4" />
              </button>
            )}
            <span className="text-sm font-medium text-[#F3F5F2] truncate">
              {workspace === 'memory'
                ? 'Memory & Personalization'
                : workspace === 'optimization'
                ? 'LLM Optimization Lab'
                : activeConv?.title || 'New conversation'}
            </span>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            {health && (
              <span className="hidden sm:inline-flex items-center gap-1.5 rounded-lg bg-[#111512] border border-white/[0.08] px-2.5 py-1 text-[11px] font-mono text-[#9AA39B]">
                <span
                  className={`w-1.5 h-1.5 rounded-full ${
                    health.provider_mode === 'live' ? 'bg-[#B8FF5C]' : 'bg-amber-400'
                  }`}
                />
                {health.model_id.split('/').pop()}
              </span>
            )}
            <button
              type="button"
              onClick={() => setSettingsOpen(true)}
              aria-label="Assistant settings"
              className="rounded-lg p-2 text-[#9AA39B] hover:text-[#F3F5F2] hover:bg-white/[0.06]"
            >
              <Settings className="w-4 h-4" />
            </button>
          </div>
        </header>

        {workspace === 'memory' ? (
          <MemoryWorkspace />
        ) : workspace === 'optimization' ? (
          <OptimizationDashboard />
        ) : (
          <>
            <main className="flex-1 overflow-y-auto px-3 sm:px-6">
              {loadingMessages ? (
                <div className="max-w-3xl mx-auto py-8 space-y-4">
                  <div className="h-14 w-2/3 ml-auto rounded-2xl bg-white/[0.04] animate-pulse" />
                  <div className="h-24 w-4/5 rounded-2xl bg-white/[0.04] animate-pulse" />
                </div>
              ) : messages.length === 0 ? (
                <WelcomeView
                  onSelectPrompt={(p) => void sendMessageText(p)}
                  modelId={health?.model_id}
                  activeStrategy={health?.active_production_strategy}
                />
              ) : (
                <div className="max-w-3xl mx-auto py-6 space-y-6">
                  {messages.map((msg) => (
                    <MessageBubble
                      key={msg.id}
                      message={msg}
                      isStreaming={msg.id === streamingAssistantId}
                      onRegenerate={(userMsgId) => void handleRegenerate(userMsgId)}
                      onEditUserMessage={handleEditUserMessage}
                      onSwitchBranch={handleSwitchBranch}
                    />
                  ))}

                  {pendingSuggestions.length > 0 && (
                    <div className="rounded-2xl bg-[#111512] border border-[#B8FF5C]/30 p-3.5 space-y-2">
                      <div className="flex items-center gap-2 text-xs font-medium text-[#B8FF5C]">
                        <Brain className="w-4 h-4" />
                        <span>Suggested memory to save (requires your approval)</span>
                      </div>
                      {pendingSuggestions.map((sug) => (
                        <div
                          key={sug.id}
                          className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 rounded-xl bg-[#090B0A] border border-white/[0.08] px-3 py-2 text-xs"
                        >
                          <span className="text-[#F3F5F2]">{sug.content}</span>
                          <div className="flex items-center gap-1.5 shrink-0">
                            <button
                              type="button"
                              onClick={() => void handleSuggestionAction(sug.id, true)}
                              className="inline-flex items-center gap-1 rounded-lg bg-[#B8FF5C] text-[#090B0A] px-2.5 py-1 font-semibold"
                            >
                              <Check className="w-3 h-3" />
                              <span>Save</span>
                            </button>
                            <button
                              type="button"
                              onClick={() => void handleSuggestionAction(sug.id, false)}
                              className="inline-flex items-center gap-1 rounded-lg bg-white/[0.07] text-[#9AA39B] hover:text-[#F3F5F2] px-2.5 py-1"
                            >
                              <X className="w-3 h-3" />
                              <span>Dismiss</span>
                            </button>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}

                  {streamError && (
                    <div className="rounded-xl bg-rose-500/10 border border-rose-500/35 px-4 py-3 flex items-center justify-between gap-3 text-xs text-rose-200">
                      <div className="flex items-center gap-2">
                        <AlertCircle className="w-4 h-4 text-rose-400 shrink-0" />
                        <span>{streamError.message}</span>
                      </div>
                      <button
                        type="button"
                        onClick={() => void sendMessageText(streamError.retryText)}
                        className="inline-flex items-center gap-1 rounded-lg bg-rose-500/25 hover:bg-rose-500/35 px-2.5 py-1 font-medium text-white shrink-0"
                      >
                        <RotateCcw className="w-3 h-3" />
                        <span>Retry</span>
                      </button>
                    </div>
                  )}
                  <div ref={bottomRef} />
                </div>
              )}
            </main>

            <MessageComposer
              value={composerValue}
              onChange={setComposerValue}
              onSend={() => void sendMessageText(composerValue)}
              onStop={handleStopGenerating}
              isGenerating={isGenerating}
              attachments={attachments}
              uploadingFile={uploadingFile}
              onUploadFile={handleUploadFile}
              onRemoveAttachment={(id) => void handleRemoveAttachment(id)}
              supportsImages={Boolean(health?.supports_images && health?.vision_verified)}
            />
          </>
        )}
      </div>

      <SettingsModal
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        health={health}
        activeConversationId={activeConversationId}
        currentSettings={convSettings}
        onSaveSettings={handleSaveSettings}
      />
    </div>
  )
}
