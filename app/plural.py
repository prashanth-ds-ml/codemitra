"""Counted words for what the user reads: "1 file", "3 files", never "file(s)"."""


def counted(n: int, words: str) -> str:
    """counted(2, "uncommitted change") -> "2 uncommitted changes"."""
    return f"{n} {words}{'' if n == 1 else 's'}"
