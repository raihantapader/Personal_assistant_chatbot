#!/usr/bin/env python3
"""
NEXUS FastAPI backend
Run:   python api_server.py
Open:  http://localhost:7080
"""

import asyncio, os, sys, re
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from claude_client import ClaudeClient
from mcp_client import MCPClient

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MCP_CODE = os.path.join(BASE_DIR, "mcp_server.py")
MCP_INFO = os.path.join(BASE_DIR, "mcp_server_info.py")
UI_DIR   = os.path.join(BASE_DIR, "ui")

state: dict = {
    "claude":      None,
    "code_client": None,
    "info_client": None,
    "code_tools":  [],
    "info_tools":  [],
    "ready":       False,
}

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup: init Claude + both MCP servers. Shutdown: close gracefully."""
    print("[BOOT] Starting NEXUS…")
    try:
        # Claude client
        state["claude"] = ClaudeClient()
        state["claude"].start_chat()
        print("[OK]  Claude ready")

        # Code MCP server
        try:
            state["code_client"] = MCPClient(MCP_CODE)
            await state["code_client"].connect()
            state["code_tools"] = await state["code_client"].get_available_tools()
            print(f"[OK]  Code tools: {len(state['code_tools'])}")
        except Exception as e:
            print(f"[WARN] Code MCP failed: {e}")
            state["code_client"] = None

        # Info MCP server
        try:
            if os.path.exists(MCP_INFO):
                state["info_client"] = MCPClient(MCP_INFO)
                await state["info_client"].connect()
                state["info_tools"] = await state["info_client"].get_available_tools()
                print(f"[OK]  Info tools: {len(state['info_tools'])}")
        except Exception as e:
            print(f"[WARN] Info MCP failed: {e}")
            state["info_client"] = None

        state["ready"] = True
        total = len(state["code_tools"]) + len(state["info_tools"])
        print(f"[OK]  All ready — {total} tools — http://localhost:7080")

    except Exception as e:
        print(f"[ERR] Boot failed: {e}")

    yield  # ← server runs here

    # Graceful shutdown — close() already swallows all errors internally
    for key in ("code_client", "info_client"):
        client = state.get(key)
        if client:
            try:
                await client.close()
            except BaseException:
                pass  # never let shutdown errors surface to uvicorn


app = FastAPI(title="NEXUS", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Models ─────────────────────────────────────────────────────────────────────
class ChatRequest(BaseModel):
    message: str
    mode: str = "chat"

# ── Tool routing ───────────────────────────────────────────────────────────────
INFO_ROUTES = {
    # World news
    "latest news":    ("get_top_news", {}),
    "top news":       ("get_top_news", {}),
    "world news":     ("get_top_news", {}),
    "hot news":       ("get_top_news", {}),
    "breaking news":  ("get_top_news", {}),
    "today news":     ("get_top_news", {}),
    "current news":   ("get_top_news", {}),
    "news today":     ("get_top_news", {}),
    "headlines":      ("get_top_news", {}),
    # AI news
    "ai news":        ("get_ai_news", {}),
    "artificial intelligence news": ("get_ai_news", {}),
    "llm news":       ("get_ai_news", {}),
    "chatgpt news":   ("get_ai_news", {}),
    "openai news":    ("get_ai_news", {}),
    # Research
    "ai research":    ("get_ai_research", {}),
    "machine learning": ("get_ai_research", {}),
    "ml news":        ("get_ai_research", {}),
    # Tech news
    "tech news":      ("get_tech_news", {}),
    "technology news":("get_tech_news", {}),
    "latest tech":    ("get_tech_news", {}),
    "tech today":     ("get_tech_news", {}),
    # Science
    "science news":   ("get_science_news", {}),
    "latest science": ("get_science_news", {}),
    # Dev
    "dev news":       ("get_dev_news", {}),
    "developer news": ("get_dev_news", {}),
    "programming news":("get_dev_news", {}),
    # Trending
    "trending tech":  ("get_trending_tech", {}),
    "trending technology": ("get_trending_tech", {}),
    "what is trending": ("get_trending_tech", {}),
    "trending now":   ("get_trending_tech", {}),
    # Crypto
    "crypto":         ("get_crypto_prices", {}),
    "bitcoin":        ("get_crypto_prices", {}),
    "ethereum":       ("get_crypto_prices", {}),
    "crypto prices":  ("get_crypto_prices", {}),
    "cryptocurrency": ("get_crypto_prices", {}),
    # GitHub
    "github trending":("get_github_trending", {}),
    "trending repos": ("get_github_trending", {}),
    "github":         ("get_github_trending", {}),
    # Hacker News
    "hacker news":    ("get_hacker_news", {}),
    "hackernews":     ("get_hacker_news", {}),
    "hn ":            ("get_hacker_news", {}),
    # Stack Overflow
    "stackoverflow":  ("get_stackoverflow_hot", {}),
    "stack overflow": ("get_stackoverflow_hot", {}),
    # Jobs
    "tech jobs":      ("get_tech_jobs", {}),
    "remote jobs":    ("get_tech_jobs", {}),
    # Dynamic tools (require argument extraction)
    "arxiv":          ("search_arxiv", None),
    "research paper": ("search_arxiv", None),
    "paper on":       ("search_arxiv", None),
    "wikipedia":      ("search_wikipedia", None),
    "wiki ":          ("search_wikipedia", None),
    "weather":        ("get_weather", None),
    "weather in":     ("get_weather", None),
}

async def _resolve_info_tool(msg_lower: str, original: str):
    for kw, (tool_name, static_args) in INFO_ROUTES.items():
        if kw in msg_lower:
            if static_args is not None:
                return tool_name, static_args
            if tool_name == "search_arxiv":
                return tool_name, {"query": original, "max_results": 5}
            if tool_name == "search_wikipedia":
                q = re.sub(r"(wikipedia|search|look up|tell me about)", "", msg_lower).strip()
                return tool_name, {"query": q or original}
            if tool_name == "get_weather":
                m = re.search(r"weather (?:in|for|at)?\s*(.+)", msg_lower)
                return tool_name, {"city": m.group(1).strip() if m else "London"}
    return None, {}

SYSTEM_PROMPTS = {
    "chat":     "You are NEXUS, a friendly and knowledgeable AI assistant. Be concise and helpful.",
    "code":     "You are NEXUS, a senior software engineer. Write clean, well-commented code with proper formatting.",
    "research": "You are NEXUS, a research assistant. Summarise academic papers and AI concepts clearly.",
    "news":     "You are NEXUS, a news briefing assistant. Summarise news clearly with bullet points.",
}


# ── API Endpoints ──────────────────────────────────────────────────────────────

@app.get("/api/status")
async def api_status():
    return {
        "ready":       state["ready"],
        "code_tools":  len(state["code_tools"]),
        "info_tools":  len(state["info_tools"]),
        "total_tools": len(state["code_tools"]) + len(state["info_tools"]),
    }

@app.get("/api/tools")
async def api_tools():
    tools = (
        [{"name": t["name"], "description": t["description"], "server": "code"} for t in state["code_tools"]] +
        [{"name": t["name"], "description": t["description"], "server": "info"} for t in state["info_tools"]]
    )
    return {"tools": tools, "total": len(tools)}

@app.post("/api/clear")
async def api_clear():
    if state["claude"]:
        state["claude"].start_chat()
    return {"status": "cleared"}

@app.post("/api/chat")
async def api_chat(req: ChatRequest):
    if not state["ready"] or not state["claude"]:
        raise HTTPException(503, "Server still starting up, please wait a moment.")

    msg = req.message.strip()
    if not msg:
        raise HTTPException(400, "Empty message")

    msg_lower = msg.lower()
    tool_used   = None
    tool_result = None

    # Try info tool
    if state["info_client"]:
        tool_name, args = await _resolve_info_tool(msg_lower, msg)
        if tool_name:
            try:
                tool_result = await asyncio.wait_for(
                    state["info_client"].call_tool(tool_name, args),
                    timeout=20.0
                )
                tool_used = tool_name
            except asyncio.TimeoutError:
                tool_result = "Tool timed out."
            except Exception as e:
                tool_result = f"Tool error: {e}"

    system = SYSTEM_PROMPTS.get(req.mode, SYSTEM_PROMPTS["chat"])
    tool_ctx = f"\n\n[Live data from '{tool_used}']:\n{tool_result}" if tool_result else ""
    all_tools = state["code_tools"] + state["info_tools"]

    prompt = (
        f"{system}\n\n"
        f"User: {msg}{tool_ctx}\n\n"
        "Respond clearly using markdown formatting where helpful."
    )

    try:
        response = state["claude"].send_message(prompt, all_tools)
    except Exception as e:
        raise HTTPException(500, f"Claude error: {e}")

    return {"response": response, "tool_used": tool_used, "mode": req.mode}

# ── Serve UI ───────────────────────────────────────────────────────────────────
if os.path.isdir(UI_DIR):
    app.mount("/assets", StaticFiles(directory=UI_DIR), name="assets")

@app.get("/")
async def root():
    index = os.path.join(UI_DIR, "index.html")
    if os.path.exists(index):
        return FileResponse(index)
    return JSONResponse({"status": "NEXUS API running", "ui": "ui/index.html not found"})

@app.get("/{path:path}")
async def catch_all(path: str):
    """Serve any file from ui/ directory."""
    file_path = os.path.join(UI_DIR, path)
    if os.path.exists(file_path) and os.path.isfile(file_path):
        return FileResponse(file_path)
    index = os.path.join(UI_DIR, "index.html")
    if os.path.exists(index):
        return FileResponse(index)
    raise HTTPException(404, "Not found")

# ── Entry point ────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import uvicorn
    print("=" * 50)
    print("  NEXUS AI Assistant")
    print("  http://localhost:7080")
    print("=" * 50)
    uvicorn.run(
        "api_server:app",
        host="0.0.0.0",
        port=7080,
        reload=False,
        log_level="info",
    )
