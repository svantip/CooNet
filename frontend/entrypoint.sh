#!/bin/sh
# Sync dependencies when package.json is volume-mounted with newer deps
npm install --prefer-offline 2>/dev/null
exec npm run dev -- --host 0.0.0.0 --port 3000
