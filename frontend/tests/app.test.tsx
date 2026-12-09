import { describe, expect, it, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { AuthProvider } from '../src/contexts/AuthContext'
import { ToastProvider } from '../src/contexts/ToastContext'
import { LoginPage } from '../src/pages/LoginPage'
import { RegisterPage } from '../src/pages/RegisterPage'
import { MarkdownMessage } from '../src/components/chat/MarkdownMessage'
import { MessageBubble } from '../src/components/chat/MessageBubble'
import { MemoryWorkspace } from '../src/features/memories/MemoryWorkspace'
import { OptimizationDashboard } from '../src/features/evaluation/OptimizationDashboard'
import { MessageComposer } from '../src/components/chat/MessageComposer'

function mockJson(data: unknown, status = 200) {
  return Promise.resolve(
    new Response(JSON.stringify(data), {
      status,
      headers: { 'Content-Type': 'application/json' },
    })
  )
}

describe('Sensei Bot Frontend Unit & Integration Tests', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
  })

  it('validates registration password mismatch and submits login', async () => {
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockImplementation((input) => {
      const url = String(input)
      if (url.includes('/api/auth/me')) return mockJson({ detail: 'Unauthorized' }, 401)
      if (url.includes('/api/auth/login')) {
        return mockJson({
          user: { id: 'u1', email: 'dev@example.com', created_at: new Date().toISOString() },
          csrf_token: 'csrf-123',
        })
      }
      return mockJson({})
    })

    const user = userEvent.setup({ delay: null })
    render(
      <MemoryRouter initialEntries={['/register']}>
        <ToastProvider>
          <AuthProvider>
            <Routes>
              <Route path="/register" element={<RegisterPage />} />
              <Route path="/login" element={<LoginPage />} />
              <Route path="/" element={<div>DashboardHome</div>} />
            </Routes>
          </AuthProvider>
        </ToastProvider>
      </MemoryRouter>
    )

    await user.type(screen.getByLabelText(/Email address/i), 'dev@example.com')
    await user.type(screen.getByLabelText(/^Password$/i), 'Password123')
    await user.type(screen.getByLabelText(/Confirm password/i), 'Different123')
    await user.click(screen.getByRole('button', { name: /Create account/i }))
    expect(await screen.findByRole('alert')).toHaveTextContent(/do not match/i)

    await user.click(screen.getByRole('link', { name: /Sign in/i }))
    await user.type(screen.getByLabelText(/Email address/i), 'dev@example.com')
    await user.type(screen.getByLabelText(/^Password$/i), 'Password123')
    await user.click(screen.getByRole('button', { name: /Sign in/i }))
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith('/api/auth/login', expect.anything()))
  })

  it('renders Markdown tables, code blocks, and safe links without unsafe HTML', () => {
    const md = [
      '### Comparison Table',
      '',
      '| Engine | Mode |',
      '| --- | --- |',
      '| Nemotron | Text |',
      '',
      '```ts',
      'const x: number = 42;',
      '```',
      '',
      '[Safe Link](https://example.com) · [Unsafe](javascript:alert(1))',
    ].join('\n')

    render(<MarkdownMessage content={md} />)
    expect(screen.getByText('Comparison Table')).toBeInTheDocument()
    expect(screen.getByText('Nemotron')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Copy/i })).toBeInTheDocument()
    const safeLink = screen.getByRole('link', { name: 'Safe Link' })
    expect(safeLink).toHaveAttribute('href', 'https://example.com')
    expect(screen.queryByRole('link', { name: 'Unsafe' })).not.toBeInTheDocument()
  })

  it('renders branch switcher and context diagnostics on MessageBubble', async () => {
    const user = userEvent.setup({ delay: null })
    const onSwitchBranch = vi.fn().mockResolvedValue(undefined)
    render(
      <MessageBubble
        message={{
          id: 'm2',
          conversation_id: 'c1',
          parent_message_id: 'm1',
          role: 'assistant',
          content: 'Branch 2 response',
          branch_group_id: 'g1',
          branch_index: 2,
          is_active_branch: true,
          is_edited: false,
          attachments: [],
          model_id: 'nvidia/nemotron-3-ultra-550b-a55b:free',
          context_diagnostics: {
            model_id: 'nvidia/nemotron-3-ultra-550b-a55b:free',
            strategy_version: 'baseline-v1',
            context_window: 262144,
            reserved_output_tokens: 1536,
            available_input_budget: 196000,
            total_input_tokens: 340,
            system_tokens: 120,
            memory_tokens: 40,
            summary_tokens: 0,
            historical_tokens: 0,
            recent_tokens: 150,
            attachment_tokens: 0,
            current_message_tokens: 30,
            memories_used: ['Prefer TypeScript'],
            memory_ids_used: ['mem-1'],
            historical_message_ids: [],
            recent_message_ids: ['m0'],
            summary_used: false,
            summary_covered_count: 0,
            evicted_message_count: 0,
            attachments_included: [],
            ttft_ms: 120,
            latency_ms: 340,
          },
          siblings: [
            { message_id: 'm1_old', branch_index: 1, is_active: false, created_at: new Date().toISOString() },
            { message_id: 'm2', branch_index: 2, is_active: true, created_at: new Date().toISOString() },
          ],
          created_at: new Date().toISOString(),
          updated_at: new Date().toISOString(),
        }}
        onSwitchBranch={onSwitchBranch}
      />
    )

    expect(screen.getByText('2/2')).toBeInTheDocument()
    await user.click(screen.getByLabelText('Previous branch'))
    expect(onSwitchBranch).toHaveBeenCalledWith('m1_old')

    await user.click(screen.getByRole('button', { name: /Context \(340 tok\)/i }))
    expect(screen.getByText(/Context Assembly Diagnostics/i)).toBeInTheDocument()
    expect(screen.getByText(/Prefer TypeScript/i)).toBeInTheDocument()
  })

  it('renders attachments and stop button in MessageComposer', () => {
    const onStop = vi.fn()
    render(
      <MessageComposer
        value="Hello"
        onChange={() => {}}
        onSend={() => {}}
        onStop={onStop}
        isGenerating={true}
        attachments={[
          {
            id: 'f1',
            original_filename: 'spec.pdf',
            mime_type: 'application/pdf',
            file_kind: 'pdf',
            size_bytes: 1024,
            extraction_status: 'ready',
            created_at: new Date().toISOString(),
          },
        ]}
        uploadingFile={false}
        onUploadFile={async () => {}}
        onRemoveAttachment={() => {}}
      />
    )
    expect(screen.getByText('spec.pdf')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Stop generating/i })).toBeInTheDocument()
  })

  it('loads and approves memories in MemoryWorkspace', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation((input) => {
      const url = String(input)
      if (url.includes('/approve')) {
        return mockJson({
          id: 'mem-1',
          content: 'Prefer concise answers',
          category: 'preference',
          status: 'approved',
          source: 'suggested',
          confidence: 0.82,
          created_at: new Date().toISOString(),
          updated_at: new Date().toISOString(),
        })
      }
      return mockJson([
        {
          id: 'mem-1',
          content: 'Prefer concise answers',
          category: 'preference',
          status: 'pending',
          source: 'suggested',
          confidence: 0.82,
          created_at: new Date().toISOString(),
          updated_at: new Date().toISOString(),
        },
      ])
    })

    const user = userEvent.setup({ delay: null })
    render(
      <ToastProvider>
        <MemoryWorkspace />
      </ToastProvider>
    )

    expect(await screen.findByText('Prefer concise answers')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Approve' }))
    await waitFor(() => expect(screen.getByText(/Memory & Personalization/i)).toBeInTheDocument())
  })

  it('renders real OptimizationDashboard run history, discovery tree, and results', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation((input) => {
      const url = String(input)
      if (url.includes('/datasets')) {
        return mockJson([
          {
            id: 'ds1',
            name: 'Sensei Benchmark',
            version: '1.0.0',
            description: 'Benchmark',
            total_cases: 15,
            splits: { train: 8, held_out: 4, adversarial: 3 },
            is_global: true,
          },
        ])
      }
      if (url.includes('/strategies')) {
        return mockJson([
          {
            id: 's1',
            version_tag: 'baseline-v1',
            name: 'Baseline',
            system_prompt_template: 'Base',
            context_budget_ratio: 0.75,
            recent_turns_window: 8,
            historical_top_k: 4,
            memory_top_k: 5,
            summarization_threshold_ratio: 0.65,
            summarization_style: 'structured_facts',
            temperature: 0.6,
            max_tokens: 1536,
            config_hash: 'abc',
            is_active_production: true,
            created_at: new Date().toISOString(),
          },
        ])
      }
      if (url.endsWith('/runs')) {
        return mockJson([
          {
            id: 'run1',
            dataset_id: 'ds1',
            baseline_strategy_id: 's1',
            best_strategy_id: 's1',
            search_policy: 'ucb',
            provider_mode: 'mock',
            status: 'completed',
            budget_max_rollouts: 4,
            budget_max_seconds: 60,
            rollouts_completed: 4,
            best_node_id: 'n1',
            baseline_score: 0.88,
            best_score: 0.91,
            cache_hits: 2,
            cache_misses: 8,
            validation_passed: true,
            summary_json: { best_held_out: { quality_score: 0.92 } },
            created_at: new Date().toISOString(),
          },
        ])
      }
      if (url.includes('/tree')) {
        return mockJson([
          {
            node_id: 'n1',
            run_id: 'run1',
            parent_id: null,
            depth: 0,
            state_snapshot_ref: 'snapshots/run1/n1.json',
            state_hash: 'h1',
            action_taken: 'seed_baseline',
            strategy_version: 'baseline-v1',
            strategy_version_id: 's1',
            test_case_id: 'split:train',
            reward: 0.91,
            reward_components: { quality_score: 0.92, context_retention: 0.95, memory_f1: 1.0, safety_score: 1.0, efficiency_score: 0.82 },
            wall_clock_sec: 0.25,
            tokens_used: 420,
            evaluation_status: 'evaluated',
            visit_count: 1,
            created_at: new Date().toISOString(),
          },
        ])
      }
      if (url.includes('/results')) {
        return mockJson([
          {
            id: 'res1',
            run_id: 'run1',
            node_id: 'n1',
            test_case_id: 'train-multi-turn-01',
            category: 'multi_turn_retention',
            split: 'train',
            strategy_version_id: 's1',
            passed: true,
            task_success: 1.0,
            context_retention: 1.0,
            memory_precision: 1.0,
            memory_recall: 1.0,
            groundedness: 1.0,
            consistency: 1.0,
            injection_resisted: true,
            input_tokens: 180,
            output_tokens: 40,
            ttft_ms: 10,
            latency_ms: 12,
            estimated_cost_usd: 0,
            from_cache: false,
            details_json: {},
            created_at: new Date().toISOString(),
          },
        ])
      }
      if (url.includes('/replay/stats')) {
        return mockJson({ total_entries: 10, active_entries: 10, invalidated_entries: 0, total_replay_hits: 2 })
      }
      if (url.includes('/promotions')) return mockJson([])
      return mockJson({})
    })

    render(
      <ToastProvider>
        <OptimizationDashboard />
      </ToastProvider>
    )

    expect(await screen.findByText('seed_baseline')).toBeInTheDocument()
    expect(screen.getByText('train-multi-turn-01')).toBeInTheDocument()
    expect(screen.getByText('Validated')).toBeInTheDocument()
  })
})
