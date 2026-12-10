"""Права доступа к документам и фрагментам."""

from neuro_reliability.access.grants import AccessGrant
from neuro_reliability.access.grants import GrantRegistry
from neuro_reliability.access.grants import narrow

__all__ = [
    "AccessGrant",
    "GrantRegistry",
    "narrow",
]
