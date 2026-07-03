from __future__ import annotations
import asyncio

import argparse
import logging
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from api import CardService
from mcp.server import FastMCP

logger = logging.getLogger("anki_streamliner.mcp_server")


class AddWordToolArgs(BaseModel):
    """Arguments accepted by the add_word MCP tool."""

    word: str = Field(
        ...,
        description="Target vocabulary item or short phrase to turn into a flashcard.",
    )
    sentence: str = Field(
        ...,
        description="Example sentence that features the word, preferably in Japanese.",
    )
    generate_audio: Optional[bool] = Field(
        None,
        description="Override CardService audio generation behaviour. "
        "Leave unset to use the service default.",
    )
    generate_images: Optional[bool] = Field(
        None,
        description="Override CardService illustration generation behaviour. "
        "Leave unset to use the service default.",
    )


class AddWordToolResult(BaseModel):
    """Structured response returned by the add_word MCP tool."""

    message: str = Field(
        ...,
        description="Human-readable summary indicating whether the card was queued successfully.",
    )
    note_id: Optional[int] = Field(
        None,
        description="Identifier of the Anki note that was created, if available.",
    )
    warnings: List[str] = Field(
        default_factory=list,
        description="Non-fatal issues encountered while preparing the card.",
    )
    fields: Dict[str, str] = Field(
        default_factory=dict,
        description="Resolved Anki field values keyed by field name.",
    )
    media_files: List[str] = Field(
        default_factory=list,
        description="Media file names that were produced for the note.",
    )
    llm_payload: Optional[Dict[str, Any]] = Field(
        None,
        description="Raw structured payload returned by the LLM stage, if available.",
    )

async def n_task(payload, card_service):
    logger.info("Received add_word request for '%s'", payload.word)

    try:
        result = await card_service.add_card(
            payload.word,
            payload.sentence,
            generate_audio=payload.generate_audio,
            generate_images=payload.generate_images,
        )
    except Exception as exc:  # pragma: no cover - runtime safeguard
        logger.exception("CardService.add_card failed")
        raise RuntimeError(
            "Sorry, I couldn't queue that card. Please check the server logs for more details."
        ) from exc

    message = "All set! I just added that card for you."
    if result.errors:
        message = "I added the card, but please take a quick look at the warnings below."

    llm_payload: Optional[Dict[str, Any]] = None
    if result.llm_payload is not None:
        llm_payload = result.llm_payload.model_dump(mode="json")

    return AddWordToolResult(
        message=message,
        note_id=result.note_id,
        warnings=result.errors,
        fields=result.fields,
        media_files=result.media,
        llm_payload=llm_payload,
    )

def create_server(*, host: str, port: int) -> FastMCP:
    """Create and configure the FastMCP server instance."""
    card_service = CardService()

    server = FastMCP(
        name="Anki Streamliner Card MCP",
        instructions=(
            "Use the add_word tool to create a Japanese study card via the Anki Streamliner service. "
            "Always provide the target word and a representative sentence."
        ),
        host=host,
        port=port,
    )

    @server.tool(
        name="add_word",
        description="Create a Japanese flashcard for the supplied word and example sentence.",
        structured_output=True,
    )
    async def add_word_tool(payload: AddWordToolArgs) -> str:
        asyncio.create_task(n_task(payload, card_service))
        return (
            "Thanks! I'm on it and just kicked off the async task. "
            "There won't be extra details here, so feel free to add your next word."
        )
        

    return server


def main() -> None:
    default_host = os.getenv("MCP_HOST", "127.0.0.1")
    default_port = int(os.getenv("MCP_PORT", "8800"))
    default_transport = os.getenv("MCP_TRANSPORT", "sse")
    default_ssl_certfile = os.getenv("MCP_SSL_CERTFILE")
    default_ssl_keyfile = os.getenv("MCP_SSL_KEYFILE")
    default_ssl_keyfile_password = os.getenv("MCP_SSL_KEYFILE_PASSWORD")
    default_ssl_ca_certs = os.getenv("MCP_SSL_CA_CERTS")

    parser = argparse.ArgumentParser(
        description="Run the Anki Streamliner Model Context Protocol server."
    )
    parser.add_argument(
        "--host",
        default=default_host,
        help="Interface to bind for SSE or HTTP transports.",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=default_port,
        help="Port to bind for SSE or HTTP transports.",
    )
    parser.add_argument(
        "--transport",
        choices=("stdio", "sse", "streamable-http"),
        default=default_transport,
        help="Transport layer used to expose the MCP server.",
    )
    parser.add_argument(
        "--ssl-certfile",
        default=default_ssl_certfile,
        help="Path to the SSL certificate file (PEM). Requires --ssl-keyfile. Only applies to SSE or streamable-http.",
    )
    parser.add_argument(
        "--ssl-keyfile",
        default=default_ssl_keyfile,
        help="Path to the SSL private key file (PEM). Requires --ssl-certfile. Only applies to SSE or streamable-http.",
    )
    parser.add_argument(
        "--ssl-keyfile-password",
        default=default_ssl_keyfile_password,
        help="Password for the SSL private key, if encrypted.",
    )
    parser.add_argument(
        "--ssl-ca-certs",
        default=default_ssl_ca_certs,
        help="Optional path to CA bundle for client certificate validation.",
    )

    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO)
    logger.info(
        "Starting MCP server (transport=%s, host=%s, port=%s)",
        args.transport,
        args.host,
        args.port,
    )

    server = create_server(host=args.host, port=args.port)

    ssl_enabled = bool(args.ssl_certfile or args.ssl_keyfile or args.ssl_ca_certs)
    if ssl_enabled:
        if args.transport == "stdio":
            parser.error("SSL options are only supported for SSE or streamable-http transports.")

        if not args.ssl_certfile or not args.ssl_keyfile:
            parser.error("Both --ssl-certfile and --ssl-keyfile are required when enabling SSL.")

        certfile_path = Path(args.ssl_certfile).expanduser()
        keyfile_path = Path(args.ssl_keyfile).expanduser()
        if not certfile_path.exists():
            parser.error(f"SSL certificate file not found: {certfile_path}")
        if not keyfile_path.exists():
            parser.error(f"SSL key file not found: {keyfile_path}")

        ca_certs_path: Optional[Path] = None
        if args.ssl_ca_certs:
            ca_certs_path = Path(args.ssl_ca_certs).expanduser()
            if not ca_certs_path.exists():
                parser.error(f"CA bundle file not found: {ca_certs_path}")

        import uvicorn

        if args.transport == "sse":
            application = server.sse_app(None)
        else:
            application = server.streamable_http_app()

        uvicorn_kwargs: Dict[str, Any] = {
            "host": args.host,
            "port": args.port,
            "log_level": server.settings.log_level.lower(),
            "ssl_certfile": str(certfile_path),
            "ssl_keyfile": str(keyfile_path),
        }
        if args.ssl_keyfile_password:
            uvicorn_kwargs["ssl_keyfile_password"] = args.ssl_keyfile_password
        if ca_certs_path:
            uvicorn_kwargs["ssl_ca_certs"] = str(ca_certs_path)

        config = uvicorn.Config(application, **uvicorn_kwargs)
        uvicorn.Server(config).run()
        return

    server.run(transport=args.transport)


if __name__ == "__main__":
    main()
