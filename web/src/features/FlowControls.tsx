import { useEffect, type RefObject } from "react";
import { ControlButton, Controls, useReactFlow, useViewport, useOptionsStore } from "@xyflow/react";
import { FitView, Lock, Minus, Plus, Unlock } from "@/components/ui/icons";

const BUTTON_ZOOM_STEP = 1.45;

export function FlowControls({
  locked,
  onLockChange,
  canvasRef,
}: {
  locked: boolean;
  onLockChange: (locked: boolean) => void;
  canvasRef?: RefObject<HTMLDivElement | null>;
}) {
  const { zoomTo, fitView, getViewport, setViewport } = useReactFlow();
  const { zoom } = useViewport();
  const minZoom = useOptionsStore(s => s.minZoom);
  const maxZoom = useOptionsStore(s => s.maxZoom);
  const lockLabel = locked ? "Разблокировать граф" : "Заблокировать граф";

  useEffect(() => {
    const el = canvasRef?.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      if ((e.target as HTMLElement | null)?.closest(".nowheel, .react-flow__controls, .react-flow__minimap")) {
        return;
      }
      e.preventDefault();
      e.stopPropagation();
      const unit = e.deltaMode === 1 ? 0.15 : e.deltaMode === 2 ? 1.5 : e.ctrlKey ? 0.018 : 0.0055;
      const delta = Math.max(-1.2, Math.min(1.2, -e.deltaY * unit));
      const vp = getViewport();
      const nextZoom = Math.min(maxZoom, Math.max(minZoom, vp.zoom * Math.pow(2, delta)));
      if (nextZoom === vp.zoom) return;
      const rect = el.getBoundingClientRect();
      const cx = e.clientX - rect.left;
      const cy = e.clientY - rect.top;
      const ratio = nextZoom / vp.zoom;
      void setViewport({
        x: cx - (cx - vp.x) * ratio,
        y: cy - (cy - vp.y) * ratio,
        zoom: nextZoom,
      });
    };
    el.addEventListener("wheel", onWheel, { passive: false, capture: true });
    return () => el.removeEventListener("wheel", onWheel, { capture: true });
  }, [canvasRef, getViewport, setViewport, minZoom, maxZoom]);

  return (
    <Controls showZoom={false} showInteractive={false} showFitView={false} aria-label="Управление графом">
      <ControlButton
        title="Увеличить"
        aria-label="Увеличить"
        onClick={() => zoomTo(Math.min(maxZoom, zoom * BUTTON_ZOOM_STEP), { duration: 120 })}
        disabled={zoom >= maxZoom}
      >
        <Plus />
      </ControlButton>
      <ControlButton
        title="Уменьшить"
        aria-label="Уменьшить"
        onClick={() => zoomTo(Math.max(minZoom, zoom / BUTTON_ZOOM_STEP), { duration: 120 })}
        disabled={zoom <= minZoom}
      >
        <Minus />
      </ControlButton>
      <ControlButton title="Показать весь граф" aria-label="Показать весь граф" onClick={() => fitView({ duration: 150 })}>
        <FitView />
      </ControlButton>
      <ControlButton title={lockLabel} aria-label={lockLabel} onClick={() => onLockChange(!locked)}>
        {locked ? <Lock /> : <Unlock />}
      </ControlButton>
    </Controls>
  );
}
