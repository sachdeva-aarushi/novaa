import React, { useState, useMemo } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  Cpu,
  ArrowRight,
  Search,
  Bell,
  AlertOctagon,
} from 'lucide-react'
import { Card } from '../components/common/Card'
import { Button } from '../components/common/Button'
import { StatCard } from '../components/common/MetricCard'
import {
  AlertSeverityBadge,
  AlertStatusBadge,
} from '../components/common/Badge'
import { useRealtimeStore, AlertSeverity } from '../stores/useRealtimeStore'
import { useNavigate } from 'react-router-dom'

export const AlertsPage: React.FC = () => {
  const navigate = useNavigate()
  const alerts = useRealtimeStore((s) => s.alerts)
  const updateAlertStatus = useRealtimeStore((s) => s.updateAlertStatus)
  const selectEquipment = useRealtimeStore((s) => s.selectEquipment)
  const openCopilot = useRealtimeStore((s) => s.openCopilot)
  const approveRecommendation = useRealtimeStore((s) => s.approveRecommendation)
  const fetchLivePlantData = useRealtimeStore((s) => s.fetchLivePlantData)

  React.useEffect(() => {
    fetchLivePlantData()
  }, [fetchLivePlantData])

  const [severityFilter, setSeverityFilter] = useState<AlertSeverity | 'ALL'>('ALL')
  const [statusFilter, setStatusFilter] = useState<'ALL' | 'ACTIVE' | 'ACKNOWLEDGED' | 'RESOLVED'>('ALL')
  const [searchQuery, setSearchQuery] = useState('')
  const [selectedAlertId, setSelectedAlertId] = useState<string>(alerts[0]?.id || '')

  const filteredAlerts = useMemo(() => {
    return alerts.filter((a) => {
      if (severityFilter !== 'ALL' && a.severity !== severityFilter) return false
      if (statusFilter === 'ACTIVE' && a.status === 'RESOLVED') return false
      if (statusFilter !== 'ALL' && statusFilter !== 'ACTIVE' && a.status !== statusFilter) return false
      if (searchQuery.trim()) {
        const q = searchQuery.toLowerCase()
        return (
          a.title.toLowerCase().includes(q) ||
          a.equipmentTag.toLowerCase().includes(q) ||
          a.message.toLowerCase().includes(q)
        )
      }
      return true
    })
  }, [alerts, severityFilter, statusFilter, searchQuery])

  const currentAlert = alerts.find((a) => a.id === selectedAlertId) || filteredAlerts[0]

  const handleInspectInTwin = (equipmentId: string) => {
    selectEquipment(equipmentId)
    navigate('/digital-twin')
  }

  const handleAskNova = (tag: string, alertTitle: string) => {
    openCopilot({
      tag,
      prompt: `Explain root cause and mitigation steps for alert: "${alertTitle}" on ${tag}.`,
    })
    navigate('/talk')
  }

  const activeAlertsCount = alerts.filter((a) => a.status !== 'RESOLVED').length
  const criticalCount = alerts.filter((a) => a.severity === 'critical' && a.status !== 'RESOLVED').length
  const warningCount = alerts.filter((a) => (a.severity === 'high' || a.severity === 'medium') && a.status !== 'RESOLVED').length

  return (
    <div className="space-y-5 max-w-[1440px] mx-auto pb-8">
      {/* ── Top KPI Cards ── */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard
          variant="navy"
          label="Active Alarms"
          value={activeAlertsCount}
          unit="events"
          icon={<Bell className="w-4 h-4" strokeWidth={1.75} />}
          subtext="Plant-wide telemetry"
        />
        <StatCard
          variant="default"
          label="Critical Review"
          value={criticalCount}
          unit="urgent"
          icon={<AlertOctagon className="w-4 h-4" strokeWidth={1.75} />}
          trendDelta="Action required"
          subtext="Safety interlock range"
        />
        <StatCard
          variant="gray"
          label="Elevated / Warning"
          value={warningCount}
          unit="events"
          icon={<AlertTriangle className="w-4 h-4" strokeWidth={1.75} />}
          subtext="Predictive deviation"
        />
        <StatCard
          variant="default"
          label="Subsystems"
          value="6/6"
          unit="bays"
          icon={<Cpu className="w-4 h-4" strokeWidth={1.75} />}
          trendDelta="Online"
          subtext="100% ingestion"
        />
      </div>

      {/* ── Filter Toolbar ── */}
      <div className="nv-glass rounded-[22px] p-3 flex flex-wrap items-center justify-between gap-3 text-xs">
        <div className="flex flex-wrap items-center gap-3">
          <div className="flex items-center gap-1">
            {(['ALL', 'ACTIVE', 'ACKNOWLEDGED', 'RESOLVED'] as const).map((st) => (
              <button
                key={st}
                onClick={() => setStatusFilter(st)}
                className={`px-3 py-1.5 rounded-full text-[11px] font-medium uppercase tracking-[0.06em] transition-colors cursor-pointer ${
                  statusFilter === st
                    ? 'bg-zinc-950 text-white'
                    : 'text-zinc-600 hover:bg-zinc-900/[0.06] hover:text-zinc-950'
                }`}
              >
                {st}
              </button>
            ))}
          </div>

          <div className="h-5 w-px bg-zinc-900/10 hidden sm:block" />

          <div className="flex items-center gap-1">
            {(['ALL', 'critical', 'high', 'medium', 'low'] as const).map((sev) => (
              <button
                key={sev}
                onClick={() => setSeverityFilter(sev as any)}
                className={`px-3 py-1.5 rounded-full text-[11px] font-mono uppercase transition-colors cursor-pointer border ${
                  severityFilter === sev
                    ? 'bg-zinc-900 text-white border-zinc-900'
                    : 'bg-white text-zinc-600 border-zinc-200 hover:border-zinc-400'
                }`}
              >
                {sev}
              </button>
            ))}
          </div>
        </div>

        <div className="flex items-center bg-white border border-zinc-200 rounded-full px-3.5 py-1.5 w-64">
          <Search className="w-3.5 h-3.5 text-zinc-400 mr-2 shrink-0" />
          <input
            type="text"
            placeholder="Search tag or summary..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            className="bg-transparent border-0 text-xs text-zinc-900 placeholder-zinc-400 focus:outline-none w-full"
          />
        </div>
      </div>

      {/* ── Two-Pane Layout ── */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        {/* Left List */}
        <div className="lg:col-span-5 space-y-2.5 max-h-[750px] overflow-y-auto pr-1">
          {filteredAlerts.length === 0 ? (
            <Card className="text-center text-zinc-500 text-xs py-12">
              No alerts match the active filter criteria.
            </Card>
          ) : (
            filteredAlerts.map((alt) => {
              const isSelected = alt.id === currentAlert?.id
              const accentClass =
                alt.severity === 'critical'
                  ? 'border-l-zinc-950'
                  : alt.severity === 'high'
                  ? 'border-l-zinc-700'
                  : alt.severity === 'medium'
                  ? 'border-l-zinc-400'
                  : 'border-l-zinc-200'

              return (
                <div
                  key={alt.id}
                  onClick={() => setSelectedAlertId(alt.id)}
                  className={`p-4 rounded-[20px] border border-l-4 ${accentClass} transition-all cursor-pointer space-y-2 ${
                    isSelected
                      ? 'bg-white border-zinc-900/20 shadow-[0_14px_30px_-18px_rgba(0,0,0,0.22)]'
                      : 'nv-glass hover:bg-white'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <AlertSeverityBadge severity={alt.severity} />
                      <span className="font-mono font-semibold text-xs text-zinc-950">
                        {alt.equipmentTag}
                      </span>
                    </div>
                    <AlertStatusBadge status={alt.status} />
                  </div>

                  <h3 className="text-[13px] font-semibold text-zinc-950 leading-snug">
                    {alt.title}
                  </h3>

                  <p className="text-xs text-zinc-600 line-clamp-2 leading-relaxed">
                    {alt.message}
                  </p>

                  <div className="flex items-center justify-between text-[11px] font-mono text-zinc-400 pt-2 border-t border-zinc-900/[0.06] nv-tabular">
                    <span>{alt.bayId}</span>
                    <span>{alt.timestamp}</span>
                  </div>
                </div>
              )
            })
          )}
        </div>

        {/* Right Detail Panel */}
        {currentAlert ? (
          <div className="lg:col-span-7 space-y-4">
            <Card variant="accent">
              <div className="pb-5 border-b border-zinc-900/[0.06] space-y-3">
                <div className="flex items-center justify-between flex-wrap gap-2">
                  <div className="flex items-center gap-2">
                    <AlertSeverityBadge severity={currentAlert.severity} />
                    <span className="font-mono text-xs font-semibold px-2.5 py-0.5 rounded-full bg-zinc-100 text-zinc-900 border border-zinc-200">
                      {currentAlert.equipmentTag}
                    </span>
                    <span className="text-xs text-zinc-500 font-mono">
                      {currentAlert.equipmentName}
                    </span>
                  </div>
                  <AlertStatusBadge status={currentAlert.status} />
                </div>

                <h2 className="text-xl font-normal text-zinc-950 leading-snug">
                  {currentAlert.title}
                </h2>

                <p className="text-[13px] text-zinc-600 leading-relaxed">
                  {currentAlert.message}
                </p>

                <div className="flex flex-wrap items-center gap-1.5 pt-2">
                  <span className="text-[10px] uppercase tracking-[0.1em] text-zinc-400 mr-1.5">
                    Status
                  </span>
                  {(['ACKNOWLEDGED', 'INVESTIGATING', 'MITIGATED', 'RESOLVED'] as const).map(
                    (nextSt) => (
                      <button
                        key={nextSt}
                        onClick={() => updateAlertStatus(currentAlert.id, nextSt)}
                        className={`px-3 py-1 rounded-full text-[10px] font-mono border transition-colors cursor-pointer ${
                          currentAlert.status === nextSt
                            ? 'bg-zinc-950 text-white border-zinc-950'
                            : 'bg-white hover:bg-zinc-100 text-zinc-700 border-zinc-200'
                        }`}
                      >
                        {nextSt}
                      </button>
                    )
                  )}
                </div>
              </div>

              {/* Signal Deltas Table */}
              <div className="py-5 space-y-3 border-b border-zinc-900/[0.06]">
                <div className="flex items-center justify-between">
                  <h3 className="text-[11px] font-semibold text-zinc-700 uppercase tracking-[0.08em]">
                    Divergent Signal Deltas
                  </h3>
                  <span className="text-[11px] font-mono text-zinc-400 nv-tabular">
                    Sampled at {currentAlert.timestamp}
                  </span>
                </div>

                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs font-mono nv-tabular">
                    <thead>
                      <tr className="border-b border-zinc-900/[0.08]">
                        <th className="py-2.5 px-3 font-medium">Signal</th>
                        <th className="py-2.5 px-3 font-medium">Baseline</th>
                        <th className="py-2.5 px-3 font-medium">Current</th>
                        <th className="py-2.5 px-3 font-medium text-right">Delta</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-zinc-900/[0.05]">
                      {currentAlert.signalDeltas.map((s, idx) => (
                        <tr key={idx} className="hover:bg-zinc-900/[0.02]">
                          <td className="py-3 px-3 font-sans font-medium text-zinc-900">
                            {s.signal}
                          </td>
                          <td className="py-3 px-3 text-zinc-500">
                            {s.baseline} {s.unit}
                          </td>
                          <td className="py-3 px-3 font-semibold text-zinc-950">
                            {s.current} {s.unit}
                          </td>
                          <td className="py-3 px-3 text-right font-semibold text-zinc-950">
                            +{s.deltaPercent.toFixed(1)}%
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              {/* Root Cause Reasoning */}
              <div className="py-5 space-y-2.5 border-b border-zinc-900/[0.06]">
                <div className="text-[11px] font-semibold text-zinc-700 flex items-center gap-1.5 uppercase tracking-[0.08em]">
                  <Cpu className="w-3.5 h-3.5 text-zinc-900" strokeWidth={1.75} />
                  <span>NOVA Root Cause Reasoning</span>
                </div>
                <p className="text-[13px] text-zinc-700 bg-zinc-50 p-4 rounded-2xl border border-zinc-900/[0.06] leading-relaxed">
                  {currentAlert.aiExplanation}
                </p>
                <div className="text-[11px] font-mono text-zinc-500 flex flex-wrap items-center gap-4 pt-1 nv-tabular">
                  <span>
                    Historical Matches: <strong className="text-zinc-900">{currentAlert.historicalMatchCount}</strong>
                  </span>
                  <span>
                    Pre-mitigation Risk: <strong className="text-zinc-900">{currentAlert.riskScore}/100</strong>
                  </span>
                </div>
              </div>

              {/* Actions */}
              <div className="pt-5 flex flex-wrap items-center justify-between gap-3">
                <div className="flex flex-wrap items-center gap-2">
                  <Button
                    variant="primary"
                    size="sm"
                    icon={<CheckCircle2 className="w-3.5 h-3.5" />}
                    onClick={() => approveRecommendation()}
                  >
                    Approve Mitigation
                  </Button>
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => handleAskNova(currentAlert.equipmentTag, currentAlert.title)}
                  >
                    Ask NOVA
                  </Button>
                </div>

                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => handleInspectInTwin(currentAlert.equipmentId)}
                >
                  <span>Inspect in 3D</span>
                  <ArrowRight className="w-3.5 h-3.5 ml-1" />
                </Button>
              </div>
            </Card>
          </div>
        ) : null}
      </div>
    </div>
  )
}

export default AlertsPage
