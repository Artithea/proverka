"""Учебный проект в своей папке и подставной GitHub: на них проверяют саму программу. Каждый случай — обещание протокола."""
import http.server, io, json, os, re, subprocess, sys, tempfile, threading, unittest, urllib.parse, zipfile

PROGRAMMA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'proverka.py')
NASTROIKI = '''
est = ["t/*.sh"]
dokumenty = ["*.md"]
zashchita_net = ["вход", "права", "данные", "выпуск"]
{sverhu}
[zashchita]
"деньги" = ["t/summa*.sh"]
[[nabor]]
imya = "быстрые"
shag = "заявка"
fayly = ["t/*.sh"]
krome = ["t/posle*.sh", "t/stend*.sh"]
komanda = "bash {{}}"
srok = 20
[[nabor]]
imya = "после"
shag = "после"
fayly = ["t/posle*.sh"]
komanda = "bash {{}}"
{snizu}
'''
STEND = '[[nabor]]\nimya = "стенд"\nshag = "%s"\ngde = "stend"\nfayly = ["t/stend*.sh"]\nkomanda = "bash {}"'


class GitHub(http.server.BaseHTTPRequestHandler):
    """Отдаёт сохранённые файлы прогонов, как настоящий: список по имени и сам файл в zip."""
    def do_GET(s):
        put = urllib.parse.urlparse(s.path)
        m = re.search(r'/artifacts/(\d+)/zip$', put.path)
        kod = 401 if s.headers.get('Authorization') != 'Bearer klyuch' else s.server.sboi.pop(0) if s.server.sboi else 200
        telo = b''
        if kod == 200 and m:
            b = io.BytesIO()
            with zipfile.ZipFile(b, 'w') as z:
                z.writestr('otvety.json', s.server.fayly[int(m.group(1))]['dannye'])
            telo = b.getvalue()
        elif kod == 200:
            imya = urllib.parse.parse_qs(put.query)['name'][0]
            telo = json.dumps({'artifacts': [{k: v for k, v in a.items() if k != 'dannye'} for a in s.server.fayly if a['name'] == imya]}).encode()
        s.send_response(kod)
        s.end_headers()
        s.wfile.write(telo)

    def log_message(s, *_):
        pass


def prochest(put):
    with open(put, encoding='utf-8') as f:
        return f.read()


class Uchebnyi(unittest.TestCase):
    def setUp(s):
        p = tempfile.TemporaryDirectory()
        s.addCleanup(p.cleanup)
        s.vrem, s.papka, s.nomer = p.name, p.name + '/proekt', 0
        s.server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), GitHub)
        s.server.fayly, s.server.sboi = [], []
        threading.Thread(target=s.server.serve_forever, daemon=True).start()
        s.addCleanup(s.server.server_close)
        s.addCleanup(s.server.shutdown)
        subprocess.run(['git', 'init', '-q', '-b', 'main', s.papka], check=True)
        s.zapisat({'summa': '4\n', 'chitai.md': 'раз\n', 't/summa.sh': 'echo "сумма $(cat summa)"; [ "$(cat summa)" = 4 ]\n',
                   't/drugoi.sh': 'echo ok\n', 't/posle.sh': 'echo "ночью $(cat summa)"; [ "$(cat summa)" -lt 9 ]\n'})
        s.nastroit()
        s.kommit()

    def git(s, *d, **sreda):
        return subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@t', *d], cwd=s.papka, check=True, capture_output=True, text=True,
                              env={**os.environ, **sreda}).stdout.strip()

    def zapisat(s, fayly):
        for f, tekst in fayly.items():
            os.makedirs(os.path.dirname(f'{s.papka}/{f}'), exist_ok=True)
            with open(f'{s.papka}/{f}', 'w') as z:
                z.write(tekst)

    def nastroit(s, sverhu='', snizu='', zamena=('', '')):
        s.zapisat({'proverka.toml': NASTROIKI.format(sverhu=sverhu, snizu=snizu).replace(*zamena)})

    def kommit(s, fayly={}, **sreda):
        s.zapisat(fayly)
        s.git('add', '-A')
        s.git('commit', '-qm', 'к', '--allow-empty', **sreda)
        return s.git('rev-parse', 'HEAD')

    def sreda(s, sreda):
        chisto = {k: v for k, v in os.environ.items() if not k.startswith(('GIT', 'GH_', 'PROVERKA_', 'RUNNER_', 'CI'))}
        return {**chisto, 'CI': '1', 'GITHUB_REPOSITORY': 'kto/chto', 'GITHUB_RUN_ID': str(s.nomer), 'GITHUB_SERVER_URL': 'https://gh', 'GH_TOKEN': 'klyuch',
                'GITHUB_API_URL': f'http://127.0.0.1:{s.server.server_port}', 'GITHUB_OUTPUT': f'{s.vrem}/vyhod-{s.nomer}', 'RUNNER_TOOL_CACHE': s.vrem + '/pamyat', 'RUNNER_TEMP': s.vrem, **sreda}

    def sohranit(s):
        """Это делает шаг upload-artifact."""
        vyhod = f'{s.vrem}/vyhod-{s.nomer}'
        if os.path.exists(vyhod):
            v = dict(x.split('=', 1) for x in prochest(vyhod).split())
            s.server.fayly.append({'id': len(s.server.fayly), 'name': v['imya'], 'expired': False, 'workflow_run': {'repository_id': 1, 'head_repository_id': 1},
                                   'dannye': prochest(v['put'])})

    def pusk(s, *dovody, kod=None, sohranit=True, programma=PROGRAMMA, **sreda):
        s.nomer += 1
        p = subprocess.run([sys.executable, programma, *dovody], cwd=s.papka, capture_output=True, text=True, env=s.sreda(sreda))
        if sohranit:
            s.sohranit()
        if kod is not None:
            s.assertEqual(kod, p.returncode, p.stdout + p.stderr)
        return p.stdout + p.stderr
