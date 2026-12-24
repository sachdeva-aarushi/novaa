import React, { useEffect, useState } from 'react'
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

export const TopBar: React.FC = () => {
  const [timeStr, setTimeStr] = useState('')
  const toggleCopilot = useRealtimeStore((s) => s.toggleCopilot)
  const isCopilotOpen = useRealtimeStore((s) => s.isCopilotOpen)

  const isAmbientVoiceActive = useRealtimeStore((s) => s.isAmbientVoiceActive)
  const ambientTranscript = useRealtimeStore((s) => s.ambientTranscript)
  const ambientIsSpeaking = useRealtimeStore((s) => s.ambientIsSpeaking)
  const toggleAmbientVoice = useRealtimeStore((s) => s.toggleAmbientVoice)

  useEffect(() => {
    const updateTime = () => {
      const now = new Date()
      setTimeStr(
        now.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }) +
        ' UTC'
      )
    }
    updateTime()
    const timer = setInterval(updateTime, 1000)
    return () => clearInterval(timer)
  }, [])

  const simulatorMode = useRealtimeStore((s) => s.simulatorMode)
  const activeIncident = useRealtimeStore((s) => s.activeIncident)

  return (
    <header className="h-14 bg-white border-b border-slate-200 px-5 flex items-center justify-between z-20 shrink-0 select-none">
      {/* Left: Plant Unit & Live status */}
      <div className="flex items-center gap-3">
        <div className="flex items-center gap-2">
          <span className="w-2.5 h-2.5 rounded-full bg-emerald-500 animate-ping" />
          <span className="font-heading font-bold text-sm text-slate-900 tracking-tight">
            Petrochemical Complex
          </span>
        </div>

        <div className="hidden md:flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-emerald-50 border border-emerald-200 text-emerald-700 text-[11px] font-medium font-mono">
          <Activity className="w-3 h-3 text-emerald-600 animate-pulse" />
          <span>AUTONOMOUS PLANT SUPERVISOR ON</span>
        </div>

        {/* Live Simulator Mode Indicator */}
        <div
          className={`hidden xl:flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-medium font-mono border ${
            simulatorMode === 'NOMINAL'
              ? 'bg-slate-100 text-slate-700 border-slate-300'
              : 'bg-rose-50 text-rose-700 border-rose-300 animate-pulse'
          }`}
        >
          <span
            className={`w-2 h-2 rounded-full ${
              simulatorMode === 'NOMINAL' ? 'bg-emerald-500' : 'bg-rose-500 animate-ping'
            }`}
          />
          <span>
            {simulatorMode === 'NOMINAL'
              ? 'SIMULATOR: NOMINAL'
              : `SIMULATOR: INCIDENT (${activeIncident?.asset_id || 'ACTIVE'})`}
          </span>
        </div>
      </div>

      {/* Center: Live Ambient Voice Transcript/Activity Banner */}
      <div className="hidden lg:flex items-center justify-center max-w-md mx-2 flex-1">
        {isAmbientVoiceActive && ambientTranscript ? (
          <div className="flex items-center gap-2 px-3 py-1 rounded-full bg-slate-900 text-slate-100 text-xs shadow-md border border-slate-700 animate-in fade-in zoom-in-95 truncate">
            <Radio className="w-3.5 h-3.5 text-cyan-400 shrink-0 animate-pulse" />
            <span className="truncate font-sans font-medium text-slate-200">
              "{ambientTranscript}"
            </span>
          </div>
        ) : isAmbientVoiceActive && ambientIsSpeaking ? (
          <div className="flex items-center gap-2 px-3 py-1 rounded-full bg-cyan-950 text-cyan-200 text-xs border border-cyan-800 shadow-sm animate-pulse">
            <Volume2 className="w-3.5 h-3.5 text-cyan-400 shrink-0" />
            <span className="font-mono text-[11px] font-medium tracking-wide">
              NOVA BROADCASTING TO PLANT
            </span>
          </div>
        ) : null}
      </div>

      {/* Right: Ambient Mic Pill, Clock & Nova Copilot Launcher */}
      <div className="flex items-center gap-3 font-mono text-xs">
        {/* Continuous Autonomous Voice Button */}
        <button
          id="toggle-ambient-voice"
          onClick={toggleAmbientVoice}
          title={isAmbientVoiceActive ? 'Click to Mute Ambient Voice' : 'Click to Enable Autonomous Ambient Voice'}
          className={`flex items-center gap-2 px-3 py-1.5 rounded-full font-sans text-xs font-semibold shadow-xs transition-all active:scale-95 border ${
            isAmbientVoiceActive
              ? ambientIsSpeaking
                ? 'bg-cyan-600 text-white border-cyan-500 ring-2 ring-cyan-400/50 shadow-cyan-500/20 animate-pulse'
                : 'bg-emerald-600 hover:bg-emerald-700 text-white border-emerald-500 ring-2 ring-emerald-400/30'
              : 'bg-slate-100 hover:bg-slate-200 text-slate-700 border-slate-300'
          }`}
        >
          {isAmbientVoiceActive ? (
            <>
              {ambientIsSpeaking ? (
                <Volume2 className="w-3.5 h-3.5 text-white animate-bounce" />
              ) : (
                <Mic className="w-3.5 h-3.5 text-white animate-pulse" />
              )}
              <span className="hidden sm:inline">
                {ambientIsSpeaking ? 'NOVA Speaking' : 'Listening Ambiently'}
              </span>
              {/* Animated mini sound bars */}
              <div className="flex items-center gap-0.5 h-3">
                <span className="w-0.5 bg-white rounded-full animate-[pulse_0.6s_ease-in-out_infinite] h-2" />
                <span className="w-0.5 bg-white rounded-full animate-[pulse_0.4s_ease-in-out_infinite] h-3" />
                <span className="w-0.5 bg-white rounded-full animate-[pulse_0.7s_ease-in-out_infinite] h-1.5" />
              </div>
            </>
          ) : (
            <>
              <MicOff className="w-3.5 h-3.5 text-slate-500" />
              <span className="hidden sm:inline">Start Ambient Voice</span>
            </>
          )}
        </button>

        {/* Clock */}
        <div className="hidden sm:flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-slate-50 border border-slate-200 text-slate-700">
          <Clock className="w-3.5 h-3.5 text-slate-400" />
          <span className="text-[11px] font-mono font-medium">{timeStr || '12:00:00 UTC'}</span>
        </div>

        {/* Global Copilot Launcher CTA - Clean rounded pill styling */}
        <button
          onClick={toggleCopilot}
          className={`flex items-center gap-2 px-4 py-1.5 rounded-full font-sans text-xs font-bold transition-all cursor-pointer shadow-xs active:scale-95 ${
            isCopilotOpen
              ? 'bg-orange-600 text-white border border-orange-700'
              : 'bg-[#1E293B] hover:bg-slate-800 text-white border border-slate-800 hover:border-slate-700'
          }`}
        >
          <span className="w-2 h-2 rounded-full bg-orange-400 animate-pulse" />
          <Sparkles className="w-3.5 h-3.5 text-orange-300" />
          <span>NOVA Copilot</span>
        </button>
      </div>
    </header>
  )
}
