import React, { useState, useRef, useEffect } from 'react'
import {
  Mic,
  MicOff,
  ArrowRight,
  CheckCircle2,
  Volume2,
  VolumeX,
  ShieldCheck,
  Square,
} from 'lucide-react'
import { useRealtimeStore } from '../stores/useRealtimeStore'
import { voiceService } from '../services/voiceService'
import { NovaWaveGrid } from '../components/copilot/NovaWaveGrid'
import novaLogo from '../assets/nova-logo.png'

const SUGGESTION_CARDS = [
  {
    title: 'Plant Status & Active Alarms',
    prompt:
      'What is the current operational status across our cracking unit, and are there any active alarms, elevated readings, or equipment operating outside nominal limits right now?',
  },
  {
    title: 'Furnace F-201A Thermal Risk',
    prompt:
      'Analyze the coil outlet temperature and tube metal temperature risk profile on Steam Cracker Furnace F-201A. Highlight any drift patterns or thermal margin concerns that need investigation.',
  },
  {
    title: 'Compressor K-201 Fault Diagnosis',
    prompt:
      'Diagnose current vibration, bearing temperature, and discharge pressure trends on Cracked Gas Compressor K-201. Are there correlated upstream or downstream signals suggesting developing fault conditions?',
  },
  {
    title: 'Emergency SOP & Incident Precedent',
    prompt:
      'What is the approved standard operating procedure for a furnace trip or high gas alarm with active hot-work permits nearby, and what historical precedents apply to this scenario?',
  },
]

export const TalkToNovaPage: React.FC = () => {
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
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, streaming, interimText])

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
      onStart: () => setVoiceState('listening'),
      onResult: (transcript, isFinal) => {
        if (isFinal) {
          setInterimText('')
          setInputVal(transcript)
          setVoiceState('processing')
          sendMessage(transcript, true).finally(() => {
            setVoiceState(voiceService.isSpeaking() ? 'speaking' : 'idle')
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
    speakCopilotMessage(text).finally(() => setCurrentlySpeakingMsgId(null))
  }

  const hasConversation = messages.length > 0
  const assetLabel = equipment ? `${equipment.tag} (${equipment.name})` : 'F-201A'

  return (
    <div className="fixed inset-0 bg-[#080808] text-white overflow-hidden select-text">
      {/* Real-time 3D cursor-reactive wireframe wave grid */}
      <NovaWaveGrid />

      {/* Subtle top-to-bottom vignette to ensure text legibility */}
      <div
        aria-hidden="true"
        className="fixed inset-0 pointer-events-none z-0"
        style={{
          background:
            'radial-gradient(ellipse 80% 55% at 50% 25%, rgba(8,8,8,0.68) 0%, rgba(8,8,8,0.18) 65%, rgba(8,8,8,0.55) 100%)',
        }}
      />

      {/* Main foreground layout */}
      <div className="relative z-10 h-full w-full flex flex-col">
        {/* Top bar: NOVA logo next to hamburger menu (left) + compact asset & audio pill (right) */}
        <div className="flex items-center justify-between px-4 sm:px-6 pt-4 pb-2 shrink-0">
          <div className="pl-14 flex items-center gap-2.5 select-none">
            <img
              src={novaLogo}
              alt="NOVA"
              className="h-8 w-auto object-contain opacity-95"
            />
          </div>

          <div className="flex items-center gap-2.5 bg-[#101012]/75 backdrop-blur-md border border-white/[0.12] rounded-full pl-3.5 pr-1.5 py-1.5 text-[11px] font-mono text-zinc-300">
            <span className="w-1.5 h-1.5 rounded-full bg-white shrink-0" />
            <span className="truncate max-w-[160px] sm:max-w-[240px]">
              Asset: <strong className="text-white font-medium">{assetLabel}</strong>
            </span>
            {voiceLatencyMs !== null && (
              <span className="text-zinc-500 hidden sm:inline nv-tabular">
                {voiceLatencyMs} ms
              </span>
            )}
            <button
              type="button"
              onClick={toggleAutoSpeakVoice}
              title={autoSpeakVoice ? 'Mute audio output' : 'Unmute audio output'}
              aria-label={autoSpeakVoice ? 'Mute audio output' : 'Unmute audio output'}
              className={`w-7 h-7 rounded-full border flex items-center justify-center transition-colors cursor-pointer shrink-0 ${
                autoSpeakVoice
                  ? 'bg-white text-zinc-950 border-white'
                  : 'bg-white/[0.06] text-zinc-400 border-white/[0.12] hover:text-white'
              }`}
            >
              {autoSpeakVoice ? (
                <Volume2 className="w-3.5 h-3.5" />
              ) : (
                <VolumeX className="w-3.5 h-3.5" />
              )}
            </button>
          </div>
        </div>

        {/* Center Scrollable Stage */}
        <div className="flex-1 overflow-y-auto px-4 sm:px-6">
          <div className="max-w-[900px] mx-auto min-h-full flex flex-col justify-center py-4 sm:py-6">
            {!hasConversation ? (
              <div className="flex flex-col items-center my-auto w-full">
                {/* Large translucent dark 2x2 prompt cards (no heading; disappear once chat starts) */}
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 sm:gap-5 w-full">
                  {SUGGESTION_CARDS.map((card) => (
                    <button
                      key={card.title}
                      type="button"
                      onClick={() => handleSend(card.prompt)}
                      className="group rounded-2xl bg-[#0e0e10]/70 hover:bg-[#16161b]/85 backdrop-blur-md border border-white/[0.16] hover:border-white/40 p-6 sm:p-7 min-h-[148px] text-left transition-all duration-200 cursor-pointer flex flex-col justify-start"
                    >
                      <div className="text-[15px] font-semibold text-white tracking-normal">
                        {card.title}
                      </div>
                      <p className="text-[13px] text-zinc-400 group-hover:text-zinc-200 mt-2.5 leading-relaxed">
                        {card.prompt}
                      </p>
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              <div className="space-y-4 w-full pb-4 mt-auto">
                {messages.map((msg) => (
                  <div
                    key={msg.id}
                    className={`flex flex-col ${
                      msg.sender === 'user' ? 'items-end' : 'items-start'
                    }`}
                  >
                    <div className="flex items-center gap-2 text-[10px] text-zinc-500 font-mono mb-1.5 px-1">
                      <span className={msg.sender === 'user' ? 'text-zinc-400' : 'text-zinc-300'}>
                        {msg.sender === 'user' ? 'Operator' : 'NOVA'}
                      </span>
                      <span>·</span>
                      <span>{msg.timestamp}</span>
                      {msg.sender === 'nova' && (
                        <button
                          type="button"
                          onClick={() => handlePlayMessageVoice(msg.id, msg.text)}
                          title={
                            currentlySpeakingMsgId === msg.id && voiceState === 'speaking'
                              ? 'Stop audio'
                              : 'Speak message'
                          }
                          aria-label={
                            currentlySpeakingMsgId === msg.id && voiceState === 'speaking'
                              ? 'Stop audio'
                              : 'Speak message'
                          }
                          className="p-0.5 text-zinc-400 hover:text-white transition-colors cursor-pointer"
                        >
                          {currentlySpeakingMsgId === msg.id && voiceState === 'speaking' ? (
                            <Square className="w-3 h-3 text-white fill-white" />
                          ) : (
                            <Volume2 className="w-3 h-3" />
                          )}
                        </button>
                      )}
                    </div>

                    <div
                      className={`px-4 py-3 rounded-2xl max-w-[88%] sm:max-w-[80%] leading-relaxed backdrop-blur-md border ${
                        msg.sender === 'user'
                          ? 'bg-white/[0.11] border-white/25 text-white rounded-tr-sm'
                          : 'bg-[#0e0e10]/82 border-white/[0.13] text-zinc-100 rounded-tl-sm'
                      }`}
                    >
                      <p className="whitespace-pre-wrap text-[13.5px]">{msg.text}</p>
                    </div>

                    {msg.recommendation && (
                      <div className="mt-2.5 w-full max-w-lg rounded-2xl bg-[#101013]/85 backdrop-blur-md border border-white/[0.16] p-4 space-y-3">
                        <div className="flex items-center justify-between border-b border-white/[0.08] pb-2">
                          <div className="flex items-center gap-1.5 text-white font-semibold text-[11px] uppercase tracking-[0.06em]">
                            <ShieldCheck className="w-4 h-4" />
                            <span>Advisory Action</span>
                          </div>
                          <span className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-white text-zinc-950 nv-tabular">
                            {msg.recommendation.confidencePercent}% conf
                          </span>
                        </div>
                        <div className="text-[13px] font-medium text-zinc-100">
                          {msg.recommendation.actionTitle}
                        </div>
                        <div className="grid grid-cols-2 gap-2 text-[11px] font-mono text-zinc-300 bg-white/[0.04] p-2.5 rounded-xl border border-white/[0.08]">
                          <div>Evidence: {msg.recommendation.evidenceCount} docs</div>
                          <div>Telemetry: {msg.recommendation.correlatedSignalsCount} signals</div>
                        </div>
                        {msg.recommendation.approved ? (
                          <div className="px-3 py-2 rounded-xl bg-white text-zinc-950 text-xs font-medium flex items-center gap-2">
                            <CheckCircle2 className="w-4 h-4" />
                            <span>Approved & Applied</span>
                          </div>
                        ) : (
                          <button
                            type="button"
                            onClick={() => approveRecommendation()}
                            className="w-full py-2 px-3 rounded-xl bg-white hover:bg-zinc-200 text-zinc-950 text-xs font-semibold flex items-center justify-center gap-2 transition-colors cursor-pointer"
                          >
                            <CheckCircle2 className="w-3.5 h-3.5" />
                            <span>Approve Mitigation</span>
                          </button>
                        )}
                      </div>
                    )}
                  </div>
                ))}

                {interimText && (
                  <div className="flex items-center gap-2 text-xs font-mono text-zinc-200 px-3.5 py-2.5 rounded-2xl bg-[#101012]/80 backdrop-blur-md border border-white/[0.14] w-fit">
                    <Mic className="w-3.5 h-3.5 text-white" />
                    <span>“{interimText}...”</span>
                  </div>
                )}

                {streaming && (
                  <div className="flex items-center gap-2 text-xs font-mono text-zinc-300 px-3.5 py-2.5 rounded-2xl bg-[#101012]/80 backdrop-blur-md border border-white/[0.14] w-fit">
                    <span className="w-1.5 h-1.5 rounded-full bg-white animate-ping" />
                    <span>Correlating telemetry, memory, and models...</span>
                  </div>
                )}

                <div ref={messagesEndRef} />

                {/* Compact suggestion pills above composer */}
                <div className="flex items-center gap-2 overflow-x-auto pt-2 pb-1">
                  {SUGGESTION_CARDS.map((card) => (
                    <button
                      key={card.title}
                      type="button"
                      onClick={() => handleSend(card.prompt)}
                      className="px-3 py-1.5 rounded-full bg-[#101012]/70 hover:bg-white hover:text-zinc-950 backdrop-blur-md border border-white/[0.14] text-[11px] text-zinc-300 shrink-0 transition-colors cursor-pointer"
                    >
                      {card.title}
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>

        {/* Floating Rounded Dark Glass Input Bar */}
        <div className="shrink-0 px-4 sm:px-6 pb-5 pt-2">
          <div className="max-w-[900px] mx-auto">
            <div className="rounded-2xl bg-[#0c0c0e]/75 backdrop-blur-xl border border-white/[0.18] focus-within:border-white/40 transition-colors p-2 pl-2.5 flex items-center gap-2.5 shadow-[0_24px_60px_-20px_rgba(0,0,0,0.9)]">
              <button
                type="button"
                onClick={handleVoiceToggle}
                title={
                  voiceState === 'speaking'
                    ? 'Interrupt NOVA'
                    : voiceState === 'listening'
                    ? 'Stop listening'
                    : 'Speak to NOVA'
                }
                aria-label={
                  voiceState === 'speaking'
                    ? 'Interrupt NOVA'
                    : voiceState === 'listening'
                    ? 'Stop listening'
                    : 'Speak to NOVA'
                }
                className={`w-10 h-10 rounded-xl border flex items-center justify-center transition-all cursor-pointer shrink-0 ${
                  voiceState === 'speaking' || voiceState === 'listening'
                    ? 'bg-white text-zinc-950 border-white'
                    : 'bg-white/[0.07] hover:bg-white/[0.14] text-zinc-200 border-white/[0.12]'
                }`}
              >
                {voiceState === 'speaking' ? (
                  <Square className="w-4 h-4 fill-zinc-950" />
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
                    ? 'NOVA is speaking (tap mic to interrupt)...'
                    : voiceState === 'listening'
                    ? 'Listening...'
                    : 'Ask NOVA anything about telemetry, equipment risk, or plant procedures...'
                }
                value={inputVal}
                onChange={(e) => setInputVal(e.target.value)}
                onKeyDown={(e) => e.key === 'Enter' && handleSend()}
                className="flex-1 bg-transparent border-0 text-[13.5px] text-white placeholder-zinc-500 focus:outline-none px-1.5 min-w-0"
              />

              <button
                type="button"
                onClick={() => handleSend()}
                disabled={!inputVal.trim() && !interimText}
                aria-label="Send message"
                className="w-10 h-10 rounded-xl bg-zinc-400/90 hover:bg-white disabled:bg-zinc-600/60 disabled:text-zinc-900 disabled:opacity-50 text-zinc-950 flex items-center justify-center cursor-pointer transition-colors shrink-0"
              >
                <ArrowRight className="w-4 h-4" strokeWidth={2} />
              </button>
            </div>

            <div className="flex items-center justify-between text-[10px] font-mono text-zinc-500 mt-2 px-2">
              <span>
                {voiceState === 'listening'
                  ? 'Listening for voice command'
                  : voiceState === 'speaking'
                  ? 'Speaking — tap mic to barge in'
                  : voiceState === 'processing'
                  ? 'Processing query'
                  : 'Push-to-Talk · Grounded Advisory · Human-in-the-Loop'}
              </span>
              <span>{hasConversation ? `${messages.length} messages` : 'Ready'}</span>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}

export default TalkToNovaPage
