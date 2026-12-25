import React, { useEffect } from 'react'
import { Outlet, useLocation } from 'react-router-dom'
import { Sidebar } from './Sidebar'
import { PersistentVoiceControl } from './PersistentVoiceControl'
import { useRealtimeStore } from '../../stores/useRealtimeStore'
import { useGlobalWebSocket } from '../../ws/useGlobalWebSocket'
import { X, AlertTriangle } from 'lucide-react'

export const AppShell: React.FC = () => {
  useGlobalWebSocket('global-ops')
  const { pathname } = useLocation()
  const isTwinRoute = pathname.startsWith('/digital-twin') || pathname.startsWith('/twin')

  const toastNotifications = useRealtimeStore((s) => s.toastNotifications)
  const dismissToast = useRealtimeStore((s) => s.dismissToast)

  const toggleAmbientVoice = useRealtimeStore((s) => s.toggleAmbientVoice)
  const bargeInVoice = useRealtimeStore((s) => s.bargeInVoice)

  // Global keyboard shortcuts: 'M' to toggle ambient voice, 'Escape' to barge-in
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null
      const isInput =
        target &&
        (target.tagName === 'INPUT' ||
          target.tagName === 'TEXTAREA' ||
          target.isContentEditable)

      if (isInput) return

      if (e.key === 'm' || e.key === 'M') {
        e.preventDefault()
        toggleAmbientVoice()
      } else if (e.key === 'Escape') {
        bargeInVoice()
      }
    }

    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [toggleAmbientVoice, bargeInVoice])

  return (
    <div className="nova-shell h-screen w-screen overflow-hidden select-none relative">
      {/* Floating Hamburger Navigation Menu (no TopBar, no persistent rail) */}
      <Sidebar />

      {/* Persistent Minimal Black Voice Control (accessible on every page) */}
      <PersistentVoiceControl />

      {/* Full-Viewport Page Container */}
      <main
        className={
          isTwinRoute
            ? 'h-full w-full overflow-hidden relative'
            : 'h-full w-full overflow-y-auto relative px-6 pt-20 pb-8'
        }
      >
        <Outlet />

        {/* Toast Notification Stack */}
        {toastNotifications.length > 0 && (
          <div className="fixed bottom-5 right-6 z-40 space-y-2 max-w-sm pointer-events-auto">
            {toastNotifications.map((t) => (
              <div
                key={t.id}
                className="nv-glass-strong rounded-2xl p-3.5 border-l-4 border-l-zinc-950 flex items-start justify-between gap-3"
              >
                <div className="flex items-start gap-2.5">
                  <div className="p-1 rounded-full bg-zinc-900 text-white shrink-0 mt-0.5">
                    <AlertTriangle className="w-3.5 h-3.5" />
                  </div>
                  <div>
                    <h4 className="text-xs font-semibold text-zinc-950 tracking-normal">{t.title}</h4>
                    <p className="text-xs text-zinc-600 mt-0.5 leading-relaxed">{t.message}</p>
                  </div>
                </div>
                <button
                  onClick={() => dismissToast(t.id)}
                  aria-label="Dismiss notification"
                  className="text-zinc-400 hover:text-zinc-900 p-0.5 transition-colors cursor-pointer"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
            ))}
          </div>
        )}
      </main>
    </div>
  )
}

export default AppShell
