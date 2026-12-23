"""Unified CLI runner for Twiggy's Claude, Gemini, and OpenAI MCP clients.

Examples:
    # List all 14 customer MCP tools over Streamable HTTP
    python backend/scripts/mcp_client.py --show-tools --transport http --token twg_mcp_...

    # Single prompt via Claude, Gemini, or OpenAI
    python backend/scripts/mcp_client.py --agent claude --transport http --token twg_mcp_... --prompt "Find pure veg restaurants"
    python backend/scripts/mcp_client.py --agent gemini --transport stdio --token twg_mcp_... --prompt "View my cart"
    python backend/scripts/mcp_client.py --agent openai --transport http --token twg_mcp_... --prompt "Track my order"

    # Interactive multi-turn REPL
    python backend/scripts/mcp_client.py --agent claude --transport http --token twg_mcp_... --interactive
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.security import InvalidTokenError
from app.mcp.clients import (
    ClaudeConfigError,
    ClaudeMCPAgentClient,
    GeminiMCPAgentClient,
    GeminiMCPConfigError,
    InProcessMCPTransport,
    OpenAIMCPAgentClient,
    OpenAIMCPConfigError,
    StdioSubprocessMCPTransport,
    StreamableHTTPMCPTransport,
    TwiggyMCPClientSession,
    resolve_claude_config,
    resolve_gemini_mcp_config,
    resolve_openai_config,
)
from app.mcp.tokens import InactiveAccountError, authenticate_mcp_token_string


def _build_transport(args: argparse.Namespace):
    token = (args.token or "").strip()
    if not token:
        raise ValueError("Missing MCP token. Pass --token or set TWIGGY_MCP_TOKEN.")

    if args.transport == "http":
        return StreamableHTTPMCPTransport(args.mcp_url, token)
    if args.transport == "stdio":
        return StdioSubprocessMCPTransport(token, api_url=args.api_url or None)
    user = authenticate_mcp_token_string(token)
    return InProcessMCPTransport(user)


def _create_agent_client(agent_name: str, session: TwiggyMCPClientSession):
    # Deployments with a server database honor the same controls as built-in chat.
    # Standalone CLI installations use credentials provided by their local user.
    local_credentials = not (os.getenv("DATABASE_URL") or os.getenv("TWIGGY_DB_PATH"))
    if agent_name == "claude":
        config = resolve_claude_config(local_credentials=True) if local_credentials else None
        return ClaudeMCPAgentClient(session, config=config)
    if agent_name == "gemini":
        config = resolve_gemini_mcp_config(local_credentials=True) if local_credentials else None
        return GeminiMCPAgentClient(session, config=config)
    config = resolve_openai_config(local_credentials=True) if local_credentials else None
    return OpenAIMCPAgentClient(session, config=config)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run Twiggy MCP client agents (Claude, Gemini, OpenAI ChatGPT)."
    )
    parser.add_argument(
        "--agent",
        choices=("claude", "gemini", "openai"),
        default="claude",
        help="LLM agent client to run (default: claude).",
    )
    parser.add_argument(
        "--transport",
        choices=("http", "stdio", "inprocess"),
        default="http",
        help="MCP transport to connect with (default: http).",
    )
    parser.add_argument(
        "--mcp-url",
        default=os.getenv("TWIGGY_MCP_URL", "http://127.0.0.1:8000/api/mcp"),
        help="Streamable HTTP MCP server endpoint URL.",
    )
    parser.add_argument(
        "--api-url",
        default=os.getenv("TWIGGY_API_URL", ""),
        help="Optional backend origin for stdio proxy mode.",
    )
    parser.add_argument(
        "--token",
        default=os.getenv("TWIGGY_MCP_TOKEN", ""),
        help="Personal Twiggy MCP token (twg_mcp_...) or bearer token.",
    )
    parser.add_argument(
        "--show-tools",
        action="store_true",
        help="Connect via MCP, print discovered tools JSON, and exit.",
    )
    parser.add_argument(
        "--prompt",
        default="",
        help="Run a single prompt and print the response + tool trace.",
    )
    parser.add_argument(
        "--interactive",
        action="store_true",
        help="Start an interactive multi-turn chat loop.",
    )
    args = parser.parse_args()

    try:
        transport = _build_transport(args)
    except (ValueError, InvalidTokenError, InactiveAccountError) as exc:
        sys.stderr.write(f"[twiggy-mcp-client] {exc}\n")
        return 1

    with TwiggyMCPClientSession(
        transport, client_name=f"twiggy-cli-{args.agent}"
    ) as session:
        init_info = session.initialize()
        if args.show_tools:
            tools = session.list_tools()
            print(
                json.dumps(
                    {
                        "protocolVersion": init_info.get("protocolVersion"),
                        "serverInfo": init_info.get("serverInfo"),
                        "toolCount": len(tools),
                        "tools": [
                            {
                                "name": t.name,
                                "read_only": t.read_only,
                                "requires_confirmation": t.requires_confirmation,
                                "description": t.description,
                            }
                            for t in tools
                        ],
                    },
                    indent=2,
                )
            )
            return 0

        if not args.prompt and not args.interactive:
            sys.stderr.write(
                "[twiggy-mcp-client] Provide --show-tools, --prompt '...', or --interactive.\n"
            )
            return 1

        client = _create_agent_client(args.agent, session)
        history: list[dict[str, str]] = []

        def _run_turn(prompt_text: str) -> int:
            try:
                result = client.run(prompt_text, history=history)
            except (ClaudeConfigError, GeminiMCPConfigError, OpenAIMCPConfigError) as exc:
                sys.stderr.write(f"[twiggy-mcp-client] Configuration error: {exc}\n")
                return 2
            print(f"\n[{result.provider} · {result.model} · rounds={result.rounds}]")
            if result.tool_calls:
                print("Tool calls:")
                for tc in result.tool_calls:
                    flag = "ERR" if tc.is_error else "OK"
                    print(f"  - [{flag}] {tc.tool_name}({json.dumps(tc.arguments)})")
            print(f"\n{result.reply}\n")
            history.append({"role": "user", "content": prompt_text})
            history.append({"role": "assistant", "content": result.reply})
            return 0

        if args.prompt:
            return _run_turn(args.prompt)

        print(f"Connected to Twiggy MCP ({args.transport}) as {args.agent}. Type 'exit' to quit.")
        while True:
            try:
                line = input("You> ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if not line or line.lower() in ("exit", "quit"):
                break
            code = _run_turn(line)
            if code == 2:
                return code
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
