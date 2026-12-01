import unicodedata


def normalize_text(value: str | None) -> str:
    if value is None:
        return ""
    folded = unicodedata.normalize("NFKC", value).casefold()
    return " ".join(folded.split())
