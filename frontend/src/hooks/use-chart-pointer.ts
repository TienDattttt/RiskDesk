import { useEffect, useRef, useState } from 'react'

export function useChartPointer() {
  const chart = useRef<HTMLDivElement>(null)
  const [tapMode, setTapMode] = useState(false)

  useEffect(() => {
    const container = chart.current
    if (!container) return
    const switchPointerMode = (event: PointerEvent) => {
      const tappedChart = event.pointerType !== 'mouse' && event.target instanceof Node && container.contains(event.target)
      if (tappedChart !== tapMode) setTapMode(tappedChart)
    }
    const restoreHover = () => setTapMode(false)
    const restoreMouseHover = (event: PointerEvent) => {
      if (event.pointerType === 'mouse') restoreHover()
    }
    // Recharts handles touch as a click after the native pointer event.
    document.addEventListener('pointerdown', switchPointerMode, true)
    if (tapMode) {
      container.addEventListener('pointermove', restoreMouseHover)
      container.addEventListener('touchmove', restoreHover, { once: true, passive: true })
    }
    return () => {
      document.removeEventListener('pointerdown', switchPointerMode, true)
      container.removeEventListener('pointermove', restoreMouseHover)
      container.removeEventListener('touchmove', restoreHover)
    }
  }, [tapMode])

  return {
    containerProps: { ref: chart, onKeyDownCapture: tapMode ? () => setTapMode(false) : undefined },
    trigger: tapMode ? 'click' as const : 'hover' as const,
  }
}
