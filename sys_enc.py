"""XOR runtime string obfuscation helper for sensitive identifiers."""
_KEY = 0xB3


def _x(blob: bytes) -> str:
    """Decrypt XOR obfuscated bytes to string at runtime."""
    return bytes(b ^ _KEY for b in blob).decode("utf-8", errors="ignore")


def _obf(text: str) -> bytes:
    """Helper used during development to generate obfuscated bytes."""
    return bytes(b ^ _KEY for b in text.encode("utf-8"))
