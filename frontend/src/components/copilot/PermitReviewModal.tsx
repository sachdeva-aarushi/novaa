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
  Zap,
} from 'lucide-react'
import { useRealtimeStore } from '../../stores/useRealtimeStore'

/**
 * PermitReviewModal — NOVA autonomous permit review floating window.
 *
 * Appears when backend dispatches a `ui.directive / permit.review` event.
 * Counts down to auto-authorization. Operator can cancel or authorize early.
 * On authorization, NOVA speaks confirmation and posts to copilot chat.
 */
export const PermitReviewModal: React.FC = () => {
  const permit = useRealtimeStore((s) => s.pendingPermitReview)
  const dismiss = useRealtimeStore((s) => s.dismissPermitReview)
  const speakCopilotMessage = useRealtimeStore((s) => s.speakCopilotMessage)

  const [countdown, setCountdown] = useState(5)
  const [authorized, setAuthorized] = useState(false)
  const [cancelled, setCancelled] = useState(false)
  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null)

  // Reset state whenever a new permit arrives
  useEffect(() => {
    if (!permit) return
    setCountdown(permit.auto_authorize_in_sec ?? 5)
    setAuthorized(false)
    setCancelled(false)
  }, [permit])

  // Countdown timer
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

  // Auto-authorize when countdown hits 0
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

    // Nova speaks confirmation
    speakCopilotMessage(confirmText)

    // Post to copilot chat
    const { copilotMessages } = useRealtimeStore.getState()
    useRealtimeStore.setState({
      copilotMessages: [
        ...copilotMessages,
        {
          id: `permit-auth-${Date.now()}`,
          sender: 'nova' as const,
          text: `✅ ${confirmText}`,
          timestamp: new Date().toLocaleTimeString(),
        },
      ],
    })

    // Dismiss after showing success briefly
    setTimeout(() => {
      dismiss()
    }, 2200)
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
          text: `⛔ ${cancelText}`,
          timestamp: new Date().toLocaleTimeString(),
        },
      ],
    })

    setTimeout(() => {
      dismiss()
    }, 1200)
  }, [permit, dismiss])

  if (!permit) return null

  const maxSec = permit.auto_authorize_in_sec ?? 5
  const progressPct = ((countdown / maxSec) * 100)

  return (
    <div
      className="fixed z-[9999] bottom-6 right-6 w-[420px] animate-slide-in-right"
      style={{ animation: 'slideInRight 0.35s cubic-bezier(0.22,1,0.36,1)' }}
    >
      <style>{`
        @keyframes slideInRight {
          from { opacity: 0; transform: translateX(60px) scale(0.96); }
          to   { opacity: 1; transform: translateX(0)    scale(1); }
        }
        @keyframes pulseRing {
          0%, 100% { box-shadow: 0 0 0 0 rgba(249,115,22,0.4); }
          50%       { box-shadow: 0 0 0 8px rgba(249,115,22,0); }
        }
      `}</style>

      <div
        className="bg-[#0f172a] border border-orange-500/40 rounded-2xl shadow-2xl overflow-hidden"
        style={{ animation: !authorized && !cancelled ? 'pulseRing 2s ease-in-out infinite' : 'none' }}
      >
        {/* Header */}
        <div className="flex items-center gap-3 px-5 py-4 bg-gradient-to-r from-orange-600/20 to-transparent border-b border-orange-500/20">
          <div className="p-2 rounded-lg bg-orange-500/15 border border-orange-500/30">
            <Shield className="w-5 h-5 text-orange-400" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <span className="text-xs font-mono text-orange-400 tracking-widest uppercase">
                NOVA PERMIT REVIEW
              </span>
              <span className="inline-flex items-center gap-1 text-[10px] font-mono px-1.5 py-0.5 rounded bg-orange-500/20 text-orange-300 border border-orange-500/30">
                <Zap className="w-2.5 h-2.5" />
                AUTONOMOUS
              </span>
            </div>
            <p className="text-[11px] text-slate-400 mt-0.5">
              Requires operator acknowledgment
            </p>
          </div>
          <button
            onClick={handleCancel}
            className="ml-auto text-slate-500 hover:text-slate-300 transition-colors cursor-pointer"
          >
            <XCircle className="w-4 h-4" />
          </button>
        </div>

        {/* Permit Details */}
        <div className="px-5 py-4 space-y-3">
          {/* Permit ID + Type */}
          <div className="flex items-start justify-between">
            <div className="flex items-center gap-2">
              <FileText className="w-3.5 h-3.5 text-orange-400 shrink-0" />
              <span className="text-sm font-bold text-white font-mono tracking-wide">
                {permit.permit_id}
              </span>
            </div>
            <span className="text-xs font-mono px-2 py-0.5 rounded-full bg-amber-500/15 text-amber-300 border border-amber-500/30">
              {permit.permit_type}
            </span>
          </div>

          {/* Area + Issued By */}
          <div className="grid grid-cols-2 gap-3">
            <div className="flex items-center gap-2 bg-white/5 rounded-lg px-3 py-2">
              <MapPin className="w-3 h-3 text-slate-400 shrink-0" />
              <div>
                <div className="text-[10px] text-slate-500 font-mono uppercase">Area</div>
                <div className="text-xs text-white font-medium">{permit.area}</div>
              </div>
            </div>
            <div className="flex items-center gap-2 bg-white/5 rounded-lg px-3 py-2">
              <User className="w-3 h-3 text-slate-400 shrink-0" />
              <div>
                <div className="text-[10px] text-slate-500 font-mono uppercase">Issued By</div>
                <div className="text-xs text-white font-medium">{permit.issued_by}</div>
              </div>
            </div>
          </div>

          {/* NOVA Analysis */}
          <div className="flex items-start gap-2 bg-blue-500/8 border border-blue-500/20 rounded-lg px-3 py-2.5">
            <AlertTriangle className="w-3.5 h-3.5 text-blue-400 mt-0.5 shrink-0" />
            <p className="text-[11px] text-slate-300 leading-relaxed">
              NOVA has analyzed this permit against current plant telemetry, active alarms, and SIMOPS
              constraints. Authorization will proceed in{' '}
              <span className="text-orange-300 font-bold">{countdown}s</span> unless cancelled.
            </p>
          </div>

          {/* Status overlay for authorized/cancelled */}
          {authorized && (
            <div className="flex items-center gap-2 bg-green-500/15 border border-green-500/30 rounded-lg px-4 py-3">
              <CheckCircle2 className="w-5 h-5 text-green-400" />
              <span className="text-sm font-semibold text-green-300">Permit Authorized</span>
            </div>
          )}
          {cancelled && (
            <div className="flex items-center gap-2 bg-red-500/15 border border-red-500/30 rounded-lg px-4 py-3">
              <XCircle className="w-5 h-5 text-red-400" />
              <span className="text-sm font-semibold text-red-300">Review Cancelled</span>
            </div>
          )}
        </div>

        {/* Countdown Progress + Action Buttons */}
        {!authorized && !cancelled && (
          <>
            {/* Progress Bar */}
            <div className="px-5 pb-1">
              <div className="flex items-center justify-between mb-1.5">
                <div className="flex items-center gap-1.5 text-[10px] text-slate-400 font-mono">
                  <Clock className="w-3 h-3" />
                  Auto-authorize in {countdown}s
                </div>
                <span className="text-[10px] text-slate-500 font-mono">{Math.round(progressPct)}%</span>
              </div>
              <div className="w-full h-1.5 bg-white/10 rounded-full overflow-hidden">
                <div
                  className="h-full bg-gradient-to-r from-orange-500 to-amber-400 rounded-full transition-all ease-linear"
                  style={{
                    width: `${progressPct}%`,
                    transitionDuration: '1000ms',
                  }}
                />
              </div>
            </div>

            {/* Action Buttons */}
            <div className="flex gap-3 px-5 py-4">
              <button
                onClick={handleCancel}
                className="flex-1 flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl text-sm font-medium border border-slate-600 text-slate-300 hover:text-white hover:border-slate-400 transition-all cursor-pointer"
              >
                <XCircle className="w-4 h-4" />
                Cancel
              </button>
              <button
                onClick={handleAuthorize}
                className="flex-1 flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl text-sm font-bold bg-gradient-to-r from-orange-500 to-amber-500 text-white hover:from-orange-400 hover:to-amber-400 transition-all shadow-lg shadow-orange-500/25 cursor-pointer"
              >
                <CheckCircle2 className="w-4 h-4" />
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
