import React, { useEffect } from 'react'
import { Outlet } from 'react-router-dom'
import { Sidebar } from './Sidebar'
import { TopBar } from './TopBar'
import { NovaCopilot } from '../copilot/NovaCopilot'
import { useRealtimeStore } from '../../stores/useRealtimeStore'
import { useGlobalWebSocket } from '../../ws/useGlobalWebSocket'
import { X, AlertTriangle, Volume2, Mic } from 'lucide-react'

export const AppShell: React.FC = () => {
  useGlobalWebSocket('global-ops')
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
    <div className="flex h-screen w-screen bg-slate-50 text-slate-900 overflow-hidden font-sans select-none">
      {/* Collapsed Rail wrapper for Sidebar (stable layout width) */}
      <div className="w-16 shrink-0 relative z-30 h-full">
        <Sidebar />
      </div>

      {/* Main Content Area */}
      <div className="flex-1 flex flex-col min-w-0 h-full overflow-hidden">
        {/* TopBar with Live Indicators & Copilot Launcher */}
        <TopBar />

        {/* Page Container */}
        <main className="flex-1 overflow-y-auto relative bg-slate-50 p-6">
          <Outlet />

          {/* Ambient Voice Floating Live Caption Bar */}
          {isAmbientVoiceActive && (ambientIsSpeaking || currentBroadcastText) && (
            <div className="fixed bottom-6 left-1/2 -translate-x-1/2 z-50 pointer-events-auto transition-all animate-in fade-in slide-in-from-bottom-4">
              <div className="flex items-center gap-3 px-4 py-2.5 rounded-full bg-slate-900/95 text-white shadow-2xl border border-cyan-500/40 backdrop-blur-md max-w-xl">
                {ambientIsSpeaking ? (
                  <div className="p-1.5 rounded-full bg-cyan-500/20 text-cyan-400 animate-pulse">
                    <Volume2 className="w-4 h-4" />
                  </div>
                ) : (
                  <div className="p-1.5 rounded-full bg-emerald-500/20 text-emerald-400 animate-pulse">
                    <Mic className="w-4 h-4" />
                  </div>
                )}
                <div className="flex flex-col min-w-0">
                  <span className="text-[10px] font-mono tracking-wider uppercase text-cyan-400 font-semibold">
                    {ambientIsSpeaking ? 'NOVA Spoken Broadcast' : 'Voice Input Detected'}
                  </span>
                  <p className="text-xs text-slate-200 font-medium truncate max-w-md">
                    {currentBroadcastText || 'Broadcasting plant notification...'}
                  </p>
                </div>
                {/* Audio wave indicator */}
                <div className="flex items-center gap-0.5 h-3 ml-2 shrink-0">
                  <span className="w-0.5 bg-cyan-400 rounded-full animate-[pulse_0.4s_ease-in-out_infinite] h-3" />
                  <span className="w-0.5 bg-cyan-400 rounded-full animate-[pulse_0.7s_ease-in-out_infinite] h-2" />
                  <span className="w-0.5 bg-cyan-400 rounded-full animate-[pulse_0.5s_ease-in-out_infinite] h-4" />
                </div>
              </div>
            </div>
          )}

          {/* Toast Notification Banner (for high/critical events) */}
          {toastNotifications.length > 0 && (
            <div className="fixed bottom-5 right-6 z-40 space-y-2 max-w-sm pointer-events-auto">
              {toastNotifications.map((t) => (
                <div
                  key={t.id}
                  className="bg-white border-l-4 border-red-500 rounded-lg p-3 shadow-xl border border-slate-200 flex items-start justify-between gap-3 animate-in slide-in-from-bottom"
                >
                  <div className="flex items-start gap-2.5">
                    <AlertTriangle className="w-4 h-4 text-red-600 shrink-0 mt-0.5" />
                    <div>
                      <h4 className="text-xs font-bold text-slate-900">{t.title}</h4>
                      <p className="text-xs text-slate-600 mt-0.5">{t.message}</p>
                    </div>
                  </div>
                  <button
                    onClick={() => dismissToast(t.id)}
                    className="text-slate-400 hover:text-slate-600 p-0.5"
                  >
                    <X className="w-4 h-4" />
                  </button>
                </div>
              ))}
            </div>
          )}
        </main>
      </div>

      {/* Global Persistent Copilot Drawer */}
      <NovaCopilot />
    </div>
  )
}

export default AppShell

