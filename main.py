"""Copy the Friday 4 December 2026 world-news image to /output/entry.png."""

from pathlib import Path

SRC = Path(__file__).resolve().parent / "entry.png"
DST = Path("/output/entry.png")


def main() -> None:
    data = SRC.read_bytes()
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise SystemExit("entry.png is not a PNG")
    DST.parent.mkdir(parents=True, exist_ok=True)
    DST.write_bytes(data)


if __name__ == "__main__":
    main()
