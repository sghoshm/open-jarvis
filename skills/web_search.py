"""
JARVIS Skill — Web Search (DuckDuckGo, no API key)
"""
from skills.registry import skill


@skill(
    name="web_search",
    description="Search the web for current info, news, weather, prices, etc.",
    params={"query": "what to search for"},
)
def web_search(query: str) -> str:
    try:
        from duckduckgo_search import DDGS
    except ImportError:
        return "[ERROR] duckduckgo-search not installed. Run: pip install duckduckgo-search"

    try:
        with DDGS() as ddg:
            results = list(ddg.text(query, max_results=4))

        if not results:
            return f"No results found for: {query}"

        lines = [f"Web search results for '{query}':"]
        for i, r in enumerate(results, 1):
            title = r.get("title", "")
            body  = r.get("body", "")[:300]
            href  = r.get("href", "")
            lines.append(f"\n[{i}] {title}\n{body}\n{href}")

        return "\n".join(lines)

    except Exception as e:
        return f"[ERROR] Web search failed: {e}"


@skill(
    name="get_weather",
    description="Get current weather for a city or 'here' for local weather",
    params={"location": "city name or 'here'"},
)
def get_weather(location: str = "here") -> str:
    """Uses wttr.in — no API key needed."""
    import urllib.request
    try:
        loc = "" if location.lower() in ("here", "local", "my location") else location
        url = f"https://wttr.in/{urllib.parse.quote(loc)}?format=4"
        import urllib.parse
        url = f"https://wttr.in/{urllib.parse.quote(loc)}?format=4"
        req = urllib.request.Request(url, headers={"User-Agent": "JARVIS/1.0"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.read().decode("utf-8").strip()
    except Exception as e:
        # Fallback: try web_search for weather
        return web_search(f"current weather {location}")
