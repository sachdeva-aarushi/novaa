import React from 'react'
import { NavLink, Link } from 'react-router-dom'
import {
  LayoutDashboard,
  Layers,
  AlertTriangle,
  Activity,
  Cpu,
  History,
  ExternalLink,
} from 'lucide-react'
import { useRealtimeStore } from '../../stores/useRealtimeStore'

export const Sidebar: React.FC = () => {
  const alerts = useRealtimeStore((s) => s.alerts)
  const criticalCount = alerts.filter((a) => a.severity === 'critical' && a.status !== 'RESOLVED').length

  const navItems = [
    { label: 'Command Center', path: '/command-center', icon: LayoutDashboard },
    { label: '3D Digital Twin', path: '/digital-twin', icon: Layers },
    {
      label: 'Alerts & Incidents',
      path: '/alerts',
      icon: AlertTriangle,
      badge: criticalCount > 0 ? criticalCount : undefined,
    },
    { label: 'Risk Analytics', path: '/analytics', icon: Activity },
    { label: 'Equipment Explorer', path: '/equipment', icon: Cpu },
    { label: 'Historical Intelligence', path: '/history', icon: History },
  ]

  return (
    <aside className="group/sidebar absolute top-0 bottom-0 left-0 z-40 w-16 hover:w-60 bg-white border-r border-slate-200 flex flex-col justify-between select-none transition-all duration-300 ease-in-out overflow-hidden shadow-xs hover:shadow-2xl">
      <div>
        {/* Brand Header */}
        <Link
          to="/"
          title="Return to NOVA Homepage"
          className="h-14 px-3 flex items-center gap-3 border-b border-slate-200 bg-slate-50/50 hover:bg-slate-100 transition-colors cursor-pointer overflow-hidden"
        >
          <div className="w-10 h-10 rounded-lg bg-[#1E293B] flex items-center justify-center text-white font-heading text-base shrink-0 shadow-xs">
            N
          </div>
          <div className="whitespace-nowrap opacity-0 group-hover/sidebar:opacity-100 transition-opacity duration-200">
            <div className="flex items-center gap-1.5">
              <span className="font-heading text-slate-900 tracking-tight text-sm">NOVA</span>
              <span className="text-[10px] font-mono font-bold px-1.5 py-0.2 rounded bg-slate-100 text-slate-700 border border-slate-200">
                v2.4
              </span>
            </div>
            <p className="text-[10px] font-subheading tracking-wider text-slate-400 leading-none uppercase">
              OPERATOR INTELLIGENCE
            </p>
          </div>
        </Link>

        {/* Navigation Links */}
        <nav className="p-2.5 space-y-1">
          <div className="px-2 py-1 text-[10px] font-subheading uppercase tracking-wider text-slate-400 font-semibold whitespace-nowrap opacity-0 group-hover/sidebar:opacity-100 transition-opacity duration-200">
            Plant Operations
          </div>
          {navItems.map((item) => {
            const Icon = item.icon
            return (
              <NavLink
                key={item.path}
                to={item.path}
                title={item.label}
                className={({ isActive }) =>
                  `flex items-center h-10 px-2 rounded-xl text-xs font-medium transition-all duration-200 relative ${
                    isActive
                      ? 'bg-orange-50 text-orange-900 font-bold border border-orange-200 shadow-xs'
                      : 'text-slate-600 hover:text-slate-900 hover:bg-slate-100/70 border border-transparent'
                  }`
                }
              >
                <div className="w-7 h-7 flex items-center justify-center shrink-0">
                  <Icon className="w-4 h-4" />
                </div>
                <div className="flex-1 flex items-center justify-between ml-2 whitespace-nowrap overflow-hidden opacity-0 group-hover/sidebar:opacity-100 transition-opacity duration-200">
                  <span className="font-sans font-medium">{item.label}</span>
                  {item.badge !== undefined && (
                    <span className="px-1.5 py-0.5 rounded-full text-[10px] font-mono font-bold bg-red-100 text-red-700 border border-red-200">
                      {item.badge}
                    </span>
                  )}
                </div>
                {/* Collapsed active badge dot */}
                {item.badge !== undefined && (
                  <span className="absolute top-2 left-7 w-2 h-2 rounded-full bg-red-500 group-hover/sidebar:hidden" />
                )}
              </NavLink>
            )
          })}
        </nav>
      </div>

      {/* Footer / Homepage Link & Plant Status */}
      <div className="p-2.5 border-t border-slate-200 bg-slate-50/50 space-y-2 overflow-hidden">
        <NavLink
          to="/"
          title="Homepage & Overview"
          className="flex items-center h-9 px-2 rounded-xl text-xs text-slate-600 hover:text-slate-900 hover:bg-slate-100 font-medium transition-colors border border-dashed border-slate-300"
        >
          <div className="w-7 h-7 flex items-center justify-center shrink-0">
            <ExternalLink className="w-3.5 h-3.5 text-slate-400" />
          </div>
          <span className="ml-2 font-sans whitespace-nowrap opacity-0 group-hover/sidebar:opacity-100 transition-opacity duration-200">
            Homepage & Overview
          </span>
        </NavLink>

        <div className="p-2 rounded-xl bg-white border border-slate-200 text-xs flex items-center justify-between shadow-2xs h-9">
          <div className="flex items-center gap-2">
            <span className="w-2.5 h-2.5 rounded-full bg-emerald-500 shrink-0 ml-1" />
            <span className="font-mono text-[11px] font-semibold text-slate-700 whitespace-nowrap opacity-0 group-hover/sidebar:opacity-100 transition-opacity duration-200">
              Bay 1–6 Online
            </span>
          </div>
          <span className="text-[10px] font-mono text-slate-400 whitespace-nowrap opacity-0 group-hover/sidebar:opacity-100 transition-opacity duration-200">
            100%
          </span>
        </div>
      </div>
    </aside>
  )
}
