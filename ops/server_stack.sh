#!/bin/sh
# Read-only: the Kaggle CLI's error inside the server (end of the traceback only; never prints the token).
echo "=== kaggle"
K=/opt/kaggle/bin/kaggle; [ -x "$K" ] || K=kaggle
KAGGLE_CONFIG_DIR=/tmp/kcfg timeout 60 "$K" kernels list --mine --page-size 1 2>&1 | tail -6
pip show kaggle 2>/dev/null | head -2
echo "home=$HOME user=$(id -un)"
# audit run 2026-12-06T04:04:34Z
