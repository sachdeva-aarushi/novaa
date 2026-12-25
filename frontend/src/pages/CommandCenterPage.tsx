import React, { useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  ArrowRight,
  CheckCircle2,
  AlertTriangle,
  Shield,
  Cpu,
  Sparkles,
} from 'lucide-react'
import { Card, CardHeader } from '../components/common/Card'
import { StatCard } from '../components/common/MetricCard'
import { Button } from '../components/common/Button'
import { RiskBadge, StatusBadge, AlertSeverityBadge } from '../components/common/Badge'
import { useRealtimeStore, useRiskOverview, useEquipmentList } from '../stores/useRealtimeStore'
import { useTwinStore } from '../components/plant-twin/store/useTwinStore'
import { getRiskState } from '../components/plant-twin/utils/riskUtils'
import { SimulationControlBar } from '../components/common/SimulationControlBar'

export const CommandCenterPage: React.FC = () => {
  const navigate = useNavigate()
  const riskOverview = useRiskOverview()
  const equipmentList = useEquipmentList()
  const alerts = useRealtimeStore((s) => s.alerts)
  const compoundAnomalies = useRealtimeStore((s) => s.compoundAnomalies)
  const selectEquipment = useRealtimeStore((s) => s.selectEquipment)
  const openCopilot = useRealtimeStore((s) => s.openCopilot)
  const approveRecommendation = useRealtimeStore((s) => s.approveRecommendation)
  const fetchLivePlantData = useRealtimeStore((s) => s.fetchLivePlantData)
  const isActionLoading = useRealtimeStore((s) => s.isActionLoading)
  const actionError = useRealtimeStore((s) => s.actionError)

  useEffect(() => {
    fetchLivePlantData()
    const interval = setInterval(fetchLivePlantData, 5000)
    return () => clearInterval(interval)
  }, [fetchLivePlantData])

  const topRiskEquipment = [...equipmentList]
    .sort((a, b) => b.riskScore - a.riskScore)
    .slice(0, 5)

  const activeAlerts = alerts.filter((a) => a.status !== 'RESOLVED')
  const criticalAnomaly = compoundAnomalies[0]

  const handleInspectEquipment = (equipmentId?: string, bayId?: string) => {
    let targetBay = bayId
    if (!targetBay && equipmentId) {
      const eq = equipmentList.find((e) => e.id === equipmentId || e.tag === equipmentId)
      if (eq) targetBay = eq.bayId
    }
    if (!targetBay) targetBay = 'bay-3'

    const normalizedBayId = targetBay.toLowerCase().replace(/\s+/g, '-')
    useTwinStore.getState().inspectBay(normalizedBayId, equipmentId)

    if (equipmentId) selectEquipment(equipmentId)
    useRealtimeStore.getState().selectBay(normalizedBayId)
    navigate('/digital-twin')
  }

  const handleAskNova = (tag: string) => {
    openCopilot({
      tag,
      prompt: `Command Center investigation: analyze risk factors for ${tag}, verify upstream/downstream dependencies, and suggest immediate mitigations.`,
    })
    navigate('/talk')
  }

  return (
    <div className="space-y-5 max-w-[1440px] mx-auto pb-8">
      {/* ── SafetyGuard / Decision Error Banner ── */}
      {actionError && (
        <div className="nv-dark-card rounded-[20px] p-4 text-xs flex items-start gap-3">
          <AlertTriangle className="w-4 h-4 text-white shrink-0 mt-0.5" />
          <div className="space-y-0.5">
            <div className="font-semibold text-white">SafetyGuard Block / Validation Error</div>
            <p className="text-zinc-300">{actionError}</p>
          </div>
        </div>
      )}

      {/* ── KPI Row (Black Emphasis + Floating Glass Cards) ── */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard
          variant="navy"
          label="Overall Plant Risk"
          value={`${riskOverview.overallScore}/100`}
          unit="idx"
          icon={<Shield className="w-4 h-4" strokeWidth={1.75} />}
          trendDelta={riskOverview.overallScore > 40 ? 'Elevated' : 'Nominal'}
          subtext="Target < 25"
        />
        <StatCard
          variant="default"
          label="Critical Alerts"
          value={activeAlerts.filter((a) => a.severity === 'critical').length}
          unit="urgent"
          trendDelta={`${activeAlerts.length} total active`}
          subtext="Olefins Unit"
        />
        <StatCard
          variant="gray"
          label="Equipment at Risk"
          value={riskOverview.atRiskCount}
          unit={`/ ${riskOverview.totalCount}`}
          trendDelta="Deterministic"
          subtext="High & Critical"
        />
        <StatCard
          variant="default"
          label="Monitored Bays"
          value="6/6"
          unit="online"
          icon={<Cpu className="w-4 h-4" strokeWidth={1.75} />}
          trendDelta="100%"
          subtext="Telemetry active"
        />
      </div>

      {/* ── Compound Anomaly Correlation Panel ── */}
      {criticalAnomaly ? (
        <Card variant="accent">
          <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4 pb-4 border-b border-zinc-900/[0.06]">
            <div className="space-y-1">
              <div className="flex items-center gap-2">
                <span className="text-[10px] font-mono font-medium px-2.5 py-0.5 rounded-full bg-zinc-950 text-white uppercase tracking-[0.08em]">
                  Compound Correlation
                </span>
                <span className="text-xs font-mono text-zinc-500 nv-tabular">
                  Bay 3 · {(criticalAnomaly.correlationScore * 100).toFixed(0)}% score
                </span>
              </div>
              <h2 className="text-xl font-normal text-zinc-950">
                {criticalAnomaly.title}
              </h2>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <Button
                variant="primary"
                size="sm"
                disabled={isActionLoading}
                icon={<CheckCircle2 className={`w-3.5 h-3.5 ${isActionLoading ? 'animate-spin' : ''}`} />}
                onClick={() => approveRecommendation()}
              >
                {isActionLoading ? 'Submitting...' : 'Approve Mitigation'}
              </Button>
              <Button
                variant="outline"
                size="sm"
                onClick={() => handleInspectEquipment('F-301A', criticalAnomaly?.bayId || 'bay-3')}
              >
                Inspect 3D Twin
              </Button>
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-3 gap-5 pt-4 text-xs">
            <div className="lg:col-span-2 space-y-3">
              <div className="text-[10px] tracking-[0.1em] uppercase text-zinc-500 font-medium flex items-center gap-1.5">
                <Sparkles className="w-3.5 h-3.5 text-zinc-900" strokeWidth={1.75} />
                <span>Cross-Unit Correlation Reasoning</span>
              </div>
              <p className="text-zinc-700 leading-relaxed bg-zinc-50 p-4 rounded-2xl border border-zinc-900/[0.06]">
                {criticalAnomaly.novaExplanation}
              </p>
              <div className="p-3.5 rounded-2xl bg-zinc-950 text-zinc-100 text-[12px] leading-relaxed">
                <span className="text-zinc-400 uppercase tracking-[0.08em] text-[10px] mr-2">
                  Recommended
                </span>
                {criticalAnomaly.recommendedMitigation}
              </div>
            </div>

            <div className="space-y-2">
              <div className="text-[10px] tracking-[0.1em] uppercase text-zinc-500 font-medium">
                Correlated Signals
              </div>
              <div className="space-y-1.5">
                {criticalAnomaly.signals.map((sig, idx) => (
                  <div
                    key={idx}
                    className="px-3.5 py-2.5 rounded-2xl bg-white border border-zinc-900/[0.06] flex items-center justify-between text-[11px] font-mono nv-tabular"
                  >
                    <span className="text-zinc-600">{sig.name}</span>
                    <span className="font-semibold text-zinc-950">{sig.value}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </Card>
      ) : (
        <div className="nv-glass rounded-[22px] px-5 py-3.5 flex items-center gap-2.5 text-zinc-700 text-xs">
          <CheckCircle2 className="w-4 h-4 text-zinc-900 shrink-0" strokeWidth={1.75} />
          <span>All monitored plant units are within nominal baseline parameters. No active compound anomalies.</span>
        </div>
      )}

      {/* ── Main Two-Column Grid ── */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        <div className="lg:col-span-2">
          <Card>
            <CardHeader
              title="Top Risk Equipment"
              subtitle="Ranked by compound risk index and live sensor divergence"
              action={
                <Button variant="outline" size="sm" onClick={() => navigate('/equipment')}>
                  View All ({equipmentList.length})
                </Button>
              }
            />

            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-zinc-900/[0.06]">
                    <th className="py-2.5 px-3 font-medium">Equipment</th>
                    <th className="py-2.5 px-3 font-medium">Bay</th>
                    <th className="py-2.5 px-3 font-medium">Status</th>
                    <th className="py-2.5 px-3 font-medium">Risk Tier</th>
                    <th className="py-2.5 px-3 font-medium">Telemetry</th>
                    <th className="py-2.5 px-3 font-medium text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-zinc-900/[0.05]">
                  {topRiskEquipment.map((item) => {
                    const tier = getRiskState(item)
                    return (
                      <tr key={item.id} className="hover:bg-zinc-900/[0.025] transition-colors">
                        <td className="py-3.5 px-3">
                          <div className="font-mono font-semibold text-zinc-950">{item.tag}</div>
                          <div className="text-[11px] text-zinc-500">{item.name}</div>
                        </td>
                        <td className="py-3.5 px-3 font-mono text-zinc-600">{item.bayId}</td>
                        <td className="py-3.5 px-3">
                          <StatusBadge status={item.status} />
                        </td>
                        <td className="py-3.5 px-3">
                          <RiskBadge tier={tier} score={item.riskScore} />
                        </td>
                        <td className="py-3.5 px-3 font-mono text-zinc-800 nv-tabular">
                          {item.telemetry.temperature !== undefined ? (
                            <div>{item.telemetry.temperature.toFixed(1)}°C</div>
                          ) : (
                            <span className="text-zinc-400">Nominal</span>
                          )}
                          {item.telemetry.vibration !== undefined && (
                            <div className="text-[11px] text-zinc-500">
                              {item.telemetry.vibration.toFixed(2)} mm/s
                            </div>
                          )}
                        </td>
                        <td className="py-3.5 px-3 text-right">
                          <div className="flex items-center justify-end gap-1.5">
                            <Button
                              variant="outline"
                              size="sm"
                              onClick={() => handleInspectEquipment(item.id, item.bayId)}
                            >
                              Inspect 3D
                            </Button>
                            <button
                              onClick={() => handleAskNova(item.tag)}
                              title={`Ask NOVA about ${item.tag}`}
                              className="w-8 h-8 rounded-full hover:bg-zinc-900/[0.06] flex items-center justify-center text-zinc-600 hover:text-zinc-950 transition-colors cursor-pointer"
                            >
                              <Sparkles className="w-3.5 h-3.5" strokeWidth={1.75} />
                            </button>
                          </div>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </Card>
        </div>

        <div>
          <Card>
            <CardHeader
              title="Live Alert Stream"
              subtitle="Real-time predictive alarms"
              action={
                <Button variant="outline" size="sm" onClick={() => navigate('/alerts')}>
                  All Alerts
                </Button>
              }
            />

            <div className="space-y-2.5">
              {activeAlerts.length > 0 ? (
                activeAlerts.map((alert) => (
                  <div
                    key={alert.id}
                    onClick={() => handleInspectEquipment(alert.equipmentId)}
                    className="p-3.5 rounded-2xl border border-zinc-900/[0.07] bg-white/80 hover:border-zinc-900/25 hover:bg-white transition-all cursor-pointer space-y-1.5"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2 min-w-0">
                        <AlertSeverityBadge severity={alert.severity} />
                        <span className="font-mono font-semibold text-xs text-zinc-950 truncate">
                          {alert.equipmentTag}
                        </span>
                      </div>
                      <span className="text-[10px] font-mono text-zinc-400 nv-tabular shrink-0">
                        {alert.timestamp}
                      </span>
                    </div>

                    <p className="text-xs text-zinc-700 line-clamp-2 leading-relaxed">
                      {alert.title}
                    </p>

                    <div className="text-[11px] font-mono text-zinc-500 pt-1 flex items-center justify-between">
                      <span>{alert.bayId}</span>
                      <span className="text-zinc-900 font-medium flex items-center gap-0.5">
                        Inspect <ArrowRight className="w-3 h-3" />
                      </span>
                    </div>
                  </div>
                ))
              ) : (
                <div className="py-10 text-center text-xs text-zinc-400">
                  No active alarms recorded.
                </div>
              )}
            </div>
          </Card>
        </div>
      </div>

      {/* ── Simulation Control Console (Dark Floating Bar) ── */}
      <SimulationControlBar />
    </div>
  )
}

export default CommandCenterPage
