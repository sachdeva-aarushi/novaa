import React from 'react'
import { AlertTriangle, RotateCcw } from 'lucide-react'

interface CanvasErrorBoundaryProps {
  label?: string
  children: React.ReactNode
}

interface CanvasErrorBoundaryState {
  hasError: boolean
  message: string
}

export class CanvasErrorBoundary extends React.Component<
  CanvasErrorBoundaryProps,
  CanvasErrorBoundaryState
> {
  constructor(props: CanvasErrorBoundaryProps) {
    super(props)
    this.state = { hasError: false, message: '' }
  }

  static getDerivedStateFromError(error: unknown): CanvasErrorBoundaryState {
    return {
      hasError: true,
      message: error instanceof Error ? error.message : String(error),
    }
  }

  componentDidCatch(error: unknown): void {
    console.error('3D Canvas render error:', error)
  }

  handleRetry = () => {
    this.setState({ hasError: false, message: '' })
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="w-full h-full min-h-[180px] flex flex-col items-center justify-center gap-3 p-6 text-center bg-zinc-100 text-zinc-700 rounded-[20px] border border-zinc-200">
          <div className="w-9 h-9 rounded-full bg-zinc-950 text-white flex items-center justify-center">
            <AlertTriangle className="w-4 h-4" />
          </div>
          <div className="space-y-1 max-w-sm">
            <p className="text-xs font-semibold text-zinc-950">
              {this.props.label || '3D visualization unavailable'}
            </p>
            <p className="text-[11px] text-zinc-500 font-mono truncate">
              {this.state.message || 'WebGL context could not be initialized.'}
            </p>
          </div>
          <button
            type="button"
            onClick={this.handleRetry}
            className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-full bg-zinc-950 text-white text-xs font-medium hover:bg-zinc-800 transition-colors cursor-pointer"
          >
            <RotateCcw className="w-3.5 h-3.5" />
            Retry
          </button>
        </div>
      )
    }

    return this.props.children
  }
}

export default CanvasErrorBoundary
