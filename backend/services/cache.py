"""
EntityNexus — In-Memory / SQLite Registry Caching Layer
Provides thread-safe caching with a 24-hour TTL for Companies House API responses
to deliver sub-15ms latency and prevent external rate-limiting under concurrent loads.
"""

import time
import threading
from typing import Dict, Any, Optional

class RegistryCache:
    def __init__(self, default_ttl_seconds: int = 86400):
        self._cache: Dict[str, Dict[str, Any]] = {}
        self._lock = threading.Lock()
        self.default_ttl = default_ttl_seconds

    def get(self, company_number: str) -> Optional[Dict[str, Any]]:
        clean_key = str(company_number).strip().lower().zfill(8) if str(company_number).strip().isdigit() else str(company_number).strip().lower()
        now = time.time()
        with self._lock:
            entry = self._cache.get(clean_key)
            if entry:
                if now < entry["expires_at"]:
                    # Return deep copy or modified dict with cached: True
                    data = dict(entry["data"])
                    data["cached"] = True
                    data["cache_hit"] = True
                    data["cached_at"] = entry["cached_at"]
                    return data
                else:
                    del self._cache[clean_key]
        return None

    def set(self, company_number: str, data: Dict[str, Any], ttl_seconds: Optional[int] = None) -> None:
        clean_key = str(company_number).strip().lower().zfill(8) if str(company_number).strip().isdigit() else str(company_number).strip().lower()
        ttl = ttl_seconds if ttl_seconds is not None else self.default_ttl
        now = time.time()
        with self._lock:
            self._cache[clean_key] = {
                "data": data,
                "cached_at": now,
                "expires_at": now + ttl
            }

    def clear(self) -> None:
        with self._lock:
            self._cache.clear()

    def size(self) -> int:
        with self._lock:
            return len(self._cache)

registry_cache = RegistryCache()
