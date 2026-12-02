from mcp.server import FastMCP

mcp = FastMCP("Metrology")

@mcp.tool()
def get_metrology() -> str:
    """Get metrology information."""
    return "Metrology information: This is a sample metrology server."

if __name__ == "__main__":
    mcp.run(transport="sse")



