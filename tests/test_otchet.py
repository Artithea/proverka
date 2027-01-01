import json, unittest

from uchebnyi import Uchebnyi, prochest


class Otchet(Uchebnyi):
    """Кто за что ответил, видно по отчёту JUnit."""

    def test_otchet_po_sluchayam(s):
        def otchet(*sluchai):
            return f"printf '<testsuites><testsuite name=\"t/a.sh\">{''.join(sluchai)}</testsuite></testsuites>' > $1"
        horosho, ploho, mimo, sryv = '<testcase name="а"/>', '<testcase name="б"><failure/></testcase>', '<testcase name="в"><skipped/></testcase>', '<testcase name="г"><error/></testcase>'
        na_potom = '<testcase name="д"><skipped type="todo"/><failure/></testcase>'  # так node пишет todo
        s.nastroit(zamena=('komanda = "bash {}"\nsrok = 20', 'komanda = "bash {} {otchet}"\n[nabor.propuski]\n"t/summa.sh" = 1'))
        for telo, slovo, kod in ((otchet(horosho), 'ЗЕЛЕНО', 0), (otchet(horosho, ploho) + '; exit 1', 'упало 1 из 2', 1), (otchet(), 'нет ни одного его случая', 2),
                                 (otchet(horosho, sryv) + '; exit 1', 'сорвалось до проверки 1 из 2', 2), (otchet(ploho, sryv), 'упало 1 из 2', 1),
                                 (otchet(horosho, mimo), 'пропущено 1 из 2', 2), (otchet(horosho, na_potom), 'пропущено 1 из 2', 2), (otchet(horosho) + '; exit 1', 'красно: t/drugoi.sh — случаи прошли, а команда вернула код 1', 1),
                                 (otchet(horosho) + '; exit 3', 'команда вернула код 3', 2), ('true', 'нет ни одного его случая', 2)):
            s.kommit({'t/drugoi.sh': telo, 't/summa.sh': otchet(horosho, mimo)})
            s.assertIn(slovo, s.pusk('zayavka', kod=kod))

    def test_node_schitaet_sluchaem_sam_fayl(s):
        """Тестов в файле нет или он вышел раньше них, а node пишет: один случай, прошёл, код 0."""
        s.nastroit(zamena=('komanda = "bash {}"\nsrok = 20', 'komanda = "bash {} {otchet}"'))
        sam, svoi = '<testcase name="t/drugoi.sh" classname="test"%s', '<testcase name="а" classname="test"/>'
        for sluchai, slovo, kod in ((sam % '/>', 'нет ни одного его случая', 2), (sam.replace('.sh', '.js') % '/>', 'нет ни одного его случая', 2), (svoi + sam % '/>', 'ЗЕЛЕНО', 0), (sam.replace('t/drugoi.sh', 'GET /drugoi') % '/>', 'ЗЕЛЕНО', 0),
                                   (svoi + sam % '><failure/></testcase>', 'упало 1 из 2', 1)):
            s.kommit({f't/{x}.sh': f"echo '<x>{t}</x>' > $1" for x, t in (('summa', svoi), ('drugoi', sluchai))})
            s.assertIn(slovo, s.pusk('zayavka', kod=kod))

    def test_odin_process_na_nabor(s):
        def obshchii(*sluchai):
            s.kommit({'obshchii': 'echo "дали: ${@:2}"; printf "<x>' + ''.join(f"<testcase classname='{f}' time='1.5'>{x}</testcase>" for f, x in sluchai) + '</x>" > $1'})
        s.nastroit(zamena=('komanda = "bash {}"\nsrok = 20', 'komanda = "bash obshchii {otchet} {vse}"'))
        obshchii(('t/summa.sh', ''), ('t/drugoi.sh', ''))
        s.assertIn('шли 2', s.pusk('zayavka', kod=0))
        obshchii(('t/summa.sh', ''))
        s.assertIn('нет ответа: t/drugoi.sh', s.pusk('zayavka', kod=2))
        t = s.pusk('zayavka', kod=2)  # в очереди он один, а отчёт опять о соседе
        s.assertIn('нет ответа: t/drugoi.sh', t)
        s.assertIn('| дали: t/drugoi.sh\n', t)
        obshchii(('t/summa.sh', ''), ('t/drugoi.sh', '<failure/>'))
        s.assertNotIn('красно: t/summa.sh', s.pusk('zayavka', kod=1))
        obshchii(('t/summa.sh', ''), ('t/drugoi.sh', ''), ('t/neizvestnyi.sh', '<failure/>'))
        s.assertIn('упало то, чего от него не ждали', s.pusk('zayavka', kod=2))
        s.kommit({'obshchii': prochest(s.papka + '/obshchii').replace('<failure/>', '') + '; exit 1'})
        s.assertEqual(2, s.pusk('zayavka', kod=2).count('— случаи прошли, а команда вернула код 1'))  # кто из них виноват, не видно

    def test_chei_sluchai(s):
        """Имена в отчёте бывают полными, от своей папки и без неё. Угадывать нельзя: двое подходят — ничей."""
        s.nastroit(zamena=('komanda = "bash {}"\nsrok = 20', 'komanda = "cp otchet.xml {otchet} # {vse}"'))
        s.zapisat({'proverka.toml': prochest(s.papka + '/proverka.toml').replace('["t/*.sh"]', '["**/t/*.sh"]'), 'a/t/summa.sh': ''})
        for sluchai, kod, est, netu in (
                (('t/summa.sh', 'a/t/summa.sh!', 't/drugoi.sh'), 1, 'красно: a/t/summa.sh', ': t/summa.sh'),
                ((s.papka + '/a/t/summa.sh', 't.summa.Klass', 'drugoi.sh'), 2, 'нет ответа: t/summa.sh', ': a/t/summa.sh'),
                ((s.papka + '/a/t/summa.sh', 't/summa.sh', 'drugoi.sh'), 0, 'ЗЕЛЕНО', 'нет ответа:'),
                (('summa.sh', 't/summa.sh', 't/drugoi.sh'), 2, 'нет ответа: a/t/summa.sh', ': t/summa.sh'),
                (('b/t/summa.sh!', 't/summa.sh', 'a/t/summa.sh', 't/drugoi.sh'), 2, 'упало то, чего от него не ждали', 'красно:')):
            s.kommit({'otchet.xml': '<x>' + ''.join(f"<testcase classname='{x.strip('!')}'>{'<failure/>' if '!' in x else ''}</testcase>" for x in sluchai) + '</x>'})
            t = s.pusk('zayavka', kod=kod)
            s.assertIn(est, t)
            s.assertNotIn(netu, t)

    def test_gde_ishchut_imya(s):
        """pytest пишет имя с точками, а у унаследованного случая ещё и чужой file; node — полный путь в file; другие — только имя набора."""
        s.nastroit(zamena=('komanda = "bash {}"\nsrok = 20', 'komanda = "cp otchet.xml {otchet} # {vse}"'))
        s.zapisat({'proverka.toml': prochest(s.papka + '/proverka.toml').replace('["t/*.sh"]', '["t/*.sh", "a/*.py"]'), 'a/test_odin.py': '', 'a/test_dva.py': ''})
        sluchai = ("classname='a.test_odin.Klass' file='a/test_dva.py'", "classname='' name='a.test_dva'", f"classname='test' file='{s.papka}/t/summa.sh'")
        s.kommit({'otchet.xml': '<x>' + ''.join(f'<testcase {x}/>' for x in sluchai) + "<testsuite name='t/drugoi.sh'><testcase name='раз'/></testsuite></x>"})
        s.assertIn('шли 4', s.pusk('zayavka', kod=0))

    def test_u_kazhdogo_svoi_slova_ob_oshibke(s):
        """Процесс один на многих, и хвост его журнала — о ком-то одном. Что упало у каждого, видно из отчёта."""
        s.nastroit(zamena=('komanda = "bash {}"\nsrok = 20', 'komanda = "cp otchet.xml {otchet}; echo хвост; exit 1 # {vse}"'))
        s.kommit({'otchet.xml': '<x>' + ''.join(f"<testcase classname='t/{f}.sh' name='{f} считает'><{x} message='{m}'>строка 7</{x}></testcase>"
                                                for f, x, m in (('summa', 'failure', 'ждали 4, вышло 5'), ('drugoi', 'error', 'база не поднялась'))) + '</x>'})
        t = s.pusk('zayavka', kod=1, GITHUB_STEP_SUMMARY=s.vrem + '/svodka')
        for f, m in (('summa', 'ждали 4, вышло 5'), ('drugoi', 'база не поднялась')):
            s.assertIn(f'── t/{f}.sh\n   | {f} считает: {m}\n   | строка 7', t)
            s.assertNotIn(m, prochest(s.vrem + '/svodka') + s.server.fayly[-1]['dannye'])

    def test_odin_process_gonit_tolko_teh_kogo_zhdut(s):
        """Третий шаг — один процесс на набор. Поправили одного — в заявке идёт он один; красный сосед держит выпуск, а не заявку."""
        s.zapisat({'vse': 'o=$1; shift; for f; do case $f in *karta) x="<failure message=\'дали: $*\'/>";; *) x=;; esac; r="$r<testcase classname=\'$f\'>$x</testcase>"; done; echo "дали: $*"; echo "<x>$r</x>" > $o; exit 1',
                   'web/karta': '', 'web/kassa': ''})
        s.nastroit(snizu='[[nabor]]\nimya = "экраны"\nshag = "после"\nfayly = ["web/*"]\nkomanda = "bash vse {otchet} {vse} || [ $? = 1 ]"\n')
        s.kommit()
        s.kommit({'web/kassa': 'правка'})
        s.assertIn('шли 3', s.pusk('zayavka', kod=0, PROVERKA_BAZA='HEAD~1'))
        s.assertEqual({'t/summa.sh', 't/drugoi.sh', 'web/kassa'}, set(json.loads(s.server.fayly[-1]['dannye'])))
        t = s.pusk('posle', kod=1)
        s.assertIn(': дали: web/karta\n', t)
        s.assertIn('красно: web/karta', s.pusk('mozhno', kod=1))

    def test_chto_imenno_propushcheno(s):
        s.nastroit(zamena=('komanda = "bash {}"\nsrok = 20', 'komanda = "bash {} {otchet}"'))
        s.kommit({f't/{x}.sh': "echo '<x><testcase name=\"вход по ссылке\"><skipped message=\"нет базы\">путь</skipped></testcase><testcase name=\"б\"/></x>' > $1" for x in ('summa', 'drugoi')})
        s.assertIn('пропущен: вход по ссылке: нет базы\n', s.pusk('zayavka', kod=2))

    def test_odin_zhurnal_pechatayut_odin_raz(s):
        s.nastroit(zamena=('komanda = "bash {}"\nsrok = 20', 'komanda = "echo общая беда; false # {otchet} {vse}"'))
        s.kommit()
        t = s.pusk('zayavka', kod=2)
        s.assertEqual((1, 1), (t.count('| общая беда'), t.count('| то же самое')))


if __name__ == '__main__':
    unittest.main()
