# Runs the MCP server over stdio (used by Glama's automated checks; any MCP client can use it too).
# Tools list without a key; set STITCH_API_KEY (https://stitchmylogo.com/account) to digitize.
FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml MANIFEST.in LICENSE ./
COPY stitch_mcp ./stitch_mcp
RUN pip install --no-cache-dir . && useradd -m mcp
USER mcp
ENTRYPOINT ["temsor-stitch-mcp"]
