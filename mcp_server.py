#!/usr/bin/env python3
"""MCP Server with multi-language coding tools."""

import asyncio
import sys
import os
import time
import json
import subprocess
import tempfile
import shutil
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent

server = Server("coding-tools-server")


@server.list_tools()
async def list_tools() -> list[Tool]:
    return [
        # ── Utilities ──────────────────────────────────────────────────────────
        Tool(
            name="get_current_time",
            description="Get the current date and time",
            inputSchema={"type": "object", "properties": {}, "required": []},
        ),
        Tool(
            name="calculate",
            description="Perform mathematical calculations",
            inputSchema={
                "type": "object",
                "properties": {
                    "expression": {"type": "string", "description": "Math expression, e.g. '2 + 2'"}
                },
                "required": ["expression"],
            },
        ),
        Tool(
            name="echo",
            description="Echo back the input message",
            inputSchema={
                "type": "object",
                "properties": {"message": {"type": "string"}},
                "required": ["message"],
            },
        ),
        # ── Code Execution ─────────────────────────────────────────────────────
        Tool(
            name="run_python",
            description="Execute Python 3 code and return stdout/stderr",
            inputSchema={
                "type": "object",
                "properties": {
                    "code": {"type": "string", "description": "Python source code to run"},
                    "timeout": {"type": "integer", "description": "Timeout in seconds (default 10)"},
                },
                "required": ["code"],
            },
        ),
        Tool(
            name="run_javascript",
            description="Execute JavaScript code with Node.js and return output",
            inputSchema={
                "type": "object",
                "properties": {
                    "code": {"type": "string", "description": "JavaScript source code to run"},
                    "timeout": {"type": "integer", "description": "Timeout in seconds (default 10)"},
                },
                "required": ["code"],
            },
        ),
        Tool(
            name="run_shell",
            description="Run a shell/bash command and return output (safe commands only)",
            inputSchema={
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "Shell command to execute"},
                    "timeout": {"type": "integer", "description": "Timeout in seconds (default 10)"},
                },
                "required": ["command"],
            },
        ),
        Tool(
            name="run_c",
            description="Compile and run a C program (requires gcc)",
            inputSchema={
                "type": "object",
                "properties": {
                    "code": {"type": "string", "description": "C source code"},
                    "timeout": {"type": "integer"},
                },
                "required": ["code"],
            },
        ),
        Tool(
            name="run_cpp",
            description="Compile and run a C++ program (requires g++)",
            inputSchema={
                "type": "object",
                "properties": {
                    "code": {"type": "string", "description": "C++ source code"},
                    "timeout": {"type": "integer"},
                },
                "required": ["code"],
            },
        ),
        Tool(
            name="run_java",
            description="Compile and run a Java program (requires javac/java). Class must be named Main.",
            inputSchema={
                "type": "object",
                "properties": {
                    "code": {"type": "string", "description": "Java source code (public class Main)"},
                    "timeout": {"type": "integer"},
                },
                "required": ["code"],
            },
        ),
        # ── Code Analysis ──────────────────────────────────────────────────────
        Tool(
            name="analyze_python",
            description="Analyze Python code: check syntax, count lines, list functions/classes",
            inputSchema={
                "type": "object",
                "properties": {"code": {"type": "string"}},
                "required": ["code"],
            },
        ),
        Tool(
            name="format_python",
            description="Auto-format Python code using autopep8 (if installed)",
            inputSchema={
                "type": "object",
                "properties": {"code": {"type": "string"}},
                "required": ["code"],
            },
        ),
        Tool(
            name="check_syntax",
            description="Check syntax of code for a given language (python, javascript, json)",
            inputSchema={
                "type": "object",
                "properties": {
                    "code": {"type": "string"},
                    "language": {"type": "string", "description": "python | javascript | json"},
                },
                "required": ["code", "language"],
            },
        ),
        # ── File System ────────────────────────────────────────────────────────
        Tool(
            name="read_file",
            description="Read content of a file",
            inputSchema={
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        ),
        Tool(
            name="write_file",
            description="Write content to a file",
            inputSchema={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "content": {"type": "string"},
                },
                "required": ["path", "content"],
            },
        ),
        Tool(
            name="list_directory",
            description="List files and folders in a directory",
            inputSchema={
                "type": "object",
                "properties": {"path": {"type": "string", "description": "Directory path (default: cwd)"}},
                "required": [],
            },
        ),
        # ── Package Managers ───────────────────────────────────────────────────
        Tool(
            name="pip_install",
            description="Install a Python package using pip",
            inputSchema={
                "type": "object",
                "properties": {"package": {"type": "string"}},
                "required": ["package"],
            },
        ),
        Tool(
            name="pip_list",
            description="List installed Python packages",
            inputSchema={"type": "object", "properties": {}, "required": []},
        ),
        # ── Utilities ──────────────────────────────────────────────────────────
        Tool(
            name="get_system_info",
            description="Get OS, Python version, and available runtimes",
            inputSchema={"type": "object", "properties": {}, "required": []},
        ),
        Tool(
            name="encode_decode",
            description="Encode or decode a string (base64, url, hex)",
            inputSchema={
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "operation": {"type": "string", "description": "encode_base64 | decode_base64 | encode_url | decode_url | encode_hex | decode_hex"},
                },
                "required": ["text", "operation"],
            },
        ),
    ]


# ── Helpers ────────────────────────────────────────────────────────────────────

BLOCKED_SHELL = ["rm -rf", "del /f", "format", "shutdown", "reboot", "mkfs", ":(){"]

def _safe_shell_check(command: str) -> str | None:
    for bad in BLOCKED_SHELL:
        if bad in command.lower():
            return f"Blocked: command contains '{bad}'"
    return None

def _run_subprocess(cmd: list[str], timeout: int, cwd=None) -> str:
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout, cwd=cwd
        )
        out = result.stdout.strip()
        err = result.stderr.strip()
        if out and err:
            return f"STDOUT:\n{out}\n\nSTDERR:\n{err}"
        return out or err or "(no output)"
    except subprocess.TimeoutExpired:
        return f"Error: execution timed out after {timeout}s"
    except FileNotFoundError as e:
        return f"Error: runtime not found — {e}"
    except Exception as e:
        return f"Error: {e}"

def _write_temp(suffix: str, content: str) -> str:
    fd, path = tempfile.mkstemp(suffix=suffix)
    with os.fdopen(fd, "w") as f:
        f.write(content)
    return path


# ── Tool Dispatcher ────────────────────────────────────────────────────────────

@server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:

    def text(msg: str) -> list[TextContent]:
        return [TextContent(type="text", text=msg)]

    timeout = int(arguments.get("timeout", 10))

    # ── Utilities ──────────────────────────────────────────────────────────────
    if name == "get_current_time":
        return text(f"Current date and time: {time.strftime('%Y-%m-%d %H:%M:%S')}")

    elif name == "echo":
        return text(f"Echo: {arguments.get('message', '')}")

    elif name == "calculate":
        expr = arguments.get("expression", "")
        try:
            safe_builtins = {"abs": abs, "round": round, "max": max, "min": min, "pow": pow}
            result = eval(expr, {"__builtins__": {}}, safe_builtins)
            return text(f"Result: {result}")
        except Exception as e:
            return text(f"Error: {e}")

    # ── Python ─────────────────────────────────────────────────────────────────
    elif name == "run_python":
        code = arguments.get("code", "")
        path = _write_temp(".py", code)
        try:
            return text(_run_subprocess([sys.executable, path], timeout))
        finally:
            os.unlink(path)

    elif name == "analyze_python":
        import ast, re as _re
        code = arguments.get("code", "")
        try:
            tree = ast.parse(code)
            funcs = [n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]
            classes = [n.name for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]
            lines = code.splitlines()
            return text(
                f"✅ Syntax OK\n"
                f"Lines: {len(lines)}\n"
                f"Functions: {funcs or 'none'}\n"
                f"Classes: {classes or 'none'}"
            )
        except SyntaxError as e:
            return text(f"❌ Syntax Error: {e}")

    elif name == "format_python":
        code = arguments.get("code", "")
        path = _write_temp(".py", code)
        try:
            result = _run_subprocess([sys.executable, "-m", "autopep8", "--in-place", path], timeout)
            with open(path) as f:
                formatted = f.read()
            return text(formatted)
        finally:
            os.unlink(path)

    elif name == "check_syntax":
        code = arguments.get("code", "")
        lang = arguments.get("language", "").lower()
        if lang == "python":
            import ast
            try:
                ast.parse(code)
                return text("✅ Python syntax is valid")
            except SyntaxError as e:
                return text(f"❌ SyntaxError: {e}")
        elif lang == "json":
            try:
                json.loads(code)
                return text("✅ JSON is valid")
            except json.JSONDecodeError as e:
                return text(f"❌ JSON Error: {e}")
        elif lang == "javascript":
            path = _write_temp(".js", code)
            try:
                return text(_run_subprocess(["node", "--check", path], timeout))
            finally:
                os.unlink(path)
        else:
            return text(f"Unsupported language: {lang}")


    # ── JavaScript ─────────────────────────────────────────────────────────────
    elif name == "run_javascript":
        code = arguments.get("code", "")
        path = _write_temp(".js", code)
        try:
            return text(_run_subprocess(["node", path], timeout))
        finally:
            os.unlink(path)

    # ── Shell ──────────────────────────────────────────────────────────────────
    elif name == "run_shell":
        command = arguments.get("command", "")
        block = _safe_shell_check(command)
        if block:
            return text(block)
        if os.name == "nt":
            # Windows: run via cmd /c so the command string is parsed correctly
            return text(_run_subprocess(["cmd", "/c", command], timeout))
        else:
            return text(_run_subprocess(["bash", "-c", command], timeout))

    # ── C ──────────────────────────────────────────────────────────────────────
    elif name == "run_c":
        code = arguments.get("code", "")
        tmpdir = tempfile.mkdtemp()
        src = os.path.join(tmpdir, "main.c")
        exe = os.path.join(tmpdir, "main.exe" if os.name == "nt" else "main")
        try:
            with open(src, "w") as f:
                f.write(code)
            compile_out = _run_subprocess(["gcc", src, "-o", exe, "-lm"], timeout)
            if "Error" in compile_out or not os.path.exists(exe):
                return text(f"Compile error:\n{compile_out}")
            return text(_run_subprocess([exe], timeout))
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)

    # ── C++ ────────────────────────────────────────────────────────────────────
    elif name == "run_cpp":
        code = arguments.get("code", "")
        tmpdir = tempfile.mkdtemp()
        src = os.path.join(tmpdir, "main.cpp")
        exe = os.path.join(tmpdir, "main.exe" if os.name == "nt" else "main")
        try:
            with open(src, "w") as f:
                f.write(code)
            compile_out = _run_subprocess(["g++", src, "-o", exe, "-lm", "--std=c++17"], timeout)
            if "Error" in compile_out or not os.path.exists(exe):
                return text(f"Compile error:\n{compile_out}")
            return text(_run_subprocess([exe], timeout))
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)

    # ── Java ───────────────────────────────────────────────────────────────────
    elif name == "run_java":
        code = arguments.get("code", "")
        tmpdir = tempfile.mkdtemp()
        src = os.path.join(tmpdir, "Main.java")
        try:
            with open(src, "w") as f:
                f.write(code)
            compile_out = _run_subprocess(["javac", src], timeout, cwd=tmpdir)
            if compile_out and "error" in compile_out.lower():
                return text(f"Compile error:\n{compile_out}")
            return text(_run_subprocess(["java", "-cp", tmpdir, "Main"], timeout))
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)

    # ── File System ────────────────────────────────────────────────────────────
    elif name == "read_file":
        try:
            with open(arguments["path"], "r", encoding="utf-8") as f:
                return text(f.read())
        except Exception as e:
            return text(f"Error: {e}")

    elif name == "write_file":
        try:
            with open(arguments["path"], "w", encoding="utf-8") as f:
                f.write(arguments.get("content", ""))
            return text(f"Written to {arguments['path']}")
        except Exception as e:
            return text(f"Error: {e}")

    elif name == "list_directory":
        target = arguments.get("path", os.getcwd())
        try:
            entries = os.listdir(target)
            lines = []
            for e in sorted(entries):
                full = os.path.join(target, e)
                tag = "[DIR] " if os.path.isdir(full) else "[FILE]"
                lines.append(f"{tag} {e}")
            return text("\n".join(lines) or "(empty)")
        except Exception as e:
            return text(f"Error: {e}")

    # ── Package Managers ───────────────────────────────────────────────────────
    elif name == "pip_install":
        pkg = arguments.get("package", "")
        return text(_run_subprocess([sys.executable, "-m", "pip", "install", pkg], 60))

    elif name == "pip_list":
        return text(_run_subprocess([sys.executable, "-m", "pip", "list"], 15))

    # ── System Info ────────────────────────────────────────────────────────────
    elif name == "get_system_info":
        import platform
        lines = [
            f"OS: {platform.system()} {platform.release()}",
            f"Python: {sys.version.split()[0]}",
            f"Node.js: {_run_subprocess(['node', '--version'], 5)}",
            f"GCC: {_run_subprocess(['gcc', '--version'], 5).splitlines()[0]}",
            f"G++: {_run_subprocess(['g++', '--version'], 5).splitlines()[0]}",
            f"Java: {_run_subprocess(['java', '-version'], 5).splitlines()[0]}",
        ]
        return text("\n".join(lines))

    # ── Encode / Decode ────────────────────────────────────────────────────────
    elif name == "encode_decode":
        import base64, urllib.parse
        text_val = arguments.get("text", "")
        op = arguments.get("operation", "")
        try:
            if op == "encode_base64":
                return text(base64.b64encode(text_val.encode()).decode())
            elif op == "decode_base64":
                return text(base64.b64decode(text_val).decode())
            elif op == "encode_url":
                return text(urllib.parse.quote(text_val))
            elif op == "decode_url":
                return text(urllib.parse.unquote(text_val))
            elif op == "encode_hex":
                return text(text_val.encode().hex())
            elif op == "decode_hex":
                return text(bytes.fromhex(text_val).decode())
            else:
                return text(f"Unknown operation: {op}")
        except Exception as e:
            return text(f"Error: {e}")

    else:
        return text(f"Unknown tool: {name}")


async def main():
    print("Starting MCP Coding Tools Server...", file=sys.stderr)
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


if __name__ == "__main__":
    asyncio.run(main())
