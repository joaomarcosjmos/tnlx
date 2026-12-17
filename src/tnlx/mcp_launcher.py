"""Optional stdio transport for the portable application and its installed wheel."""

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path


def client_config(kind: str, profile: Path | None) -> str:
    # Preserve the virtual environment path, including a symlinked Python on Unix.
    command = str(Path(sys.executable).absolute())
    args = ["-I", str(Path(sys.argv[0]).resolve()), "--mcp"]
    if profile is not None:
        args.extend(["--profile", str(profile.expanduser().resolve())])
    if kind == "toml":
        executable = json.dumps(command, ensure_ascii=False)
        arguments = json.dumps(args, ensure_ascii=False)
        return f"[mcp_servers.tnlx]\ncommand = {executable}\nargs = {arguments}"
    server = {"command": command, "args": args}
    if kind == "vscode":
        data = {"servers": {"tnlx": {"type": "stdio", **server}}}
    else:
        data = {"mcpServers": {"tnlx": server}}
    return json.dumps(data, ensure_ascii=False, indent=2)


async def check(profile):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    spec = json.loads(client_config("json", profile))["mcpServers"]["tnlx"]
    params = StdioServerParameters(**spec)
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()
        names = {tool.name for tool in (await client.list_tools()).tools}
        required = {
            "setup_status",
            "config_get",
            "config_prepare",
            "config_apply",
            "config_cancel",
            "tunnels_prepare",
            "tunnels_status",
            "tunnels_list",
            "tunnel_up",
            "tunnel_down",
            "tunnel_check",
        }
        if not required <= names:
            raise RuntimeError("missing tools")
        reply = await client.call_tool("setup_status", {})
        if reply.isError:
            raise RuntimeError("setup")
        data = json.loads(reply.content[0].text)
        if data.get("_exit_code") != 0:
            raise RuntimeError("profile")
        return {"tools": len(names), **data["result"]}


def main():
    parser = argparse.ArgumentParser(description="TN-LX MCP local")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--mcp-check", action="store_true", help="Validar MCP e consultar o estado inicial"
    )
    mode.add_argument("--mcp", action="store_true", help="Executar o servidor MCP por stdio")
    mode.add_argument(
        "--mcp-config", choices=("json", "toml", "vscode"), help="Mostrar um exemplo para o cliente"
    )
    parser.add_argument("--profile", type=Path, help="Pasta do perfil pessoal")
    args = parser.parse_args()
    if args.mcp_check:
        try:
            print(json.dumps(asyncio.run(asyncio.wait_for(check(args.profile), timeout=30))))
        except Exception as exc:
            raise SystemExit("Não foi possível validar o MCP e o perfil local.") from exc
        return
    if args.mcp_config:
        text = client_config(args.mcp_config, args.profile)
        sys.stdout.buffer.write((text + "\n").encode("utf-8"))
        return
    if args.profile is not None:
        os.environ["TNLX_MCP_PROFILE"] = str(args.profile.expanduser().resolve())
    try:
        from tnlx.mcp_server import main as serve
    except ImportError as exc:
        raise SystemExit(
            "Faltam dependências do servidor MCP. Usa Preparar MCP ou instala o extra tnlx-local[mcp]."
        ) from exc
    serve()
