#!/bin/bash
# (Anti-stall Tầng 1) launchd wrapper — môi trường đầy đủ cho Homebrew Python.
export HOME="/Users/hoivu"
unset SECURITYSESSIONID XPC_FLAGS XPC_SERVICE_NAME 2>/dev/null
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:$PATH"
cd /Users/hoivu/orca/agentos
exec .venv/bin/python -m uvicorn services.api.app:app --host 0.0.0.0 --port 8080 --env-file .env
