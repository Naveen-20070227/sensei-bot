import React, { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { AuthLayout } from '../components/layout/AuthLayout'
import { TextInput } from '../components/ui/TextInput'
import { Button } from '../components/ui/Button'
import { useAuth } from '../contexts/AuthContext'
import { ApiError } from '../services/api'

export const LoginPage: React.FC = () => {
  const { login } = useAuth()
  const navigate = useNavigate()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError('')
    setSubmitting(true)
    try {
      await login(email.trim(), password)
      navigate('/', { replace: true })
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to sign in. Please try again.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <AuthLayout
      title="Sign in to Sensei Bot"
      subtitle="Access your isolated conversations, approved memories, and optimization runs."
    >
      <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4">
        {error && (
          <div
            role="alert"
            className="rounded-xl bg-rose-500/10 border border-rose-500/35 px-3.5 py-2.5 text-xs text-rose-300"
          >
            {error}
          </div>
        )}

        <TextInput
          label="Email address"
          type="email"
          autoComplete="email"
          required
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          placeholder="you@example.com"
        />

        <TextInput
          label="Password"
          type="password"
          autoComplete="current-password"
          required
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          placeholder="Enter your password"
        />

        <Button
          type="submit"
          variant="primary"
          className="w-full mt-2"
          disabled={submitting || !email.trim() || !password}
        >
          {submitting ? 'Signing in...' : 'Sign in'}
        </Button>

        <p className="text-center text-xs text-[#9AA39B] pt-2">
          New to Sensei Bot?{' '}
          <Link to="/register" className="text-[#66E5B5] hover:underline">
            Create an account
          </Link>
        </p>
      </form>
    </AuthLayout>
  )
}
