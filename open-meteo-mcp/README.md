# open-meteo-mcp

[Open-Meteo MCP server](https://github.com/cmer81/open-meteo-mcp) for the EverHome voice bot:
forecasts from the public Open-Meteo APIs (no key), Météo-France AROME/ARPEGE models included.

- Internal only: a ClusterIP service on port 3000, MCP at `/mcp` (streamable HTTP), no ingress.
- The image `ghcr.io/rexbut/open-meteo-mcp` is built for arm64 by `.github/workflows/images.yaml`
  from a pinned, reviewed upstream commit; bump the commit there and `appVersion` here together.
- The upstream image is amd64 only, hence this build.
