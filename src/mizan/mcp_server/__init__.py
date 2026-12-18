"""The mizan-mcp server: the only way agents read data or computed results."""

from mizan.mcp_server.server import build_server
from mizan.mcp_server.toolkit import MizanToolkit

__all__ = ["MizanToolkit", "build_server"]
