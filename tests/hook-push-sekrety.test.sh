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
rep=""; opts=""; src="."; ign="."; pipe=0; allow=1
while [ $# -gt 0 ]; do
  case "$1" in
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
  [ -n "${FAKE_STDERR:-}" ] && printf '%s\n' "$FAKE_STDERR" >&2
  n=0; [ -n "${FAKE_CNT:-}" ] && { n=$(( $(cat "$FAKE_CNT" 2>/dev/null || echo 0) + 1 )); echo "$n" > "$FAKE_CNT"; }
  rc="${FAKE_RC:-0}"; report="${FAKE_REPORT-}"
  if [ "$n" -ge 2 ] && [ -n "${FAKE_RC2:-}" ]; then rc="$FAKE_RC2"; report="${FAKE_REPORT2-}"; fi
fi
if [ -n "${FAKE_KEY:-}" ]; then
  if [ "$pipe" = 0 ]; then
    # Ошибки внутреннего git — в журнал с «ERR [git] », как у настоящего (файл — в текущем каталоге и сразу удаляется).
    # shellcheck disable=SC2086
    patch="$(git -C "$src" log -p -U0 --format='C %H' $opts 2>.fake-git-err)"
    sed 's/^/ERR [git] /' .fake-git-err >&2; rm -f .fake-git-err
    input="$(printf '%s\n' "$patch" | awk '/^C [0-9a-f]+$/{g=0; next} /^diff --git /{g=1; next} /^diff --(cc|combined) /{g=0; next} g && /^\+/ && !/^\+\+\+ /')"
  fi
  hits="$(printf '%s\n' "$input" | grep -F -- "$FAKE_KEY")"
  [ "$allow" = 1 ] && hits="$(printf '%s\n' "$hits" | grep -v 'gitleaks:allow')"
  for f in "$ign" "$ign/.gitleaksignore" "$src/.gitleaksignore"; do [ -f "$f" ] && [ -s "$f" ] && hits=""; done
  if [ -n "$hits" ]; then
    rc=1; report="[{\"RuleID\":\"t-anthropic\",\"File\":\"s.txt\",\"StartLine\":1,\"Commit\":\"c0ffee00\",\"Secret\":\"REDACTED\",\"Match\":\"sk-REDACTED-${FAKE_KEY#*-*-}\"}]"
    echo "отчёт с телом ключа выдан" >> "${FAKE_LOG:-/dev/null}"
  else
    rc=0; report='[]'
  fi
fi
if [ "$rep" = "-" ] && [ -z "${FAKE_REPORT_AS_FILE:-}" ]; then printf '%s' "$report"
elif [ -n "$rep" ]; then printf '%s' "$report" > "$rep"; fi
# Обрыв: хук убит сразу после отчёта — так его прерывает Ctrl-C или срок команды у сессии.
if [ -n "${FAKE_KILL:-}" ] && [ "$pipe" = 0 ]; then
  p=$PPID
  for _ in 1 2 3 4 5 6; do
    case "$(ps -o args= -p "$p" 2>/dev/null)" in *"$FAKE_KILL"*) kill -KILL "$p"; break;; esac
    p="$(ps -o ppid= -p "$p" 2>/dev/null | tr -d ' ')"; [ -n "$p" ] || break
  done
fi
exit "$rc"
G
chmod +x "$t/home/.local/bin/gitleaks"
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
FAKE_STDERR='ERR [git] fatal: bad object 0123abcd' check 1 0 '[]' 'журнал: [git] fatal:, отчёт «[]» — стоп'
FAKE_STDERR='ERR error="stderr is not empty"'      check 1 0 '[]' 'журнал: error= (вид 8.30.1), отчёт «[]» — стоп'
FAKE_STDERR='ERR error: failed to scan'            check 1 0 '[]' 'журнал: error:, отчёт «[]» — стоп'
FAKE_STDERR='WRN [git] warning: что-то не так'      check 1 0 '[]' 'журнал: строка [git], отчёт «[]» — стоп'
FAKE_STDERR='INF 1 commits scanned.'                check 0 0 '[]' 'журнал без ошибок, отчёт «[]» — идёт'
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
gk() { git -C "$k" -c user.name=t -c user.email=t@t -c commit.gpgsign=false -c tag.gpgsign=false "$@"; }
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
git clone -q --bare "$k" "$t/bare.git"   # bare-копия с коммитом-ключом в ветке ign
# Хранилище без одного blob: коммиты читаются (rev-list хука проходит), а git log -p внутри gitleaks падает.
r3="$t/r3"; git init -q -b main "$r3"
echo base > "$r3/a.txt"; git -C "$r3" add a.txt; git -C "$r3" -c user.name=t -c user.email=t@t commit -q -m base; R3B="$(git -C "$r3" rev-parse HEAD)"
printf 'k = "%s"\n' "$KEY" > "$r3/s.txt"; git -C "$r3" add s.txt; git -C "$r3" -c user.name=t -c user.email=t@t commit -q -m key
R3="$(git -C "$r3" rev-parse HEAD)"; R3BL="$(git -C "$r3" rev-parse HEAD:s.txt)"
rm -f "$r3/.git/objects/${R3BL:0:2}/${R3BL:2}"

# Обрыв хука сразу после отчёта: отчёт с телом ключа не остаётся на диске (прежде лежал файлом в TMPDIR).
( cd "$k" && printf 'refs/heads/ign %s refs/heads/ign %s\n' "$IG" "$B" | HOME="$t/home" TMPDIR="$t/tmp" FAKE_KEY="$KEY" \
    FAKE_KILL="$HOOK" FAKE_LOG="$t/klog" bash "$HOOK" origin x >"$t/out" 2>&1 ) 2>/dev/null
if ! grep -q 'отчёт с телом ключа выдан' "$t/klog" 2>/dev/null; then bad=$((bad+1)); echo "ПРОВАЛ: обрыв — подложный gitleaks не выдал отчёт с ключом, проба слепа"
elif grep -rqF -- "$BODY" "$t/tmp" "$t/out"; then bad=$((bad+1)); echo "ПРОВАЛ: хук оборван после отчёта — значение ключа осталось на диске или в ответе"
else ok=$((ok+1)); fi
# gitleaks, не знающий «-», пишет файл с таким именем в свой текущий каталог: это временный каталог хука, не
# проект, и он удаляется; пустой stdout — стоп.
( cd "$k" && printf 'refs/heads/ign %s refs/heads/ign %s\n' "$IG" "$B" | HOME="$t/home" TMPDIR="$t/tmp" FAKE_KEY="$KEY" \
    FAKE_REPORT_AS_FILE=1 bash "$HOOK" origin x >"$t/out" 2>&1 ); got=$?
if [ "$got" = 1 ] && [ -z "$(find "$t" -name '-' 2>/dev/null)" ] && ! grep -rqF -- "$BODY" "$t/tmp" "$t/out"; then ok=$((ok+1)); else bad=$((bad+1)); echo "ПРОВАЛ: gitleaks без «-» — ждали стоп и ни одного файла «-» с ключом, получили код $got: $(find "$t" -name '-' 2>/dev/null)"; fi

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
# п.6 настоящим сбоем: blob с ключом не читается — gitleaks отвечает «0, []», а в журнале «[git] fatal:».
[ -e "$r3/.git/objects/${R3BL:0:2}/${R3BL:2}" ] && { bad=$((bad+1)); echo "ПРОВАЛ: blob не удалён, проба слепа"; }
KEY_EXPECT='сообщил об ошибке' keyd "$r3" 1 'внутренний git gitleaks упал на недостающем blob — стоп' "refs/heads/main $R3 refs/heads/main $R3B" origin x

echo "hook-push секреты: верно $ok, неверно $bad${REAL:+ (случаи с ключом — настоящим gitleaks $REAL)}"
[ "$bad" = 0 ]
