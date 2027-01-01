"""Поиск секретов. Подложный ключ собирается на ходу: в хранилище его нет."""
import json, os, random, string, subprocess, tempfile, unittest

TUT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Papka(unittest.TestCase):
    def setUp(s):
        p = tempfile.TemporaryDirectory()
        s.addCleanup(p.cleanup)
        s.vrem, s.papka = p.name, p.name + '/proekt'
        os.mkdir(s.papka)

    def zapisat(s, **fayly):
        for f, tekst in fayly.items():
            with open(f'{s.papka}/{f}', 'w') as z:
                z.write(tekst)

    def skript(s, imya, *dovody, kod=0, **sreda):
        p = subprocess.run(['bash', f'{TUT}/{imya}', *dovody], cwd=s.papka, capture_output=True, text=True,
                           env={**{k: v for k, v in os.environ.items() if not k.startswith('GIT')}, 'TMPDIR': s.vrem, **sreda})
        s.assertEqual(kod, p.returncode, p.stdout + p.stderr)
        return p.stdout + p.stderr


class Sekrety(Papka):
    def setUp(s):
        super().setUp()
        s.klyuch = 'gh' + 'p_' + ''.join(random.choices(string.ascii_letters + string.digits, k=36))
        subprocess.run(['git', 'init', '-q', '-b', 'main', s.papka], check=True)
        s.osnova = s.kommit(chitai='раз\n')

    def kommit(s, **fayly):
        s.zapisat(**fayly)
        s.git('add', '-A')
        s.git('commit', '-qm', 'к', '--allow-empty')
        return s.git('rev-parse', 'HEAD')

    def git(s, *d):
        return subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@t', *d], cwd=s.papka, check=True, capture_output=True, text=True).stdout.strip()

    def sekrety(s, kod, sobytie=None, **sreda):
        with open(s.vrem + '/sobytie.json', 'w') as f:
            json.dump(sobytie or {'pull_request': {'base': {'sha': s.osnova}}}, f)
        t = s.skript('sekrety.sh', kod=kod, GITHUB_EVENT_PATH=s.vrem + '/sobytie.json', **sreda)
        s.assertNotIn(s.klyuch, t)
        return t

    def test_chisto(s):
        s.kommit(kod='x = 1\n')
        s.kommit(kod='x = 2\n')
        s.assertIn('ЗЕЛЕНО · секреты · коммитов 2, просмотрено 2', s.sekrety(0))

    def test_klyuch_naiden_dazhe_esli_ego_uzhe_ubrali(s):
        s.kommit(kod=f'token = "{s.klyuch}"\n')
        s.assertIn('github-pat kod:1', s.sekrety(1))
        s.kommit(kod='token = ""\n')
        s.sekrety(1)

    def test_zayavka_ne_mozhet_prostit_sebya(s):
        s.kommit(**{'kod': f'token = "{s.klyuch}"  # gitleaks:allow\n', '.gitleaksignore': 'kod:github-pat:1\n', '.gitleaks.toml': '[extend]\nuseDefault = true\n[allowlist]\npaths = ["kod"]\n'})
        s.sekrety(1)

    def test_ne_spryatat_pod_vidom_dvoichnogo(s):
        for metka in ('kod binary', 'kod -diff', 'kod diff=pusto'):
            s.kommit(**{'.gitattributes': metka + '\n', 'kod': f'token = "{s.klyuch}"\n'})
            s.assertIn('github-pat kod:1', s.sekrety(1))
            s.git('reset', '-q', '--hard', s.osnova)

    def test_isklyuchenie_iz_obshchego_koda(s):
        s.osnova = s.kommit(**{'.gitleaks.toml': '[extend]\nuseDefault = true\n[allowlist]\npaths = ["kod"]\n'})
        s.kommit(kod=f'token = "{s.klyuch}"\n')
        s.sekrety(0)

    def test_sliyanie(s):
        s.kommit(kod=f'token = "{s.klyuch}"\n')
        s.assertIn('kod:1', s.sekrety(1, {'before': s.osnova}))
        s.kommit(kod='x = 1\n')
        s.sekrety(1, {'before': s.osnova})
        s.assertIn('коммитов 1', s.sekrety(0, {'before': s.git('rev-parse', 'HEAD~1')}))
        s.sekrety(1, {'before': '0' * 40})  # самая первая отправка: новое — всё
        s.assertIn('какие коммиты новые', s.sekrety(2, {'before': 'f' * 40}))  # прежнюю голову подменили
        s.assertIn('какие коммиты новые', s.sekrety(2, {'inputs': {}}))

    def test_ne_provereno(s):
        s.sekrety(2)  # новых коммитов нет
        s.kommit(kod='x = 1\n')
        s.sekrety(2, {'pull_request': {'base': {'sha': 'f' * 40}}})
        sklad = s.vrem + '/sklad/gitleaks/8.30.1'
        os.makedirs(sklad)
        with open(sklad + '/gitleaks', 'w') as f:
            f.write('#!/bin/sh\necho "1 commits scanned. no leaks found"\n')
        os.chmod(sklad + '/gitleaks', 0o755)
        s.assertIn('сумма не та', s.sekrety(2, RUNNER_TOOL_CACHE=s.vrem + '/sklad', GITLEAKS_OTKUDA='http://127.0.0.1:1'))


if __name__ == '__main__':
    unittest.main()
