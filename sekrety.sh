#!/bin/bash
# Поиск секретов во всех новых коммитах заявки или слияния. Зовёт процесс GitHub; нужна полная история (fetch-depth: 0).
# Код 0 — чисто, 1 — нашёл, 2 — не проверено. Найденное не печатает. Программа закреплена по версии и сумме.
# Свои правила и исключения проекта (.gitleaks.toml, .gitleaksignore) берёт из общего кода, а не из заявки.
set -uo pipefail
V=8.30.1
SUMMA_ARHIVA=551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb
SUMMA=88f91962aa2f93ac6ab281d553b9e125f5197bbbce38f9f2437f7299c32e5509
ne_provereno() { echo "НЕ ПРОВЕРЕНО · секреты · $1"; exit 2; }
ta_samaya() { echo "$1  $2" | sha256sum -c --status - 2>/dev/null; }
T="$(mktemp -d)" || ne_provereno 'нет временной папки'
trap 'rm -rf "$T"' EXIT

G="${RUNNER_TOOL_CACHE:-$HOME/.cache}/gitleaks/$V/gitleaks"
if ! ta_samaya "$SUMMA" "$G"; then
  curl -fsSL --retry 3 --retry-all-errors --max-time 120 -o "$T/a.tgz" "${GITLEAKS_OTKUDA:-https://github.com/gitleaks/gitleaks/releases/download}/v$V/gitleaks_${V}_linux_x64.tar.gz" \
    && ta_samaya "$SUMMA_ARHIVA" "$T/a.tgz" && tar -xzf "$T/a.tgz" -C "$T" gitleaks && ta_samaya "$SUMMA" "$T/gitleaks" || ne_provereno 'gitleaks не скачался или сумма не та'
  mkdir -p "$(dirname "$G")" && install -m 755 "$T/gitleaks" "$G.$$" && mv -f "$G.$$" "$G" || ne_provereno 'gitleaks не лёг в папку раннера'
fi

# С чего начинаются новые коммиты: у заявки — от общего кода, у слияния — от прежней головы; у самой первой отправки — с начала.
read -r VID NACHALO < <(python3 -I - "${GITHUB_EVENT_PATH:-}" <<'P'
import json, sys
try:
    s = json.load(open(sys.argv[1], encoding='utf-8'))
except (OSError, ValueError):
    s = {}
print(*(('zayavka', s['pull_request']['base']['sha']) if s.get('pull_request') else ('sliyanie', s.get('before') or '-')))
P
)
if [ "$VID" = zayavka ]; then
  OBSHCHII="$NACHALO"; KAKIE="$(git merge-base "$NACHALO" HEAD)..HEAD" || ne_provereno "нет общего предка с $NACHALO"
elif [[ "$NACHALO" =~ ^0+$ ]]; then
  OBSHCHII=HEAD; KAKIE=HEAD
else
  OBSHCHII=HEAD; KAKIE="$NACHALO..HEAD"
fi
N="$(git rev-list --count "$KAKIE" 2>/dev/null)" && [ "$N" -gt 0 ] || ne_provereno "неизвестно, какие коммиты новые: $KAKIE"
STROK="$(git log --no-renames --diff-merges=first-parent --numstat --format= "$KAKIE" | awk '$1 ~ /^[0-9]+$/ {s += $1} END {print s + 0}')"

for f in .gitleaks.toml .gitleaksignore; do git show "$OBSHCHII:$f" > "$T/$f" 2>/dev/null || : > "$T/$f"; done
[ -s "$T/.gitleaks.toml" ] || printf '[extend]\nuseDefault = true\n' > "$T/.gitleaks.toml"
# Смотрим из папки .git, а не из проекта: там не видно ни .gitleaksignore заявки, ни её пометки «двоичный» в .gitattributes.
iskat() {
  "$G" git --no-banner --no-color --redact -c "$T/.gitleaks.toml" -i "$T/.gitleaksignore" --ignore-gitleaks-allow \
    --log-opts="--no-renames --diff-merges=first-parent $KAKIE" "$@" "$(git rev-parse --absolute-git-dir)"
}
iskat --exit-code 1 -f json -r "$T/o.json" > "$T/zhurnal" 2>&1
KOD=$?
SKOLKO="$(sed -n 's/.* \([0-9][0-9]*\) commits scanned.*/\1/p' "$T/zhurnal" | tail -1)"
if [ "$KOD" = 1 ] && grep -q 'leaks found' "$T/zhurnal"; then
  echo "КРАСНО · секреты · ключ уже в истории: смени его, потом убери из коммитов"
  python3 -I -c 'import json, sys; [print("  ", x["RuleID"], x["File"] + ":" + str(x["StartLine"]), "коммит", x["Commit"][:8]) for x in json.load(open(sys.argv[1]))[:20]]' "$T/o.json"
  exit 1
fi
[ "$KOD" = 0 ] && [ -n "$SKOLKO" ] && ! grep -qE '(^| )ERR ' "$T/zhurnal" || ne_provereno "gitleaks сорвался, код $KOD: $(tail -2 "$T/zhurnal" | cut -c1-300)"
[ "$SKOLKO" -gt 0 ] || [ "$STROK" = 0 ] || ne_provereno "добавлено строк $STROK, а просмотрено коммитов 0"
echo "ЗЕЛЕНО · секреты · коммитов $N, просмотрено $SKOLKO, добавлено строк $STROK"
