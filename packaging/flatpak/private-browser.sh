#!/bin/sh
cd /app/share/private-browser
exec python3 -m ui_linux.app "$@"
