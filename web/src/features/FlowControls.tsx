import { ControlButton, Controls, useReactFlow, useViewport, useOptionsStore } from "@xyflow/react";
import { FitView, Lock, Minus, Plus, Unlock } from "@/components/ui/icons";

export function FlowControls({
  locked,
  onLockChange,
}: {
  locked: boolean;
  onLockChange: (locked: boolean) => void;
}) {
  const { zoomIn, zoomOut, fitView } = useReactFlow();
  const { zoom } = useViewport();
  const minZoom = useOptionsStore(s => s.minZoom);
  const maxZoom = useOptionsStore(s => s.maxZoom);
  const lockLabel = locked ? "Разблокировать граф" : "Заблокировать граф";

  return (
    <Controls showZoom={false} showInteractive={false} showFitView={false} aria-label="Управление графом">
      <ControlButton title="Увеличить" aria-label="Увеличить" onClick={() => zoomIn()} disabled={zoom >= maxZoom}>
        <Plus />
      </ControlButton>
      <ControlButton title="Уменьшить" aria-label="Уменьшить" onClick={() => zoomOut()} disabled={zoom <= minZoom}>
        <Minus />
      </ControlButton>
      <ControlButton title="Показать весь граф" aria-label="Показать весь граф" onClick={() => fitView()}>
        <FitView />
      </ControlButton>
      <ControlButton title={lockLabel} aria-label={lockLabel} onClick={() => onLockChange(!locked)}>
        {locked ? <Lock /> : <Unlock />}
      </ControlButton>
    </Controls>
  );
}
