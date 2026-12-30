"""Only explicitly trusted HTTP origins can be probed; no redirects or ambient proxies."""
from dataclasses import dataclass
from time import perf_counter
from urllib.parse import urlsplit
import httpx
from app.config import settings

def origin(url: str):
    # Reject whitespace/control chars and backslash parser ambiguities.
    if any(ord(x) <= 32 or ord(x) == 127 for x in url) or "\\" in url:
        raise ValueError("URL contains invalid characters")
    try:
        parsed = urlsplit(url)
        port = parsed.port
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username is not None or parsed.password is not None or parsed.fragment:
            raise ValueError("Use an HTTP(S) URL without credentials or fragments")
        host = parsed.hostname.lower()
        if "%" in host:
            raise ValueError("Encoded hosts are not allowed")
        port = port or (443 if parsed.scheme == "https" else 80)
        return parsed.scheme, host, port
    except ValueError as exc:
        raise ValueError("Use a valid HTTP(S) URL without credentials or fragments") from exc

def validate_target(url: str):
    allowed = {origin(item.strip()) for item in settings().monitor_allowed_origins.split(",") if item.strip()}
    if origin(url) not in allowed:
        raise ValueError("URL origin is not in MONITOR_ALLOWED_ORIGINS")

@dataclass(frozen=True)
class ProbeResult:
    status: str  # UP, SLOW, DOWN
    latency_ms: int
    http_status: int | None = None
    error: str | None = None

def probe(url: str, timeout: int, threshold: int, transport=None) -> ProbeResult:
    start = perf_counter()
    try:
        validate_target(url)  # recheck even for persisted URLs after config changes
        with httpx.Client(timeout=timeout, follow_redirects=False, trust_env=False, transport=transport) as client:
            # Inspect headers only, never read arbitrary response bodies.
            with client.stream("GET", url, headers={"User-Agent":"ServiceWatch/1.0"}) as response:
                code = response.status_code
        ms = round((perf_counter() - start) * 1000)
        if not 200 <= code < 300:
            return ProbeResult("DOWN", ms, code, f"HTTP {code}")
        if ms > threshold:
            return ProbeResult("SLOW", ms, code, "Latency threshold exceeded")
        return ProbeResult("UP", ms, code)
    except ValueError:
        return ProbeResult("DOWN", 0, None, "Target origin not allowed")
    except httpx.TimeoutException:
        return ProbeResult("DOWN", round((perf_counter()-start)*1000), None, "Request timed out")
    except httpx.HTTPError:
        return ProbeResult("DOWN", round((perf_counter()-start)*1000), None, "Connection or HTTP protocol failed")

def get_probe():
    return probe
