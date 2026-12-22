#!/bin/sh
set -eu
exec python -m uvicorn src.backend.main:app --host 0.0.0.0 --port 8000
