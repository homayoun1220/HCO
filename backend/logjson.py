"""JSON log lines for production (HCO_LOG_FORMAT=json).

One JSON object per line on stdout: ts (UTC, ISO 8601), level, logger, msg,
plus the request fields of uvicorn access lines (client, method, path,
status). Docker's json-file driver and most log shippers ingest these as-is.
"""

import json
import logging
import time

# Standard LogRecord attributes; anything else passed via `extra=` is kept.
_RESERVED = set(vars(logging.LogRecord("", 0, "", 0, "", (), None))) | {"message", "asctime", "color_message"}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        out = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(record.created)) + f".{int(record.msecs):03d}Z",
            "level": record.levelname.lower(),
            "logger": record.name,
        }
        if record.name == "uvicorn.access" and isinstance(record.args, tuple) and len(record.args) == 5:
            client, method, path, _http, status = record.args
            out.update(msg="request", client=client, method=method, path=path, status=int(status))
        else:
            out["msg"] = record.getMessage()
        for key, value in vars(record).items():
            if key not in _RESERVED and not key.startswith("_"):
                out[key] = value if isinstance(value, (str, int, float, bool, type(None))) else str(value)
        if record.exc_info:
            out["exc"] = self.formatException(record.exc_info)
        return json.dumps(out, ensure_ascii=False)
