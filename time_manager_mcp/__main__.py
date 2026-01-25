from __future__ import annotations

from .db import init_db
from .server import mcp


def main() -> None:
    init_db()
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()

