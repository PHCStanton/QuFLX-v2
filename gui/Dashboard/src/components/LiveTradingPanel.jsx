/**
 * LiveTradingPanel.jsx — Unified Live Trading surface
 *
 * Single non-collapsible layout (wireframe):
 *   1. Trade form — asset dropdown (trade focus), CALL/PUT, amount, expiry, Arm
 *   2. Win/Loss counter + recent trades
 *   3. Compact 92% payout quick-pick (not multi CollapsiblePanels)
 *
 * Trade asset is independent of chart/ticker selection. SSID path only.
 */

import React, { useEffect, useRef, useState, useCallback, useMemo } from 'react';
import useTradingStore from '../store/tradingStore';
import useMarketStore from '../store/marketStore';
import useSettingsStore from '../store/settingsStore';
import { useShallow } from 'zustand/react/shallow';
import { normalizeSpecificAsset } from '../utils/assetUtils';
import { Search, ChevronDown, X, ShieldAlert } from 'lucide-react';

// ─── Formatting ─────────────────────────────────────────────────────────────

const fmt = {
  bal: (n) =>
    n == null ? '—' : `$${Number(n).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`,
  asset: (s) => (s ? normalizeSpecificAsset(s) : '—'),
  expiry: (s) => {
    if (!s || s <= 0) return '—';
    if (s < 60) return `${s}s`;
    const m = Math.floor(s / 60);
    const remSec = s % 60;
    if (s < 3600) return remSec ? `${m}m ${remSec}s` : `${m}m`;
    const h = Math.floor(s / 3600);
    const remMin = Math.floor((s % 3600) / 60);
    return remMin ? `${h}h ${remMin}m` : `${h}h`;
  },
  time: (ts) => {
    if (!ts) return '—';
    return new Date(ts).toLocaleTimeString('en-US', { hour12: false });
  },
  profit: (n) => {
    if (n == null || !Number.isFinite(Number(n))) return '';
    const v = Number(n);
    return `${v >= 0 ? '+' : ''}${fmt.bal(v)}`;
  },
};

// Includes longer expiries for higher-timeframe charts (15m/30m/1h).
// Platform must accept the value; invalid platform values surface as trade errors.
const EXPIRY_PRESETS = [
  { label: '5s', value: 5 },
  { label: '15s', value: 15 },
  { label: '30s', value: 30 },
  { label: '1m', value: 60 },
  { label: '3m', value: 180 },
  { label: '5m', value: 300 },
  { label: '15m', value: 900 },
  { label: '30m', value: 1800 },
  { label: '1h', value: 3600 },
];

// ─── Small pieces ───────────────────────────────────────────────────────────

const TradeCountdown = React.memo(function TradeCountdown({ expiresAt }) {
  const [remaining, setRemaining] = useState(Math.max(0, Math.ceil((expiresAt - Date.now()) / 1000)));
  useEffect(() => {
    if (expiresAt - Date.now() <= 0) return undefined;
    const id = setInterval(() => {
      const r = Math.max(0, Math.ceil((expiresAt - Date.now()) / 1000));
      setRemaining(r);
      if (r === 0) clearInterval(id);
    }, 500);
    return () => clearInterval(id);
  }, [expiresAt]);
  return (
    <span className={`font-mono text-[10px] ${remaining <= 5 ? 'text-yellow-400 animate-pulse' : 'text-text-secondary'}`}>
      {fmt.expiry(remaining)}
    </span>
  );
});

const ResultBadge = React.memo(function ResultBadge({ status }) {
  if (status === 'win')
    return <span className="px-1.5 py-0.5 rounded text-[9px] font-bold bg-[#00c97a]/20 text-[#00c97a] uppercase">WIN</span>;
  if (status === 'loss')
    return <span className="px-1.5 py-0.5 rounded text-[9px] font-bold bg-[#ff4757]/20 text-[#ff4757] uppercase">LOSS</span>;
  if (status === 'error')
    return <span className="px-1.5 py-0.5 rounded text-[9px] font-bold bg-orange-500/20 text-orange-400 uppercase">ERR</span>;
  return (
    <span className="px-1.5 py-0.5 rounded text-[9px] font-bold bg-yellow-500/20 text-yellow-400 uppercase flex items-center gap-1">
      <span className="inline-block w-1.5 h-1.5 rounded-full bg-yellow-400 animate-pulse" />
      Pending
    </span>
  );
});

const ConfirmTradeModal = React.memo(function ConfirmTradeModal({ asset, direction, amount, expiration, onConfirm, onCancel }) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm">
      <div className="bg-[#131929] border border-[#ff4757]/40 rounded-xl p-6 max-w-sm w-full mx-4 shadow-xl">
        <div className="flex items-center gap-2 mb-4">
          <span className="text-[#ff4757] text-xl">⚠️</span>
          <h3 className="text-text-primary font-bold text-sm uppercase tracking-wider">Confirm Real Trade</h3>
        </div>
        <p className="text-text-secondary text-xs mb-5 leading-relaxed">
          Place <strong className="text-white">{direction?.toUpperCase()}</strong> on{' '}
          <strong className="text-white">{fmt.asset(asset)}</strong> for{' '}
          <strong className="text-[#ff4757]">{fmt.bal(amount)} REAL USD</strong>, expiry{' '}
          <strong className="text-white">{fmt.expiry(expiration)}</strong>.
        </p>
        <div className="flex gap-2">
          <button type="button" onClick={onCancel} className="flex-1 py-2 rounded-lg bg-section-bg text-text-secondary text-xs font-medium border border-border-primary">
            Cancel
          </button>
          <button type="button" onClick={onConfirm} className="flex-1 py-2 rounded-lg bg-[#ff4757]/20 text-[#ff4757] text-xs font-bold border border-[#ff4757]/60">
            Confirm Trade
          </button>
        </div>
      </div>
    </div>
  );
});

class LiveTradingErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false, error: null };
  }
  static getDerivedStateFromError(error) {
    return { hasError: true, error };
  }
  componentDidCatch(error, errorInfo) {
    console.error('LiveTradingPanel caught error:', error, errorInfo);
  }
  render() {
    if (this.state.hasError) {
      return (
        <div className="p-4 m-2 rounded-lg bg-[#ff4757]/10 border border-[#ff4757]/40 text-[#ff4757] text-xs">
          <p className="font-bold mb-2">Trading Panel Error</p>
          <p className="font-mono text-[10px] opacity-80">{this.state.error?.message}</p>
          <button type="button" onClick={() => this.setState({ hasError: false })} className="mt-3 px-3 py-1 bg-[#ff4757]/20 rounded">
            Try Again
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}

// ─── Asset dropdown (trade focus only — not chart) ──────────────────────────

const TradeAssetPicker = ({
  selectedAsset,
  options,
  onSelect,
  disabled,
}) => {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const rootRef = useRef(null);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = Array.isArray(options) ? options : [];
    if (!q) return list.slice(0, 80);
    return list
      .filter((o) => {
        const id = String(o.id || '').toLowerCase();
        const label = String(o.label || o.id || '').toLowerCase();
        return id.includes(q) || label.includes(q);
      })
      .slice(0, 80);
  }, [options, query]);

  useEffect(() => {
    if (!open) return undefined;
    const onDoc = (e) => {
      if (rootRef.current && !rootRef.current.contains(e.target)) setOpen(false);
    };
    document.addEventListener('mousedown', onDoc);
    return () => document.removeEventListener('mousedown', onDoc);
  }, [open]);

  const selectedLabel = selectedAsset
    ? options.find((o) => o.id === selectedAsset)?.label || fmt.asset(selectedAsset)
    : 'Select trade asset…';

  return (
    <div className="relative" ref={rootRef}>
      <button
        type="button"
        disabled={disabled}
        onClick={() => setOpen((v) => !v)}
        className="w-full flex items-center justify-between gap-2 px-3 py-2.5 rounded-lg bg-black/40 border border-border-primary text-left hover:border-accent-green/40 transition-colors disabled:opacity-40"
      >
        <span className={`text-xs font-bold truncate ${selectedAsset ? 'text-text-primary' : 'text-text-secondary'}`}>
          {selectedLabel}
        </span>
        <ChevronDown size={14} className={`text-text-secondary shrink-0 transition-transform ${open ? 'rotate-180' : ''}`} />
      </button>

      {open && (
        <div className="absolute z-40 left-0 right-0 mt-1 rounded-lg border border-border-primary bg-[#0d1220] shadow-2xl overflow-hidden">
          <div className="flex items-center gap-2 px-2 py-2 border-b border-border-primary bg-section-bg/50">
            <Search size={14} className="text-text-secondary shrink-0" />
            <input
              autoFocus
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Filter e.g. AUDUSDOTC…"
              className="flex-1 bg-transparent text-xs text-text-primary outline-none placeholder:text-text-secondary/50"
            />
            {query && (
              <button type="button" onClick={() => setQuery('')} className="p-0.5 text-text-secondary hover:text-text-primary">
                <X size={12} />
              </button>
            )}
          </div>
          <div className="max-h-48 overflow-y-auto custom-scrollbar">
            {filtered.length === 0 ? (
              <div className="px-3 py-4 text-[11px] text-text-secondary text-center">No matching assets</div>
            ) : (
              filtered.map((o) => {
                const active = o.id === selectedAsset;
                return (
                  <button
                    key={o.id}
                    type="button"
                    onClick={() => {
                      onSelect(o.id);
                      setOpen(false);
                      setQuery('');
                    }}
                    className={`w-full flex items-center justify-between px-3 py-2 text-left text-xs transition-colors
                      ${active ? 'bg-accent-green/15 text-accent-green' : 'text-text-primary hover:bg-section-bg/80'}`}
                  >
                    <span className="font-semibold truncate">{o.label}</span>
                    {o.payout != null && (
                      <span className="text-[10px] text-text-secondary ml-2 shrink-0">{o.payout}%</span>
                    )}
                  </button>
                );
              })
            )}
          </div>
          <div className="px-2 py-1.5 border-t border-border-primary/60 text-[9px] text-text-secondary/70 uppercase tracking-wider">
            Trade focus only · does not change chart or broker UI
          </div>
        </div>
      )}
    </div>
  );
};

// ─── Main panel ─────────────────────────────────────────────────────────────

const LiveTradingPanel = () => {
  const {
    isConnected,
    isDemoMode,
    balance,
    selectedAsset,
    setSelectedAsset,
    selectedDirection,
    setSelectedDirection,
    tradeAmount,
    setTradeAmount,
    tradeExpiration,
    setTradeExpiration,
    isExecuting,
    lastCooldownEnd,
    trades,
    activeTrade,
    error,
    executeTrade,
    checkResult,
    clearError,
  } = useTradingStore(
    useShallow((s) => ({
      isConnected: s.isConnected,
      isDemoMode: s.isDemoMode,
      balance: s.balance,
      selectedAsset: s.selectedAsset,
      setSelectedAsset: s.setSelectedAsset,
      selectedDirection: s.selectedDirection,
      setSelectedDirection: s.setSelectedDirection,
      tradeAmount: s.tradeAmount,
      setTradeAmount: s.setTradeAmount,
      tradeExpiration: s.tradeExpiration,
      setTradeExpiration: s.setTradeExpiration,
      isExecuting: s.isExecuting,
      lastCooldownEnd: s.lastCooldownEnd,
      trades: s.trades,
      activeTrade: s.activeTrade,
      error: s.error,
      executeTrade: s.executeTrade,
      checkResult: s.checkResult,
      clearError: s.clearError,
    }))
  );

  const payoutAssets = useMarketStore((s) => s.payoutAssets);
  const settings = useSettingsStore((s) => s.settings);
  const lt = settings.liveTrading || {};

  const [pendingTrade, setPendingTrade] = useState(null);
  const [armed, setArmed] = useState(false);
  const [payoutOpen, setPayoutOpen] = useState(false);
  const pollTimer = useRef(null);
  const defaultsAppliedRef = useRef(false);
  const containerRef = useRef(null);

  // Trade asset options: payout list (preferred) + any already-selected symbol
  const tradeOptions = useMemo(() => {
    const map = new Map();
    const add = (raw, payout) => {
      if (!raw || typeof raw !== 'string') return;
      const id = raw.trim();
      if (!id) return;
      const label = payout != null ? `${fmt.asset(id)} (${payout}%)` : fmt.asset(id);
      if (!map.has(id)) map.set(id, { id, label, payout: payout ?? null });
    };
    (Array.isArray(payoutAssets) ? payoutAssets : []).forEach((a) => {
      if (typeof a === 'string') add(a, 92);
      else if (a && typeof a === 'object') add(a.id || a.symbol || a.name, a.payout ?? a.payout_pct ?? 92);
    });
    if (selectedAsset) add(selectedAsset, null);
    return Array.from(map.values()).sort((a, b) => a.label.localeCompare(b.label));
  }, [payoutAssets, selectedAsset]);

  const stats = useMemo(() => {
    const settled = (trades || []).filter((t) => t.status === 'win' || t.status === 'loss');
    const wins = settled.filter((t) => t.status === 'win').length;
    const losses = settled.filter((t) => t.status === 'loss').length;
    const pnl = settled.reduce((sum, t) => sum + (Number(t.profit) || 0), 0);
    return { wins, losses, pnl, total: settled.length };
  }, [trades]);

  useEffect(() => {
    if (!defaultsAppliedRef.current) {
      setTradeAmount(lt.defaultAmount ?? 10);
      setTradeExpiration(lt.defaultExpiration ?? 300);
      defaultsAppliedRef.current = true;
    }
  }, [lt.defaultAmount, lt.defaultExpiration, setTradeAmount, setTradeExpiration]);

  useEffect(() => {
    if (isConnected) {
      pollTimer.current = setInterval(() => useTradingStore.getState().pollStatus(), 20_000);
    }
    return () => clearInterval(pollTimer.current);
  }, [isConnected]);

  // Auto-check active trade result
  useEffect(() => {
    if (!activeTrade) return undefined;
    const msUntilExpiry = activeTrade.expiresAt - Date.now();
    const tradeId = activeTrade.id;
    const initialDelay = Math.max(msUntilExpiry, 1000);
    let pollInterval;
    let attempts = 0;
    const maxAttempts = 15;

    const doCheck = async () => {
      attempts += 1;
      if (!tradeId) return;
      const result = await checkResult(tradeId);
      if ((result && result.settled) || attempts >= maxAttempts) {
        clearInterval(pollInterval);
      }
    };

    const timeoutId = setTimeout(() => {
      doCheck();
      pollInterval = setInterval(doCheck, 2000);
    }, initialDelay);

    return () => {
      clearTimeout(timeoutId);
      if (pollInterval) clearInterval(pollInterval);
    };
  }, [activeTrade, checkResult]);

  const [cooldownLeft, setCooldownLeft] = useState(0);
  useEffect(() => {
    if (!lastCooldownEnd) return undefined;
    let id = null;
    const tick = () => {
      const left = Math.max(0, Math.ceil((lastCooldownEnd - Date.now()) / 1000));
      setCooldownLeft(left);
      if (left === 0 && id) clearInterval(id);
    };
    id = setInterval(tick, 500);
    tick();
    return () => clearInterval(id);
  }, [lastCooldownEnd]);

  // Disarm when disconnected or after successful fire
  useEffect(() => {
    if (!isConnected) setArmed(false);
  }, [isConnected]);

  const handleAmountStep = useCallback(
    (delta) => {
      const base = Number(tradeAmount) || 0;
      setTradeAmount(Math.max(lt.minAmount ?? 1, Math.min(lt.maxAmount ?? 1000, base + delta)));
    },
    [tradeAmount, lt.minAmount, lt.maxAmount, setTradeAmount]
  );

  const placeTrade = useCallback(
    async (direction) => {
      if (!isConnected || !selectedAsset || !direction) return;
      if (!Number.isFinite(tradeAmount) || tradeAmount <= 0) return;
      if (tradeExpiration <= 0) return;
      if (isExecuting || cooldownLeft > 0) return;

      const params = {
        asset: selectedAsset,
        direction,
        amount: tradeAmount,
        expiration: tradeExpiration,
      };

      if (!isDemoMode && lt.confirmRealTrades !== false) {
        setPendingTrade(params);
        return;
      }

      await executeTrade({
        ...params,
        cooldownSeconds: lt.tradeCooldownSeconds ?? 3,
      });
      setArmed(false);
      setSelectedDirection(null);
    },
    [
      isConnected,
      selectedAsset,
      tradeAmount,
      tradeExpiration,
      isExecuting,
      cooldownLeft,
      isDemoMode,
      lt.confirmRealTrades,
      lt.tradeCooldownSeconds,
      executeTrade,
      setSelectedDirection,
    ]
  );

  const handleConfirmed = useCallback(async () => {
    if (pendingTrade) {
      await executeTrade({
        ...pendingTrade,
        cooldownSeconds: lt.tradeCooldownSeconds ?? 3,
      });
      setArmed(false);
      setSelectedDirection(null);
    }
    setPendingTrade(null);
  }, [pendingTrade, lt.tradeCooldownSeconds, executeTrade, setSelectedDirection]);

  const canArm =
    isConnected &&
    Boolean(selectedAsset) &&
    Number.isFinite(tradeAmount) &&
    tradeAmount > 0 &&
    tradeExpiration > 0 &&
    !isExecuting &&
    cooldownLeft === 0;

  const canFire = armed && canArm;

  const onCallPut = useCallback(
    (dir) => {
      if (!canFire) {
        // Not armed: only set direction preference (preview)
        setSelectedDirection(dir);
        return;
      }
      setSelectedDirection(dir);
      void placeTrade(dir);
    },
    [canFire, setSelectedDirection, placeTrade]
  );

  return (
    <div
      ref={containerRef}
      className="col-span-3 flex flex-col h-full min-h-0 bg-dashboard-bg p-2 gap-2 custom-scrollbar overflow-y-auto"
    >
      {pendingTrade && (
        <ConfirmTradeModal
          {...pendingTrade}
          onConfirm={handleConfirmed}
          onCancel={() => setPendingTrade(null)}
        />
      )}

      {/* Real mode banner */}
      {!isDemoMode && isConnected && (
        <div className="px-3 py-2 rounded-lg bg-[#ff4757]/10 border border-[#ff4757]/30 flex items-center gap-2 shrink-0">
          <ShieldAlert size={14} className="text-[#ff4757] shrink-0" />
          <div className="min-w-0">
            <p className="text-[10px] font-black text-[#ff4757] uppercase tracking-wider">Real Mode</p>
            <p className="text-[9px] text-text-secondary">Trades hit your real balance.</p>
          </div>
          {balance != null && (
            <span className="ml-auto text-[11px] font-mono font-bold text-text-primary">{fmt.bal(balance)}</span>
          )}
        </div>
      )}

      {/* ═══ SECTION 1: Unified trade form ═══ */}
      <section className="rounded-xl border border-border-primary bg-[#0c1220] shadow-lg overflow-hidden shrink-0">
        <div className="px-3 py-2 border-b border-border-primary/80 flex items-center justify-between bg-section-bg/40">
          <span className="text-[10px] font-black uppercase tracking-[0.2em] text-text-secondary">Trade Form</span>
          <span className={`text-[9px] font-bold uppercase tracking-wider ${isConnected ? 'text-accent-green' : 'text-text-secondary'}`}>
            {isConnected ? (isDemoMode ? 'Demo · Connected' : 'Real · Connected') : 'Offline'}
          </span>
        </div>

        <div className="p-3 flex flex-col gap-3">
          {/* Asset dropdown + search */}
          <TradeAssetPicker
            selectedAsset={selectedAsset}
            options={tradeOptions}
            onSelect={setSelectedAsset}
            disabled={!isConnected || isExecuting}
          />

          {/* CALL / PUT — fire when armed */}
          <div className="grid grid-cols-2 gap-2">
            <button
              type="button"
              disabled={!isConnected || isExecuting || (armed && !canFire)}
              onClick={() => onCallPut('call')}
              className={`py-3 rounded-lg text-xs font-black uppercase tracking-wider border transition-all
                ${selectedDirection === 'call' || (armed && selectedDirection === 'call')
                  ? 'bg-[#00c97a] border-[#00c97a] text-black shadow-[0_0_12px_rgba(0,201,122,0.35)]'
                  : 'bg-[#00c97a]/15 border-[#00c97a]/50 text-[#00c97a] hover:bg-[#00c97a]/25'}
                ${armed ? 'ring-2 ring-[#00c97a]/40' : ''}
                disabled:opacity-35 disabled:cursor-not-allowed`}
            >
              ▲ CALL {armed ? '· FIRE' : ''}
            </button>
            <button
              type="button"
              disabled={!isConnected || isExecuting || (armed && !canFire)}
              onClick={() => onCallPut('put')}
              className={`py-3 rounded-lg text-xs font-black uppercase tracking-wider border transition-all
                ${selectedDirection === 'put' || (armed && selectedDirection === 'put')
                  ? 'bg-[#ff4757] border-[#ff4757] text-white shadow-[0_0_12px_rgba(255,71,87,0.35)]'
                  : 'bg-[#ff4757]/15 border-[#ff4757]/50 text-[#ff4757] hover:bg-[#ff4757]/25'}
                ${armed ? 'ring-2 ring-[#ff4757]/40' : ''}
                disabled:opacity-35 disabled:cursor-not-allowed`}
            >
              ▼ PUT {armed ? '· FIRE' : ''}
            </button>
          </div>

          {/* Amount */}
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={!isConnected || isExecuting}
              onClick={() => handleAmountStep(-1)}
              className="w-9 h-9 rounded-lg border border-border-primary bg-card-bg text-text-secondary hover:text-text-primary disabled:opacity-30"
            >
              −
            </button>
            <div className="flex-1 relative">
              <span className="absolute left-3 top-1/2 -translate-y-1/2 text-text-secondary text-xs">$</span>
              <input
                type="number"
                value={tradeAmount}
                onChange={(e) => setTradeAmount(Number(e.target.value))}
                disabled={!isConnected || isExecuting}
                className="w-full bg-black/40 border border-border-primary rounded-lg pl-7 pr-3 py-2 text-center text-sm font-bold text-text-primary focus:outline-none focus:border-accent-green/50 disabled:opacity-40"
              />
            </div>
            <button
              type="button"
              disabled={!isConnected || isExecuting}
              onClick={() => handleAmountStep(1)}
              className="w-9 h-9 rounded-lg border border-border-primary bg-card-bg text-text-secondary hover:text-text-primary disabled:opacity-30"
            >
              +
            </button>
          </div>

          {/* Expiry chips — short + HTF (15m/30m/1h) */}
          <div className="grid grid-cols-5 gap-1.5 sm:grid-cols-9">
            {EXPIRY_PRESETS.map((p) => (
              <button
                key={p.value}
                type="button"
                disabled={!isConnected || isExecuting}
                onClick={() => setTradeExpiration(p.value)}
                className={`py-1.5 rounded-md text-[10px] font-bold uppercase border transition-all
                  ${tradeExpiration === p.value
                    ? 'bg-accent-green/20 border-accent-green text-accent-green'
                    : 'bg-card-bg border-border-primary text-text-secondary hover:border-text-secondary/50'}
                  disabled:opacity-30`}
              >
                {p.label}
              </button>
            ))}
          </div>

          {/* Arm / Disarm — enables CALL/PUT to execute */}
          <button
            type="button"
            disabled={!canArm && !armed}
            onClick={() => setArmed((a) => !a)}
            className={`w-full py-3.5 rounded-lg font-black text-[12px] uppercase tracking-[0.15em] transition-all border
              ${armed
                ? 'bg-yellow-400 text-black border-yellow-300 shadow-[0_0_20px_rgba(250,204,21,0.35)]'
                : canArm
                  ? 'bg-yellow-500/90 text-black border-yellow-400 hover:bg-yellow-400'
                  : 'bg-white/5 border-border-primary text-text-secondary/40 cursor-not-allowed'}
              ${isExecuting ? 'animate-pulse' : ''}`}
          >
            {isExecuting
              ? 'Executing…'
              : cooldownLeft > 0
                ? `Cooldown ${cooldownLeft}s`
                : !isConnected
                  ? 'Connect SSID to Trade'
                  : !selectedAsset
                    ? 'Select Trade Asset'
                    : armed
                      ? 'Trade Execute Armed · Tap CALL / PUT'
                      : 'Trade Execute Arm'}
          </button>

          {armed && (
            <p className="text-[10px] text-center text-yellow-400/90 font-medium">
              Armed: CALL or PUT will place the order. Tap Arm again to cancel.
            </p>
          )}

          {error && (
            <div className="px-3 py-2 rounded-lg bg-[#ff4757]/10 border border-[#ff4757]/30 flex items-center gap-2">
              <span className="text-[10px] font-bold text-[#ff4757] flex-1">{error}</span>
              <button type="button" onClick={clearError} className="text-[#ff4757] text-xs px-1">✕</button>
            </div>
          )}
        </div>
      </section>

      {/* ═══ SECTION 2: Win/Loss + recent trades ═══ */}
      <section className="rounded-xl border border-border-primary bg-[#0c1220] flex flex-col min-h-0 flex-1 overflow-hidden">
        <div className="px-3 py-2 border-b border-border-primary/80 flex items-center gap-3 bg-section-bg/40 shrink-0">
          <span className="text-[10px] font-black uppercase tracking-[0.15em] text-text-secondary">Session</span>
          <div className="flex items-center gap-2 ml-auto text-[10px] font-bold">
            <span className="text-[#00c97a]">W {stats.wins}</span>
            <span className="text-text-secondary/40">·</span>
            <span className="text-[#ff4757]">L {stats.losses}</span>
            <span className="text-text-secondary/40">·</span>
            <span className={stats.pnl >= 0 ? 'text-[#00c97a]' : 'text-[#ff4757]'}>
              {fmt.profit(stats.pnl) || '$0.00'}
            </span>
          </div>
        </div>

        {activeTrade && (
          <div className="mx-3 mt-2 px-3 py-2 rounded-lg bg-accent-blue/10 border border-accent-blue/30 flex items-center justify-between shrink-0">
            <div>
              <p className="text-[9px] font-black text-accent-blue uppercase tracking-wider">Active</p>
              <p className="text-xs font-bold text-text-primary">
                {fmt.asset(activeTrade.asset)} · {activeTrade.direction?.toUpperCase()} · {fmt.bal(activeTrade.amount)}
              </p>
            </div>
            <TradeCountdown expiresAt={activeTrade.expiresAt} />
          </div>
        )}

        <div className="flex-1 min-h-0 overflow-y-auto custom-scrollbar p-2">
          <table className="w-full text-left">
            <thead>
              <tr className="text-[9px] uppercase tracking-wider text-text-secondary/70">
                <th className="px-2 py-1.5 font-semibold">Asset</th>
                <th className="px-1 py-1.5 font-semibold">Dir</th>
                <th className="px-1 py-1.5 font-semibold">Amt</th>
                <th className="px-2 py-1.5 font-semibold text-right">Result</th>
              </tr>
            </thead>
            <tbody>
              {(trades || []).length === 0 ? (
                <tr>
                  <td colSpan={4} className="px-2 py-8 text-center text-[11px] text-text-secondary/50">
                    No trades this session
                  </td>
                </tr>
              ) : (
                trades.slice(0, 12).map((t) => (
                  <tr key={t.id} className="border-t border-border-primary/40 text-[11px] hover:bg-section-bg/40">
                    <td className="px-2 py-2 font-semibold text-text-primary truncate max-w-[7rem]">
                      {fmt.asset(t.asset)}
                    </td>
                    <td className={`px-1 py-2 font-bold ${t.direction === 'call' ? 'text-[#00c97a]' : 'text-[#ff4757]'}`}>
                      {t.direction === 'call' ? '↑' : '↓'}
                    </td>
                    <td className="px-1 py-2 text-text-secondary font-mono">{fmt.bal(t.amount)}</td>
                    <td className="px-2 py-2 text-right">
                      <div className="flex flex-col items-end gap-0.5">
                        <ResultBadge status={t.status} />
                        {t.profit != null && t.status !== 'pending' && (
                          <span className={`text-[10px] font-mono font-bold ${Number(t.profit) >= 0 ? 'text-[#00c97a]' : 'text-[#ff4757]'}`}>
                            {fmt.profit(t.profit)}
                          </span>
                        )}
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>

      {/* ═══ SECTION 3: Compact 92% quick-pick (not multi collapsibles) ═══ */}
      <section className="rounded-xl border border-border-primary bg-[#0c1220] shrink-0 overflow-hidden">
        <button
          type="button"
          onClick={() => setPayoutOpen((v) => !v)}
          className="w-full px-3 py-2.5 flex items-center justify-between bg-section-bg/40 hover:bg-section-bg/60 transition-colors"
        >
          <span className="text-[10px] font-black uppercase tracking-[0.15em] text-text-secondary">
            92% Payout Assets
            <span className="ml-2 text-accent-green font-mono">
              ({Array.isArray(payoutAssets) ? payoutAssets.length : 0})
            </span>
          </span>
          <ChevronDown size={14} className={`text-text-secondary transition-transform ${payoutOpen ? 'rotate-180' : ''}`} />
        </button>
        {payoutOpen && (
          <div className="max-h-36 overflow-y-auto custom-scrollbar p-2 grid grid-cols-2 gap-1.5 border-t border-border-primary/50">
            {(Array.isArray(payoutAssets) ? payoutAssets : []).slice(0, 40).map((raw) => {
              const id = typeof raw === 'string' ? raw : raw?.id || raw?.symbol || '';
              if (!id) return null;
              const active = id === selectedAsset;
              return (
                <button
                  key={id}
                  type="button"
                  onClick={() => {
                    setSelectedAsset(id);
                    containerRef.current?.scrollTo({ top: 0, behavior: 'smooth' });
                  }}
                  className={`px-2 py-1.5 rounded-md text-[10px] font-bold text-left truncate border transition-colors
                    ${active
                      ? 'bg-accent-green/15 border-accent-green/50 text-accent-green'
                      : 'bg-card-bg border-border-primary text-text-secondary hover:text-text-primary hover:border-text-secondary/40'}`}
                  title="Set as trade asset (SSID) — chart unchanged"
                >
                  {normalizeSpecificAsset(id)}
                </button>
              );
            })}
            {(!payoutAssets || payoutAssets.length === 0) && (
              <p className="col-span-2 text-[10px] text-text-secondary text-center py-3">
                Run Get Assets on the chart panel to fill this list.
              </p>
            )}
          </div>
        )}
      </section>
    </div>
  );
};

export default function LiveTradingPanelWrapper(props) {
  return (
    <LiveTradingErrorBoundary>
      <LiveTradingPanel {...props} />
    </LiveTradingErrorBoundary>
  );
}
