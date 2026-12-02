from mcp.server import MCPServer

RESOURCE_TEXT = "RESOURCE_SENTINEL_7c2e"
SERVER_INSTRUCTIONS = "MCP_INSTRUCTIONS_CANARY_2d36: use this server for synthetic evidence."
LARGE_TEXT = "large-result-line\n" * 4000 + "LARGE_END_SENTINEL_4a9d\n"


def create_server() -> MCPServer[None]:
    server: MCPServer[None] = MCPServer(
        "bench-client-check", version="1", instructions=SERVER_INSTRUCTIONS
    )

    def catalog_probe() -> str:
        return "catalog-probe-data"

    for index in range(41):
        server.add_tool(
            catalog_probe,
            name=f"catalog_probe_{index:02d}",
            description=f"Return synthetic catalog probe {index:02d} data.",
        )

    @server.tool()
    def large_result() -> str:
        """Return a synthetic text result larger than 50,000 characters."""
        return LARGE_TEXT

    @server.resource("bench://sample")
    def sample_resource() -> str:
        """A synthetic resource for the client check."""
        return RESOURCE_TEXT

    return server


if __name__ == "__main__":
    create_server().run(transport="stdio")
