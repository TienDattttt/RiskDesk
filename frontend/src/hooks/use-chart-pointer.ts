import { useEffect, useRef, useState } from 'react'

type PointerHandler = (event: PointerEvent) => void

const pointerListeners = new Set<PointerHandler>()

function handleDocumentPointerDown(event: PointerEvent) {
  for (const listener of pointerListeners) {
    listener(event)
  }
}

function subscribePointerDown(listener: PointerHandler) {
  if (pointerListeners.size === 0 && typeof document !== 'undefined') {
    document.addEventListener('pointerdown', handleDocumentPointerDown, true)
  }
  pointerListeners.add(listener)
  return () => {
    pointerListeners.delete(listener)
    if (pointerListeners.size === 0 && typeof document !== 'undefined') {
      document.removeEventListener('pointerdown', handleDocumentPointerDown, true)
    }
  }
}

export function useChartPointer() {
  const chart = useRef<HTMLDivElement>(null)
  const [tapMode, setTapMode] = useState(false)

  useEffect(() => {
    const container = chart.current
    if (!container) return
    return subscribePointerDown((event: PointerEvent) => {
      const tappedChart = event.pointerType !== 'mouse' && event.target instanceof Node && container.contains(event.target)
      setTapMode(prev => prev === tappedChart ? prev : tappedChart)
    })
  }, [])

  useEffect(() => {
    const container = chart.current
    if (!container || !tapMode) return
    const restoreHover = () => setTapMode(false)
    const restoreMouseHover = (event: PointerEvent) => {
      if (event.pointerType === 'mouse') restoreHover()
    }
    // Recharts handles touch as a click after the native pointer event.
    container.addEventListener('pointermove', restoreMouseHover)
    container.addEventListener('touchmove', restoreHover, { once: true, passive: true })
    return () => {
      container.removeEventListener('pointermove', restoreMouseHover)
      container.removeEventListener('touchmove', restoreHover)
    }
  }, [tapMode])

  return {
    containerProps: { ref: chart, onKeyDownCapture: tapMode ? () => setTapMode(false) : undefined },
    trigger: tapMode ? 'click' as const : 'hover' as const,
  }
}
