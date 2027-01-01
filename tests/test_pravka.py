import glob, json, os, shutil, subprocess, unittest

from uchebnyi import PROGRAMMA, Uchebnyi, prochest


class Pravka(Uchebnyi):
    # ── Правило 2. Тест доказал, что видит поломку ──

    def test_pravlenyi_test_na_prezhnem_kode(s):
        s.git('checkout', '-qb', 'pravka')
        s.nastroit(sverhu='po_tekstu = ["t/slova.sh"]')
        s.kommit({'summa': '5\n', 'modul': '', 't/summa.sh': 'echo "$(cat summa)"; [ "$(cat summa)" = 5 ]', 't/novyi.sh': 'echo ok', 't/s-moduliem.sh': 'cat modul || exit 1; echo ok',
                  't/slova.sh': 'grep 5 summa', 't/krasnyi.sh': 'echo x; exit 1'})
        for _ in range(2):  # на повторе ответы готовы, а доказательство по-прежнему в отчёте
            t = s.pusk('zayavka', kod=1, PROVERKA_BAZA='main')
            s.assertIn('на прежнем коде t/summa.sh: красный, как и надо', t)
            s.assertIn('на прежнем коде t/novyi.sh: зелёный — проверяет то, что и так работало', t)
            s.assertIn('на прежнем коде t/s-moduliem.sh: не запустился', t)
            s.assertIn('на прежнем коде t/slova.sh: ищет слова в исходнике', t)
            s.assertNotIn('на прежнем коде t/krasnyi.sh', t)  # красный и на новом: прежний код тут ни при чём
            s.assertIn('защитный тест в правке (деньги): t/summa.sh', t)
        s.assertEqual(1, len(s.git('worktree', 'list').splitlines()))

    def test_ssylka_na_meste_testa_ne_uvodit_zapis_naruzhu(s):
        s.zapisat({'../chuzhoe.sh': 'чужое'})
        os.symlink(s.vrem + '/chuzhoe.sh', s.papka + '/t/ssylka.sh')
        s.kommit()
        s.git('checkout', '-qb', 'pravka')
        os.remove(s.papka + '/t/ssylka.sh')
        s.kommit({'t/ssylka.sh': 'echo ok', 'summa': '4'})
        s.pusk('zayavka', kod=0, PROVERKA_BAZA='main')
        s.assertEqual('чужое', prochest(s.vrem + '/chuzhoe.sh'))

    def test_pravka_bez_testa(s):
        for fayl, est in (('eshche', True), ('.github/workflows/p.yml', False), ('proverka.toml', False), ('chitai.md', False)):
            s.kommit({fayl: prochest(s.papka + '/' + fayl) + '\n' if os.path.exists(s.papka + '/' + fayl) else '1'})
            s.assertEqual(est, 'в правке нет теста' in s.pusk('zayavka', kod=0, PROVERKA_BAZA='HEAD~1'), fayl)
        s.kommit({'web/zabyt.test.ts': ''})  # тест, который не внесли ни в один набор, — не продукт
        s.assertNotIn('в правке нет теста', s.pusk('zayavka', kod=2, PROVERKA_BAZA='HEAD~1'))

    def test_novyi_test_popal_v_tretii_shag(s):
        """Здесь он прошёл, а дальше пойдёт только после слияния. Часть защитного теста так и теряют."""
        s.kommit({'t/posle-novyi.sh': 'echo ok'})
        s.assertIn('новый тест, дальше пойдёт только после слияния: t/posle-novyi.sh', s.pusk('zayavka', kod=0, PROVERKA_BAZA='HEAD~1'))
        s.kommit({'t/posle-novyi.sh': 'echo inache', 't/zdes.sh': 'echo ok'})
        s.assertNotIn('новый тест', s.pusk('zayavka', kod=0, PROVERKA_BAZA='HEAD~1'))

    def test_sama_programma_ne_pravka(s):
        """На сервере проверок программа лежит внутри проекта отдельным хранилищем."""
        subprocess.run(['git', 'init', '-q', s.papka + '/.proverka'], check=True)
        shutil.copy(PROGRAMMA, s.papka + '/.proverka/proverka.py')
        for fayl, slovo in (('chitai.md', 'в правке нет теста'), ('t/drugoi.sh', 'на прежнем коде')):
            s.zapisat({fayl: 'echo inache'})
            s.git('commit', '-qam', 'к')
            s.assertNotIn(slovo, s.pusk('zayavka', kod=0, PROVERKA_BAZA='HEAD~1', programma=s.papka + '/.proverka/proverka.py'))

    def test_kopiya_prezhnego_koda_ne_ubralas(s):
        """Тест оставил в ней папку, которую не удалить. Ответы заявки от этого не пропадают."""
        s.kommit({'.gitignore': 'zapert\n'})
        s.kommit({'summa': '4', 't/drugoi.sh': 'mkdir -p zapert; touch zapert/f; chmod 555 zapert; echo ok'})
        s.addCleanup(subprocess.run, ['chmod', '-R', 'u+w', s.vrem])
        s.assertIn('на прежнем коде t/drugoi.sh', s.pusk('zayavka', kod=0, PROVERKA_BAZA='HEAD~1'))

    # ── Правило 4. Тест короткий; все разом, долгие первыми ──

    def test_dolgie_pervymi(s):
        s.kommit({f't/{i}.sh': f'echo {i} | tee -a {s.vrem}/poryadok' for i in (1, 3, 5)})
        s.pusk('zayavka', sohranit=False)
        pamyat, = glob.glob(s.vrem + '/pamyat/proverka/*.json')
        vremya = json.loads(prochest(pamyat))
        s.assertEqual({'t/1.sh', 't/3.sh', 't/5.sh', 't/drugoi.sh', 't/summa.sh'}, set(vremya))
        with open(pamyat, 'w') as f:
            json.dump({**vremya, 't/1.sh': 100, 't/3.sh': 300, 't/5.sh': 500}, f)
        os.remove(s.vrem + '/poryadok')
        s.pusk('zayavka', sohranit=False, PROVERKA_POTOKI='1')
        s.assertEqual('5 3 1', ' '.join(prochest(s.vrem + '/poryadok').split()))

    def test_vse_razom(s):
        zhdat = 'touch {0}/{1}; for _ in $(seq 150); do [ -e {0}/{2} ] && echo ok && exit; sleep 0.1; done; exit 1'  # каждый ждёт соседа
        s.kommit({f't/{ya}.sh': zhdat.format(s.vrem, ya, on) for ya, on in ('ab', 'bv', 'va')})
        s.pusk('zayavka', kod=0, PROVERKA_POTOKI='3')

    def test_novyi_dolgii_fail_ne_prinyat(s):
        s.nastroit(sverhu='predel_fayla = 1')
        s.kommit()
        s.kommit({'t/novyi.sh': 'echo x; sleep 1.2'})
        s.assertRegex(s.pusk('zayavka', kod=2, PROVERKA_BAZA='HEAD~1'), r'новый файл идёт \d+ с, предел 1: раздели')
        s.kommit({'t/novyi.sh': f'echo x; [ -e {s.vrem}/svobodno ] || sleep 1.2'})
        s.pusk('zayavka', kod=2, PROVERKA_BAZA='HEAD~2')
        open(s.vrem + '/svobodno', 'w').close()  # машину тормозили соседи: это не ошибка продукта, повтор засчитан
        s.pusk('zayavka', kod=0, PROVERKA_BAZA='HEAD~2')

    def test_pereimenovannyi_dolgii_ne_novyi(s):
        s.nastroit(sverhu='predel_fayla = 1')
        s.kommit({'t/dolgii.sh': 'echo давно такой; sleep 1.2'})
        s.git('mv', 't/dolgii.sh', 't/drugoe-imya.sh')
        s.kommit()
        s.pusk('zayavka', kod=0, PROVERKA_BAZA='HEAD~1')

    def test_pereimenovali_produkt(s):
        """Прежнее имя тоже правка: тест, который его зовёт, обязан пойти сразу."""
        s.git('mv', 'summa', 'itogo')
        s.assertIn('красно: t/summa.sh', s.pusk('srazu', kod=1, PROVERKA_BAZA='HEAD'))


if __name__ == '__main__':
    unittest.main()
