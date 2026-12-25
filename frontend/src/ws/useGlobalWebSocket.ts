/**
 * frontend/src/ws/useGlobalWebSocket.ts
 *
 * Global WebSocket hook for NOVA AppShell.
 * Connects to the backend WebSocket session, sets system health connection status,
 * and routes real-time telemetry/alarm/risk/episode/runtime events directly into useRealtimeStore.
 */
import { useEffect, useRef } from 'react'
import { CaseWebSocket } from '../services/websocket'
import { useRealtimeStore } from '../stores/useRealtimeStore'

export function useGlobalWebSocket(sessionId = 'global-ops'): void {
  const handleWsMessage = useRealtimeStore((s) => s.handleWsMessage)
  const fetchLivePlantData = useRealtimeStore((s) => s.fetchLivePlantData)
  const socketRef = useRef<CaseWebSocket | null>(null)

  useEffect(() => {
    // Immediate hydration + continuous 3s live sync so UI stays synchronized
    // with the backend simulator stream even across reconnects.
    fetchLivePlantData()
    const syncTimer = window.setInterval(() => {
      fetchLivePlantData()
    }, 3000)

    const socket = new CaseWebSocket(sessionId)
    socketRef.current = socket

    socket.onStatus((status) => {
      useRealtimeStore.setState((state) => ({
        systemHealth: {
          ...state.systemHealth,
          telemetryWs: status,
        },
      }))
    })

    socket.onMessage((msg) => {
      handleWsMessage(msg)
    })

    socket.connect()

    return () => {
      window.clearInterval(syncTimer)
      socket.disconnect()
      socketRef.current = null
    }
  }, [sessionId, handleWsMessage, fetchLivePlantData])
}
