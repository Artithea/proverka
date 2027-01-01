import unittest

from uchebnyi import Uchebnyi, prochest


class Vypusk(Uchebnyi):
    # ── Правило 6. Три шага и выпуск ──

    def test_srazu_tolko_zadetoe(s):
        s.git('checkout', '-qb', 'pravka')
        s.zapisat({'summa': '4', 't/summa.sh': 'echo "сумма.. $(cat summa)"'})
        s.assertIn('тестов 2', s.pusk('srazu', kod=0, PROVERKA_BAZA='main'))  # summa.sh изменён, posle.sh читает summa
        s.nastroit(snizu='[sroki]\nsrazu = 2')
        s.zapisat({'t/posle.sh': 'cat summa; sleep 9'})
        s.kommit()
        s.zapisat({'summa': '4\n', 't/summa.sh': 'echo ok'})
        s.assertIn('задела ещё 1, ответить не успели', s.pusk('srazu', kod=0, PROVERKA_BAZA='HEAD'))
        s.git('checkout', '-q', '.')
        s.zapisat({'chitai.md': 'два'})
        s.pusk('srazu', kod=0, PROVERKA_BAZA='HEAD')
        s.zapisat({'sovsem-novoe': '1'})
        s.assertIn('ни один тест эту правку не заметил', s.pusk('srazu', kod=2, PROVERKA_BAZA='HEAD'))
        s.assertIn('merge-base', s.pusk('srazu', kod=2, CI=''))  # сравнить не с чем: origin/main нет

    def test_srazu_ustroistvo_proverok_ne_produkt(s):
        s.kommit({'t/drugoi.sh': 'echo proverka summa'})
        s.zapisat({'.github/workflows/summa.yml': 'x', 'proverka.toml': prochest(s.papka + '/proverka.toml') + '\n'})
        s.assertIn('не меняет ни продукта, ни тестов', s.pusk('srazu', kod=0, PROVERKA_BAZA='HEAD'))
        s.zapisat({'t/posle.sh': 'echo ok'})
        s.assertIn('тестов 1 ', s.pusk('srazu', kod=0, PROVERKA_BAZA='HEAD'))

    def test_srazu_pravlenye_idut_ranshe_zadetyh(s):
        """Задетых бывает больше, чем влезает в минуту. Об изменённом тесте ответ нужен всё равно, даже если процесс на всех один."""
        s.nastroit(snizu='[sroki]\nsrazu = 4', zamena=('komanda = "bash {}"\nsrok = 20', 'komanda = "bash vse {otchet} {vse}"'))
        s.kommit({'vse': 'o=$1; shift; echo "<x>$(for f; do bash $f; echo "<testcase classname=\'$f\'/>"; done)</x>" > $o', 't/summa.sh': ': summa; sleep 9', 't/posle.sh': 'echo ok'})
        s.zapisat({'summa': '5', 't/drugoi.sh': ': inache'})
        t = s.pusk('srazu', kod=0, PROVERKA_BAZA='HEAD')
        s.assertIn('тестов 1 ', t)
        s.assertIn('задела ещё 1, ответить не успели', t)

    def test_srazu_korotkie_pervymi(s):
        s.kommit({f't/{i}.sh': f'echo {i} | tee -a {s.vrem}/poryadok  # ' + 'x' * 50000 * i for i in (5, 1, 3)})
        s.zapisat({f't/{i}.sh': prochest(f'{s.papka}/t/{i}.sh') + '\n' for i in (5, 1, 3)})
        s.pusk('srazu', kod=0, PROVERKA_BAZA='HEAD', PROVERKA_POTOKI='1')
        s.assertEqual('1 3 5', ' '.join(prochest(s.vrem + '/poryadok').split()))

    def test_pravlenyi_test_tretego_shaga_idet_v_zayavke(s):
        for kod in (2, 1):
            s.kommit({'t/posle.sh': f'echo x; exit {kod}'})
            s.assertIn('тестов 3', s.pusk('zayavka', kod=kod, PROVERKA_BAZA='HEAD~1'))
            s.assertIn('t/posle.sh', s.pusk('itog', 'zayavka', kod=kod))
            s.pusk('mozhno', kod=kod)

    def test_vynesennyi_iz_zayavki_idet_v_nei_eshche_raz(s):
        """Иначе красный тест можно увести в третий шаг и выпустить, не дождавшись его."""
        s.git('checkout', '-qb', 'pravka')
        s.nastroit(zamena=('krome = [', 'krome = ["t/drugoi.sh", '), snizu='[[nabor]]\nimya = "унесли"\nshag = "после"\nfayly = ["t/drugoi.sh"]\nkomanda = "bash nastoyashchii {}"')
        s.kommit({'nastoyashchii': 'echo x; exit 1'})
        s.assertIn('красно: t/drugoi.sh', s.pusk('zayavka', kod=1, PROVERKA_BAZA='main'))
        s.pusk('itog', 'zayavka', kod=1)
        s.pusk('mozhno', kod=1)

    def test_podklyuchennyi_vpervye(s):
        """Тест был, но сам не шёл. Подключили к заявке — идёт сразу; к третьему шагу — после слияния: молчавших бывают сотни, в предел заявки они не помещаются."""
        def podklyuchit(**kak):
            s.nastroit(**{'zamena': ('est = ["t/*.sh"]', 'est = ["t/*.sh", "m/*.sh"]'), **kak})
            return s.kommit({'m/molchal.sh': 'echo x; exit 1'})
        nabor = '[[nabor]]\nimya = "молчал"\nshag = "%s"\nfayly = ["m/*.sh"]\nkomanda = "bash {}"'
        bylo = podklyuchit(snizu='[[otlozhen]]\nfayly = ["m/*.sh"]\ndo = 2999-01-01\nzadacha = "№ 1"\npochemu = "не подключён"')
        s.assertNotIn('впервые', s.pusk('zayavka', kod=0, PROVERKA_BAZA='HEAD~1'))
        podklyuchit(snizu=nabor % 'после')
        s.assertIn('впервые подключены, здесь не шли: 1 — m/molchal.sh', s.pusk('zayavka', kod=0, PROVERKA_BAZA=bylo))
        s.assertIn('красно: m/molchal.sh', s.pusk('posle', kod=1))
        podklyuchit(snizu=nabor % 'заявка')
        s.assertIn('красно: m/molchal.sh', s.pusk('zayavka', kod=1, PROVERKA_BAZA=bylo))
        s.git('rm', '-q', '--cached', 'proverka.toml')
        s.git('commit', '-qm', 'к')
        podklyuchit(snizu=nabor % 'после')
        s.assertNotIn('впервые', s.pusk('zayavka', kod=0, PROVERKA_BAZA='HEAD~1'))  # проект только подключают к программе — впервые здесь всё

    def test_vypusk(s):
        s.pusk('mozhno', kod=2)
        s.pusk('zayavka', kod=0)
        s.pusk('mozhno', kod=0)  # третьего шага не ждём
        s.kommit({'summa': '4', 't/summa.sh': 'echo x; exit 1'})
        s.pusk('zayavka', kod=1)
        s.assertIn('красно: t/summa.sh', s.pusk('mozhno', kod=1))

    def test_vypuskat_bez_edinogo_testa_nelzya(s):
        s.nastroit(zamena=('shag = "заявка"', 'shag = "после"'))
        s.zapisat({'proverka.toml': prochest(s.papka + '/proverka.toml').replace('"деньги" = ["t/summa*.sh"]', '').replace('["вход"', '["деньги", "вход"')})
        s.kommit()
        s.pusk('spiski', kod=0)
        s.assertIn('нет ни одного теста', s.pusk('mozhno', kod=2))

    def test_zashchitnyi_test_tretego_shaga_vypusk_zhdet(s):
        s.nastroit(zamena=('["t/summa*.sh"]', '["t/posle.sh"]'))
        s.kommit()
        s.pusk('zayavka', kod=0)
        s.assertIn('нет ответа: t/posle.sh', s.pusk('mozhno', kod=2))
        s.pusk('posle', kod=0)
        s.pusk('mozhno', kod=0)

    def test_obrezannaya_istoriya(s):
        s.pusk('zayavka', kod=0)
        s.git('clone', '-q', '--depth', '1', 'file://' + s.papka, s.vrem + '/melkaya')
        s.papka = s.vrem + '/melkaya'
        s.assertIn('история обрезана', s.pusk('mozhno', kod=2))

    def test_dva_kommita_razom(s):
        s.kommit({'t/posle.sh': 'echo x; exit 1'})
        s.kommit({'chitai.md': 'и документ следом'})
        s.pusk('zayavka', kod=0)
        s.pusk('posle', kod=1)
        s.pusk('mozhno', kod=1)

    # ── С чем сравнивать ──

    def test_zayavka_slitaya_s_obshchim_kodom(s):
        s.git('checkout', '-qb', 'pravka')
        s.kommit({'summa': '4', 't/drugoi.sh': 'echo inache'})
        s.assertIn('уже слитой', s.pusk('zayavka', kod=2, GITHUB_EVENT_NAME='pull_request'))
        s.git('checkout', '-q', 'main')
        s.kommit({'chuzhoe': '1', 't/chuzhoi.sh': 'echo ok'})
        s.git('merge', '-q', '--no-edit', 'pravka')
        t = s.pusk('zayavka', kod=0, GITHUB_EVENT_NAME='pull_request')
        s.assertIn('на прежнем коде t/drugoi.sh', t)
        s.assertNotIn('на прежнем коде t/chuzhoi.sh', t)
        s.pusk('zayavka', kod=2, PROVERKA_BAZA='net-takoi')

    def test_iz_kryuchka_git(s):
        s.pusk('spiski', kod=0, GIT_DIR='/net/takoi')

    def test_neponyatnaya_komanda(s):
        s.assertIn('ЗЕЛЕНО (код 0)', s.pusk('zelenoe', kod=2))
        s.pusk(kod=2)


if __name__ == '__main__':
    unittest.main()
