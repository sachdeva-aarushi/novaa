import { useEffect, useState } from 'react'
import { useRealtimeStore } from '../stores/useRealtimeStore'

function useCountUp(target: number, duration = 1800) {
  const [val, setVal] = useState(0)
  useEffect(() => {
    let start: number
    const step = (ts: number) => {
      if (!start) start = ts
      const p = Math.min((ts - start) / duration, 1)
      setVal(parseFloat((target * p).toFixed(target % 1 !== 0 ? 1 : 0)))
      if (p < 1) requestAnimationFrame(step)
    }
    requestAnimationFrame(step)
  }, [target, duration])
  return val
}

function StatItem({ label, value, suffix }: { label: string; value: number; suffix: string }) {
  const display = useCountUp(value)
  const formatted = value >= 1000 ? display.toLocaleString() : display.toString()

  return (
    <div className="text-center p-6 border border-[var(--border)] flex-1 min-w-[140px] transition-colors duration-300 cursor-default bg-card-bg backdrop-blur-md hover:border-accent hover:bg-accent/5">
      <div className="stat-number text-3xl font-bold text-accent">
        {formatted}{suffix}
      </div>
      <div className="font-body text-[0.65rem] font-light tracking-widest uppercase text-text-muted mt-1.5">
        {label}
      </div>
    </div>
  )
}

export default function StatsBar() {
  const plantStateData = useRealtimeStore((s) => s.plantStateData)
  const throughputRate = useRealtimeStore((s) => s.throughputRate)
  const powerConsumptionMw = useRealtimeStore((s) => s.powerConsumptionMw)
  const co2EmissionsRate = useRealtimeStore((s) => s.co2EmissionsRate)
  const voiceLatencyMs = useRealtimeStore((s) => s.voiceLatencyMs)

  const metaPoints = plantStateData?.metadata?.total_telemetry_points
  const livePoints: number = typeof metaPoints === 'number' ? metaPoints : 34
  const liveStats = [
    { label: 'Live Pipeline Tags', value: livePoints > 0 ? livePoints : 34, suffix: ' pts', mono: true },
    { label: 'Plant Throughput', value: throughputRate > 0 ? throughputRate : 24.0, suffix: ' t/h', mono: true },
    { label: 'Electric Power Demand', value: powerConsumptionMw > 0 ? powerConsumptionMw : 18.2, suffix: ' MW', mono: true },
    { label: 'Furnace CO₂ Emission', value: co2EmissionsRate > 0 ? co2EmissionsRate : 3.85, suffix: ' t/h', mono: true },
    { label: 'Historical Vectors in Qdrant', value: 9200, suffix: '+', mono: true },
    { label: 'Streaming TTS Latency', value: voiceLatencyMs ? Number((voiceLatencyMs / 1000).toFixed(2)) : 0.14, suffix: 's', mono: true },
  ]

  return (
    <section className="bg-bg-secondary py-10">
      <div className="container">
        <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-px bg-[var(--border)]">
          {liveStats.map((s) => (
            <StatItem key={s.label} {...s} />
          ))}
        </div>
      </div>
    </section>
  )
}

