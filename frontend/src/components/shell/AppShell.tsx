import React, { useEffect } from 'react'
import { Outlet, useLocation } from 'react-router-dom'
import { Sidebar } from './Sidebar'
import { NovaCopilot } from '../copilot/NovaCopilot'
import { useRealtimeStore } from '../../stores/useRealtimeStore'
import { useGlobalWebSocket } from '../../ws/useGlobalWebSocket'
import { X, AlertTriangle, Volume2, Mic } from 'lucide-react'

export const AppShell: React.FC = () => {
  useGlobalWebSocket('global-ops')
  const { pathname } = useLocation()
  const isTwinRoute = pathname.startsWith('/digital-twin') || pathname.startsWith('/twin')

  const toastNotifications = useRealtimeStore((s) => s.toastNotifications)
  const dismissToast = useRealtimeStore((s) => s.dismissToast)

  const isAmbientVoiceActive = useRealtimeStore((s) => s.isAmbientVoiceActive)
  const ambientTranscript = useRealtimeStore((s) => s.ambientTranscript)
  const ambientIsSpeaking = useRealtimeStore((s) => s.ambientIsSpeaking)
  const activeVoiceTranscript = useRealtimeStore((s) => s.activeVoiceTranscript)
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

  const currentBroadcastText = ambientTranscript || activeVoiceTranscript

  return (
    <div className="nova-shell h-screen w-screen overflow-hidden select-none relative">
      {/* Floating Hamburger Navigation Menu (no TopBar, no persistent rail) */}
      <Sidebar />

      {/* Full-Viewport Page Container */}
      <main
        className={
          isTwinRoute
            ? 'h-full w-full overflow-hidden relative'
            : 'h-full w-full overflow-y-auto relative px-6 pt-20 pb-8'
        }
      >
        <Outlet />

        {/* Ambient Voice Floating Live Caption Bar */}
        {isAmbientVoiceActive && (ambientIsSpeaking || currentBroadcastText) && (
          <div className="fixed bottom-6 left-1/2 -translate-x-1/2 z-50 pointer-events-auto transition-all">
            <div className="nv-dark-card flex items-center gap-3 px-4 py-2.5 rounded-full max-w-xl">
              {ambientIsSpeaking ? (
                <div className="p-1.5 rounded-full bg-white/10 text-white">
                  <Volume2 className="w-4 h-4" />
                </div>
              ) : (
                <div className="p-1.5 rounded-full bg-white/10 text-white">
                  <Mic className="w-4 h-4" />
                </div>
              )}
              <div className="flex flex-col min-w-0">
                <span className="text-[10px] tracking-[0.12em] uppercase text-zinc-400 font-semibold">
                  {ambientIsSpeaking ? 'NOVA Broadcast' : 'Voice Input'}
                </span>
                <p className="text-xs text-white font-medium truncate max-w-md">
                  {currentBroadcastText || 'Broadcasting plant notification...'}
                </p>
              </div>
              <div className="flex items-center gap-0.5 h-3 ml-2 shrink-0">
                <span className="w-0.5 bg-white/80 rounded-full h-3 animate-pulse" />
                <span className="w-0.5 bg-white/50 rounded-full h-2 animate-pulse" />
                <span className="w-0.5 bg-white/90 rounded-full h-3.5 animate-pulse" />
              </div>
            </div>
          </div>
        )}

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

      {/* Global Persistent Copilot Drawer */}
      <NovaCopilot />
    </div>
  )
}

export default AppShell
