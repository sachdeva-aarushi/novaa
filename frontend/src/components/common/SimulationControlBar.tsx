import React, { useEffect, useState } from 'react'
import {
  Flame,
  Activity,
  Droplets,
  RotateCcw,
  AlertTriangle,
  ChevronDown,
  Cpu,
} from 'lucide-react'
import { useRealtimeStore } from '../../stores/useRealtimeStore'
import type { SimulatorIncident } from '../../services/api'

export const SimulationControlBar: React.FC = () => {
  const simulatorMode = useRealtimeStore((s) => s.simulatorMode)
  const activeIncident = useRealtimeStore((s) => s.activeIncident)
  const availableIncidents = useRealtimeStore((s) => s.availableIncidents)
  const injectIncident = useRealtimeStore((s) => s.injectIncident)
  const resetSimulatorToNominal = useRealtimeStore((s) => s.resetSimulatorToNominal)
  const fetchSimulatorStatus = useRealtimeStore((s) => s.fetchSimulatorStatus)

  const [isSubmitting, setIsSubmitting] = useState(false)
  const [selectedIncidentId, setSelectedIncidentId] = useState<string>('')

  useEffect(() => {
    fetchSimulatorStatus()
  }, [fetchSimulatorStatus])

  const handleInject = async (incId: string) => {
    if (!incId || isSubmitting) return
    setIsSubmitting(true)
    try {
      await injectIncident(incId)
    } finally {
      setIsSubmitting(false)
    }
  }

  const handleReset = async () => {
    if (isSubmitting) return
    setIsSubmitting(true)
    try {
      await resetSimulatorToNominal()
      setSelectedIncidentId('')
    } finally {
      setIsSubmitting(false)
    }
  }

  const getIncidentIcon = (param?: string) => {
    const p = (param || '').toLowerCase()
    if (p.includes('temp') || p.includes('hotspot')) {
      return <Flame className="w-3.5 h-3.5 text-rose-500" />
    }
    if (p.includes('vib') || p.includes('surge')) {
      return <Activity className="w-3.5 h-3.5 text-amber-500" />
    }
    if (p.includes('flow') || p.includes('cooling') || p.includes('water')) {
      return <Droplets className="w-3.5 h-3.5 text-sky-500" />
    }
    return <AlertTriangle className="w-3.5 h-3.5 text-purple-500" />
  }

  return (
    <div className="bg-slate-900 text-white rounded-xl p-4 shadow-lg border border-slate-800 transition-all">
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        {/* Left: Simulator Status Indicator */}
        <div className="flex items-center gap-3">
          <div className="p-2 rounded-lg bg-slate-800 border border-slate-700">
            <Cpu className="w-4 h-4 text-cyan-400" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <span className="text-xs font-mono font-bold tracking-wider text-slate-400 uppercase">
                Backend Physics Engine
              </span>
              <span className="text-[10px] font-mono text-slate-500">2s Ticks</span>
            </div>
            <div className="flex items-center gap-2 mt-0.5">
              {simulatorMode === 'NOMINAL' ? (
                <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-emerald-950/80 text-emerald-400 border border-emerald-800">
                  <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
                  🟢 NOMINAL (Clean Physics • Zero Spurious Alarms)
                </span>
              ) : (
                <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-rose-950/80 text-rose-300 border border-rose-800">
                  <span className="w-2 h-2 rounded-full bg-rose-400 animate-ping" />
                  🔴 ACTIVE INCIDENT: {activeIncident?.title || 'Unknown Disturbance'} ({activeIncident?.bay_name || 'Bay 3'})
                </span>
              )}
            </div>
          </div>
        </div>

        {/* Right: Inject Incident Controls & Reset Button */}
        <div className="flex flex-wrap items-center gap-2 sm:gap-3">
          <div className="flex items-center gap-2">
            <label htmlFor="incident-select" className="text-xs font-mono text-slate-300 hidden sm:inline">
              Inject Demo Incident:
            </label>
            <div className="relative">
              <select
                id="incident-select"
                value={selectedIncidentId}
                onChange={(e) => {
                  const val = e.target.value
                  setSelectedIncidentId(val)
                  if (val) handleInject(val)
                }}
                disabled={isSubmitting}
                className="appearance-none bg-slate-800 hover:bg-slate-750 text-white text-xs font-medium pl-3 pr-8 py-1.5 rounded-lg border border-slate-700 focus:outline-hidden focus:ring-2 focus:ring-cyan-500/50 cursor-pointer disabled:opacity-50"
              >
                <option value="">Select Incident to Inject...</option>
                {availableIncidents.map((inc: SimulatorIncident) => (
                  <option key={inc.id} value={inc.id}>
                    [{inc.bay_name}] {inc.title}
                  </option>
                ))}
              </select>
              <ChevronDown className="w-3.5 h-3.5 text-slate-400 absolute right-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
            </div>
          </div>

          {/* Quick Trigger Preset Buttons */}
          <div className="hidden xl:flex items-center gap-1.5">
            {availableIncidents.slice(0, 3).map((inc: SimulatorIncident) => (
              <button
                key={inc.id}
                onClick={() => handleInject(inc.id)}
                disabled={isSubmitting || (simulatorMode === 'INCIDENT' && activeIncident?.id === inc.id)}
                title={inc.description}
                className={`flex items-center gap-1 px-2.5 py-1 rounded-md text-[11px] font-medium border transition-all ${
                  simulatorMode === 'INCIDENT' && activeIncident?.id === inc.id
                    ? 'bg-rose-900/60 text-rose-200 border-rose-700'
                    : 'bg-slate-800 hover:bg-slate-700 text-slate-200 border-slate-700 hover:border-slate-600'
                } disabled:opacity-50 cursor-pointer`}
              >
                {getIncidentIcon(inc.primary_parameter)}
                <span>{inc.asset_id}</span>
              </button>
            ))}
          </div>

          {/* Reset to Nominal State CTA */}
          <button
            id="reset-simulator-btn"
            onClick={handleReset}
            disabled={isSubmitting || simulatorMode === 'NOMINAL'}
            title="Restore baseline steady state, clear alarms and episodes"
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold transition-all shadow-xs cursor-pointer ${
              simulatorMode === 'INCIDENT'
                ? 'bg-emerald-600 hover:bg-emerald-500 text-white shadow-emerald-900/30 ring-2 ring-emerald-500/40 animate-pulse'
                : 'bg-slate-800 text-slate-500 border border-slate-700 cursor-not-allowed'
            }`}
          >
            <RotateCcw className={`w-3.5 h-3.5 ${isSubmitting ? 'animate-spin' : ''}`} />
            <span>Restore Nominal State</span>
          </button>
        </div>
      </div>

      {/* Expanded Active Incident Details Strip */}
      {simulatorMode === 'INCIDENT' && activeIncident && (
        <div className="mt-3 pt-3 border-t border-slate-800/80 flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs">
          <div className="flex items-center gap-2 text-rose-300 font-sans">
            <AlertTriangle className="w-4 h-4 text-rose-400 shrink-0" />
            <span>
              <strong>Target:</strong> {activeIncident.asset_id} ({activeIncident.bay_name}) • {activeIncident.description}
            </span>
          </div>
          <span className="font-mono text-[11px] text-slate-400">
            Expected Risk Elevation: ~{Math.round(activeIncident.expected_risk * 100)}%
          </span>
        </div>
      )}
    </div>
  )
}
