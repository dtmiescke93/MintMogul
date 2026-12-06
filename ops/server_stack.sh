#!/bin/sh
# Read-only: the Kaggle CLI's error inside the server (end of the traceback only; never prints the token).
echo "=== kaggle"
KAGGLE_USERNAME="$KAGGLE_USERNAME" KAGGLE_API_TOKEN="$KAGGLE_API_TOKEN" timeout 60 kaggle --version 2>&1 | tail -6
pip show kaggle 2>/dev/null | head -2
echo "home=$HOME user=$(id -un)"
