import React, { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Activity,
  Zap,
  Gauge,
  Thermometer,
  CheckCircle2,
} from 'lucide-react'
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  Cell,
  CartesianGrid,
  XAxis,
  YAxis,
  Tooltip,
  AreaChart,
  Area,
} from 'recharts'
import { Card, CardHeader } from '../components/common/Card'
import { Button } from '../components/common/Button'
import { useRealtimeStore, useRiskOverview } from '../stores/useRealtimeStore'
import { getRiskHistory } from '../services/api'
import type { RiskSnapshot } from '../types/industrial'

export const AnalyticsPage: React.FC = () => {
  const navigate = useNavigate()
  const compoundAnomalies = useRealtimeStore((s) => s.compoundAnomalies)
  const alerts = useRealtimeStore((s) => s.alerts)
  const openCopilot = useRealtimeStore((s) => s.openCopilot)
  const fetchLivePlantData = useRealtimeStore((s) => s.fetchLivePlantData)
  const riskOverview = useRiskOverview()

  const [riskHistory, setRiskHistory] = useState<RiskSnapshot[]>([])
  const [historyLoading, setHistoryLoading] = useState(false)

  useEffect(() => {
    fetchLivePlantData()
    const fetchHistory = () => {
      setHistoryLoading(true)
      getRiskHistory('F-201A', 30)
        .then((data) => setRiskHistory(data))
        .catch((err) => console.warn('Failed to load risk history:', err))
        .finally(() => setHistoryLoading(false))
    }
    fetchHistory()
    const interval = setInterval(fetchHistory, 4000)
    return () => clearInterval(interval)
  }, [fetchLivePlantData])

  const formattedRiskHistory = useMemo(() => {
    return [...riskHistory].reverse().map((snap) => {
      const timeLabel = new Date(snap.timestamp).toLocaleTimeString([], {
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
      })
      return {
        time: timeLabel,
        risk: Math.round(snap.risk_score * 100),
        tier: snap.risk_tier,
        processAnomaly: snap.factors?.process_anomaly ? Math.round(snap.factors.process_anomaly * 100) : 0,
        equipmentCondition: snap.factors?.equipment_condition ? Math.round(snap.factors.equipment_condition * 100) : 0,
      }
    })
  }, [riskHistory])

  // Monochrome luminance scale representing risk intensity
  const bayRiskData = useMemo(() => {
    const byArea = riskOverview.byArea || {}
    const getMonoShade = (risk: number) => {
      if (risk >= 65) return '#09090b'
      if (risk >= 35) return '#52525b'
      return '#a1a1aa'
    }

    const bays = [
      { bay: 'Bay 1 (Feed)', risk: byArea['bay-1'] ?? 14 },
      { bay: 'Bay 2 (Cracking)', risk: byArea['bay-2'] ?? 14 },
      { bay: 'Bay 3 (Quench)', risk: byArea['bay-3'] ?? 14 },
      { bay: 'Bay 4 (Compression)', risk: byArea['bay-4'] ?? 14 },
      { bay: 'Bay 5 (Utilities)', risk: byArea['bay-5'] ?? 14 },
      { bay: 'Bay 6 (Offsites)', risk: byArea['bay-6'] ?? 10 },
    ]

    return bays.map((b) => ({
      ...b,
      color: getMonoShade(b.risk),
    }))
  }, [riskOverview.byArea])

  const signalBreakdown = useMemo(() => {
    let tempCount = 0
    let vibCount = 0
    let presCount = 0
    let otherCount = 0

    alerts.forEach((a) => {
      const txt = (a.title + ' ' + a.message + ' ' + (a.signalDeltas?.[0]?.signal || '')).toLowerCase()
      if (txt.includes('temp') || txt.includes('skin') || txt.includes('heat')) tempCount++
      else if (txt.includes('vib') || txt.includes('acoustic') || txt.includes('shaft')) vibCount++
      else if (txt.includes('pres') || txt.includes('dp') || txt.includes('bar')) presCount++
      else otherCount++
    })

    return [
      { type: 'Skin Temperature', count: tempCount, icon: Thermometer },
      { type: 'Radial Vibration', count: vibCount, icon: Activity },
      { type: 'Differential Pressure', count: presCount, icon: Gauge },
      { type: 'Process Interlocks / Other', count: otherCount, icon: Zap },
    ]
  }, [alerts])

  return (
    <div className="space-y-5 max-w-[1440px] mx-auto pb-8">
      {/* ── 1. Temporal Risk Progression ── */}
      <Card variant="accent">
        <CardHeader
          title="Temporal Risk Progression"
          subtitle={`IndustrialRiskEngine · Current ${riskOverview.overallScore}/100 (${riskOverview.plantStatus})`}
        />

        {historyLoading && riskHistory.length === 0 ? (
          <div className="py-14 text-center text-xs font-mono text-zinc-400">
            Querying risk history snapshots...
          </div>
        ) : formattedRiskHistory.length > 0 ? (
          <div className="space-y-3">
            <div className="h-64 w-full pt-2">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={formattedRiskHistory} margin={{ top: 10, right: 12, left: -16, bottom: 0 }}>
                  <defs>
                    <linearGradient id="riskMonoGrad" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#09090b" stopOpacity={0.22} />
                      <stop offset="95%" stopColor="#09090b" stopOpacity={0.01} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e4e4e7" vertical={false} />
                  <XAxis dataKey="time" tick={{ fontSize: 10, fill: '#71717a' }} axisLine={false} tickLine={false} />
                  <YAxis domain={[0, 100]} tick={{ fontSize: 10, fill: '#71717a' }} unit="%" axisLine={false} tickLine={false} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#09090b',
                      border: '1px solid rgba(255,255,255,0.1)',
                      borderRadius: '14px',
                      color: '#ffffff',
                      fontSize: '11px',
                    }}
                    formatter={(val: unknown) => [`${val}%`, 'Risk Score']}
                  />
                  <Area
                    type="monotone"
                    dataKey="risk"
                    stroke="#09090b"
                    strokeWidth={2}
                    fillOpacity={1}
                    fill="url(#riskMonoGrad)"
                  />
                </AreaChart>
              </ResponsiveContainer>
            </div>
            <div className="flex flex-wrap items-center justify-between text-[11px] font-mono text-zinc-500 px-2 pt-3 border-t border-zinc-900/[0.06] nv-tabular">
              <div className="flex items-center gap-4">
                <span className="flex items-center gap-1.5">
                  <span className="w-2.5 h-2.5 rounded-full bg-zinc-950 inline-block" />
                  Deterministic Risk (0–100%)
                </span>
                <span>Snapshots: {riskHistory.length}</span>
              </div>
              <span>Target: F-201A Primary Pyrolysis</span>
            </div>
          </div>
        ) : (
          <div className="p-5 bg-zinc-50 border border-zinc-900/[0.06] rounded-2xl text-xs space-y-2">
            <div className="flex items-center justify-between flex-wrap gap-2">
              <div className="flex items-center gap-2 font-mono">
                <span className="text-zinc-500">Current Plant Risk:</span>
                <span className="px-2.5 py-0.5 rounded-full bg-zinc-950 text-white font-medium nv-tabular">
                  {riskOverview.overallScore}/100 · {riskOverview.plantStatus}
                </span>
              </div>
              <span className="text-[10px] font-mono text-zinc-400">SQLite risk_assessments</span>
            </div>
            <p className="text-zinc-600 leading-relaxed">
              Risk snapshots are deterministically evaluated and persisted to the database as monitoring
              and simulator scenarios execute. No synthetic curve is manufactured.
            </p>
          </div>
        )}
      </Card>

      {/* ── 2. Per-Bay Bar Chart + Signal Breakdown ── */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <Card>
          <CardHeader
            title="Risk Index by Bay"
            subtitle="Derived from live backend asset states and alarms"
          />

          <div className="h-64 w-full pt-2">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={bayRiskData} margin={{ top: 10, right: 10, left: -16, bottom: 20 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e4e4e7" vertical={false} />
                <XAxis
                  dataKey="bay"
                  tick={{ fill: '#52525b', fontSize: 10 }}
                  axisLine={false}
                  tickLine={false}
                  interval={0}
                  angle={-15}
                  textAnchor="end"
                />
                <YAxis domain={[0, 100]} tick={{ fill: '#71717a', fontSize: 10 }} axisLine={false} tickLine={false} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#09090b',
                    border: 'none',
                    borderRadius: '12px',
                    color: '#ffffff',
                    fontSize: '11px',
                  }}
                />
                <Bar dataKey="risk" radius={[999, 999, 4, 4]} barSize={20}>
                  {bayRiskData.map((entry, index) => (
                    <Cell key={`cell-${index}`} fill={entry.color} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card>
          <CardHeader
            title="Alarms by Classification"
            subtitle="Categorized from live operational alarms"
          />

          <div className="space-y-2.5 pt-1">
            {signalBreakdown.map((item, idx) => {
              const Icon = item.icon
              return (
                <div
                  key={idx}
                  className="p-3.5 rounded-2xl border border-zinc-900/[0.06] bg-white/80 flex items-center justify-between"
                >
                  <div className="flex items-center gap-3">
                    <div className="w-9 h-9 rounded-full bg-zinc-950 text-white flex items-center justify-center shrink-0">
                      <Icon className="w-4 h-4" strokeWidth={1.75} />
                    </div>
                    <div>
                      <div className="text-[13px] font-medium text-zinc-950">{item.type}</div>
                      <div className="text-[11px] text-zinc-500">Live operational alarms</div>
                    </div>
                  </div>

                  <div className="text-right font-mono nv-tabular">
                    <span className="text-xl font-serif text-zinc-950">{item.count}</span>
                    <span className="text-[11px] text-zinc-400 ml-1.5">alarms</span>
                  </div>
                </div>
              )
            })}
          </div>
        </Card>
      </div>

      {/* ── 3. Compound Anomaly Reasoning (Dark Emphasis Card) ── */}
      <Card variant="dark">
        <div className="pb-4 border-b border-white/10 mb-4">
          <h3 className="text-base font-serif font-normal text-white">
            Active Compound Correlation
          </h3>
          <p className="text-[11px] text-zinc-400 mt-0.5">
            Cross-equipment feedback loop diagnosed by the Operational Episode Engine
          </p>
        </div>

        {compoundAnomalies.length > 0 ? (
          compoundAnomalies.map((anom) => (
            <div key={anom.id} className="space-y-4">
              <h4 className="text-sm font-semibold text-white tracking-normal">{anom.title}</h4>
              <p className="text-[13px] text-zinc-200 leading-relaxed bg-white/[0.06] p-4 rounded-2xl border border-white/10">
                {anom.novaExplanation}
              </p>

              <div className="p-4 bg-white text-zinc-950 rounded-2xl text-xs flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <div>
                  <span className="text-[10px] font-mono text-zinc-500 uppercase tracking-[0.08em] block mb-0.5">
                    Recommended Action
                  </span>
                  <span className="font-semibold">{anom.recommendedMitigation}</span>
                </div>
                <Button
                  variant="primary"
                  size="sm"
                  onClick={() => {
                    openCopilot({
                      tag: anom.primaryEquipmentTag,
                      prompt: `Execute recommended compound mitigation for ${anom.primaryEquipmentTag}.`,
                    })
                    navigate('/talk')
                  }}
                >
                  Open in Copilot
                </Button>
              </div>
            </div>
          ))
        ) : (
          <div className="flex items-center gap-2.5 text-zinc-300 text-xs py-2">
            <CheckCircle2 className="w-4 h-4 text-white shrink-0" strokeWidth={1.75} />
            <span>No active compound anomalies diagnosed by episode correlation.</span>
          </div>
        )}
      </Card>
    </div>
  )
}

export default AnalyticsPage
