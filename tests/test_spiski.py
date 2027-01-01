import os, unittest

from uchebnyi import STEND, Uchebnyi


class Spiski(Uchebnyi):
    # ── Правило 1. Каждый тест запускается сам ──

    def test_spiski_shodyatsya(s):
        s.assertIn('в заявке 2, после слияния 1', s.pusk('spiski', kod=0))

    def test_test_bez_shaga(s):
        s.nastroit(zamena=('"t/stend*.sh"]', '"t/drugoi.sh"]'))
        s.kommit()
        for komanda in ('spiski', 'zayavka', 'mozhno'):
            s.assertIn('t/drugoi.sh: тест есть, а сам не идёт', s.pusk(komanda, kod=2))

    def test_obychnoe_imya_programma_uznaet_sama(s):
        """Забытую папку иначе не найти: в «est» её тоже забудут."""
        for f in ('a/test_odin.py', 'a/b/odin_test.py', 'web/src/dva.test.ts', 'web/tri.spec.tsx', 'web/chetyre.test.mjs', 'ops/test_pyat.sh'):
            s.zapisat({f: ''})
            s.assertIn(f + ': тест есть, а сам не идёт', s.pusk('spiski', kod=2))
            s.nastroit(snizu=f'[ne_testy]\n"{os.path.dirname(f)}/**" = "чужой код"')
            s.pusk('spiski', kod=0)
            os.remove(f'{s.papka}/{f}')
            s.assertIn('нет ни одного файла', s.pusk('spiski', kod=2))
            s.nastroit()
        s.zapisat({'a/protest_odin.py': '', 'a/test_odin.json': '', 'a/latest.ts': '', 'a/dva.test.ts.snap': ''})
        s.pusk('spiski', kod=0)

    def test_maska_ne_vyhodit_iz_papki(s):
        s.zapisat({'t/vnutri/gluboko.sh': 'echo ok'})
        s.assertIn('тестов 3:', s.pusk('spiski', kod=0))
        s.nastroit(zamena=('est = ["t/*.sh"]', 'est = ["t/**/*.sh"]'))
        s.assertIn('t/vnutri/gluboko.sh: тест есть, а сам не идёт', s.pusk('spiski', kod=2))

    def test_imya_mashiny_latinitsei(s):
        s.nastroit(snizu=(STEND % 'заявка').replace('gde = "stend"', 'gde = "Стенд 1"'))
        s.zapisat({'t/stend.sh': 'echo ok'})
        s.assertIn('gde — латиницей', s.pusk('spiski', kod=2))

    def test_test_v_dvuh_naborah(s):
        s.nastroit(zamena=('krome = ["t/posle*.sh", "t/stend*.sh"]', ''))
        s.assertIn('t/posle.sh: сразу в двух наборах', s.pusk('spiski', kod=2))

    def test_nabor_bez_faylov_i_bez_otcheta(s):
        s.nastroit(snizu='[[nabor]]\nimya = "пусто"\nshag = "заявка"\nfayly = ["net/*"]\nkomanda = "bash {}"')
        s.assertIn('набор «пусто»: нужны шаг', s.pusk('spiski', kod=2))
        s.nastroit(zamena=('bash {}"\nsrok', 'cat {vse}"\nsrok'))
        s.assertIn('набор «быстрые»: нужен {otchet}', s.pusk('spiski', kod=2))
        s.nastroit(zamena=('bash {}"\nsrok', 'prognat {otchet}"\nsrok'))  # из-за одного файла пошли бы все
        s.assertIn('набор «быстрые»: назови в команде {} или {vse}', s.pusk('spiski', kod=2))
        s.nastroit(zamena=('["t/posle*.sh"]\nkomanda = "bash {}"', '["t/posle*.sh"]\nkomanda = "bash t/posle.sh"'))  # и когда файл один: команда могла захватить соседа
        s.assertIn('назови в команде {} или {vse}', s.pusk('spiski', kod=2))

    def test_zapuskatel_bez_otcheta(s):
        """Пропустил случай или не нашёл ни одного — и всё равно код 0. Видно это только в отчёте."""
        for komanda, kod in (('node --import tsx --test {}', 2), ('npx tsx --test {}', 2), ('python3 -m pytest -q {}', 2), ('python3 -m unittest {}', 2), ('npx vitest run {}', 2),
                             ('npx playwright test {}', 2), ('npx vitest run --outputFile={otchet} {}', 0), ('node {}', 0), ('python3 {} --test', 0)):
            s.nastroit(zamena=('bash {}"\nsrok', komanda + '"\nsrok'))
            s.assertEqual(kod == 2, 'нужен {otchet}' in s.pusk('spiski', kod=kod), komanda)

    def test_playwright_bez_zapreta_only(s):
        """Забыл убрать test.only после отладки — остальные случаи молчат, в отчёте их нет, и закрытый выпуск открылся бы."""
        for flag, kod in (('', 2), (' --forbid-only', 0)):
            s.nastroit(zamena=('bash {}"\nsrok', f'npx playwright test{flag} --reporter=junit {{otchet}} {{}}"\nsrok'))
            s.assertEqual(kod == 2, 'добавь --forbid-only' in s.pusk('spiski', kod=kod))

    def test_maska_bez_faylov(s):
        """Опечатка в маске иначе молчит: тестов будто бы нет, а защиту держат остальные."""
        for bylo, stalo in (('est = [', 'est = ["web/*.{ts,js}", '), ('"деньги" = [', '"деньги" = ["t/suma.sh", ')):
            s.nastroit(zamena=(bylo, stalo))
            s.assertIn(f'под маской «{stalo.split(chr(34))[-2]}» нет ни одного файла', s.pusk('spiski', kod=2))

    def test_net_nastroek(s):
        os.remove(s.papka + '/proverka.toml')
        s.pusk('zayavka', kod=2)

    def test_eshche_ne_idet_do_sroka(s):
        for otsrochka, kod, slovo in (('do = 2999-01-01\nzadacha = "№ 1"', 0, 'сами ещё не идут 1'), ('do = 2020-01-01\nzadacha = "№ 1"', 2, 't/drugoi.sh: тест есть, а сам не идёт'),
                                      ('do = "31.12.2999"\nzadacha = "№ 1"', 2, 'нужны живые тесты, день'), ('do = 2999-01-01', 2, 'задача и причина')):
            s.nastroit(snizu=f'[[otlozhen]]\nfayly = ["t/drugoi.sh"]\npochemu = "нужен стенд"\n{otsrochka}', zamena=('"t/stend*.sh"]', '"t/drugoi.sh"]'))
            s.assertIn(slovo, s.pusk('spiski', kod=kod))

    def test_ubrannyi_test_nazvan(s):
        s.git('checkout', '-qb', 'pravka')
        s.git('rm', '-q', 't/drugoi.sh')
        s.nastroit(zamena=('shag = "после"', 'shag = "заявка"'))
        s.kommit()
        t = s.pusk('zayavka', kod=0, PROVERKA_BAZA='main')
        s.assertIn('больше не идёт: t/drugoi.sh (шёл в шаге «заявка»)', t)
        s.assertIn('переехал: t/posle.sh — из шага «после» в шаг «заявка»', t)

    def test_zashchitnyi_test_ubrali_vmeste_so_strokoi_o_nem(s):
        s.nastroit(zamena=('["t/summa*.sh"]', '["t/summa*.sh", "t/drugoi.sh", "t/slova.sh"]'), sverhu='po_tekstu = ["t/slova.sh"]')
        s.kommit({'t/slova.sh': 'grep 4 summa'})
        s.git('checkout', '-qb', 'pravka')
        s.kommit({'eshche': '1'})
        s.assertNotIn('больше не держит', s.pusk('zayavka', kod=0, PROVERKA_BAZA='main'))  # поиск слов защиты и не держал
        s.git('rm', '-q', 't/drugoi.sh')
        s.nastroit(sverhu='po_tekstu = ["t/slova.sh"]')
        s.kommit()
        s.assertIn('защиту «деньги» больше не держит: t/drugoi.sh', s.pusk('zayavka', kod=0, PROVERKA_BAZA='main'))

    # ── Правило 3. Защитные тесты ──

    def test_zashchita_nazvana_i_derzhitsya(s):
        s.nastroit(sverhu='po_tekstu = ["t/summa.sh"]')
        s.assertIn('защита «деньги»: её не держит ни один тест', s.pusk('spiski', kod=2))
        s.nastroit(zamena=('"вход", ', ''))
        s.assertIn('защита «вход»: назови тесты', s.pusk('spiski', kod=2))

    def test_zashchitu_snyali_v_zayavke(s):
        s.git('checkout', '-qb', 'pravka')
        s.nastroit(zamena=('["t/summa*.sh"]', '["t/drugoi.sh"]'))
        s.kommit()
        s.assertIn('защиту «деньги» больше не держит: t/summa.sh', s.pusk('zayavka', kod=0, PROVERKA_BAZA='main'))


if __name__ == '__main__':
    unittest.main()
