import React, { useState } from 'react'
import { Mic, MicOff, Square, Volume2 } from 'lucide-react'
import { useRealtimeStore } from '../../stores/useRealtimeStore'

/**
 * Minimal persistent monochrome voice-control pill accessible on every page inside AppShell.
 * Uses the single shared ambientVoice session (Gnani STT/TTS) from useRealtimeStore so
 * navigation never creates duplicate microphone streams.
 */
export const PersistentVoiceControl: React.FC = () => {
  const isAmbientVoiceActive = useRealtimeStore((s) => s.isAmbientVoiceActive)
  const ambientTranscript = useRealtimeStore((s) => s.ambientTranscript)
  const ambientIsSpeaking = useRealtimeStore((s) => s.ambientIsSpeaking)
  const activeVoiceTranscript = useRealtimeStore((s) => s.activeVoiceTranscript)
  const voiceState = useRealtimeStore((s) => s.voiceState)
  const toggleAmbientVoice = useRealtimeStore((s) => s.toggleAmbientVoice)
  const bargeInVoice = useRealtimeStore((s) => s.bargeInVoice)

  const [pendingToggle, setPendingToggle] = useState(false)

  const isSpeaking = ambientIsSpeaking || voiceState === 'speaking'
  const isListening = isAmbientVoiceActive && !isSpeaking
  const caption = ambientTranscript || activeVoiceTranscript

  const handleToggleMic = async () => {
    if (pendingToggle) return
    setPendingToggle(true)
    try {
      await toggleAmbientVoice()
    } finally {
      setPendingToggle(false)
    }
  }

  return (
    <div
      className="fixed bottom-5 left-4 z-50 pointer-events-auto select-none"
      role="region"
      aria-label="Persistent voice control"
    >
      <div className="flex items-center gap-2 rounded-full bg-[#0e0e10]/95 backdrop-blur-xl border border-white/15 shadow-[0_18px_40px_-14px_rgba(0,0,0,0.75)] px-2 py-1.5 text-white">
        {/* Mic ON/OFF Toggle */}
        <button
          type="button"
          onClick={handleToggleMic}
          disabled={pendingToggle}
          aria-pressed={isAmbientVoiceActive}
          aria-label={isAmbientVoiceActive ? 'Turn continuous microphone off' : 'Turn continuous microphone on'}
          title={isAmbientVoiceActive ? 'Voice ON (click or press M to mute)' : 'Voice OFF (click or press M to enable)'}
          className={`w-9 h-9 rounded-full flex items-center justify-center border transition-colors cursor-pointer shrink-0 ${
            isAmbientVoiceActive
              ? 'bg-white text-zinc-950 border-white'
              : 'bg-white/[0.08] text-zinc-300 border-white/10 hover:bg-white/[0.16] hover:text-white'
          }`}
        >
          {isAmbientVoiceActive ? (
            <Mic className="w-4 h-4" strokeWidth={1.9} />
          ) : (
            <MicOff className="w-4 h-4" strokeWidth={1.9} />
          )}
        </button>

        {/* Status Indicator */}
        <div className="flex flex-col min-w-0 pr-1.5">
          <div className="flex items-center gap-1.5">
            {isSpeaking ? (
              <Volume2 className="w-3 h-3 text-white shrink-0" />
            ) : (
              <span
                className={`w-1.5 h-1.5 rounded-full shrink-0 ${
                  isListening ? 'bg-white animate-pulse' : 'bg-zinc-500'
                }`}
              />
            )}
            <span className="text-[10px] font-mono uppercase tracking-[0.12em] text-zinc-200 whitespace-nowrap">
              {isSpeaking ? 'Speaking' : isListening ? 'Listening' : 'Voice Idle'}
            </span>
          </div>
          {(isSpeaking || isListening) && caption && (
            <span className="text-[11px] text-zinc-400 truncate max-w-[200px] leading-tight mt-0.5">
              {caption}
            </span>
          )}
        </div>

        {/* Subtle Animated Waveform Bars when Active */}
        {(isSpeaking || isListening) && (
          <div className="flex items-center gap-0.5 h-3.5 pr-1 shrink-0" aria-hidden="true">
            <span className="w-0.5 bg-white/85 rounded-full h-2 animate-pulse" />
            <span className="w-0.5 bg-white/60 rounded-full h-3.5 animate-pulse" />
            <span className="w-0.5 bg-white/90 rounded-full h-2.5 animate-pulse" />
          </div>
        )}

        {/* Interrupt / Barge-In Button when Speaking */}
        {isSpeaking && (
          <button
            type="button"
            onClick={bargeInVoice}
            aria-label="Interrupt NOVA speech"
            title="Stop speaking (Esc)"
            className="w-7 h-7 rounded-full bg-white/15 hover:bg-white/25 text-white flex items-center justify-center transition-colors cursor-pointer shrink-0"
          >
            <Square className="w-3 h-3 fill-white" />
          </button>
        )}
      </div>
    </div>
  )
}

export default PersistentVoiceControl
