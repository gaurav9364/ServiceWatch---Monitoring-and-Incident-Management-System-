import json
import logging
from functools import lru_cache
from redis import Redis
from redis.exceptions import RedisError
from app.config import settings

log = logging.getLogger(__name__)

class DashboardCache:
    def __init__(self, client, key="servicewatch:dashboard:v1", ttl=10):
        self.client, self.key, self.ttl = client, key, ttl

    def read(self):
        try:
            value = self.client.get(self.key)
            return json.loads(value) if value else None
        except (RedisError, ValueError):
            log.warning("Dashboard cache read failed; querying database")
            return None

    def write(self, data):
        try:
            self.client.setex(self.key, self.ttl, json.dumps(data))
        except RedisError:
            log.warning("Dashboard cache write failed")

    def invalidate(self):
        try:
            self.client.delete(self.key)
        except RedisError:
            log.warning("Dashboard cache invalidation failed")

@lru_cache
def get_cache():
    cfg = settings()
    return DashboardCache(Redis.from_url(cfg.redis_url, socket_timeout=1, socket_connect_timeout=1), ttl=cfg.cache_ttl_seconds)
