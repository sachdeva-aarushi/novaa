import React, { useEffect, useState } from 'react'
import { useLocation } from 'react-router-dom'
import {
  Sparkles,
  Clock,
  Mic,
  MicOff,
  Volume2,
  Radio,
  Activity,
} from 'lucide-react'
import { useRealtimeStore } from '../../stores/useRealtimeStore'

const ROUTE_LABELS: Record<string, string> = {
  '/command-center': 'Command Center',
  '/app': 'Command Center',
  '/simulation': 'Simulation',
  '/digital-twin': 'Digital Twin',
  '/twin': 'Digital Twin',
  '/alerts': 'Alerts & Cases',
  '/analytics': 'Risk Analytics',
  '/equipment': 'Equipment Explorer',
  '/history': 'Historical Intelligence',
}

export const TopBar: React.FC = () => {
  const { pathname } = useLocation()
  const [timeStr, setTimeStr] = useState('')
  const toggleCopilot = useRealtimeStore((s) => s.toggleCopilot)
  const isCopilotOpen = useRealtimeStore((s) => s.isCopilotOpen)

  const isAmbientVoiceActive = useRealtimeStore((s) => s.isAmbientVoiceActive)
  const ambientTranscript = useRealtimeStore((s) => s.ambientTranscript)
  const ambientIsSpeaking = useRealtimeStore((s) => s.ambientIsSpeaking)
  const toggleAmbientVoice = useRealtimeStore((s) => s.toggleAmbientVoice)

  const simulatorMode = useRealtimeStore((s) => s.simulatorMode)
  const activeIncident = useRealtimeStore((s) => s.activeIncident)

  useEffect(() => {
    const updateTime = () => {
      const now = new Date()
      setTimeStr(
        now.toLocaleTimeString([], {
          hour: '2-digit',
          minute: '2-digit',
          second: '2-digit',
        }) + ' UTC'
      )
    }
    updateTime()
    const timer = setInterval(updateTime, 1000)
    return () => clearInterval(timer)
  }, [])

  const sectionKey = Object.keys(ROUTE_LABELS).find((k) => pathname.startsWith(k))
  const sectionTitle = sectionKey ? ROUTE_LABELS[sectionKey] : 'Overview'

  return (
    <header className="nv-glass h-[60px] rounded-full px-5 flex items-center justify-between z-20 shrink-0 select-none gap-4">
      {/* Left: Breadcrumb & Plant Status */}
      <div className="flex items-center gap-3 min-w-0">
        <div className="flex items-center gap-2 text-xs text-zinc-400">
          <span className="font-medium text-zinc-500">NOVA</span>
          <span>/</span>
          <span className="font-semibold text-zinc-950 truncate">{sectionTitle}</span>
        </div>

        <div className="hidden md:flex items-center gap-1.5 px-3 py-1 rounded-full bg-zinc-900/[0.04] border border-zinc-900/[0.06] text-zinc-700 text-[11px] font-medium">
          <Activity className="w-3 h-3 text-zinc-900" strokeWidth={2} />
          <span>Supervisor Active</span>
        </div>

        <div
          className={`hidden xl:flex items-center gap-2 px-3 py-1 rounded-full text-[11px] font-medium border transition-colors ${
            simulatorMode === 'NOMINAL'
              ? 'bg-white text-zinc-600 border-zinc-200'
              : 'bg-zinc-950 text-white border-zinc-900'
          }`}
        >
          <span
            className={`w-1.5 h-1.5 rounded-full ${
              simulatorMode === 'NOMINAL' ? 'bg-zinc-400' : 'bg-white animate-pulse'
            }`}
          />
          <span>
            {simulatorMode === 'NOMINAL'
              ? 'Nominal'
              : `Incident · ${activeIncident?.asset_id || 'Active'}`}
          </span>
        </div>
      </div>

      {/* Center: Live Ambient Voice Banner */}
      <div className="hidden lg:flex items-center justify-center max-w-md mx-2 flex-1 min-w-0">
        {isAmbientVoiceActive && ambientTranscript ? (
          <div className="nv-dark-card flex items-center gap-2 px-3.5 py-1.5 rounded-full text-xs truncate">
            <Radio className="w-3.5 h-3.5 text-white shrink-0" />
            <span className="truncate font-medium text-zinc-100">
              “{ambientTranscript}”
            </span>
          </div>
        ) : isAmbientVoiceActive && ambientIsSpeaking ? (
          <div className="nv-dark-card flex items-center gap-2 px-3.5 py-1.5 rounded-full text-[11px] font-medium tracking-wide">
            <Volume2 className="w-3.5 h-3.5 text-white shrink-0" />
            <span>Broadcasting</span>
          </div>
        ) : null}
      </div>

      {/* Right: Ambient Voice Pill, Clock & Copilot Launcher */}
      <div className="flex items-center gap-2.5 text-xs shrink-0">
        <button
          id="toggle-ambient-voice"
          onClick={toggleAmbientVoice}
          title={
            isAmbientVoiceActive
              ? 'Mute Ambient Voice (M)'
              : 'Enable Ambient Voice (M)'
          }
          className={`flex items-center gap-2 px-3.5 py-1.5 rounded-full text-xs font-medium transition-all active:scale-95 border cursor-pointer ${
            isAmbientVoiceActive
              ? 'bg-zinc-950 text-white border-zinc-950 shadow-sm'
              : 'bg-white hover:bg-zinc-100 text-zinc-700 border-zinc-200'
          }`}
        >
          {isAmbientVoiceActive ? (
            <>
              {ambientIsSpeaking ? (
                <Volume2 className="w-3.5 h-3.5" strokeWidth={1.75} />
              ) : (
                <Mic className="w-3.5 h-3.5" strokeWidth={1.75} />
              )}
              <span className="hidden sm:inline">
                {ambientIsSpeaking ? 'Speaking' : 'Listening'}
              </span>
            </>
          ) : (
            <>
              <MicOff className="w-3.5 h-3.5 text-zinc-500" strokeWidth={1.75} />
              <span className="hidden sm:inline">Voice</span>
            </>
          )}
        </button>

        <div className="hidden sm:flex items-center gap-1.5 px-3.5 py-1.5 rounded-full bg-white border border-zinc-200 text-zinc-700 nv-tabular">
          <Clock className="w-3.5 h-3.5 text-zinc-400" strokeWidth={1.75} />
          <span className="text-[11px] font-mono">{timeStr || '12:00:00 UTC'}</span>
        </div>

        <button
          onClick={toggleCopilot}
          className={`flex items-center gap-2 px-4 py-1.5 rounded-full text-xs font-medium transition-all cursor-pointer active:scale-95 border ${
            isCopilotOpen
              ? 'bg-white text-zinc-950 border-zinc-950'
              : 'bg-zinc-950 hover:bg-zinc-800 text-white border-zinc-950 shadow-[0_8px_18px_-8px_rgba(0,0,0,0.45)]'
          }`}
        >
          <Sparkles className="w-3.5 h-3.5" strokeWidth={1.75} />
          <span>Copilot</span>
        </button>
      </div>
    </header>
  )
}
