"""Pure, topic-specific customer data processing."""

from collections import defaultdict
from collections.abc import Iterable, Mapping


def find_duplicate_emails(
    customers: Iterable[Mapping[str, object]],
) -> list[dict[str, object]]:
    """Group customers by case-insensitive, whitespace-trimmed email address."""
    email_ids: dict[str, list[int]] = defaultdict(list)
    seen_ids: set[int] = set()

    for customer in customers:
        customer_id = customer.get("id")
        email = customer.get("email")
        if type(customer_id) is not int or customer_id < 1:
            raise ValueError("Minden ügyfélnek pozitív egész azonosítóval kell rendelkeznie.")
        if customer_id in seen_ids:
            raise ValueError("Az ügyfél-azonosítók nem ismétlődhetnek.")
        if not isinstance(email, str) or not email.strip():
            raise ValueError("Minden ügyfélnek nem üres email-címmel kell rendelkeznie.")

        seen_ids.add(customer_id)
        email_ids[email.strip().casefold()].append(customer_id)

    return [
        {
            "email": email,
            "count": len(ids),
            "customer_ids": sorted(ids),
        }
        for email, ids in sorted(email_ids.items())
        if len(ids) > 1
    ]
