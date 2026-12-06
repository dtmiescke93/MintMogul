#!/bin/sh
# Read-only: where each Python process is right now (py-spy), plus the Kaggle CLI error. Run inside the server as root.
pip install -q py-spy >/dev/null 2>&1
for pid in $(pgrep -f "python"); do
  echo "=== PID $pid: $(tr '\0' ' ' < /proc/$pid/cmdline | cut -c1-120)"
  py-spy dump --pid "$pid" 2>&1 | head -80
done
echo "=== kaggle"
su mm -s /bin/sh -c "KAGGLE_USERNAME=$KAGGLE_USERNAME KAGGLE_API_TOKEN=$KAGGLE_API_TOKEN kaggle --version" 2>&1 | tail -8
pip show kaggle 2>/dev/null | head -3
grep -n "timeout\|busy" /app/mintmogul/db.py | head -5
