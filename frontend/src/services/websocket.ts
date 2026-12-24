/**
 * frontend/src/services/websocket.ts
 *
 * CaseWebSocket — native WebSocket wrapper with typed message envelopes,
 * exponential-backoff auto-reconnect (max 5 retries), secure WSS/HTTPS auto-detection,
 * and status callbacks.
 *
 * No `any`. All message parsing is done through WsEnvelope discriminated union.
 */
import type { WsEnvelope, WsStatus } from '../types/api'

type MessageHandler = (msg: WsEnvelope) => void
type StatusHandler = (status: WsStatus) => void

const MAX_RETRIES = 5
const BASE_DELAY_MS = 1_000

export function getWebSocketUrl(sessionId: string): string {
  // 1. Explicit VITE_WS_URL (e.g. wss://nova-backend.onrender.com or ws://localhost:8000)
  const envWsUrl = import.meta.env.VITE_WS_URL as string | undefined
  if (envWsUrl) {
    const cleanUrl = envWsUrl.replace(/\/+$/, '')
    return `${cleanUrl}/ws/session/${sessionId}`
  }

  const isHttps = typeof window !== 'undefined' && window.location.protocol === 'https:'
  const proto = isHttps ? 'wss:' : 'ws:'

  // 2. Explicit VITE_WS_HOST (e.g. nova-backend.onrender.com)
  const envWsHost = import.meta.env.VITE_WS_HOST as string | undefined
  if (envWsHost) {
    const cleanHost = envWsHost
      .replace(/^https?:\/\//, '')
      .replace(/^wss?:\/\//, '')
      .replace(/\/+$/, '')
    return `${proto}//${cleanHost}/ws/session/${sessionId}`
  }

  // 3. Fallback from VITE_API_URL (e.g. https://nova-backend.onrender.com)
  const envApiUrl = import.meta.env.VITE_API_URL as string | undefined
  if (envApiUrl) {
    const wsBase = envApiUrl
      .replace(/^https:\/\//, 'wss://')
      .replace(/^http:\/\//, 'ws://')
      .replace(/\/+$/, '')
    return `${wsBase}/ws/session/${sessionId}`
  }

  // 4. Default: localhost in dev, or current host with matching protocol
  if (typeof window !== 'undefined') {
    const isLocal = window.location.hostname === 'localhost' || window.location.hostname === '127.0.0.1'
    const host = isLocal ? `${window.location.hostname}:8000` : window.location.host
    return `${proto}//${host}/ws/session/${sessionId}`
  }

  return `ws://localhost:8000/ws/session/${sessionId}`
}

function isWsEnvelope(raw: unknown): raw is WsEnvelope {
  return (
    typeof raw === 'object' &&
    raw !== null &&
    'type' in raw &&
    typeof (raw as Record<string, unknown>).type === 'string'
  )
}

export class CaseWebSocket {
  private readonly sessionId: string
  private ws: WebSocket | null = null
  private messageHandlers: MessageHandler[] = []
  private statusHandlers: StatusHandler[] = []
  private retryCount = 0
  private retryTimer: ReturnType<typeof setTimeout> | null = null
  private intentionalClose = false

  constructor(sessionId: string) {
    this.sessionId = sessionId
  }

  // ── Public API ──────────────────────────────────────────────────────── //

  connect(): void {
    this.intentionalClose = false
    this._open()
  }

  disconnect(): void {
    this.intentionalClose = true
    this._clearRetryTimer()
    try {
      this.ws?.close()
    } catch {
      // Ignore close errors
    }
    this.ws = null
  }

  onMessage(handler: MessageHandler): void {
    this.messageHandlers.push(handler)
  }

  onStatus(handler: StatusHandler): void {
    this.statusHandlers.push(handler)
  }

  // ── Internal ────────────────────────────────────────────────────────── //

  private _open(): void {
    try {
      const url = getWebSocketUrl(this.sessionId)
      const ws = new WebSocket(url)
      this.ws = ws

      ws.onopen = () => {
        this.retryCount = 0
        this._emitStatus('connected')
      }

      ws.onmessage = (event: MessageEvent<string>) => {
        let parsed: unknown
        try {
          parsed = JSON.parse(event.data) as unknown
        } catch {
          console.warn('[CaseWebSocket] non-JSON message received')
          return
        }
        if (isWsEnvelope(parsed)) {
          this.messageHandlers.forEach((h) => h(parsed as WsEnvelope))
        }
      }

      ws.onerror = (err) => {
        console.warn('[CaseWebSocket] WebSocket error event:', err)
        // onerror always precedes onclose — let onclose handle reconnect
      }

      ws.onclose = () => {
        if (this.intentionalClose) return
        this._scheduleReconnect()
      }
    } catch (err) {
      console.error('[CaseWebSocket] Failed to construct WebSocket:', err)
      this._emitStatus('disconnected')
      this._scheduleReconnect()
    }
  }

  private _scheduleReconnect(): void {
    if (this.retryCount >= MAX_RETRIES) {
      this._emitStatus('disconnected')
      return
    }
    this._emitStatus('reconnecting')
    const delay = BASE_DELAY_MS * 2 ** this.retryCount
    this.retryCount += 1
    this.retryTimer = setTimeout(() => {
      this._open()
    }, delay)
  }

  private _clearRetryTimer(): void {
    if (this.retryTimer !== null) {
      clearTimeout(this.retryTimer)
      this.retryTimer = null
    }
  }

  private _emitStatus(status: WsStatus): void {
    this.statusHandlers.forEach((h) => h(status))
  }
}
