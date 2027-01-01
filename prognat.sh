#!/bin/bash
# Все случаи программы разом. Код 0 — все зелёные. Крючок отправки — отдельно: tests/hook-push-sekrety.test.sh.
cd "$(dirname "$0")/tests" || exit 2
T="$(mktemp -d)" || exit 2
trap 'rm -rf "$T"' EXIT
printf '%s\0' test_*.py | xargs -0 -P 8 -I{} sh -c 'python3 {} > "$0/{}" 2>&1; k=$?; [ $k = 0 ] || cat "$0/{}"; tail -3 "$0/{}" | tr "\n" " "; echo "{} код $k"; exit $k' "$T"
