import React from 'react'

export interface MetricCardProps {
  label: string
  value: string | number
  unit?: string
  trendDelta?: string
  trendDirection?: 'up' | 'down' | 'neutral'
  status?: 'normal' | 'warning' | 'critical'
  variant?: 'navy' | 'teal' | 'gray' | 'gold' | 'default'
  icon?: React.ReactNode
  subtext?: string
  className?: string
  onClick?: () => void
}

/**
 * Uniform Black KPI Card used across all top-row summary cards for
 * complete visual consistency across every page.
 */
export const MetricCard: React.FC<MetricCardProps> = ({
  label,
  value,
  unit,
  trendDelta,
  icon,
  subtext,
  className = '',
  onClick,
}) => {
  const bars = [42, 74, 58, 92, 50]

  return (
    <div
      onClick={onClick}
      className={`nv-dark-card text-white rounded-[22px] p-5 transition-all duration-200 flex flex-col justify-between ${
        onClick ? 'cursor-pointer hover:-translate-y-0.5 hover:shadow-[0_22px_40px_-18px_rgba(0,0,0,0.65)]' : ''
      } ${className}`}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <span className="block text-[10px] tracking-[0.12em] uppercase font-medium text-zinc-400">
            {label}
          </span>
          <div className="flex items-baseline gap-1.5 mt-2">
            <span className="text-[28px] font-serif leading-none tracking-tight text-white nv-tabular">
              {value}
            </span>
            {unit && (
              <span className="text-[11px] font-mono text-zinc-400">
                {unit}
              </span>
            )}
          </div>
        </div>

        <div className="flex flex-col items-end gap-2 shrink-0">
          {icon ? (
            <div className="w-8 h-8 rounded-full flex items-center justify-center bg-white/10 text-white border border-white/10">
              {icon}
            </div>
          ) : (
            <div className="flex items-end gap-[3px] h-7 opacity-80" aria-hidden="true">
              {bars.map((h, i) => (
                <span
                  key={i}
                  className={`w-[3px] rounded-full ${
                    i === 3 ? 'bg-white' : 'bg-white/25'
                  }`}
                  style={{ height: `${h}%` }}
                />
              ))}
            </div>
          )}
        </div>
      </div>

      {(subtext || trendDelta) && (
        <div className="flex items-center justify-between gap-2 mt-4 pt-3 border-t border-white/10 text-[11px]">
          {trendDelta && (
            <span className="font-mono font-medium nv-tabular text-zinc-200">
              {trendDelta}
            </span>
          )}
          {subtext && (
            <span className={`text-zinc-400 truncate ${trendDelta ? 'ml-auto' : ''}`}>
              {subtext}
            </span>
          )}
        </div>
      )}
    </div>
  )
}

export const StatCard = MetricCard
