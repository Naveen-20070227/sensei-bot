import React, { useMemo, useState } from 'react'
import { AnimatePresence, motion } from 'framer-motion'
import {
  Brain,
  Check,
  FlaskConical,
  LogOut,
  MessageSquare,
  PanelLeftClose,
  Pencil,
  Plus,
  Search,
  Settings,
  Trash2,
  X,
} from 'lucide-react'
import type { ConversationSummary, User } from '../../types'
import { SenseiLogo } from '../ui/SenseiLogo'
import { Modal } from '../ui/Modal'

export type ActiveWorkspace = 'chat' | 'memory' | 'optimization'

interface SidebarProps {
  user: User
  activeWorkspace: ActiveWorkspace
  onNavigateWorkspace: (ws: ActiveWorkspace) => void
  conversations: ConversationSummary[]
  activeConversationId: string | null
  searchQuery: string
  onSearchChange: (q: string) => void
  onNewChat: () => void
  onSelectConversation: (id: string) => void
  onRenameConversation: (id: string, title: string) => Promise<void>
  onDeleteConversation: (id: string) => Promise<void>
  onOpenSettings: () => void
  onLogout: () => Promise<void>
  desktopOpen: boolean
  onToggleDesktop: () => void
  mobileOpen: boolean
  onCloseMobile: () => void
  loadingList?: boolean
}

function groupConversationsByDate(items: ConversationSummary[]) {
  const now = new Date()
  const todayStart = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime()
  const yesterdayStart = todayStart - 86_400_000
  const sevenDaysStart = todayStart - 7 * 86_400_000

  const groups: { label: string; items: ConversationSummary[] }[] = [
    { label: 'Today', items: [] },
    { label: 'Yesterday', items: [] },
    { label: 'Previous 7 Days', items: [] },
    { label: 'Older', items: [] },
  ]

  for (const conv of items) {
    const ts = new Date(conv.updated_at).getTime()
    if (ts >= todayStart) groups[0].items.push(conv)
    else if (ts >= yesterdayStart) groups[1].items.push(conv)
    else if (ts >= sevenDaysStart) groups[2].items.push(conv)
    else groups[3].items.push(conv)
  }

  return groups.filter((g) => g.items.length > 0)
}

export const Sidebar: React.FC<SidebarProps> = ({
  user,
  activeWorkspace,
  onNavigateWorkspace,
  conversations,
  activeConversationId,
  searchQuery,
  onSearchChange,
  onNewChat,
  onSelectConversation,
  onRenameConversation,
  onDeleteConversation,
  onOpenSettings,
  onLogout,
  desktopOpen,
  onToggleDesktop,
  mobileOpen,
  onCloseMobile,
  loadingList = false,
}) => {
  const [editingId, setEditingId] = useState<string | null>(null)
  const [editingTitle, setEditingTitle] = useState('')
  const [deleteTarget, setDeleteTarget] = useState<ConversationSummary | null>(null)
  const [deleting, setDeleting] = useState(false)

  const grouped = useMemo(() => groupConversationsByDate(conversations), [conversations])

  const startRename = (conv: ConversationSummary) => {
    setEditingId(conv.id)
    setEditingTitle(conv.title)
  }

  const commitRename = async () => {
    if (!editingId) return
    const trimmed = editingTitle.trim()
    if (trimmed) await onRenameConversation(editingId, trimmed)
    setEditingId(null)
  }

  const confirmDelete = async () => {
    if (!deleteTarget) return
    setDeleting(true)
    try {
      await onDeleteConversation(deleteTarget.id)
      setDeleteTarget(null)
    } finally {
      setDeleting(false)
    }
  }

  const navItems: { id: ActiveWorkspace; label: string; icon: React.ReactNode }[] = [
    { id: 'chat', label: 'Conversations', icon: <MessageSquare className="w-3.5 h-3.5" /> },
    { id: 'memory', label: 'Memories', icon: <Brain className="w-3.5 h-3.5" /> },
    { id: 'optimization', label: 'Optimization Lab', icon: <FlaskConical className="w-3.5 h-3.5" /> },
  ]

  const sidebarBody = (isMobile: boolean) => (
    <div className="flex flex-col h-full bg-[#111512] border-r border-white/[0.09] w-[276px]">
      {/* Brand header */}
      <div className="flex items-center justify-between px-4 py-3.5 border-b border-white/[0.07]">
        <SenseiLogo size={30} />
        <button
          type="button"
          onClick={isMobile ? onCloseMobile : onToggleDesktop}
          className="rounded-lg p-1.5 text-[#9AA39B] hover:text-[#F3F5F2] hover:bg-white/[0.06] transition-colors"
          aria-label="Collapse sidebar"
          title="Collapse sidebar"
        >
          {isMobile ? <X className="w-4 h-4" /> : <PanelLeftClose className="w-4 h-4" />}
        </button>
      </div>

      {/* Workspace Navigation */}
      <div className="px-3 pt-3 pb-2 space-y-1 border-b border-white/[0.06]">
        {navItems.map((item) => {
          const active = activeWorkspace === item.id
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => {
                onNavigateWorkspace(item.id)
                if (isMobile) onCloseMobile()
              }}
              className={`w-full flex items-center gap-2.5 rounded-xl px-3 py-2 text-xs font-medium transition-colors min-h-[38px] ${
                active
                  ? 'bg-[#B8FF5C]/[0.12] text-[#B8FF5C] border border-[#B8FF5C]/25'
                  : 'text-[#9AA39B] hover:text-[#F3F5F2] hover:bg-white/[0.04] border border-transparent'
              }`}
            >
              {item.icon}
              <span>{item.label}</span>
            </button>
          )
        })}
      </div>

      {/* New Chat & Search */}
      <div className="p-3 space-y-2.5">
        <button
          type="button"
          onClick={() => {
            onNewChat()
            if (isMobile) onCloseMobile()
          }}
          className="w-full inline-flex items-center justify-center gap-2 rounded-xl bg-[#171C18] hover:bg-[#1f2620] border border-white/[0.1] px-3.5 py-2.5 text-sm font-medium text-[#F3F5F2] transition-colors"
        >
          <Plus className="w-4 h-4 text-[#B8FF5C]" />
          <span>New chat</span>
        </button>

        <div className="relative">
          <Search className="w-3.5 h-3.5 text-[#9AA39B] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
          <input
            type="search"
            value={searchQuery}
            onChange={(e) => onSearchChange(e.target.value)}
            placeholder="Search conversations..."
            aria-label="Search conversations"
            className="w-full rounded-xl bg-[#090B0A]/80 border border-white/[0.08] pl-8 pr-3 py-2 text-xs text-[#F3F5F2] placeholder:text-[#9AA39B]/60 focus:border-[#B8FF5C]/45 focus:outline-none transition-colors"
          />
        </div>
      </div>

      {/* Conversation List */}
      <div className="flex-1 overflow-y-auto px-2.5 pb-3 space-y-4">
        {loadingList ? (
          <div className="space-y-2 px-1.5 pt-2">
            {[1, 2, 3, 4].map((i) => (
              <div key={i} className="h-9 rounded-xl bg-white/[0.04] animate-pulse" />
            ))}
          </div>
        ) : grouped.length === 0 ? (
          <div className="px-3 py-8 text-center">
            <MessageSquare className="w-5 h-5 text-[#9AA39B]/40 mx-auto mb-2" />
            <p className="text-xs text-[#9AA39B]">
              {searchQuery.trim()
                ? 'No matching conversations.'
                : 'Your conversations will appear here.'}
            </p>
          </div>
        ) : (
          grouped.map((group) => (
            <div key={group.label}>
              <div className="px-2.5 mb-1.5 text-[11px] font-medium uppercase tracking-wider text-[#9AA39B]/75">
                {group.label}
              </div>
              <div className="space-y-0.5">
                {group.items.map((conv) => {
                  const isActive = conv.id === activeConversationId && activeWorkspace === 'chat'
                  const isEditing = editingId === conv.id

                  return (
                    <div
                      key={conv.id}
                      className={`group relative flex items-center rounded-xl transition-colors ${
                        isActive
                          ? 'bg-[#171C18] text-[#F3F5F2] border border-white/[0.08]'
                          : 'text-[#9AA39B] hover:text-[#F3F5F2] hover:bg-white/[0.04] border border-transparent'
                      }`}
                    >
                      {isEditing ? (
                        <div className="flex items-center gap-1 w-full px-2 py-1.5">
                          <input
                            type="text"
                            autoFocus
                            aria-label="Edit conversation title"
                            value={editingTitle}
                            onChange={(e) => setEditingTitle(e.target.value)}
                            onKeyDown={(e) => {
                              if (e.key === 'Enter') void commitRename()
                              if (e.key === 'Escape') setEditingId(null)
                            }}
                            className="flex-1 min-w-0 rounded-lg bg-[#090B0A] border border-[#B8FF5C]/50 px-2 py-1 text-xs text-[#F3F5F2] focus:outline-none"
                          />
                          <button
                            type="button"
                            onClick={() => void commitRename()}
                            className="p-1 text-[#B8FF5C] hover:bg-white/5 rounded"
                            aria-label="Save title"
                          >
                            <Check className="w-3.5 h-3.5" />
                          </button>
                          <button
                            type="button"
                            onClick={() => setEditingId(null)}
                            className="p-1 text-[#9AA39B] hover:text-[#F3F5F2] rounded"
                            aria-label="Cancel rename"
                          >
                            <X className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      ) : (
                        <>
                          <button
                            type="button"
                            onClick={() => {
                              onSelectConversation(conv.id)
                              if (isMobile) onCloseMobile()
                            }}
                            className="flex-1 min-w-0 text-left px-3 py-2 text-[13px] truncate"
                            title={conv.title}
                          >
                            {conv.title}
                          </button>
                          <div className="hidden group-hover:flex group-focus-within:flex items-center pr-1.5 gap-0.5">
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation()
                                startRename(conv)
                              }}
                              className="p-1 rounded-lg text-[#9AA39B] hover:text-[#F3F5F2] hover:bg-white/10 transition-colors"
                              aria-label="Rename conversation"
                              title="Rename"
                            >
                              <Pencil className="w-3.5 h-3.5" />
                            </button>
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation()
                                setDeleteTarget(conv)
                              }}
                              className="p-1 rounded-lg text-[#9AA39B] hover:text-rose-400 hover:bg-rose-500/10 transition-colors"
                              aria-label="Delete conversation"
                              title="Delete"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                            </button>
                          </div>
                        </>
                      )}
                    </div>
                  )
                })}
              </div>
            </div>
          ))
        )}
      </div>

      {/* User & Footer Actions */}
      <div className="border-t border-white/[0.08] p-3 space-y-1.5">
        <div className="flex items-center gap-2.5 px-2.5 py-2 rounded-xl bg-[#090B0A]/60 border border-white/[0.06]">
          <div className="w-7 h-7 rounded-full bg-gradient-to-br from-[#B8FF5C]/30 to-[#66E5B5]/30 border border-[#B8FF5C]/30 flex items-center justify-center text-xs font-semibold text-[#F3F5F2] uppercase shrink-0">
            {user.email.slice(0, 1)}
          </div>
          <div className="min-w-0 flex-1">
            <div className="text-xs font-medium text-[#F3F5F2] truncate">{user.email}</div>
            <div className="text-[10px] text-[#9AA39B]">Isolated workspace</div>
          </div>
        </div>

        <div className="grid grid-cols-2 gap-1.5">
          <button
            type="button"
            onClick={onOpenSettings}
            className="inline-flex items-center justify-center gap-1.5 rounded-xl px-2.5 py-2 text-xs text-[#9AA39B] hover:text-[#F3F5F2] hover:bg-white/[0.05] transition-colors"
          >
            <Settings className="w-3.5 h-3.5" />
            <span>Settings</span>
          </button>
          <button
            type="button"
            onClick={() => void onLogout()}
            className="inline-flex items-center justify-center gap-1.5 rounded-xl px-2.5 py-2 text-xs text-[#9AA39B] hover:text-rose-300 hover:bg-rose-500/10 transition-colors"
          >
            <LogOut className="w-3.5 h-3.5" />
            <span>Logout</span>
          </button>
        </div>
      </div>
    </div>
  )

  return (
    <>
      <AnimatePresence initial={false}>
        {desktopOpen && (
          <motion.aside
            initial={{ width: 0, opacity: 0 }}
            animate={{ width: 276, opacity: 1 }}
            exit={{ width: 0, opacity: 0 }}
            transition={{ duration: 0.2, ease: 'easeInOut' }}
            className="hidden lg:block shrink-0 overflow-hidden h-full"
          >
            {sidebarBody(false)}
          </motion.aside>
        )}
      </AnimatePresence>

      <AnimatePresence>
        {mobileOpen && (
          <div className="fixed inset-0 z-40 lg:hidden flex">
            <motion.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              className="fixed inset-0 bg-black/70 backdrop-blur-sm"
              onClick={onCloseMobile}
            />
            <motion.aside
              initial={{ x: -280 }}
              animate={{ x: 0 }}
              exit={{ x: -280 }}
              transition={{ duration: 0.2, ease: 'easeOut' }}
              className="relative z-10 h-full"
            >
              {sidebarBody(true)}
            </motion.aside>
          </div>
        )}
      </AnimatePresence>

      <Modal
        open={Boolean(deleteTarget)}
        title="Delete conversation?"
        description={
          deleteTarget
            ? `This will permanently delete "${deleteTarget.title}", its branches, and its attached files.`
            : undefined
        }
        onClose={() => !deleting && setDeleteTarget(null)}
      >
        <div className="flex items-center justify-end gap-2 mt-2">
          <button
            type="button"
            disabled={deleting}
            onClick={() => setDeleteTarget(null)}
            className="rounded-xl px-4 py-2 text-xs font-medium text-[#9AA39B] hover:text-[#F3F5F2] hover:bg-white/[0.06] transition-colors"
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={deleting}
            onClick={() => void confirmDelete()}
            className="rounded-xl bg-rose-500/90 hover:bg-rose-500 px-4 py-2 text-xs font-semibold text-white disabled:opacity-60 transition-colors"
          >
            {deleting ? 'Deleting...' : 'Delete'}
          </button>
        </div>
      </Modal>
    </>
  )
}
