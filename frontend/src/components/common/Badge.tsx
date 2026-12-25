import React from 'react'
import { RiskTier } from '../plant-twin/types'
import { STATUS_COLORS } from '../plant-twin/utils/riskUtils'
import { AlertSeverity, AlertStatus } from '../../stores/useRealtimeStore'

const MONO_RISK_STYLES: Record<RiskTier, { badge: string; dot: string }> = {
  CRITICAL: { badge: 'bg-zinc-950 text-white border-zinc-950 font-semibold', dot: 'bg-white' },
  HIGH: { badge: 'bg-zinc-800 text-white border-zinc-800 font-semibold', dot: 'bg-zinc-200' },
  MEDIUM: { badge: 'bg-zinc-200 text-zinc-900 border-zinc-300 font-medium', dot: 'bg-zinc-700' },
  LOW: { badge: 'bg-zinc-50 text-zinc-700 border-zinc-200 font-medium', dot: 'bg-zinc-400' },
}

export const RiskBadge: React.FC<{ tier: RiskTier; score?: number; className?: string }> = ({
  tier,
  score,
  className = '',
}) => {
  const meta = MONO_RISK_STYLES[tier] || MONO_RISK_STYLES.LOW
  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-mono border nv-tabular ${meta.badge} ${className}`}
    >
      <span className={`w-1.5 h-1.5 rounded-full ${meta.dot}`} />
      <span>{tier}</span>
      {score !== undefined && <span className="opacity-75">({score})</span>}
    </span>
  )
}

export const StatusBadge: React.FC<{
  status: 'running' | 'idle' | 'alarm' | 'offline'
  className?: string
}> = ({ status, className = '' }) => {
  const label = (STATUS_COLORS[status] || STATUS_COLORS.offline).label
  const styleMap: Record<typeof status, string> = {
    running: 'bg-zinc-100 text-zinc-900 border-zinc-300',
    idle: 'bg-white text-zinc-600 border-zinc-200',
    alarm: 'bg-zinc-950 text-white border-zinc-950',
    offline: 'bg-zinc-50 text-zinc-400 border-zinc-200',
  }
  const dotMap: Record<typeof status, string> = {
    running: 'bg-zinc-900',
    idle: 'bg-zinc-400',
    alarm: 'bg-white',
    offline: 'bg-zinc-300',
  }
  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-medium border ${styleMap[status]} ${className}`}
    >
      <span className={`w-1.5 h-1.5 rounded-full ${dotMap[status]}`} />
      <span>{label}</span>
    </span>
  )
}

export const AlertSeverityBadge: React.FC<{ severity: AlertSeverity; className?: string }> = ({
  severity,
  className = '',
}) => {
  const styles: Record<AlertSeverity, string> = {
    critical: 'bg-zinc-950 text-white border-zinc-950 font-semibold',
    high: 'bg-zinc-800 text-white border-zinc-800 font-medium',
    medium: 'bg-zinc-200 text-zinc-900 border-zinc-300 font-medium',
    low: 'bg-white text-zinc-600 border-zinc-200 font-normal',
  }
  return (
    <span
      className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-[10px] font-mono uppercase tracking-[0.08em] border ${
        styles[severity] || styles.low
      } ${className}`}
    >
      {severity}
    </span>
  )
}

export const AlertStatusBadge: React.FC<{ status: AlertStatus; className?: string }> = ({
  status,
  className = '',
}) => {
  const styles: Record<AlertStatus, string> = {
    NEW: 'bg-zinc-950 text-white border-zinc-950',
    ACKNOWLEDGED: 'bg-zinc-200 text-zinc-900 border-zinc-300',
    INVESTIGATING: 'bg-zinc-100 text-zinc-800 border-zinc-300',
    MITIGATED: 'bg-white text-zinc-700 border-zinc-300',
    RESOLVED: 'bg-zinc-50 text-zinc-500 border-zinc-200',
    DISMISSED: 'bg-white text-zinc-400 border-zinc-200',
  }
  return (
    <span
      className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-[10px] font-mono font-medium uppercase tracking-[0.08em] border ${
        styles[status] || styles.NEW
      } ${className}`}
    >
      {status}
    </span>
  )
}
