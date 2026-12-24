import React, { useEffect, useState } from 'react'
import {
  Activity,
  Thermometer,
  Gauge,
  Wind,
  Zap,
  AlertTriangle,
  TrendingUp,
  TrendingDown,
  Minus,
  X,
  Radio,
} from 'lucide-react'
import { useRealtimeStore } from '../../stores/useRealtimeStore'
import { useEquipmentList } from '../../stores/useRealtimeStore'

/**
 * NovaAlertCard — Live equipment/bay state card that auto-surfaces
 * when NOVA fires a camera zoom directive to a bay/asset.
 *
 * Shows real-time telemetry, risk score, and active alarms pulled
 * directly from the backend-synced store.
 */
export const NovaAlertCard: React.FC = () => {
  const pendingCameraZoom = useRealtimeStore((s) => s.pendingCameraZoom)
  const clearCameraZoom = useRealtimeStore((s) => s.clearCameraZoom)
  const pendingEquipmentDrawer = useRealtimeStore((s) => s.pendingEquipmentDrawer)
  const clearEquipmentDrawer = useRealtimeStore((s) => s.clearEquipmentDrawer)
  const allEquipment = useEquipmentList()
  const alerts = useRealtimeStore((s) => s.alerts)
  const [visible, setVisible] = useState(false)
  const [dismissed, setDismissed] = useState(false)

  const assetId = pendingEquipmentDrawer || pendingCameraZoom?.assetId || ''
  const bayId = pendingCameraZoom?.bayId || ''

  // Find the equipment item matching the asset
  const equipment = assetId
    ? allEquipment.find((e) => {
        const tag = (e.tag || e.id || '').toUpperCase()
        const searchId = assetId.toUpperCase()
        return tag === searchId || tag.includes(searchId) || searchId.includes(tag)
      })
    : null

  // Active alerts for this equipment
  const equipmentAlerts = alerts.filter(
    (a) =>
      assetId &&
      (a.equipmentTag?.toUpperCase().includes(assetId.toUpperCase()) ||
        a.equipmentId?.toUpperCase().includes(assetId.toUpperCase()))
  )

  // Bay alerts (when no specific equipment)
  const bayAlerts = bayId && !assetId
    ? alerts.filter((a) => a.bayId === bayId)
    : []

  useEffect(() => {
    if (pendingCameraZoom || pendingEquipmentDrawer) {
      setDismissed(false)
      setVisible(true)

      // Auto-hide after 15 seconds unless there are critical alerts
      const hasCritical = equipmentAlerts.some((a) => a.severity === 'critical')
      if (!hasCritical) {
        const t = setTimeout(() => {
          setVisible(false)
          clearCameraZoom()
          clearEquipmentDrawer()
        }, 15000)
        return () => clearTimeout(t)
      }
    } else {
      setVisible(false)
    }
  }, [pendingCameraZoom, pendingEquipmentDrawer])

  const handleDismiss = () => {
    setVisible(false)
    setDismissed(true)
    clearCameraZoom()
    clearEquipmentDrawer()
  }

  if (!visible || dismissed) return null
  if (!equipment && !bayId) return null

  const telemetry = (equipment?.telemetry || {}) as Record<string, number | undefined>
  const riskScore = equipment?.riskScore ?? 0
  const status = (equipment?.status as string) ?? 'unknown'
  const anomalyDetected = equipment?.anomalyDetected ?? false

  const riskColor =
    riskScore >= 75 ? 'text-red-400' :
    riskScore >= 50 ? 'text-orange-400' :
    riskScore >= 25 ? 'text-amber-400' :
    'text-green-400'

  const riskBg =
    riskScore >= 75 ? 'bg-red-500/10 border-red-500/30' :
    riskScore >= 50 ? 'bg-orange-500/10 border-orange-500/30' :
    riskScore >= 25 ? 'bg-amber-500/10 border-amber-500/30' :
    'bg-green-500/10 border-green-500/30'

  const statusDot =
    status === 'running' ? 'bg-green-400' :
    status === 'alarm'   ? 'bg-red-400 animate-pulse' :
    status === 'warning' ? 'bg-amber-400' :
    'bg-slate-500'

  const displayAlerts = equipment ? equipmentAlerts : bayAlerts

  return (
    <div
      className="fixed z-[9990] top-24 right-6 w-[340px]"
      style={{ animation: 'slideInRight 0.3s cubic-bezier(0.22,1,0.36,1)' }}
    >
      <style>{`
        @keyframes slideInRight {
          from { opacity: 0; transform: translateX(40px) scale(0.97); }
          to   { opacity: 1; transform: translateX(0)    scale(1); }
        }
      `}</style>
      <div className={`bg-[#0f172a] border rounded-2xl shadow-2xl overflow-hidden ${riskBg}`}>
        {/* Header */}
        <div className="flex items-center gap-3 px-4 py-3 border-b border-white/10">
          <div className="flex items-center gap-2 flex-1 min-w-0">
            <div className="relative">
              <Radio className="w-4 h-4 text-orange-400" />
              {anomalyDetected && (
                <span className="absolute -top-0.5 -right-0.5 w-2 h-2 rounded-full bg-red-500 animate-ping" />
              )}
            </div>
            <div className="min-w-0">
              <div className="flex items-center gap-2">
                <span className="text-xs font-mono font-bold text-white truncate">
                  {equipment?.tag || bayId?.toUpperCase() || assetId}
                </span>
                <div className={`w-2 h-2 rounded-full shrink-0 ${statusDot}`} />
              </div>
              <p className="text-[10px] text-slate-400 truncate">
                {equipment?.name || `Bay ${bayId?.replace('bay-', '') || ''} Live State`}
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <div className={`text-sm font-bold font-mono ${riskColor}`}>
              {riskScore}<span className="text-[10px] text-slate-500">/100</span>
            </div>
            <button
              onClick={handleDismiss}
              className="text-slate-600 hover:text-slate-300 transition-colors cursor-pointer ml-1"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Live Telemetry Grid */}
        {(telemetry.temperature !== undefined ||
          telemetry.pressure !== undefined ||
          telemetry.vibration !== undefined ||
          telemetry.flow !== undefined) && (
          <div className="grid grid-cols-2 gap-px bg-white/5 border-b border-white/10">
            {telemetry.temperature !== undefined && (
              <TelemetryCell
                icon={<Thermometer className="w-3 h-3 text-orange-400" />}
                label="Temperature"
                value={telemetry.temperature.toFixed(1)}
                unit="°C"
                warn={telemetry.temperature > 500}
              />
            )}
            {telemetry.pressure !== undefined && (
              <TelemetryCell
                icon={<Gauge className="w-3 h-3 text-blue-400" />}
                label="Pressure"
                value={telemetry.pressure.toFixed(2)}
                unit="bar"
                warn={telemetry.pressure > 20}
              />
            )}
            {telemetry.vibration !== undefined && (
              <TelemetryCell
                icon={<Activity className="w-3 h-3 text-purple-400" />}
                label="Vibration"
                value={telemetry.vibration.toFixed(2)}
                unit="mm/s"
                warn={telemetry.vibration > 5}
              />
            )}
            {telemetry.flow !== undefined && (
              <TelemetryCell
                icon={<Wind className="w-3 h-3 text-teal-400" />}
                label="Flow"
                value={telemetry.flow.toFixed(1)}
                unit="L/min"
                warn={false}
              />
            )}
          </div>
        )}

        {/* Active Alerts */}
        {displayAlerts.length > 0 && (
          <div className="px-4 py-3 space-y-2">
            <div className="text-[10px] font-mono text-slate-500 uppercase tracking-wider">
              Active Alerts ({displayAlerts.length})
            </div>
            {displayAlerts.slice(0, 3).map((alert) => (
              <div
                key={alert.id}
                className={`flex items-start gap-2 px-2.5 py-2 rounded-lg text-xs ${
                  alert.severity === 'critical'
                    ? 'bg-red-500/10 border border-red-500/25'
                    : alert.severity === 'high'
                    ? 'bg-orange-500/10 border border-orange-500/25'
                    : 'bg-amber-500/10 border border-amber-500/25'
                }`}
              >
                <AlertTriangle
                  className={`w-3 h-3 mt-0.5 shrink-0 ${
                    alert.severity === 'critical' ? 'text-red-400' :
                    alert.severity === 'high' ? 'text-orange-400' : 'text-amber-400'
                  }`}
                />
                <div className="min-w-0">
                  <div className="font-medium text-white truncate">{alert.title}</div>
                  <div className="text-slate-400 text-[10px] mt-0.5 truncate">{alert.message}</div>
                </div>
              </div>
            ))}
          </div>
        )}

        {/* Risk Score Bar */}
        <div className="px-4 pb-3">
          <div className="flex items-center justify-between mb-1">
            <span className="text-[10px] font-mono text-slate-500">Risk Index</span>
            <div className="flex items-center gap-1">
              {riskScore > 50 ? (
                <TrendingUp className="w-3 h-3 text-red-400" />
              ) : riskScore > 25 ? (
                <Minus className="w-3 h-3 text-amber-400" />
              ) : (
                <TrendingDown className="w-3 h-3 text-green-400" />
              )}
              <span className={`text-[10px] font-mono ${riskColor}`}>
                {riskScore >= 75 ? 'CRITICAL' : riskScore >= 50 ? 'HIGH' : riskScore >= 25 ? 'MEDIUM' : 'LOW'}
              </span>
            </div>
          </div>
          <div className="w-full h-1.5 bg-white/10 rounded-full overflow-hidden">
            <div
              className={`h-full rounded-full transition-all duration-700 ${
                riskScore >= 75 ? 'bg-red-500' :
                riskScore >= 50 ? 'bg-orange-500' :
                riskScore >= 25 ? 'bg-amber-400' :
                'bg-green-500'
              }`}
              style={{ width: `${Math.min(riskScore, 100)}%` }}
            />
          </div>
        </div>

        {/* Footer NOVA tag */}
        <div className="px-4 py-2 border-t border-white/10 flex items-center gap-1.5">
          <Zap className="w-3 h-3 text-orange-400" />
          <span className="text-[10px] font-mono text-slate-500">
            NOVA Autonomous · Live telemetry · {new Date().toLocaleTimeString()}
          </span>
        </div>
      </div>
    </div>
  )
}

// ─── Sub-component: individual telemetry cell ─────────────────────────────────

interface TelemetryCellProps {
  icon: React.ReactNode
  label: string
  value: string
  unit: string
  warn: boolean
}

const TelemetryCell: React.FC<TelemetryCellProps> = ({ icon, label, value, unit, warn }) => (
  <div className={`flex flex-col gap-1 px-3 py-2.5 bg-[#0f172a] ${warn ? 'ring-1 ring-inset ring-red-500/30' : ''}`}>
    <div className="flex items-center gap-1.5">
      {icon}
      <span className="text-[10px] font-mono text-slate-500 uppercase">{label}</span>
    </div>
    <div className="flex items-baseline gap-1">
      <span className={`text-lg font-bold font-mono ${warn ? 'text-red-400' : 'text-white'}`}>
        {value}
      </span>
      <span className="text-[10px] text-slate-500">{unit}</span>
    </div>
  </div>
)

export default NovaAlertCard
