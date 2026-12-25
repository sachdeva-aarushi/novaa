import React from 'react'
import {
  createBrowserRouter,
  RouterProvider,
  Outlet,
  useParams,
} from 'react-router-dom'
import { AppShell } from './components/shell/AppShell'
import { CommandCenterPage } from './pages/CommandCenterPage'
import { DigitalTwinPage } from './pages/DigitalTwinPage'
import { AlertsPage } from './pages/AlertsPage'
import { AnalyticsPage } from './pages/AnalyticsPage'
import { EquipmentPage } from './pages/EquipmentPage'
import { HistoryPage } from './pages/HistoryPage'
import { TalkToNovaPage } from './pages/TalkToNovaPage'
import { CanvasErrorBoundary } from './components/common/CanvasErrorBoundary'
import RiskOverview from './pages/RiskOverview'
import { CaseStepperNav } from './components/CaseStepperNav'
import { useCaseStore } from './store/useCaseStore'
import { useSessionSocket } from './ws/useSessionSocket'
import type { PipelineStage } from './types/api'
import { PermitReviewModal } from './components/copilot/PermitReviewModal'
import { NovaAlertCard } from './components/copilot/NovaAlertCard'

// ── Demo Control Placeholder ─────────────────────────────────────────── //

function DemoControl() {
  return (
    <div className="nova-shell min-h-screen p-8 flex items-center justify-center">
      <div className="nv-glass-strong rounded-[28px] p-8 max-w-md w-full space-y-2">
        <div className="text-[10px] font-mono uppercase tracking-[0.1em] text-zinc-500">
          Simulation
        </div>
        <h2 className="text-2xl font-normal text-zinc-950">Demo Control Panel</h2>
        <p className="text-xs text-zinc-500">Pipeline trigger suite</p>
      </div>
    </div>
  )
}

// ── Stage placeholder factory ─────────────────────────────────────────── //

function StagePlaceholder({ stage }: { stage: PipelineStage }) {
  return (
    <div className="nv-glass rounded-[22px] p-6 text-zinc-600 text-xs">
      <span className="font-mono text-zinc-950 font-semibold uppercase">{stage}</span> panel — in session
    </div>
  )
}

// ── CaseLayout ────────────────────────────────────────────────────────── //

const ORDERED_STAGES: Array<PipelineStage | 'overview'> = [
  'overview',
  'signals',
  'retrieval',
  'voice',
  'confirm',
  'audit',
  'memory',
]

function CaseLayout() {
  const { id: caseId = '' } = useParams<{ id: string }>()
  const currentStage = useCaseStore((s) => s.currentStage)

  useSessionSocket(caseId)

  const reachedStages = React.useMemo<Set<PipelineStage | 'overview'>>(() => {
    const reached = new Set<PipelineStage | 'overview'>(['overview'])
    if (currentStage === null) return reached
    for (const stage of ORDERED_STAGES) {
      reached.add(stage)
      if (stage === currentStage) break
    }
    return reached
  }, [currentStage])

  return (
    <div className="nova-shell flex flex-col min-h-screen p-6 gap-4">
      <CaseStepperNav currentStage={currentStage} reachedStages={reachedStages} />
      <main className="flex-1">
        <Outlet />
      </main>
    </div>
  )
}

// ── Router ────────────────────────────────────────────────────────────── //

const router = createBrowserRouter([
  {
    path: '/',
    element: <RiskOverview />,
  },
  {
    path: '/overview',
    element: <RiskOverview />,
  },
  {
    element: <AppShell />,
    children: [
      { path: 'command-center', element: <CommandCenterPage /> },
      { path: 'app', element: <CommandCenterPage /> },
      { path: 'simulation', element: <CommandCenterPage /> },
      { path: 'digital-twin', element: <CanvasErrorBoundary label="Digital Twin 3D view unavailable"><DigitalTwinPage /></CanvasErrorBoundary> },
      { path: 'alerts', element: <AlertsPage /> },
      { path: 'alerts/:id', element: <AlertsPage /> },
      { path: 'analytics', element: <AnalyticsPage /> },
      { path: 'equipment', element: <EquipmentPage /> },
      { path: 'equipment/:id', element: <EquipmentPage /> },
      { path: 'history', element: <HistoryPage /> },
      { path: 'history/:id', element: <HistoryPage /> },
      { path: 'talk', element: <TalkToNovaPage /> },
      { path: 'copilot', element: <TalkToNovaPage /> },
    ],
  },
  {
    path: '/twin',
    element: <CanvasErrorBoundary label="Digital Twin 3D view unavailable"><DigitalTwinPage /></CanvasErrorBoundary>,
  },
  {
    path: '/demo',
    element: <DemoControl />,
  },
  {
    path: '/case/:id',
    element: <CaseLayout />,
    children: [
      { path: 'signals', element: <StagePlaceholder stage="signals" /> },
      { path: 'retrieval', element: <StagePlaceholder stage="retrieval" /> },
      { path: 'voice', element: <StagePlaceholder stage="voice" /> },
      { path: 'confirm', element: <StagePlaceholder stage="confirm" /> },
      { path: 'audit', element: <StagePlaceholder stage="audit" /> },
      { path: 'memory', element: <StagePlaceholder stage="memory" /> },
    ],
  },
])

// ── ErrorBoundary ─────────────────────────────────────────────────────── //

interface ErrorBoundaryState {
  hasError: boolean
  message: string
}

class ErrorBoundary extends React.Component<
  React.PropsWithChildren,
  ErrorBoundaryState
> {
  constructor(props: React.PropsWithChildren) {
    super(props)
    this.state = { hasError: false, message: '' }
  }

  static getDerivedStateFromError(error: unknown): ErrorBoundaryState {
    return {
      hasError: true,
      message: error instanceof Error ? error.message : String(error),
    }
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="nova-shell min-h-screen p-8 flex items-center justify-center">
          <div className="nv-dark-card rounded-[26px] p-8 max-w-lg w-full space-y-3">
            <h1 className="text-2xl font-normal text-white">Something went wrong</h1>
            <pre className="text-xs font-mono text-zinc-300 whitespace-pre-wrap">
              {this.state.message}
            </pre>
          </div>
        </div>
      )
    }
    return this.props.children
  }
}

// ── App root ──────────────────────────────────────────────────────────── //

export default function App() {
  return (
    <ErrorBoundary>
      {/* Global Nova Brain Overlays — float above all pages */}
      <PermitReviewModal />
      <NovaAlertCard />
      <RouterProvider router={router} />
    </ErrorBoundary>
  )
}
