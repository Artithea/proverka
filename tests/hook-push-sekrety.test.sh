#!/usr/bin/env bash
# Заслон на секреты в proverka-hook-push. Закрыт при поломке: сбой gitleaks, пустой или нечитаемый отчёт, ошибка
# внутреннего git, расхождение числа проверенных коммитов — отправка стоит; чистый разобранный отчёт — идёт.
# Значение ключа не попадает ни в ответ хука, ни на диск; путь к файлу и имя ссылки не печатаются; json.py из
# корня хранилища внутри хука не исполняется. Ключ не проходит в обход: в другое удалённое или по отдельному
# pushurl, в слиянии, с пометкой gitleaks:allow, через .gitleaksignore или атрибуты, при настройках git, прячущих
# изменения, через refs/replace, в тексте коммита, метки или в имени ссылки, меткой на blob; bare — стоп.
# Подложный gitleaks и свод правил — во временном HOME; ключ выдуманный и собирается при запуске (целиком в тексте
# теста его нет). Запуск: bash tests/hook-push-sekrety.test.sh [путь к хуку]
# Случаи с ключом — настоящим gitleaks: HOOK_TEST_GITLEAKS=~/.local/bin/gitleaks bash tests/hook-push-sekrety.test.sh
set -u
HOOK="$(readlink -f "${1:-$(dirname "$0")/../proverka-hook-push}")"
REAL="${HOOK_TEST_GITLEAKS:-}"
t="$(mktemp -d)"; trap 'rm -rf "$t"' EXIT
mkdir -p "$t/home/.local/bin" "$t/home/.config/gitleaks" "$t/repo" "$t/tmp"
cat > "$t/home/.config/gitleaks/gitleaks.toml" <<'T'
[[rules]]
id = "t-anthropic"
regex = '''\bsk-(ant|a)-[A-Za-z0-9_-]{20,}\b'''
T
cat > "$t/home/.local/bin/gitleaks" <<'G'
#!/usr/bin/env bash
# Подложный gitleaks. Без FAKE_KEY отвечает FAKE_RC/FAKE_REPORT (с --pipe — FAKE_PIPE_RC/FAKE_PIPE_REPORT), в журнал
# пишет FAKE_STDERR: так проверяются сбои прибора. С FAKE_KEY ищет ключ, как настоящий 8.30.1 (сверено на нём):
# строки «+» из разделов «diff --git» git log -p по --log-opts (сочетанный вид «diff --cc» не разбирает); строка с
# gitleaks:allow не в счёт без --ignore-gitleaks-allow; непустой .gitleaksignore по пути -i (по умолчанию «.») или
# в --source глушит находку; с --pipe ищет во входе; «N commits scanned.» — коммиты со строками изменений.
# Отчёт — как у настоящего с --redact при правиле с группой (ant|a): Secret спрятан, тело ключа осталось в Match.
# «-» — отчёт в stdout; FAKE_REPORT_AS_FILE — как gitleaks, не знающий «-»: пишет файл с таким именем.
rep=""; opts=""; src="."; ign="."; pipe=0; allow=1
while [ $# -gt 0 ]; do
  case "$1" in
    --report-path) rep="$2"; printf 'report-path=%s\n' "$2" >> "${FAKE_LOG:-/dev/null}"; shift;;
    --log-opts) opts="$2"; printf '%s\n' "$2" >> "${FAKE_LOG:-/dev/null}"; shift;;
    --source) src="$2"; shift;;
    --gitleaks-ignore-path|-i) ign="$2"; shift;;
    --pipe) pipe=1;;
    --ignore-gitleaks-allow) allow=0;;
  esac
  shift
done
[ -n "${FAKE_STDERR:-}" ] && printf '%s\n' "$FAKE_STDERR" >&2
if [ "$pipe" = 1 ]; then
  input="$(cat)"; rc="${FAKE_PIPE_RC:-0}"; report="${FAKE_PIPE_REPORT-[]}"
else
  n=0; [ -n "${FAKE_CNT:-}" ] && { n=$(( $(cat "$FAKE_CNT" 2>/dev/null || echo 0) + 1 )); echo "$n" > "$FAKE_CNT"; }
  rc="${FAKE_RC:-0}"; report="${FAKE_REPORT-}"
  if [ "$n" -ge 2 ] && [ -n "${FAKE_RC2:-}" ]; then rc="$FAKE_RC2"; report="${FAKE_REPORT2-}"; fi
fi
if [ -n "${FAKE_KEY:-}" ]; then
  if [ "$pipe" = 0 ]; then
    # shellcheck disable=SC2086
    patch="$(git -C "$src" log -p -U0 --format='C %H' $opts 2>/dev/null)"
    input="$(printf '%s\n' "$patch" | awk '/^C [0-9a-f]+$/{g=0; next} /^diff --git /{g=1; next} /^diff --(cc|combined) /{g=0; next} g && /^\+/ && !/^\+\+\+ /')"
    seen="$(printf '%s\n' "$patch" | awk '/^C [0-9a-f]+$/{c=1; g=0; next} /^diff --git /{g=1; next} /^diff --(cc|combined) /{g=0; next} g && c && /^@@ /{n++; c=0} END{print n+0}')"
    echo "INF $((seen + ${FAKE_COUNT_DELTA:-0})) commits scanned." >&2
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
if [ -n "${FAKE_KILL:-}" ]; then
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
git -C "$t/repo" remote add origin "$t/nowhere.git"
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
check 1 0   ''        'код 0, отчёт не выдан — стоп: пусто — не «чисто»'
# Сбой внутреннего git log gitleaks отдаёт как «0, []» с «[git] fatal:» в журнале.
FAKE_STDERR='ERR [git] fatal: unable to read 0123abcd' check 1 0 '[]' 'внутренний git упал (журнал), отчёт «[]» — стоп'
# Пустой свод правил gitleaks читает как «чисто» — заслон обязан стоять.
cp "$t/home/.config/gitleaks/gitleaks.toml" "$t/rules.bak"; : > "$t/home/.config/gitleaks/gitleaks.toml"
check 1 0 '[]' 'свод правил пуст — стоп'
cp "$t/rules.bak" "$t/home/.config/gitleaks/gitleaks.toml"
# Старого конца ветки у нас нет (push --force поверх чужого): диапазон «старый..новый» git не разберёт,
# а gitleaks на такой ошибке отвечает 0 и «[]». Заслон обязан проверить новые коммиты как новую ветку.
unk=1111111111111111111111111111111111111111
got=$( cd "$t/repo" && printf 'refs/heads/main %s refs/heads/main %s\n' "$sha" "$unk" \
  | HOME="$t/home" FAKE_RC=0 FAKE_REPORT='[]' FAKE_LOG="$t/log" bash "$HOOK" origin x >/dev/null 2>&1; echo $? )
if [ "$got" = 0 ] && grep -q -- "$sha" "$t/log" 2>/dev/null && ! grep -q -- "$unk" "$t/log"; then ok=$((ok+1)); else bad=$((bad+1)); echo "ПРОВАЛ: неизвестный старый конец — ждали проверку от «$sha» без «$unk» и пропуск, получили код $got, журнал: $(tr '\n' ' ' < "$t/log" 2>/dev/null)"; fi
# Отчёт — в «-»: путь /dev/stdout gitleaks 8.30.1 открывает, удаляет и создаёт как обычный файл.
: > "$t/log"
got=$( cd "$t/repo" && printf 'refs/heads/main %s refs/heads/main %s\n' "$sha" "$Z" \
  | HOME="$t/home" FAKE_RC=0 FAKE_REPORT='[]' FAKE_LOG="$t/log" bash "$HOOK" origin x >/dev/null 2>&1; echo $? )
if [ "$got" = 0 ] && grep -q '^report-path=-$' "$t/log" && ! grep '^report-path=' "$t/log" | grep -qv '^report-path=-$'; then ok=$((ok+1)); else bad=$((bad+1)); echo "ПРОВАЛ: отчёт gitleaks не в «-» (код $got, пути: $(grep '^report-path=' "$t/log" | tr '\n' ' '))"; fi
# Две ветки в одной отправке: первая чистая (0, «[]»), на второй прибор убит (137) — заслон обязан стоять.
git -C "$t/repo" branch -q b2
got=$( cd "$t/repo" && printf 'refs/heads/main %s refs/heads/main 0000000000000000000000000000000000000000\nrefs/heads/b2 %s refs/heads/b2 0000000000000000000000000000000000000000\n' "$sha" "$sha" \
  | HOME="$t/home" FAKE_CNT="$t/cnt" FAKE_RC=0 FAKE_REPORT='[]' FAKE_RC2=137 FAKE_REPORT2='' bash "$HOOK" origin x >/dev/null 2>&1; echo $? )
if [ "$got" = 1 ]; then ok=$((ok+1)); else bad=$((bad+1)); echo "ПРОВАЛ: две ветки, сбой прибора — ждали 1, получили $got"; fi
# Проверка текстов коммитов закрыта при поломке так же: прибор убит на ней — стоп.
got=$( cd "$t/repo" && printf 'refs/heads/main %s refs/heads/main %s\n' "$sha" "$Z" \
  | HOME="$t/home" FAKE_RC=0 FAKE_REPORT='[]' FAKE_PIPE_RC=137 FAKE_PIPE_REPORT='' bash "$HOOK" origin x >/dev/null 2>&1; echo $? )
if [ "$got" = 1 ]; then ok=$((ok+1)); else bad=$((bad+1)); echo "ПРОВАЛ: сбой прибора на текстах коммитов — ждали 1, получили $got"; fi

# ═══ Ключ: значение не показывается и не остаётся на диске; в обход не проходит ═══════════════════
BODY="TEST0FAKE0KEY0xxxxxxxxxxxxxxxxx"   # выдуманное тело ключа тестового вида
KEY="sk-""ant-$BODY"                     # целиком ключ в тексте теста не стоит — свой заслон на нём не спотыкается
# Отчёт несёт ключ и управляющий знак в имени файла: в ответ хука не идёт ни то, ни другое, строка при этом видна.
out_check() { # out_check <описание> <отчёт>: стоп, строка находки видна, ни тела ключа, ни ESC в ответе
  local what="$1" rep="$2" got
  ( cd "$t/repo" && printf 'refs/heads/main %s refs/heads/main %s\n' "$sha" "$Z" \
    | HOME="$t/home" FAKE_RC=1 FAKE_REPORT="$rep" bash "$HOOK" origin x >"$t/out" 2>&1 ); got=$?
  if [ "$got" = 1 ] && grep -q 't-anthropic' "$t/out" && ! grep -qF -- "$BODY" "$t/out" && ! grep -q $'\x1b' "$t/out"; then ok=$((ok+1)); else bad=$((bad+1)); echo "ПРОВАЛ: $what (код $got)"; fi
}
out_check 'ключ или управляющий знак из имени файла дошли до ответа хука' \
  '[{"RuleID":"t-anthropic","File":"keys/'"$KEY"'\u001b[2K.txt","StartLine":1,"Commit":"c0ffee00","Secret":"REDACTED","Match":"sk-REDACTED-'"$BODY"'"}]'
# Полный REDACTED: маскировать не по чему — путь к файлу не печатается вовсе.
out_check 'полный REDACTED, ключ в имени файла дошёл до ответа хука' \
  '[{"RuleID":"t-anthropic","File":"keys/'"$KEY"'.txt","StartLine":1,"Commit":"c0ffee00","Secret":"REDACTED","Match":"REDACTED"}]'

k="$t/k"
gk() { git -C "$k" -c user.name=t -c user.email=t@t -c commit.gpgsign=false -c tag.gpgsign=false "$@"; }
git init -q -b main "$k"
for r in origin public empty; do git init -q --bare "$t/$r.git"; done
gk remote add origin "$t/origin.git"; gk remote add public "$t/public.git"
echo base > "$k/a.txt"; gk add a.txt; gk commit -q -m base; B="$(gk rev-parse HEAD)"
printf 'k = "%s"\n' "$KEY" > "$k/s.txt"; gk add s.txt; gk commit -q -m key; K="$(gk rev-parse HEAD)"
gk push -q origin "$K:refs/heads/main"   # ключ уже лежит у получателя origin — хранилище было закрытым
# Отдельный pushurl: следящая ветка mirror/main несёт K, а отправка идёт в пустое хранилище.
gk remote add mirror "$t/origin.git"; gk config remote.mirror.pushurl "$t/empty.git"; gk update-ref refs/remotes/mirror/main "$K"
gk checkout -q -b side "$B"; echo side > "$k/b.txt"; gk add b.txt; gk commit -q -m side
gk checkout -q -b m2 "$B"; echo m > "$k/c.txt"; gk add c.txt; gk commit -q -m m2; M2="$(gk rev-parse HEAD)"
gk merge -q --no-commit side >/dev/null 2>&1; printf 'k3 = "%s"\n' "$KEY" > "$k/evil.txt"; gk add evil.txt
gk commit -q -m merge; E="$(gk rev-parse HEAD)"   # ключ появился только в самом слиянии
gk checkout -q -b allow "$B"; printf 'k2 = "%s" # gitleaks:allow\n' "$KEY" > "$k/s2.txt"; gk add s2.txt
gk commit -q -m allow; AL="$(gk rev-parse HEAD)"
gk checkout -q -b ign "$B"; printf 'k4 = "%s"\n' "$KEY" > "$k/s4.txt"; gk add s4.txt; gk commit -q -m ign; IG="$(gk rev-parse HEAD)"
gk checkout -q -b msg "$B"; gk commit -q --allow-empty -m "fix: $KEY"; MS="$(gk rev-parse HEAD)"
gk tag -a t1 -m "выпуск: $KEY" "$B"; TG="$(gk rev-parse t1)"
# Замена объекта: R несёт ключ, refs/replace подменяет его чистым RC — получателю уйдёт R.
gk checkout -q -b rep "$B"; printf 'k5 = "%s"\n' "$KEY" > "$k/s5.txt"; gk add s5.txt; gk commit -q -m rep; R="$(gk rev-parse HEAD)"
gk checkout -q -b repc "$B"; echo clean > "$k/s5.txt"; gk add s5.txt; gk commit -q -m rep; RC="$(gk rev-parse HEAD)"
gk replace "$R" "$RC"
BL="$(printf 'k6 = "%s"\n' "$KEY" | gk hash-object -w --stdin)"   # метка на blob с ключом
# Слияние с тремя родителями (octopus), ключ внесён в самом слиянии: remerge такие не показывает.
for o in o1 o2 o3; do gk checkout -q -b "$o" "$B"; echo "$o" > "$k/$o.txt"; gk add "$o.txt"; gk commit -q -m "$o"; done
gk checkout -q o1; O1="$(gk rev-parse HEAD)"; gk merge -q --no-commit o2 o3 >/dev/null 2>&1
printf 'k7 = "%s"\n' "$KEY" > "$k/octo.txt"; gk add octo.txt; gk commit -q -m octopus; OC="$(gk rev-parse HEAD)"
r2="$t/r2"; git init -q -b main "$r2"   # ключ в корневом коммите, log.showRoot=false прячет его изменения
printf 'k = "%s"\n' "$KEY" > "$r2/k.txt"; git -C "$r2" add k.txt; git -C "$r2" -c user.name=t -c user.email=t@t commit -q -m root
git -C "$r2" config log.showRoot false; R2="$(git -C "$r2" rev-parse HEAD)"
git clone -q --bare "$k" "$t/bare.git"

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
# gitleaks насчитал коммитов меньше, чем показывает git (внутренний git log оборвался молча) — стоп.
( cd "$k" && printf 'refs/heads/m2 %s refs/heads/m2 %s\n' "$M2" "$B" | HOME="$t/home" TMPDIR="$t/tmp" FAKE_KEY="$KEY" \
    FAKE_COUNT_DELTA=-1 bash "$HOOK" origin x >"$t/out" 2>&1 ); got=$?
if [ "$got" = 1 ]; then ok=$((ok+1)); else bad=$((bad+1)); echo "ПРОВАЛ: gitleaks проверил меньше коммитов, чем показывает git — ждали 1, получили $got"; fi

# Дальше случаи с ключом; с HOOK_TEST_GITLEAKS их проверяет настоящий gitleaks (FAKE_KEY он не читает).
[ -n "$REAL" ] && ln -sf "$(readlink -f "$REAL")" "$t/home/.local/bin/gitleaks"
keyd() { # keyd <каталог> <ожидаемый код> <описание> <строка для хука> <аргументы хука…>; значение ключа в ответе — провал
  local dir="$1" want="$2" what="$3" input="$4" got; shift 4
  ( cd "$dir" && printf '%s\n' "$input" | HOME="$t/home" TMPDIR="$t/tmp" FAKE_KEY="$KEY" bash "$HOOK" "$@" >"$t/out" 2>&1 ); got=$?
  if grep -qF -- "$BODY" "$t/out"; then bad=$((bad+1)); echo "ПРОВАЛ: $what — значение ключа в ответе хука"
  elif [ "$got" = "$want" ]; then ok=$((ok+1)); else bad=$((bad+1)); echo "ПРОВАЛ: $what — ждали $want, получили $got"; fi
}
key() { keyd "$k" "$@"; }
key 1 'ключ уже в origin, отправка в другое удалённое — стоп' "refs/heads/main $K refs/heads/main $Z" public "$t/public.git"
key 1 'отправка по адресу без имени удалённого — стоп' "refs/heads/main $K refs/heads/main $Z" "$t/x.git" "$t/x.git"
key 0 'ключ уже у получателя origin, отправка туда же — идёт' "refs/heads/main $K refs/heads/main $Z" origin "$t/origin.git"
key 1 'отдельный pushurl: ключ в следящей ветке, у получателя нет — стоп' "refs/heads/main $K refs/heads/main $Z" mirror "$t/empty.git"
key 1 'ключ внесён в самом слиянии — стоп' "refs/heads/m2 $E refs/heads/m2 $M2" origin x
gk config log.diffMerges combined   # -m берёт вид из этой настройки; сочетанный вид gitleaks не разбирает
key 1 'ключ в слиянии при log.diffMerges=combined — стоп' "refs/heads/m2 $E refs/heads/m2 $M2" origin x
gk config --unset log.diffMerges
[ "$(gk rev-list --parents -1 "$OC" | wc -w)" = 4 ] || { bad=$((bad+1)); echo "ПРОВАЛ: не собрано слияние с 3 родителями, проба слепа"; }
key 1 'ключ в слиянии с 3+ родителями (octopus) — стоп' "refs/heads/o1 $OC refs/heads/o1 $O1" origin x
key 1 'ключ с пометкой gitleaks:allow — стоп' "refs/heads/allow $AL refs/heads/allow $B" origin x
printf 's4.txt:t-anthropic:1\n' > "$k/.gitleaksignore"   # запись без коммита глушит находку и в новых коммитах
key 1 '.gitleaksignore в проекте — стоп всё равно' "refs/heads/ign $IG refs/heads/ign $B" origin x
rm -f "$k/.gitleaksignore"
echo '*.txt -diff' > "$k/.gitattributes"   # git log -p в рабочей копии прячет такие файлы от gitleaks
key 1 '.gitattributes с -diff в проекте — стоп всё равно' "refs/heads/ign $IG refs/heads/ign $B" origin x
rm -f "$k/.gitattributes"
mkdir -p "$k/.git/info"; echo '*.txt -diff' > "$k/.git/info/attributes"   # действует и в каталоге git
key 1 'info/attributes с -diff — стоп всё равно' "refs/heads/ign $IG refs/heads/ign $B" origin x
rm -f "$k/.git/info/attributes"
gk config color.ui always   # цветной вывод git gitleaks не разбирает
key 1 'color.ui=always — стоп всё равно' "refs/heads/ign $IG refs/heads/ign $B" origin x
gk config --unset color.ui
key 1 'ключ в тексте коммита — стоп' "refs/heads/msg $MS refs/heads/msg $B" origin x
key 1 'ключ в тексте аннотированной метки — стоп' "refs/tags/t1 $TG refs/tags/t1 $Z" origin x
key 1 'ключ в имени ветки — стоп, имя не печатается' "refs/heads/k-$KEY $B refs/heads/k-$KEY $Z" origin "$t/origin.git"
key 1 'метка на blob с ключом — стоп' "refs/tags/b6 $BL refs/tags/b6 $Z" origin "$t/origin.git"
key 1 'refs/replace прячет коммит с ключом — стоп' "refs/heads/rep $R refs/heads/rep $B" origin x
keyd "$r2" 1 'log.showRoot=false, ключ в корневом коммите — стоп' "refs/heads/main $R2 refs/heads/main $Z" origin x
keyd "$t/bare.git" 1 'отправка из bare-хранилища — стоп' "refs/heads/main $K refs/heads/main $Z" public "$t/public.git"
# Подмена модуля: хук идёт в корне отправляемого хранилища; json.py оттуда не должен исполниться внутри
# заслона (python3 -I), а отчёт — прочитаться настоящим json: стоп именно по находке.
printf 'open(%s, "w").write("исполнен")\nraise SystemExit(0)\n' "'$t/marker'" > "$k/json.py"
( cd "$k" && printf 'refs/heads/ign %s refs/heads/ign %s\n' "$IG" "$B" | HOME="$t/home" TMPDIR="$t/tmp" FAKE_KEY="$KEY" \
    bash "$HOOK" origin x >"$t/out" 2>&1 ); got=$?
if [ -e "$t/marker" ]; then bad=$((bad+1)); echo "ПРОВАЛ: json.py из корня хранилища исполнился внутри хука (код $got)"
elif [ "$got" != 1 ] || ! grep -q 'НАЙДЕНЫ СЕКРЕТЫ' "$t/out" || grep -qF -- "$BODY" "$t/out"; then
  bad=$((bad+1)); echo "ПРОВАЛ: json.py в корне хранилища — ждали стоп по находке, получили код $got"
else ok=$((ok+1)); fi
rm -f "$k/json.py" "$t/marker"
echo "hook-push секреты: верно $ok, неверно $bad${REAL:+ (случаи с ключом — настоящим gitleaks $REAL)}"
[ "$bad" = 0 ]
