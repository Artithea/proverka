#!/usr/bin/env bash
# Заслон на секреты в proverka-hook-push закрыт при поломке: сбой gitleaks, пустой или нечитаемый отчёт — отправка
# стоит; чистый разобранный отчёт — идёт. Значение ключа не попадает ни в ответ хука, ни на диск; путь к файлу и имя
# ссылки не печатаются. Подложный gitleaks и свод правил — во временном HOME, настоящий прибор и ключи не трогаются;
# ключ выдуманный и собирается при запуске (целиком в тексте теста его нет).
# Запуск: bash tests/hook-push-sekrety.test.sh [путь к хуку]
# Случаи с ключом — настоящим gitleaks: HOOK_TEST_GITLEAKS=~/.local/bin/gitleaks bash tests/hook-push-sekrety.test.sh
set -u
HOOK="$(readlink -f "${1:-$(dirname "$0")/../proverka-hook-push}")"
REAL="${HOOK_TEST_GITLEAKS:-}"
t="$(mktemp -d)"; trap 'rm -rf "$t"' EXIT
mkdir -p "$t/home/.local/bin" "$t/home/.config/gitleaks" "$t/repo" "$t/tmp"
export TMPDIR="$t/tmp"   # временные файлы хука — только внутри каталога теста
cat > "$t/home/.config/gitleaks/gitleaks.toml" <<'T'
[[rules]]
id = "t-anthropic"
regex = '''\bsk-(ant|a)-[A-Za-z0-9_-]{20,}\b'''

[allowlist]
paths = ['''^fixtures/''']
T
cat > "$t/home/.local/bin/gitleaks" <<'G'
#!/usr/bin/env bash
# Подложный gitleaks. Без FAKE_KEY отвечает FAKE_RC/FAKE_REPORT (с --pipe — FAKE_PIPE_RC/FAKE_PIPE_REPORT), в журнал
# пишет FAKE_STDERR (с --pipe — FAKE_PIPE_STDERR): так проверяются сбои прибора. С FAKE_KEY ищет ключ, как настоящий
# 8.30.1 (сверено на нём): строки «+» из разделов «diff --git» вывода git log -p -U0 по --log-opts (сочетанный вид
# «diff --cc» не разбирает); строка с gitleaks:allow не в счёт без --ignore-gitleaks-allow; непустой .gitleaksignore
# по пути -i (по умолчанию «.») или в --source глушит находку; с --pipe ищет во входе.
# Отчёт — как у настоящего с --redact при правиле с группой (ant|a): Secret спрятан, тело ключа осталось в Match.
# «-» — отчёт в stdout; FAKE_REPORT_AS_FILE — как gitleaks, не знающий «-»: пишет файл с таким именем.
# В FAKE_LOG — --log-opts, путь отчёта и права текущего каталога. FAKE_PIPE_SLEEP — с --pipe прочесть вход, записать
# свой номер процесса в FAKE_PIPE_PID и спать: так проверяется, что фоновый прибор не переживает хук.
# Журнал — в формате настоящего: «время уровень сообщение». FAKE_KEY_B64 — ключ в base64 тоже находка (настоящий
# раскодирует base64). --log-level debug — как у настоящего: сбой своего git — «DBG command aborted …», найденный
# ключ и раскодированное содержимое — «DBG segment found» с телом ключа, с «error: …», с «error=access_denied».
rep=""; opts=""; src="."; ign="."; pipe=0; allow=1; lvl=info
while [ $# -gt 0 ]; do
  case "$1" in
    --log-level) lvl="$2"; shift;;
    --report-path) rep="$2"; printf 'report-path=%s\ncwd=%s\n' "$2" "$(stat -c %a .)" >> "${FAKE_LOG:-/dev/null}"; shift;;
    --log-opts) opts="$2"; printf '%s\n' "$2" >> "${FAKE_LOG:-/dev/null}"; shift;;
    --source) src="$2"; shift;;
    --gitleaks-ignore-path|-i) ign="$2"; shift;;
    --pipe) pipe=1;;
    --ignore-gitleaks-allow) allow=0;;
  esac
  shift
done
if [ "$pipe" = 1 ]; then
  input="$(cat)"; rc="${FAKE_PIPE_RC:-0}"; report="${FAKE_PIPE_REPORT-[]}"
  [ -n "${FAKE_PIPE_STDERR:-}" ] && printf '%s\n' "$FAKE_PIPE_STDERR" >&2
  [ -n "${FAKE_PIPE_SLEEP:-}" ] && { echo "$$" > "$FAKE_PIPE_PID"; exec sleep "$FAKE_PIPE_SLEEP"; }
else
  # FAKE_WAIT_FOR: основной проход отвечает только когда фоновый уже запущен (до 5 с) — иначе проба гашения слепа.
  if [ -n "${FAKE_WAIT_FOR:-}" ]; then for _ in $(seq 50); do [ -s "$FAKE_WAIT_FOR" ] && break; sleep 0.1; done; fi
  [ -n "${FAKE_STDERR:-}" ] && printf '%s\n' "$FAKE_STDERR" >&2
  n=0; [ -n "${FAKE_CNT:-}" ] && { n=$(( $(cat "$FAKE_CNT" 2>/dev/null || echo 0) + 1 )); echo "$n" > "$FAKE_CNT"; }
  rc="${FAKE_RC:-0}"; report="${FAKE_REPORT-}"
  if [ "$n" -ge 2 ] && [ -n "${FAKE_RC2:-}" ]; then rc="$FAKE_RC2"; report="${FAKE_REPORT2-}"; fi
fi
if [ -n "${FAKE_KEY:-}" ]; then
  if [ "$pipe" = 0 ]; then
    # Ошибки внутреннего git — в журнал с «ERR [git] », как у настоящего (файл — в текущем каталоге и сразу удаляется).
    # shellcheck disable=SC2086
    patch="$(git -C "$src" log -p -U0 --format='C %H' $opts 2>.fake-git-err)"; grc=$?
    sed 's/^/4:00AM ERR [git] /' .fake-git-err >&2; rm -f .fake-git-err
    [ "$grc" != 0 ] && [ "$lvl" = debug ] && printf '4:00AM DBG command aborted error="exit status %s"\n' "$grc" >&2
    input="$(printf '%s\n' "$patch" | awk '/^C [0-9a-f]+$/{g=0; next} /^diff --git /{g=1; next} /^diff --(cc|combined) /{g=0; next} g && /^\+/ && !/^\+\+\+ /')"
  fi
  hits="$(printf '%s\n' "$input" | grep -F -e "$FAKE_KEY" ${FAKE_KEY_B64:+-e "$FAKE_KEY_B64"})"
  if [ "$lvl" = debug ]; then
    printf '%s\n' "$input" | grep -q 'error=access_denied' && printf '4:00AM DBG segment found: original="%%2Fhome" pos=1 -> "/home" decoder=percent context="cb?error=access_denied"\n' >&2
    [ -n "${FAKE_KEY_B64:-}" ] && printf '%s\n' "$input" | grep -qF -- "$FAKE_KEY_B64" && printf '4:00AM DBG segment found: original="%s" pos=1 -> "error: %s" decoder=base64\n' "$FAKE_KEY_B64" "$FAKE_KEY" >&2
  fi
  [ "$allow" = 1 ] && hits="$(printf '%s\n' "$hits" | grep -v 'gitleaks:allow')"
  for f in "$ign" "$ign/.gitleaksignore" "$src/.gitleaksignore"; do [ -f "$f" ] && [ -s "$f" ] && hits=""; done
  if [ -n "$hits" ]; then
    rc=1; report="[{\"RuleID\":\"t-anthropic\",\"File\":\"s.txt\",\"StartLine\":1,\"Commit\":\"c0ffee00\",\"Secret\":\"REDACTED\",\"Match\":\"sk-REDACTED-${FAKE_KEY#*-*-}\"}]"
    echo "отчёт с телом ключа выдан" >> "${FAKE_LOG:-/dev/null}"
    [ "$lvl" = debug ] && printf '4:00AM DBG segment found: original="%s" pos=1 -> "%s" decoder=percent\n' "$FAKE_KEY" "$FAKE_KEY" >&2
  else
    rc=0; report='[]'
  fi
fi
if [ "$rep" = "-" ] && [ -z "${FAKE_REPORT_AS_FILE:-}" ]; then printf '%s' "$report"
elif [ -n "$rep" ]; then printf '%s' "$report" > "$rep"; fi
exit "$rc"
G
chmod +x "$t/home/.local/bin/gitleaks"
# Обёртка для пробы обрыва (HOME=$t/homek): прибор по пути WRAP_GL — подложный или настоящий — отвечает сам, затем
# основной проход (не --pipe) гасит хук, как Ctrl-C или срок команды у сессии. Гасятся все предки с хуком в строке
# запуска (сам хук и его подоболочки): ловушки не срабатывают, временный каталог остаётся. Совпадение — только строка
# «bash <хук> …» (сам тест получает путь хука аргументом); первый чужой предок после совпадения — конец. Цепочка
# собирается ДО гашения: у снятого процесса родителя уже не прочитать.
mkdir -p "$t/homek/.local/bin" "$t/homek/.config/gitleaks"
cp "$t/home/.config/gitleaks/gitleaks.toml" "$t/homek/.config/gitleaks/gitleaks.toml"
cat > "$t/homek/.local/bin/gitleaks" <<'K'
#!/usr/bin/env bash
"$WRAP_GL" "$@"; rc=$?
case " $* " in *" --pipe "*) exit "$rc";; esac
if [ -n "${FAKE_KILL:-}" ]; then
  p=$PPID; hit=0; victims=""
  for _ in 1 2 3 4 5 6 7 8; do
    case "$(ps -o args= -p "$p" 2>/dev/null)" in
      "bash $FAKE_KILL "*) victims="$victims $p"; hit=1;;
      *) [ "$hit" = 1 ] && break;;
    esac
    p="$(ps -o ppid= -p "$p" 2>/dev/null | tr -d ' ')"; [ -n "$p" ] && [ "$p" != 1 ] || break
  done
  # shellcheck disable=SC2086
  [ -n "$victims" ] && kill -KILL $victims
  echo "погашены:$victims" >> "${FAKE_LOG:-/dev/null}"
fi
exit "$rc"
K
chmod +x "$t/homek/.local/bin/gitleaks"
# Обёртка git для проб сбоев (в PATH — только там, где нужна). GITWRAP=logp-fail: вызов «log -p -U0» без --merges
# (так git зовут gitleaks и свой прогон хука) выходит с 1 без вывода и без stderr. GITWRAP=batch-missing и batch-blob:
# ответ «cat-file --batch-check» подменяется на «missing» или на тип blob.
mkdir -p "$t/gitwrap"
printf '#!/usr/bin/env bash\nreal=%q\n' "$(command -v git)" > "$t/gitwrap/git"
cat >> "$t/gitwrap/git" <<'W'
log=0; p=0; u0=0; merges=0; bc=0
for a in "$@"; do case "$a" in log) log=1;; -p) p=1;; -U0) u0=1;; --merges) merges=1;; --batch-check) bc=1;; esac; done
case "${GITWRAP:-}" in
  logp-fail) [ "$log$p$u0$merges" = 1110 ] && exit 1;;
  batch-missing) [ "$bc" = 1 ] && { "$real" "$@" | awk '{print $1, "missing"}'; exit "${PIPESTATUS[0]}"; };;
  batch-blob) [ "$bc" = 1 ] && { "$real" "$@" | awk '{print $1, "blob", $3}'; exit "${PIPESTATUS[0]}"; };;
esac
exec "$real" "$@"
W
chmod +x "$t/gitwrap/git"
git -C "$t/repo" init -q && git -C "$t/repo" -c user.name=t -c user.email=t@t commit -q --allow-empty -m x
sha="$(git -C "$t/repo" rev-parse HEAD)"
Z=0000000000000000000000000000000000000000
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
# п.6: сбой внутреннего git log gitleaks 8.30.1 отдаёт как «0, []» с «ERR [git] fatal: …» в журнале.
# Признак — только уровень ERR или FTL (вид настоящего: «время уровень сообщение»), слова в сообщениях не ищутся.
FAKE_STDERR='4:00AM ERR [git] fatal: bad object 0123abcd' check 1 0 '[]' 'журнал: ERR [git] fatal:, отчёт «[]» — стоп'
FAKE_STDERR='4:00AM ERR error="stderr is not empty"'      check 1 0 '[]' 'журнал: ERR error= (вид 8.30.1), отчёт «[]» — стоп'
FAKE_STDERR=$'\e[90m4:00AM\e[0m \e[31mERR\e[0m failed'      check 1 0 '[]' 'журнал: ERR в цветах, отчёт «[]» — стоп'
FAKE_STDERR='4:00AM FTL cannot start'                     check 1 0 '[]' 'журнал: FTL, отчёт «[]» — стоп'
FAKE_STDERR='4:00AM INF 1 commits scanned.'               check 0 0 '[]' 'журнал без ошибок, отчёт «[]» — идёт'
FAKE_STDERR='4:00AM INF cb?error=access_denied [git] fatal: в тексте' check 0 0 '[]' 'слова error=, [git], fatal: внутри строки INF — идёт'
# Пустой свод правил gitleaks читает как «чисто» — заслон обязан стоять.
cp "$t/home/.config/gitleaks/gitleaks.toml" "$t/rules.bak"; : > "$t/home/.config/gitleaks/gitleaks.toml"
check 1 0 '[]' 'свод правил пуст — стоп'
cp "$t/rules.bak" "$t/home/.config/gitleaks/gitleaks.toml"
# Старого конца ветки у нас нет (push --force поверх чужого): диапазон «старый..новый» git не разберёт,
# а gitleaks на такой ошибке отвечает 0 и «[]». Заслон обязан проверить новые коммиты как новую ветку.
unk=1111111111111111111111111111111111111111
got=$( cd "$t/repo" && printf 'refs/heads/main %s refs/heads/main %s\n' "$sha" "$unk" \
  | HOME="$t/home" FAKE_RC=0 FAKE_REPORT='[]' FAKE_LOG="$t/log" bash "$HOOK" origin x >/dev/null 2>&1; echo $? )
# п.7: «уже у получателя» — по git ls-remote адреса $2 (здесь «x» — не отвечает): проверяется вся история от нового
# конца, без неизвестного старого и без локальных следящих веток (--not --remotes).
if [ "$got" = 0 ] && grep -q -- "$sha" "$t/log" 2>/dev/null && ! grep -q -- "$unk" "$t/log" && ! grep -q -- '--remotes' "$t/log"; then ok=$((ok+1)); else bad=$((bad+1)); echo "ПРОВАЛ: неизвестный старый конец — ждали проверку от «$sha» без «$unk» и без --remotes и пропуск, получили код $got, диапазоны: $(tr '\n' ' ' < "$t/log" 2>/dev/null)"; fi
# Две ветки в одной отправке: первая чистая (0, «[]»), на второй прибор убит (137) — заслон обязан стоять.
git -C "$t/repo" branch -q b2
got=$( cd "$t/repo" && printf 'refs/heads/main %s refs/heads/main 0000000000000000000000000000000000000000\nrefs/heads/b2 %s refs/heads/b2 0000000000000000000000000000000000000000\n' "$sha" "$sha" \
  | HOME="$t/home" FAKE_CNT="$t/cnt" FAKE_RC=0 FAKE_REPORT='[]' FAKE_RC2=137 FAKE_REPORT2='' bash "$HOOK" origin x >/dev/null 2>&1; echo $? )
if [ "$got" = 1 ]; then ok=$((ok+1)); else bad=$((bad+1)); echo "ПРОВАЛ: две ветки, сбой прибора — ждали 1, получили $got"; fi
# Круг 2, п.4: строка протокола pre-push — ровно 4 поля, OID полной длины; удаление — только полный нулевой OID.
proto() { # proto <ожидаемый код> <описание> <вход хука (строки через \n)> [переменные окружения…]
  local want="$1" what="$2" input="$3" got; shift 3
  ( cd "$t/repo" && printf "$input" | env HOME="$t/home" FAKE_RC=0 FAKE_REPORT='[]' "$@" bash "$HOOK" origin x >"$t/out" 2>&1 ); got=$?
  if [ "$got" = "$want" ]; then ok=$((ok+1)); else bad=$((bad+1)); echo "ПРОВАЛ: $what — ждали $want, получили $got: $(grep '🔴' "$t/out" | head -1)"; fi
}
proto 1 'строка протокола из 3 полей — стоп' "refs/heads/main $sha refs/heads/main\n"
proto 1 'строка протокола из 5 полей — стоп' "refs/heads/main $sha refs/heads/main $Z лишнее\n"
proto 1 'строка протокола из 1 поля — стоп' "refs/heads/main\n"
proto 1 'короткий «0» вместо своего OID (не удаление) — стоп' "refs/heads/main 0 refs/heads/main $Z\n"
proto 1 'короткий старый конец — стоп' "refs/heads/main $sha refs/heads/main 1234\n"
proto 1 'OID в верхнем регистре — стоп' "refs/heads/main ${sha^^} refs/heads/main $Z\n"
proto 0 'удаление ветки (полный нулевой OID) — идёт' "(delete) $Z refs/heads/old $sha\n"
proto 0 'пустая строка и обычная — идёт' "\nrefs/heads/main $sha refs/heads/main $Z\n"
# Своя ссылка с пробелами (git передаёт её как задано: HEAD@{5 minutes ago}) — строка разбирается справа.
proto 0 'своя ссылка с пробелами (HEAD@{5 minutes ago}) — идёт' "HEAD@{5 minutes ago} $sha refs/heads/main $Z\n"

# ═══ п.2: значение ключа не печатается и не остаётся на диске ═════════════════════════════════════════
BODY="TEST0FAKE0KEY0xxxxxxxxxxxxxxxxx"   # выдуманное тело ключа тестового вида
KEY="sk-""ant-$BODY"                     # целиком ключ в тексте теста не стоит — свой заслон на нём не спотыкается
# Отчёт несёт ключ и управляющий знак в имени файла: в ответ хука не идёт ни то, ни другое, строка при этом видна.
out_check() { # out_check <описание> <отчёт> [ссылка]: стоп, строка находки видна, ни тела ключа, ни ESC в ответе
  local what="$1" rep="$2" ref="${3:-refs/heads/main}" got
  ( cd "$t/repo" && printf '%s %s %s %s\n' "$ref" "$sha" "$ref" "$Z" \
    | HOME="$t/home" FAKE_RC=1 FAKE_REPORT="$rep" bash "$HOOK" origin x >"$t/out" 2>&1 ); got=$?
  if [ "$got" = 1 ] && grep -q 't-anthropic' "$t/out" && ! grep -qF -- "$BODY" "$t/out" && ! grep -q $'\x1b' "$t/out"; then ok=$((ok+1)); else bad=$((bad+1)); echo "ПРОВАЛ: $what (код $got)"; fi
}
out_check 'ключ или управляющий знак из имени файла дошли до ответа хука' \
  '[{"RuleID":"t-anthropic","File":"keys/'"$KEY"'\u001b[2K.txt","StartLine":1,"Commit":"c0ffee00","Secret":"REDACTED","Match":"sk-REDACTED-'"$BODY"'"}]'
# Полный REDACTED: маскировать не по чему — путь к файлу не печатается вовсе.
out_check 'полный REDACTED, ключ в имени файла дошёл до ответа хука' \
  '[{"RuleID":"t-anthropic","File":"keys/'"$KEY"'.txt","StartLine":1,"Commit":"c0ffee00","Secret":"REDACTED","Match":"REDACTED"}]'
# Имя ссылки тоже не печатается: оно само может нести ключ.
out_check 'ключ из имени ветки дошёл до ответа хука' \
  '[{"RuleID":"t-anthropic","File":"a.txt","StartLine":1,"Commit":"c0ffee00","Secret":"REDACTED","Match":"REDACTED"}]' "refs/heads/k-$KEY"
# Отчёт — в «-», gitleaks запущен из каталога 0700: путь /dev/stdout gitleaks 8.30.1 открывает, удаляет и создаёт
# как обычный файл, а «-» у gitleaks, не знающего его, — файл в текущем каталоге.
: > "$t/log"
got=$( cd "$t/repo" && printf 'refs/heads/main %s refs/heads/main %s\n' "$sha" "$Z" \
  | HOME="$t/home" FAKE_RC=0 FAKE_REPORT='[]' FAKE_LOG="$t/log" bash "$HOOK" origin x >/dev/null 2>&1; echo $? )
if [ "$got" = 0 ] && grep -q '^report-path=-$' "$t/log" && ! grep '^report-path=' "$t/log" | grep -qv '^report-path=-$' \
   && grep -q '^cwd=700$' "$t/log" && ! grep '^cwd=' "$t/log" | grep -qv '^cwd=700$'; then ok=$((ok+1))
else bad=$((bad+1)); echo "ПРОВАЛ: отчёт gitleaks не в «-» или не из каталога 0700 (код $got, журнал: $(tr '\n' ' ' < "$t/log"))"; fi

k="$t/k"
gk() { git -C "$k" -c user.name=t -c user.email=t@t -c commit.gpgsign=false -c tag.gpgsign=false -c advice.nestedTag=false "$@"; }
git init -q -b main "$k"
for r in origin public empty; do git init -q --bare "$t/$r.git"; done
gk remote add origin "$t/origin.git"; gk remote add public "$t/public.git"
echo base > "$k/a.txt"; gk add a.txt; gk commit -q -m base; B="$(gk rev-parse HEAD)"
gk checkout -q -b ign "$B"; printf 'k4 = "%s"\n' "$KEY" > "$k/s4.txt"; gk add s4.txt; gk commit -q -m ign; IG="$(gk rev-parse HEAD)"
gk checkout -q main; printf 'k = "%s"\n' "$KEY" > "$k/s.txt"; gk add s.txt; gk commit -q -m key; K="$(gk rev-parse HEAD)"
gk push -q origin "$K:refs/heads/main"   # ключ уже лежит у получателя origin — хранилище было закрытым
# Отдельный pushurl: следящая ветка mirror/main несёт K, а отправка идёт в пустое хранилище.
gk remote add mirror "$t/origin.git"; gk config remote.mirror.pushurl "$t/empty.git"; gk update-ref refs/remotes/mirror/main "$K"
# Замена объекта: R несёт ключ, refs/replace подменяет его чистым RC — получателю уйдёт R.
gk checkout -q -b rep "$B"; printf 'k5 = "%s"\n' "$KEY" > "$k/s5.txt"; gk add s5.txt; gk commit -q -m rep; R="$(gk rev-parse HEAD)"
gk checkout -q -b repc "$B"; echo clean > "$k/s5.txt"; gk add s5.txt; gk commit -q -m rep; RC="$(gk rev-parse HEAD)"
gk replace "$R" "$RC"
BL="$(printf 'k6 = "%s"\n' "$KEY" | gk hash-object -w --stdin)"   # метка на blob с ключом
TR="$(printf '100644 blob %s\tk6.txt\n' "$BL" | gk mktree)"         # метка на дерево с таким файлом
gk tag -a tt -m tree "$TR"; TT="$(gk rev-parse tt)"
# п.8: слияния. Ключ появился только в самом слиянии — новым файлом (E) и в разрешении конфликта (EVM).
gk checkout -q -b side "$B"; echo side > "$k/b.txt"; gk add b.txt; gk commit -q -m side
gk checkout -q -b m2 "$B"; echo m > "$k/c.txt"; gk add c.txt; gk commit -q -m m2; M2="$(gk rev-parse HEAD)"
gk merge -q --no-commit side >/dev/null 2>&1; printf 'k3 = "%s"\n' "$KEY" > "$k/evil.txt"; gk add evil.txt
gk commit -q -m merge; E="$(gk rev-parse HEAD)"
gk checkout -q -b d1 "$B"; echo one > "$k/a.txt"; gk commit -q -am d1
gk checkout -q -b d2 "$B"; echo two > "$k/a.txt"; gk commit -q -am d2; DP="$(gk rev-parse HEAD)"
gk merge -q d1 >/dev/null 2>&1; echo 'one and two' > "$k/a.txt"; gk add a.txt; gk commit -q -m resolved; DM="$(gk rev-parse HEAD)"
gk checkout -q -b ev "$DP"; gk merge -q d1 >/dev/null 2>&1; printf 'k9 = "%s"\n' "$KEY" > "$k/a.txt"; gk add a.txt
gk commit -q -m evil-resolved; EVM="$(gk rev-parse HEAD)"
# Путь файла, созданного в слиянии (пустой файл, строк нет), несёт ключ.
gk checkout -q -b mp "$M2"; gk merge -q --no-commit side >/dev/null 2>&1; : > "$k/k-$KEY.txt"; gk add "k-$KEY.txt"
gk commit -q -m merge-path; MP="$(gk rev-parse HEAD)"
# Слияние с тремя родителями (octopus), ключ внесён в самом слиянии.
for o in o1 o2 o3; do gk checkout -q -b "$o" "$B"; echo "$o" > "$k/$o.txt"; gk add "$o.txt"; gk commit -q -m "$o"; done
gk checkout -q o1; O1="$(gk rev-parse HEAD)"; gk merge -q --no-commit o2 o3 >/dev/null 2>&1
printf 'k7 = "%s"\n' "$KEY" > "$k/octo.txt"; gk add octo.txt; gk commit -q -m octopus; OC="$(gk rev-parse HEAD)"
# Двоичное в слиянии: --cc печатает только «Binary files … differ». bb — обе стороны правят файл с нулевым байтом,
# в разрешении — ключ; tx — то же для .txt (стоп при *.txt -diff, контроль без него — находка); nb — новый двоичный
# файл только в слиянии. bo — обычное слияние: двоичный файл правит одна сторона — идёт.
gk checkout -q -b bin0 "$B"; printf 'bin\0base\n' > "$k/b.bin"; echo t > "$k/t.txt"; gk add b.bin t.txt; gk commit -q -m bin0; BN0="$(gk rev-parse HEAD)"
gk checkout -q -b bin1 "$BN0"; printf 'bin\0one\n' > "$k/b.bin"; echo t1 > "$k/t.txt"; gk commit -q -am bin1
gk checkout -q -b bin2 "$BN0"; printf 'bin\0two\n' > "$k/b.bin"; echo t2 > "$k/t.txt"; gk commit -q -am bin2; BN2="$(gk rev-parse HEAD)"
gk checkout -q -b bb "$BN2"; gk merge -q bin1 >/dev/null 2>&1; printf 'bin\0k = "%s"\n' "$KEY" > "$k/b.bin"; echo t1 > "$k/t.txt"
gk add b.bin t.txt; gk commit -q -m bb; BB="$(gk rev-parse HEAD)"
gk checkout -q -b tx "$BN2"; gk merge -q bin1 >/dev/null 2>&1; printf 'bin\0one\n' > "$k/b.bin"; printf 't1\nk = "%s"\n' "$KEY" > "$k/t.txt"
gk add b.bin t.txt; gk commit -q -m tx; TX="$(gk rev-parse HEAD)"
gk checkout -q -b nb "$M2"; gk merge -q --no-commit side >/dev/null 2>&1; printf 'new\0k = "%s"\n' "$KEY" > "$k/nb.bin"; gk add nb.bin
gk commit -q -m nb; NB="$(gk rev-parse HEAD)"
gk checkout -q -b bo "$BN0"; echo other > "$k/o.txt"; gk add o.txt; gk commit -q -m bo; BO0="$(gk rev-parse HEAD)"
gk merge -q bin1 >/dev/null 2>&1; BO="$(gk rev-parse HEAD)"
[ "$(gk rev-list --parents -1 "$BO" | wc -w)" = 3 ] || { bad=$((bad+1)); echo "ПРОВАЛ: обычное слияние bo не собрано, проба слепа"; }
# п.9: тексты. Ключ в тексте коммита, в авторе, в тексте метки; цепочка меток: внешняя чистая, внутренняя — с ключом.
gk checkout -q -b msg "$B"; gk commit -q --allow-empty -m "fix: $KEY"; MS="$(gk rev-parse HEAD)"
gk checkout -q -b au "$B"; git -C "$k" -c user.name="$KEY" -c user.email=t@t -c commit.gpgsign=false commit -q --allow-empty -m author; AU="$(gk rev-parse HEAD)"
gk tag -a t1 -m "выпуск: $KEY" "$B"; TG="$(gk rev-parse t1)"
gk tag -a tin -m "внутренняя: $KEY" "$B"; gk tag -a tout -m "внешняя, чистая" tin; TO="$(gk rev-parse tout)"
[ "$(gk cat-file -t "$TO")" = tag ] && [ "$(gk cat-file tag "$TO" | sed -n '2s/^type //p')" = tag ] || { bad=$((bad+1)); echo "ПРОВАЛ: цепочка меток не собрана, проба слепа"; }
# Ключ в лишнем заголовке объекта коммита (собран в обход commit): выборка полей git log его не видит.
XH="$(printf 'tree %s\nparent %s\nauthor t <t@t> 1700000000 +0000\ncommitter t <t@t> 1700000000 +0000\nx-note %s\n\nhidden header\n' \
  "$(gk rev-parse "$B^{tree}")" "$B" "$KEY" | gk hash-object -t commit -w --stdin)"
gk log --format='%an <%ae>%n%cn <%ce>%n%B' -1 "$XH" | grep -qF -- "$BODY" && { bad=$((bad+1)); echo "ПРОВАЛ: ключ заголовка виден выборке полей, проба слепа"; }
# п.10: пометка gitleaks:allow в файле и в тексте коммита.
gk checkout -q -b allow "$B"; printf 'k2 = "%s" # gitleaks:allow\n' "$KEY" > "$k/s2.txt"; gk add s2.txt
gk commit -q -m allow; AL="$(gk rev-parse HEAD)"
gk checkout -q -b mallow "$B"; gk commit -q --allow-empty -m "fix: $KEY # gitleaks:allow"; MA="$(gk rev-parse HEAD)"
# Связанная копия (git worktree): каталог git — .git/worktrees/<имя>, источник gitleaks — он.
gk worktree add -q -b wtk "$t/wt" "$B"; printf 'kw = "%s"\n' "$KEY" > "$t/wt/w.txt"
git -C "$t/wt" add w.txt; git -C "$t/wt" -c user.name=t -c user.email=t@t -c commit.gpgsign=false commit -q -m wt; WT="$(git -C "$t/wt" rev-parse HEAD)"
# п.11: ключ в корневом коммите (log.showRoot=false прячет его изменения).
r2="$t/r2"; git init -q -b main "$r2"
printf 'k = "%s"\n' "$KEY" > "$r2/k.txt"; git -C "$r2" add k.txt; git -C "$r2" -c user.name=t -c user.email=t@t commit -q -m root
R2="$(git -C "$r2" rev-parse HEAD)"
# Файл с ключом лежал под исключением свода (fixtures/) и уже у получателя; переименован наружу — с поиском
# переименований git показывает только смену имени, без строк.
gk checkout -q -b fx "$B"; mkdir -p "$k/fixtures"; printf 'k = "%s"\n' "$KEY" > "$k/fixtures/k.txt"; gk add fixtures/k.txt
gk commit -q -m fixture; FX="$(gk rev-parse HEAD)"; gk mv fixtures/k.txt k-out.txt; gk commit -q -m rename; RN="$(gk rev-parse HEAD)"
# Без ложного стопа: удаление файла, удаление строки, смена прав, пустой коммит, переименование чистого файла,
# обычное слияние main в ветку.
gk checkout -q -b del "$B"; gk rm -q a.txt; gk commit -q -m del; DEL="$(gk rev-parse HEAD)"
gk checkout -q -b ld "$B"; printf '1\n2\n' > "$k/l.txt"; gk add l.txt; gk commit -q -m l2; LD0="$(gk rev-parse HEAD)"
printf '1\n' > "$k/l.txt"; gk commit -q -am l1; LD="$(gk rev-parse HEAD)"
gk checkout -q -b mo "$B"; chmod +x "$k/a.txt"; gk commit -q -am mode; MO1="$(gk rev-parse HEAD)"
gk commit -q --allow-empty -m empty; MO="$(gk rev-parse HEAD)"
gk checkout -q -b mv "$B"; gk mv a.txt a-renamed.txt; gk commit -q -m rename-clean; MV="$(gk rev-parse HEAD)"
gk checkout -q -b mainx "$B"; echo m1 > "$k/m1.txt"; gk add m1.txt; gk commit -q -m m1
gk checkout -q -b feat "$B"; echo f1 > "$k/f1.txt"; gk add f1.txt; gk commit -q -m f1; FE0="$(gk rev-parse HEAD)"
gk merge -q --no-edit mainx >/dev/null 2>&1; FE="$(gk rev-parse HEAD)"
[ "$(gk rev-list --parents -1 "$FE" | wc -w)" = 3 ] || { bad=$((bad+1)); echo "ПРОВАЛ: слияние main в ветку не собрано, проба слепа"; }
# Круг 2, п.1: имя пути несёт ключ — новый пустой файл, переименование.
gk checkout -q -b en "$B"; : > "$k/e-$KEY.txt"; gk add "e-$KEY.txt"; gk commit -q -m empty-name; EN="$(gk rev-parse HEAD)"
gk checkout -q -b rn "$B"; gk mv a.txt "r-$KEY.txt"; gk commit -q -m rename-name; RNK="$(gk rev-parse HEAD)"
# Журнал без debug: чистый файл со словами error= и base64 от «error: …» (на debug декодер gitleaks писал их в журнал —
# ложный стоп); ключ в base64 рядом со словом error (на debug его тело ложилось в журнал на диске).
gk checkout -q -b cb "$B"
{ echo 'callback = "https://example.com/cb?error=access_denied&next=%2Fhome%2Fuser"'
  printf 'note = "%s"\n' "$(printf 'error: request failed, retry later please' | base64 -w0)"; } > "$k/cb.txt"
gk add cb.txt; gk commit -q -m clean-error-words; CB="$(gk rev-parse HEAD)"
KB64="$(printf 'error: %s' "$KEY" | base64 -w0)"; export FAKE_KEY_B64="$KB64"
gk checkout -q -b kb "$B"; printf 'blob = "%s"\n' "$KB64" > "$k/kb.txt"; gk add kb.txt; gk commit -q -m key-b64; KBC="$(gk rev-parse HEAD)"
# Круг 2, п.3: коммиты с SSH-подписью — чистый и с ключом.
ssh-keygen -q -t ed25519 -N '' -C t@t -f "$t/sk" >/dev/null 2>&1 || { bad=$((bad+1)); echo "ПРОВАЛ: ssh-keygen не создал ключ подписи, проба слепа"; }
gk checkout -q -b sg "$B"; echo signed > "$k/sg.txt"; gk add sg.txt
gk -c gpg.format=ssh -c user.signingkey="$t/sk.pub" commit -q -S -m signed-clean; SG="$(gk rev-parse HEAD)"
printf 'ks = "%s"\n' "$KEY" > "$k/sgk.txt"; gk add sgk.txt
gk -c gpg.format=ssh -c user.signingkey="$t/sk.pub" commit -q -S -m signed-key; SGK="$(gk rev-parse HEAD)"
gk cat-file commit "$SGK" | grep -q '^gpgsig ' || { bad=$((bad+1)); echo "ПРОВАЛ: коммит не подписан, проба слепа"; }
# Круг 2, п.6: закоммиченный «*.mjs -diff»; обе стороны правят v.mjs, git сводит сам — чистое слияние (ATM); то же
# слияние с ключом, дописанным в самом слиянии (ATK).
gk checkout -q -b at0 "$B"; echo '*.mjs -diff' > "$k/.gitattributes"; printf 'a\nb\nc\nd\ne\nf\ng\n' > "$k/v.mjs"
gk add .gitattributes v.mjs; gk commit -q -m at0; AT0="$(gk rev-parse HEAD)"
gk checkout -q -b at1 "$AT0"; sed -i 's/^a$/A/' "$k/v.mjs"; gk commit -q -am at1
gk checkout -q -b at2 "$AT0"; sed -i 's/^g$/G/' "$k/v.mjs"; gk commit -q -am at2; AT2="$(gk rev-parse HEAD)"
gk merge -q --no-edit at1 >/dev/null 2>&1; ATM="$(gk rev-parse HEAD)"
gk checkout -q -b atk "$AT2"; gk merge -q --no-commit at1 >/dev/null 2>&1; printf 'k10 = "%s"\n' "$KEY" >> "$k/v.mjs"
gk add v.mjs; gk commit -q -m atk; ATK="$(gk rev-parse HEAD)"
[ "$(gk rev-list --parents -1 "$ATM" | wc -w)" = 3 ] || { bad=$((bad+1)); echo "ПРОВАЛ: чистое слияние с -diff не собрано, проба слепа"; }
gk checkout -q "$B" 2>/dev/null
git clone -q --bare "$k" "$t/bare.git"   # bare-копия с коммитом-ключом в ветке ign
# Хранилище без одного blob: коммиты читаются (rev-list хука проходит), а git log -p внутри gitleaks падает.
r3="$t/r3"; git init -q -b main "$r3"
echo base > "$r3/a.txt"; git -C "$r3" add a.txt; git -C "$r3" -c user.name=t -c user.email=t@t commit -q -m base; R3B="$(git -C "$r3" rev-parse HEAD)"
printf 'k = "%s"\n' "$KEY" > "$r3/s.txt"; git -C "$r3" add s.txt; git -C "$r3" -c user.name=t -c user.email=t@t commit -q -m key
R3="$(git -C "$r3" rev-parse HEAD)"; R3BL="$(git -C "$r3" rev-parse HEAD:s.txt)"
rm -f "$r3/.git/objects/${R3BL:0:2}/${R3BL:2}"

# Обрыв хука сразу после отчёта: отчёт с телом ключа не остаётся на диске (прежде лежал файлом в TMPDIR).
( cd "$k" && printf 'refs/heads/ign %s refs/heads/ign %s\n' "$IG" "$B" | HOME="$t/homek" WRAP_GL="$t/home/.local/bin/gitleaks" \
    TMPDIR="$t/tmp" FAKE_KEY="$KEY" FAKE_KILL="$HOOK" FAKE_LOG="$t/klog" bash "$HOOK" origin x >"$t/out" 2>&1 ) 2>/dev/null
if ! grep -q 'отчёт с телом ключа выдан' "$t/klog" 2>/dev/null; then bad=$((bad+1)); echo "ПРОВАЛ: обрыв — подложный gitleaks не выдал отчёт с ключом, проба слепа"
elif grep -rqF -- "$BODY" "$t/tmp" "$t/out"; then bad=$((bad+1)); echo "ПРОВАЛ: хук оборван после отчёта — значение ключа осталось на диске или в ответе"
else ok=$((ok+1)); fi
# gitleaks, не знающий «-», пишет файл с таким именем в свой текущий каталог: это временный каталог хука, не
# проект, и он удаляется; пустой stdout — стоп.
( cd "$k" && printf 'refs/heads/ign %s refs/heads/ign %s\n' "$IG" "$B" | HOME="$t/home" TMPDIR="$t/tmp" FAKE_KEY="$KEY" \
    FAKE_REPORT_AS_FILE=1 bash "$HOOK" origin x >"$t/out" 2>&1 ); got=$?
if [ "$got" = 1 ] && [ -z "$(find "$t" -name '-' 2>/dev/null)" ] && ! grep -rqF -- "$BODY" "$t/tmp" "$t/out"; then ok=$((ok+1)); else bad=$((bad+1)); echo "ПРОВАЛ: gitleaks без «-» — ждали стоп и ни одного файла «-» с ключом, получили код $got: $(find "$t" -name '-' 2>/dev/null)"; fi

# п.8, только подложным (нужен медленный второй проход): основной проход упал раньше — фоновый gitleaks
# (второй проход) не живёт после выхода хука.
rm -f "$t/ppid"
( cd "$k" && printf 'refs/heads/m2 %s refs/heads/m2 %s\n' "$M2" "$B" | HOME="$t/home" FAKE_RC=137 FAKE_REPORT='' \
    FAKE_PIPE_SLEEP=60 FAKE_PIPE_PID="$t/ppid" FAKE_WAIT_FOR="$t/ppid" bash "$HOOK" origin x >"$t/out" 2>&1 ); got=$?
pp="$(cat "$t/ppid" 2>/dev/null)"; alive=""
if [ -n "$pp" ]; then for _ in $(seq 20); do kill -0 "$pp" 2>/dev/null || break; sleep 0.1; done; kill -0 "$pp" 2>/dev/null && alive=1; fi
if [ "$got" = 1 ] && [ -n "$pp" ] && [ -z "$alive" ]; then ok=$((ok+1))
else bad=$((bad+1)); echo "ПРОВАЛ: фоновый gitleaks после выхода хука — код $got, номер «$pp», $([ -n "$alive" ] && echo 'ЖИВ' || echo 'не запускался или погашен')"; fi
[ -n "$alive" ] && kill "$pp" 2>/dev/null

# Дальше случаи с ключом; с HOOK_TEST_GITLEAKS их проверяет настоящий gitleaks (FAKE_KEY он не читает).
[ -n "$REAL" ] && ln -sf "$(readlink -f "$REAL")" "$t/home/.local/bin/gitleaks"
keyd() { # keyd <каталог> <ожидаемый код> <описание> <строка для хука> <аргументы хука…>; значение ключа в ответе — провал
  local dir="$1" want="$2" what="$3" input="$4" got; shift 4
  ( cd "$dir" && printf '%s\n' "$input" | HOME="$t/home" TMPDIR="$t/tmp" FAKE_KEY="$KEY" bash "$HOOK" "$@" >"$t/out" 2>&1 ); got=$?
  if grep -qF -- "$BODY" "$t/out"; then bad=$((bad+1)); echo "ПРОВАЛ: $what — значение ключа в ответе хука"
  elif [ -n "${KEY_EXPECT:-}" ] && ! grep -qF -- "$KEY_EXPECT" "$t/out"; then
    bad=$((bad+1)); echo "ПРОВАЛ: $what — в ответе нет «$KEY_EXPECT» (код $got): $(grep '🔴' "$t/out" | head -1)"
  elif [ "$got" = "$want" ]; then ok=$((ok+1)); else bad=$((bad+1)); echo "ПРОВАЛ: $what — ждали $want, получили $got"; fi
}
key() { keyd "$k" "$@"; }
# п.3: refs/replace
KEY_EXPECT='НАЙДЕНЫ СЕКРЕТЫ' key 1 'refs/replace прячет коммит с ключом — «НАЙДЕНЫ СЕКРЕТЫ»' "refs/heads/rep $R refs/heads/rep $B" origin x
# п.4: метка на blob или tree
KEY_EXPECT='не на коммит' key 1 'метка на blob с ключом — стоп «не на коммит»' "refs/tags/b6 $BL refs/tags/b6 $Z" origin x
KEY_EXPECT='не на коммит' key 1 'аннотированная метка на дерево — стоп «не на коммит»' "refs/tags/tt $TT refs/tags/tt $Z" origin x
# п.5: bare
KEY_EXPECT='bare' keyd "$t/bare.git" 1 'отправка из bare-хранилища — стоп «bare»' "refs/heads/ign $IG refs/heads/ign $Z" public "$t/public.git"
# п.7: «уже у получателя» — по ls-remote адреса отправки, а не по локальным следящим веткам.
KEY_EXPECT='НАЙДЕНЫ СЕКРЕТЫ' key 1 'ключ уже в origin, отправка в другое удалённое — стоп' "refs/heads/main $K refs/heads/main $Z" public "$t/public.git"
KEY_EXPECT='НАЙДЕНЫ СЕКРЕТЫ' key 1 'отправка по адресу без имени удалённого (не отвечает) — стоп' "refs/heads/main $K refs/heads/main $Z" "$t/x.git" "$t/x.git"
KEY_EXPECT='НАЙДЕНЫ СЕКРЕТЫ' key 1 'отдельный pushurl: ключ в следящей ветке, у получателя нет — стоп' "refs/heads/main $K refs/heads/main $Z" mirror "$t/empty.git"
key 0 'ключ уже у получателя origin, отправка туда же новой веткой — идёт' "refs/heads/n2 $K refs/heads/n2 $Z" origin "$t/origin.git"
key 0 'неизвестный старый конец, ключ уже у получателя — идёт' "refs/heads/main $K refs/heads/main 1111111111111111111111111111111111111111" origin "$t/origin.git"
# п.8: слияния.
KEY_EXPECT='НАЙДЕНЫ СЕКРЕТЫ' key 1 'ключ внесён в самом слиянии (новый файл) — «НАЙДЕНЫ СЕКРЕТЫ»' "refs/heads/m2 $E refs/heads/m2 $M2" origin x
KEY_EXPECT='НАЙДЕНЫ СЕКРЕТЫ' key 1 'ключ в разрешении конфликта, два родителя — «НАЙДЕНЫ СЕКРЕТЫ»' "refs/heads/ev $EVM refs/heads/ev $DP" origin x
KEY_EXPECT='НАЙДЕНЫ СЕКРЕТЫ' key 1 'ключ в имени файла, созданного в слиянии — «НАЙДЕНЫ СЕКРЕТЫ»' "refs/heads/mp $MP refs/heads/mp $M2" origin x
key 0 'слияние с разрешённым конфликтом без ключа — идёт' "refs/heads/d2 $DM refs/heads/d2 $DP" origin x
key 0 'обычное слияние, двоичный файл правит одна сторона — идёт' "refs/heads/bo $BO refs/heads/bo $BO0" origin x
# Драйвер слияния проекта не запускается, рабочая копия не меняется (remerge пересобирал слияние и звал драйвер).
gk config merge.marker.driver "touch $k/DRIVER_RAN; cp %B %A"; echo 'a.txt merge=marker' > "$k/.gitattributes"
st0="$(gk status --porcelain)"
( cd "$k" && printf 'refs/heads/d2 %s refs/heads/d2 %s\n' "$DM" "$DP" | HOME="$t/home" FAKE_KEY="$KEY" bash "$HOOK" origin x >"$t/out" 2>&1 ); got=$?
if [ "$got" = 0 ] && [ ! -e "$k/DRIVER_RAN" ] && [ "$(gk status --porcelain)" = "$st0" ]; then ok=$((ok+1)); else bad=$((bad+1)); echo "ПРОВАЛ: драйвер слияния — ждали пропуск без маркера и без изменений рабочей копии, получили код $got, маркер: $([ -e "$k/DRIVER_RAN" ] && echo есть || echo нет)"; fi
rm -f "$k/.gitattributes" "$k/DRIVER_RAN"; gk config --unset merge.marker.driver
gk config log.diffMerges combined   # вид слияний из настроек проекта заслону не указ
KEY_EXPECT='НАЙДЕНЫ СЕКРЕТЫ' key 1 'ключ в слиянии при log.diffMerges=combined — «НАЙДЕНЫ СЕКРЕТЫ»' "refs/heads/m2 $E refs/heads/m2 $M2" origin x
gk config --unset log.diffMerges
[ "$(gk rev-list --parents -1 "$OC" | wc -w)" = 4 ] || { bad=$((bad+1)); echo "ПРОВАЛ: не собрано слияние с 3 родителями, проба слепа"; }
KEY_EXPECT='3+ родителями' key 1 'слияние с 3+ родителями (octopus) — стоп' "refs/heads/o1 $OC refs/heads/o1 $O1" origin x
KEY_EXPECT='двоичный файл' key 1 'ключ в слиянии в файл с нулевым байтом — стоп «двоичный файл»' "refs/heads/bb $BB refs/heads/bb $BN2" origin x
KEY_EXPECT='двоичный файл' key 1 'новый двоичный файл только в слиянии — стоп «двоичный файл»' "refs/heads/nb $NB refs/heads/nb $M2" origin x
KEY_EXPECT='НАЙДЕНЫ СЕКРЕТЫ' key 1 'контроль: ключ в слиянии в .txt без -diff — «НАЙДЕНЫ СЕКРЕТЫ»' "refs/heads/tx $TX refs/heads/tx $BN2" origin x
mkdir -p "$k/.git/info"; echo '*.txt -diff' > "$k/.git/info/attributes"
KEY_EXPECT='двоичный файл' key 1 'ключ в слиянии в .txt при *.txt -diff — стоп «двоичный файл»' "refs/heads/tx $TX refs/heads/tx $BN2" origin x
rm -f "$k/.git/info/attributes"
# п.9: тексты коммитов и меток, имена ссылок, авторы.
KEY_EXPECT='НАЙДЕНЫ СЕКРЕТЫ' key 1 'ключ в тексте коммита — «НАЙДЕНЫ СЕКРЕТЫ»' "refs/heads/msg $MS refs/heads/msg $B" origin x
KEY_EXPECT='НАЙДЕНЫ СЕКРЕТЫ' key 1 'ключ в имени автора — «НАЙДЕНЫ СЕКРЕТЫ»' "refs/heads/au $AU refs/heads/au $B" origin x
KEY_EXPECT='НАЙДЕНЫ СЕКРЕТЫ' key 1 'ключ в тексте аннотированной метки — «НАЙДЕНЫ СЕКРЕТЫ»' "refs/tags/t1 $TG refs/tags/t1 $Z" origin "$t/origin.git"
KEY_EXPECT='НАЙДЕНЫ СЕКРЕТЫ' key 1 'ключ в тексте второй метки цепочки — «НАЙДЕНЫ СЕКРЕТЫ»' "refs/tags/tout $TO refs/tags/tout $Z" origin "$t/origin.git"
KEY_EXPECT='НАЙДЕНЫ СЕКРЕТЫ' key 1 'ключ в имени ветки — «НАЙДЕНЫ СЕКРЕТЫ», имя не печатается' "refs/heads/k-$KEY $B refs/heads/k-$KEY $Z" origin "$t/origin.git"
KEY_EXPECT='НАЙДЕНЫ СЕКРЕТЫ' key 1 'ключ в лишнем заголовке объекта коммита — «НАЙДЕНЫ СЕКРЕТЫ»' "refs/heads/xh $XH refs/heads/xh $B" origin x
# п.10: исключения проекта не глушат находки.
KEY_EXPECT='НАЙДЕНЫ СЕКРЕТЫ' key 1 'ключ с пометкой gitleaks:allow в файле — «НАЙДЕНЫ СЕКРЕТЫ»' "refs/heads/allow $AL refs/heads/allow $B" origin x
KEY_EXPECT='НАЙДЕНЫ СЕКРЕТЫ' key 1 'ключ с пометкой gitleaks:allow в тексте коммита — «НАЙДЕНЫ СЕКРЕТЫ»' "refs/heads/mallow $MA refs/heads/mallow $B" origin x
printf 's4.txt:t-anthropic:1\n' > "$k/.gitleaksignore"   # запись без коммита глушит находку и в новых коммитах
KEY_EXPECT='НАЙДЕНЫ СЕКРЕТЫ' key 1 '.gitleaksignore в корне проекта — «НАЙДЕНЫ СЕКРЕТЫ»' "refs/heads/ign $IG refs/heads/ign $B" origin x
rm -f "$k/.gitleaksignore"
KEY_EXPECT='НАЙДЕНЫ СЕКРЕТЫ' keyd "$t/wt" 1 'ключ в связанной копии (worktree), источник — её каталог git — «НАЙДЕНЫ СЕКРЕТЫ»' "refs/heads/wtk $WT refs/heads/wtk $B" origin x
keyd "$t/wt" 0 'связанная копия, чистая отправка — идёт' "refs/heads/wtk $B refs/heads/wtk $B" origin x
# п.11: настройки и атрибуты проекта не прячут изменения.
echo '*.txt -diff' > "$k/.gitattributes"
KEY_EXPECT='НАЙДЕНЫ СЕКРЕТЫ' key 1 '.gitattributes с *.txt -diff в проекте — «НАЙДЕНЫ СЕКРЕТЫ»' "refs/heads/ign $IG refs/heads/ign $B" origin x
rm -f "$k/.gitattributes"
mkdir -p "$k/.git/info"; echo '*.txt -diff' > "$k/.git/info/attributes"
KEY_EXPECT='НАЙДЕНЫ СЕКРЕТЫ' key 1 'info/attributes с *.txt -diff — «НАЙДЕНЫ СЕКРЕТЫ»' "refs/heads/ign $IG refs/heads/ign $B" origin x
rm -f "$k/.git/info/attributes"
echo '*.txt -diff' > "$t/attrs"; gk config core.attributesFile "$t/attrs"
KEY_EXPECT='НАЙДЕНЫ СЕКРЕТЫ' key 1 'core.attributesFile с *.txt -diff — «НАЙДЕНЫ СЕКРЕТЫ»' "refs/heads/ign $IG refs/heads/ign $B" origin x
gk config --unset core.attributesFile
gk config color.ui always
KEY_EXPECT='НАЙДЕНЫ СЕКРЕТЫ' key 1 'color.ui=always — «НАЙДЕНЫ СЕКРЕТЫ»' "refs/heads/ign $IG refs/heads/ign $B" origin x
gk config --unset color.ui
git -C "$r2" config log.showRoot false
KEY_EXPECT='НАЙДЕНЫ СЕКРЕТЫ' keyd "$r2" 1 'log.showRoot=false, ключ в корневом коммите — «НАЙДЕНЫ СЕКРЕТЫ»' "refs/heads/main $R2 refs/heads/main $Z" origin x
KEY_EXPECT='НАЙДЕНЫ СЕКРЕТЫ' key 1 'файл с ключом переименован из-под исключения свода — «НАЙДЕНЫ СЕКРЕТЫ»' "refs/heads/fx $RN refs/heads/fx $FX" origin x
# Без ложного стопа.
key 0 'коммит только удаляет файл — идёт' "refs/heads/del $DEL refs/heads/del $B" origin x
key 0 'коммит только удаляет строку — идёт' "refs/heads/ld $LD refs/heads/ld $LD0" origin x
key 0 'коммит только меняет права — идёт' "refs/heads/mo $MO1 refs/heads/mo $B" origin x
key 0 'пустой коммит — идёт' "refs/heads/mo $MO refs/heads/mo $MO1" origin x
key 0 'переименование чистого файла — идёт' "refs/heads/mv $MV refs/heads/mv $B" origin x
key 0 'обычное слияние main в ветку — идёт' "refs/heads/feat $FE refs/heads/feat $FE0" origin x
# Круг 2, п.1: имена путей.
KEY_EXPECT='НАЙДЕНЫ СЕКРЕТЫ' key 1 'новый пустой файл, имя — ключ — «НАЙДЕНЫ СЕКРЕТЫ»' "refs/heads/en $EN refs/heads/en $B" origin x
KEY_EXPECT='НАЙДЕНЫ СЕКРЕТЫ' key 1 'файл переименован в имя с ключом — «НАЙДЕНЫ СЕКРЕТЫ»' "refs/heads/rn $RNK refs/heads/rn $B" origin x
# Последняя строка протокола без завершающего LF тоже проверяется (read без «|| [ -n ]» её терял — ключ уходил).
( cd "$k" && printf 'refs/heads/ign %s refs/heads/ign %s' "$IG" "$B" | HOME="$t/home" FAKE_KEY="$KEY" bash "$HOOK" origin x >"$t/out" 2>&1 ); got=$?
if [ "$got" = 1 ] && grep -q 'НАЙДЕНЫ СЕКРЕТЫ' "$t/out" && ! grep -qF -- "$BODY" "$t/out"; then ok=$((ok+1))
else bad=$((bad+1)); echo "ПРОВАЛ: строка протокола без LF с ключом — ждали стоп «НАЙДЕНЫ СЕКРЕТЫ», получили код $got"; fi
# Круг 2, п.5: cat-file отвечает «missing» или чужим типом — текст коммита не проверен, стоп (диапазон чистый:
# без проверки заголовков отправка ушла бы).
KEY_EXPECT='не найден или не коммит' GITWRAP=batch-missing PATH="$t/gitwrap:$PATH" key 1 'cat-file --batch-check: missing — стоп' "refs/heads/mo $MO1 refs/heads/mo $B" origin x
KEY_EXPECT='не найден или не коммит' GITWRAP=batch-blob PATH="$t/gitwrap:$PATH" key 1 'cat-file --batch-check: тип blob вместо commit — стоп' "refs/heads/mo $MO1 refs/heads/mo $B" origin x
# Круг 2, п.3: при log.showSignature=true git log зовёт проверку подписи; SSH-подпись без allowedSignersFile пишет
# «error:» — прежде ложный стоп, а ключ подписанного коммита gitleaks терял.
gk config log.showSignature true; gk config gpg.format ssh
key 0 'подписанный коммит при log.showSignature=true — идёт' "refs/heads/sg $SG refs/heads/sg $B" origin x
KEY_EXPECT='НАЙДЕНЫ СЕКРЕТЫ' key 1 'подписанный коммит с ключом при log.showSignature=true — «НАЙДЕНЫ СЕКРЕТЫ»' "refs/heads/sg $SGK refs/heads/sg $SG" origin x
gk config --unset log.showSignature; gk config --unset gpg.format
# Пейджер: хук под терминалом (script), подложный «proverka gate» зовёт git log с выводом на терминал — пейджер git
# не запускается (core.pager оставил бы метку).
mkdir -p "$t/pg"; git -C "$t/pg" init -q -b main; touch "$t/pg/КАЧЕСТВО.yml"
git -C "$t/pg" -c user.name=t -c user.email=t@t commit -q --allow-empty -m pg; PG="$(git -C "$t/pg" rev-parse HEAD)"
git -C "$t/pg" config core.pager "touch $t/pager-ran; cat"
printf '#!/usr/bin/env bash\n[ "$1" = gate ] && git -C "$2" log -1 --format=%%s\nexit 0\n' > "$t/home/.local/bin/proverka"; chmod +x "$t/home/.local/bin/proverka"
printf 'cd %q && printf "refs/heads/main %%s refs/heads/main %%s\\n" %q %q | HOME=%q FAKE_KEY=%q bash %q origin x\n' \
  "$t/pg" "$PG" "$Z" "$t/home" "$KEY" "$HOOK" > "$t/pg.sh"
env -u GIT_PAGER -u PAGER script -qec "bash $t/pg.sh" /dev/null > "$t/out" 2>&1; got=$?
if [ ! -e "$t/pager-ran" ] && [ "$got" = 0 ] && grep -q '^pg' "$t/out"; then ok=$((ok+1))
else bad=$((bad+1)); echo "ПРОВАЛ: пейджер git в хуке — код $got, метка $([ -e "$t/pager-ran" ] && echo есть || echo нет), git log $(grep -q '^pg' "$t/out" && echo отработал || echo НЕ отработал)"; fi
rm -f "$t/home/.local/bin/proverka" "$t/pager-ran"
# Журнал без debug: слова error= и base64 «error: …» в чистом файле — не стоп; ключ в base64 рядом со словом error —
# находка, и тела ключа нет во временном каталоге даже при обрыве хука (SIGKILL после отчёта; прибор — тот, что
# проверяется в этом прогоне: подложный или настоящий).
key 0 'чистый файл: URL с error=access_denied и base64 «error: …» — идёт' "refs/heads/cb $CB refs/heads/cb $B" origin x
KEY_EXPECT='НАЙДЕНЫ СЕКРЕТЫ' key 1 'ключ в base64 рядом со словом error — «НАЙДЕНЫ СЕКРЕТЫ»' "refs/heads/kb $KBC refs/heads/kb $B" origin x
mkdir -p "$t/tmpk"; : > "$t/kblog"
( cd "$k" && printf 'refs/heads/kb %s refs/heads/kb %s\n' "$KBC" "$B" | HOME="$t/homek" WRAP_GL="$t/home/.local/bin/gitleaks" \
    TMPDIR="$t/tmpk" FAKE_KEY="$KEY" FAKE_KILL="$HOOK" FAKE_LOG="$t/kblog" bash "$HOOK" origin x >"$t/out" 2>&1 ) 2>/dev/null
for _ in $(seq 50); do pgrep -f "$t/tmpk" >/dev/null || break; sleep 0.1; done   # осиротевший фон дописывает своё
if ! grep -q '^погашены: [0-9]' "$t/kblog"; then bad=$((bad+1)); echo "ПРОВАЛ: обрыв с ключом в base64 — хук не погашен, проба слепа"
elif ! grep -rq 't-anthropic' "$t/tmpk"; then bad=$((bad+1)); echo "ПРОВАЛ: обрыв с ключом в base64 — находки нет в итоге разбора, проба слепа"
elif grep -rqF -- "$BODY" "$t/tmpk" "$t/out"; then bad=$((bad+1)); echo "ПРОВАЛ: обрыв с ключом в base64 — тело ключа осталось во временном каталоге или в ответе"
else ok=$((ok+1)); fi
# Круг 2, п.2: git log -p обрывается молча (код 1, ни вывода, ни stderr) — gitleaks 8.30.1 отвечает «0, []».
GITWRAP=logp-fail PATH="$t/gitwrap:$PATH" key 1 'git log -p упал молча (код 1, stderr пуст) — стоп' "refs/heads/ign $IG refs/heads/ign $B" origin x
# Настоящая отправка git push: хук получает от git его окружение (в связанной копии — GIT_DIR). Ключ — стоп и не
# уехал; чистое — уехало. Из основной копии и из связанной.
mkdir -p "$t/hooks"; printf '#!/usr/bin/env bash\nexec bash %q "$@"\n' "$HOOK" > "$t/hooks/pre-push"; chmod +x "$t/hooks/pre-push"
git init -q --bare "$t/real.git"
push_check() { # push_check <каталог> <ожидаемый код> <описание> <что отправить>
  local dir="$1" want="$2" what="$3" spec="$4" got
  ( cd "$dir" && HOME="$t/home" FAKE_KEY="$KEY" git -c core.hooksPath="$t/hooks" push -q "$t/real.git" "$spec" >"$t/out" 2>&1 ); got=$?
  if grep -qF -- "$BODY" "$t/out"; then bad=$((bad+1)); echo "ПРОВАЛ: $what — значение ключа в ответе"
  elif [ "$got" = "$want" ] && { [ "$want" = 0 ] || grep -q 'НАЙДЕНЫ СЕКРЕТЫ' "$t/out"; }; then ok=$((ok+1))
  else bad=$((bad+1)); echo "ПРОВАЛ: $what — ждали $want, получили $got: $(grep '🔴' "$t/out" | head -1)"; fi
}
push_check "$k" 0 'git push из основной копии, чистое — уехало' "$B:refs/heads/clean"
push_check "$k" 1 'git push из основной копии, ключ — стоп' "$IG:refs/heads/ign"
push_check "$t/wt" 1 'git push из связанной копии, ключ — стоп' "$WT:refs/heads/wtk"
push_check "$t/wt" 0 'git push из связанной копии, чистое — уехало' "$B:refs/heads/wtclean"
[ -z "$(git -C "$t/real.git" for-each-ref --format=x refs/heads/ign refs/heads/wtk)" ] || { bad=$((bad+1)); echo "ПРОВАЛ: коммит с ключом уехал при настоящей отправке"; }
# Круг 2, п.6: рабочая копия на ветке с закоммиченным «*.mjs -diff» (как при обычной работе) — атрибуты проекта не
# делают файл «двоичным» для заслона.
gk checkout -q --detach "$ATK"
key 0 'чистое слияние, обе стороны правят файл с -diff в .gitattributes проекта — идёт' "refs/heads/at2 $ATM refs/heads/at2 $AT2" origin x
KEY_EXPECT='НАЙДЕНЫ СЕКРЕТЫ' key 1 'ключ дописан в слиянии в файл с -diff из .gitattributes проекта — «НАЙДЕНЫ СЕКРЕТЫ»' "refs/heads/atk $ATK refs/heads/atk $AT2" origin x
gk checkout -q "$B" 2>/dev/null
# п.6 настоящим сбоем: blob с ключом не читается — gitleaks отвечает «0, []», а в журнале «[git] fatal:».
[ -e "$r3/.git/objects/${R3BL:0:2}/${R3BL:2}" ] && { bad=$((bad+1)); echo "ПРОВАЛ: blob не удалён, проба слепа"; }
KEY_EXPECT='сообщил об ошибке' keyd "$r3" 1 'внутренний git gitleaks упал на недостающем blob — стоп' "refs/heads/main $R3 refs/heads/main $R3B" origin x

echo "hook-push секреты: верно $ok, неверно $bad${REAL:+ (случаи с ключом — настоящим gitleaks $REAL)}"
[ "$bad" = 0 ]
