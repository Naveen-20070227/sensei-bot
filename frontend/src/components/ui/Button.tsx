import React from 'react'

type Variant = 'primary' | 'secondary' | 'danger' | 'ghost'

interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant
  size?: 'sm' | 'md'
}

const VARIANT_CLASSES: Record<Variant, string> = {
  primary:
    'bg-[#B8FF5C] text-[#090B0A] hover:bg-[#c8ff7a] font-semibold disabled:bg-white/10 disabled:text-[#9AA39B]/60',
  secondary:
    'bg-[#171C18] text-[#F3F5F2] hover:bg-[#1f2620] border border-white/[0.1] font-medium disabled:opacity-50',
  danger:
    'bg-rose-500/90 hover:bg-rose-500 text-white font-semibold disabled:opacity-50',
  ghost:
    'text-[#9AA39B] hover:text-[#F3F5F2] hover:bg-white/[0.06] font-medium disabled:opacity-40',
}

export const Button: React.FC<ButtonProps> = ({
  variant = 'secondary',
  size = 'md',
  className = '',
  children,
  type = 'button',
  ...props
}) => {
  const sizeCls = size === 'sm' ? 'px-3 py-1.5 text-xs rounded-xl min-h-[34px]' : 'px-4 py-2 text-sm rounded-xl min-h-[40px]'
  return (
    <button
      type={type}
      className={`inline-flex items-center justify-center gap-2 transition-colors cursor-pointer disabled:cursor-not-allowed ${sizeCls} ${VARIANT_CLASSES[variant]} ${className}`}
      {...props}
    >
      {children}
    </button>
  )
}
