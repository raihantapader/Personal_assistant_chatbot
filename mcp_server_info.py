#!/usr/bin/env python3
"""
MCP Info Server — 100% LIVE data via RSS feeds + public APIs.
No API keys needed. All news pulled fresh on every request.
"""
import asyncio, sys, json, re, urllib.request, urllib.parse
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent
from datetime import datetime

server = Server("info-server")

# ── RSS Feed Registry ─────────────────────────────────────────────────────────
RSS = {
    "world": [
        ("BBC World",   "https://feeds.bbci.co.uk/news/world/rss.xml"),
        ("Al Jazeera",  "https://www.aljazeera.com/xml/rss/all.xml"),
        ("Google News", "https://news.google.com/rss/headlines?hl=en-US&gl=US&ceid=US:en"),
    ],
    "tech": [
        ("TechCrunch",   "https://techcrunch.com/feed/"),
        ("Ars Technica", "https://feeds.arstechnica.com/arstechnica/technology-lab"),
        ("BBC Tech",     "https://feeds.bbci.co.uk/news/technology/rss.xml"),
        ("ZDNet",        "https://www.zdnet.com/news/rss.xml"),
        ("The Verge",    "https://www.theverge.com/rss/index.xml"),
    ],
    "ai": [
        ("VentureBeat AI", "https://venturebeat.com/category/ai/feed/"),
        ("TechCrunch AI",  "https://techcrunch.com/tag/artificial-intelligence/feed/"),
        ("Google AI News", "https://news.google.com/rss/search?q=artificial+intelligence+AI+2026&hl=en-US&gl=US&ceid=US:en"),
        ("Wired AI",       "https://www.wired.com/feed/tag/artificial-intelligence/rss"),
    ],
    "science": [
        ("MIT Tech Review", "https://www.technologyreview.com/feed/"),
        ("Wired",           "https://www.wired.com/feed/rss"),
        ("InfoQ",           "https://feed.infoq.com"),
    ],
    "dev": [
        ("dev.to",     "https://dev.to/feed"),
        ("HackerNoon", "https://hackernoon.com/feed"),
        ("InfoQ",      "https://feed.infoq.com"),
    ],
}

# ── HTTP + RSS Helpers ────────────────────────────────────────────────────────

def _http_get(url: str, timeout=12) -> str:
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept": "application/rss+xml, application/xml, text/xml, */*",
        "Cache-Control": "no-cache",
    })
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "ignore")

def _fetch_json(url: str, timeout=12) -> dict | list:
    raw = _http_get(url, timeout)
    return json.loads(raw)

def _clean(text: str) -> str:
    """Strip HTML tags and fix entities."""
    text = re.sub(r"<[^>]+>", "", text)
    text = text.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    text = text.replace("&#39;", "'").replace("&quot;", '"').replace("&nbsp;", " ")
    return text.strip()

def _parse_rss(raw: str, limit: int = 10) -> list[dict]:
    """Parse RSS/Atom XML → list of {title, link, date, summary, source}."""
    items = re.findall(r"<item>(.*?)</item>", raw, re.DOTALL)
    if not items:
        items = re.findall(r"<entry>(.*?)</entry>", raw, re.DOTALL)

    results = []
    for item in items[:limit]:
        # Title
        tm = re.search(r"<title><!\[CDATA\[(.*?)\]\]>|<title[^>]*>(.*?)</title>", item, re.DOTALL)
        title = _clean((tm.group(1) or tm.group(2) or "") if tm else "")

        # Link
        lm = re.search(r"<link>(https?://[^<\s]+)</link>|<link[^>]+href=[\"'](https?://[^\"']+)", item, re.DOTALL)
        link = ((lm.group(1) or lm.group(2) or "").strip()) if lm else ""

        # Date
        dm = re.search(r"<pubDate>(.*?)</pubDate>|<published>(.*?)</published>|<updated>(.*?)</updated>", item, re.DOTALL)
        date = _clean((dm.group(1) or dm.group(2) or dm.group(3) or "") if dm else "")

        # Summary
        sm = re.search(
            r"<description><!\[CDATA\[(.*?)\]\]>|<description[^>]*>(.*?)</description>|<summary[^>]*>(.*?)</summary>",
            item, re.DOTALL
        )
        summary = _clean((sm.group(1) or sm.group(2) or sm.group(3) or "") if sm else "")[:180]

        if title and len(title) > 5:
            results.append({"title": title, "link": link, "date": date[:30], "summary": summary})
    return results

def _rss_category(category: str, total: int = 10) -> list[dict]:
    """Pull from all feeds in a category, merge, deduplicate, return freshest."""
    all_items = []
    for source_name, url in RSS.get(category, []):
        try:
            raw = _http_get(url, timeout=10)
            items = _parse_rss(raw, limit=8)
            for item in items:
                item["source"] = source_name
            all_items.extend(items)
        except Exception:
            continue
    # Deduplicate on first 50 chars of title
    seen, unique = set(), []
    for item in all_items:
        key = item["title"][:50].lower()
        if key not in seen:
            seen.add(key)
            unique.append(item)
    return unique[:total]

def _fmt(items: list[dict], header: str) -> str:
    """Render news list as clean markdown with live timestamp."""
    now = datetime.utcnow().strftime("%B %d, %Y %H:%M UTC")
    if not items:
        return f"{header}\n\n⚠️ No live articles retrieved — check network or try again."
    lines = [f"{header}", f"*Fetched live: {now}*\n"]
    for i, a in enumerate(items, 1):
        lines.append(f"**{i}. {a['title']}**")
        if a.get("summary"):
            lines.append(f"   {a['summary']}...")
        src_line = f"   📰 {a.get('source','')}"
        if a.get("date"):
            src_line += f"  ·  🕐 {a['date']}"
        lines.append(src_line)
        if a.get("link"):
            lines.append(f"   🔗 {a['link']}")
        lines.append("")
    return "\n".join(lines)

# ── Tool Definitions ──────────────────────────────────────────────────────────

@server.list_tools()
async def list_tools() -> list[Tool]:
    empty = {"type": "object", "properties": {}, "required": []}
    return [
        Tool(name="get_top_news",          description="Get TODAY's top world news headlines — live RSS", inputSchema=empty),
        Tool(name="get_ai_news",           description="Get latest AI & machine learning news — live RSS", inputSchema=empty),
        Tool(name="get_tech_news",         description="Get latest technology news — live RSS", inputSchema=empty),
        Tool(name="get_science_news",      description="Get latest science news — live RSS", inputSchema=empty),
        Tool(name="get_dev_news",          description="Get latest software dev news — live RSS", inputSchema=empty),
        Tool(name="get_trending_tech",     description="Get trending technologies from Hacker News + RSS", inputSchema=empty),
        Tool(name="get_ai_research",       description="Get newest AI/ML papers from arXiv — live", inputSchema=empty),
        Tool(name="search_arxiv",          description="Search arXiv research papers by keyword",
             inputSchema={"type":"object","properties":{"query":{"type":"string"},"max_results":{"type":"integer"}},"required":["query"]}),
        Tool(name="get_hacker_news",       description="Get top Hacker News stories right now — live",
             inputSchema={"type":"object","properties":{"limit":{"type":"integer"}},"required":[]}),
        Tool(name="get_github_trending",   description="Get trending GitHub repos today — live",
             inputSchema={"type":"object","properties":{"language":{"type":"string"}},"required":[]}),
        Tool(name="get_crypto_prices",     description="Get live crypto prices from CoinGecko", inputSchema=empty),
        Tool(name="get_stackoverflow_hot", description="Get hot Stack Overflow questions",
             inputSchema={"type":"object","properties":{"tag":{"type":"string"}},"required":[]}),
        Tool(name="get_weather",           description="Get current weather for a city",
             inputSchema={"type":"object","properties":{"city":{"type":"string"}},"required":["city"]}),
        Tool(name="search_wikipedia",      description="Search Wikipedia for any topic",
             inputSchema={"type":"object","properties":{"query":{"type":"string"}},"required":["query"]}),
        Tool(name="get_tech_jobs",         description="Get latest remote tech jobs",
             inputSchema={"type":"object","properties":{"keyword":{"type":"string"}},"required":[]}),
    ]

# ── Tool Handler ──────────────────────────────────────────────────────────────

@server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    def txt(s: str) -> list[TextContent]:
        return [TextContent(type="text", text=str(s))]

    # ── World News ────────────────────────────────────────────────────────
    if name == "get_top_news":
        items = _rss_category("world", total=10)
        return txt(_fmt(items, "🌐 **Top World News Headlines**"))

    # ── AI News ───────────────────────────────────────────────────────────
    elif name == "get_ai_news":
        items = _rss_category("ai", total=10)
        return txt(_fmt(items, "🤖 **Latest AI & Machine Learning News**"))

    # ── Tech News ─────────────────────────────────────────────────────────
    elif name == "get_tech_news":
        items = _rss_category("tech", total=10)
        return txt(_fmt(items, "💻 **Latest Technology News**"))

    # ── Science News ──────────────────────────────────────────────────────
    elif name == "get_science_news":
        items = _rss_category("science", total=8)
        return txt(_fmt(items, "🔬 **Latest Science & Research News**"))

    # ── Dev News ──────────────────────────────────────────────────────────
    elif name == "get_dev_news":
        items = _rss_category("dev", total=8)
        return txt(_fmt(items, "👨‍💻 **Latest Software Development News**"))

    # ── Trending Tech (live via HN + RSS) ─────────────────────────────────
    elif name == "get_trending_tech":
        # Pull live HN top stories as real signal
        hn_items = []
        try:
            ids = _fetch_json("https://hacker-news.firebaseio.com/v0/topstories.json")
            for sid in ids[:5]:
                s = _fetch_json(f"https://hacker-news.firebaseio.com/v0/item/{sid}.json")
                if s and s.get("title"):
                    hn_items.append(f"• {s['title']} (⬆ {s.get('score',0)})")
        except Exception:
            pass
        # Also pull tech RSS
        rss_items = _rss_category("tech", total=5)
        now = datetime.utcnow().strftime("%B %d, %Y %H:%M UTC")
        lines = [f"🔥 **Trending in Tech — Live**", f"*{now}*\n"]
        if hn_items:
            lines.append("**📡 Hacker News Top Right Now:**")
            lines.extend(hn_items)
            lines.append("")
        if rss_items:
            lines.append("**💻 Tech Headlines Right Now:**")
            for a in rss_items:
                lines.append(f"• {a['title']}  —  {a.get('source','')}")
        return txt("\n".join(lines))

    # ── arXiv AI Research ─────────────────────────────────────────────────
    elif name in ("get_ai_research", "search_arxiv"):
        query = arguments.get("query", "large language models 2026")
        max_r = int(arguments.get("max_results", 8))
        q = urllib.parse.quote(query)
        url = (f"https://export.arxiv.org/api/query"
               f"?search_query=all:{q}&start=0&max_results={max_r}"
               f"&sortBy=submittedDate&sortOrder=descending")
        try:
            raw = _http_get(url, timeout=14)
            entries = re.findall(r"<entry>(.*?)</entry>", raw, re.DOTALL)
            now = datetime.utcnow().strftime("%B %d, %Y %H:%M UTC")
            lines = [f"📚 **arXiv Papers — '{query}'**", f"*Fetched live: {now}*\n"]
            for e in entries[:max_r]:
                tm = re.search(r"<title>(.*?)</title>", e, re.DOTALL)
                sm = re.search(r"<summary>(.*?)</summary>", e, re.DOTALL)
                lm = re.search(r"<id>(.*?)</id>", e)
                pm = re.search(r"<published>(.*?)</published>", e)
                t = _clean(tm.group(1)) if tm else "?"
                s = _clean(sm.group(1))[:200] if sm else ""
                l = (lm.group(1) or "").strip() if lm else ""
                p = (pm.group(1) or "")[:10] if pm else ""
                lines.append(f"**{t}**")
                if p: lines.append(f"   📅 Published: {p}")
                if s: lines.append(f"   {s}...")
                if l: lines.append(f"   🔗 {l}")
                lines.append("")
            return txt("\n".join(lines))
        except Exception as ex:
            return txt(f"arXiv error: {ex}")

    # ── Hacker News ───────────────────────────────────────────────────────
    elif name == "get_hacker_news":
        limit = min(int(arguments.get("limit", 12)), 20)
        ids = _fetch_json("https://hacker-news.firebaseio.com/v0/topstories.json")
        now = datetime.utcnow().strftime("%B %d, %Y %H:%M UTC")
        lines = [f"🔥 **Hacker News — Top Stories**", f"*Fetched live: {now}*\n"]
        for i, sid in enumerate(ids[:limit], 1):
            try:
                s = _fetch_json(f"https://hacker-news.firebaseio.com/v0/item/{sid}.json")
                if s and s.get("title"):
                    url = s.get("url") or f"https://news.ycombinator.com/item?id={sid}"
                    score = s.get("score", 0)
                    comments = s.get("descendants", 0)
                    lines.append(f"**{i}. {s['title']}**")
                    lines.append(f"   ⬆ {score} points  💬 {comments} comments")
                    lines.append(f"   🔗 {url}")
                    lines.append("")
            except Exception:
                continue
        return txt("\n".join(lines))

    # ── GitHub Trending ───────────────────────────────────────────────────
    elif name == "get_github_trending":
        lang = arguments.get("language", "")
        lang_q = f"&l={urllib.parse.quote(lang)}" if lang else ""
        now = datetime.utcnow().strftime("%B %d, %Y %H:%M UTC")
        data = None
        for api_url in [
            f"https://github-trending-api.waningflow.com/repositories?since=daily{lang_q}",
            f"https://api.gitterapp.com/repositories?since=daily{lang_q}",
        ]:
            try:
                data = _fetch_json(api_url, timeout=8)
                if isinstance(data, list) and data:
                    break
            except Exception:
                continue
        if isinstance(data, list) and data:
            lines = [f"🚀 **GitHub Trending Today{' — '+lang if lang else ''}**", f"*{now}*\n"]
            for r in data[:10]:
                repo_name = r.get("name") or r.get("fullName", "?")
                desc  = (r.get("description") or "No description")[:100]
                stars = r.get("stars") or r.get("totalStars", "?")
                repo_url = r.get("url") or f"https://github.com/{repo_name}"
                lang_tag = r.get("language") or ""
                lines.append(f"⭐ **{repo_name}** ({stars} stars){' · ' + lang_tag if lang_tag else ''}")
                lines.append(f"   {desc}")
                lines.append(f"   🔗 {repo_url}")
                lines.append("")
            return txt("\n".join(lines))
        return txt(f"GitHub Trending API unavailable. Visit: https://github.com/trending")

    # ── Crypto Prices ─────────────────────────────────────────────────────
    elif name == "get_crypto_prices":
        url = ("https://api.coingecko.com/api/v3/simple/price"
               "?ids=bitcoin,ethereum,solana,binancecoin,cardano,ripple,dogecoin,polkadot"
               "&vs_currencies=usd&include_24hr_change=true&include_last_updated_at=true")
        try:
            data = _fetch_json(url, timeout=12)
            now = datetime.utcnow().strftime("%B %d, %Y %H:%M UTC")
            icons = {"bitcoin":"₿","ethereum":"Ξ","solana":"◎","binancecoin":"BNB",
                     "cardano":"ADA","ripple":"XRP","dogecoin":"DOGE","polkadot":"DOT"}
            lines = [f"💰 **Live Crypto Prices (USD)**", f"*{now}*\n"]
            for coin, vals in data.items():
                price = vals.get("usd", 0)
                chg   = vals.get("usd_24h_change") or 0
                arrow = "📈" if chg >= 0 else "📉"
                icon  = icons.get(coin, coin.upper())
                lines.append(f"{icon} **{coin.title()}**: ${price:,.4f}  {arrow} {chg:+.2f}% (24h)")
            return txt("\n".join(lines))
        except Exception as ex:
            return txt(f"Could not fetch crypto prices: {ex}")

    # ── Stack Overflow ────────────────────────────────────────────────────
    elif name == "get_stackoverflow_hot":
        tag = arguments.get("tag", "")
        tag_q = f"&tagged={urllib.parse.quote(tag)}" if tag else ""
        url = (f"https://api.stackexchange.com/2.3/questions"
               f"?order=desc&sort=hot&site=stackoverflow&pagesize=8{tag_q}&filter=default")
        try:
            data = _fetch_json(url, timeout=10)
            now = datetime.utcnow().strftime("%B %d, %Y %H:%M UTC")
            lines = [f"💬 **Stack Overflow Hot Questions{' ['+tag+']' if tag else ''}**", f"*{now}*\n"]
            for q in data.get("items", []):
                lines.append(f"**{q.get('title','')}**")
                lines.append(f"   ↑{q.get('score',0)} votes  ·  {q.get('answer_count',0)} answers")
                lines.append(f"   🔗 {q.get('link','')}")
                lines.append("")
            return txt("\n".join(lines))
        except Exception as ex:
            return txt(f"Stack Overflow error: {ex}")

    # ── Weather ───────────────────────────────────────────────────────────
    elif name == "get_weather":
        city = arguments.get("city", "London")
        url = f"https://wttr.in/{urllib.parse.quote(city)}?format=j1"
        try:
            data = _fetch_json(url, timeout=10)
            c = data["current_condition"][0]
            desc = c.get("weatherDesc", [{}])[0].get("value", "")
            tmp  = c.get("temp_C", "?")
            feel = c.get("FeelsLikeC", "?")
            hum  = c.get("humidity", "?")
            wind = c.get("windspeedKmph", "?")
            vis  = c.get("visibility", "?")
            now  = datetime.utcnow().strftime("%B %d, %Y %H:%M UTC")
            return txt(
                f"🌍 **Weather — {city}**\n*{now}*\n\n"
                f"☁️ {desc}\n"
                f"🌡 Temperature: **{tmp}°C** (Feels like {feel}°C)\n"
                f"💧 Humidity: {hum}%\n"
                f"🌬 Wind: {wind} km/h\n"
                f"👁 Visibility: {vis} km"
            )
        except Exception as ex:
            return txt(f"Could not fetch weather for '{city}': {ex}")

    # ── Wikipedia ─────────────────────────────────────────────────────────
    elif name == "search_wikipedia":
        query = urllib.parse.quote(arguments.get("query", ""))
        url = f"https://en.wikipedia.org/api/rest_v1/page/summary/{query}"
        try:
            data = _fetch_json(url, timeout=10)
            title   = data.get("title", "")
            extract = data.get("extract", "")[:700]
            page    = data.get("content_urls", {}).get("desktop", {}).get("page", "")
            return txt(f"📖 **{title}**\n\n{extract}\n\n🔗 {page}")
        except Exception:
            return txt(f"No Wikipedia result found for: {arguments.get('query','')}")

    # ── Tech Jobs ─────────────────────────────────────────────────────────
    elif name == "get_tech_jobs":
        kw = arguments.get("keyword", "AI engineer")
        kw_enc = urllib.parse.quote(kw)
        now = datetime.utcnow().strftime("%B %d, %Y %H:%M UTC")
        try:
            data = _fetch_json(f"https://remoteok.com/api?tag={kw_enc}", timeout=10)
            if isinstance(data, list) and len(data) > 1:
                lines = [f"💼 **Remote Tech Jobs — '{kw}'**", f"*{now}*\n"]
                for job in data[1:9]:
                    pos  = job.get("position", "?")
                    comp = job.get("company", "?")
                    loc  = job.get("location", "Remote")
                    sal  = job.get("salary", "")
                    link = job.get("url", "")
                    lines.append(f"**{pos}** @ {comp} ({loc}){' · ' + sal if sal else ''}")
                    if link: lines.append(f"   🔗 {link}")
                    lines.append("")
                return txt("\n".join(lines))
        except Exception:
            pass
        return txt(f"Browse live remote jobs: https://remoteok.com/remote-{kw_enc}-jobs")

    else:
        return txt(f"Unknown tool: {name}")


# ── Entry Point ───────────────────────────────────────────────────────────────

async def main():
    print("Starting NEXUS Info MCP Server (live RSS)...", file=sys.stderr)
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())

if __name__ == "__main__":
    asyncio.run(main())
