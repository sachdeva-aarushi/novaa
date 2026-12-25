import React, { useState, useMemo } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import {
  Cpu,
  Search,
  Layers,
  Activity,
  AlertTriangle,
  CheckCircle2,
  Thermometer,
  Gauge,
  Wind,
  Sparkles,
  Shield,
} from 'lucide-react'
import { Button } from '../components/common/Button'
import { StatCard } from '../components/common/MetricCard'
import { RiskBadge, StatusBadge } from '../components/common/Badge'
import { TelemetrySparkline } from '../components/common/TelemetrySparkline'
import { EquipmentModelPreview } from '../components/equipment/EquipmentModelPreview'
import { useRealtimeStore, useEquipmentList } from '../stores/useRealtimeStore'
import { getRiskState } from '../components/plant-twin/utils/riskUtils'
import { EquipmentType, RiskTier } from '../components/plant-twin/types'

export const EquipmentPage: React.FC = () => {
  const { id: routeId } = useParams<{ id: string }>()
  const navigate = useNavigate()
  const equipmentList = useEquipmentList()
  const selectEquipment = useRealtimeStore((s) => s.selectEquipment)
  const openCopilot = useRealtimeStore((s) => s.openCopilot)
  const fetchLivePlantData = useRealtimeStore((s) => s.fetchLivePlantData)

  React.useEffect(() => {
    fetchLivePlantData()
  }, [fetchLivePlantData])

  const [searchQuery, setSearchQuery] = useState('')
  const [typeFilter, setTypeFilter] = useState<EquipmentType | 'ALL'>('ALL')
  const [riskFilter, setRiskFilter] = useState<RiskTier | 'ALL'>('ALL')
  const [selectedId, setSelectedId] = useState<string>(routeId || 'F-301A')

  const filteredList = useMemo(() => {
    return equipmentList.filter((item) => {
      const tier = getRiskState(item)
      if (typeFilter !== 'ALL' && item.type !== typeFilter) return false
      if (riskFilter !== 'ALL' && tier !== riskFilter) return false
      if (searchQuery.trim()) {
        const q = searchQuery.toLowerCase()
        return item.tag.toLowerCase().includes(q) || item.name.toLowerCase().includes(q)
      }
      return true
    })
  }, [equipmentList, typeFilter, riskFilter, searchQuery])

  const currentItem = equipmentList.find((e) => e.id === selectedId) || filteredList[0] || equipmentList[0]

  const handleInspectInTwin = (id: string) => {
    selectEquipment(id)
    navigate('/digital-twin')
  }

  const handleAskNova = (tag: string) => {
    openCopilot({
      tag,
      prompt: `Full equipment audit for ${tag}: check thermal operating margins, historical vibration trends, and upstream/downstream dependencies.`,
    })
    navigate('/talk')
  }

  const criticalEquipCount = equipmentList.filter((e) => getRiskState(e) === 'CRITICAL').length
  const highEquipCount = equipmentList.filter((e) => getRiskState(e) === 'HIGH').length
  const normalEquipCount = equipmentList.filter((e) => getRiskState(e) === 'LOW').length

  return (
    <div className="space-y-5 max-w-[1440px] mx-auto pb-8">
      {/* ── KPI Row ── */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard
          variant="navy"
          label="Total Equipment"
          value={equipmentList.length}
          unit="units"
          icon={<Cpu className="w-4 h-4" strokeWidth={1.75} />}
          subtext="Across 5 bays"
        />
        <StatCard
          variant="default"
          label="Critical Assets"
          value={criticalEquipCount}
          unit="assets"
          icon={<AlertTriangle className="w-4 h-4" strokeWidth={1.75} />}
          trendDelta="Priority review"
          subtext="Primary units"
        />
        <StatCard
          variant="gray"
          label="Elevated Risk"
          value={highEquipCount}
          unit="units"
          icon={<Activity className="w-4 h-4" strokeWidth={1.75} />}
          subtext="Sensor divergence"
        />
        <StatCard
          variant="default"
          label="Nominal Operation"
          value={normalEquipCount}
          unit="units"
          icon={<CheckCircle2 className="w-4 h-4" strokeWidth={1.75} />}
          subtext="Within design limits"
        />
      </div>

      {/* ── Filters Bar ── */}
      <div className="nv-glass rounded-[22px] p-3 flex flex-wrap items-center justify-between gap-3 text-xs">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-[10px] uppercase tracking-[0.08em] text-zinc-400 mr-1 ml-1">
            Risk
          </span>
          {(['ALL', 'LOW', 'MEDIUM', 'HIGH', 'CRITICAL'] as const).map((tier) => (
            <button
              key={tier}
              onClick={() => setRiskFilter(tier)}
              className={`px-3 py-1 rounded-full text-[11px] font-mono transition-colors cursor-pointer border ${
                riskFilter === tier
                  ? 'bg-zinc-950 text-white border-zinc-950'
                  : 'bg-white hover:bg-zinc-100 text-zinc-700 border-zinc-200'
              }`}
            >
              {tier}
            </button>
          ))}

          <div className="h-4 w-px bg-zinc-900/10 mx-1.5 hidden sm:block" />

          <span className="text-[10px] uppercase tracking-[0.08em] text-zinc-400 mr-1">
            Type
          </span>
          {(['ALL', 'furnace', 'compressor', 'column', 'heatExchanger', 'pump', 'tank', 'valve'] as const).map(
            (tp) => (
              <button
                key={tp}
                onClick={() => setTypeFilter(tp)}
                className={`px-3 py-1 rounded-full text-[11px] capitalize transition-colors cursor-pointer border ${
                  typeFilter === tp
                    ? 'bg-zinc-900 text-white border-zinc-900'
                    : 'bg-white hover:bg-zinc-100 text-zinc-700 border-zinc-200'
                }`}
              >
                {tp}
              </button>
            )
          )}
        </div>

        <div className="flex items-center bg-white border border-zinc-200 rounded-full px-3.5 py-1.5 w-60">
          <Search className="w-3.5 h-3.5 text-zinc-400 mr-2 shrink-0" />
          <input
            type="text"
            placeholder="Filter tag or name..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            className="bg-transparent border-0 text-xs text-zinc-900 placeholder-zinc-400 focus:outline-none w-full"
          />
        </div>
      </div>

      {/* ── Two-Pane Layout ── */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        {/* Left Catalog */}
        <div className="lg:col-span-5 space-y-2.5 max-h-[820px] overflow-y-auto pr-1">
          {filteredList.map((item) => {
            const isSelected = item.id === currentItem?.id
            const tier = getRiskState(item)
            const borderAccent =
              tier === 'CRITICAL'
                ? 'border-l-zinc-950'
                : tier === 'HIGH'
                ? 'border-l-zinc-700'
                : tier === 'MEDIUM'
                ? 'border-l-zinc-400'
                : 'border-l-zinc-200'

            return (
              <div
                key={item.id}
                onClick={() => setSelectedId(item.id)}
                className={`p-4 rounded-[20px] border border-l-4 ${borderAccent} transition-all duration-150 cursor-pointer space-y-1.5 ${
                  isSelected
                    ? 'bg-white border-zinc-900/20 shadow-[0_14px_30px_-18px_rgba(0,0,0,0.22)]'
                    : 'nv-glass hover:bg-white'
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className="font-mono font-semibold text-xs text-zinc-950">
                      {item.tag}
                    </span>
                    <span className="text-[10px] font-mono text-zinc-400 uppercase">
                      {item.type}
                    </span>
                  </div>
                  <RiskBadge tier={tier} score={item.riskScore} />
                </div>

                <div className="text-[13px] font-medium text-zinc-900">{item.name}</div>

                <div className="flex items-center justify-between text-[11px] font-mono text-zinc-500 pt-1.5 border-t border-zinc-900/[0.06]">
                  <span>{item.bayId}</span>
                  <StatusBadge status={item.status} />
                </div>
              </div>
            )
          })}
        </div>

        {/* Right Detail Panel */}
        {currentItem && (
          <div className="lg:col-span-7 space-y-4">
            <div className="nv-glass-strong rounded-[26px] p-6 space-y-6">
              <div className="pb-5 border-b border-zinc-900/[0.06] space-y-3">
                <div className="flex items-center justify-between flex-wrap gap-2">
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-xs font-semibold px-3 py-1 rounded-full bg-zinc-950 text-white">
                      {currentItem.tag}
                    </span>
                    <span className="text-[11px] font-mono uppercase px-2.5 py-0.5 rounded-full bg-zinc-100 text-zinc-700 border border-zinc-200">
                      {currentItem.type}
                    </span>
                    <span className="text-xs font-mono text-zinc-400">
                      · {currentItem.bayId}
                    </span>
                  </div>
                  <div className="flex items-center gap-2">
                    <StatusBadge status={currentItem.status} />
                    <RiskBadge tier={getRiskState(currentItem)} score={currentItem.riskScore} />
                  </div>
                </div>

                <h2 className="text-2xl font-normal text-zinc-950 tracking-tight">
                  {currentItem.name}
                </h2>

                <div className="flex flex-wrap items-center gap-2.5 pt-1">
                  <Button
                    variant="primary"
                    size="sm"
                    icon={<Sparkles className="w-3.5 h-3.5" />}
                    onClick={() => handleAskNova(currentItem.tag)}
                  >
                    Ask NOVA About {currentItem.tag}
                  </Button>
                  <Button
                    variant="outline"
                    size="sm"
                    icon={<Layers className="w-3.5 h-3.5" />}
                    onClick={() => handleInspectInTwin(currentItem.id)}
                  >
                    Inspect in 3D Twin
                  </Button>
                </div>
              </div>

              {/* Live Telemetry Tiles */}
              <div className="space-y-3">
                <div className="flex items-center justify-between">
                  <h3 className="text-[11px] font-semibold text-zinc-700 uppercase tracking-[0.08em]">
                    Live Sensor Streams
                  </h3>
                  <span className="text-[11px] font-mono text-zinc-400">Real-time feed</span>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
                  {currentItem.telemetry.temperature !== undefined && (
                    <div className="bg-white/90 rounded-[20px] border border-zinc-900/[0.07] p-4 flex flex-col justify-between">
                      <div className="flex items-center justify-between mb-3">
                        <div className="w-8 h-8 rounded-full bg-zinc-100 flex items-center justify-center text-zinc-800">
                          <Thermometer className="w-4 h-4" strokeWidth={1.75} />
                        </div>
                        <span className="px-2 py-0.5 rounded-full text-[10px] font-mono bg-zinc-100 text-zinc-600">
                          Live
                        </span>
                      </div>
                      <div>
                        <div className="text-[10px] uppercase tracking-[0.08em] text-zinc-500">Temperature</div>
                        <div className="flex items-baseline gap-1 mt-1 nv-tabular">
                          <span className="text-2xl font-serif text-zinc-950">
                            {currentItem.telemetry.temperature.toFixed(1)}
                          </span>
                          <span className="text-xs font-mono text-zinc-400">°C</span>
                        </div>
                      </div>
                      <div className="text-[10px] font-mono text-zinc-400 mt-3 pt-2 border-t border-zinc-900/[0.05]">
                        Design limit: 1050°C
                      </div>
                    </div>
                  )}

                  {currentItem.telemetry.pressure !== undefined && (
                    <div className="bg-white/90 rounded-[20px] border border-zinc-900/[0.07] p-4 flex flex-col justify-between">
                      <div className="flex items-center justify-between mb-3">
                        <div className="w-8 h-8 rounded-full bg-zinc-100 flex items-center justify-center text-zinc-800">
                          <Gauge className="w-4 h-4" strokeWidth={1.75} />
                        </div>
                        <span className="px-2 py-0.5 rounded-full text-[10px] font-mono bg-zinc-100 text-zinc-600">
                          Normal
                        </span>
                      </div>
                      <div>
                        <div className="text-[10px] uppercase tracking-[0.08em] text-zinc-500">Pressure</div>
                        <div className="flex items-baseline gap-1 mt-1 nv-tabular">
                          <span className="text-2xl font-serif text-zinc-950">
                            {currentItem.telemetry.pressure.toFixed(1)}
                          </span>
                          <span className="text-xs font-mono text-zinc-400">bar</span>
                        </div>
                      </div>
                      <div className="text-[10px] font-mono text-zinc-400 mt-3 pt-2 border-t border-zinc-900/[0.05]">
                        Operating nominal
                      </div>
                    </div>
                  )}

                  {currentItem.telemetry.flow !== undefined && (
                    <div className="bg-white/90 rounded-[20px] border border-zinc-900/[0.07] p-4 flex flex-col justify-between">
                      <div className="flex items-center justify-between mb-3">
                        <div className="w-8 h-8 rounded-full bg-zinc-100 flex items-center justify-center text-zinc-800">
                          <Wind className="w-4 h-4" strokeWidth={1.75} />
                        </div>
                        <span className="px-2 py-0.5 rounded-full text-[10px] font-mono bg-zinc-100 text-zinc-600">
                          Stable
                        </span>
                      </div>
                      <div>
                        <div className="text-[10px] uppercase tracking-[0.08em] text-zinc-500">Flow Rate</div>
                        <div className="flex items-baseline gap-1 mt-1 nv-tabular">
                          <span className="text-2xl font-serif text-zinc-950">
                            {currentItem.telemetry.flow.toFixed(1)}
                          </span>
                          <span className="text-xs font-mono text-zinc-400">m³/h</span>
                        </div>
                      </div>
                      <div className="text-[10px] font-mono text-zinc-400 mt-3 pt-2 border-t border-zinc-900/[0.05]">
                        Mass balance verified
                      </div>
                    </div>
                  )}

                  {currentItem.telemetry.vibration !== undefined && (
                    <div className="bg-white/90 rounded-[20px] border border-zinc-900/[0.07] p-4 flex flex-col justify-between">
                      <div className="flex items-center justify-between mb-3">
                        <div className="w-8 h-8 rounded-full bg-zinc-100 flex items-center justify-center text-zinc-800">
                          <Activity className="w-4 h-4" strokeWidth={1.75} />
                        </div>
                        <span
                          className={`px-2 py-0.5 rounded-full text-[10px] font-mono ${
                            currentItem.telemetry.vibration > 4.5
                              ? 'bg-zinc-950 text-white'
                              : 'bg-zinc-100 text-zinc-600'
                          }`}
                        >
                          {currentItem.telemetry.vibration > 4.5 ? 'Elevated' : 'Baseline'}
                        </span>
                      </div>
                      <div>
                        <div className="text-[10px] uppercase tracking-[0.08em] text-zinc-500">Vibration</div>
                        <div className="flex items-baseline gap-1 mt-1 nv-tabular">
                          <span className="text-2xl font-serif text-zinc-950">
                            {currentItem.telemetry.vibration.toFixed(2)}
                          </span>
                          <span className="text-xs font-mono text-zinc-400">mm/s</span>
                        </div>
                      </div>
                      <div className="text-[10px] font-mono text-zinc-400 mt-3 pt-2 border-t border-zinc-900/[0.05]">
                        ISO 10816 Class II
                      </div>
                    </div>
                  )}

                  {currentItem.telemetry.gasConcentration !== undefined && (
                    <div className="bg-white/90 rounded-[20px] border border-zinc-900/[0.07] p-4 flex flex-col justify-between">
                      <div className="flex items-center justify-between mb-3">
                        <div className="w-8 h-8 rounded-full bg-zinc-100 flex items-center justify-center text-zinc-800">
                          <Shield className="w-4 h-4" strokeWidth={1.75} />
                        </div>
                        <span
                          className={`px-2 py-0.5 rounded-full text-[10px] font-mono ${
                            currentItem.telemetry.gasConcentration > 20
                              ? 'bg-zinc-950 text-white'
                              : 'bg-zinc-100 text-zinc-600'
                          }`}
                        >
                          {currentItem.telemetry.gasConcentration > 20 ? 'Warning' : 'Safe'}
                        </span>
                      </div>
                      <div>
                        <div className="text-[10px] uppercase tracking-[0.08em] text-zinc-500">Gas (LEL)</div>
                        <div className="flex items-baseline gap-1 mt-1 nv-tabular">
                          <span className="text-2xl font-serif text-zinc-950">
                            {currentItem.telemetry.gasConcentration.toFixed(1)}
                          </span>
                          <span className="text-xs font-mono text-zinc-400">%</span>
                        </div>
                      </div>
                      <div className="text-[10px] font-mono text-zinc-400 mt-3 pt-2 border-t border-zinc-900/[0.05]">
                        Combustible detector
                      </div>
                    </div>
                  )}
                </div>
              </div>

              {/* Existing Equipment 3D Model Preview (below stat cards) */}
              <div className="space-y-2.5 pt-2 border-t border-zinc-900/[0.06]">
                <div className="flex items-center justify-between">
                  <h3 className="text-[11px] font-semibold text-zinc-700 uppercase tracking-[0.08em]">
                    Equipment Model
                  </h3>
                  <span className="text-[11px] font-mono text-zinc-400">
                    Drag to rotate · scroll to zoom
                  </span>
                </div>
                <EquipmentModelPreview equipment={currentItem} />
              </div>

              {/* Sparkline Trend */}
              {currentItem.trend && currentItem.trend.length > 0 && (
                <div className="space-y-2.5 pt-2 border-t border-zinc-900/[0.06]">
                  <div className="flex items-center justify-between">
                    <h3 className="text-[11px] font-semibold text-zinc-700 uppercase tracking-[0.08em]">
                      Operating Trend (Last 60 min)
                    </h3>
                    <span className="text-[11px] font-mono text-zinc-400">1s frequency</span>
                  </div>
                  <div className="bg-zinc-50 p-4 rounded-2xl border border-zinc-900/[0.06]">
                    <TelemetrySparkline data={currentItem.trend} height={60} />
                  </div>
                </div>
              )}

              {/* Design Specs */}
              {currentItem.specs && Object.keys(currentItem.specs).length > 0 && (
                <div className="space-y-2.5 pt-2 border-t border-zinc-900/[0.06]">
                  <h3 className="text-[11px] font-semibold text-zinc-700 uppercase tracking-[0.08em]">
                    Design Specifications
                  </h3>
                  <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5 text-xs">
                    {Object.entries(currentItem.specs).map(([k, v]) => (
                      <div key={k} className="p-3 rounded-2xl bg-zinc-50 border border-zinc-900/[0.06]">
                        <span className="text-zinc-400 block text-[10px] uppercase tracking-[0.06em]">{k}</span>
                        <span className="font-semibold text-zinc-900 font-mono text-xs mt-1 block">{v}</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Process Topology Connections */}
              <div className="space-y-2.5 pt-2 border-t border-zinc-900/[0.06]">
                <h3 className="text-[11px] font-semibold text-zinc-700 uppercase tracking-[0.08em]">
                  Process Topology Connections
                </h3>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                  <div className="p-4 rounded-2xl bg-zinc-50 border border-zinc-900/[0.06]">
                    <span className="text-[10px] uppercase tracking-[0.08em] text-zinc-500 font-medium block mb-2.5">
                      Upstream Feeds
                    </span>
                    <div className="flex flex-wrap gap-1.5">
                      {currentItem.relatedEquipmentIds.upstream.map((up) => (
                        <button
                          key={up}
                          onClick={() => setSelectedId(up)}
                          className="px-3 py-1 rounded-full bg-white text-zinc-900 font-mono text-[11px] font-medium border border-zinc-200 hover:bg-zinc-950 hover:text-white hover:border-zinc-950 transition-colors cursor-pointer"
                        >
                          {up}
                        </button>
                      ))}
                      {currentItem.relatedEquipmentIds.upstream.length === 0 && (
                        <span className="text-zinc-400 italic text-xs">None (Feed Header)</span>
                      )}
                    </div>
                  </div>

                  <div className="p-4 rounded-2xl bg-zinc-50 border border-zinc-900/[0.06]">
                    <span className="text-[10px] uppercase tracking-[0.08em] text-zinc-500 font-medium block mb-2.5">
                      Downstream Receivers
                    </span>
                    <div className="flex flex-wrap gap-1.5">
                      {currentItem.relatedEquipmentIds.downstream.map((down) => (
                        <button
                          key={down}
                          onClick={() => setSelectedId(down)}
                          className="px-3 py-1 rounded-full bg-white text-zinc-900 font-mono text-[11px] font-medium border border-zinc-200 hover:bg-zinc-950 hover:text-white hover:border-zinc-950 transition-colors cursor-pointer"
                        >
                          {down}
                        </button>
                      ))}
                      {currentItem.relatedEquipmentIds.downstream.length === 0 && (
                        <span className="text-zinc-400 italic text-xs">None (Export Header)</span>
                      )}
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}

export default EquipmentPage
