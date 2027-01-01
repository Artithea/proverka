import json, os, shutil, signal, subprocess, sys, time, unittest

from uchebnyi import PROGRAMMA, Uchebnyi, prochest


class Gotovye(Uchebnyi):
    # ── Правило 5. Одно и то же проверяют один раз ──

    def test_gotovyi_otvet(s):
        s.assertIn('шли 2, готовых ответов 0', s.pusk('zayavka', kod=0))
        s.assertIn('шли 0, готовых ответов 2', s.pusk('zayavka', kod=0))
        s.assertIn('шли 1, готовых ответов 2', s.pusk('posle', kod=0))
        s.kommit({'chitai.md': 'два\n'})
        s.assertIn('шли 0, готовых ответов 3', s.pusk('posle', kod=0))
        for fayl in ('summa', 't/drugoi.sh', 't/pomoshchnik', 'proverka.toml'):  # любой файл, кроме документа
            s.kommit({fayl: prochest(s.papka + '/' + fayl) + '\n' if os.path.exists(s.papka + '/' + fayl) else '1'})
            s.assertIn('шли 2, готовых ответов 0', s.pusk('zayavka', kod=0))

    def test_github_molchit(s):
        s.pusk('zayavka', kod=0)
        s.server.sboi = [503]
        s.assertIn('готовых ответов 2', s.pusk('zayavka', kod=0))  # один сбой пережили
        s.server.sboi = [403]
        s.assertIn('прежних ответов не узнать', s.pusk('zayavka', kod=2))
        s.assertEqual(1, len(s.server.fayly))

    def test_otvet_prosrochen_ili_chuzhoi(s):
        s.pusk('zayavka', kod=0)
        s.server.fayly[0]['expired'] = True
        s.assertIn('шли 2, готовых ответов 0', s.pusk('zayavka', kod=0))
        s.server.fayly[1]['workflow_run']['head_repository_id'] = 2  # из чужой копии хранилища
        s.assertIn('шли 2, готовых ответов 0', s.pusk('zayavka', kod=0))

    def test_v_papke_ne_to_chto_v_git(s):
        s.pusk('zayavka', kod=0)
        s.zapisat({'.proverka/eshche': 'сама программа лежит здесь'})
        shutil.copy(PROGRAMMA, s.papka + '/.proverka/proverka.py')
        s.pusk('zayavka', kod=0, programma=s.papka + '/.proverka/proverka.py')
        for fayl in ('summa', 'podlozhen'):
            s.zapisat({fayl: '5'})
            for dovody in (['zayavka'], ['mozhno'], ['itog', 'zayavka']):
                s.assertIn(fayl, s.pusk(*dovody, kod=2, programma=s.papka + '/.proverka/proverka.py'))
            s.git('checkout', '-q', '.')

    # ── Правило 8. Красное чинят, а не перезапускают ──

    def test_pervoe_krasnoe_ostaetsya(s):
        s.kommit({'t/drugoi.sh': f'echo x; [ -e {s.vrem}/povezlo ]'})
        s.pusk('zayavka', kod=1)
        open(s.vrem + '/povezlo', 'w').close()
        s.assertIn('шли 0', s.pusk('zayavka', kod=1))
        s.assertIn('МИГАЕТ', s.pusk('zayavka', kod=1, GITHUB_RUN_ATTEMPT='2'))
        s.assertIn('МИГАЕТ', s.pusk('zayavka', kod=1))
        s.pusk('mozhno', kod=1)

    def test_krasnoe_iz_parallelnogo_progona(s):
        s.kommit({'t/drugoi.sh': f'echo x; [ -e {s.vrem}/povezlo ]'})
        s.pusk('zayavka', kod=1)
        krasnoe = s.server.fayly.pop()  # второй прогон первого ответа ещё не видел
        open(s.vrem + '/povezlo', 'w').close()
        s.pusk('zayavka', kod=0)
        s.server.fayly.append({**krasnoe, 'id': 1})
        s.assertIn('МИГАЕТ', s.pusk('zayavka', kod=1))
        s.server.fayly = [{**a, 'id': i} for i, a in enumerate(reversed(s.server.fayly))]
        s.assertIn('МИГАЕТ', s.pusk('zayavka', kod=1))

    def test_net_otveta_mozhno_povtorit(s):
        s.kommit({'t/drugoi.sh': f'echo x; [ -e {s.vrem}/pochinili ] || exit 7'})
        s.pusk('zayavka', kod=2)
        open(s.vrem + '/pochinili', 'w').close()
        s.assertIn('шли 1, готовых ответов 1', s.pusk('zayavka', kod=0))
        s.pusk('mozhno', kod=0)

    def test_otlozhennyi(s):
        def otlozhit(fayl, do):
            s.nastroit(snizu=f'[[otlozhen]]\nfayly = ["{fayl}"]\ndo = {do}\nzadacha = "№ 1"\npochemu = "мигает: прогоны 1 и 2"')
            s.kommit({'t/drugoi.sh': 'echo сумма не сошлась; exit 1'})
        otlozhit('t/drugoi.sh', '2999-01-01')
        vyvod = s.pusk('zayavka', kod=0)
        s.assertIn('отложен, не держит: t/drugoi.sh — до 2999-01-01, № 1 · красно: код 1', vyvod)
        s.assertIn('── t/drugoi.sh\n   | сумма не сошлась', vyvod)
        s.pusk('mozhno', kod=0)
        otlozhit('t/drugoi.sh', '2020-01-01')
        s.pusk('zayavka', kod=1)
        otlozhit('t/summa.sh', '2999-01-01')
        s.assertIn('защитный тест отложить нельзя', s.pusk('spiski', kod=2))

    def test_ostanovka(s):
        """Прогон остановили: тесты убиты, копия прежнего кода убрана, а красное, которое уже видели, сохранено."""
        s.kommit({'summa': '4', 't/summa.sh': 'echo x; exit 1', 't/drugoi.sh': f'[ -e {s.vrem}/pid ] && exit 1; echo $$ > {s.vrem}/pid; sleep 30'})
        s.nomer += 1
        p = subprocess.Popen([sys.executable, PROGRAMMA, 'zayavka'], cwd=s.papka, stdout=subprocess.PIPE, text=True, env=s.sreda({'PROVERKA_BAZA': 'HEAD~1', 'PROVERKA_POTOKI': '2'}))
        s.addCleanup(p.kill)
        konec = time.monotonic() + 15
        while not (os.path.exists(s.vrem + '/pid') and prochest(s.vrem + '/pid').strip()):
            s.assertLess(time.monotonic(), konec, 'тест так и не пошёл')
            time.sleep(0.05)
        time.sleep(0.5)
        p.send_signal(signal.SIGTERM)
        s.assertIn('нет ответа: t/drugoi.sh — прогон остановили', p.communicate(timeout=5)[0])
        s.assertEqual(1, p.returncode)
        with s.assertRaises(ProcessLookupError):
            os.kill(int(prochest(s.vrem + '/pid')), 0)
        s.assertEqual(1, len(s.git('worktree', 'list').splitlines()))
        s.sohranit()
        s.assertEqual({'t/summa.sh': 'красно', 't/drugoi.sh': 'нет ответа'}, {f: o['itog'] for f, o in json.loads(s.server.fayly[0]['dannye']).items()})


if __name__ == '__main__':
    unittest.main()
