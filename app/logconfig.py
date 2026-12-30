import json
import logging
from datetime import datetime, timezone

class JsonFormatter(logging.Formatter):
    def format(self, record):
        data = {"timestamp":datetime.now(timezone.utc).isoformat(),"level":record.levelname,
                "logger":record.name,"message":record.getMessage()}
        for field in ("request_id","method","path","status","latency_ms","service_id"):
            if hasattr(record,field):
                data[field] = getattr(record,field)
        if record.exc_info:
            data["exception"] = self.formatException(record.exc_info)
        return json.dumps(data)

def configure_logging():
    logger = logging.getLogger("app")
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
