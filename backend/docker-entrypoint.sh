#!/bin/sh
set -e

mkdir -p /data
touch /data/hco_study.db

# HCO_LOG_FORMAT=json (production compose): one JSON object per log line.
if [ "${HCO_LOG_FORMAT:-text}" = "json" ]; then
    exec uvicorn main:app --host 0.0.0.0 --port 8000 --log-config log_config.json
fi
exec uvicorn main:app --host 0.0.0.0 --port 8000
