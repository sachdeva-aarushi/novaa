import React, { useState, useRef, useEffect } from 'react'
import {
  Sparkles,
  Mic,
  MicOff,
  Send,
  CheckCircle2,
  Volume2,
  VolumeX,
  ShieldCheck,
  Square,
  Activity,
  Flame,
  Cpu,
  History,
} from 'lucide-react'
import { useRealtimeStore } from '../stores/useRealtimeStore'
import { voiceService } from '../services/voiceService'
import { Button } from '../components/common/Button'

const SUGGESTION_CARDS = [
  {
    icon: Activity,
    title: 'Plant Status',
    prompt: 'What is the operational status and active alarms for F-201A?',
    caption: 'Live telemetry & alarm overview',
  },
  {
    icon: Flame,
    title: 'Furnace COT Risk',
    prompt: 'Analyze radiant tube skin temperature anomaly and run ML surrogate.',
    caption: 'Thermal margin & tube integrity check',
  },
  {
    icon: Cpu,
    title: 'Fault Diagnosis',
    prompt: 'Diagnose vibration and bearing temperature trends on compressor K-201.',
    caption: 'Cross-signal correlation & root cause',
  },
  {
    icon: History,
    title: 'Emergency SOP',
    prompt: 'What is the standard operating emergency procedure for furnace trip?',
    caption: 'Historical precedent & safety protocol',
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

  return (
    <div className="max-w-[980px] mx-auto min-h-[calc(100vh-112px)] flex flex-col justify-between gap-6 pb-4">
      {/* ── Top Centered Intro & Floating Suggestion Cards ── */}
      {!hasConversation ? (
        <div className="flex-1 flex flex-col items-center justify-center text-center gap-8 pt-6">
          <div className="space-y-3 max-w-xl">
            <div className="w-14 h-14 mx-auto rounded-full bg-zinc-950 text-white flex items-center justify-center shadow-[0_18px_36px_-14px_rgba(0,0,0,0.5)]">
              <Sparkles className="w-6 h-6" strokeWidth={1.6} />
            </div>
            <h1 className="text-4xl font-normal text-zinc-950 tracking-tight">
              Talk to NOVA
            </h1>
            <p className="text-[13.5px] text-zinc-500 leading-relaxed">
              Ask about live telemetry, equipment health, fault diagnosis, active permits,
              or historical incident precedent. All answers are advisory and grounded in plant state.
            </p>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5 w-full max-w-2xl">
            {SUGGESTION_CARDS.map((card) => {
              const Icon = card.icon
              return (
                <button
                  key={card.title}
                  type="button"
                  onClick={() => handleSend(card.prompt)}
                  className="nv-glass rounded-[22px] p-4 text-left hover:bg-white hover:border-zinc-900/20 hover:-translate-y-0.5 transition-all cursor-pointer flex items-start gap-3.5"
                >
                  <div className="w-9 h-9 rounded-full bg-zinc-950 text-white flex items-center justify-center shrink-0">
                    <Icon className="w-4 h-4" strokeWidth={1.75} />
                  </div>
                  <div className="min-w-0">
                    <div className="text-[13px] font-semibold text-zinc-950">{card.title}</div>
                    <p className="text-[11.5px] text-zinc-500 mt-0.5 line-clamp-2">
                      {card.caption}
                    </p>
                  </div>
                </button>
              )
            })}
          </div>
        </div>
      ) : (
        <div className="flex-1 flex flex-col gap-4">
          {/* Compact Context & Audio Strip */}
          <div className="nv-glass rounded-full px-4 py-2 flex items-center justify-between text-[11px] font-mono text-zinc-600">
            <div className="flex items-center gap-2 truncate">
              <span className="w-1.5 h-1.5 rounded-full bg-zinc-950 shrink-0" />
              <span className="truncate">
                Asset:{' '}
                <strong className="text-zinc-950">
                  {equipment ? `${equipment.tag} (${equipment.name})` : 'F-201A'}
                </strong>
              </span>
            </div>
            <div className="flex items-center gap-2 shrink-0">
              <span className="text-zinc-400 nv-tabular">{voiceLatencyMs || 142} ms</span>
              <button
                type="button"
                onClick={toggleAutoSpeakVoice}
                title={autoSpeakVoice ? 'Mute audio output' : 'Unmute audio output'}
                className={`w-7 h-7 rounded-full border flex items-center justify-center transition-colors cursor-pointer ${
                  autoSpeakVoice
                    ? 'bg-zinc-950 text-white border-zinc-950'
                    : 'bg-white text-zinc-400 border-zinc-200 hover:text-zinc-900'
                }`}
              >
                {autoSpeakVoice ? <Volume2 className="w-3.5 h-3.5" /> : <VolumeX className="w-3.5 h-3.5" />}
              </button>
            </div>
          </div>

          {/* Conversation History */}
          <div className="space-y-4 text-xs pb-2">
            {messages.map((msg) => (
              <div
                key={msg.id}
                className={`flex flex-col ${msg.sender === 'user' ? 'items-end' : 'items-start'}`}
              >
                <div className="flex items-center gap-2 text-[10px] text-zinc-400 font-mono mb-1">
                  <span>{msg.sender === 'user' ? 'Operator' : 'NOVA'}</span>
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
                      className="p-0.5 hover:text-zinc-950 transition-colors cursor-pointer"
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
                  className={`px-4 py-3 rounded-[20px] max-w-[85%] leading-relaxed ${
                    msg.sender === 'user'
                      ? 'nv-dark-card text-white rounded-tr-sm'
                      : 'nv-glass text-zinc-800 rounded-tl-sm'
                  }`}
                >
                  <p className="whitespace-pre-wrap text-[13px]">{msg.text}</p>
                </div>

                {msg.recommendation && (
                  <div className="mt-2.5 w-full max-w-lg nv-glass-strong rounded-[20px] p-4 space-y-3">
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
              <div className="flex items-center gap-2 text-xs font-mono text-zinc-700 p-3 nv-glass rounded-2xl w-fit">
                <Mic className="w-3.5 h-3.5 text-zinc-900" />
                <span>“{interimText}...”</span>
              </div>
            )}

            {streaming && (
              <div className="flex items-center gap-2 text-xs font-mono text-zinc-600 p-3 nv-glass rounded-2xl w-fit">
                <span className="w-1.5 h-1.5 rounded-full bg-zinc-950 animate-ping" />
                <span>Correlating telemetry, memory, and models...</span>
              </div>
            )}

            <div ref={messagesEndRef} />
          </div>

          {/* Compact Suggestion Pills above composer */}
          <div className="flex items-center gap-2 overflow-x-auto pb-1">
            {SUGGESTION_CARDS.map((card) => (
              <button
                key={card.title}
                type="button"
                onClick={() => handleSend(card.prompt)}
                className="px-3 py-1.5 rounded-full bg-white/90 hover:bg-zinc-950 hover:text-white border border-zinc-200 text-[11px] text-zinc-700 shrink-0 transition-colors cursor-pointer"
              >
                {card.title}
              </button>
            ))}
          </div>
        </div>
      )}

      {/* ── Prominent Floating Conversational Input Bar ── */}
      <div className="sticky bottom-0 pt-2">
        <div className="nv-glass-strong rounded-full p-2 pl-2.5 flex items-center gap-2.5">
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
            className={`w-11 h-11 rounded-full border flex items-center justify-center transition-all cursor-pointer shrink-0 ${
              voiceState === 'speaking' || voiceState === 'listening'
                ? 'bg-zinc-950 text-white border-zinc-950'
                : 'bg-zinc-100 hover:bg-zinc-200 text-zinc-900 border-zinc-200'
            }`}
          >
            {voiceState === 'speaking' ? (
              <Square className="w-4 h-4 fill-white" />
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
                : 'Ask NOVA about telemetry, equipment risk, or plant procedures...'
            }
            value={inputVal}
            onChange={(e) => setInputVal(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && handleSend()}
            className="flex-1 bg-transparent border-0 text-sm text-zinc-950 placeholder-zinc-400 focus:outline-none px-2"
          />

          <button
            type="button"
            onClick={() => handleSend()}
            disabled={!inputVal.trim() && !interimText}
            aria-label="Send message"
            className="w-11 h-11 rounded-full bg-zinc-950 hover:bg-zinc-800 disabled:opacity-35 text-white flex items-center justify-center cursor-pointer transition-colors shrink-0"
          >
            <Send className="w-4 h-4" />
          </button>
        </div>

        <div className="flex items-center justify-between text-[10px] font-mono text-zinc-400 mt-2 px-4">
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
  )
}

export default TalkToNovaPage
