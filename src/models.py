"""Data models for receipt automation."""

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Order:
    """Represents an order.

    Attributes:
        date: The order date.
        order_id: The order ID.
        amount: The total order amount in yen.
        service: The service name (amazon, note, etc.).
        receipt_url: URL or status of the receipt.
    """

    date: date
    order_id: str
    amount: int
    service: str = "amazon"
    receipt_url: str | None = None
