import React from 'react'

interface ScoreBadgeProps {
  label: string
  value: string | number
  tone?: 'lime' | 'mint' | 'neutral' | 'warn'
}

const TONE_MAP = {
  lime: 'border-[#B8FF5C]/30 bg-[#B8FF5C]/[0.08] text-[#B8FF5C]',
  mint: 'border-[#66E5B5]/30 bg-[#66E5B5]/[0.08] text-[#66E5B5]',
  neutral: 'border-white/[0.09] bg-[#090B0A]/70 text-[#F3F5F2]',
  warn: 'border-amber-400/35 bg-amber-500/10 text-amber-300',
}

export const ScoreBadge: React.FC<ScoreBadgeProps> = ({ label, value, tone = 'neutral' }) => {
  return (
    <div className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-[11px] ${TONE_MAP[tone]}`}>
      <span className="text-[#9AA39B]">{label}</span>
      <span className="font-mono font-medium">{value}</span>
    </div>
  )
}
