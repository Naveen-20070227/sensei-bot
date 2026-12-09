import React from 'react'
import { Navigate, Outlet } from 'react-router-dom'
import { useAuth } from '../../contexts/AuthContext'

export const ProtectedRoute: React.FC = () => {
  const { user, loading } = useAuth()
  if (loading) {
    return (
      <div className="h-screen bg-[#090B0A] flex items-center justify-center">
        <div className="w-7 h-7 rounded-full border-2 border-[#B8FF5C]/30 border-t-[#B8FF5C] animate-spin" />
      </div>
    )
  }
  if (!user) return <Navigate to="/login" replace />
  return <Outlet />
}

export const GuestOnlyRoute: React.FC = () => {
  const { user, loading } = useAuth()
  if (loading) {
    return (
      <div className="h-screen bg-[#090B0A] flex items-center justify-center">
        <div className="w-7 h-7 rounded-full border-2 border-[#B8FF5C]/30 border-t-[#B8FF5C] animate-spin" />
      </div>
    )
  }
  if (user) return <Navigate to="/" replace />
  return <Outlet />
}
