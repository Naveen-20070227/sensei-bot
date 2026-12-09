import React from 'react'

interface SenseiLogoProps {
  size?: number
  className?: string
  showWordmark?: boolean
  subtitle?: string
}

export const SenseiLogo: React.FC<SenseiLogoProps> = ({
  size = 34,
  className = '',
  showWordmark = true,
  subtitle,
}) => {
  return (
    <div className={`inline-flex items-center gap-2.5 select-none ${className}`}>
      <div
        className="relative flex items-center justify-center rounded-xl bg-[#090B0A] border border-white/[0.12] overflow-hidden shadow-soft shrink-0"
        style={{ width: size, height: size }}
      >
        <img
          src="/sensei-logo.png"
          alt="Sensei Bot logo"
          className="w-full h-full object-cover scale-125"
        />
      </div>
      {showWordmark && (
        <div className="flex flex-col leading-tight">
          <span className="text-[16px] font-semibold tracking-[-0.025em] text-[#F3F5F2]">
            Sensei Bot
          </span>
          {subtitle && (
            <span className="text-[10px] font-mono text-[#9AA39B] tracking-wide">
              {subtitle}
            </span>
          )}
        </div>
      )}
    </div>
  )
}
