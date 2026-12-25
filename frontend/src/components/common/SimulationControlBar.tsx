import React, { useEffect, useState } from 'react'
import {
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

  return (
    <div className="nv-dark-card rounded-[24px] p-5 transition-all">
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        {/* Left: Simulator Status */}
        <div className="flex items-center gap-3.5">
          <div className="w-10 h-10 rounded-full bg-white/10 border border-white/15 flex items-center justify-center shrink-0">
            <Cpu className="w-4 h-4 text-white" strokeWidth={1.75} />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <span className="text-[10px] tracking-[0.12em] uppercase text-zinc-400 font-medium">
                Physics Simulation Engine
              </span>
              <span className="text-[10px] font-mono text-zinc-500">2s interval</span>
            </div>
            <div className="flex items-center gap-2 mt-1">
              {simulatorMode === 'NOMINAL' ? (
                <span className="inline-flex items-center gap-2 px-3 py-0.5 rounded-full text-[11px] font-medium bg-white/10 text-zinc-100 border border-white/15">
                  <span className="w-1.5 h-1.5 rounded-full bg-white/70" />
                  Nominal Baseline
                </span>
              ) : (
                <span className="inline-flex items-center gap-2 px-3 py-0.5 rounded-full text-[11px] font-medium bg-white text-zinc-950 border border-white">
                  <span className="w-1.5 h-1.5 rounded-full bg-zinc-950 animate-pulse" />
                  Active Incident · {activeIncident?.title || 'Disturbance'} ({activeIncident?.bay_name || 'Unit'})
                </span>
              )}
            </div>
          </div>
        </div>

        {/* Right: Inject Scenario & Reset Controls */}
        <div className="flex flex-wrap items-center gap-2.5">
          <div className="relative">
            <label htmlFor="incident-select" className="sr-only">
              Inject Scenario
            </label>
            <select
              id="incident-select"
              value={selectedIncidentId}
              onChange={(e) => {
                const val = e.target.value
                setSelectedIncidentId(val)
                if (val) handleInject(val)
              }}
              disabled={isSubmitting}
              className="appearance-none bg-white/10 hover:bg-white/15 text-white text-xs font-medium pl-4 pr-9 py-2 rounded-full border border-white/15 focus:outline-none focus:border-white/40 cursor-pointer disabled:opacity-50"
            >
              <option value="" className="text-zinc-900">Inject Scenario...</option>
              {availableIncidents.map((inc: SimulatorIncident) => (
                <option key={inc.id} value={inc.id} className="text-zinc-900">
                  [{inc.bay_name}] {inc.title}
                </option>
              ))}
            </select>
            <ChevronDown className="w-3.5 h-3.5 text-zinc-300 absolute right-3 top-1/2 -translate-y-1/2 pointer-events-none" />
          </div>

          <div className="hidden xl:flex items-center gap-1.5">
            {availableIncidents.slice(0, 3).map((inc: SimulatorIncident) => {
              const isActive = simulatorMode === 'INCIDENT' && activeIncident?.id === inc.id
              return (
                <button
                  key={inc.id}
                  onClick={() => handleInject(inc.id)}
                  disabled={isSubmitting || isActive}
                  title={inc.description}
                  className={`px-3 py-1.5 rounded-full text-[11px] font-mono border transition-all cursor-pointer disabled:opacity-50 ${
                    isActive
                      ? 'bg-white text-zinc-950 border-white font-semibold'
                      : 'bg-transparent hover:bg-white/10 text-zinc-300 border-white/15'
                  }`}
                >
                  {inc.asset_id}
                </button>
              )
            })}
          </div>

          <button
            id="reset-simulator-btn"
            onClick={handleReset}
            disabled={isSubmitting || simulatorMode === 'NOMINAL'}
            title="Restore baseline steady state, clear alarms and episodes"
            className={`flex items-center gap-1.5 px-4 py-2 rounded-full text-xs font-medium transition-all border ${
              simulatorMode === 'INCIDENT'
                ? 'bg-white hover:bg-zinc-200 text-zinc-950 border-white cursor-pointer'
                : 'bg-white/5 text-zinc-500 border-white/10 cursor-not-allowed'
            }`}
          >
            <RotateCcw className={`w-3.5 h-3.5 ${isSubmitting ? 'animate-spin' : ''}`} />
            <span>Restore Nominal</span>
          </button>
        </div>
      </div>

      {simulatorMode === 'INCIDENT' && activeIncident && (
        <div className="mt-4 pt-3 border-t border-white/10 flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs">
          <div className="flex items-center gap-2 text-zinc-200">
            <AlertTriangle className="w-3.5 h-3.5 text-white shrink-0" />
            <span>
              <strong className="font-semibold text-white">Target:</strong>{' '}
              {activeIncident.asset_id} ({activeIncident.bay_name}) · {activeIncident.description}
            </span>
          </div>
          <span className="font-mono text-[11px] text-zinc-400 nv-tabular">
            Expected risk elevation: ~{Math.round(activeIncident.expected_risk * 100)}%
          </span>
        </div>
      )}
    </div>
  )
}
