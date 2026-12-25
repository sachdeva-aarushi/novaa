import React, { useState, useEffect, useCallback } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Search,
  Sparkles,
  CheckCircle2,
  FileText,
  Loader2,
  AlertTriangle,
  Database,
  Layers,
} from 'lucide-react'
import { Card } from '../components/common/Card'
import { Button } from '../components/common/Button'
import { useRealtimeStore } from '../stores/useRealtimeStore'
import { searchMemory } from '../services/api'
import { toDisplayTag } from '../utils/assetAliases'

interface HistoricalIncidentRecord {
  id: string
  title: string
  date: string
  equipmentTag: string
  zoneId?: string
  severity?: string
  similarityPercent: number
  summary: string
  rootCause: string
  actionTaken: string
  resolutionTimeHours: number
  contributingFactors: string[]
  signalComparison?: {
    signal: string
    unit: string
    currentIncident: number
    historicalIncident: number
    variancePercent: number
  }[]
}

export const HistoryPage: React.FC = () => {
  const navigate = useNavigate()
  const [incidents, setIncidents] = useState<HistoricalIncidentRecord[]>([])
  const [selectedIncidentId, setSelectedIncidentId] = useState<string>('')
  const [searchQuery, setSearchQuery] = useState('')
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [statusMessage, setStatusMessage] = useState<string | null>(null)

  const openCopilot = useRealtimeStore((s) => s.openCopilot)
  const approveMitigationAction = useRealtimeStore((s) => s.approveMitigationAction)

  const performSearch = useCallback(async (query: string) => {
    setIsLoading(true)
    setError(null)
    try {
      const response = await searchMemory({
        query: query.trim() || 'gas leak compressor vibration high temperature furnace',
        collection: 'incidents_historical',
        top_k: 6,
      })

      if (response.matches && response.matches.length > 0) {
        const mapped: HistoricalIncidentRecord[] = response.matches.map((m, idx) => {
          const payload = (m.payload as Record<string, unknown>) || {}
          const title = (m.title as string) || (payload.title as string) || 'Historical Operational Incident'
          const rawId = (m.id as string) || (payload.record_id as string) || (payload.incident_id as string) || `INC-HIST-${idx + 1}`
          const dateStr = (payload.date as string) || (payload.created_at as string)
          const formattedDate = dateStr
            ? new Date(dateStr).toLocaleDateString('en-US', { year: 'numeric', month: 'long', day: 'numeric' })
            : 'Prior Operational Run'
          const equipId = (payload.equipment_id as string) || 'F-201A'
          const displayTag = toDisplayTag(equipId)
          const similarityScore = typeof m.score === 'number' ? m.score : 0.82
          const similarityPercent = Math.min(99, Math.round(similarityScore * 100))

          const summary = (m.description as string) || (payload.description as string) || (payload.summary as string) || 'Operational record logged in VIGIL vector memory store.'
          const factors = Array.isArray(payload.contributing_factors)
            ? (payload.contributing_factors as string[])
            : []
          const rootCause = (payload.root_cause as string) || (factors.length > 0 ? `Factors: ${factors.join(', ')}` : 'Identified during post-event cross-correlation review.')
          const actionTaken = (payload.action_taken as string) || (payload.debrief_text as string) || (payload.outcome ? `Event resolved safely. Outcome: ${payload.outcome}` : 'Standard mitigation protocol executed by operations console.')
          const resolutionTimeHours = typeof payload.resolution_time_hours === 'number' ? payload.resolution_time_hours : 2.5

          let signalComparison: HistoricalIncidentRecord['signalComparison'] = undefined
          if (Array.isArray(payload.signal_comparison)) {
            signalComparison = payload.signal_comparison as HistoricalIncidentRecord['signalComparison']
          }

          return {
            id: rawId,
            title,
            date: formattedDate,
            equipmentTag: displayTag,
            zoneId: (payload.zone_id as string) || undefined,
            severity: (payload.severity as string) || undefined,
            similarityPercent,
            summary,
            rootCause,
            actionTaken,
            resolutionTimeHours,
            contributingFactors: factors,
            signalComparison,
          }
        })

        setIncidents(mapped)
        setSelectedIncidentId(mapped[0].id)
      } else {
        setIncidents([])
        setSelectedIncidentId('')
      }
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Failed to query historical memory backend'
      setError(msg)
    } finally {
      setIsLoading(false)
    }
  }, [])

  useEffect(() => {
    void performSearch('')
  }, [performSearch])

  const handleSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    void performSearch(searchQuery)
  }

  const currentIncident = incidents.find((inc) => inc.id === selectedIncidentId) || incidents[0]

  const handleAskNova = () => {
    if (!currentIncident) return
    openCopilot({
      tag: currentIncident.equipmentTag,
      prompt: `Compare current incident on ${currentIncident.equipmentTag} with historical match ${currentIncident.id} (${currentIncident.similarityPercent}% similarity). Explain why the historical action succeeded and whether we should apply it now.`,
    })
    navigate('/talk')
  }

  const handleApprove = async () => {
    try {
      setStatusMessage('Submitting mitigation decision to Runtime Engine...')
      await approveMitigationAction()
      setStatusMessage('Mitigation decision submitted to backend Runtime Engine.')
      setTimeout(() => setStatusMessage(null), 4000)
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'Runtime submission failed'
      setStatusMessage(`Runtime action notice: ${msg}`)
      setTimeout(() => setStatusMessage(null), 5000)
    }
  }

  return (
    <div className="space-y-5 max-w-[1440px] mx-auto pb-8">
      {statusMessage && (
        <div className="nv-dark-card rounded-[18px] px-4 py-3 text-xs text-zinc-100 flex items-center gap-2.5">
          <Database className="w-4 h-4 text-white shrink-0" />
          <span>{statusMessage}</span>
        </div>
      )}

      {error && (
        <div className="nv-glass rounded-[18px] px-4 py-3 text-xs text-zinc-800 border-l-4 border-l-zinc-950 flex items-center gap-2.5">
          <AlertTriangle className="w-4 h-4 text-zinc-900 shrink-0" />
          <span>Memory Service Warning: {error}</span>
        </div>
      )}

      {/* ── Semantic Search Pill Bar ── */}
      <form
        onSubmit={handleSearchSubmit}
        className="nv-glass rounded-full p-2 pl-4 flex items-center gap-3"
      >
        <Search className="w-4 h-4 text-zinc-400 shrink-0" />
        <input
          type="text"
          placeholder="Search symptoms or semantic query (e.g. radiant coil skin temp hotspot, gas leak)..."
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
          className="flex-1 bg-transparent border-0 text-xs text-zinc-950 placeholder-zinc-400 focus:outline-none py-1.5"
        />
        <Button variant="primary" size="md" type="submit" disabled={isLoading}>
          {isLoading ? <Loader2 className="w-4 h-4 animate-spin" /> : 'Search'}
        </Button>
      </form>

      {/* ── Two-Pane Layout ── */}
      {isLoading && incidents.length === 0 ? (
        <div className="py-16 text-center text-zinc-500 flex flex-col items-center justify-center gap-2.5">
          <Loader2 className="w-5 h-5 animate-spin text-zinc-900" />
          <span className="text-xs font-mono">Querying vector memory collections...</span>
        </div>
      ) : incidents.length === 0 ? (
        <Card className="py-12 text-center text-zinc-500 text-xs">
          No historical incidents match the query parameters in the memory store.
        </Card>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
          {/* Left List */}
          <div className="lg:col-span-5 space-y-2.5">
            <div className="text-[10px] font-mono text-zinc-500 uppercase tracking-[0.1em] px-2 flex items-center justify-between">
              <span>Top Matches ({incidents.length})</span>
              <span className="text-zinc-400">incidents_historical</span>
            </div>

            {incidents.map((inc) => {
              const isSelected = inc.id === currentIncident?.id
              return (
                <div
                  key={inc.id}
                  onClick={() => setSelectedIncidentId(inc.id)}
                  className={`p-4 rounded-[20px] border transition-all cursor-pointer space-y-2 ${
                    isSelected
                      ? 'bg-white border-zinc-950/30 shadow-[0_14px_30px_-18px_rgba(0,0,0,0.22)]'
                      : 'nv-glass hover:bg-white'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-[11px] font-medium px-2.5 py-0.5 rounded-full bg-zinc-100 text-zinc-800 border border-zinc-200">
                      {inc.id}
                    </span>
                    <span className="text-[11px] font-mono font-semibold px-2.5 py-0.5 rounded-full bg-zinc-950 text-white nv-tabular">
                      {inc.similarityPercent}% Match
                    </span>
                  </div>

                  <h3 className="text-[13px] font-semibold text-zinc-950 leading-snug">
                    {inc.title}
                  </h3>

                  <p className="text-xs text-zinc-600 line-clamp-2 leading-relaxed">
                    {inc.summary}
                  </p>

                  <div className="flex items-center justify-between text-[11px] font-mono text-zinc-400 pt-2 border-t border-zinc-900/[0.06]">
                    <span>{inc.equipmentTag}</span>
                    <span>{inc.date}</span>
                  </div>
                </div>
              )
            })}
          </div>

          {/* Right Detail */}
          {currentIncident && (
            <div className="lg:col-span-7 space-y-4">
              <Card variant="accent">
                <div className="pb-5 border-b border-zinc-900/[0.06] space-y-3">
                  <div className="flex items-center justify-between flex-wrap gap-2">
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-mono text-zinc-500">{currentIncident.date}</span>
                      {currentIncident.zoneId && (
                        <span className="text-[10px] font-mono px-2 py-0.5 bg-zinc-100 rounded-full text-zinc-700 border border-zinc-200">
                          {currentIncident.zoneId}
                        </span>
                      )}
                      {currentIncident.severity && (
                        <span className="text-[10px] font-mono px-2 py-0.5 bg-zinc-200 rounded-full text-zinc-900 uppercase font-medium">
                          {currentIncident.severity}
                        </span>
                      )}
                    </div>
                    <span className="text-[11px] font-mono font-medium px-3 py-0.5 rounded-full bg-zinc-950 text-white nv-tabular">
                      {currentIncident.similarityPercent}% Similarity
                    </span>
                  </div>

                  <h2 className="text-xl font-normal text-zinc-950 leading-snug">
                    {currentIncident.title}
                  </h2>

                  <p className="text-[13px] text-zinc-600 leading-relaxed">
                    {currentIncident.summary}
                  </p>
                </div>

                {currentIncident.signalComparison && currentIncident.signalComparison.length > 0 ? (
                  <div className="py-5 space-y-3 border-b border-zinc-900/[0.06]">
                    <div className="flex items-center justify-between">
                      <h3 className="text-[11px] font-semibold text-zinc-700 uppercase tracking-[0.08em] flex items-center gap-1.5">
                        <FileText className="w-3.5 h-3.5 text-zinc-900" />
                        <span>Live vs. Historical Signals</span>
                      </h3>
                      <span className="text-[10px] font-mono text-zinc-400">Variance</span>
                    </div>

                    <div className="overflow-x-auto">
                      <table className="w-full text-left text-xs font-mono nv-tabular">
                        <thead>
                          <tr className="border-b border-zinc-900/[0.08]">
                            <th className="py-2.5 px-3 font-medium">Signal</th>
                            <th className="py-2.5 px-3 font-medium">Current</th>
                            <th className="py-2.5 px-3 font-medium">Historical ({currentIncident.id})</th>
                            <th className="py-2.5 px-3 font-medium text-right">Divergence</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-zinc-900/[0.05]">
                          {currentIncident.signalComparison.map((row, idx) => (
                            <tr key={idx} className="hover:bg-zinc-900/[0.02]">
                              <td className="py-2.5 px-3 font-sans font-medium text-zinc-900">
                                {row.signal}
                              </td>
                              <td className="py-2.5 px-3 font-semibold text-zinc-950">
                                {row.currentIncident} {row.unit}
                              </td>
                              <td className="py-2.5 px-3 text-zinc-600">
                                {row.historicalIncident} {row.unit}
                              </td>
                              <td className="py-2.5 px-3 text-right font-semibold text-zinc-900">
                                {row.variancePercent > 0 ? `+${row.variancePercent}%` : `${row.variancePercent}%`}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                ) : (
                  <div className="py-4 border-b border-zinc-900/[0.06] space-y-2.5">
                    <div className="text-[10px] font-mono text-zinc-500 uppercase tracking-[0.08em] flex items-center gap-1.5">
                      <Layers className="w-3.5 h-3.5 text-zinc-700" />
                      <span>Associated Operational Factors</span>
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {currentIncident.contributingFactors.length > 0 ? (
                        currentIncident.contributingFactors.map((f, i) => (
                          <span
                            key={i}
                            className="px-2.5 py-1 bg-zinc-100 text-zinc-800 rounded-full text-[11px] font-mono border border-zinc-200"
                          >
                            {f}
                          </span>
                        ))
                      ) : (
                        <span className="text-[11px] text-zinc-400 italic">
                          No isolated discrete factors recorded
                        </span>
                      )}
                    </div>
                  </div>
                )}

                <div className="py-5 space-y-3 border-b border-zinc-900/[0.06] text-xs">
                  <div className="space-y-1.5">
                    <span className="font-mono text-[10px] uppercase tracking-[0.08em] text-zinc-500">
                      Historical Root Cause
                    </span>
                    <p className="text-zinc-800 bg-zinc-50 p-3.5 rounded-2xl border border-zinc-900/[0.06] leading-relaxed">
                      {currentIncident.rootCause}
                    </p>
                  </div>

                  <div className="space-y-1.5">
                    <span className="font-mono text-[10px] uppercase tracking-[0.08em] text-zinc-500">
                      Proven Resolution Action
                    </span>
                    <p className="text-zinc-100 bg-zinc-950 p-3.5 rounded-2xl leading-relaxed">
                      {currentIncident.actionTaken}
                    </p>
                    <span className="text-[10px] font-mono text-zinc-400 block pt-0.5 nv-tabular">
                      Resolution time: {currentIncident.resolutionTimeHours} hours to nominal
                    </span>
                  </div>
                </div>

                <div className="pt-5 flex flex-wrap items-center justify-between gap-3">
                  <Button
                    variant="outline"
                    size="sm"
                    icon={<Sparkles className="w-3.5 h-3.5" />}
                    onClick={handleAskNova}
                  >
                    Apply Historical Procedure
                  </Button>

                  <Button
                    variant="primary"
                    size="sm"
                    icon={<CheckCircle2 className="w-3.5 h-3.5" />}
                    onClick={handleApprove}
                  >
                    Approve & Execute
                  </Button>
                </div>
              </Card>
            </div>
          )}
        </div>
      )}
    </div>
  )
}

export default HistoryPage
