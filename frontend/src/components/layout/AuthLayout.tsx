import React from 'react'
import { motion } from 'framer-motion'
import { SenseiLogo } from '../ui/SenseiLogo'

interface AuthLayoutProps {
  title: string
  subtitle: string
  children: React.ReactNode
}

export const AuthLayout: React.FC<AuthLayoutProps> = ({ title, subtitle, children }) => {
  return (
    <div className="min-h-screen bg-[#090B0A] text-[#F3F5F2] flex flex-col justify-between relative overflow-hidden">
      {/* Subtle ambient background gradients matching voiced baseline */}
      <div aria-hidden="true" className="pointer-events-none fixed inset-0 overflow-hidden">
        <div className="absolute -top-40 left-1/2 -translate-x-1/2 w-[560px] h-[340px] rounded-full bg-[#B8FF5C]/[0.05] blur-[120px]" />
        <div className="absolute bottom-[-180px] right-[-120px] w-[420px] h-[320px] rounded-full bg-[#66E5B5]/[0.04] blur-[120px]" />
      </div>

      <header className="relative z-10 px-6 py-5 flex items-center justify-between max-w-6xl w-full mx-auto">
        <SenseiLogo size={36} subtitle="LLM Engineering Harness" />
        <span className="text-xs text-[#9AA39B] tracking-wide font-mono">
          Nemotron 3 Ultra · Stateful Context
        </span>
      </header>

      <main className="relative z-10 flex-1 flex items-center justify-center px-4 py-8">
        <motion.div
          initial={{ opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.25 }}
          className="w-full max-w-[400px] rounded-2xl bg-[#111512]/90 backdrop-blur-md border border-white/[0.09] p-7 shadow-panel"
        >
          <div className="mb-6">
            <h1 className="text-xl font-semibold tracking-[-0.02em] text-[#F3F5F2]">{title}</h1>
            <p className="text-sm text-[#9AA39B] mt-1.5 leading-relaxed">{subtitle}</p>
          </div>
          {children}
        </motion.div>
      </main>

      <footer className="relative z-10 px-6 py-4 text-center text-xs text-[#9AA39B]/70">
        Sensei Bot · Frozen-Weight Conversational Engine &amp; Optimization Harness
      </footer>
    </div>
  )
}
