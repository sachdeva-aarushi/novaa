/**
 * frontend/src/services/voiceService.ts — Industrial Voice Service for NOVA.
 *
 * Provides:
 * 1. Low-latency Streaming TTS via Rime API (/api/voice/stream) with browser SpeechSynthesis fallback.
 * 2. Real-time Speech-to-Text via Web Speech API (SpeechRecognition / webkitSpeechRecognition)
 *    and MediaRecorder upload fallback (/api/voice/transcribe).
 * 3. Immediate Barge-In (Audio cancellation + backend abort).
 * 4. Latency monitoring for industrial control room KPIs.
 */

import { apiUrl } from './config'

// Strip markdown, asterisks, brackets, and code blocks for crisp speech delivery
export function cleanSpokenText(text: string): string {
  if (!text) return ''
  return text
    .replace(/```[\s\S]*?```/g, '') // remove code blocks
    .replace(/`([^`]+)`/g, '$1') // inline code
    .replace(/\*\*(.*?)\*\*/g, '$1') // bold
    .replace(/\*(.*?)\*/g, '$1') // italic
    .replace(/#+\s*/g, '') // headers
    .replace(/\[(.*?)\]\(.*?\)/g, '$1') // links
    .replace(/[*_~`[\]{}>]/g, '') // remaining markdown chars
    .replace(/[\n\r]+/g, '. ') // newlines to sentence pauses
    .replace(/\s+/g, ' ') // collapse whitespaces
    .trim()
}

export type VoiceState = 'idle' | 'listening' | 'processing' | 'speaking'

class VoiceService {
  private currentAudio: HTMLAudioElement | null = null
  private activeRecognition: any = null
  private mediaRecorder: MediaRecorder | null = null
  private recordedChunks: Blob[] = []
  private isSpeakingActive = false
  private isListeningActive = false
  private lastLatencyMs: number | null = null

  /**
   * Play speech using the low-latency Rime TTS streaming endpoint.
   * Automatically falls back to Web Speech API if offline or blocked.
   */
  public async playSpeech(
    rawText: string,
    callbacks?: {
      onStart?: () => void
      onEnd?: () => void
      onError?: (err: unknown) => void
      onLatency?: (latencyMs: number) => void
    }
  ): Promise<void> {
    const text = cleanSpokenText(rawText)
    if (!text) return

    // Stop any existing utterance (barge-in previous audio)
    this.cancelSpeech()

    const startTime = performance.now()
    this.isSpeakingActive = true

    try {
      const streamUrl = apiUrl(`/api/voice/stream?text=${encodeURIComponent(text)}&t=${Date.now()}`)
      const audio = new Audio(streamUrl)
      this.currentAudio = audio

      audio.onplay = () => {
        const ttfb = Math.round(performance.now() - startTime)
        this.lastLatencyMs = ttfb
        callbacks?.onLatency?.(ttfb)
        callbacks?.onStart?.()
      }

      audio.onended = () => {
        this.isSpeakingActive = false
        this.currentAudio = null
        callbacks?.onEnd?.()
      }

      audio.onerror = (e) => {
        console.warn('Gnani streaming TTS audio playback error, falling back to browser synthesis:', e)
        this.fallbackSpeechSynthesis(text, callbacks)
      }

      await audio.play()
    } catch (err) {
      console.warn('Failed to start Gnani TTS stream, using browser fallback:', err)
      this.fallbackSpeechSynthesis(text, callbacks)
    }
  }

  /**
   * Fallback using browser Web Speech Synthesis.
   */
  private fallbackSpeechSynthesis(
    text: string,
    callbacks?: {
      onStart?: () => void
      onEnd?: () => void
      onError?: (err: unknown) => void
    }
  ): void {
    if (typeof window === 'undefined' || !window.speechSynthesis) {
      this.isSpeakingActive = false
      callbacks?.onEnd?.()
      return
    }

    try {
      window.speechSynthesis.cancel()
      const utterance = new SpeechSynthesisUtterance(text)
      utterance.rate = 1.05
      utterance.pitch = 1.0
      utterance.lang = 'en-US'

      // Pick an English natural voice if available
      const voices = window.speechSynthesis.getVoices()
      const naturalVoice = voices.find(
        (v) => v.lang.startsWith('en') && (v.name.includes('Natural') || v.name.includes('Neural') || v.name.includes('Google') || v.name.includes('Samantha'))
      ) || voices.find((v) => v.lang.startsWith('en'))
      if (naturalVoice) utterance.voice = naturalVoice

      utterance.onstart = () => {
        this.isSpeakingActive = true
        callbacks?.onStart?.()
      }

      utterance.onend = () => {
        this.isSpeakingActive = false
        callbacks?.onEnd?.()
      }

      utterance.onerror = (e) => {
        this.isSpeakingActive = false
        callbacks?.onError?.(e)
        callbacks?.onEnd?.()
      }

      window.speechSynthesis.speak(utterance)
    } catch (err) {
      this.isSpeakingActive = false
      callbacks?.onError?.(err)
      callbacks?.onEnd?.()
    }
  }

  /**
   * Instant Barge-In:
   * Aborts client audio playback immediately and notifies the backend to cancel stream generation.
   */
  public cancelSpeech(): void {
    this.isSpeakingActive = false

    if (this.currentAudio) {
      try {
        this.currentAudio.pause()
        this.currentAudio.currentTime = 0
        this.currentAudio.src = ''
      } catch {
        // ignore
      }
      this.currentAudio = null
    }

    if (typeof window !== 'undefined' && window.speechSynthesis) {
      try {
        window.speechSynthesis.cancel()
      } catch {
        // ignore
      }
    }

    // Notify backend
    fetch('/api/voice/cancel', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ case_id: 'live-copilot' }),
    }).catch(() => {})
  }

  /**
   * Start listening for voice input.
   * Supports Web Speech Recognition with fallback to MediaRecorder.
   */
  public startListening(callbacks: {
    onStart?: () => void
    onResult: (transcript: string, isFinal: boolean) => void
    onError?: (err: unknown) => void
    onEnd?: () => void
  }): boolean {
    this.cancelSpeech() // Barge-in if currently speaking

    const SpeechRecognition =
      (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition

    if (SpeechRecognition) {
      try {
        const recognition = new SpeechRecognition()
        recognition.continuous = false
        recognition.interimResults = true
        recognition.lang = 'en-US'

        recognition.onstart = () => {
          this.isListeningActive = true
          callbacks.onStart?.()
        }

        recognition.onresult = (event: any) => {
          let interimTranscript = ''
          let finalTranscript = ''

          for (let i = event.resultIndex; i < event.results.length; ++i) {
            const result = event.results[i]
            if (result.isFinal) {
              finalTranscript += result[0].transcript
            } else {
              interimTranscript += result[0].transcript
            }
          }

          if (finalTranscript.trim()) {
            callbacks.onResult(finalTranscript.trim(), true)
          } else if (interimTranscript.trim()) {
            callbacks.onResult(interimTranscript.trim(), false)
          }
        }

        recognition.onerror = (err: any) => {
          console.warn('SpeechRecognition error:', err)
          this.isListeningActive = false
          callbacks.onError?.(err)
          callbacks.onEnd?.()
        }

        recognition.onend = () => {
          this.isListeningActive = false
          this.activeRecognition = null
          callbacks.onEnd?.()
        }

        this.activeRecognition = recognition
        recognition.start()
        return true
      } catch (err) {
        console.warn('Failed to start SpeechRecognition, trying microphone recorder:', err)
      }
    }

    // Fallback to MediaRecorder & backend /api/voice/transcribe
    this.startMediaRecorder(callbacks)
    return true
  }

  /**
   * Microphone recording fallback for browsers lacking SpeechRecognition.
   */
  private async startMediaRecorder(callbacks: {
    onStart?: () => void
    onResult: (transcript: string, isFinal: boolean) => void
    onError?: (err: unknown) => void
    onEnd?: () => void
  }): Promise<void> {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      callbacks.onError?.(new Error('Microphone access is not supported on this browser.'))
      callbacks.onEnd?.()
      return
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      this.recordedChunks = []
      const recorder = new MediaRecorder(stream)

      recorder.ondataavailable = (e) => {
        if (e.data && e.data.size > 0) {
          this.recordedChunks.push(e.data)
        }
      }

      recorder.onstart = () => {
        this.isListeningActive = true
        callbacks.onStart?.()
      }

      recorder.onstop = async () => {
        this.isListeningActive = false
        stream.getTracks().forEach((track) => track.stop())

        if (this.recordedChunks.length === 0) {
          callbacks.onEnd?.()
          return
        }

        const audioBlob = new Blob(this.recordedChunks, { type: 'audio/webm' })
        const formData = new FormData()
        formData.append('audio', audioBlob, 'mic_recording.webm')

        try {
          const res = await fetch('/api/voice/transcribe', {
            method: 'POST',
            body: formData,
          })
          if (res.ok) {
            const data = await res.json()
            if (data.transcript && data.transcript.trim()) {
              callbacks.onResult(data.transcript.trim(), true)
            }
          }
        } catch (err) {
          callbacks.onError?.(err)
        } finally {
          callbacks.onEnd?.()
        }
      }

      this.mediaRecorder = recorder
      recorder.start()
    } catch (err) {
      this.isListeningActive = false
      callbacks.onError?.(err)
      callbacks.onEnd?.()
    }
  }

  public stopListening(): void {
    if (this.activeRecognition) {
      try {
        this.activeRecognition.stop()
      } catch {
        // ignore
      }
      this.activeRecognition = null
    }

    if (this.mediaRecorder && this.mediaRecorder.state !== 'inactive') {
      try {
        this.mediaRecorder.stop()
      } catch {
        // ignore
      }
      this.mediaRecorder = null
    }

    this.isListeningActive = false
  }

  public getLatency(): number | null {
    return this.lastLatencyMs
  }

  public isSpeaking(): boolean {
    return this.isSpeakingActive
  }

  public isListening(): boolean {
    return this.isListeningActive
  }
}

export const voiceService = new VoiceService()

/**
 * AmbientVoiceSupervisor — Manages continuous hands-free voice interaction across the entire app.
 * - Auto-restarts speech recognition on pauses so it never dies
 * - Queues spoken alerts so they play smoothly without overlapping
 * - Listens for spoken operator directives anywhere in the app
 * - Barge-in: immediately silences ongoing speech when operator starts talking
 */
export class AmbientVoiceSupervisor {
  private isEnabled = false
  private isContinuousListening = false
  private recognitionInstance: any = null
  private speechQueue: string[] = []
  private isQueuePlaying = false
  private onStatusChange?: (status: { isListening: boolean; isSpeaking: boolean; transcript: string }) => void

  public init(callback?: (status: { isListening: boolean; isSpeaking: boolean; transcript: string }) => void): void {
    this.onStatusChange = callback
  }

  public async startAmbientMode(): Promise<boolean> {
    this.isEnabled = true
    return this.startContinuousListening()
  }

  public stopAmbientMode(): void {
    this.isEnabled = false
    this.stopContinuousListening()
    voiceService.cancelSpeech()
    this.speechQueue = []
    this.isQueuePlaying = false
    this.emitStatus('', false, false)
  }

  public enqueueSpeech(text: string, priority: 'high' | 'normal' = 'normal'): void {
    if (!this.isEnabled) return
    const clean = cleanSpokenText(text)
    if (!clean) return

    if (priority === 'high') {
      if (voiceService.isSpeaking()) {
        voiceService.cancelSpeech()
      }
      this.speechQueue.unshift(clean)
    } else {
      this.speechQueue.push(clean)
    }
    this.processQueue()
  }

  private async processQueue(): Promise<void> {
    if (this.isQueuePlaying || this.speechQueue.length === 0) return
    this.isQueuePlaying = true
    const nextText = this.speechQueue.shift()
    if (!nextText) {
      this.isQueuePlaying = false
      return
    }

    this.emitStatus('', false, true)
    await voiceService.playSpeech(nextText, {
      onEnd: () => {
        this.isQueuePlaying = false
        this.emitStatus('', this.isContinuousListening, false)
        this.processQueue()
      },
      onError: () => {
        this.isQueuePlaying = false
        this.emitStatus('', this.isContinuousListening, false)
        this.processQueue()
      },
    })
  }

  private startContinuousListening(): boolean {
    const SpeechRecognition = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition
    if (!SpeechRecognition) {
      console.warn('Continuous Web Speech API not supported on this browser.')
      return false
    }

    try {
      const rec = new SpeechRecognition()
      rec.continuous = true
      rec.interimResults = true
      rec.lang = 'en-US'

      rec.onstart = () => {
        this.isContinuousListening = true
        this.emitStatus('', true, voiceService.isSpeaking())
      }

      rec.onresult = async (event: any) => {
        let interim = ''
        let finalTranscript = ''

        for (let i = event.resultIndex; i < event.results.length; ++i) {
          if (event.results[i].isFinal) {
            finalTranscript += event.results[i][0].transcript
          } else {
            interim += event.results[i][0].transcript
          }
        }

        if (interim) {
          // Barge-in: Operator started talking! Immediately cancel AI audio
          if (voiceService.isSpeaking()) {
            voiceService.cancelSpeech()
            this.speechQueue = []
            this.isQueuePlaying = false
          }
          this.emitStatus(interim, true, false)
        }

        if (finalTranscript.trim()) {
          const cmd = finalTranscript.trim()
          this.emitStatus(`Executing: "${cmd}"`, true, false)

          // Dispatch ambient command to backend
          try {
            const resp = await fetch('/api/autonomous/command', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ command: cmd, source: 'ambient_mic', speak_response: true }),
            })
            if (resp.ok) {
              const data = await resp.json()
              if (data.response) {
                this.enqueueSpeech(data.response, 'high')
              }
            }
          } catch (err) {
            console.warn('Ambient command execution error:', err)
          }
        }
      }

      rec.onerror = (err: any) => {
        console.debug('Ambient speech recognition event:', err.error)
      }

      rec.onend = () => {
        this.isContinuousListening = false
        // Auto-restart if ambient mode is enabled
        if (this.isEnabled) {
          setTimeout(() => {
            if (this.isEnabled) {
              try {
                rec.start()
              } catch {
                // Ignore if already active
              }
            }
          }, 300)
        }
      }

      this.recognitionInstance = rec
      rec.start()
      return true
    } catch (e) {
      console.warn('Could not initialize ambient recognition:', e)
      return false
    }
  }

  private stopContinuousListening(): void {
    if (this.recognitionInstance) {
      try {
        this.recognitionInstance.stop()
      } catch {
        // ignore
      }
      this.recognitionInstance = null
    }
    this.isContinuousListening = false
  }

  private emitStatus(transcript: string, isListening: boolean, isSpeaking: boolean): void {
    this.onStatusChange?.({
      transcript,
      isListening,
      isSpeaking,
    })
  }

  public getStatus() {
    return {
      isEnabled: this.isEnabled,
      isListening: this.isContinuousListening,
      isSpeaking: voiceService.isSpeaking(),
    }
  }
}

export const ambientVoice = new AmbientVoiceSupervisor()

