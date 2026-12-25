import React, { useEffect, useState } from 'react'
import {
  Activity,
  Thermometer,
  Gauge,
  Wind,
  AlertTriangle,
  TrendingUp,
  TrendingDown,
  Minus,
  X,
  Radio,
} from 'lucide-react'
import { useRealtimeStore, useEquipmentList } from '../../stores/useRealtimeStore'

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

  const equipment = assetId
    ? allEquipment.find((e) => {
        const tag = (e.tag || e.id || '').toUpperCase()
        const searchId = assetId.toUpperCase()
        return tag === searchId || tag.includes(searchId) || searchId.includes(tag)
      })
    : null

  const equipmentAlerts = alerts.filter(
    (a) =>
      assetId &&
      (a.equipmentTag?.toUpperCase().includes(assetId.toUpperCase()) ||
        a.equipmentId?.toUpperCase().includes(assetId.toUpperCase()))
  )

  const bayAlerts = bayId && !assetId
    ? alerts.filter((a) => a.bayId === bayId)
    : []

  useEffect(() => {
    if (pendingCameraZoom || pendingEquipmentDrawer) {
      setDismissed(false)
      setVisible(true)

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
  const displayAlerts = equipment ? equipmentAlerts : bayAlerts

  return (
    <div className="nova-overlay fixed z-[9990] top-24 right-6 w-[340px]">
      <div className="nv-dark-card rounded-[24px] overflow-hidden">
        {/* Header */}
        <div className="flex items-center gap-3 px-4 py-3.5 border-b border-white/10">
          <div className="flex items-center gap-2.5 flex-1 min-w-0">
            <div className="w-8 h-8 rounded-full bg-white/10 flex items-center justify-center shrink-0 relative">
              <Radio className="w-3.5 h-3.5 text-white" />
              {anomalyDetected && (
                <span className="absolute top-0 right-0 w-2 h-2 rounded-full bg-white animate-ping" />
              )}
            </div>
            <div className="min-w-0">
              <div className="flex items-center gap-2">
                <span className="text-xs font-mono font-semibold text-white truncate">
                  {equipment?.tag || bayId?.toUpperCase() || assetId}
                </span>
                <span className="text-[10px] font-mono text-zinc-400 uppercase">{status}</span>
              </div>
              <p className="text-[11px] text-zinc-400 truncate">
                {equipment?.name || `Bay ${bayId?.replace('bay-', '') || ''} Live State`}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <div className="text-lg font-serif text-white nv-tabular">
              {riskScore}
              <span className="text-[10px] font-mono text-zinc-400 ml-0.5">/100</span>
            </div>
            <button
              onClick={handleDismiss}
              aria-label="Dismiss alert card"
              className="text-zinc-500 hover:text-white transition-colors cursor-pointer"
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
          <div className="grid grid-cols-2 gap-px bg-white/10 border-b border-white/10">
            {telemetry.temperature !== undefined && (
              <TelemetryCell
                icon={<Thermometer className="w-3 h-3 text-zinc-300" />}
                label="Temperature"
                value={telemetry.temperature.toFixed(1)}
                unit="°C"
                warn={telemetry.temperature > 500}
              />
            )}
            {telemetry.pressure !== undefined && (
              <TelemetryCell
                icon={<Gauge className="w-3 h-3 text-zinc-300" />}
                label="Pressure"
                value={telemetry.pressure.toFixed(2)}
                unit="bar"
                warn={telemetry.pressure > 20}
              />
            )}
            {telemetry.vibration !== undefined && (
              <TelemetryCell
                icon={<Activity className="w-3 h-3 text-zinc-300" />}
                label="Vibration"
                value={telemetry.vibration.toFixed(2)}
                unit="mm/s"
                warn={telemetry.vibration > 5}
              />
            )}
            {telemetry.flow !== undefined && (
              <TelemetryCell
                icon={<Wind className="w-3 h-3 text-zinc-300" />}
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
            <div className="text-[10px] font-mono text-zinc-400 uppercase tracking-[0.08em]">
              Active Alerts ({displayAlerts.length})
            </div>
            {displayAlerts.slice(0, 3).map((alert) => (
              <div
                key={alert.id}
                className="flex items-start gap-2 px-3 py-2 rounded-xl text-xs bg-white/[0.06] border border-white/10"
              >
                <AlertTriangle className="w-3.5 h-3.5 mt-0.5 shrink-0 text-white" />
                <div className="min-w-0">
                  <div className="font-medium text-white truncate">{alert.title}</div>
                  <div className="text-zinc-400 text-[10px] mt-0.5 truncate">{alert.message}</div>
                </div>
              </div>
            ))}
          </div>
        )}

        {/* Risk Score Bar */}
        <div className="px-4 py-3">
          <div className="flex items-center justify-between mb-1.5">
            <span className="text-[10px] font-mono text-zinc-400 uppercase">Risk Index</span>
            <div className="flex items-center gap-1 text-zinc-200">
              {riskScore > 50 ? (
                <TrendingUp className="w-3 h-3" />
              ) : riskScore > 25 ? (
                <Minus className="w-3 h-3" />
              ) : (
                <TrendingDown className="w-3 h-3" />
              )}
              <span className="text-[10px] font-mono">
                {riskScore >= 75 ? 'CRITICAL' : riskScore >= 50 ? 'HIGH' : riskScore >= 25 ? 'MEDIUM' : 'LOW'}
              </span>
            </div>
          </div>
          <div className="w-full h-1.5 bg-white/10 rounded-full overflow-hidden">
            <div
              className="h-full rounded-full bg-white transition-all duration-700"
              style={{ width: `${Math.min(riskScore, 100)}%` }}
            />
          </div>
        </div>

        {/* Footer */}
        <div className="px-4 py-2.5 border-t border-white/10 text-[10px] font-mono text-zinc-400">
          NOVA Autonomous · {new Date().toLocaleTimeString()}
        </div>
      </div>
    </div>
  )
}

interface TelemetryCellProps {
  icon: React.ReactNode
  label: string
  value: string
  unit: string
  warn: boolean
}

const TelemetryCell: React.FC<TelemetryCellProps> = ({ icon, label, value, unit, warn }) => (
  <div className={`flex flex-col gap-1 px-3.5 py-3 bg-[#101012] ${warn ? 'bg-white/[0.08]' : ''}`}>
    <div className="flex items-center gap-1.5">
      {icon}
      <span className="text-[10px] font-mono text-zinc-400 uppercase">{label}</span>
    </div>
    <div className="flex items-baseline gap-1 nv-tabular">
      <span className="text-lg font-serif text-white">{value}</span>
      <span className="text-[10px] font-mono text-zinc-400">{unit}</span>
    </div>
  </div>
)

export default NovaAlertCard
