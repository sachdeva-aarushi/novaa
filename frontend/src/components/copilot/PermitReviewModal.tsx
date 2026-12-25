import React, { useEffect, useRef, useState, useCallback } from 'react'
import {
  Shield,
  CheckCircle2,
  XCircle,
  Clock,
  AlertTriangle,
  FileText,
  MapPin,
  User,
} from 'lucide-react'
import { useRealtimeStore } from '../../stores/useRealtimeStore'

export const PermitReviewModal: React.FC = () => {
  const permit = useRealtimeStore((s) => s.pendingPermitReview)
  const dismiss = useRealtimeStore((s) => s.dismissPermitReview)
  const speakCopilotMessage = useRealtimeStore((s) => s.speakCopilotMessage)

  const [countdown, setCountdown] = useState(5)
  const [authorized, setAuthorized] = useState(false)
  const [cancelled, setCancelled] = useState(false)
  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null)

  useEffect(() => {
    if (!permit) return
    setCountdown(permit.auto_authorize_in_sec ?? 5)
    setAuthorized(false)
    setCancelled(false)
  }, [permit])

  useEffect(() => {
    if (!permit || authorized || cancelled) return

    timerRef.current = setInterval(() => {
      setCountdown((prev) => {
        if (prev <= 1) {
          clearInterval(timerRef.current!)
          return 0
        }
        return prev - 1
      })
    }, 1000)

    return () => {
      if (timerRef.current) clearInterval(timerRef.current)
    }
  }, [permit, authorized, cancelled])

  useEffect(() => {
    if (countdown === 0 && !authorized && !cancelled && permit) {
      handleAuthorize()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [countdown])

  const handleAuthorize = useCallback(async () => {
    if (!permit) return
    if (timerRef.current) clearInterval(timerRef.current)
    setAuthorized(true)

    const confirmText = `Permit ${permit.permit_id} authorized. Proceeding with ${permit.permit_type} operation in ${permit.area}. All safety constraints verified by NOVA.`
    speakCopilotMessage(confirmText)

    const { copilotMessages } = useRealtimeStore.getState()
    useRealtimeStore.setState({
      copilotMessages: [
        ...copilotMessages,
        {
          id: `permit-auth-${Date.now()}`,
          sender: 'nova' as const,
          text: confirmText,
          timestamp: new Date().toLocaleTimeString(),
        },
      ],
    })

    setTimeout(() => dismiss(), 2200)
  }, [permit, speakCopilotMessage, dismiss])

  const handleCancel = useCallback(() => {
    if (!permit) return
    if (timerRef.current) clearInterval(timerRef.current)
    setCancelled(true)

    const cancelText = `Permit ${permit.permit_id} review cancelled by operator. Manual authorization required.`
    const { copilotMessages } = useRealtimeStore.getState()
    useRealtimeStore.setState({
      copilotMessages: [
        ...copilotMessages,
        {
          id: `permit-cancel-${Date.now()}`,
          sender: 'nova' as const,
          text: cancelText,
          timestamp: new Date().toLocaleTimeString(),
        },
      ],
    })

    setTimeout(() => dismiss(), 1200)
  }, [permit, dismiss])

  if (!permit) return null

  const maxSec = permit.auto_authorize_in_sec ?? 5
  const progressPct = (countdown / maxSec) * 100

  return (
    <div className="nova-overlay fixed z-[9999] bottom-6 right-6 w-[400px]">
      <div className="nv-dark-card rounded-[26px] overflow-hidden">
        {/* Header */}
        <div className="flex items-center gap-3 px-5 py-4 border-b border-white/10">
          <div className="w-9 h-9 rounded-full bg-white/10 border border-white/15 flex items-center justify-center shrink-0">
            <Shield className="w-4 h-4 text-white" />
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <span className="text-[11px] font-mono text-white tracking-[0.1em] uppercase">
                Permit Review
              </span>
              <span className="text-[9px] font-mono px-2 py-0.5 rounded-full bg-white/10 text-zinc-200 border border-white/15">
                Autonomous
              </span>
            </div>
            <p className="text-[11px] text-zinc-400 mt-0.5">
              Requires operator acknowledgment
            </p>
          </div>
          <button
            onClick={handleCancel}
            aria-label="Cancel permit review"
            className="ml-auto text-zinc-400 hover:text-white transition-colors cursor-pointer"
          >
            <XCircle className="w-4 h-4" />
          </button>
        </div>

        {/* Permit Details */}
        <div className="px-5 py-4 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <FileText className="w-3.5 h-3.5 text-zinc-300 shrink-0" />
              <span className="text-sm font-semibold text-white font-mono">
                {permit.permit_id}
              </span>
            </div>
            <span className="text-[10px] font-mono px-2.5 py-0.5 rounded-full bg-white text-zinc-950 uppercase">
              {permit.permit_type}
            </span>
          </div>

          <div className="grid grid-cols-2 gap-2.5">
            <div className="flex items-center gap-2 bg-white/[0.06] border border-white/10 rounded-2xl px-3 py-2.5">
              <MapPin className="w-3.5 h-3.5 text-zinc-400 shrink-0" />
              <div className="min-w-0">
                <div className="text-[9px] text-zinc-400 font-mono uppercase">Area</div>
                <div className="text-xs text-white font-medium truncate">{permit.area}</div>
              </div>
            </div>
            <div className="flex items-center gap-2 bg-white/[0.06] border border-white/10 rounded-2xl px-3 py-2.5">
              <User className="w-3.5 h-3.5 text-zinc-400 shrink-0" />
              <div className="min-w-0">
                <div className="text-[9px] text-zinc-400 font-mono uppercase">Issued By</div>
                <div className="text-xs text-white font-medium truncate">{permit.issued_by}</div>
              </div>
            </div>
          </div>

          <div className="flex items-start gap-2.5 bg-white/[0.05] border border-white/10 rounded-2xl px-3.5 py-3">
            <AlertTriangle className="w-3.5 h-3.5 text-white mt-0.5 shrink-0" />
            <p className="text-[11px] text-zinc-300 leading-relaxed">
              NOVA checked this permit against current telemetry, active alarms, and SIMOPS
              constraints. Auto-authorization proceeds in{' '}
              <span className="text-white font-semibold nv-tabular">{countdown}s</span> unless cancelled.
            </p>
          </div>

          {authorized && (
            <div className="flex items-center gap-2 bg-white text-zinc-950 rounded-2xl px-4 py-3 text-xs font-semibold">
              <CheckCircle2 className="w-4 h-4" />
              <span>Permit Authorized</span>
            </div>
          )}
          {cancelled && (
            <div className="flex items-center gap-2 bg-white/10 border border-white/20 text-white rounded-2xl px-4 py-3 text-xs font-semibold">
              <XCircle className="w-4 h-4" />
              <span>Review Cancelled</span>
            </div>
          )}
        </div>

        {!authorized && !cancelled && (
          <>
            <div className="px-5 pb-1">
              <div className="flex items-center justify-between mb-1.5 text-[10px] font-mono text-zinc-400 nv-tabular">
                <span className="flex items-center gap-1.5">
                  <Clock className="w-3 h-3" />
                  Auto-authorize in {countdown}s
                </span>
                <span>{Math.round(progressPct)}%</span>
              </div>
              <div className="w-full h-1 bg-white/10 rounded-full overflow-hidden">
                <div
                  className="h-full bg-white rounded-full transition-all ease-linear"
                  style={{ width: `${progressPct}%`, transitionDuration: '1000ms' }}
                />
              </div>
            </div>

            <div className="flex gap-2.5 px-5 py-4">
              <button
                onClick={handleCancel}
                className="flex-1 flex items-center justify-center gap-1.5 px-4 py-2.5 rounded-full text-xs font-medium border border-white/20 text-zinc-200 hover:bg-white/10 transition-colors cursor-pointer"
              >
                <XCircle className="w-3.5 h-3.5" />
                Cancel
              </button>
              <button
                onClick={handleAuthorize}
                className="flex-1 flex items-center justify-center gap-1.5 px-4 py-2.5 rounded-full text-xs font-semibold bg-white text-zinc-950 hover:bg-zinc-200 transition-colors cursor-pointer"
              >
                <CheckCircle2 className="w-3.5 h-3.5" />
                Authorize Now
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  )
}

export default PermitReviewModal
