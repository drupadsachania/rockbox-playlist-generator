#!/bin/bash
fuser -k 8000/tcp || true
pkill -f "python3 web/app.py" || true
nohup python3 web/app.py > server_log_v1_verify.txt 2>&1 &
echo $! > .backend.pid
sleep 15
curl -s -I http://127.0.0.1:8000/api/stats
