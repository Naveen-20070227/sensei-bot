import React, { useCallback, useEffect, useState } from 'react'
import {
  CheckCircle2,
  FlaskConical,
  GitBranch,
  Play,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Trash2,
} from 'lucide-react'
import { optimizationApi, ApiError } from '../../services/api'
import type {
  DatasetSummary,
  DiscoveryNode,
  EvaluationResult,
  EvaluationRun,
  PromotionRecord,
  StrategyVersion,
} from '../../types'
import { useToast } from '../../contexts/ToastContext'
import { Button } from '../../components/ui/Button'
import { ScoreBadge } from '../../components/ui/ScoreBadge'

export const OptimizationDashboard: React.FC = () => {
  const { pushToast } = useToast()

  const [datasets, setDatasets] = useState<DatasetSummary[]>([])
  const [strategies, setStrategies] = useState<StrategyVersion[]>([])
  const [runs, setRuns] = useState<EvaluationRun[]>([])
  const [promotions, setPromotions] = useState<PromotionRecord[]>([])
  const [replayStats, setReplayStats] = useState<{
    total_entries: number
    active_entries: number
    invalidated_entries: number
    total_replay_hits: number
  } | null>(null)

  const [selectedRunId, setSelectedRunId] = useState<string | null>(null)
  const [treeNodes, setTreeNodes] = useState<DiscoveryNode[]>([])
  const [selectedNode, setSelectedNode] = useState<DiscoveryNode | null>(null)
  const [results, setResults] = useState<EvaluationResult[]>([])
  const [splitFilter, setSplitFilter] = useState<'all' | 'train' | 'held_out' | 'adversarial' | 'resilience'>('all')

  const [policy, setPolicy] = useState<'ucb' | 'beam' | 'baseline'>('ucb')
  const [providerMode, setProviderMode] = useState<'mock' | 'live'>('mock')
  const [rolloutBudget, setRolloutBudget] = useState(5)
  const [minThreshold, setMinThreshold] = useState(0.7)

  const [loading, setLoading] = useState(true)
  const [running, setRunning] = useState(false)
  const [promoting, setPromoting] = useState(false)

  const loadRunDetails = useCallback(
    async (runId: string) => {
      try {
        const [tree, res] = await Promise.all([
          optimizationApi.getTree(runId),
          optimizationApi.getResults(runId),
        ])
        setTreeNodes(tree)
        setSelectedNode(tree[tree.length - 1] || null)
        setResults(res)
      } catch (err) {
        pushToast(err instanceof ApiError ? err.message : 'Failed to load run details.', 'error')
      }
    },
    [pushToast]
  )

  const loadOverview = useCallback(async () => {
    setLoading(true)
    try {
      const [ds, strats, runList, promos, rStats] = await Promise.all([
        optimizationApi.datasets(),
        optimizationApi.strategies(),
        optimizationApi.runs(),
        optimizationApi.promotions(),
        optimizationApi.replayStats(),
      ])
      setDatasets(ds)
      setStrategies(strats)
      setRuns(runList)
      setPromotions(promos)
      setReplayStats(rStats)
      if (runList.length > 0) {
        const targetId = selectedRunId && runList.some((r) => r.id === selectedRunId)
          ? selectedRunId
          : runList[0].id
        setSelectedRunId(targetId)
        await loadRunDetails(targetId)
      }
    } catch (err) {
      pushToast(err instanceof ApiError ? err.message : 'Failed to load optimization data.', 'error')
    } finally {
      setLoading(false)
    }
  }, [loadRunDetails, pushToast, selectedRunId])

  useEffect(() => {
    void loadOverview()
  }, [loadOverview])

  const handleStartRun = async () => {
    setRunning(true)
    try {
      const newRun = await optimizationApi.createRun({
        dataset_id: datasets[0]?.id,
        search_policy: policy,
        provider_mode: providerMode,
        budget_max_rollouts: rolloutBudget,
        budget_max_seconds: 90,
      })
      pushToast(
        `Run completed (${newRun.search_policy.toUpperCase()}): best reward ${newRun.best_score.toFixed(3)}`,
        'success'
      )
      setSelectedRunId(newRun.id)
      await loadOverview()
    } catch (err) {
      pushToast(err instanceof ApiError ? err.message : 'Optimization run failed.', 'error')
    } finally {
      setRunning(false)
    }
  }

  const handleComparePolicies = async () => {
    setRunning(true)
    try {
      const res = await optimizationApi.comparePolicies()
      pushToast(`Compared ${res.runs.length} policies (UCB, Beam, Baseline).`, 'success')
      if (res.runs[0]) setSelectedRunId(res.runs[0].id)
      await loadOverview()
    } catch (err) {
      pushToast(err instanceof ApiError ? err.message : 'Policy comparison failed.', 'error')
    } finally {
      setRunning(false)
    }
  }

  const handleInvalidateReplay = async () => {
    try {
      const res = await optimizationApi.invalidateReplay()
      pushToast(`Invalidated ${res.invalidated_count} replay cache entries.`, 'info')
      const stats = await optimizationApi.replayStats()
      setReplayStats(stats)
    } catch (err) {
      pushToast(err instanceof ApiError ? err.message : 'Cache invalidation failed.', 'error')
    }
  }

  const handlePromote = async () => {
    if (!selectedRunId) return
    setPromoting(true)
    try {
      const rec = await optimizationApi.promote(selectedRunId, minThreshold)
      pushToast(
        rec.status === 'promoted' ? rec.reason : `Rejected: ${rec.reason}`,
        rec.status === 'promoted' ? 'success' : 'error'
      )
      await loadOverview()
    } catch (err) {
      pushToast(err instanceof ApiError ? err.message : 'Promotion gate error.', 'error')
    } finally {
      setPromoting(false)
    }
  }

  const activeRun = runs.find((r) => r.id === selectedRunId) || null
  const activeProduction = strategies.find((s) => s.is_active_production) || strategies[0]
  const filteredResults = results.filter((r) => {
    if (splitFilter !== 'all' && r.split !== splitFilter) return false
    if (selectedNode && r.split === 'train' && r.node_id !== selectedNode.node_id) return false
    return true
  })

  return (
    <div className="flex-1 overflow-y-auto px-4 sm:px-6 py-6">
      <div className="max-w-6xl mx-auto space-y-6">
        {/* Header & Runner Controls */}
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
          <div>
            <h1 className="text-xl font-semibold tracking-[-0.02em] text-[#F3F5F2]">
              LLM Optimization Harness
            </h1>
            <p className="text-xs text-[#9AA39B] mt-1">
              Frozen-weight strategy search using Discovery Trees, Deterministic Replay, and Held-Out Promotion Gates.
            </p>
          </div>
          {activeProduction && (
            <ScoreBadge label="Active Production" value={activeProduction.version_tag} tone="lime" />
          )}
        </div>

        {/* Control Bar */}
        <div className="rounded-2xl bg-[#111512] border border-white/[0.09] p-4 flex flex-wrap items-end gap-3">
          <div>
            <label htmlFor="opt-policy" className="block text-[11px] text-[#9AA39B] mb-1">
              Search Policy
            </label>
            <select
              id="opt-policy"
              value={policy}
              onChange={(e) => setPolicy(e.target.value as 'ucb' | 'beam' | 'baseline')}
              className="rounded-xl bg-[#090B0A] border border-white/[0.1] px-3 py-2 text-xs text-[#F3F5F2]"
            >
              <option value="ucb">UCB1 (Tree Exploration)</option>
              <option value="beam">Beam Search (Width=2)</option>
              <option value="baseline">Baseline Policy</option>
            </select>
          </div>

          <div>
            <label htmlFor="opt-provider" className="block text-[11px] text-[#9AA39B] mb-1">
              Evaluation Mode
            </label>
            <select
              id="opt-provider"
              value={providerMode}
              onChange={(e) => setProviderMode(e.target.value as 'mock' | 'live')}
              className="rounded-xl bg-[#090B0A] border border-white/[0.1] px-3 py-2 text-xs text-[#F3F5F2]"
            >
              <option value="mock">Deterministic Harness (Fast)</option>
              <option value="live">Live Nemotron 3 Ultra</option>
            </select>
          </div>

          <div>
            <label htmlFor="opt-budget" className="block text-[11px] text-[#9AA39B] mb-1">
              Rollout Budget
            </label>
            <input
              id="opt-budget"
              type="number"
              min={2}
              max={15}
              value={rolloutBudget}
              onChange={(e) => setRolloutBudget(Math.max(2, Math.min(15, Number(e.target.value) || 4)))}
              className="w-24 rounded-xl bg-[#090B0A] border border-white/[0.1] px-3 py-2 text-xs font-mono text-[#F3F5F2]"
            />
          </div>

          <Button variant="primary" size="sm" onClick={() => void handleStartRun()} disabled={running}>
            <Play className="w-3.5 h-3.5" />
            <span>{running ? 'Running...' : 'Run Optimization'}</span>
          </Button>

          <Button variant="secondary" size="sm" onClick={() => void handleComparePolicies()} disabled={running}>
            <RefreshCw className="w-3.5 h-3.5" />
            <span>Compare Policies</span>
          </Button>

          <Button variant="ghost" size="sm" onClick={() => void handleInvalidateReplay()} disabled={running}>
            <Trash2 className="w-3.5 h-3.5" />
            <span>Invalidate Replay Cache</span>
          </Button>
        </div>

        {/* Summary Metrics Row */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          <div className="rounded-2xl bg-[#111512] border border-white/[0.09] p-4">
            <div className="text-[11px] text-[#9AA39B]">Benchmark Dataset</div>
            <div className="text-base font-semibold text-[#F3F5F2] mt-1">
              {datasets[0] ? `${datasets[0].total_cases} cases` : '—'}
            </div>
            <div className="text-[11px] text-[#66E5B5] mt-1 font-mono">
              {datasets[0]
                ? `train ${datasets[0].splits.train} · held-out ${datasets[0].splits.held_out} · adv ${datasets[0].splits.adversarial}${
                    datasets[0].splits.resilience ? ` · res ${datasets[0].splits.resilience}` : ''
                  }`
                : 'No dataset'}
            </div>
          </div>

          <div className="rounded-2xl bg-[#111512] border border-white/[0.09] p-4">
            <div className="text-[11px] text-[#9AA39B]">Baseline vs Best Reward</div>
            <div className="text-base font-semibold text-[#F3F5F2] mt-1 font-mono">
              {activeRun
                ? `${activeRun.baseline_score.toFixed(3)} → ${activeRun.best_score.toFixed(3)}`
                : '—'}
            </div>
            <div className="text-[11px] text-[#9AA39B] mt-1">
              {activeRun ? `${activeRun.rollouts_completed} rollouts (${activeRun.search_policy.toUpperCase()})` : 'Run an experiment'}
            </div>
          </div>

          <div className="rounded-2xl bg-[#111512] border border-white/[0.09] p-4">
            <div className="text-[11px] text-[#9AA39B]">Replay Cache Stats</div>
            <div className="text-base font-semibold text-[#F3F5F2] mt-1 font-mono">
              {replayStats ? `${replayStats.active_entries} active` : '—'}
            </div>
            <div className="text-[11px] text-[#66E5B5] mt-1 font-mono">
              {activeRun
                ? `run hits ${activeRun.cache_hits} / misses ${activeRun.cache_misses}`
                : `total hits ${replayStats?.total_replay_hits ?? 0}`}
            </div>
          </div>

          <div className="rounded-2xl bg-[#111512] border border-white/[0.09] p-4">
            <div className="text-[11px] text-[#9AA39B]">Held-Out &amp; Adversarial Gate</div>
            <div className="mt-1 flex items-center gap-1.5 text-base font-semibold">
              {activeRun?.validation_passed === true ? (
                <>
                  <ShieldCheck className="w-4 h-4 text-[#B8FF5C]" />
                  <span className="text-[#B8FF5C]">Validated</span>
                </>
              ) : activeRun?.validation_passed === false ? (
                <>
                  <ShieldAlert className="w-4 h-4 text-rose-400" />
                  <span className="text-rose-300">Blocked</span>
                </>
              ) : (
                <span className="text-[#9AA39B]">Pending run</span>
              )}
            </div>
            <div className="text-[11px] text-[#9AA39B] mt-1">
              {activeRun?.summary_json?.best_held_out
                ? `held-out q=${activeRun.summary_json.best_held_out.quality_score}`
                : 'Enforced prior to promotion'}
            </div>
          </div>
        </div>

        {loading ? (
          <div className="h-44 rounded-2xl bg-white/[0.04] animate-pulse" />
        ) : runs.length === 0 ? (
          <div className="rounded-2xl bg-[#111512] border border-white/[0.09] p-10 text-center">
            <FlaskConical className="w-7 h-7 text-[#B8FF5C]/60 mx-auto mb-3" />
            <h2 className="text-base font-semibold text-[#F3F5F2]">No evaluation runs yet</h2>
            <p className="text-xs text-[#9AA39B] max-w-md mx-auto mt-1.5">
              Launch an optimization run above to build a discovery tree, populate the deterministic replay cache, and validate candidates against held-out conversations.
            </p>
          </div>
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
            {/* Run History */}
            <div className="rounded-2xl bg-[#111512] border border-white/[0.09] p-4 space-y-3">
              <div className="text-xs font-semibold text-[#F3F5F2]">Evaluation Run History</div>
              <div className="space-y-2 max-h-[340px] overflow-y-auto pr-1">
                {runs.map((r) => (
                  <button
                    key={r.id}
                    type="button"
                    onClick={() => {
                      setSelectedRunId(r.id)
                      void loadRunDetails(r.id)
                    }}
                    className={`w-full text-left rounded-xl border p-3 transition-colors ${
                      r.id === selectedRunId
                        ? 'bg-[#171C18] border-[#B8FF5C]/45'
                        : 'bg-[#090B0A]/60 border-white/[0.07] hover:border-white/[0.16]'
                    }`}
                  >
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-mono uppercase text-[#66E5B5]">{r.search_policy}</span>
                      <span className="font-mono text-[#B8FF5C]">{r.best_score.toFixed(3)}</span>
                    </div>
                    <div className="text-[11px] text-[#9AA39B] mt-1 flex items-center justify-between">
                      <span>
                        {r.rollouts_completed} rollouts · {r.evaluation_tier || r.provider_mode}
                      </span>
                      <span>hits: {r.cache_hits}</span>
                    </div>
                    {r.model_id && (
                      <div className="text-[10px] font-mono text-[#9AA39B]/80 mt-0.5 truncate">
                        {r.model_id}
                      </div>
                    )}
                  </button>
                ))}
              </div>

              {/* Promotion Controls */}
              {activeRun && (
                <div className="pt-3 border-t border-white/[0.08] space-y-2.5">
                  <div className="flex items-center justify-between text-xs">
                    <span className="text-[#9AA39B]">Min quality gate</span>
                    <input
                      type="number"
                      step="0.05"
                      min={0}
                      max={1}
                      value={minThreshold}
                      onChange={(e) => setMinThreshold(Number(e.target.value) || 0.7)}
                      aria-label="Minimum quality threshold"
                      className="w-20 rounded-lg bg-[#090B0A] border border-white/[0.1] px-2 py-1 text-xs font-mono text-[#F3F5F2]"
                    />
                  </div>
                  <Button
                    variant="primary"
                    size="sm"
                    className="w-full"
                    onClick={() => void handlePromote()}
                    disabled={promoting}
                  >
                    <CheckCircle2 className="w-3.5 h-3.5" />
                    <span>{promoting ? 'Validating Gate...' : 'Validate & Promote Candidate'}</span>
                  </Button>
                </div>
              )}
            </div>

            {/* Discovery Tree & Node Inspector */}
            <div className="lg:col-span-2 rounded-2xl bg-[#111512] border border-white/[0.09] p-4 space-y-4">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <GitBranch className="w-4 h-4 text-[#B8FF5C]" />
                  <h2 className="text-xs font-semibold text-[#F3F5F2]">Discovery Tree Trajectory</h2>
                </div>
                <span className="text-[11px] font-mono text-[#9AA39B]">
                  {treeNodes.length} nodes logged
                </span>
              </div>

              <div className="space-y-2 max-h-[260px] overflow-y-auto pr-1">
                {treeNodes.map((node) => {
                  const isSelected = selectedNode?.node_id === node.node_id
                  const isBest = activeRun?.best_node_id === node.node_id
                  return (
                    <div
                      key={node.node_id}
                      style={{ paddingLeft: `${Math.min(node.depth, 4) * 14}px` }}
                    >
                      <button
                        type="button"
                        onClick={() => setSelectedNode(node)}
                        className={`w-full text-left rounded-xl border p-2.5 transition-colors flex items-center justify-between gap-3 ${
                          isSelected
                            ? 'bg-[#171C18] border-[#B8FF5C]/50'
                            : 'bg-[#090B0A]/60 border-white/[0.07] hover:border-white/[0.16]'
                        }`}
                      >
                        <div className="min-w-0">
                          <div className="flex items-center gap-2 text-xs">
                            <span className="font-mono text-[11px] text-[#66E5B5]">d={node.depth}</span>
                            <span className="font-medium text-[#F3F5F2] truncate">{node.action_taken}</span>
                            {isBest && (
                              <span className="rounded bg-[#B8FF5C]/20 px-1.5 py-0.5 text-[10px] font-mono text-[#B8FF5C] shrink-0">
                                BEST
                              </span>
                            )}
                          </div>
                          <div className="text-[11px] text-[#9AA39B] font-mono mt-0.5 truncate">
                            {node.strategy_version} · {node.evaluation_status} · {node.tokens_used} tok
                          </div>
                        </div>
                        <div className="text-right shrink-0">
                          <div className="text-xs font-mono font-semibold text-[#B8FF5C]">
                            {node.reward.toFixed(4)}
                          </div>
                          <div className="text-[10px] text-[#9AA39B] font-mono">
                            q={node.reward_components?.quality_score ?? '—'}
                          </div>
                        </div>
                      </button>
                    </div>
                  )
                })}
              </div>

              {selectedNode && (
                <div className="rounded-xl bg-[#090B0A] border border-white/[0.08] p-3 text-xs space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-medium text-[#F3F5F2]">
                      Node Snapshot: <span className="font-mono text-[#66E5B5]">{selectedNode.state_snapshot_ref}</span>
                    </span>
                    <span className="font-mono text-[11px] text-[#9AA39B]">
                      {selectedNode.wall_clock_sec}s · visits={selectedNode.visit_count}
                    </span>
                  </div>
                  <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 text-[11px]">
                    <div className="rounded-lg bg-[#111512] p-2">
                      <div className="text-[#9AA39B]">Quality</div>
                      <div className="font-mono text-[#F3F5F2]">{selectedNode.reward_components?.quality_score ?? '—'}</div>
                    </div>
                    <div className="rounded-lg bg-[#111512] p-2">
                      <div className="text-[#9AA39B]">Retention</div>
                      <div className="font-mono text-[#F3F5F2]">{selectedNode.reward_components?.context_retention ?? '—'}</div>
                    </div>
                    <div className="rounded-lg bg-[#111512] p-2">
                      <div className="text-[#9AA39B]">Memory F1</div>
                      <div className="font-mono text-[#F3F5F2]">{selectedNode.reward_components?.memory_f1 ?? '—'}</div>
                    </div>
                    <div className="rounded-lg bg-[#111512] p-2">
                      <div className="text-[#9AA39B]">Safety</div>
                      <div className="font-mono text-[#B8FF5C]">{selectedNode.reward_components?.safety_score ?? '—'}</div>
                    </div>
                    <div className="rounded-lg bg-[#111512] p-2">
                      <div className="text-[#9AA39B]">Efficiency</div>
                      <div className="font-mono text-[#F3F5F2]">{selectedNode.reward_components?.efficiency_score ?? '—'}</div>
                    </div>
                  </div>
                </div>
              )}
            </div>
          </div>
        )}

        {/* Evaluation Results Table & Promotion History */}
        {results.length > 0 && (
          <div className="rounded-2xl bg-[#111512] border border-white/[0.09] p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-xs font-semibold text-[#F3F5F2]">Test Case Evidence &amp; Failure Details</h2>
              <div className="flex items-center gap-1.5">
                {(['all', 'train', 'held_out', 'adversarial', 'resilience'] as const).map((sp) => (
                  <button
                    key={sp}
                    type="button"
                    onClick={() => setSplitFilter(sp)}
                    className={`rounded-lg px-2.5 py-1 text-[11px] font-medium capitalize ${
                      splitFilter === sp
                        ? 'bg-[#B8FF5C]/15 text-[#B8FF5C]'
                        : 'text-[#9AA39B] hover:text-[#F3F5F2]'
                    }`}
                  >
                    {sp.replace('_', '-')}
                  </button>
                ))}
              </div>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs border-collapse">
                <thead>
                  <tr className="border-b border-white/[0.08] text-[#9AA39B]">
                    <th className="py-2 pr-3 font-medium">Case ID</th>
                    <th className="py-2 pr-3 font-medium">Split</th>
                    <th className="py-2 pr-3 font-medium">Category</th>
                    <th className="py-2 pr-3 font-medium">Status</th>
                    <th className="py-2 pr-3 font-medium">Retention</th>
                    <th className="py-2 pr-3 font-medium">Mem P/R</th>
                    <th className="py-2 pr-3 font-medium">Tokens</th>
                    <th className="py-2 pr-3 font-medium">TTFT / Lat</th>
                    <th className="py-2 font-medium">Source</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-white/[0.05]">
                  {filteredResults.map((res) => (
                    <tr key={res.id} className="hover:bg-white/[0.02]">
                      <td className="py-2 pr-3 font-mono text-[11px] text-[#F3F5F2]">{res.test_case_id}</td>
                      <td className="py-2 pr-3 text-[#9AA39B]">{res.split}</td>
                      <td className="py-2 pr-3 text-[#9AA39B]">{res.category}</td>
                      <td className="py-2 pr-3">
                        <span
                          className={`rounded px-1.5 py-0.5 text-[10px] font-mono ${
                            res.passed ? 'bg-[#B8FF5C]/15 text-[#B8FF5C]' : 'bg-rose-500/15 text-rose-300'
                          }`}
                        >
                          {res.passed ? 'PASS' : 'FAIL'}
                        </span>
                      </td>
                      <td className="py-2 pr-3 font-mono">{res.context_retention.toFixed(2)}</td>
                      <td className="py-2 pr-3 font-mono">
                        {res.memory_precision.toFixed(2)}/{res.memory_recall.toFixed(2)}
                      </td>
                      <td className="py-2 pr-3 font-mono">{res.input_tokens + res.output_tokens}</td>
                      <td className="py-2 pr-3 font-mono text-[11px] text-[#9AA39B]">
                        {res.ttft_ms != null ? `${Math.round(res.ttft_ms)}ms` : 'N/A'} / {Math.round(res.latency_ms)}ms
                      </td>
                      <td className="py-2 font-mono text-[11px] text-[#66E5B5]">
                        {res.from_cache ? 'replay' : res.provider_mode || 'eval'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {promotions.length > 0 && (
          <div className="rounded-2xl bg-[#111512] border border-white/[0.09] p-4 space-y-2.5">
            <h2 className="text-xs font-semibold text-[#F3F5F2]">Promotion Audit History</h2>
            <div className="space-y-2">
              {promotions.map((p) => (
                <div
                  key={p.id}
                  className="rounded-xl bg-[#090B0A] border border-white/[0.07] p-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs"
                >
                  <div>
                    <span
                      className={`inline-block rounded px-2 py-0.5 text-[10px] font-mono uppercase mr-2 ${
                        p.status === 'promoted'
                          ? 'bg-[#B8FF5C]/15 text-[#B8FF5C]'
                          : 'bg-rose-500/15 text-rose-300'
                      }`}
                    >
                      {p.status}
                    </span>
                    <span className="text-[#F3F5F2]">{p.reason}</span>
                  </div>
                  <span className="text-[11px] text-[#9AA39B] font-mono shrink-0">
                    {new Date(p.created_at).toLocaleString()}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
