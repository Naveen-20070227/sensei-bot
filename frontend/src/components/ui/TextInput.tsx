import React, { useState } from 'react'
import { Eye, EyeOff } from 'lucide-react'

interface TextInputProps extends React.InputHTMLAttributes<HTMLInputElement> {
  label: string
  error?: string
}

export const TextInput: React.FC<TextInputProps> = ({
  label,
  error,
  id,
  type = 'text',
  className = '',
  ...props
}) => {
  const [showPwd, setShowPwd] = useState(false)
  const isPassword = type === 'password'
  const effectiveType = isPassword ? (showPwd ? 'text' : 'password') : type
  const inputId = id || `input-${label.toLowerCase().replace(/[^a-z0-9]+/g, '-')}`

  return (
    <div className="space-y-1.5">
      <label htmlFor={inputId} className="block text-xs font-medium text-[#9AA39B]">
        {label}
      </label>
      <div className="relative">
        <input
          id={inputId}
          type={effectiveType}
          className={`w-full rounded-xl bg-[#090B0A] border ${
            error ? 'border-rose-500/60' : 'border-white/[0.1] focus:border-[#B8FF5C]/60'
          } px-3.5 py-2.5 text-sm text-[#F3F5F2] placeholder:text-[#9AA39B]/55 focus:outline-none transition-colors ${
            isPassword ? 'pr-10' : ''
          } ${className}`}
          {...props}
        />
        {isPassword && (
          <button
            type="button"
            onClick={() => setShowPwd((v) => !v)}
            aria-label={showPwd ? 'Hide password' : 'Show password'}
            className="absolute right-2.5 top-1/2 -translate-y-1/2 p-1 text-[#9AA39B] hover:text-[#F3F5F2]"
          >
            {showPwd ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
          </button>
        )}
      </div>
      {error && <p className="text-xs text-rose-400">{error}</p>}
    </div>
  )
}
