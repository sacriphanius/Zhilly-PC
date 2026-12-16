import asyncio
import html
import json
import re
import shutil
import urllib.parse

import aiohttp

from mcp.registry import McpRegistry


async def _search_youtube(query: str, limit: int) -> list[dict]:
    if not shutil.which("yt-dlp"):
        return []
    proc = await asyncio.create_subprocess_exec(
        "yt-dlp",
        "--flat-playlist",
        "--dump-json",
        f"ytsearch{limit}:{query}",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    out, _ = await proc.communicate()
    results = []
    for idx, line in enumerate(out.decode("utf-8", errors="replace").splitlines(), 1):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
            vid_id = item.get("id", "")
            url = item.get("webpage_url") or (f"https://www.youtube.com/watch?v={vid_id}" if vid_id else "")
            results.append(
                {
                    "index": idx,
                    "title": item.get("title", ""),
                    "channel": item.get("channel") or item.get("uploader", ""),
                    "url": url,
                }
            )
        except json.JSONDecodeError:
            continue
    return results


async def _search_duckduckgo(query: str, limit: int) -> list[dict]:
    url = f"https://html.duckduckgo.com/html/?q={urllib.parse.quote_plus(query)}"
    headers = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"}
    async with aiohttp.ClientSession(headers=headers) as session:
        async with session.get(url, timeout=aiohttp.ClientTimeout(total=10)) as resp:
            body = await resp.text()

    pattern = re.compile(r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', re.S)
    results = []
    for idx, (href, raw_title) in enumerate(pattern.findall(body), 1):
        title = html.unescape(re.sub(r"<[^>]+>", "", raw_title)).strip()
        if "uddg=" in href:
            parsed = urllib.parse.parse_qs(urllib.parse.urlparse(href).query)
            href = parsed.get("uddg", [href])[0]
        results.append({"index": idx, "title": title, "url": href})
        if len(results) >= limit:
            break
    return results


def register_web_tools(registry: McpRegistry) -> None:
    async def search_web_links(query: str, source: str = "web", limit: int = 5) -> str:
        limit = max(1, min(limit, 10))
        if source == "youtube":
            results = await _search_youtube(query, limit)
            if not results:
                return "YouTube araması yapılamadı ('yt-dlp' kurulu olmayabilir) veya sonuç bulunamadı."
            return json.dumps(results, ensure_ascii=False)

        results = await _search_duckduckgo(query, limit)
        if not results:
            return "Arama sonucu bulunamadı."
        return json.dumps(results, ensure_ascii=False)

    async def fetch_page_text(url: str, max_chars: int = 3000) -> str:
        if not url.startswith(("http://", "https://")):
            return "Hata: Yalnızca http:// veya https:// adresleri okunabilir."
        headers = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"}
        async with aiohttp.ClientSession(headers=headers) as session:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                if resp.status != 200:
                    return f"Sayfa okunamadı (HTTP {resp.status})."
                raw = await resp.text(errors="replace")

        cleaned = re.sub(r"<(script|style|noscript)[^>]*>.*?</\1>", " ", raw, flags=re.S | re.I)
        cleaned = re.sub(r"<[^>]+>", " ", cleaned)
        cleaned = html.unescape(re.sub(r"\s+", " ", cleaned)).strip()
        return cleaned[:max(500, min(max_chars, 5000))]

    async def read_current_page(max_chars: int = 4000) -> str:
        if not shutil.which("xdotool"):
            return "Hata: 'xdotool' kurulu değil."
        await (await asyncio.create_subprocess_exec(
            "xdotool", "key", "--clearmodifiers", "ctrl+l",
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL
        )).wait()
        await asyncio.sleep(0.1)
        await (await asyncio.create_subprocess_exec(
            "xdotool", "key", "--clearmodifiers", "ctrl+c",
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL
        )).wait()
        await asyncio.sleep(0.1)
        proc = await asyncio.create_subprocess_exec(
            "qdbus", "org.kde.klipper", "/klipper", "getClipboardContents",
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL
        )
        out, _ = await proc.communicate()
        url = out.decode("utf-8", errors="replace").strip()
        if url.startswith(("http://", "https://")):
            text = await fetch_page_text(url, max_chars=max_chars)
            return f"URL: {url}\n\nİçerik:\n{text}"
        return "Aktif pencerede geçerli bir web URL'si alınamadı; ekran metni için read_screen kullanın."

    async def rate_lookup(amount: float = 1.0, base: str = "USD", target: str = "TRY") -> str:
        b = base.strip().upper()
        t = target.strip().upper()
        crypto_map = {
            "BTC": "bitcoin",
            "ETH": "ethereum",
            "SOL": "solana",
            "BNB": "binancecoin",
            "XRP": "ripple",
            "DOGE": "dogecoin",
            "AVAX": "avalanche-2",
            "TON": "the-open-network",
        }
        async with aiohttp.ClientSession(headers={"User-Agent": "Zhilly/1.0"}) as session:
            if b in crypto_map:
                cid = crypto_map[b]
                vs = t.lower()
                url = f"https://api.coingecko.com/api/v3/simple/price?ids={cid}&vs_currencies={vs},usd"
                async with session.get(url, timeout=aiohttp.ClientTimeout(total=8)) as resp:
                    if resp.status != 200:
                        return f"Kripto verisi alınamadı (HTTP {resp.status})."
                    data = await resp.json()
                price = data.get(cid, {}).get(vs)
                if price is None:
                    return f"{b} için {t} fiyatı bulunamadı."
                return json.dumps(
                    {"amount": amount, "base": b, "target": t, "unit_price": price, "total": round(amount * price, 4)},
                    ensure_ascii=False,
                )

            url = f"https://open.er-api.com/v6/latest/{urllib.parse.quote(b)}"
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=8)) as resp:
                if resp.status != 200:
                    return f"Döviz verisi alınamadı (HTTP {resp.status})."
                data = await resp.json()
            rate = (data.get("rates") or {}).get(t)
            if rate is None:
                return f"{b} -> {t} kuru bulunamadı."
            return json.dumps(
                {"amount": amount, "base": b, "target": t, "rate": rate, "total": round(amount * rate, 2)},
                ensure_ascii=False,
            )

    registry.register(
        "search_web_links",
        "Web (DuckDuckGo) veya YouTube araması yapıp numaralı başlık ve URL listesi döndürür; seçilen URL window_app(open_url) ile açılabilir.",
        {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "source": {"type": "string", "enum": ["web", "youtube"]},
                "limit": {"type": "integer"},
            },
            "required": ["query"],
        },
        search_web_links,
    )
    registry.register(
        "fetch_page_text",
        "Verilen web sayfasının (rehber, makale, doküman) metin içeriğini okuyup özetlenmek üzere döndürür.",
        {
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "max_chars": {"type": "integer"},
            },
            "required": ["url"],
        },
        fetch_page_text,
    )
    registry.register(
        "read_current_page",
        "Açık tarayıcı sekmesindeki URL'yi alıp sayfa içeriğini (herhangi bir dilde) tam metin olarak okur; çeviri ve özetleme için kullanılır.",
        {
            "type": "object",
            "properties": {
                "max_chars": {"type": "integer"},
            },
        },
        read_current_page,
    )
    registry.register(
        "rate_lookup",
        "Anlık döviz (USD, EUR, GBP -> TRY vb.) ve kripto (BTC, ETH, SOL vb.) kur/fiyat çevirisi yapar.",
        {
            "type": "object",
            "properties": {
                "amount": {"type": "number"},
                "base": {"type": "string"},
                "target": {"type": "string"},
            },
            "required": ["base"],
        },
        rate_lookup,
    )
