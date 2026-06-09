"""
Polymarket API 数据采集器
从 Gamma API, CLOB API, Data API 获取天气市场数据
"""
import json
import time
import urllib.request
import urllib.parse
import urllib.error
from datetime import datetime, timezone
from typing import Optional

from config import (
    POLYMARKET_GAMMA, POLYMARKET_CLOB, POLYMARKET_DATA,
    API_TIMEOUT, USER_AGENT, WEATHER_TAGS,
    PRICE_HISTORY_INTERVAL, PRICE_HISTORY_FIDELITY, MARKET_CACHE_FILE,
)
from data.models import WeatherMarket, PricePoint, OrderBook, OrderBookLevel
from db.database import Database


class PolymarketCollector:
    """Polymarket 数据采集器"""
    
    def __init__(self, db: Optional[Database] = None):
        self.db = db or Database()
        self._last_request_time = 0.0
    
    def _get(self, url: str) -> dict | list:
        """发送 GET 请求，处理常见错误"""
        # 请求限速：至少间隔 0.35 秒
        import time as _time
        now = _time.time()
        elapsed = now - self._last_request_time
        if elapsed < 0.35:
            _time.sleep(0.35 - elapsed)
        self._last_request_time = _time.time()
        
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=API_TIMEOUT) as resp:
                return json.loads(resp.read().decode())
        except urllib.error.HTTPError as e:
            if e.code != 404:  # 404 表示 token 无效或市场已结算，常见且正常
                print(f"  ⚠ HTTP {e.code}: {e.reason}")
            return {}
        except urllib.error.URLError as e:
            print(f"  ⚠ Connection error: {e.reason}")
            return {}
        except (json.JSONDecodeError, TimeoutError) as e:
            print(f"  ⚠ Parse error: {e}")
            return {}
    
    def _parse_json_field(self, val):
        """解析双重编码的 JSON 字段"""
        if isinstance(val, str):
            try:
                return json.loads(val)
            except (json.JSONDecodeError, TypeError):
                return val
        return val
    
    def search_weather_markets(self, query: str = "weather") -> list[dict]:
        """搜索天气相关市场"""
        print(f"🔍 搜索天气市场: '{query}'")
        q = urllib.parse.quote(query)
        data = self._get(f"{POLYMARKET_GAMMA}/public-search?q={q}")
        events = data.get("events", [])
        markets = []
        
        for evt in events:
            evt_title = evt.get("title", "")
            evt_slug = evt.get("slug", "")
            evt_volume = float(evt.get("volume", 0))
            
            for m in evt.get("markets", []):
                prices = self._parse_json_field(m.get("outcomePrices", "[]"))
                clob_tokens = self._parse_json_field(m.get("clobTokenIds", "[]"))
                yes_price = float(prices[0]) if isinstance(prices, list) and len(prices) > 0 else 0
                no_price = float(prices[1]) if isinstance(prices, list) and len(prices) > 1 else 0
                
                market_info = {
                    "market_id": m.get("id", ""),
                    "question": m.get("question", ""),
                    "slug": m.get("slug", ""),
                    "condition_id": m.get("conditionId", ""),
                    "yes_token_id": clob_tokens[0] if isinstance(clob_tokens, list) and len(clob_tokens) > 0 else "",
                    "no_token_id": clob_tokens[1] if isinstance(clob_tokens, list) and len(clob_tokens) > 1 else "",
                    "yes_price": yes_price,
                    "no_price": no_price,
                    "volume": float(m.get("volume", 0)),
                    "liquidity": float(m.get("liquidity", 0)),
                    "open_interest": float(evt.get("openInterest", 0)),
                    "event_title": evt_title,
                    "event_slug": evt_slug,
                    "event_id": evt.get("id", ""),
                    "end_date": m.get("endDate"),
                    "active": not m.get("closed", False),
                    "closed": m.get("closed", False),
                }
                markets.append(market_info)
        
        # 按成交量排序
        markets.sort(key=lambda x: float(x.get("volume", 0) or 0), reverse=True)
        print(f"  找到 {len(markets)} 个市场")
        return markets
    
    @staticmethod
    def _is_real_weather_market(market: dict) -> bool:
        """判断是否是真正的天气预测市场（排除体育、政治、自然灾害等）"""
        question = market.get("question", "").lower()
        event_title = market.get("event_title", "").lower()
        
        # 排除体育赛事（WNBA/NBA/NFL/NHL等）
        sports_keywords = [
            "storm vs", "aces", "liberty", "mercury", "mystics", "fever", "lynx",
            "wing", "dream", "sky", "spark", "sun", "valkyries",
            "nba", "wnba", "nfl", "mlb", "nhl", "ncaa", "soccer", "football",
            "basketball", "baseball", "hockey", "tennis", "boxing", "ufc",
            "point spread", "over/under", "o/u ", "moneyline",
            "touchdown", "goal", "quarter", "inning", "finals",
            "stanley cup", "world cup", "championship",
            "heat vs", "mavericks vs", "knicks", "spurs",
        ]
        for kw in sports_keywords:
            if kw in question:
                return False
        
        # 排除非天气事件（自然灾害、政治、科技等）
        non_weather_keywords = [
            "natural disaster", "volcano eruption", "earthquake", "tsunami",
            "asteroid", "nuclear", "recession", "election", "president",
            "bitcoin", "crypto", "stock market", "fed", "interest rate",
            "cpi", "inflation", "gdp", "unemployment",
            "ai ", "artificial intelligence", "spacex", "nasa ",
            "covid", "pandemic", "war ", "conflict", "invasion",
            "elon", "trump", "biden", "putin", "xi ",
            "bill", "law", "regulation", "supreme court",
            "oscar", "grammy", "emmy", "super bowl",
            "seattle storm", "las vegas aces", "new york liberty",
            "airdrop", "gta", "rihanna", "playboi carti", "jesus christ",
            "harvey weinstein", "sentenced", "prison time",
            "stanley cup", "nhl", "fifa", "world cup",
            "ipo", "kraken", "macron", "ukraine", "nato", "starmer",
        ]
        for kw in non_weather_keywords:
            if kw in question or kw in event_title:
                return False
        
        # 必须包含天气相关关键词
        weather_keywords = [
            "temperature", "precipitation", "rain", "snow", "wind",
            "humidity", "weather", "°c", "°f", "celsius", "fahrenheit",
            "hurricane", "tornado", "storm", "heat", "cold",
            "high temp", "low temp", "record high", "record low",
            "inches of", "mm of", "precip",
        ]
        
        # 检查事件标题或问题
        combined = f"{question} {event_title}"
        has_weather = any(kw in combined for kw in weather_keywords)
        
        return has_weather

    def collect_all_weather_markets(self) -> list[dict]:
        """搜索多个天气关键词，汇总去重，并过滤真正的天气市场
        
        使用精确的城市+天气组合搜索来找活跃的实时市场，
        而不仅仅是"weather"这种宽泛关键词。
        """
        all_markets = {}
        
        # 使用更精准的搜索词组合来找到活跃的实时天气市场
        city_queries = [
            "temperature new york", "temperature paris", "temperature london",
            "temperature tokyo", "temperature seoul", "temperature hong kong",
            "temperature los angeles", "temperature chicago", "temperature berlin",
            "rain new york", "rain paris", "rain london", "rain seattle",
            "precipitation hong kong", "precipitation london", "precipitation seattle",
            "hurricane", "heat wave", "snow", "wind",
        ]
        
        for q in city_queries:
            try:
                markets = self.search_weather_markets(q)
                for m in markets:
                    slug = m.get("slug", "")
                    if slug and slug not in all_markets:
                        if self._is_real_weather_market(m):
                            all_markets[slug] = m
            except:
                pass
        
        result = list(all_markets.values())
        result.sort(key=lambda x: float(x.get("volume", 0) or 0), reverse=True)
        print(f"\n🌤️ 过滤后: {len(result)} 个真正的天气市场 (含 {'/'.join(city_queries[:3])} 等)")
        return result
    
    def get_market_detail(self, slug: str) -> Optional[dict]:
        """获取单个市场详情"""
        data = self._get(f"{POLYMARKET_GAMMA}/markets?slug={urllib.parse.quote(slug)}")
        if not data or not isinstance(data, list) or len(data) == 0:
            print(f"  未找到市场: {slug}")
            return None
        
        m = data[0]
        prices = self._parse_json_field(m.get("outcomePrices", "[]"))
        clob_tokens = self._parse_json_field(m.get("clobTokenIds", "[]"))
        
        return {
            "market_id": m.get("id", ""),
            "question": m.get("question", ""),
            "slug": m.get("slug", ""),
            "condition_id": m.get("conditionId", ""),
            "yes_token_id": clob_tokens[0] if isinstance(clob_tokens, list) and len(clob_tokens) > 0 else "",
            "no_token_id": clob_tokens[1] if isinstance(clob_tokens, list) and len(clob_tokens) > 1 else "",
            "yes_price": float(prices[0]) if isinstance(prices, list) and len(prices) > 0 else 0,
            "no_price": float(prices[1]) if isinstance(prices, list) and len(prices) > 1 else 0,
            "volume": float(m.get("volume", 0)),
            "liquidity": float(m.get("liquidity", 0)),
            "open_interest": 0,
            "event_title": "",
            "event_slug": m.get("slug", ""),
            "event_id": "",
            "end_date": m.get("endDate"),
            "active": not m.get("closed", False),
            "closed": m.get("closed", False),
        }
    
    def get_order_book(self, token_id: str) -> Optional[OrderBook]:
        """获取订单簿"""
        book_data = self._get(f"{POLYMARKET_CLOB}/book?token_id={token_id}")
        if not book_data or "bids" not in book_data:
            return None
        
        bids_data = book_data.get("bids", [])
        asks_data = book_data.get("asks", [])
        
        # 检查是否有真实流动性（非0价格、非0大小的订单）
        has_liquidity = False
        for side in [bids_data, asks_data]:
            for level in side[:3]:
                try:
                    if float(level.get("price", 0)) > 0 and float(level.get("size", 0)) > 0:
                        has_liquidity = True
                        break
                except:
                    pass
            if has_liquidity:
                break
        
        if not has_liquidity:
            return None
        
        bids = [
            OrderBookLevel(price=float(b["price"]), size=float(b["size"]))
            for b in bids_data if float(b.get("price", 0)) > 0
        ]
        asks = [
            OrderBookLevel(price=float(a["price"]), size=float(a["size"]))
            for a in asks_data if float(a.get("price", 0)) > 0
        ]
        
        if not bids or not asks:
            return None
        
        last_price = book_data.get("last_trade_price")
        if last_price:
            last_price = float(last_price)
        
        return OrderBook(
            token_id=token_id,
            bids=bids,
            asks=asks,
            last_trade_price=last_price,
        )
    
    def get_price_history(self, condition_id: str, interval: str = None, fidelity: int = None) -> list[dict]:
        """获取价格历史"""
        interval = interval or PRICE_HISTORY_INTERVAL
        fidelity = fidelity or PRICE_HISTORY_FIDELITY
        data = self._get(
            f"{POLYMARKET_CLOB}/prices-history?"
            f"market={condition_id}&interval={interval}&fidelity={fidelity}"
        )
        return data.get("history", [])
    
    def get_mid_price(self, token_id: str) -> Optional[float]:
        """获取中间价"""
        data = self._get(f"{POLYMARKET_CLOB}/midpoint?token_id={token_id}")
        if data and "mid" in data:
            return float(data["mid"])
        return None
    
    def get_spread(self, token_id: str) -> Optional[float]:
        """获取价差"""
        data = self._get(f"{POLYMARKET_CLOB}/spread?token_id={token_id}")
        if data and "spread" in data:
            return float(data["spread"])
        return None
    
    def collect_and_save(self, query: str = "weather", save_history: bool = True):
        """完整的采集流程：搜索 → 获取详情 → 保存到数据库"""
        print(f"\n{'='*50}")
        print(f"🌤  Polymarket 天气市场数据采集")
        print(f"📅  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print(f"{'='*50}\n")
        
        # 1. 搜索所有天气市场
        markets = self.collect_all_weather_markets()
        
        if not markets:
            print("❌ 未找到任何天气市场")
            return []
        
        # 2. 保存市场快照和基本信息
        saved_count = 0
        for m in markets:
            try:
                self.db.save_market_snapshot(m)
                self.db.upsert_market_info(m)
                saved_count += 1
            except Exception as e:
                print(f"  ⚠ 保存失败 ({m.get('slug', '?')}): {e}")
        
        print(f"\n💾 已保存 {saved_count}/{len(markets)} 个市场快照")
        
        # 3. 筛选活跃市场：价格在1%-99%之间+有成交量
        # 注意：Gamma API 返回的 outcomePrices 是已结算/当前价格
        # 我们用这个来判断是否活跃，再尝试获取 CLOB 实时数据
        active = []
        for m in markets:
            yes_p = m.get("yes_price", 0)
            vol = float(m.get("volume", 0) or 0)
            # 价格在1%-99%之间 — 说明市场未结算
            if 0.01 < yes_p < 0.99:
                active.append(m)
        
        # 如果不够20个，加入一些高成交量但价格极端的（可能是即将到期的）
        if len(active) < 20:
            for m in markets:
                yes_p = m.get("yes_price", 0)
                vol = float(m.get("volume", 0) or 0)
                if yes_p <= 0.01 or yes_p >= 0.99:
                    if vol > 50000 and m not in active:
                        active.append(m)
        
        active.sort(key=lambda x: float(x.get("volume", 0) or 0), reverse=True)
        active = active[:20]
        
        print(f"\n📈 获取 {len(active)} 个活跃市场的实时数据...")
        
        market_data = {}
        for i, m in enumerate(active, 1):
            slug = m.get("slug", "")
            question = m.get("question", "")[:50]
            yes_price = m.get("yes_price", 0)
            vol = float(m.get("volume", 0) or 0)
            token_id = m.get("yes_token_id", "")
            cond_id = m.get("condition_id", "")
            
            print(f"\n  [{i}/{len(active)}] {question}")
            print(f"     Gamma价: {yes_price*100:.1f}% | 成交量: ${vol/1000:.1f}K")
            
            # 如果 token_id 存在，尝试获取 CLOB 实时数据
            has_clob = False
            if token_id:
                # 获取中间价
                mid = self.get_mid_price(token_id)
                if mid is not None and 0.001 < mid < 0.999:
                    m["current_price"] = mid
                    m["midpoint"] = mid
                    print(f"     实时中间价: {mid*100:.1f}%")
                    has_clob = True
                
                # 获取订单簿（检查是否有真实流动性）
                ob = self.get_order_book(token_id)
                if ob and ob.bids and ob.asks:
                    bid = ob.best_bid
                    ask = ob.best_ask
                    mid_price = ob.mid_price or ((bid + ask) / 2)
                    spread_pct = (ask - bid) / mid_price * 100 if mid_price > 0 else 0
                    
                    # 只有价差不太离谱时才用 CLOB 价格
                    if spread_pct < 50:  # 价差小于50%才视为有流动性
                        m["bid_price"] = bid
                        m["ask_price"] = ask
                        m["mid_price"] = mid_price
                        m["spread"] = (ask - bid) / mid_price if mid_price > 0 else 0
                        m["imbalance"] = ob.market_imbalance
                        print(f"     订单簿: 买{bid:.3f} → 卖{ask:.3f} (价差{spread_pct:.2f}%)")
                        has_clob = True
                        if m.get("current_price") is None:
                            m["current_price"] = mid_price
                    else:
                        print(f"     订单簿: 流动性差(价差{spread_pct:.0f}%)，使用Gamma价")
                else:
                    print(f"     订单簿: 无流动性")
            
            # 如果没有有意义的 CLOB 数据，使用 Gamma 价格作为 fallback
            if not has_clob and 0.01 < yes_price < 0.99:
                m["current_price"] = yes_price
                print(f"     使用Gamma价格: {yes_price*100:.1f}%")
            
            # 获取价格历史
            if cond_id:
                for interval, fidelity in [("1d", 50), ("1w", 100), ("1m", 200)]:
                    history = self.get_price_history(cond_id, interval=interval, fidelity=fidelity)
                    if history and len(history) >= 3:
                        self.db.save_price_history(slug, history)
                        prices_f = [float(h["p"]) for h in history]
                        m["price_history"] = history
                        print(f"     历史 ({interval}): {len(history)} 个点 | 范围 {min(prices_f)*100:.1f}%-{max(prices_f)*100:.1f}%")
                        break
                else:
                    print(f"     历史: 无有效数据")
            
            time.sleep(0.4)
        
        # 保存更新后的市场快照
        self.save_market_snapshot(markets)
        
        print(f"\n✅ 采集完成: {len(active)} 个活跃市场已更新")
        return markets

    def save_market_snapshot(self, markets: list):
        """保存当前市场快照到缓存（保持向后兼容）"""
        snapshot = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "markets": markets,
        }
        with open(MARKET_CACHE_FILE, "w") as f:
            json.dump(snapshot, f, indent=2, default=str)
    
    def collect_live_prices(self) -> list[dict]:
        """快速采集所有跟踪市场的最新价格（轻量）"""
        markets = self.db.get_tracked_markets()
        signals_data = []
        
        print(f"📡 更新 {len(markets)} 个市场的实时价格...")
        for m in markets:
            slug = m["market_slug"]
            detail = self.get_market_detail(slug)
            if detail:
                self.db.save_market_snapshot(detail)
                signals_data.append(detail)
                print(f"  ✓ {detail['question'][:40]}: {detail['yes_price']*100:.1f}%")
            time.sleep(0.3)
        
        return signals_data
