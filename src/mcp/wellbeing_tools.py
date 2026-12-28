import asyncio
import html as html_lib
import json
import re
import time
import urllib.parse
from collections import Counter
from pathlib import Path
from typing import Any, Callable

import aiohttp

from mcp.registry import McpRegistry

JOURNAL_FILE = Path.home() / ".config" / "zhilly-pc" / "wellbeing_journal.jsonl"
TRUSTED_DOMAINS = (
    "apa.org",
    "psychologytoday.com",
    "positivepsychology.com",
    "nhs.uk",
    "mind.org.uk",
    "schematherapy.com",
    "healthline.com",
    "verywellmind.com",
    "tr.wikipedia.org",
    "en.wikipedia.org",
)
CRISIS_KEYWORDS = (
    "intihar", "kendime zarar", "ölmek istiyorum", "yaşamak istemiyorum",
    "suicide", "kill myself", "self-harm", "end my life",
)
CRISIS_MSG = (
    "Şu an çok zor bir andan geçiyor olabilirsin. Zhilly bir uzman değildir; "
    "lütfen hemen güvendiğin bir yakınına ulaş veya profesyonel destek hatlarını ara: "
    "Türkiye Acil: 112 / Sosyal Destek: 183 | Uluslararası: findahelpline.com"
)


def _has_crisis(text: str) -> bool:
    low = (text or "").lower()
    return any(k in low for k in CRISIS_KEYWORDS)


def _clean_html(raw: str) -> str:
    txt = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw, flags=re.S | re.I)
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = html_lib.unescape(txt)
    return re.sub(r"\s+", " ", txt).strip()


def register_wellbeing_tools(
    registry: McpRegistry,
    on_breath: Callable[[str, float], None] | None = None,
    on_toast: Callable[[str, str], None] | None = None,
) -> None:
    breath_state: dict[str, Any] = {"task": None}

    def _read_entries() -> list[dict[str, Any]]:
        if not JOURNAL_FILE.exists():
            return []
        items: list[dict[str, Any]] = []
        for line in JOURNAL_FILE.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                items.append(json.loads(line))
            except Exception:
                continue
        return items

    async def mood_journal(
        action: str = "list",
        trigger: str = "",
        thought: str = "",
        emotion: str = "",
        intensity: int = 50,
        schema_or_mode: str = "",
        reframe: str = "",
        limit: int = 10,
        confirmed: bool = False,
    ) -> str:
        combined = " ".join([trigger, thought, emotion, reframe])
        if _has_crisis(combined):
            return CRISIS_MSG

        if action == "log":
            if not any(x.strip() for x in (trigger, thought, emotion)):
                return "Kayıt için en az bir tetikleyici, düşünce veya duygu belirtin."
            entry = {
                "ts": int(time.time()),
                "date": time.strftime("%Y-%m-%d %H:%M"),
                "trigger": trigger.strip(),
                "thought": thought.strip(),
                "emotion": emotion.strip(),
                "intensity": max(0, min(100, int(intensity))),
                "schema_or_mode": schema_or_mode.strip(),
                "reframe": reframe.strip(),
            }
            JOURNAL_FILE.parent.mkdir(parents=True, exist_ok=True)
            with JOURNAL_FILE.open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
            return f"Duygu/şema günlüğüne kaydedildi ({entry['date']})."

        if action == "list":
            entries = _read_entries()
            if not entries:
                return "Henüz kayıtlı duygu/şema günlüğü yok."
            n = max(1, min(30, int(limit)))
            lines = [f"Son {min(n, len(entries))} günlük kaydı:"]
            for e in entries[-n:]:
                sch = f" | Mod/Şema: {e['schema_or_mode']}" if e.get("schema_or_mode") else ""
                lines.append(
                    f"- [{e.get('date')}] Duygu: {e.get('emotion') or '-'} ({e.get('intensity', 0)}/100){sch} | Tetikleyici: {e.get('trigger') or '-'}"
                )
            return "\n".join(lines)

        if action == "summary":
            entries = _read_entries()
            if not entries:
                return "Özetlenecek günlük kaydı yok."
            cutoff = time.time() - 30 * 86400
            recent = [e for e in entries if e.get("ts", 0) >= cutoff] or entries
            emos = Counter(e.get("emotion", "").lower() for e in recent if e.get("emotion"))
            schemas = Counter(e.get("schema_or_mode", "") for e in recent if e.get("schema_or_mode"))
            avg_int = sum(int(e.get("intensity", 0)) for e in recent) / max(1, len(recent))
            top_emos = ", ".join(f"{k} ({v})" for k, v in emos.most_common(4)) or "-"
            top_sch = ", ".join(f"{k} ({v})" for k, v in schemas.most_common(4)) or "-"
            return (
                f"Son {len(recent)} kaydın özeti:\n"
                f"- Ortalama yoğunluk: {avg_int:.0f}/100\n"
                f"- En sık duygular: {top_emos}\n"
                f"- En sık şema/modlar: {top_sch}"
            )

        if action == "clear":
            if not confirmed:
                return "Günlüğü silmek için confirmed=true ile onaylayın."
            if JOURNAL_FILE.exists():
                JOURNAL_FILE.unlink()
            return "Duygu/şema günlüğü temizlendi."

        return f"Bilinmeyen mood_journal eylemi: {action}"

    async def grounding_mode(action: str = "start_breath", pattern: str = "4-7-8", cycles: int = 3) -> str:
        if action == "grounding_54321":
            return (
                "5-4-3-2-1 Topraklama Egzersizi:\n"
                "1) Gördüğün 5 şeyi söyle.\n"
                "2) Dokunduğun 4 şeyi hisset.\n"
                "3) Duyduğun 3 sesi fark et.\n"
                "4) Kokladığın 2 kokuyu fark et.\n"
                "5) Tattığın 1 tadı veya derin bir nefesi fark et."
            )

        if action == "stop":
            t = breath_state["task"]
            if t is not None and not t.done():
                t.cancel()
            breath_state["task"] = None
            if on_breath:
                on_breath("clear", 0.0)
            return "Nefes egzersizi durduruldu."

        if action == "start_breath":
            t = breath_state["task"]
            if t is not None and not t.done():
                t.cancel()
            cyc = max(1, min(10, int(cycles)))
            phases = (
                [("inhale", 4), ("hold", 4), ("exhale", 4), ("hold", 4)]
                if pattern == "box"
                else [("inhale", 4), ("hold", 7), ("exhale", 8)]
            )

            async def _run_breath() -> None:
                try:
                    for _ in range(cyc):
                        for ph, secs in phases:
                            steps = max(1, int(secs * 5))
                            for s in range(steps):
                                prog = (s + 1) / steps
                                if on_breath:
                                    on_breath(ph, prog)
                                await asyncio.sleep(0.2)
                    if on_breath:
                        on_breath("clear", 0.0)
                    if on_toast:
                        on_toast("Nefes Egzersizi", "Egzersiz tamamlandı.")
                except asyncio.CancelledError:
                    if on_breath:
                        on_breath("clear", 0.0)

            breath_state["task"] = asyncio.create_task(_run_breath())
            if on_toast:
                on_toast("Nefes Egzersizi", f"{pattern} ritmi ({cyc} tur) başladı — gözleri takip edin.")
            return f"Nefes egzersizi başlatıldı ({pattern}, {cyc} tur). Göz vizöründeki daireyi takip edin."

        return f"Bilinmeyen grounding_mode eylemi: {action}"

    async def wellbeing_research(query: str, max_sources: int = 2) -> str:
        q = query.strip()
        if not q:
            return "Hata: 'query' boş."
        if _has_crisis(q):
            return CRISIS_MSG

        n_src = max(1, min(3, int(max_sources)))
        site_filter = " OR ".join(f"site:{d}" for d in TRUSTED_DOMAINS[:6])
        ddg_url = f"https://html.duckduckgo.com/html/?q={urllib.parse.quote_plus(f'{q} ({site_filter})')}"
        headers = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) ZhillyPC/2.1"}
        urls: list[str] = []

        async with aiohttp.ClientSession(headers=headers) as session:
            try:
                async with session.get(ddg_url, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                    if resp.status == 200:
                        body = await resp.text(errors="replace")
                        for m in re.finditer(r'uddg=([^"&]+)', body):
                            u = urllib.parse.unquote(m.group(1))
                            if any(d in u for d in TRUSTED_DOMAINS) and u not in urls:
                                urls.append(u)
                            if len(urls) >= n_src:
                                break
            except Exception:
                pass

            if not urls:
                wiki_api = (
                    "https://tr.wikipedia.org/w/api.php?action=query&list=search"
                    f"&srsearch={urllib.parse.quote_plus(q)}&srlimit=2&format=json"
                )
                try:
                    async with session.get(wiki_api, timeout=aiohttp.ClientTimeout(total=8)) as resp:
                        if resp.status == 200:
                            data = await resp.json()
                            for item in (data.get("query") or {}).get("search") or []:
                                title = urllib.parse.quote(str(item.get("title") or "").replace(" ", "_"))
                                if title:
                                    urls.append(f"https://tr.wikipedia.org/wiki/{title}")
                except Exception:
                    pass

            if not urls:
                return f"'{q}' için güvenilir psikoloji/terapi kaynaklarında sonuç bulunamadı."

            excerpts: list[str] = []
            for u in urls[:n_src]:
                try:
                    async with session.get(u, timeout=aiohttp.ClientTimeout(total=10)) as r:
                        if r.status == 200:
                            txt = _clean_html(await r.text(errors="replace"))
                            if txt:
                                excerpts.append(f"[Kaynak: {u}]\n{txt[:1400]}")
                except Exception:
                    continue

        if not excerpts:
            return f"Kaynak bağlantıları bulundu ancak içerik okunamadı: {', '.join(urls)}"
        return (
            "Not: Zhilly klinik teşhis veya terapi yerine geçmez; aşağıdaki güvenilir kaynak özetleri bilgilendirme ve öz-farkındalık amaçlıdır.\n\n"
            + "\n\n---\n\n".join(excerpts)
        )

    registry.register(
        "mood_journal",
        "Tamamen yerel bilgisayarda şema terapisi / BDT uyumlu duygu, tetikleyici ve düşünce günlüğü tutar (log), listeler (list), örüntü özeti çıkarır (summary) veya temizler (clear).",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["log", "list", "summary", "clear"]},
                "trigger": {"type": "string"},
                "thought": {"type": "string"},
                "emotion": {"type": "string"},
                "intensity": {"type": "integer"},
                "schema_or_mode": {"type": "string"},
                "reframe": {"type": "string"},
                "limit": {"type": "integer"},
                "confirmed": {"type": "boolean"},
            },
            "required": ["action"],
        },
        mood_journal,
    )
    registry.register(
        "grounding_mode",
        "Göz vizöründe görsel rehberli nefes egzersizi (4-7-8 veya box) başlatır/durdurur veya 5-4-3-2-1 duyusal topraklama adımlarını verir.",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["start_breath", "stop", "grounding_54321"]},
                "pattern": {"type": "string", "enum": ["4-7-8", "box"]},
                "cycles": {"type": "integer"},
            },
            "required": ["action"],
        },
        grounding_mode,
    )
    registry.register(
        "wellbeing_research",
        "Şema terapisi, BDT (CBT) veya psikoloji konularında güvenilir online kaynakları (APA, Psychology Today, NHS, Wikipedia vb.) tarayıp alıntı ve kaynak linkleriyle özet döndürür.",
        {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "max_sources": {"type": "integer"},
            },
            "required": ["query"],
        },
        wellbeing_research,
    )
