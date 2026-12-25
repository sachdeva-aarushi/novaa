import type { PipelineStage } from '../types/api'

const STAGES: { key: PipelineStage | 'overview'; label: string }[] = [
  { key: 'overview', label: 'Overview' },
  { key: 'signals', label: 'Signals' },
  { key: 'retrieval', label: 'Retrieval' },
  { key: 'voice', label: 'Voice' },
  { key: 'confirm', label: 'Confirm' },
  { key: 'audit', label: 'Audit' },
  { key: 'memory', label: 'Memory' },
]

interface CaseStepperNavProps {
  currentStage: PipelineStage | null
  reachedStages: Set<PipelineStage | 'overview'>
}

export function CaseStepperNav({
  currentStage,
  reachedStages,
}: CaseStepperNavProps) {
  return (
    <nav
      className="nv-glass rounded-full px-3 py-2 flex flex-wrap gap-1.5 w-fit"
      aria-label="Case pipeline steps"
    >
      {STAGES.map(({ key, label }) => {
        const isActive = key === currentStage
        const isReached = reachedStages.has(key)
        const isDisabled = !isReached && !isActive

        return (
          <button
            key={key}
            type="button"
            disabled={isDisabled}
            aria-current={isActive ? 'step' : undefined}
            className={[
              'px-3.5 py-1.5 text-xs rounded-full transition-all',
              isActive
                ? 'bg-zinc-950 text-white font-medium'
                : 'text-zinc-600 hover:text-zinc-950 hover:bg-zinc-900/[0.06]',
              isDisabled ? 'opacity-35 pointer-events-none' : 'cursor-pointer',
            ]
              .filter(Boolean)
              .join(' ')}
          >
            {label}
          </button>
        )
      })}
    </nav>
  )
}
