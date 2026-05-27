import time
import logging
import signal
import sys
import os

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../")))

from backend.services.collector.connection import ChromeConnectionManager
from backend.services.collector.interceptor import WebSocketInterceptor
from backend.infrastructure.redis_client import RedisPublisher
from backend.utils.data_store import upsert_candles
from backend.utils.asset_utils import normalize_asset

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger("CollectorService")

def detect_timeframe_minutes(candles: list) -> int:
    if len(candles) < 2:
        return 1

    diffs_s = []
    # Sort by timestamp ascending
    sorted_candles = sorted(candles, key=lambda c: c.get("timestamp", 0))
    for i in range(1, min(len(sorted_candles), 200)):
        ts_curr = sorted_candles[i].get("timestamp")
        ts_prev = sorted_candles[i - 1].get("timestamp")
        if ts_curr is not None and ts_prev is not None:
            try:
                diff = float(ts_curr) - float(ts_prev)
                if diff > 0:
                    diffs_s.append(int(round(diff)))
            except (ValueError, TypeError):
                continue

    if not diffs_s:
        return 1

    # Round each difference to the nearest minute (minimum 60s)
    rounded = [max(60, int(round(d / 60.0)) * 60) for d in diffs_s]
    from collections import Counter
    seconds = Counter(rounded).most_common(1)[0][0]
    return max(1, int(seconds // 60))

class CollectorService:
    def __init__(self):
        self.running = False
        self.connection_manager = ChromeConnectionManager()
        self.interceptor = None
        self.publisher = RedisPublisher()
        self.channel = "market_data" # Redis channel for ticks
        self.status_channel = "system_status" # Redis channel for service status
        self.seen_assets = set()

    def start(self):
        """
        Starts the collector service.
        """
        logger.info("Starting Collector Service...")
        
        try:
            # 1. Connect to Chrome
            driver = self.connection_manager.connect()
            self.interceptor = WebSocketInterceptor(driver)
            self.running = True
            
            # Publish status: Connected
            self.publisher.publish(self.status_channel, {
                "service": "collector",
                "status": "connected",
                "timestamp": time.time()
            })
            try:
                self.publisher.client.set("system:collector:status", "connected", ex=10)
                logger.info("Collector Service status written to Redis.")
            except Exception as re:
                logger.error(f"Failed to write collector status to Redis: {re}")
            
            logger.info("Collector Service started successfully.")
            
            # 2. Main Loop
            self._run_loop()
            
        except Exception as e:
            logger.error(f"Failed to start Collector Service: {e}")
            self.stop()

    def _run_loop(self):
        """
        Main data collection loop.
        """
        last_heartbeat = 0
        heartbeat_interval = 5 # seconds
        
        while self.running:
            try:
                # Periodic Heartbeat
                now = time.time()
                if now - last_heartbeat > heartbeat_interval:
                    self.publisher.publish(self.status_channel, {
                        "service": "collector",
                        "status": "connected",
                        "timestamp": now
                    })
                    try:
                        self.publisher.client.set("system:collector:status", "connected", ex=10)
                    except Exception as re:
                        logger.error(f"Failed to refresh collector status in Redis: {re}")
                    last_heartbeat = now
                
                # Fetch new ticks
                ticks = self.interceptor.fetch_ticks()
                
                if ticks:
                    assets = sorted({getattr(t, "asset", None) for t in ticks if getattr(t, "asset", None)})
                    if assets:
                        logger.info(f"Collected {len(ticks)} ticks from assets: {', '.join(assets)}")
                        new_assets = [a for a in assets if a not in self.seen_assets]
                        if new_assets:
                            self.seen_assets.update(new_assets)
                            logger.info(f"Discovered assets this session: {', '.join(sorted(self.seen_assets))}")
                    else:
                        logger.info(f"Collected {len(ticks)} ticks.")

                    for tick in ticks:
                        self.publisher.publish(self.channel, tick)
                self._process_history_events()
                
                # Sleep briefly to avoid hammering CPU
                time.sleep(0.1)
                
            except KeyboardInterrupt:
                logger.info("Stopping loop...")
                self.stop()
            except Exception as e:
                logger.error(f"Error in main loop: {e}")
                time.sleep(1) # Wait a bit before retrying

    def stop(self):
        """
        Stops the service and cleans up resources.
        """
        logger.info("Stopping Collector Service...")
        
        # Publish status: Disconnected
        try:
            self.publisher.publish(self.status_channel, {
                "service": "collector",
                "status": "disconnected",
                "timestamp": time.time()
            })
            self.publisher.client.delete("system:collector:status")
        except Exception as e:
            logger.error(f"Failed to clean up Redis collector status: {e}")

        self.running = False
        self.connection_manager.disconnect()
        logger.info("Collector Service stopped.")

    def _process_history_events(self):
        if not self.interceptor:
            return
        try:
            events = self.interceptor.fetch_history_events()
        except Exception as e:
            logger.error(f"Error fetching history events: {e}")
            return
        if events:
            logger.info(
                "CollectorService owns performance-log history capture; persisting %d buffered history event(s)",
                len(events),
            )
        for ev in events:
            asset = ev.get("asset")
            if not asset and "candles" in ev and ev["candles"]:
                first = ev["candles"][0]
                if isinstance(first, dict):
                    asset = first.get("asset")
            if not asset:
                continue
            timeframe_min = 1
            candles_out = []
            raw_candles = ev.get("candles")
            if isinstance(raw_candles, list) and raw_candles:
                for c in raw_candles:
                    try:
                        if isinstance(c, dict):
                            ts = float(c.get("timestamp"))
                            o = float(c.get("open"))
                            h = float(c.get("high"))
                            l = float(c.get("low"))
                            cl = float(c.get("close"))
                            v = float(c.get("volume", 0.0))
                        elif isinstance(c, (list, tuple)) and len(c) >= 5:
                            # Unified format: [timestamp, open, close, high, low, ...]
                            ts = float(c[0])
                            o = float(c[1])
                            cl = float(c[2])
                            h = float(c[3])
                            l = float(c[4])
                            v = float(c[5]) if len(c) >= 6 else 0.0
                        else:
                            continue
                    except Exception:
                        continue
                        
                    if ts < 1000000000:
                        continue

                    candles_out.append({
                        "timestamp": ts,
                        "open": o,
                        "high": h,
                        "low": l,
                        "close": cl,
                        "volume": v,
                    })
                if candles_out:
                    timeframe_min = detect_timeframe_minutes(candles_out)
            elif "history" in ev and isinstance(ev["history"], list) and ev["history"]:
                points = ev["history"]
                bucket_s = timeframe_min * 60
                buckets = {}
                for item in points:
                    if not isinstance(item, (list, tuple)) or len(item) < 2:
                        continue
                    try:
                        ts = float(item[0])
                        price = float(item[1])
                    except Exception:
                        continue

                    if ts < 1000000000:
                        continue

                    bucket_start = int(ts // bucket_s) * bucket_s
                    c = buckets.get(bucket_start)
                    if c is None:
                        buckets[bucket_start] = {
                            "timestamp": float(bucket_start),
                            "open": price,
                            "high": price,
                            "low": price,
                            "close": price,
                            "volume": 1.0,
                        }
                        continue
                    c["high"] = max(c["high"], price)
                    c["low"] = min(c["low"], price)
                    c["close"] = price
                    c["volume"] += 1.0
                candles_out = list(buckets.values())
            if not candles_out:
                continue
            try:
                upsert_candles(
                    asset=normalize_asset(asset),
                    timeframe_str=f"{timeframe_min}m",
                    candles=candles_out,
                    session_id="collector_intercept",
                    source="collector_intercept"
                )
            except Exception as e:
                logger.error(f"Failed to persist history for {asset}: {e}")

def signal_handler(sig, frame):
    logger.info("Received shutdown signal.")
    service.stop()
    sys.exit(0)

if __name__ == "__main__":
    # Register signal handlers
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)
    
    service = CollectorService()
    service.start()
