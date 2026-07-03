# Anki Streamliner

Utilities for generating Japanese Anki flashcards with automated media assets and an accompanying MCP server.

## TLS configuration

To enable HTTPS for the MCP server with Let’s Encrypt certificates:

1. Install [Certbot](https://certbot.eff.org/) and obtain a certificate for your domain:
   ```bash
   sudo certbot certonly --standalone -d your.domain.example
   ```
   The resulting files usually live under `/etc/letsencrypt/live/your.domain.example/`.

2. Run the MCP server referencing the fullchain and private key:
   ```bash
   poetry run anki-mcp \
     --transport sse \
     --host 0.0.0.0 \
     --port 9443 \
     --ssl-certfile /etc/letsencrypt/live/your.domain.example/fullchain.pem \
     --ssl-keyfile /etc/letsencrypt/live/your.domain.example/privkey.pem
   ```

3. To renew certificates without downtime, use Certbot’s `--reuse-key` flag and point the systemd service (or process manager) at the same paths. The server reads the files at startup, so restart it after renewal.

You can optionally pass `MCP_SSL_CERTFILE`, `MCP_SSL_KEYFILE`, and `MCP_SSL_CA_CERTS` environment variables instead of command-line options.
