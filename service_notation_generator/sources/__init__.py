from ..score import open_pdf


def load_pdf(data: bytes, origin: str) -> int:
    """Check bytes are a readable PDF; return page count. Raises NotationError."""
    return open_pdf(data, origin).page_count
