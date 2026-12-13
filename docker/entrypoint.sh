#!/bin/sh
set -eu

# Garante HOME gravavel caso o container seja iniciado com --user <uid>:<gid> arbitrario do host
if [ -z "${HOME:-}" ] || [ "$HOME" = "/" ] || [ ! -w "$HOME" ]; then
    export HOME="/tmp"
fi

# Encerramento imediato ao receber SIGTERM/SIGINT durante o teardown do EnvironmentManager
if [ "$#" -eq 0 ] || { [ "$1" = "sleep" ] && [ "${2:-}" = "infinity" ]; }; then
    trap 'exit 0' TERM INT
    while true; do
        sleep 1 &
        wait $!
    done
fi

exec "$@"
