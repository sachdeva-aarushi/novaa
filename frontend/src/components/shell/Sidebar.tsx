import React, { useState, useEffect, useRef } from 'react'
import { NavLink, useLocation } from 'react-router-dom'
import {
  Menu,
  X,
  LayoutDashboard,
  Layers,
  AlertTriangle,
  Activity,
  Cpu,
  History,
  Sparkles,
} from 'lucide-react'
import { useRealtimeStore } from '../../stores/useRealtimeStore'

export const Sidebar: React.FC = () => {
  const [open, setOpen] = useState(false)
  const menuRef = useRef<HTMLDivElement>(null)
  const { pathname } = useLocation()
  const alerts = useRealtimeStore((s) => s.alerts)
  const toggleCopilot = useRealtimeStore((s) => s.toggleCopilot)

  const criticalCount = alerts.filter(
    (a) => a.severity === 'critical' && a.status !== 'RESOLVED'
  ).length

  useEffect(() => {
    setOpen(false)
  }, [pathname])

  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) {
        setOpen(false)
      }
    }
    const handleEsc = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false)
    }
    if (open) {
      document.addEventListener('mousedown', handleClickOutside)
      document.addEventListener('keydown', handleEsc)
    }
    return () => {
      document.removeEventListener('mousedown', handleClickOutside)
      document.removeEventListener('keydown', handleEsc)
    }
  }, [open])

  const navItems = [
    { label: 'Command Center', path: '/command-center', icon: LayoutDashboard },
    { label: 'Digital Twin', path: '/digital-twin', icon: Layers },
    {
      label: 'Alerts & Cases',
      path: '/alerts',
      icon: AlertTriangle,
      badge: criticalCount > 0 ? criticalCount : undefined,
    },
    { label: 'Risk Analytics', path: '/analytics', icon: Activity },
    { label: 'Equipment', path: '/equipment', icon: Cpu },
    { label: 'History & Audit', path: '/history', icon: History },
  ]

  return (
    <div ref={menuRef} className="fixed top-4 left-4 z-50 select-none">
      {/* Floating Hamburger / Close Trigger */}
      <button
        type="button"
        onClick={() => setOpen((prev) => !prev)}
        aria-label={open ? 'Close navigation menu' : 'Open navigation menu'}
        aria-expanded={open}
        className="w-11 h-11 rounded-2xl bg-[#111113] text-white border border-white/10 shadow-[0_14px_30px_-10px_rgba(0,0,0,0.45)] flex items-center justify-center hover:bg-zinc-800 transition-colors cursor-pointer relative"
      >
        {open ? (
          <X className="w-[18px] h-[18px]" strokeWidth={1.75} />
        ) : (
          <Menu className="w-[18px] h-[18px]" strokeWidth={1.75} />
        )}
        {!open && criticalCount > 0 && (
          <span className="absolute top-2 right-2 w-2 h-2 rounded-full bg-white ring-2 ring-[#111113]" />
        )}
      </button>

      {/* Floating Dark Rounded Menu Panel (Reference Image 2 Style) */}
      {open && (
        <nav
          aria-label="Primary navigation"
          className="mt-3 w-[252px] rounded-[24px] bg-[#141416]/95 backdrop-blur-xl border border-white/10 shadow-[0_24px_56px_-16px_rgba(0,0,0,0.55)] p-3 space-y-1"
        >
          {navItems.map((item) => {
            const Icon = item.icon
            return (
              <NavLink
                key={item.path}
                to={item.path}
                className={({ isActive }) =>
                  `flex items-center gap-3 px-4 py-3 rounded-[16px] text-[13.5px] transition-all duration-150 ${
                    isActive
                      ? 'bg-white text-zinc-950 font-medium shadow-sm'
                      : 'text-zinc-200 hover:bg-white/[0.08] hover:text-white'
                  }`
                }
              >
                <Icon className="w-[17px] h-[17px] shrink-0" strokeWidth={1.75} />
                <span className="flex-1 truncate">{item.label}</span>
                {item.badge !== undefined && (
                  <span className="px-2 py-0.5 rounded-full text-[10px] font-mono font-semibold bg-white/15 text-current">
                    {item.badge}
                  </span>
                )}
              </NavLink>
            )
          })}

          <button
            type="button"
            onClick={() => {
              setOpen(false)
              toggleCopilot()
            }}
            className="w-full flex items-center gap-3 px-4 py-3 rounded-[16px] text-[13.5px] text-zinc-200 hover:bg-white/[0.08] hover:text-white transition-all duration-150 cursor-pointer"
          >
            <Sparkles className="w-[17px] h-[17px] shrink-0" strokeWidth={1.75} />
            <span className="flex-1 text-left truncate">Talk to NOVA</span>
          </button>
        </nav>
      )}
    </div>
  )
}
