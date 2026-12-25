import React, { useEffect, useRef } from 'react'

/**
 * Interactive 3D perspective wireframe wave grid rendered on HTML5 Canvas.
 * Lightweight (no WebGL context overhead), cursor-reactive with smooth damping,
 * and respects prefers-reduced-motion.
 */
export const NovaWaveGrid: React.FC = () => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null)

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    if (!ctx) return

    const reducedMotionQuery = window.matchMedia('(prefers-reduced-motion: reduce)')
    let prefersReduced = reducedMotionQuery.matches

    const onMotionChange = (e: MediaQueryListEvent) => {
      prefersReduced = e.matches
    }
    reducedMotionQuery.addEventListener('change', onMotionChange)

    let width = 0
    let height = 0
    let dpr = 1

    const resize = () => {
      dpr = Math.min(window.devicePixelRatio || 1, 2)
      width = window.innerWidth
      height = window.innerHeight
      canvas.width = Math.floor(width * dpr)
      canvas.height = Math.floor(height * dpr)
      canvas.style.width = `${width}px`
      canvas.style.height = `${height}px`
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    }

    resize()
    window.addEventListener('resize', resize)

    // Normalized cursor coordinates (-1..1), smoothly damped
    const targetMouse = { x: 0, y: 0.25 }
    const mouse = { x: 0, y: 0.25 }

    const handlePointerMove = (e: PointerEvent) => {
      targetMouse.x = (e.clientX / Math.max(1, width)) * 2 - 1
      targetMouse.y = (e.clientY / Math.max(1, height)) * 2 - 1
    }
    window.addEventListener('pointermove', handlePointerMove, { passive: true })

    // Grid dimensions (tuned for crisp wireframe look at 60fps)
    const cols = 58
    const rows = 36
    const gridWidth = 2800
    const gridDepth = 2200

    let rafId = 0
    const startTime = performance.now()

    const render = (now: number) => {
      const elapsed = prefersReduced ? 0 : (now - startTime) * 0.001

      // Smooth cursor damping
      mouse.x += (targetMouse.x - mouse.x) * 0.055
      mouse.y += (targetMouse.y - mouse.y) * 0.055

      // Deep black backdrop
      ctx.fillStyle = '#080808'
      ctx.fillRect(0, 0, width, height)

      // Subtle atmospheric horizon glow behind the center waves
      const glow = ctx.createRadialGradient(
        width * 0.5 + mouse.x * 60,
        height * 0.62,
        10,
        width * 0.5,
        height * 0.62,
        Math.max(width, height) * 0.65
      )
      glow.addColorStop(0, 'rgba(255, 255, 255, 0.045)')
      glow.addColorStop(0.45, 'rgba(255, 255, 255, 0.015)')
      glow.addColorStop(1, 'rgba(8, 8, 8, 0)')
      ctx.fillStyle = glow
      ctx.fillRect(0, 0, width, height)

      // Camera / perspective parameters
      const fov = Math.min(width, height) * 0.85 + 220
      const cameraY = 230 + mouse.y * 28
      const cameraX = mouse.x * 95
      const horizonOffset = height * 0.24

      // Cursor influence mapped onto grid world space
      const cursorWorldX = mouse.x * (gridWidth * 0.36)
      const cursorWorldZ = 420 + (mouse.y + 1) * 520

      // Precompute projected points
      const px = new Float32Array((rows + 1) * (cols + 1))
      const py = new Float32Array((rows + 1) * (cols + 1))
      const alphaRow = new Float32Array(rows + 1)

      for (let r = 0; r <= rows; r++) {
        const v = r / rows // 0 = near, 1 = far
        const z = 140 + v * gridDepth
        const invZ = fov / (z + fov * 0.22)
        // Fade cleanly at both very far horizon and closest bottom edge
        const farFade = Math.pow(1 - v, 1.35)
        const nearFade = Math.min(1, v * 5.2 + 0.18)
        alphaRow[r] = farFade * nearFade

        for (let c = 0; c <= cols; c++) {
          const u = c / cols - 0.5
          const x = u * gridWidth

          // Flowing multi-frequency terrain wave
          const wave1 = Math.sin(x * 0.0042 + elapsed * 0.55) * 46
          const wave2 = Math.cos(z * 0.0052 - elapsed * 0.42) * 42
          const wave3 = Math.sin((x + z) * 0.0028 + elapsed * 0.35) * 30
          const ridge = Math.cos((x - z * 0.65) * 0.0036 + elapsed * 0.28) * 24

          // Subtle cursor-reactive swell/ripple
          const dx = x - cursorWorldX
          const dz = z - cursorWorldZ
          const dist2 = dx * dx + dz * dz
          const dist = Math.sqrt(dist2)
          const cursorWave =
            Math.exp(-dist2 / (2 * 290 * 290)) *
            (58 + Math.sin(dist * 0.025 - elapsed * 3.0) * 16)

          const y = wave1 + wave2 + wave3 + ridge + cursorWave

          const idx = r * (cols + 1) + c
          px[idx] = width * 0.5 + (x - cameraX) * invZ
          py[idx] = horizonOffset + (cameraY - y) * invZ
        }
      }

      ctx.lineWidth = 0.9

      // Horizontal latitude lines
      for (let r = 0; r <= rows; r++) {
        const a = alphaRow[r] * 0.28
        if (a < 0.008) continue
        ctx.strokeStyle = `rgba(255, 255, 255, ${a.toFixed(3)})`
        ctx.beginPath()
        for (let c = 0; c <= cols; c++) {
          const idx = r * (cols + 1) + c
          if (c === 0) ctx.moveTo(px[idx], py[idx])
          else ctx.lineTo(px[idx], py[idx])
        }
        ctx.stroke()
      }

      // Vertical longitude lines (faded near outer edges for cinematic framing)
      for (let c = 0; c <= cols; c++) {
        const edgeDist = Math.abs(c / cols - 0.5) * 2
        const edgeFade = Math.max(0.18, 1 - edgeDist * edgeDist * 0.72)
        for (let r = 0; r < rows; r++) {
          const a = ((alphaRow[r] + alphaRow[r + 1]) * 0.5) * 0.24 * edgeFade
          if (a < 0.01) continue
          const idx0 = r * (cols + 1) + c
          const idx1 = (r + 1) * (cols + 1) + c
          ctx.strokeStyle = `rgba(255, 255, 255, ${a.toFixed(3)})`
          ctx.beginPath()
          ctx.moveTo(px[idx0], py[idx0])
          ctx.lineTo(px[idx1], py[idx1])
          ctx.stroke()
        }
      }

      if (!prefersReduced) {
        rafId = requestAnimationFrame(render)
      }
    }

    rafId = requestAnimationFrame(render)

    return () => {
      cancelAnimationFrame(rafId)
      window.removeEventListener('resize', resize)
      window.removeEventListener('pointermove', handlePointerMove)
      reducedMotionQuery.removeEventListener('change', onMotionChange)
    }
  }, [])

  return (
    <canvas
      ref={canvasRef}
      aria-hidden="true"
      className="fixed inset-0 w-full h-full pointer-events-none select-none z-0"
    />
  )
}

export default NovaWaveGrid
