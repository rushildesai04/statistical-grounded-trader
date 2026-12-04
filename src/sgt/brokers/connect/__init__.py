"""Broker connections (owner 2026-12-04): authenticated account access and verified connectivity for Charles Schwab,
Webull and Robinhood, through each broker's official interface only.

Connectivity, not trading. Nothing in this package can place, change or cancel an order, move money, or accept an
agreement: its HTTP helper sends GET requests, and POST only to a broker's own token endpoint. The order-capable
adapters (``sgt.brokers.schwab``, ``sgt.brokers.webull_client`` with ``orders="none"``) are not used to write here.

Nothing in the trading books imports this package, and it writes no table or file a book, a registered study or a
report's total reads (a test pins that): a connection existing or failing cannot change a strategy decision.

One command drives it: ``scripts/broker_setup.py`` (status, connect, verify, disconnect).
"""
from sgt.brokers.connect.core import (  # noqa: F401
    CONNECTED,
    EXPIRED,
    NEEDS_APP,
    NEEDS_LOGIN,
    REFUSED,
    UNSUPPORTED,
    KeychainSecrets,
    MemorySecrets,
    Status,
)
