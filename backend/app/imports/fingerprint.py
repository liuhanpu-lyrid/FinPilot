import hashlib
from datetime import date

from app.classification.normalize import normalize_text


def row_fingerprint(
    *,
    account_id: str,
    transacted_on: date,
    amount_cents: int,
    merchant: str | None,
    description: str,
) -> str:
    payload = "|".join(
        [
            account_id,
            transacted_on.isoformat(),
            str(amount_cents),
            normalize_text(merchant),
            normalize_text(description),
        ]
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
