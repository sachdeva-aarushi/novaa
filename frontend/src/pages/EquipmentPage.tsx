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

  // Filtered equipment list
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
  }

  const criticalEquipCount = equipmentList.filter((e) => getRiskState(e) === 'CRITICAL').length
  const highEquipCount = equipmentList.filter((e) => getRiskState(e) === 'HIGH').length
  const normalEquipCount = equipmentList.filter((e) => getRiskState(e) === 'LOW').length

  return (
    <div className="space-y-5 max-w-7xl mx-auto pb-12 font-sans">
      {/* ── Header ── */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold text-slate-900 tracking-tight flex items-center gap-2">
            <Cpu className="w-5 h-5 text-slate-700" />
            Equipment Explorer & Asset Intelligence
          </h1>
          <p className="text-xs text-slate-500 font-mono mt-0.5">
            Real-time telemetry, operating specs, and upstream/downstream process topology
          </p>
        </div>
      </div>

      {/* ── Top Stat Cards (Matsetu Style) ── */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard
          variant="navy"
          label="Total Active Equipment"
          value={equipmentList.length}
          unit="Units"
          icon={<Cpu className="w-5 h-5 text-white" />}
          subtext="Distributed across 5 Bays"
        />
        <StatCard
          variant="gold"
          label="Critical Assets at Risk"
          value={criticalEquipCount}
          unit="Hotspots"
          icon={<AlertTriangle className="w-5 h-5 text-slate-950" />}
          trendDelta="Immediate inspection"
          trendDirection="up"
          subtext="Furnace F-301A / Comp K-301"
        />
        <StatCard
          variant="gray"
          label="Elevated Risk (High)"
          value={highEquipCount}
          unit="Units"
          icon={<Activity className="w-5 h-5 text-slate-900" />}
          subtext="Sensor divergence detected"
        />
        <StatCard
          variant="teal"
          label="Nominal Operation"
          value={normalEquipCount}
          unit="Units"
          icon={<CheckCircle2 className="w-5 h-5 text-white" />}
          subtext="Within design limits"
        />
      </div>

      {/* ── Filters Bar (Neutral Dark Slate Active State - Zero Orange) ── */}
      <div className="bg-white p-3 rounded-xl border border-slate-200 flex flex-wrap items-center justify-between gap-3 text-xs">
        <div className="flex flex-wrap items-center gap-1.5">
          {/* Risk Filter */}
          <span className="text-[10px] font-mono text-slate-500 font-semibold uppercase mr-1">
            Risk:
          </span>
          {(['ALL', 'LOW', 'MEDIUM', 'HIGH', 'CRITICAL'] as const).map((tier) => (
            <button
              key={tier}
              onClick={() => setRiskFilter(tier)}
              className={`px-2.5 py-1 rounded-md text-[11px] font-mono transition-colors cursor-pointer border ${
                riskFilter === tier
                  ? 'bg-slate-900 text-white font-bold border-slate-900 shadow-xs'
                  : 'bg-slate-50 hover:bg-slate-100 text-slate-700 border-slate-200'
              }`}
            >
              {tier}
            </button>
          ))}

          {/* Type Filter */}
          <span className="text-[10px] font-mono text-slate-500 font-semibold uppercase ml-2 mr-1">
            Type:
          </span>
          {(['ALL', 'furnace', 'compressor', 'column', 'heatExchanger', 'pump', 'tank', 'valve'] as const).map(
            (tp) => (
              <button
                key={tp}
                onClick={() => setTypeFilter(tp)}
                className={`px-2.5 py-1 rounded-md text-[11px] font-mono capitalize transition-colors cursor-pointer border ${
                  typeFilter === tp
                    ? 'bg-slate-900 text-white font-bold border-slate-900 shadow-xs'
                    : 'bg-slate-50 hover:bg-slate-100 text-slate-700 border-slate-200'
                }`}
              >
                {tp}
              </button>
            )
          )}
        </div>

        {/* Search */}
        <div className="flex items-center bg-slate-50 border border-slate-300 rounded-md px-2.5 py-1.5 w-56">
          <Search className="w-3.5 h-3.5 text-slate-400 mr-1.5 shrink-0" />
          <input
            type="text"
            placeholder="Filter tag or name..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            className="bg-transparent border-0 text-xs text-slate-900 placeholder-slate-400 focus:outline-none w-full font-sans"
          />
        </div>
      </div>

      {/* ── Two-Pane Layout: Equipment Catalog (Left) + Detail (Right) ── */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        {/* Left List (5 cols) */}
        <div className="lg:col-span-5 space-y-2 max-h-[820px] overflow-y-auto pr-1">
          {filteredList.map((item) => {
            const isSelected = item.id === currentItem?.id
            const tier = getRiskState(item)
            const borderAccent =
              tier === 'CRITICAL'
                ? 'border-l-red-600'
                : tier === 'HIGH'
                ? 'border-l-amber-600'
                : tier === 'MEDIUM'
                ? 'border-l-yellow-500'
                : 'border-l-emerald-500'

            return (
              <div
                key={item.id}
                onClick={() => setSelectedId(item.id)}
                className={`p-3.5 rounded-xl border border-slate-200 transition-all duration-200 ease-out cursor-pointer space-y-1.5 relative border-l-4 ${borderAccent} ${
                  isSelected
                    ? 'bg-slate-100/90 ring-1 ring-slate-300 shadow-sm -translate-y-0.5'
                    : 'bg-white hover:bg-slate-50/70 hover:border-slate-300 hover:-translate-y-0.5 hover:shadow-sm'
                }`}
              >
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <span className="font-mono font-bold text-xs text-slate-900">
                      {item.tag}
                    </span>
                    <span className="text-[11px] font-mono text-slate-500 uppercase">
                      {item.type}
                    </span>
                  </div>
                  <RiskBadge tier={tier} score={item.riskScore} />
                </div>

                <div className="text-xs font-semibold text-slate-800 font-heading">{item.name}</div>

                <div className="flex items-center justify-between text-[11px] font-mono text-slate-500 pt-1 border-t border-slate-100">
                  <span>{item.bayId}</span>
                  <StatusBadge status={item.status} />
                </div>
              </div>
            )
          })}
        </div>

        {/* Right Reusable Detail Panel (Reference Image Card Structure - Pure White, Clean Pills, Neutral Palette, Zero Orange) */}
        {currentItem && (
          <div className="lg:col-span-7 space-y-4">
            <div className="bg-white rounded-2xl border border-slate-200/90 p-6 shadow-[0_2px_16px_rgba(0,0,0,0.03)] space-y-6 font-sans">
              {/* Card Header & Breadcrumb Strip */}
              <div className="pb-5 border-b border-slate-100 space-y-3">
                <div className="flex items-center justify-between flex-wrap gap-2">
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-xs font-bold px-2.5 py-1 rounded-lg bg-slate-100 text-slate-900 border border-slate-200/80">
                      {currentItem.tag}
                    </span>
                    <span className="text-xs font-mono uppercase px-2 py-0.5 rounded bg-slate-50 text-slate-600 border border-slate-200/60">
                      {currentItem.type}
                    </span>
                    <span className="text-xs font-mono text-slate-400">
                      • {currentItem.bayId}
                    </span>
                  </div>
                  <div className="flex items-center gap-2">
                    <StatusBadge status={currentItem.status} />
                    <RiskBadge tier={getRiskState(currentItem)} score={currentItem.riskScore} />
                  </div>
                </div>

                <h2 className="text-lg font-bold text-slate-900 tracking-tight">
                  {currentItem.name}
                </h2>

                <div className="flex items-center gap-2.5 pt-1">
                  <Button
                    variant="primary"
                    size="sm"
                    className="bg-[#1E293B] hover:bg-slate-800 text-white border border-slate-800 shadow-xs"
                    onClick={() => handleAskNova(currentItem.tag)}
                  >
                    <Sparkles className="w-3.5 h-3.5 mr-1.5" />
                    Ask NOVA About {currentItem.tag}
                  </Button>
                  <Button
                    variant="outline"
                    size="sm"
                    className="border-slate-200 text-slate-700 hover:bg-slate-50 shadow-xs"
                    onClick={() => handleInspectInTwin(currentItem.id)}
                  >
                    <Layers className="w-3.5 h-3.5 mr-1.5 text-slate-600" />
                    Inspect in 3D Live Twin
                  </Button>
                </div>
              </div>

              {/* Live Telemetry KPI Sub-Cards (Reference Image Style Grid) */}
              <div className="space-y-3">
                <div className="flex items-center justify-between">
                  <h3 className="text-xs font-bold font-mono text-slate-700 uppercase tracking-wider">
                    Live Sensor Streams
                  </h3>
                  <span className="text-[11px] font-mono text-slate-400">
                    Real-time telemetry feeds
                  </span>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
                  {/* Temperature Tile */}
                  {currentItem.telemetry.temperature !== undefined && (
                    <div className="bg-slate-50/50 hover:bg-white rounded-xl border border-slate-200/80 p-3.5 transition-all duration-200 hover:shadow-xs flex flex-col justify-between">
                      <div className="flex items-center justify-between mb-2">
                        <div className="w-7 h-7 rounded-full bg-slate-100 border border-slate-200 flex items-center justify-center text-slate-700 shrink-0">
                          <Thermometer className="w-3.5 h-3.5" />
                        </div>
                        <span className="px-2 py-0.5 rounded-full text-[10px] font-mono font-semibold bg-slate-100 text-slate-700 border border-slate-200/80">
                          Live
                        </span>
                      </div>
                      <div>
                        <div className="text-[10px] font-mono font-semibold text-slate-500 uppercase tracking-wider">
                          Temperature
                        </div>
                        <div className="flex items-baseline gap-1 mt-0.5">
                          <span className="text-xl font-bold font-mono text-slate-900 tracking-tight">
                            {currentItem.telemetry.temperature.toFixed(1)}
                          </span>
                          <span className="text-xs font-mono text-slate-500">°C</span>
                        </div>
                      </div>
                      <div className="text-[10px] font-mono text-slate-400 mt-2 pt-1.5 border-t border-slate-100">
                        Design limit: 1050°C
                      </div>
                    </div>
                  )}

                  {/* Pressure Tile */}
                  {currentItem.telemetry.pressure !== undefined && (
                    <div className="bg-slate-50/50 hover:bg-white rounded-xl border border-slate-200/80 p-3.5 transition-all duration-200 hover:shadow-xs flex flex-col justify-between">
                      <div className="flex items-center justify-between mb-2">
                        <div className="w-7 h-7 rounded-full bg-slate-100 border border-slate-200 flex items-center justify-center text-slate-700 shrink-0">
                          <Gauge className="w-3.5 h-3.5" />
                        </div>
                        <span className="px-2 py-0.5 rounded-full text-[10px] font-mono font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200/60">
                          Normal
                        </span>
                      </div>
                      <div>
                        <div className="text-[10px] font-mono font-semibold text-slate-500 uppercase tracking-wider">
                          Pressure
                        </div>
                        <div className="flex items-baseline gap-1 mt-0.5">
                          <span className="text-xl font-bold font-mono text-slate-900 tracking-tight">
                            {currentItem.telemetry.pressure.toFixed(1)}
                          </span>
                          <span className="text-xs font-mono text-slate-500">bar</span>
                        </div>
                      </div>
                      <div className="text-[10px] font-mono text-slate-400 mt-2 pt-1.5 border-t border-slate-100">
                        Operating nominal
                      </div>
                    </div>
                  )}

                  {/* Flow Rate Tile */}
                  {currentItem.telemetry.flow !== undefined && (
                    <div className="bg-slate-50/50 hover:bg-white rounded-xl border border-slate-200/80 p-3.5 transition-all duration-200 hover:shadow-xs flex flex-col justify-between">
                      <div className="flex items-center justify-between mb-2">
                        <div className="w-7 h-7 rounded-full bg-slate-100 border border-slate-200 flex items-center justify-center text-slate-700 shrink-0">
                          <Wind className="w-3.5 h-3.5" />
                        </div>
                        <span className="px-2 py-0.5 rounded-full text-[10px] font-mono font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200/60">
                          Stable
                        </span>
                      </div>
                      <div>
                        <div className="text-[10px] font-mono font-semibold text-slate-500 uppercase tracking-wider">
                          Flow Rate
                        </div>
                        <div className="flex items-baseline gap-1 mt-0.5">
                          <span className="text-xl font-bold font-mono text-slate-900 tracking-tight">
                            {currentItem.telemetry.flow.toFixed(1)}
                          </span>
                          <span className="text-xs font-mono text-slate-500">m³/h</span>
                        </div>
                      </div>
                      <div className="text-[10px] font-mono text-slate-400 mt-2 pt-1.5 border-t border-slate-100">
                        Mass balance verified
                      </div>
                    </div>
                  )}

                  {/* Vibration Tile */}
                  {currentItem.telemetry.vibration !== undefined && (
                    <div className="bg-slate-50/50 hover:bg-white rounded-xl border border-slate-200/80 p-3.5 transition-all duration-200 hover:shadow-xs flex flex-col justify-between">
                      <div className="flex items-center justify-between mb-2">
                        <div className="w-7 h-7 rounded-full bg-slate-100 border border-slate-200 flex items-center justify-center text-slate-700 shrink-0">
                          <Activity className="w-3.5 h-3.5" />
                        </div>
                        <span className={`px-2 py-0.5 rounded-full text-[10px] font-mono font-semibold ${
                          currentItem.telemetry.vibration > 4.5
                            ? 'bg-amber-50 text-amber-800 border border-amber-200'
                            : 'bg-slate-100 text-slate-700 border border-slate-200'
                        }`}>
                          {currentItem.telemetry.vibration > 4.5 ? 'Elevated' : 'Baseline'}
                        </span>
                      </div>
                      <div>
                        <div className="text-[10px] font-mono font-semibold text-slate-500 uppercase tracking-wider">
                          Vibration
                        </div>
                        <div className="flex items-baseline gap-1 mt-0.5">
                          <span className="text-xl font-bold font-mono text-slate-900 tracking-tight">
                            {currentItem.telemetry.vibration.toFixed(2)}
                          </span>
                          <span className="text-xs font-mono text-slate-500">mm/s</span>
                        </div>
                      </div>
                      <div className="text-[10px] font-mono text-slate-400 mt-2 pt-1.5 border-t border-slate-100">
                        ISO 10816 Class II
                      </div>
                    </div>
                  )}

                  {/* Gas Concentration Tile */}
                  {currentItem.telemetry.gasConcentration !== undefined && (
                    <div className="bg-slate-50/50 hover:bg-white rounded-xl border border-slate-200/80 p-3.5 transition-all duration-200 hover:shadow-xs flex flex-col justify-between">
                      <div className="flex items-center justify-between mb-2">
                        <div className="w-7 h-7 rounded-full bg-slate-100 border border-slate-200 flex items-center justify-center text-slate-700 shrink-0">
                          <Shield className="w-3.5 h-3.5" />
                        </div>
                        <span className={`px-2 py-0.5 rounded-full text-[10px] font-mono font-semibold ${
                          currentItem.telemetry.gasConcentration > 20
                            ? 'bg-red-50 text-red-700 border border-red-200'
                            : 'bg-emerald-50 text-emerald-700 border border-emerald-200/60'
                        }`}>
                          {currentItem.telemetry.gasConcentration > 20 ? 'Warning' : 'Safe'}
                        </span>
                      </div>
                      <div>
                        <div className="text-[10px] font-mono font-semibold text-slate-500 uppercase tracking-wider">
                          Gas (LEL)
                        </div>
                        <div className="flex items-baseline gap-1 mt-0.5">
                          <span className="text-xl font-bold font-mono text-slate-900 tracking-tight">
                            {currentItem.telemetry.gasConcentration.toFixed(1)}
                          </span>
                          <span className="text-xs font-mono text-slate-500">%</span>
                        </div>
                      </div>
                      <div className="text-[10px] font-mono text-slate-400 mt-2 pt-1.5 border-t border-slate-100">
                        Combustible detector
                      </div>
                    </div>
                  )}
                </div>
              </div>

              {/* Sparkline Trend (Neutral Slate Card) */}
              {currentItem.trend && currentItem.trend.length > 0 && (
                <div className="space-y-2 pt-2 border-t border-slate-100">
                  <div className="flex items-center justify-between">
                    <h3 className="text-xs font-bold font-mono text-slate-700 uppercase tracking-wider">
                      Operating Trend (Last 60 Minutes)
                    </h3>
                    <span className="text-[11px] font-mono text-slate-400">1s telemetry frequency</span>
                  </div>
                  <div className="bg-slate-50/50 p-4 rounded-xl border border-slate-200/80">
                    <TelemetrySparkline
                      data={currentItem.trend}
                      color={getRiskState(currentItem) === 'CRITICAL' ? '#DC2626' : '#2563EB'}
                      height={56}
                    />
                  </div>
                </div>
              )}

              {/* Technical Specifications (Structured Reference Grid) */}
              {currentItem.specs && Object.keys(currentItem.specs).length > 0 && (
                <div className="space-y-2.5 pt-2 border-t border-slate-100">
                  <h3 className="text-xs font-bold font-mono text-slate-700 uppercase tracking-wider">
                    Design & Operating Specifications
                  </h3>
                  <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5 text-xs font-sans">
                    {Object.entries(currentItem.specs).map(([k, v]) => (
                      <div key={k} className="p-3 rounded-xl bg-slate-50/50 border border-slate-200/80">
                        <span className="text-slate-400 block text-[10px] font-mono uppercase tracking-wider">{k}</span>
                        <span className="font-bold text-slate-800 font-mono text-xs mt-0.5 block">{v}</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Upstream & Downstream Process Topology */}
              <div className="space-y-2.5 pt-2 border-t border-slate-100">
                <h3 className="text-xs font-bold font-mono text-slate-700 uppercase tracking-wider">
                  Process Topology Connections
                </h3>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
                  <div className="p-3.5 rounded-xl bg-slate-50/50 border border-slate-200/80">
                    <span className="text-[11px] font-mono text-slate-500 font-semibold block mb-2">Upstream Feeds</span>
                    <div className="flex flex-wrap gap-1.5">
                      {currentItem.relatedEquipmentIds.upstream.map((up) => (
                        <button
                          key={up}
                          onClick={() => setSelectedId(up)}
                          className="px-2.5 py-1 rounded-lg bg-white text-slate-800 font-mono text-xs font-semibold border border-slate-200 hover:border-slate-400 hover:bg-slate-100 transition-colors cursor-pointer shadow-2xs"
                        >
                          {up}
                        </button>
                      ))}
                      {currentItem.relatedEquipmentIds.upstream.length === 0 && (
                        <span className="text-slate-400 italic text-xs">None (Feed Header)</span>
                      )}
                    </div>
                  </div>

                  <div className="p-3.5 rounded-xl bg-slate-50/50 border border-slate-200/80">
                    <span className="text-[11px] font-mono text-slate-500 font-semibold block mb-2">Downstream Receivers</span>
                    <div className="flex flex-wrap gap-1.5">
                      {currentItem.relatedEquipmentIds.downstream.map((down) => (
                        <button
                          key={down}
                          onClick={() => setSelectedId(down)}
                          className="px-2.5 py-1 rounded-lg bg-white text-slate-800 font-mono text-xs font-semibold border border-slate-200 hover:border-slate-400 hover:bg-slate-100 transition-colors cursor-pointer shadow-2xs"
                        >
                          {down}
                        </button>
                      ))}
                      {currentItem.relatedEquipmentIds.downstream.length === 0 && (
                        <span className="text-slate-400 italic text-xs">None (Export Header)</span>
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
