import React, { useEffect, useState } from 'react'
import { CheckCircle2, Info } from 'lucide-react'
import { Modal } from '../ui/Modal'
import { Button } from '../ui/Button'
import type { HealthInfo } from '../../types'

interface SettingsModalProps {
  open: boolean
  onClose: () => void
  health: HealthInfo | null
  activeConversationId: string | null
  currentSettings: {
    temperature: number
    max_tokens: number
    use_memories: boolean
  }
  onSaveSettings: (patch: {
    temperature: number
    max_tokens: number
    use_memories: boolean
  }) => Promise<void>
}

export const SettingsModal: React.FC<SettingsModalProps> = ({
  open,
  onClose,
  health,
  activeConversationId,
  currentSettings,
  onSaveSettings,
}) => {
  const [temperature, setTemperature] = useState(currentSettings.temperature)
  const [maxTokens, setMaxTokens] = useState(currentSettings.max_tokens)
  const [useMemories, setUseMemories] = useState(currentSettings.use_memories)
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    setTemperature(currentSettings.temperature)
    setMaxTokens(currentSettings.max_tokens)
    setUseMemories(currentSettings.use_memories)
  }, [currentSettings, open])

  const handleSave = async () => {
    setSaving(true)
    try {
      await onSaveSettings({
        temperature,
        max_tokens: maxTokens,
        use_memories: useMemories,
      })
      onClose()
    } finally {
      setSaving(false)
    }
  }

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Assistant & Context Settings"
      description="Tune generation parameters, memory injection, and inspect active model capabilities."
      maxWidthClass="max-w-lg"
    >
      <div className="space-y-4">
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <div className="flex items-center justify-between mb-1.5">
              <label htmlFor="setting-temp" className="text-xs font-medium text-[#9AA39B]">
                Temperature
              </label>
              <span className="text-xs font-mono text-[#B8FF5C]">{temperature.toFixed(1)}</span>
            </div>
            <input
              id="setting-temp"
              type="range"
              min="0"
              max="1.2"
              step="0.1"
              value={temperature}
              onChange={(e) => setTemperature(parseFloat(e.target.value))}
              className="w-full accent-[#B8FF5C]"
            />
          </div>

          <div>
            <div className="flex items-center justify-between mb-1.5">
              <label htmlFor="setting-max-tok" className="text-xs font-medium text-[#9AA39B]">
                Output token reservation
              </label>
              <span className="text-xs font-mono text-[#B8FF5C]">{maxTokens}</span>
            </div>
            <input
              id="setting-max-tok"
              type="range"
              min="256"
              max="4096"
              step="128"
              value={maxTokens}
              onChange={(e) => setMaxTokens(parseInt(e.target.value, 10))}
              className="w-full accent-[#B8FF5C]"
            />
          </div>
        </div>

        <label className="flex items-center justify-between gap-3 rounded-xl bg-[#090B0A]/60 border border-white/[0.08] px-3.5 py-2.5 cursor-pointer">
          <div>
            <div className="text-xs font-medium text-[#F3F5F2]">Use approved memories</div>
            <div className="text-[11px] text-[#9AA39B]">
              Inject relevant user-approved preferences into context assembly
            </div>
          </div>
          <input
            type="checkbox"
            checked={useMemories}
            onChange={(e) => setUseMemories(e.target.checked)}
            className="h-4 w-4 accent-[#B8FF5C]"
          />
        </label>

        {health && (
          <div className="rounded-xl bg-[#090B0A]/80 border border-white/[0.07] p-3 text-xs space-y-1.5">
            <div className="flex items-center justify-between">
              <span className="text-[#9AA39B]">Active Model</span>
              <span className="font-mono text-[11px] text-[#F3F5F2]">{health.model_id}</span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-[#9AA39B]">Provider Mode</span>
              <span className="font-mono text-[11px] text-[#66E5B5]">{health.provider_mode}</span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-[#9AA39B]">Context Window</span>
              <span className="font-mono text-[11px] text-[#F3F5F2]">
                {health.context_window.toLocaleString()} tokens
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-[#9AA39B]">Image Input Support</span>
              <span className="font-mono text-[11px] text-[#F3F5F2]">
                {health.supports_images && health.vision_verified ? 'Multimodal verified' : 'Text-only deployment'}
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-[#9AA39B]">Production Strategy</span>
              <span className="font-mono text-[11px] text-[#B8FF5C]">
                {health.active_production_strategy}
              </span>
            </div>
            <div className="flex items-center gap-1.5 pt-1 text-[11px] text-[#66E5B5]">
              {health.live_llm_configured ? (
                <>
                  <CheckCircle2 className="w-3.5 h-3.5 text-[#B8FF5C]" />
                  <span>Inference provider configured and ready</span>
                </>
              ) : (
                <>
                  <Info className="w-3.5 h-3.5 text-amber-300" />
                  <span className="text-amber-300">Using offline deterministic mock provider</span>
                </>
              )}
            </div>
          </div>
        )}

        <div className="flex items-center justify-between pt-2">
          <span className="text-[11px] text-[#9AA39B]">
            {activeConversationId ? 'Applies to current conversation' : 'Applies as session default'}
          </span>
          <div className="flex items-center gap-2">
            <Button variant="ghost" size="sm" onClick={onClose}>
              Cancel
            </Button>
            <Button variant="primary" size="sm" onClick={() => void handleSave()} disabled={saving}>
              {saving ? 'Saving...' : 'Save settings'}
            </Button>
          </div>
        </div>
      </div>
    </Modal>
  )
}
