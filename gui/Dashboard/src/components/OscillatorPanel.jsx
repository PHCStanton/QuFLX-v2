import { useCallback, useEffect, useRef, useState } from 'react';
import ErrorBoundary from './ErrorBoundary';
import OscillatorContainer from './OscillatorContainer';
import CollapsiblePanel from './CollapsiblePanel';

const OscillatorPanel = ({
  mainChart,
  selectedAsset,
  selectedTimeframe,
  seriesKey: seriesKeyProp,
  oscillatorIndicators,
  indicatorSeries,
  indicatorStatus,
  onError
}) => {
  const [oscillatorHeight, setOscillatorHeight] = useState(200);
  const [isDragging, setIsDragging] = useState(false);
  const dragStateRef = useRef(null);

  const handleDragStart = useCallback(
    (event) => {
      if (!oscillatorIndicators || oscillatorIndicators.length === 0) {
        return;
      }

      event.preventDefault();

      const startY = event.clientY;
      const startHeight = oscillatorHeight;
      const minHeight = 80;
      const maxHeight = 600;

      setIsDragging(true);

      const handleMouseMove = (e) => {
        const delta = e.clientY - startY;
        let next = startHeight - delta;
        if (next < minHeight) next = minHeight;
        if (next > maxHeight) next = maxHeight;
        setOscillatorHeight(next);
      };

      const handleMouseUp = () => {
        setIsDragging(false);
        window.removeEventListener('mousemove', handleMouseMove);
        window.removeEventListener('mouseup', handleMouseUp);
        dragStateRef.current = null;
      };

      dragStateRef.current = { handleMouseMove, handleMouseUp };
      window.addEventListener('mousemove', handleMouseMove);
      window.addEventListener('mouseup', handleMouseUp);
    },
    [oscillatorIndicators, oscillatorHeight]
  );

  useEffect(() => {
    return () => {
      const dragState = dragStateRef.current;
      if (!dragState) return;
      window.removeEventListener('mousemove', dragState.handleMouseMove);
      window.removeEventListener('mouseup', dragState.handleMouseUp);
      dragStateRef.current = null;
    };
  }, []);

  if (!oscillatorIndicators || oscillatorIndicators.length === 0) {
    return null;
  }

  // Use explicit seriesKey if provided (e.g., for Strategy Lab: "lab|{fileId}")
  // Otherwise construct from asset + timeframe (live chart pattern)
  const key = seriesKeyProp || (selectedAsset && selectedTimeframe ? `${selectedAsset}|${selectedTimeframe}` : null);
  const seriesForKey = key && indicatorSeries ? indicatorSeries[key] : null;
  const statusKey = key && indicatorStatus ? indicatorStatus[key] : null;

  return (
    <CollapsiblePanel
      id="oscillator-indicators"
      title="Oscillators"
      className="border-t border-gray-700/50 bg-dashboard-bg"
      bodyClassName="p-0 flex flex-col"
      headerClassName="px-3 py-2"
    >
      <div
        className={`h-2 cursor-row-resize flex items-center justify-center transition-colors duration-200 mx-2 rounded ${
          isDragging ? 'bg-accent-primary/40' : 'bg-gray-800/80 hover:bg-gray-700'
        } border-b border-gray-700/50`}
        onMouseDown={handleDragStart}
      >
        <div className="flex gap-1">
          <div className="w-1 h-1 rounded-full bg-gray-500"></div>
          <div className="w-1 h-1 rounded-full bg-gray-500"></div>
          <div className="w-1 h-1 rounded-full bg-gray-500"></div>
        </div>
      </div>
      <div className="flex flex-col relative" style={{ height: oscillatorHeight }}>
        <ErrorBoundary>
          <OscillatorContainer
            mainChart={mainChart}
            selectedAsset={selectedAsset}
            selectedTimeframe={selectedTimeframe}
            oscillatorIndicators={oscillatorIndicators}
            indicatorSeries={indicatorSeries}
            indicatorStatus={indicatorStatus}
            onError={onError}
            height={oscillatorHeight}
          />
        </ErrorBoundary>
        {statusKey === 'loading' && (
          <div className="absolute inset-0 bg-black/30 flex items-center justify-center text-[10px] text-gray-300 z-10">
            Loading Indicators...
          </div>
        )}
      </div>
    </CollapsiblePanel>
  );
};

export default OscillatorPanel;
