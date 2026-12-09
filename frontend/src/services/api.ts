import type {
  AuthResponse,
  ContextDiagnostics,
  ConversationDetail,
  ConversationSummary,
  DatasetSummary,
  DiscoveryNode,
  EvaluationResult,
  EvaluationRun,
  HealthInfo,
  MemoryRecord,
  Message,
  PromotionRecord,
  StrategyVersion,
  UploadedFileRecord,
  User,
} from '../types'

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, '') || ''

let memoryCsrfToken = ''

export function setCsrfToken(token: string) {
  memoryCsrfToken = token
}

function readCookie(name: string): string {
  const match = document.cookie.match(new RegExp(`(^| )${name}=([^;]+)`))
  return match ? decodeURIComponent(match[2]) : ''
}

function getCsrfToken(): string {
  return readCookie('sensei_csrf_token') || memoryCsrfToken
}

export class ApiError extends Error {
  status: number

  constructor(message: string, status: number) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

async function parseErrorDetail(res: Response): Promise<string> {
  try {
    const data = await res.json()
    if (typeof data?.detail === 'string') return data.detail
    if (Array.isArray(data?.detail) && data.detail[0]?.msg) {
      return String(data.detail[0].msg)
    }
  } catch {
    // Ignore parse error
  }
  return `Request failed (${res.status}).`
}

async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method || 'GET').toUpperCase()
  const headers = new Headers(init.headers)
  if (!(init.body instanceof FormData) && !headers.has('Content-Type') && init.body) {
    headers.set('Content-Type', 'application/json')
  }
  if (['POST', 'PUT', 'PATCH', 'DELETE'].includes(method)) {
    const csrf = getCsrfToken()
    if (csrf) headers.set('X-CSRF-Token', csrf)
  }

  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
    credentials: 'include',
  })

  if (!res.ok) {
    throw new ApiError(await parseErrorDetail(res), res.status)
  }

  if (res.status === 204) {
    return undefined as T
  }
  return (await res.json()) as T
}

export const authApi = {
  async register(email: string, password: string, confirmPassword: string): Promise<AuthResponse> {
    const data = await apiFetch<AuthResponse>('/api/auth/register', {
      method: 'POST',
      body: JSON.stringify({ email, password, confirm_password: confirmPassword }),
    })
    setCsrfToken(data.csrf_token)
    return data
  },

  async login(email: string, password: string): Promise<AuthResponse> {
    const data = await apiFetch<AuthResponse>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    })
    setCsrfToken(data.csrf_token)
    return data
  },

  async logout(): Promise<void> {
    await apiFetch<{ message: string }>('/api/auth/logout', { method: 'POST' })
    setCsrfToken('')
  },

  async me(): Promise<User> {
    const res = await fetch(`${API_BASE}/api/auth/me`, { credentials: 'include' })
    if (!res.ok) {
      throw new ApiError(await parseErrorDetail(res), res.status)
    }
    const headerCsrf = res.headers.get('X-CSRF-Token')
    if (headerCsrf) setCsrfToken(headerCsrf)
    return (await res.json()) as User
  },
}

export const healthApi = {
  get(): Promise<HealthInfo> {
    return apiFetch<HealthInfo>('/api/health')
  },
}

export const conversationsApi = {
  list(query?: string): Promise<ConversationSummary[]> {
    const qs = query?.trim() ? `?q=${encodeURIComponent(query.trim())}` : ''
    return apiFetch<ConversationSummary[]>(`/api/conversations${qs}`)
  },

  create(title?: string): Promise<ConversationDetail> {
    return apiFetch<ConversationDetail>('/api/conversations', {
      method: 'POST',
      body: JSON.stringify({ title }),
    })
  },

  get(id: string): Promise<ConversationDetail> {
    return apiFetch<ConversationDetail>(`/api/conversations/${encodeURIComponent(id)}`)
  },

  rename(id: string, title: string): Promise<ConversationSummary> {
    return apiFetch<ConversationSummary>(`/api/conversations/${encodeURIComponent(id)}`, {
      method: 'PATCH',
      body: JSON.stringify({ title }),
    })
  },

  updateSettings(
    id: string,
    patch: {
      temperature?: number
      max_tokens?: number
      context_budget_tokens?: number
      use_memories?: boolean
      system_instruction_override?: string
    }
  ): Promise<ConversationSummary> {
    return apiFetch<ConversationSummary>(`/api/conversations/${encodeURIComponent(id)}/settings`, {
      method: 'PATCH',
      body: JSON.stringify(patch),
    })
  },

  remove(id: string): Promise<void> {
    return apiFetch<void>(`/api/conversations/${encodeURIComponent(id)}`, { method: 'DELETE' })
  },

  activateBranch(conversationId: string, messageId: string): Promise<Message[]> {
    return apiFetch<Message[]>(
      `/api/conversations/${encodeURIComponent(conversationId)}/branches/activate`,
      {
        method: 'POST',
        body: JSON.stringify({ message_id: messageId }),
      }
    )
  },

  getContextDiagnostics(conversationId: string): Promise<Record<string, any>> {
    return apiFetch<Record<string, any>>(
      `/api/conversations/${encodeURIComponent(conversationId)}/context`
    )
  },
}

export interface StreamHandlers {
  onMeta?: (meta: {
    conversation_id: string
    conversation_title: string
    model: string
    is_mock: boolean
    user_message: Message
    diagnostics: ContextDiagnostics
  }) => void
  onToken: (delta: string) => void
  onDone: (payload: {
    conversation_id: string
    conversation_title: string
    user_message: Message
    assistant_message: Message
    memory_suggestions: MemoryRecord[]
    model: string
  }) => void
}

export const chatApi = {
  async stream(
    payload: {
      conversation_id?: string | null
      parent_message_id?: string | null
      message: string
      attachment_file_ids?: string[]
      use_memories?: boolean
      temperature?: number
      max_tokens?: number
    },
    handlers: StreamHandlers,
    signal?: AbortSignal
  ): Promise<void> {
    const headers = new Headers({ 'Content-Type': 'application/json' })
    const csrf = getCsrfToken()
    if (csrf) headers.set('X-CSRF-Token', csrf)

    const res = await fetch(`${API_BASE}/api/chat/stream`, {
      method: 'POST',
      headers,
      credentials: 'include',
      body: JSON.stringify(payload),
      signal,
    })

    if (!res.ok) {
      throw new ApiError(await parseErrorDetail(res), res.status)
    }
    if (!res.body) {
      throw new ApiError('Streaming is not supported by this browser.', 500)
    }

    const reader = res.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''
    let receivedDone = false

    const processBlock = (block: string) => {
      const lines = block.split('\n')
      let eventName = 'message'
      const dataLines: string[] = []
      for (const line of lines) {
        if (line.startsWith('event:')) eventName = line.slice(6).trim()
        else if (line.startsWith('data:')) dataLines.push(line.slice(5).trim())
      }
      if (dataLines.length === 0) return
      const parsed = JSON.parse(dataLines.join('\n'))
      if (eventName === 'meta') handlers.onMeta?.(parsed)
      else if (eventName === 'token' && typeof parsed.delta === 'string') handlers.onToken(parsed.delta)
      else if (eventName === 'done') {
        receivedDone = true
        handlers.onDone(parsed)
      } else if (eventName === 'error') {
        throw new ApiError(parsed.detail || 'Generation error.', parsed.status_code || 502)
      }
    }

    try {
      while (true) {
        const { done, value } = await reader.read()
        if (done) break
        buffer += decoder.decode(value, { stream: true })
        let idx = buffer.indexOf('\n\n')
        while (idx !== -1) {
          const block = buffer.slice(0, idx).trim()
          buffer = buffer.slice(idx + 2)
          if (block) processBlock(block)
          idx = buffer.indexOf('\n\n')
        }
      }
      if (buffer.trim()) processBlock(buffer.trim())
      if (!receivedDone && !signal?.aborted) {
        throw new ApiError('Stream ended unexpectedly before completion.', 502)
      }
    } finally {
      reader.releaseLock()
    }
  },

  editMessage(
    conversationId: string,
    messageId: string,
    content: string,
    regenerate = true
  ): Promise<{ conversation_id: string; messages: Message[] }> {
    return apiFetch(
      `/api/conversations/${encodeURIComponent(conversationId)}/messages/${encodeURIComponent(messageId)}/edit`,
      {
        method: 'POST',
        body: JSON.stringify({ content, regenerate }),
      }
    )
  },

  regenerate(
    conversationId: string,
    targetUserMessageId: string
  ): Promise<{ conversation_id: string; assistant_message: Message; messages: Message[] }> {
    return apiFetch(`/api/conversations/${encodeURIComponent(conversationId)}/regenerate`, {
      method: 'POST',
      body: JSON.stringify({ target_user_message_id: targetUserMessageId }),
    })
  },
}

export const memoriesApi = {
  list(status?: string): Promise<MemoryRecord[]> {
    const qs = status ? `?status=${encodeURIComponent(status)}` : ''
    return apiFetch<MemoryRecord[]>(`/api/memories${qs}`)
  },
  create(payload: { content: string; category: string; status?: 'approved' | 'pending' }): Promise<MemoryRecord> {
    return apiFetch<MemoryRecord>('/api/memories', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },
  update(
    id: string,
    payload: { content?: string; category?: string; status?: 'approved' | 'pending' | 'rejected' }
  ): Promise<MemoryRecord> {
    return apiFetch<MemoryRecord>(`/api/memories/${encodeURIComponent(id)}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    })
  },
  approve(id: string): Promise<MemoryRecord> {
    return apiFetch<MemoryRecord>(`/api/memories/${encodeURIComponent(id)}/approve`, { method: 'POST' })
  },
  reject(id: string): Promise<MemoryRecord> {
    return apiFetch<MemoryRecord>(`/api/memories/${encodeURIComponent(id)}/reject`, { method: 'POST' })
  },
  remove(id: string): Promise<void> {
    return apiFetch<void>(`/api/memories/${encodeURIComponent(id)}`, { method: 'DELETE' })
  },
  previewRetrieval(query: string, top_k = 5): Promise<{
    query: string
    matches: { memory: MemoryRecord; relevance_score: number }[]
  }> {
    return apiFetch('/api/memories/preview-retrieval', {
      method: 'POST',
      body: JSON.stringify({ query, top_k }),
    })
  },
}

export const filesApi = {
  upload(file: File, conversationId?: string | null): Promise<UploadedFileRecord> {
    const form = new FormData()
    form.append('file', file)
    if (conversationId) form.append('conversation_id', conversationId)
    return apiFetch<UploadedFileRecord>('/api/files/upload', {
      method: 'POST',
      body: form,
    })
  },
  list(conversationId?: string): Promise<UploadedFileRecord[]> {
    const qs = conversationId ? `?conversation_id=${encodeURIComponent(conversationId)}` : ''
    return apiFetch<UploadedFileRecord[]>(`/api/files${qs}`)
  },
  remove(id: string): Promise<void> {
    return apiFetch<void>(`/api/files/${encodeURIComponent(id)}`, { method: 'DELETE' })
  },
}

export const optimizationApi = {
  datasets(): Promise<DatasetSummary[]> {
    return apiFetch<DatasetSummary[]>('/api/optimization/datasets')
  },
  strategies(): Promise<StrategyVersion[]> {
    return apiFetch<StrategyVersion[]>('/api/optimization/strategies')
  },
  runs(): Promise<EvaluationRun[]> {
    return apiFetch<EvaluationRun[]>('/api/optimization/runs')
  },
  createRun(payload: {
    dataset_id?: string
    search_policy: 'ucb' | 'beam' | 'baseline'
    provider_mode: 'mock' | 'live'
    budget_max_rollouts: number
    budget_max_seconds?: number
  }): Promise<EvaluationRun> {
    return apiFetch<EvaluationRun>('/api/optimization/runs', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
  },
  getTree(runId: string): Promise<DiscoveryNode[]> {
    return apiFetch<DiscoveryNode[]>(`/api/optimization/runs/${encodeURIComponent(runId)}/tree`)
  },
  getResults(runId: string): Promise<EvaluationResult[]> {
    return apiFetch<EvaluationResult[]>(`/api/optimization/runs/${encodeURIComponent(runId)}/results`)
  },
  promote(runId: string, minQualityThreshold = 0.7): Promise<PromotionRecord> {
    return apiFetch<PromotionRecord>(`/api/optimization/runs/${encodeURIComponent(runId)}/promote`, {
      method: 'POST',
      body: JSON.stringify({ min_quality_threshold: minQualityThreshold }),
    })
  },
  replayStats(): Promise<{
    total_entries: number
    active_entries: number
    invalidated_entries: number
    total_replay_hits: number
  }> {
    return apiFetch('/api/optimization/replay/stats')
  },
  invalidateReplay(): Promise<{ invalidated_count: number }> {
    return apiFetch('/api/optimization/replay/invalidate', { method: 'POST' })
  },
  promotions(): Promise<PromotionRecord[]> {
    return apiFetch<PromotionRecord[]>('/api/optimization/promotions')
  },
  comparePolicies(): Promise<{ runs: EvaluationRun[] }> {
    return apiFetch('/api/optimization/compare-policies', { method: 'POST' })
  },
}
