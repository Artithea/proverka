#!/usr/bin/env bash
# Заслон на секреты в proverka-hook-push закрыт при поломке: сбой gitleaks, пустой или нечитаемый
# отчёт — отправка стоит; чистый ответ — идёт. Подложный gitleaks и свод правил — во временном HOME,
# настоящий прибор и ключи не трогаются. Запуск: bash tests/hook-push-sekrety.test.sh [путь к хуку]
set -u
HOOK="$(readlink -f "${1:-$(dirname "$0")/../proverka-hook-push}")"
t="$(mktemp -d)"; trap 'rm -rf "$t"' EXIT
mkdir -p "$t/home/.local/bin" "$t/home/.config/gitleaks" "$t/repo"
printf '[[rules]]\nid = "t"\nregex = \x27zzz\x27\n' > "$t/home/.config/gitleaks/gitleaks.toml"
cat > "$t/home/.local/bin/gitleaks" <<'G'
#!/usr/bin/env bash
rep=""; while [ $# -gt 0 ]; do [ "$1" = "--report-path" ] && rep="$2"; [ "$1" = "--log-opts" ] && printf '%s\n' "$2" >> "${FAKE_LOG:-/dev/null}"; shift; done
n=0; [ -n "${FAKE_CNT:-}" ] && { n=$(( $(cat "$FAKE_CNT" 2>/dev/null || echo 0) + 1 )); echo "$n" > "$FAKE_CNT"; }
if [ "$n" -ge 2 ] && [ -n "${FAKE_RC2:-}" ]; then FAKE_RC="$FAKE_RC2"; FAKE_REPORT="${FAKE_REPORT2-}"; fi
[ -n "$rep" ] && printf '%s' "${FAKE_REPORT-}" > "$rep"
exit "${FAKE_RC:-0}"
G
chmod +x "$t/home/.local/bin/gitleaks"
git -C "$t/repo" init -q && git -C "$t/repo" -c user.name=t -c user.email=t@t commit -q --allow-empty -m x
sha="$(git -C "$t/repo" rev-parse HEAD)"
ok=0; bad=0
check() { # check <ожидаемый код> <код gitleaks> <отчёт> <описание>
  local want="$1" rc="$2" rep="$3" what="$4" got
  ( cd "$t/repo" && printf 'refs/heads/main %s refs/heads/main %s\n' "$sha" 0000000000000000000000000000000000000000 \
      | HOME="$t/home" FAKE_RC="$rc" FAKE_REPORT="$rep" bash "$HOOK" origin x >/dev/null 2>&1 ); got=$?
  if [ "$got" = "$want" ]; then ok=$((ok+1)); else bad=$((bad+1)); echo "ПРОВАЛ: $what — ждали $want, получили $got"; fi
}
F='[{"RuleID":"r","File":"a","StartLine":1,"Commit":"c"}]'
check 1 137 ''        'gitleaks убит (137), отчёт пуст — стоп'
check 1 2   ''        'gitleaks: неподдерживаемое выражение в своде (2) — стоп'
check 1 124 ''        'срок вышел (124) — стоп'
check 1 1   ''        'код 1, отчёт пуст — стоп'
check 1 1   'мусор'   'код 1, отчёт не читается — стоп'
check 1 0   'мусор'   'код 0, отчёт не читается — стоп'
check 1 0   '{"a":1}' 'код 0, отчёт не список — стоп'
check 1 1   "$F"      'код 1, находка — стоп'
check 0 0   '[]'      'код 0, пустой список — идёт'
check 1 0   ''        'код 0, отчёт не записан — стоп: пусто не «чисто»'
# Пустой свод правил gitleaks читает как «чисто» — заслон обязан стоять.
cp "$t/home/.config/gitleaks/gitleaks.toml" "$t/rules.bak"; : > "$t/home/.config/gitleaks/gitleaks.toml"
check 1 0 '[]' 'свод правил пуст — стоп'
cp "$t/rules.bak" "$t/home/.config/gitleaks/gitleaks.toml"
# Старого конца ветки у нас нет (push --force поверх чужого): диапазон «старый..новый» git не разберёт,
# а gitleaks на такой ошибке отвечает 0 и «[]». Заслон обязан проверить новые коммиты как новую ветку.
unk=1111111111111111111111111111111111111111
got=$( cd "$t/repo" && printf 'refs/heads/main %s refs/heads/main %s\n' "$sha" "$unk" \
  | HOME="$t/home" FAKE_RC=0 FAKE_REPORT='[]' FAKE_LOG="$t/log" bash "$HOOK" origin x >/dev/null 2>&1; echo $? )
if [ "$got" = 0 ] && grep -q -- "$sha --not --remotes" "$t/log" 2>/dev/null; then ok=$((ok+1)); else bad=$((bad+1)); echo "ПРОВАЛ: неизвестный старый конец — ждали проверку «$sha --not --remotes» и пропуск, получили код $got, диапазоны: $(tr '\n' ' ' < "$t/log" 2>/dev/null)"; fi
# Две ветки в одной отправке: первая чистая (0, «[]»), на второй прибор убит (137) — заслон обязан стоять.
git -C "$t/repo" branch -q b2
got=$( cd "$t/repo" && printf 'refs/heads/main %s refs/heads/main 0000000000000000000000000000000000000000\nrefs/heads/b2 %s refs/heads/b2 0000000000000000000000000000000000000000\n' "$sha" "$sha" \
  | HOME="$t/home" FAKE_CNT="$t/cnt" FAKE_RC=0 FAKE_REPORT='[]' FAKE_RC2=137 FAKE_REPORT2='' bash "$HOOK" origin x >/dev/null 2>&1; echo $? )
if [ "$got" = 1 ]; then ok=$((ok+1)); else bad=$((bad+1)); echo "ПРОВАЛ: две ветки, сбой прибора — ждали 1, получили $got"; fi
echo "hook-push секреты: верно $ok, неверно $bad"
[ "$bad" = 0 ]
