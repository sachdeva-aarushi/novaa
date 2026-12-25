import React, { useState, useRef, useEffect } from 'react'
import {
  X,
  Sparkles,
  Mic,
  MicOff,
  Send,
  CheckCircle2,
  Volume2,
  VolumeX,
  ShieldCheck,
  Radio,
  Square,
} from 'lucide-react'
import { useRealtimeStore } from '../../stores/useRealtimeStore'
import { voiceService } from '../../services/voiceService'
import { Button } from '../common/Button'

export const NovaCopilot: React.FC = () => {
  const isCopilotOpen = useRealtimeStore((s) => s.isCopilotOpen)
  const closeCopilot = useRealtimeStore((s) => s.closeCopilot)
  const messages = useRealtimeStore((s) => s.copilotMessages)
  const streaming = useRealtimeStore((s) => s.copilotStreaming)
  const voiceState = useRealtimeStore((s) => s.voiceState)
  const setVoiceState = useRealtimeStore((s) => s.setVoiceState)
  const autoSpeakVoice = useRealtimeStore((s) => s.autoSpeakVoice)
  const toggleAutoSpeakVoice = useRealtimeStore((s) => s.toggleAutoSpeakVoice)
  const voiceLatencyMs = useRealtimeStore((s) => s.voiceLatencyMs)
  const speakCopilotMessage = useRealtimeStore((s) => s.speakCopilotMessage)
  const bargeInVoice = useRealtimeStore((s) => s.bargeInVoice)
  const sendMessage = useRealtimeStore((s) => s.sendUserMessage)
  const approveRecommendation = useRealtimeStore((s) => s.approveRecommendation)
  const selectedEquipmentId = useRealtimeStore((s) => s.selectedEquipmentId)
  const equipment = useRealtimeStore((s) =>
    selectedEquipmentId ? s.equipment[selectedEquipmentId] : null
  )

  const [inputVal, setInputVal] = useState('')
  const [interimText, setInterimText] = useState('')
  const [currentlySpeakingMsgId, setCurrentlySpeakingMsgId] = useState<string | null>(null)
  const messagesEndRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (isCopilotOpen) {
      messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
    }
  }, [messages, isCopilotOpen, streaming, interimText])

  if (!isCopilotOpen) return null

  const handleSend = (textToSend?: string) => {
    const text = (textToSend !== undefined ? textToSend : inputVal).trim()
    if (!text) return
    sendMessage(text)
    setInputVal('')
    setInterimText('')
  }

  const handleVoiceToggle = () => {
    if (voiceState === 'speaking') {
      bargeInVoice()
      setCurrentlySpeakingMsgId(null)
      return
    }

    if (voiceState === 'listening') {
      voiceService.stopListening()
      setVoiceState('idle')
      setInterimText('')
      return
    }

    setInterimText('')
    setVoiceState('listening')

    voiceService.startListening({
      onStart: () => {
        setVoiceState('listening')
      },
      onResult: (transcript, isFinal) => {
        if (isFinal) {
          setInterimText('')
          setInputVal(transcript)
          setVoiceState('processing')
          sendMessage(transcript, true).finally(() => {
            if (voiceService.isSpeaking()) {
              setVoiceState('speaking')
            } else {
              setVoiceState('idle')
            }
          })
        } else {
          setInterimText(transcript)
        }
      },
      onError: (err) => {
        console.warn('Voice input error:', err)
        setVoiceState('idle')
        setInterimText('')
      },
      onEnd: () => {
        if (useRealtimeStore.getState().voiceState === 'listening') {
          setVoiceState('idle')
        }
      },
    })
  }

  const handlePlayMessageVoice = (msgId: string, text: string) => {
    if (currentlySpeakingMsgId === msgId && voiceState === 'speaking') {
      bargeInVoice()
      setCurrentlySpeakingMsgId(null)
      return
    }

    setCurrentlySpeakingMsgId(msgId)
    speakCopilotMessage(text).finally(() => {
      setCurrentlySpeakingMsgId(null)
    })
  }

  const quickPrompts = [
    { label: 'Status & Alarms', prompt: 'What is the operational status and active alarms for F-201A?' },
    { label: 'Tube Temp Risk', prompt: 'Analyze radiant tube skin temperature anomaly and run ML surrogate.' },
    { label: 'Emergency SOP', prompt: 'What is the standard operating emergency procedure for furnace trip?' },
  ]

  return (
    <div className="nova-overlay fixed top-3 right-3 bottom-3 w-[calc(100%-24px)] sm:w-[448px] nv-glass-strong rounded-[28px] z-50 flex flex-col overflow-hidden">
      {/* ── Header ── */}
      <div className="p-4 border-b border-zinc-900/[0.06] flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-full bg-zinc-950 flex items-center justify-center text-white shrink-0">
            <Sparkles className="w-4 h-4" strokeWidth={1.75} />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <span className="font-serif text-base text-zinc-950 leading-none">
                NOVA Copilot
              </span>
              <span className="px-2 py-0.5 text-[9px] font-mono uppercase tracking-[0.08em] bg-zinc-950 text-white rounded-full flex items-center gap-1">
                <Radio className="w-2.5 h-2.5" />
                Live
              </span>
            </div>
            <p className="text-[11px] text-zinc-500 mt-1">
              Grounded reasoning & voice interface
            </p>
          </div>
        </div>

        <div className="flex items-center gap-1.5">
          <button
            onClick={toggleAutoSpeakVoice}
            title={autoSpeakVoice ? 'Mute audio output' : 'Unmute audio output'}
            className={`w-8 h-8 rounded-full border flex items-center justify-center transition-colors cursor-pointer ${
              autoSpeakVoice
                ? 'bg-zinc-950 text-white border-zinc-950'
                : 'bg-white text-zinc-400 border-zinc-200 hover:text-zinc-900'
            }`}
          >
            {autoSpeakVoice ? <Volume2 className="w-3.5 h-3.5" /> : <VolumeX className="w-3.5 h-3.5" />}
          </button>

          <button
            onClick={() => {
              bargeInVoice()
              closeCopilot()
            }}
            aria-label="Close Copilot"
            className="w-8 h-8 rounded-full text-zinc-400 hover:text-zinc-950 hover:bg-zinc-900/[0.06] flex items-center justify-center transition-colors cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* ── Target Context Strip ── */}
      <div className="px-4 py-2.5 bg-zinc-950 text-white flex items-center justify-between text-[11px] font-mono">
        <span className="text-zinc-400 truncate">
          Asset:{' '}
          <strong className="text-white font-medium">
            {equipment ? `${equipment.tag} (${equipment.name})` : 'F-201A Crude Charge Furnace'}
          </strong>
        </span>
        <span className="px-2 py-0.5 rounded-full bg-white/15 text-white nv-tabular shrink-0 ml-2">
          {equipment ? `Risk ${equipment.riskScore}` : 'Bay 3'}
        </span>
      </div>

      {/* ── Voice Status Bar ── */}
      <div className="px-4 py-2 bg-zinc-50 border-b border-zinc-900/[0.06] flex items-center justify-between text-[11px] font-mono text-zinc-600">
        <div className="flex items-center gap-2">
          <span
            className={`w-1.5 h-1.5 rounded-full ${
              voiceState === 'idle' ? 'bg-zinc-400' : 'bg-zinc-950 animate-pulse'
            }`}
          />
          <span className="uppercase tracking-[0.06em]">
            {voiceState === 'listening'
              ? 'Listening...'
              : voiceState === 'speaking'
              ? 'Speaking · Tap mic to interrupt'
              : voiceState === 'processing'
              ? 'Reasoning...'
              : 'Voice ready'}
          </span>
        </div>
        <span className="text-zinc-400 nv-tabular">{voiceLatencyMs || 142} ms</span>
      </div>

      {/* ── Message Log ── */}
      <div className="flex-1 overflow-y-auto p-4 space-y-4 text-xs">
        {messages.map((msg) => (
          <div
            key={msg.id}
            className={`flex flex-col ${
              msg.sender === 'user' ? 'items-end' : 'items-start'
            }`}
          >
            <div className="flex items-center gap-2 text-[10px] text-zinc-400 font-mono mb-1">
              <span>{msg.sender === 'user' ? 'Operator' : 'NOVA'}</span>
              <span>·</span>
              <span>{msg.timestamp}</span>
              {msg.sender === 'nova' && (
                <button
                  onClick={() => handlePlayMessageVoice(msg.id, msg.text)}
                  title={
                    currentlySpeakingMsgId === msg.id && voiceState === 'speaking'
                      ? 'Stop audio'
                      : 'Speak message'
                  }
                  className="ml-0.5 p-0.5 hover:text-zinc-950 transition-colors cursor-pointer"
                >
                  {currentlySpeakingMsgId === msg.id && voiceState === 'speaking' ? (
                    <Square className="w-3 h-3 text-zinc-950 fill-zinc-950" />
                  ) : (
                    <Volume2 className="w-3 h-3 text-zinc-400 hover:text-zinc-950" />
                  )}
                </button>
              )}
            </div>

            <div
              className={`px-3.5 py-2.5 rounded-[18px] max-w-[92%] leading-relaxed ${
                msg.sender === 'user'
                  ? 'bg-zinc-950 text-white rounded-tr-sm'
                  : 'bg-zinc-100 border border-zinc-900/[0.06] text-zinc-800 rounded-tl-sm'
              }`}
            >
              <p className="whitespace-pre-wrap">{msg.text}</p>
            </div>

            {msg.recommendation && (
              <div className="mt-2.5 w-full bg-white border border-zinc-900/15 rounded-[20px] p-4 space-y-3 shadow-sm">
                <div className="flex items-center justify-between border-b border-zinc-900/[0.06] pb-2">
                  <div className="flex items-center gap-1.5 text-zinc-950 font-semibold text-[11px] uppercase tracking-[0.06em]">
                    <ShieldCheck className="w-4 h-4" />
                    <span>Advisory Action</span>
                  </div>
                  <span className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-zinc-950 text-white nv-tabular">
                    {msg.recommendation.confidencePercent}% conf
                  </span>
                </div>

                <div className="text-xs font-medium text-zinc-900">
                  {msg.recommendation.actionTitle}
                </div>

                <div className="grid grid-cols-2 gap-2 text-[11px] font-mono text-zinc-600 bg-zinc-50 p-2.5 rounded-xl border border-zinc-900/[0.06]">
                  <div>Evidence: {msg.recommendation.evidenceCount} docs</div>
                  <div>Telemetry: {msg.recommendation.correlatedSignalsCount} signals</div>
                </div>

                {msg.recommendation.approved ? (
                  <div className="px-3 py-2 rounded-xl bg-zinc-950 text-white text-xs font-medium flex items-center gap-2">
                    <CheckCircle2 className="w-4 h-4" />
                    <span>Approved & Applied</span>
                  </div>
                ) : (
                  <Button
                    variant="primary"
                    size="sm"
                    className="w-full"
                    icon={<CheckCircle2 className="w-3.5 h-3.5" />}
                    onClick={() => approveRecommendation()}
                  >
                    Approve Mitigation
                  </Button>
                )}
              </div>
            )}
          </div>
        ))}

        {interimText && (
          <div className="flex items-center gap-2 text-xs font-mono text-zinc-700 p-2.5 bg-zinc-100 rounded-xl border border-zinc-200">
            <Mic className="w-3.5 h-3.5 text-zinc-900" />
            <span>“{interimText}...”</span>
          </div>
        )}

        {streaming && (
          <div className="flex items-center gap-2 text-xs font-mono text-zinc-600 p-2.5 bg-zinc-50 rounded-xl border border-zinc-200">
            <span className="w-1.5 h-1.5 rounded-full bg-zinc-950 animate-ping" />
            <span>Correlating telemetry, memory, and models...</span>
          </div>
        )}

        <div ref={messagesEndRef} />
      </div>

      {/* ── Quick Prompts ── */}
      <div className="px-4 py-2.5 border-t border-zinc-900/[0.06] flex items-center gap-1.5 overflow-x-auto text-[11px]">
        {quickPrompts.map((qp, idx) => (
          <button
            key={idx}
            onClick={() => handleSend(qp.prompt)}
            className="px-3 py-1 rounded-full bg-white hover:bg-zinc-950 hover:text-white border border-zinc-200 text-zinc-700 shrink-0 transition-colors cursor-pointer"
          >
            {qp.label}
          </button>
        ))}
      </div>

      {/* ── Bottom Input & Voice Control ── */}
      <div className="p-3.5 border-t border-zinc-900/[0.06] bg-white/70">
        <div className="flex items-center gap-2">
          <button
            onClick={handleVoiceToggle}
            title={
              voiceState === 'speaking'
                ? 'Interrupt NOVA'
                : voiceState === 'listening'
                ? 'Stop listening'
                : 'Speak to NOVA'
            }
            className={`w-10 h-10 rounded-full border flex items-center justify-center transition-all cursor-pointer shrink-0 ${
              voiceState === 'speaking' || voiceState === 'listening'
                ? 'bg-zinc-950 text-white border-zinc-950'
                : 'bg-white hover:bg-zinc-100 text-zinc-800 border-zinc-300'
            }`}
          >
            {voiceState === 'speaking' ? (
              <Square className="w-3.5 h-3.5 fill-white" />
            ) : voiceState === 'listening' ? (
              <MicOff className="w-4 h-4" />
            ) : (
              <Mic className="w-4 h-4" />
            )}
          </button>

          <input
            type="text"
            placeholder={
              voiceState === 'speaking'
                ? 'Speaking (tap mic to interrupt)...'
                : voiceState === 'listening'
                ? 'Listening...'
                : 'Ask NOVA...'
            }
            value={inputVal}
            onChange={(e) => setInputVal(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && handleSend()}
            className="flex-1 bg-white border border-zinc-200 rounded-full px-4 py-2.5 text-xs text-zinc-950 placeholder-zinc-400 focus:outline-none focus:border-zinc-950"
          />

          <button
            onClick={() => handleSend()}
            disabled={!inputVal.trim() && !interimText}
            aria-label="Send message"
            className="w-10 h-10 rounded-full bg-zinc-950 hover:bg-zinc-800 disabled:opacity-35 text-white flex items-center justify-center cursor-pointer transition-colors shrink-0"
          >
            <Send className="w-4 h-4" />
          </button>
        </div>

        <div className="flex items-center justify-between text-[10px] font-mono text-zinc-400 mt-2 px-2">
          <span>Push-to-Talk · Barge-In</span>
          <span className="text-zinc-600">Audio Ready</span>
        </div>
      </div>
    </div>
  )
}
