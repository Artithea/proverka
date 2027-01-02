#!/usr/bin/env python3
"""proverka — гоняет тесты проекта по протоколу (ПРОТОКОЛ.md) и отвечает одним из трёх слов.

  ЗЕЛЕНО (код 0)         всё, что должно было идти, шло и прошло
  КРАСНО (код 1)         тест нашёл ошибку
  НЕ ПРОВЕРЕНО (код 2)   всё остальное: тест пропал, не ответил, сорвался, нет настроек

  proverka.py spiski     у каждого теста есть шаг, в котором он идёт сам
  proverka.py srazu      тесты, которые правка добавила или задела; для автора, до отправки
  proverka.py zayavka    тесты заявки: все разом, долгие первыми; правленый тест — ещё и на прежнем коде
  proverka.py posle      после слияния: всё, на что у этого содержимого ещё нет ответа
  proverka.py itog ШАГ   ответы всех машин шага вместе (ШАГ: zayavka или posle)
  proverka.py mozhno     можно ли выпускать то, что лежит в HEAD

  --gde ИМЯ   только наборы с этим «gde»: им нужна особая машина

Настройки — proverka.toml в корне проекта. Нужны git и Python 3.11 или новее.
Ответ привязан к содержимому: ко всем файлам, кроме документов. Хранит его GitHub, файлом прогона.
"""
import datetime, glob, hashlib, io, itertools, json, os, re, shlex, shutil, signal, subprocess, sys, tempfile, threading, time, tomllib
import urllib.parse, urllib.request, xml.etree.ElementTree as ET, zipfile
from concurrent.futures import ThreadPoolExecutor

ZEL, KR, NET = 'зелено', 'красно', 'нет ответа'
SLOVO = {0: 'ЗЕЛЕНО', 1: 'КРАСНО', 2: 'НЕ ПРОВЕРЕНО'}
SHAGI = {'zayavka': 'заявка', 'posle': 'после'}
# Секунд на шаг. Молчать третий шаг может две своих длины: начатый доводят до конца, свежая версия идёт за ним.
SROKI = {'srazu': 60, 'zayavka': 1200, 'posle': 3600, 'molchanie': 7200}
PYAT = {'деньги', 'вход', 'права', 'данные', 'выпуск'}
# Пропустили случай или не нашли ни одного, а код всё равно 0: этим запускателям нужен отчёт. Запустят их изнутри файла — выдаст строка итога.
PO_OTCHETU = re.compile(r'\b(?:node|tsx)\b.*\s--test\b|\b(?:pytest|unittest|vitest|jest|playwright)\b')
PROPUSK = re.compile(r'[ℹ#] (?:skipped|todo) (\d+)|\bskipped=(\d+)|\b(\d+) skipped\b')
OBYCHNOE_IMYA = re.compile(r'(?:.*/)?(?:test_[^/]*\.(?:py|sh)|[^/]*(?:_test\.(?:py|sh)|\.(?:test|spec)\.(?:py|sh|[cm]?[jt]sx?)))\Z')
CVET = re.compile(r'\x1b\[[0-9;]*[A-Za-z]')  # раскраска вывода
NE_ZAPUSTILSYA = re.compile(r'ModuleNotFoundError|ImportError|SyntaxError|Cannot find module|ERR_MODULE_NOT_FOUND|No such file or directory|ENOENT')
# Тестам не достаются: папка git из крючка (с ней git смотрит не туда), ключи GitHub и файлы самого прогона.
CHISTO = {k: v for k, v in os.environ.items() if not re.match(r'(GH|ACTIONS)_|GITHUB_(TOKEN|OUTPUT|ENV|PATH|STATE|STEP_SUMMARY)$'
                                                              r'|GIT_(DIR|WORK_TREE|INDEX_FILE|PREFIX|COMMON_DIR|OBJECT_DIRECTORY)$', k)}
V_CI = bool(os.environ.get('CI'))


class NeProvereno(Exception):
    """Проверить не вышло: код 2, а не «зелено»."""


def git(*dovody, mozhno=(0,)):
    p = subprocess.run(['git', '-c', 'core.quotePath=false', *dovody], capture_output=True, env=CHISTO)
    if p.returncode not in mozhno:
        raise NeProvereno(f'git {dovody[0]}: {p.stderr.decode(errors="replace").strip()[:200]}')
    return p.stdout.decode('utf-8', 'surrogateescape')


def po_nulyam(tekst):
    return {f for f in tekst.split('\0') if f}


def otobrat(fayly, maski, krome=()):
    """Маски путей: * — внутри папки, ** — сквозь папки."""
    chasti = {'**/': '(?:.*/)?', '**': '.*', '*': '[^/]*', '?': '[^/]'}
    da, net = ([re.compile(''.join(chasti.get(k) or re.escape(k) for k in re.findall(r'\*\*/|\*\*|\*|\?|[^*?]+', m)) + r'\Z') for m in ms]
               for ms in (maski, krome))
    return [f for f in sorted(fayly) if any(r.match(f) for r in da) and not any(r.match(f) for r in net)]


# ── Настройки и списки ────────────────────────────────────────────────────────────────────────────

def raspredelit(n, fayly):
    """{тест: его набор} и беды в наборах."""
    testy, bedy = {}, []
    for nabor in n.get('nabor', []):
        svoi, kom = otobrat(fayly, nabor.get('fayly', []), nabor.get('krome', [])), nabor.get('komanda', '')
        if nabor.get('shag') not in SHAGI.values() or not kom or not svoi or not re.fullmatch(r'[a-z0-9-]*', nabor.get('gde', '')):
            bedy.append(f'набор «{nabor.get("imya")}»: нужны шаг «заявка» или «после», команда и хотя бы один файл; gde — латиницей')
        nabor['odin'] = '{}' in kom  # на файл — свой процесс
        if not nabor['odin'] and '{vse}' not in kom:
            bedy.append(f'набор «{nabor.get("imya")}»: назови в команде {{}} или {{vse}} — иначе из-за одного файла пойдут все')
        if '{otchet}' not in kom and (not nabor['odin'] or PO_OTCHETU.search(kom)):
            bedy.append(f'набор «{nabor.get("imya")}»: нужен {{otchet}} — без него не видно, кто из тестов ответил и что пропущено')
        if re.search(r'\bplaywright\b', kom) and '--forbid-only' not in kom:
            bedy.append(f'набор «{nabor.get("imya")}»: добавь --forbid-only — забытый test.only спрячет остальные случаи, и в отчёте их не будет')
        bedy += [f'{f}: сразу в двух наборах — «{testy[f].get("imya")}» и «{nabor.get("imya")}»' for f in svoi if f in testy]
        testy.update(dict.fromkeys(svoi, nabor))
    return testy, bedy


class Proekt:
    def __init__(s):
        s.koren = git('rev-parse', '--show-toplevel').strip()
        os.chdir(s.koren)
        try:
            with open('proverka.toml', 'rb') as f:
                s.n = n = tomllib.load(f)
        except (OSError, tomllib.TOMLDecodeError) as e:
            raise NeProvereno(f'proverka.toml: {e}')
        fayly = {f for f in po_nulyam(git('ls-files', '-z', '--cached', '--others', '--exclude-standard')) if os.path.isfile(f)}
        s.testy, s.bedy = raspredelit(n, fayly)
        # Защита: что из пяти есть у проекта и какие тесты это держат. Тест, который лишь ищет слова в исходнике, не держит.
        s.slova, s.pometki, zashchita = set(otobrat(fayly, n.get('po_tekstu', []))), {}, n.get('zashchita', {})
        for chto in sorted(PYAT ^ (set(zashchita) | set(n.get('zashchita_net', [])))):
            s.bedy.append(f'защита «{chto}»: назови тесты, которые её держат, или впиши в zashchita_net; их всего пять: {", ".join(sorted(PYAT))}')
        for chto, maski in zashchita.items():
            derzhat = [f for f in otobrat(s.testy, maski) if f not in s.slova]
            if not derzhat:
                s.bedy.append(f'защита «{chto}»: её не держит ни один тест, который идёт сам и проверяет работу, а не слова')
            for f in derzhat:
                s.pometki.setdefault(f, []).append(chto)
        # Отложенный тест идёт, но не держит; без набора — пока не идёт. И то и другое — до названного дня.
        s.otlozheny = {}
        for o in n.get('otlozhen', []):
            svoi = otobrat(fayly, o.get('fayly', []))
            if not svoi or type(o.get('do')) is not datetime.date or not (o.get('zadacha') and o.get('pochemu')):
                s.bedy.append(f'отложено {o.get("fayly")}: нужны живые тесты, день (do = 2030-01-31), задача и причина')
            elif o['do'] >= datetime.date.today():
                s.otlozheny.update(dict.fromkeys(svoi, o))
        s.bedy += [f'{f}: защитный тест отложить нельзя ({", ".join(s.pometki[f])})' for f in s.otlozheny if f in s.pometki]
        # Списки: «есть» минус «идут сами» обязано быть нулём. Есть — обычные имена тестов во всём хранилище и то, что назвал проект.
        est, ne_testy = n.get('est', []), n.get('ne_testy', {})
        s.est = {f for f in fayly if OBYCHNOE_IMYA.match(f)}.union(otobrat(fayly, est)).difference(otobrat(fayly, ne_testy))
        s.bedy += [f'под маской «{m}» нет ни одного файла' for m in itertools.chain(est, ne_testy, *zashchita.values()) if not otobrat(fayly, [m])]
        if not s.est or not s.testy:
            s.bedy.append('ни одного теста: проверь «est» и наборы')
        bez_shaga = sorted(s.est - set(s.testy))
        s.bedy += [f'{f}: тест есть, а сам не идёт ни в одном шаге' for f in bez_shaga if f not in s.otlozheny]
        s.dolg = [f for f in bez_shaga if f in s.otlozheny]

    def srok(s, chto):
        return int(s.n.get('sroki', {}).get(chto, SROKI[chto]))

    def produkt(s, izm):
        """Что в правке — сам продукт: не тест, не документ и не устройство проверок."""
        return {f for f in izm.difference(s.est, s.testy, otobrat(izm, s.n.get('dokumenty', []))) if f != 'proverka.toml' and not f.startswith('.github/')}


def chistaya_papka():
    svoya = os.path.relpath(os.path.dirname(os.path.abspath(__file__)))  # сама программа может лежать внутри, в .proverka
    lishnee = git('status', '--porcelain', '--untracked-files=normal', '--', '.', *([] if svoya == '.' or svoya.startswith('..') else [':(exclude)' + svoya])).strip()
    if lishnee:
        raise NeProvereno('в папке не то, что в git: ' + '; '.join(lishnee.splitlines()[:5]))


def pravka():
    """(прежняя версия, изменённые файлы, добавленные файлы). После слияния сравнивать уже незачем."""
    baza = os.environ.get('PROVERKA_BAZA', '')
    if not baza and os.environ.get('GITHUB_EVENT_NAME') == 'pull_request':
        roditeli = git('rev-list', '--parents', '-n', '1', 'HEAD').split()[1:]
        if len(roditeli) != 2:
            raise NeProvereno('заявку проверяют уже слитой с общим кодом: checkout без ref')
        baza = roditeli[0]
    if not baza and V_CI:
        return '', set(), set()
    baza = git('merge-base', baza or 'origin/main', 'HEAD').strip()
    svoi = {f for f in po_nulyam(git('ls-files', '-z', '--others', '--exclude-standard')) if not f.endswith('/')}  # с «/» — чужое хранилище, например сама программа
    izm, dob = (po_nulyam(git('diff', '--name-only', '-z', *k, baza)) | svoi for k in (('--no-renames',), ('-M', '--diff-filter=A')))
    return baza, izm, dob


def versiya(v='HEAD'):
    """(содержимое, файлы {путь: отпечаток}, настройки; None — их не прочесть). Содержимое — отпечаток всех файлов, кроме документов: какие это, говорит сама версия."""
    derevo = dict(reversed(z.split('\t', 1)) for z in po_nulyam(git('ls-tree', '-r', '-z', '--full-tree', v)))
    try:
        n = tomllib.loads(git('show', v + ':proverka.toml')) if 'proverka.toml' in derevo else {}
    except tomllib.TOMLDecodeError:  # так слились две заявки; починка должна пройти
        n = None
    dok = set(otobrat(derevo, (n or {}).get('dokumenty', [])))
    return hashlib.sha256('\n'.join(f'{m} {f}' for f, m in sorted(derevo.items()) if f not in dok).encode('utf-8', 'surrogateescape')).hexdigest()[:24], derevo, n


# ── Ответы на содержимое: файлы прогонов на GitHub ────────────────────────────────────────────────

def slozhit(*otvety):
    """Один ответ на тест. Первое красное остаётся: повтором его не перекрыть."""
    itog = {}
    for f, o in (x for s in otvety for x in s.items()):
        bylo = itog.get(f, o)
        itog[f] = {**max(bylo, o, key=lambda x: [NET, ZEL, KR].index(x['itog'])),
                   'migaet': bool(bylo.get('migaet') or o.get('migaet') or {bylo['itog'], o['itog']} == {ZEL, KR})}
    return itog


def imya_fayla(soder, shag, gde):
    return f'proverka-{soder}-{shag}' + (f'-{gde}' if gde else '')


class GitHub:
    """Не ответил — НЕ ПРОВЕРЕНО: без прежних ответов не видно, не было ли это содержимое уже красным."""
    def __init__(s, proekt):
        s.mesta, s.repo, s.pamyat = {x.get('gde', '') for x in proekt.testy.values()}, os.environ.get('GITHUB_REPOSITORY') or '', {}
        if not s.repo:
            m = re.search(r'github\.com[:/]([^/]+/[^/]+?)(?:\.git)?$', git('remote', 'get-url', 'origin').strip())
            s.repo = m.group(1) if m else ''
        s.klyuch = os.environ.get('GH_TOKEN') or os.environ.get('GITHUB_TOKEN') or ''
        if not s.klyuch and shutil.which('gh'):
            s.klyuch = subprocess.run(['gh', 'auth', 'token'], capture_output=True, text=True).stdout.strip()

    def vzyat(s, put):
        z = urllib.request.Request(f'{os.environ.get("GITHUB_API_URL") or "https://api.github.com"}/repos/{s.repo}{put}')
        z.add_unredirected_header('Authorization', 'Bearer ' + s.klyuch)  # хранилище файлов этот ключ не принимает
        for pauza in (1, 4, None):
            try:
                with urllib.request.urlopen(z, timeout=20) as o:
                    return o.read()
            except OSError as e:
                if pauza is None or getattr(e, 'code', 500) < 500:
                    raise NeProvereno(f'прежних ответов не узнать, GitHub: {e}')
                time.sleep(pauza)

    def fayl(s, soder, shag, gde):
        """Ответы этого шага с этой машины на это содержимое; None — шаг ещё не кончился."""
        imya = imya_fayla(soder, shag, gde)
        if imya not in s.pamyat:
            svoi = [a for a in json.loads(s.vzyat('/actions/artifacts?per_page=100&name=' + urllib.parse.quote(imya)))['artifacts']
                    if not a['expired'] and a['workflow_run']['head_repository_id'] == a['workflow_run']['repository_id']]
            otvety = [json.loads(zipfile.ZipFile(io.BytesIO(s.vzyat(f'/actions/artifacts/{a["id"]}/zip'))).read('otvety.json')) for a in svoi]
            s.pamyat[imya] = slozhit(*otvety) if otvety else None
        return s.pamyat[imya]

    def otvety(s, soder):
        return slozhit(*(s.fayl(soder, shag, gde) or {} for shag in SHAGI for gde in s.mesta))


def tretii_shag(proekt, hub):
    """Последний ответ каждого теста третьего шага: какие не зелёные и сколько секунд ждёт ответа самое старое слияние.
    На какой машине он шёл тогда, говорят настройки той версии: с тех пор тест мог переехать."""
    if git('rev-parse', '--is-shallow-repository').strip() != 'false':
        raise NeProvereno('история обрезана, прежних слияний не видно: нужен fetch-depth: 0')
    zhdut, plohie, zhdet = {f for f, x in proekt.testy.items() if x['shag'] == 'после'}, set(), 0
    for stroka in git('log', '--first-parent', '--format=%H %ct').splitlines():
        c, slito = stroka.split()
        soder, derevo, n = versiya(c)
        if n is None:
            continue
        mesto = {f: x.get('gde', '') for f, x in raspredelit(n, derevo)[0].items() if f in zhdut and x.get('shag') == 'после'}
        otvety = {gde: hub.fayl(soder, 'posle', gde) for gde in sorted(set(mesto.values()))}
        plohie |= {f for f, gde in mesto.items() if otvety[gde] is not None and otvety[gde].get(f, {}).get('itog') != ZEL}
        zhdut = {f for f, gde in mesto.items() if otvety[gde] is None}  # а кого в этой версии не было, не было и раньше
        if not zhdut:
            break
        zhdet = max(zhdet, time.time() - int(slito))
        if zhdet > proekt.srok('molchanie'):
            break
    return plohie, zhdet


# ── Запуск ────────────────────────────────────────────────────────────────────────────────────────

ZHIVYE, STOP, NOMERA = set(), [], itertools.count(1)


def ubit(pid):
    try:
        os.killpg(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def prervat(*_):
    """Остановили прогон: тесты убиваем, а полученные ответы сохраняем обычным путём."""
    STOP.append(1)
    for pid in list(ZHIVYE):
        ubit(pid)


def sam_fayl(imya, fayl):
    """Node считает случаем и сам файл, даже если тестов в нём нет или он вышел раньше них; .ts он видит уже как .js."""
    (a, okonchanie), (b, _) = (os.path.splitext(os.path.basename(x or '')) for x in (imya, fayl))
    return a == b and okonchanie != ''


def iz_otcheta(put, fayly, papka, odin):
    """{тест: [случаев, упало, сорвалось, пропущено, секунд, слова не прошедших]} из отчёта JUnit; None — случай ничей."""
    with open(put, encoding='utf-8', errors='replace') as f:
        derevo, schet, chi = ET.fromstring(re.sub('[\x00-\x08\x0b\x0c\x0e-\x1f]', '', f.read())), {}, {}

    def chei(x):
        """Имя — путь полный, от корня проекта или от папки внутри него. Подошло двое — не угадываем."""
        if x not in chi:
            put = (x or '').removeprefix(papka + '/')
            svoi = [f for f in fayly if f == put] or [f for f in fayly if put and f.endswith('/' + put)]
            chi[x] = svoi[0] if len(svoi) == 1 else None
        return chi[x]
    for nabor in derevo.iter():
        for sl in nabor.findall('testcase'):
            chasti = (sl.get('classname') or sl.get('name') or '').replace('.', '/').split('/')
            imena = [sl.get('classname'), *('/'.join(chasti[:k]) + '.py' for k in range(len(chasti), 0, -1)), sl.get('file'), nabor.get('name')]
            f = fayly[0] if odin else next(filter(None, map(chei, imena)), None)
            c = schet.setdefault(f, [0, 0, 0, 0, 0.0, ''])
            vid, x = next(((i, sl.find(slovo)) for i, slovo in ((3, 'skipped'), (1, 'failure'), (2, 'error')) if sl.find(slovo) is not None), (0, None))
            if not vid and f and sl.get('classname') == 'test' and sam_fayl(sl.get('name'), f):
                continue
            c[0] += 1
            c[vid] += vid > 0
            if vid and len(c[5]) < 2000:
                c[5] += f'\n{"пропущен: " if vid == 3 else ""}{sl.get("name")}: {x.get("message") or ""}' + ('' if vid == 3 else f'\n{(x.text or "").strip()[:600]}')
            c[4] += float((sl.get('time') or '0').replace(',', ''))
    return schet


def zapustit(nabor, fayly, papka, vrem, konec):
    """Ответы одного запуска: {тест: {itog, sek, pochemu, hvost}}."""
    svoya = f'{vrem}/{next(NOMERA)}'  # путь короткий: в длинном не поместится сокет базы или браузера
    kom, odin = nabor['komanda'], nabor['odin']
    otchet, zhurnal, nachalo = svoya + '/otchet.xml', svoya + '/zhurnal.txt', time.monotonic()
    srok, kod, schet = min(int(nabor.get('srok', 600)), konec - nachalo), None, {}
    if srok < 1 or STOP:
        return {f: {'itog': NET, 'sek': 0, 'pochemu': 'прогон остановили' if STOP else 'не дошла очередь: предел шага вышел', 'hvost': ''} for f in fayly}
    os.mkdir(svoya)
    with open(zhurnal, 'wb') as z:
        p = subprocess.Popen(['bash', '-o', 'pipefail', '-c', kom.replace('{otchet}', shlex.quote(otchet)).replace('{vse}', shlex.join(fayly)).replace('{}', shlex.quote(fayly[0]))],
                             cwd=papka, env={**CHISTO, 'TMPDIR': svoya, 'PROVERKA_ZAPUSK': svoya}, stdin=subprocess.DEVNULL, stdout=z, stderr=subprocess.STDOUT, start_new_session=True)
        ZHIVYE.add(p.pid)
        if STOP:  # остановили, пока запускался
            ubit(p.pid)
        try:
            kod = p.wait(srok)
        except subprocess.TimeoutExpired:
            pass
        ubit(p.pid)  # и сам тест, и всё, что он после себя оставил
        p.wait()
        ZHIVYE.discard(p.pid)
        for put in glob.glob('/proc/[0-9]*/environ'):  # timeout, setsid и службы из группы ушли; своих выдаёт метка: тест мог сменить одну из двух
            try:
                with open(put, 'rb') as f:
                    if {os.fsencode(f'{k}={svoya}') for k in ('PROVERKA_ZAPUSK', 'TMPDIR')} & set(f.read().split(b'\0')):
                        os.kill(int(put.split('/')[2]), signal.SIGKILL)
            except OSError:  # чужой или уже кончился
                pass
    sek = time.monotonic() - nachalo
    with open(zhurnal, encoding='utf-8', errors='replace') as z:
        tekst = CVET.sub('', z.read())
    oborvan, po_kodu = kod is None or kod < 0 or kod > 128, '{otchet}' not in kom
    if not oborvan and not po_kodu:
        try:
            schet = iz_otcheta(otchet, fayly, papka, odin)
        except (OSError, ET.ParseError) as e:
            tekst += f'\nотчёта нет: {e}'
    otv, hvost = {}, '\n'.join(tekst.rstrip().splitlines()[-30:])[-4000:]
    chuzhoe = sum(sum(c[1:3]) for f, c in schet.items() if f not in fayly)
    napechatano = sum(int(x) for nashli in PROPUSK.findall(tekst) for x in nashli if x)
    for f in fayly:
        (vsego, upalo, sorvalos, propushcheno, s, slova), itog, pochemu = schet.get(f, [0, 0, 0, 0, 0, '']), NET, ''
        if oborvan:
            pochemu = 'прогон остановили' if STOP else f'не уложился в {srok:.0f} с' if kod is None else f'оборван, код {kod}'
        elif po_kodu:
            itog, pochemu = (KR, 'код 1') if kod == 1 else (NET, f'код {kod}') if kod else (NET, 'ничего не напечатал') if not tekst.strip() else \
                (NET, f'пропущено {napechatano}: так и надо — поставь это число в propuski') if napechatano > nabor.get('propuski', {}).get(f, 0) else (ZEL, '')
        elif upalo:
            itog, pochemu = KR, f'упало {upalo} из {vsego}'
        elif not vsego:
            pochemu = f'в отчёте нет ни одного его случая, код {kod}'
        elif sorvalos:
            pochemu = f'сорвалось до проверки {sorvalos} из {vsego}'
        elif propushcheno == vsego or propushcheno > nabor.get('propuski', {}).get(f, 0):
            pochemu = f'пропущено {propushcheno} из {vsego}'
        elif chuzhoe:
            pochemu = f'в том же запуске упало то, чего от него не ждали: {chuzhoe}'
        elif kod and not any(c[1] + c[2] for c in schet.values()):
            itog, pochemu = KR if odin and kod == 1 else NET, f'случаи прошли, а команда вернула код {kod}'
        else:
            itog = ZEL
        otv[f] = {'itog': itog, 'sek': round(sek if odin or oborvan else s, 1), 'pochemu': pochemu,
                  'hvost': '' if itog == ZEL else hvost + slova if odin or not slova else slova.strip()}
        print(f'  {itog} {otv[f]["sek"]} с · {f}', flush=True)
    shutil.rmtree(svoya, ignore_errors=True)
    return otv


def tesno(chei='/proc/self/cgroup', otkuda='/sys/fs/cgroup'):
    """Ядра заняли соседи: тесты этого прогона готовы работать, а пятую часть времени их ядро отдано чужим. Не измерить — не тесно.
    Замер: один на 16 ядрах — от 3 до 17, вдвоём — от 20 до 30, рядом с десятком чужих прогонов — до 36."""
    try:
        with open(chei, encoding='utf-8') as f:
            svoya = f.read().split('0::', 1)[1].split('\n')[0]
        with open(f'{otkuda}{svoya}/cpu.pressure', encoding='utf-8') as f:
            return float(re.search(r'^full avg10=([\d.]+)', f.read(), re.M)[1]) > 20
    except (OSError, IndexError, TypeError):
        return False


class Mesta:
    """Сколько тестов пускать разом: сколько есть мест, а в тесноте меньше. Шестнадцать тестов на двух ядрах не быстрее четырёх и краснеют по срокам."""
    def __init__(s, mest):
        s.vsego = s.mozhno = mest
        s.idut, s.kogda, s.vhod = 0, 0, threading.Condition()

    def __enter__(s):
        with s.vhod:  # раз в секунду мест на одно меньше (но не меньше четырёх) или на одно больше
            while True:
                if time.monotonic() - s.kogda > 1:
                    s.kogda, s.mozhno = time.monotonic(), max(min(4, s.vsego), s.mozhno - 1) if tesno() else min(s.vsego, s.mozhno + 1)
                if s.idut < s.mozhno:
                    s.idut += 1
                    return
                s.vhod.wait(1)  # место освободилось — разбудят сразу

    def __exit__(s, *_):
        with s.vhod:
            s.idut -= 1
            s.vhod.notify()


def ochered(proekt, testy, papka, mest, vremya, konec, vrem, korotkie_pervymi=False, po_odnomu=False):
    """Все тесты на свободные места: процесс на файл или, с {vse}, один на всех, кого ждём; po_odnomu — и с {vse} на файл."""
    raboty = []
    for nabor in proekt.n['nabor']:
        svoi = [f for f in sorted(testy) if proekt.testy[f] is nabor]
        raboty += [(nabor, x) for x in ([[f] for f in svoi] if nabor['odin'] or po_odnomu else [svoi] if svoi else [])]
    raboty.sort(key=lambda r: sum(vremya.get(f) or 1 + os.path.getsize(f) / 20000 for f in r[1]), reverse=not korotkie_pervymi)
    mesta = Mesta(mest)

    def odna(r):
        try:
            with mesta:
                return zapustit(*r, papka, vrem, konec)
        except Exception as e:  # сбой самой программы — не ответ теста
            return {f: {'itog': NET, 'sek': 0, 'pochemu': f'сбой запуска: {e!r}'[:300], 'hvost': ''} for f in r[1]}

    with ThreadPoolExecutor(mest) as p:
        return {f: o for otv in p.map(odna, raboty) for f, o in otv.items()}


def na_prezhnem_kode(proekt, baza, izm, pravlenye, vrem, *kak):
    """{тест: что он сказал о прежнем коде}: новый тест обязан покраснеть, и из-за неверного ответа."""
    papka, n = vrem + '/prezhnii', proekt.n
    try:
        git('worktree', 'add', '--detach', '--quiet', papka, baza)
        for f in izm & (set(proekt.testy) | set(otobrat(izm, n.get('podsobnye', [])))):
            if os.path.isfile(f):
                os.makedirs(os.path.dirname(f'{papka}/{f}'), exist_ok=True)
                if os.path.islink(f'{papka}/{f}'):
                    os.remove(f'{papka}/{f}')  # иначе запись уйдёт туда, куда ссылка ведёт
                shutil.copy2(f, f'{papka}/{f}')
        for f in n.get('obshchee', []):  # чего нет в git: node_modules и подобное
            if os.path.exists(f) and not os.path.lexists(f'{papka}/{f}'):
                os.makedirs(os.path.dirname(f'{papka}/{f}'), exist_ok=True)
                os.symlink(os.path.abspath(f), f'{papka}/{f}')
        print('на прежнем коде:', flush=True)
        otvety = ochered(proekt, pravlenye, papka, *kak, vrem)
    except (NeProvereno, OSError) as e:
        return dict.fromkeys(pravlenye, f'прежний код не собрался: {e}')
    finally:
        git('worktree', 'remove', '--force', papka, mozhno=(0, 128, 255))  # не убралась — не беда: ответы важнее
    return {f: 'ищет слова в исходнике — не доказательство' if f in proekt.slova
            else 'зелёный — проверяет то, что и так работало' if o['itog'] == ZEL
            else f'не запустился ({o["pochemu"]})' if o['itog'] == NET or NE_ZAPUSTILSYA.search(o['hvost'])
            else f'красный, как и надо ({o["pochemu"]})' for f, o in otvety.items()}


# ── Команды ───────────────────────────────────────────────────────────────────────────────────────

PUSTO = 'нет ни одного теста, а ноль — не зелёный'


def pechat(stroki, hvosty=()):
    print('\n'.join([*stroki, *hvosty]), flush=True)
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as f:
            f.write('```\n' + '\n'.join(stroki) + '\n```\n')


def vyvod(proekt, zagolovok, otvety, nado, zametki=(), bedy=()):
    """Итог по ответам на каждый нужный тест."""
    plohie = {f: otvety.get(f, {}) for f in sorted(nado) if otvety.get(f, {}).get('itog') != ZEL}
    derzhat, bedy = {f: o for f, o in plohie.items() if f not in proekt.otlozheny}, [*proekt.bedy, *bedy]
    kod = 1 if any(o.get('itog') == KR for o in derzhat.values()) else 2 if derzhat or bedy else 0
    stroki, hvosty, byl = [f'{SLOVO[kod]} · {zagolovok}', *('  ' + x for x in zametki)], [], ''

    def prichina(f, o):
        nonlocal byl
        if o.get('hvost'):
            hvosty.extend([f'── {f}', *('   | ' + x for x in (['то же самое'] if o['hvost'] == byl else o['hvost'].splitlines()[-15:]))])
            byl = o['hvost']
        return f'{o.get("pochemu") or "не запускался"}' + (f' · {o["progon"]}' if o.get('progon') else '') \
            + (' · МИГАЕТ: на одном содержимом два разных ответа' if o.get('migaet') else '')
    for f, o in sorted(derzhat.items(), key=lambda x: x[1].get('itog') != KR)[:40]:
        stroki.append(f'  {o.get("itog") or NET}: {f} — {prichina(f, o)}')
    stroki += [f'  … и ещё {len(derzhat) - 40}'] if len(derzhat) > 40 else []
    for f, o in plohie.items():   # отложенный не держит, но причину называет: иначе поломку не отличить от занятой машины
        if f in proekt.otlozheny:
            stroki.append(f'  отложен, не держит: {f} — до {proekt.otlozheny[f]["do"]}, {proekt.otlozheny[f]["zadacha"]} · {o.get("itog") or NET}: {prichina(f, o)}')
    stroki += ['  ' + b for b in bedy]
    if proekt.dolg:
        stroki.append(f'  сами ещё не идут: {len(proekt.dolg)}, подключить до {min(proekt.otlozheny[f]["do"] for f in proekt.dolg)}')
    pechat(stroki, hvosty)
    return kod


def srazu(proekt, gde, mest, vremya, vrem, nachalo):
    """Правленые тесты, за ними те, где назван изменённый файл продукта: короткие первыми, сколько успеет за минуту."""
    baza, izm, dob = pravka()
    produkt = proekt.produkt(izm)
    imena = [re.escape(x) for x in {os.path.basename(f).split('.')[0] for f in produkt} if len(x) > 3]
    slovo, zdes = re.compile(r'(?<![\w-])(?:' + '|'.join(imena or ['(?!)']) + r')(?![\w-])'), {f for f, x in proekt.testy.items() if x.get('gde', '') == gde}
    svoi, zadety = zdes & izm, {f for f in zdes - izm if slovo.search(open(f, encoding='utf-8', errors='replace').read())}
    if not produkt and not izm & set(proekt.testy) and not proekt.bedy:
        pechat([f'{SLOVO[0]} · сразу · правка не меняет ни продукта, ни тестов'])
        return 0
    otvety = {f: o for kogo in (svoi, zadety) for f, o in ochered(proekt, kogo, proekt.koren, mest, vremya, nachalo + proekt.srok('srazu'), vrem, korotkie_pervymi=True).items()}
    vremya.update({f: o['sek'] for f, o in otvety.items() if o['itog'] == ZEL})
    nado = svoi | {f for f in zadety if otvety[f]['itog'] != NET}
    zametki = [f'правка задела ещё {len(zadety - nado)}, ответить не успели — их прогонит заявка'] if zadety - nado else []
    return vyvod(proekt, f'сразу · тестов {len(nado)} · {time.monotonic() - nachalo:.0f} с, мест {mest}', otvety, nado, zametki, [] if nado else ['ни один тест эту правку не заметил, ответит заявка'])


def shag(proekt, imya, gde, mest, vremya, vrem, nachalo):
    """zayavka и posle: на что ответ уже есть, не гоняем; остальное — в очередь."""
    testy, n, (baza, izm, dob) = proekt.testy, proekt.n, pravka()
    zdes, predel = {f for f, x in testy.items() if x.get('gde', '') == gde}, int(n.get('predel_fayla', 30))
    if not zdes:
        raise NeProvereno(f'ни одного теста с gde = «{gde}»')
    _, derevo, n_bylo = versiya(baza) if baza else ('', {}, {})
    bylo = raspredelit(n_bylo or {}, derevo)[0]
    vsego = {f for f, x in testy.items() if imya == 'posle' or f in izm or 'заявка' in (x['shag'], bylo.get(f, x)['shag'])}
    nado = vsego & zdes  # пусто — на этой машине в этом шаге делать нечего
    for kom, zhdem in n.get('sreda', {}).items():
        p = subprocess.run(['bash', '-c', kom], capture_output=True, text=True, env=CHISTO)
        if not (p.stdout or p.stderr).strip().startswith(zhdem):
            raise NeProvereno(f'среда не та: {kom} — {(p.stdout or p.stderr).strip()[:100]}, а проект проверяют на {zhdem}')
    gotovo, soder = {}, ''
    if V_CI:
        chistaya_papka()
        soder, hub = versiya()[0], GitHub(proekt)
        gotovo = hub.otvety(soder)
    povtor = int(os.environ.get('GITHUB_RUN_ATTEMPT') or 1) > 1  # красное повторяем только ради причины: первый ответ остаётся
    idut = {f for f in nado if gotovo.get(f, {}).get('itog') not in (ZEL, KR) or povtor and gotovo[f]['itog'] == KR}
    print(f'{imya}: тестов {len(nado)}, готовых ответов {len(nado - idut)}, запускаю {len(idut)}, мест {mest}', flush=True)

    kak = mest, vremya, nachalo + proekt.srok(imya)
    novye = ochered(proekt, idut, proekt.koren, *kak, vrem)
    # Рядом с соседями файл идёт в разы дольше. Новый, который не уложился в предел, меряем ещё раз отдельно, и судит второй ответ, какой бы он ни был.
    dolgo = {f: novye[f]['sek'] for f in idut & dob if novye[f]['itog'] == ZEL and novye[f]['sek'] > predel}
    if dolgo:
        razom, otdelno = max(1, min(4, mest // 4)), {}  # на 16 ядрах — четыре, на четырёх — один
        print(f'новых дольше {predel} с: {len(dolgo)}, меряю ещё раз отдельно, разом не больше {razom}:', flush=True)
        for odin, skolko in ((True, razom), (False, 1)):  # команду с {vse} двое сразу не зовут: у неё бывает один порт или одна база на всех
            otdelno |= ochered(proekt, {f for f in dolgo if testy[f]['odin'] is odin}, proekt.koren, skolko, *kak[1:], vrem, po_odnomu=True)
        for f, o in otdelno.items():
            novye[f] = {**o, 'migaet': o['itog'] == KR}  # зелёный и красный на одном содержимом
            if o['itog'] != ZEL:
                novye[f]['pochemu'] = f'в тесноте зелёный за {dolgo[f]:.0f} с, отдельно: {o["pochemu"]}'
    try:
        if soder:
            chistaya_papka()
    except NeProvereno as e:  # зелёное могло стоять на том, что оставил в папке сосед
        for o in novye.values():
            if o['itog'] == ZEL:
                o.update(itog=NET, pochemu=str(e))
    for f, o in novye.items():
        if o['itog'] == ZEL:
            vremya[f] = o['sek']
            if f in dob and o['sek'] > predel:
                o.update(itog=NET, pochemu=f'новый файл идёт {o["sek"]:.0f} с, предел {predel}: раздели; в тесноте шёл {dolgo[f]:.0f} с')
    produkt, pravlenye = proekt.produkt(izm), {f for f in idut & izm if novye[f]['itog'] == ZEL} if imya == 'zayavka' else set()
    if pravlenye and produkt and not STOP:
        for f, slovo in na_prezhnem_kode(proekt, baza, izm, pravlenye, vrem, *kak).items():
            novye[f]['prezhnii'] = slovo
    server, repo, nomer = (os.environ.get('GITHUB_' + k, '') for k in ('SERVER_URL', 'REPOSITORY', 'RUN_ID'))
    progon = f'{server}/{repo}/actions/runs/{nomer}' if nomer else ''
    otvety = slozhit({f: {**o, 'progon': progon} for f, o in novye.items()}, gotovo)
    if soder and os.environ.get('GITHUB_OUTPUT') and (novye or hub.fayl(soder, imya, gde) is None):  # файл сохранит следующий шаг прогона, upload-artifact
        papka = tempfile.mkdtemp(prefix='otvety', dir=os.environ.get('RUNNER_TEMP') or None)
        with open(papka + '/otvety.json', 'w', encoding='utf-8') as f:
            json.dump({f: {k: v for k, v in otvety[f].items() if k != 'hvost'} for f in sorted(nado)}, f, ensure_ascii=False)
        with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf-8') as f:
            f.write(f'imya={imya_fayla(soder, imya, gde)}\nput={papka}/otvety.json\n')

    zametki = [f'{f}: в тесноте {sek:.0f} с, отдельно {novye[f]["sek"]:.0f} с' for f, sek in sorted(dolgo.items()) if novye[f]['itog'] == ZEL]
    if imya == 'zayavka' and baza:
        zametki += [f'на прежнем коде {f}: {otvety[f]["prezhnii"]}' for f in sorted(nado & izm) if otvety[f].get('prezhnii')]
        if produkt and not izm & set(testy):
            zametki.append('в правке нет теста: если поведение поменялось, он нужен')
        derzhali = set(bylo).difference(otobrat(bylo, (n_bylo or {}).get('po_tekstu', [])))
        for chto, maski in (n_bylo or {}).get('zashchita', {}).items():
            zametki += [f'защиту «{chto}» больше не держит: {f}' for f in otobrat(derzhali, maski) if chto not in proekt.pometki.get(f, [])]
        for f, x in sorted(bylo.items()):
            if f not in testy:
                zametki.append(f'больше не идёт: {f} (шёл в шаге «{x["shag"]}») — назови, кто проверяет это теперь')
            elif x['shag'] != testy[f]['shag']:
                zametki.append(f'переехал: {f} — из шага «{x["shag"]}» в шаг «{testy[f]["shag"]}»')
        zametki += [f'защитный тест в правке ({", ".join(proekt.pometki[f])}): {f}' for f in sorted(izm & set(proekt.pometki))]
        zametki += [f'новый тест, дальше пойдёт только после слияния: {f}' for f in sorted(dob & set(testy)) if testy[f]['shag'] == 'после']
        vpervye = sorted(set(testy) - set(bylo) - vsego) if bylo else []
        zametki += [f'впервые подключены, здесь не шли: {len(vpervye)} — {", ".join(vpervye[:5])}'] if vpervye else []
    dolgie = sorted((f for f in novye if novye[f]['sek'] > predel), key=lambda f: -novye[f]['sek'])
    if dolgie:
        zametki.append(f'дольше {predel} с: {len(dolgie)} — ' + ', '.join(f'{f} {novye[f]["sek"]:.0f}' for f in dolgie[:5]))
    return vyvod(proekt, f'{SHAGI[imya]} · тестов {len(nado)}: шли {len(idut)}, готовых ответов {len(nado - idut)} · {time.monotonic() - nachalo:.0f} с, мест {mest}',
                 otvety, nado, zametki, [] if vsego else [PUSTO])


def zapusk(proekt, imya, gde):
    nachalo, mest = time.monotonic(), int(os.environ.get('PROVERKA_POTOKI') or (os.cpu_count() if V_CI else 4))
    pamyat = os.path.join(os.environ.get('RUNNER_TOOL_CACHE') or os.path.expanduser('~/.cache'), 'proverka', re.sub(r'\W+', '-', proekt.koren) + '.json')
    try:  # сколько шёл каждый тест в прошлый раз
        with open(pamyat, encoding='utf-8') as f:
            vremya = json.load(f)
    except (OSError, ValueError):
        vremya = {}
    vrem = tempfile.mkdtemp(prefix='p', dir=os.environ.get('RUNNER_TEMP') or None)
    try:
        return srazu(proekt, gde, mest, vremya, vrem, nachalo) if imya == 'srazu' else shag(proekt, imya, gde, mest, vremya, vrem, nachalo)
    finally:
        os.makedirs(os.path.dirname(pamyat), exist_ok=True)
        with open(f'{pamyat}.{os.getpid()}', 'w', encoding='utf-8') as f:
            json.dump(vremya, f, ensure_ascii=False)
        os.replace(f'{pamyat}.{os.getpid()}', pamyat)
        shutil.rmtree(vrem, ignore_errors=True)


def itog(proekt, imya):
    """Ответы всех машин шага вместе: «есть» минус «ответили» обязано быть нулём."""
    chistaya_papka()
    soder, hub = versiya()[0], GitHub(proekt)
    otvety, zvali = hub.otvety(soder), set().union(*(hub.fayl(soder, imya, gde) or () for gde in hub.mesta))  # в заявке шли и её правленые тесты третьего шага
    nado = {f for f, x in proekt.testy.items() if imya == 'posle' or x['shag'] == 'заявка' or f in zvali}
    return vyvod(proekt, f'{SHAGI[imya]}, все машины · тестов {len(nado)}, ответили {len(nado & set(otvety))}', otvety, nado, bedy=[] if nado else [PUSTO])


def mozhno(proekt):
    """Выпускаем только зелёное содержимое. Не зелёный или молчащий третий шаг держит всё, кроме версии, на которой он позеленел."""
    chistaya_papka()
    soder, hub = versiya()[0], GitHub(proekt)
    otvety, (plohie, zhdet), predel = hub.otvety(soder), tretii_shag(proekt, hub), proekt.srok('molchanie')
    otvety.update({f: {'itog': NET, 'pochemu': 'после прошлого слияния не позеленел, а на этой версии ещё не шёл'} for f in plohie - set(otvety)})
    nado = {f for f, x in proekt.testy.items() if x['shag'] == 'заявка' or f in proekt.pometki or f in otvety}
    bedy = ([f'тесты после слияния молчат {zhdet / 60:.0f} мин при пределе {predel / 60:.0f}'] if zhdet > predel else []) + ([] if nado else [PUSTO])
    return vyvod(proekt, f'выпуск · содержимое {soder} · тестов {len(nado)}', otvety, nado, bedy=bedy)


def main(dovody):
    gde, slova = '', list(dovody)
    if '--gde' in slova[:-1]:
        i = slova.index('--gde')
        gde = slova[i + 1]
        del slova[i:i + 2]
    if slova not in [['spiski'], ['srazu'], ['zayavka'], ['posle'], ['mozhno'], ['itog', 'zayavka'], ['itog', 'posle']]:
        print(__doc__)
        return 2
    try:
        proekt = Proekt()
        if slova == ['spiski']:
            kod, po = 2 if proekt.bedy else 0, [x.get('shag') for x in proekt.testy.values()]
            pechat([f'{SLOVO[kod]} · тестов {len(po)}: в заявке {po.count("заявка")}, после слияния {po.count("после")}, сами ещё не идут {len(proekt.dolg)}',
                    *('  ' + b for b in proekt.bedy)])
            return kod
        if slova[0] == 'itog':
            return itog(proekt, slova[1])
        return mozhno(proekt) if slova == ['mozhno'] else zapusk(proekt, slova[0], gde)
    except Exception as e:
        pechat([f'{SLOVO[2]} · {e}' if isinstance(e, NeProvereno) else f'{SLOVO[2]} · сбой программы: {e!r}'[:600]])
        return 2


if __name__ == '__main__':
    signal.signal(signal.SIGTERM, prervat)
    signal.signal(signal.SIGINT, prervat)
    sys.exit(main(sys.argv[1:]))
