import React from 'react'

interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: 'primary' | 'secondary' | 'outline' | 'danger' | 'ghost' | 'nova'
  size?: 'sm' | 'md' | 'lg'
  icon?: React.ReactNode
}

export const Button: React.FC<ButtonProps> = ({
  children,
  variant = 'secondary',
  size = 'md',
  icon,
  className = '',
  disabled,
  ...props
}) => {
  const sizeClasses = {
    sm: 'px-3 py-1.5 text-xs gap-1.5',
    md: 'px-4 py-2 text-xs gap-2',
    lg: 'px-5 py-2.5 text-sm gap-2.5',
  }

  const variantClasses = {
    primary:
      'bg-zinc-950 hover:bg-zinc-800 text-white font-medium border border-zinc-950 shadow-[0_8px_18px_-10px_rgba(0,0,0,0.45)] active:translate-y-px',
    secondary:
      'bg-zinc-100 hover:bg-zinc-200 text-zinc-900 font-medium border border-zinc-200',
    outline:
      'bg-white hover:bg-zinc-50 text-zinc-800 font-medium border border-zinc-300',
    danger:
      'bg-zinc-950 hover:bg-zinc-800 text-white font-semibold border border-zinc-950 ring-1 ring-zinc-950/20',
    ghost:
      'bg-transparent hover:bg-zinc-900/[0.06] text-zinc-600 hover:text-zinc-950 font-medium',
    nova:
      'bg-zinc-950 hover:bg-zinc-800 text-white font-medium border border-zinc-950 shadow-[0_8px_18px_-10px_rgba(0,0,0,0.45)] active:translate-y-px',
  }

  return (
    <button
      disabled={disabled}
      className={`inline-flex items-center justify-center rounded-full font-sans transition-all duration-150 cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed ${
        sizeClasses[size]
      } ${variantClasses[variant]} ${className}`}
      {...props}
    >
      {icon && <span className="shrink-0">{icon}</span>}
      {children}
    </button>
  )
}
