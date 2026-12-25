import React from 'react'

interface CardProps extends React.HTMLAttributes<HTMLDivElement> {
  variant?: 'default' | 'subtle' | 'accent' | 'critical' | 'dark'
  hoverEffect?: boolean
}

export const Card: React.FC<CardProps> = ({
  children,
  className = '',
  variant = 'default',
  hoverEffect = false,
  ...props
}) => {
  let variantClasses = 'nv-glass text-zinc-900'
  if (variant === 'subtle') variantClasses = 'bg-zinc-100/75 border border-zinc-900/[0.06] text-zinc-900'
  if (variant === 'accent') variantClasses = 'nv-glass-strong text-zinc-900'
  if (variant === 'critical') variantClasses = 'nv-dark-card text-white'
  if (variant === 'dark') variantClasses = 'nv-dark-card text-white'

  return (
    <div
      className={`rounded-[24px] p-6 transition-all duration-200 ${variantClasses} ${
        hoverEffect ? 'hover:border-zinc-900/20 hover:shadow-[0_18px_36px_-18px_rgba(0,0,0,0.18)]' : ''
      } ${className}`}
      {...props}
    >
      {children}
    </div>
  )
}

export const CardHeader: React.FC<{
  title: React.ReactNode
  subtitle?: React.ReactNode
  action?: React.ReactNode
  className?: string
}> = ({ title, subtitle, action, className = '' }) => (
  <div className={`flex items-start justify-between pb-4 border-b border-zinc-900/[0.06] mb-4 ${className}`}>
    <div>
      <h3 className="text-[15px] font-normal text-zinc-950 tracking-tight font-serif">{title}</h3>
      {subtitle && <p className="text-[11px] text-zinc-500 mt-0.5">{subtitle}</p>}
    </div>
    {action && <div>{action}</div>}
  </div>
)
