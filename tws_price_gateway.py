#!/usr/bin/env python3
"""
Expose IB/TWS FX quotes over HTTP + WebSocket.

    $ pip install fastapi uvicorn ib-insync
    $ python tws_price_gateway.py            # default port 8001
    $ python tws_price_gateway.py --port 8002
"""
# ───────────────────────────── CONFIGURATION ────────────────────────────────
HOST                       = "0.0.0.0"
PORT                       = 8001
TWS_HOST                   = "127.0.0.1"
TWS_PORT                   = 7496
CLIENT_ID_RANGE            = range(90, 130)          # will try 90…129
SYMBOLS                    = ["gbp", "eur", "aud", "nzd", "jpy", "cad"]

CACHE_STALE_MS             = 1_000                   # ≤ 1 s = “fresh”
MAX_QUOTE_AGE_MS           = 3_000                   # older ⇒ HTTP 503

CSV_PLACEHOLDER            = "N/A"
WS_PUSH_INTERVAL_SEC       = 0.25                    # IB aggregates ≈ 250 ms
# ────────────────────────────────────────────────────────────────────────────

from datetime import datetime, timedelta, timezone
from threading import Lock, Thread
import asyncio, logging, uvicorn, sys
from fastapi import FastAPI, HTTPException, WebSocket
from fastapi.responses import PlainTextResponse
from ib_insync import IB, Forex
from dataclasses import dataclass

log = logging.getLogger("price-gateway")
logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(message)s")

# ────────────────────────────── LivePriceCache ──────────────────────────────
@dataclass
class Px:
    bid: float | None
    ask: float | None
    ts:  datetime               # UTC time of last update

class LivePriceCache:
    """Thread-safe in-memory store: symbol → Px."""
    def __init__(self):
        self._d: dict[str, Px] = {}
        self._lock = Lock()

    def update(self, sym: str, bid: float | None, ask: float | None):
        with self._lock:
            self._d[sym] = Px(bid, ask, datetime.utcnow())

    def get(self, sym: str) -> Px | None:
        with self._lock:
            return self._d.get(sym)

    def age_ms(self, sym: str) -> int | None:
        px = self.get(sym)
        if not px:
            return None
        return int((datetime.utcnow() - px.ts).total_seconds() * 1_000)

    def is_fresh(self, sym: str) -> bool:
        age = self.age_ms(sym)
        return age is not None and age <= CACHE_STALE_MS

CACHE = LivePriceCache()

# ─────────────────────────────── IB Streamer ────────────────────────────────
class IBStreamer(Thread):
    """Background thread: fills CACHE with live ticks from TWS."""
    def __init__(self):
        super().__init__(daemon=True, name="TWS-Stream")
        self.ib = IB()

    def run(self):
        asyncio.set_event_loop(asyncio.new_event_loop())

        connected = False
        for cid in CLIENT_ID_RANGE:
            try:
                log.info("Trying clientId=%s …", cid)
                self.ib.connect(TWS_HOST, TWS_PORT, clientId=cid, timeout=5)
                # Wait so duplicate-ID error (326) can surface
                self.ib.sleep(0.5)
                if not self.ib.isConnected():
                    raise RuntimeError("duplicate-id rejected")
                log.info("✅ Connected with clientId=%s", cid)
                connected = True
                break
            except Exception as e:
                log.warning("clientId %s failed (%s); trying next", cid, e)
                self.ib.disconnect()
                continue

        if not connected:
            log.error("❌ No free clientId in %s", list(CLIENT_ID_RANGE))
            return

        self._subscribe_all()
        self.ib.run()            # hand over to ib_insync event-loop

    # ---------------------------------------------------------------------
    def _subscribe_all(self):
        for sym in SYMBOLS:
            ct = Forex(f"{sym.upper()}USD")
            tk = self.ib.reqMktData(ct, "", False, False)
            # capture in closure
            self.ib.pendingTickersEvent += (
                lambda _tks, t=tk, s=sym: CACHE.update(s, t.bid, t.ask)
            )
        log.info("Subscribed to %s symbols: %s",
                 len(SYMBOLS), ", ".join(SYMBOLS))

IBStreamer().start()

# ───────────────────────────── FastAPI application ───────────────────────────
app = FastAPI(title="Price-Gateway", version="1.2")

# ---------------------------------------------------------------------------
@app.get("/price/{symbol}")
def price_json(symbol: str):
    symbol = symbol.lower()
    if symbol not in SYMBOLS:
        raise HTTPException(404, f"unknown symbol '{symbol}'")

    px  = CACHE.get(symbol)
    age = CACHE.age_ms(symbol)

    if px is None:
        raise HTTPException(503, f"no data for '{symbol}' yet")
    if age is None or age > MAX_QUOTE_AGE_MS:
        raise HTTPException(503, f"quote for '{symbol}' is {age} ms old")

    return {
        "symbol":    symbol,
        "bid":       px.bid,
        "ask":       px.ask,
        "fresh":     age <= CACHE_STALE_MS,
        "age_ms":    age,
        "timestamp": px.ts.replace(tzinfo=timezone.utc).isoformat()
    }

# ---------------------------------------------------------------------------
@app.get("/snapshot.csv", response_class=PlainTextResponse)
def csv_snapshot():
    ts = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    parts = [ts]
    for s in SYMBOLS:
        px = CACHE.get(s) or Px(None, None, datetime.utcnow())
        parts += [f"{s}_bid", px.bid or CSV_PLACEHOLDER,
                  f"{s}_ask", px.ask or CSV_PLACEHOLDER]
    return ",".join(map(str, parts))

# ---------------------------------------------------------------------------
@app.websocket("/stream")
async def ws_stream(ws: WebSocket):
    await ws.accept()
    last: dict[str, Px | None] = {s: None for s in SYMBOLS}
    while True:
        await asyncio.sleep(WS_PUSH_INTERVAL_SEC)
        for s in SYMBOLS:
            px  = CACHE.get(s)
            age = CACHE.age_ms(s)
            if (not px) or (px == last[s]) or (age and age > MAX_QUOTE_AGE_MS):
                continue
            await ws.send_json({
                "symbol":    s,
                "bid":       px.bid,
                "ask":       px.ask,
                "fresh":     age <= CACHE_STALE_MS,
                "age_ms":    age,
                "timestamp": px.ts.replace(tzinfo=timezone.utc).isoformat()
            })
            last[s] = px

# ───────────────────────── entry-point & port override ───────────────────────
if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--port":
        PORT = int(sys.argv[2])

    try:
        log.info("Starting FastAPI on %s:%s …", HOST, PORT)
        uvicorn.run(app, host=HOST, port=PORT, workers=1, log_level="info")
    except OSError as e:
        if getattr(e, "errno", None) == 10048:      # address in use
            log.error("❌ Port %s is already in use – another gateway running?", PORT)
        else:
            raise
