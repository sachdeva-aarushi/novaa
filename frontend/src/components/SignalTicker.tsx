import { useMemo } from 'react'
import { useRealtimeStore } from '../stores/useRealtimeStore'

const RISK_COLORS: Record<string, string> = {
  low: 'var(--risk-low, #10b981)',
  medium: 'var(--risk-medium, #f59e0b)',
  high: 'var(--risk-high, #ef4444)',
  critical: 'var(--risk-high, #dc2626)',
}

const TYPE_COLORS: Record<string, string> = {
  GAS: '#06b6d4',
  PERMIT: '#f59e0b',
  MAINT: '#8b5cf6',
  SHIFT: '#ec4899',
  NOVA: 'var(--accent, #ea580c)',
  ALERT: '#dc2626',
  SCADA: '#6366f1',
  FEED: '#10b981',
  POWER: '#f59e0b',
  EMISSION: '#0ea5e9',
  VOICE: '#10b981',
  MEMORY: '#84cc16',
}

export default function SignalTicker() {
  const alerts = useRealtimeStore((s) => s.alerts)
  const equipment = useRealtimeStore((s) => s.equipment)
  const throughputRate = useRealtimeStore((s) => s.throughputRate)
  const powerConsumptionMw = useRealtimeStore((s) => s.powerConsumptionMw)
  const co2EmissionsRate = useRealtimeStore((s) => s.co2EmissionsRate)
  const plantStateData = useRealtimeStore((s) => s.plantStateData)

  const liveSignals = useMemo(() => {
    const items: Array<{ type: string; label: string; risk: string }> = []

    // 1. Live Alerts from backend
    alerts.forEach((a) => {
      items.push({
        type: 'ALERT',
        label: `${a.equipmentTag} · ${a.title}`,
        risk: a.severity === 'critical' ? 'critical' : a.severity === 'high' ? 'high' : 'medium',
      })
    })

    // 2. Real Telemetry Observations
    if (throughputRate > 0) {
      items.push({
        type: 'FEED',
        label: `Feed Throughput · ${throughputRate.toFixed(1)} t/h nominal`,
        risk: 'low',
      })
    }
    if (powerConsumptionMw > 0) {
      items.push({
        type: 'POWER',
        label: `Total Plant Power Demand · ${powerConsumptionMw.toFixed(1)} MW`,
        risk: 'low',
      })
    }
    if (co2EmissionsRate > 0) {
      items.push({
        type: 'EMISSION',
        label: `Furnace Stack CO₂ · ${co2EmissionsRate.toFixed(2)} t/h`,
        risk: 'low',
      })
    }

    // 3. Equipment-specific live readings
    Object.values(equipment).forEach((eq) => {
      if (eq.telemetry?.temperature) {
        items.push({
          type: 'SCADA',
          label: `${eq.tag} Temp · ${eq.telemetry.temperature.toFixed(1)}°C`,
          risk: eq.telemetry.temperature > 855 ? 'high' : 'low',
        })
      }
      if (eq.telemetry?.vibration) {
        items.push({
          type: 'SCADA',
          label: `${eq.tag} Vibration · ${eq.telemetry.vibration.toFixed(2)} mm/s`,
          risk: eq.telemetry.vibration > 4.5 ? 'high' : 'low',
        })
      }
    })

    // Fallback baseline if equipment not yet initialized
    if (items.length < 4) {
      items.push(
        { type: 'SCADA', label: 'Bay 1 · Hydrocarbon feed flow 24.0 t/h', risk: 'low' },
        { type: 'SCADA', label: 'Bay 2 · F-201A Radiant COT 848.5°C', risk: 'low' },
        { type: 'POWER', label: 'Bay 4 · C-101 Compressor Power 14.8 MW', risk: 'low' },
        { type: 'EMISSION', label: 'Bay 2 · Stack CO₂ 3.85 t/h', risk: 'low' }
      )
    }

    return items
  }, [alerts, equipment, throughputRate, powerConsumptionMw, co2EmissionsRate, plantStateData])

  // Double the array so the infinite scroll looks seamless
  const items = [...liveSignals, ...liveSignals]

  return (
    <div className="border-y border-[var(--border)] bg-bg-secondary overflow-hidden h-10 flex items-center">
      {/* Left label */}
      <div className="shrink-0 px-4 flex items-center gap-1.5 border-r border-[var(--border)] h-full bg-bg-panel">
        <span className="w-1.5 h-1.5 rounded-full bg-accent shadow-[0_0_6px_var(--accent)]" />
        <span className="font-mono text-[0.6rem] font-bold tracking-widest text-accent whitespace-nowrap">
          SIGNAL FEED
        </span>
      </div>

      {/* Scrolling track */}
      <div className="overflow-hidden flex-1">
        <div className="ticker-track gap-12 px-8 flex">
          {items.map((s, i) => (
            <div key={i} className="flex items-center gap-2 shrink-0">
              {/* Type badge */}
              <span
                className="font-mono text-[0.55rem] font-bold tracking-wider px-1.5 py-0.5 rounded-xs"
                style={{
                  color: TYPE_COLORS[s.type] ?? 'var(--text-muted)',
                  background: `color-mix(in srgb, ${TYPE_COLORS[s.type] ?? 'transparent'} 12%, transparent)`,
                  border: `1px solid color-mix(in srgb, ${TYPE_COLORS[s.type] ?? 'transparent'} 30%, transparent)`,
                }}
              >
                {s.type}
              </span>

              {/* Label */}
              <span className="font-body text-[0.72rem] font-normal text-text-secondary whitespace-nowrap">
                {s.label}
              </span>

              {/* Risk dot */}
              <span
                className="w-1.25 h-1.25 rounded-full shrink-0"
                style={{ background: RISK_COLORS[s.risk] ?? 'var(--text-muted)' }}
              />

              {/* Separator */}
              <span className="text-[var(--border)] text-xs">╱</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
