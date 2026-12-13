import pytest

from feldolgozas import find_duplicate_emails


@pytest.mark.parametrize(
    ("customers", "expected"),
    [
        (
            [
                {"id": 2, "email": " Anna@example.com "},
                {"id": 1, "email": "anna@EXAMPLE.com"},
                {"id": 3, "email": "bela@example.com"},
            ],
            [{"email": "anna@example.com", "count": 2, "customer_ids": [1, 2]}],
        ),
        (
            [{"id": 1, "email": "one@example.com"}],
            [],
        ),
    ],
)
def test_find_duplicate_emails_normalizes_addresses_and_ignores_singletons(
    customers, expected
):
    assert find_duplicate_emails(customers) == expected


@pytest.mark.parametrize(
    "customers",
    [
        [{"id": 1, "email": ""}],
        [{"id": 0, "email": "one@example.com"}],
        [
            {"id": 1, "email": "one@example.com"},
            {"id": 1, "email": "two@example.com"},
        ],
    ],
)
def test_find_duplicate_emails_rejects_invalid_records(customers):
    with pytest.raises(ValueError):
        find_duplicate_emails(customers)
