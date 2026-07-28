import { useEffect, useMemo, useRef, useState } from 'react';
import { Bell, X, TrendingUp, TrendingDown, Zap, Clock } from 'lucide-react';
import useMarketStore from '../store/marketStore';
import { useShallow } from 'zustand/react/shallow';

const formatTime = (ts) => {
  if (!ts) return '';
  try {
    const d = typeof ts === 'number' ? new Date(ts) : new Date(ts);
    if (Number.isNaN(d.getTime())) return '';
    return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
  } catch {
    return '';
  }
};

const SignalRow = ({ alert }) => {
  const isDeveloping = String(alert?.type || '').toLowerCase() === 'developing';
  const isCall = String(alert?.direction || '').toUpperCase() === 'CALL';
  const DirectionIcon = isCall ? TrendingUp : TrendingDown;
  const dirColor = isCall ? 'text-accent-green' : 'text-red-400';
  const badge = isDeveloping
    ? 'bg-blue-500/20 text-blue-300 border-blue-500/40'
    : 'bg-accent-green/20 text-accent-green border-accent-green/40';
  const label = isDeveloping ? 'Developing' : 'Immediate';

  return (
    <div className="px-3 py-2 border-b border-border-primary/60 last:border-b-0 hover:bg-section-bg/40">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <span className={`text-[10px] font-bold uppercase tracking-wider px-1.5 py-0.5 rounded border ${badge}`}>
            {label}
          </span>
          <span className="text-sm font-semibold text-text-primary truncate">{alert.asset || '—'}</span>
        </div>
        <span className="text-[10px] text-text-secondary flex-shrink-0">
          {formatTime(alert.receivedAt || alert.timestamp)}
        </span>
      </div>
      <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-text-secondary">
        <span className={`inline-flex items-center gap-1 font-bold ${dirColor}`}>
          <DirectionIcon size={12} />
          {alert.direction || '—'}
        </span>
        <span>Exp {alert.expiry || '—'}</span>
        {(alert.entry_price != null || alert.price != null) && Number.isFinite(Number(alert.entry_price ?? alert.price)) && (
          <span className="font-mono text-text-primary" title="Entry price at signal time">
            Entry {Number(alert.entry_price ?? alert.price)}
          </span>
        )}
        {Number.isFinite(Number(alert.confluence)) && (
          <span>Score {Number(alert.confluence).toFixed(0)}</span>
        )}
        {alert.ai_confirmed != null && (
          <span className={alert.ai_confirmed ? 'text-accent-green' : 'text-text-secondary'}>
            AI {alert.ai_confirmed ? `${Math.round((Number(alert.ai_confidence) || 0) * 100)}%` : 'off/skip'}
          </span>
        )}
      </div>
      {alert.regime && (
        <div className="mt-0.5 text-[11px] text-text-secondary truncate" title={alert.regime}>
          {alert.regime}
        </div>
      )}
    </div>
  );
};

const NotificationBell = () => {
  const {
    alertFeed,
    alertLastReadAt,
    latestSignalToast,
    markAlertsRead,
    clearSignalToast,
    clearAlertFeed,
  } = useMarketStore(useShallow((s) => ({
    alertFeed: s.alertFeed,
    alertLastReadAt: s.alertLastReadAt,
    latestSignalToast: s.latestSignalToast,
    markAlertsRead: s.markAlertsRead,
    clearSignalToast: s.clearSignalToast,
    clearAlertFeed: s.clearAlertFeed,
  })));

  const [open, setOpen] = useState(false);
  const panelRef = useRef(null);

  const unreadCount = useMemo(() => {
    const feed = Array.isArray(alertFeed) ? alertFeed : [];
    if (!alertLastReadAt) return feed.length;
    return feed.filter((a) => {
      const t = a.receivedAt || Date.parse(a.timestamp) || 0;
      return t > alertLastReadAt;
    }).length;
  }, [alertFeed, alertLastReadAt]);

  useEffect(() => {
    if (!open) return undefined;
    const onDoc = (e) => {
      if (panelRef.current && !panelRef.current.contains(e.target)) {
        setOpen(false);
      }
    };
    document.addEventListener('mousedown', onDoc);
    return () => document.removeEventListener('mousedown', onDoc);
  }, [open]);

  useEffect(() => {
    if (!latestSignalToast) return undefined;
    const id = setTimeout(() => clearSignalToast(), 8000);
    return () => clearTimeout(id);
  }, [latestSignalToast, clearSignalToast]);

  const handleToggle = () => {
    setOpen((prev) => {
      const next = !prev;
      if (next) markAlertsRead();
      return next;
    });
  };

  const toast = latestSignalToast;
  const toastDeveloping = String(toast?.type || '').toLowerCase() === 'developing';

  return (
    <div className="relative" ref={panelRef}>
      <button
        type="button"
        onClick={handleToggle}
        className="relative p-2 rounded-lg border border-border-primary bg-section-bg/40 hover:bg-section-bg/70 transition-colors text-text-secondary hover:text-text-primary"
        title="Signal notifications"
        aria-label="Signal notifications"
      >
        <Bell size={18} />
        {unreadCount > 0 && (
          <span className="absolute -top-1 -right-1 min-w-[16px] h-4 px-1 rounded-full bg-accent-green text-black text-[10px] font-bold flex items-center justify-center">
            {unreadCount > 99 ? '99+' : unreadCount}
          </span>
        )}
      </button>

      {open && (
        <div className="absolute right-0 top-full mt-2 w-80 max-w-[calc(100vw-2rem)] z-50 rounded-lg border border-border-primary bg-card-bg shadow-2xl overflow-hidden">
          <div className="flex items-center justify-between px-3 py-2 border-b border-border-primary bg-section-bg/40">
            <div className="flex items-center gap-2">
              <Zap size={14} className="text-accent-green" />
              <span className="text-xs font-bold uppercase tracking-wider text-text-primary">Signals</span>
            </div>
            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={() => clearAlertFeed()}
                className="text-[10px] px-2 py-1 rounded text-text-secondary hover:bg-section-bg hover:text-text-primary"
                title="Clear all"
              >
                Clear
              </button>
              <button
                type="button"
                onClick={() => setOpen(false)}
                className="p-1 rounded hover:bg-section-bg text-text-secondary"
              >
                <X size={14} />
              </button>
            </div>
          </div>
          <div className="max-h-80 overflow-y-auto custom-scrollbar">
            {Array.isArray(alertFeed) && alertFeed.length > 0 ? (
              alertFeed.map((alert, idx) => (
                <SignalRow key={`${alert.timestamp || ''}-${alert.asset || ''}-${idx}`} alert={alert} />
              ))
            ) : (
              <div className="p-4 text-center text-xs text-text-secondary">
                <Clock size={16} className="mx-auto mb-2 opacity-50" />
                No developing or immediate-action signals yet.
                <div className="mt-1 opacity-70">Start Alert Dispatch with a whitelist to receive local signals.</div>
              </div>
            )}
          </div>
        </div>
      )}

      {toast && !open && (
        <div className="fixed bottom-4 right-4 z-50 w-[360px] max-w-[calc(100vw-2rem)]">
          <div className={`bg-card-bg border rounded-lg shadow-xl overflow-hidden ${
            toastDeveloping ? 'border-blue-500/50' : 'border-accent-green/50'
          }`}>
            <div className="flex items-start gap-3 p-3">
              <div className={toastDeveloping ? 'text-blue-400' : 'text-accent-green'}>
                <Bell className="w-4 h-4" />
              </div>
              <div className="flex-1 min-w-0">
                <div className={`text-xs font-semibold uppercase tracking-wider ${
                  toastDeveloping ? 'text-blue-400' : 'text-accent-green'
                }`}>
                  {toastDeveloping ? 'Developing Signal' : 'Immediate Action'}
                </div>
                <div className="mt-1 text-sm text-text-primary font-semibold">
                  {toast.asset} · {toast.direction || '—'} · {toast.expiry || '—'}
                </div>
                {(toast.entry_price != null || toast.price != null) && Number.isFinite(Number(toast.entry_price ?? toast.price)) && (
                  <div className="mt-0.5 text-xs font-mono text-text-primary">
                    Entry {Number(toast.entry_price ?? toast.price)}
                  </div>
                )}
                {toast.regime && (
                  <div className="mt-0.5 text-xs text-text-secondary truncate">{toast.regime}</div>
                )}
              </div>
              <button
                type="button"
                onClick={clearSignalToast}
                className="p-1 rounded hover:bg-section-bg/50 text-text-secondary"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

export default NotificationBell;
