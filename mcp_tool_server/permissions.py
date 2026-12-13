from __future__ import annotations

import json
import os
from dataclasses import dataclass


class PermissionDenied(Exception):
    pass


@dataclass(frozen=True)
class Principal:
    key_id: str
    scopes: frozenset[str]


class PermissionRegistry:
    def __init__(self, keys: dict[str, list[str]]):
        self._keys = {
            key: Principal(key_id=key, scopes=frozenset(scopes))
            for key, scopes in keys.items()
        }

    @classmethod
    def from_env(cls) -> "PermissionRegistry":
        raw = os.getenv("MCP_API_KEYS")
        if raw:
            return cls({key: list(scopes) for key, scopes in json.loads(raw).items()})
        return cls(
            {
                "demo-read-key": ["read:docs", "read:weather", "read:rates"],
                "demo-write-key": [
                    "read:docs",
                    "read:weather",
                    "read:rates",
                    "write:tickets",
                ],
                "admin-key": ["*"],
            }
        )

    def authenticate(self, api_key: str | None) -> Principal | None:
        if not api_key:
            return None
        return self._keys.get(api_key)

    @staticmethod
    def allows(principal: Principal, required_scope: str) -> bool:
        if "*" in principal.scopes:
            return True
        if required_scope in principal.scopes:
            return True
        family = required_scope.split(":", 1)[0]
        return f"{family}:*" in principal.scopes
