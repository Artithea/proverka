"""Рядом с соседями файл идёт в разы дольше. Новый, который в общей очереди не уложился в предел, меряют ещё раз отдельно, и судит второй ответ."""
import os, unittest

from uchebnyi import Uchebnyi, prochest


class Otdelno(Uchebnyi):
    def setUp(s):
        super().setUp()
        s.nastroit(sverhu='predel_fayla = 1')
        s.kommit()

    def dvazhdy(s, imya, snachala='sleep 1.3', potom=':'):
        """Тест, который в первый раз делает одно, а во второй другое, и пишет в журнал начало и конец."""
        return f'echo "+ {imya}" >> {s.vrem}/zhurnal; if mkdir {s.vrem}/byl-{imya} 2>/dev/null; then {snachala}; else {potom}; fi; k=$?; echo "- {imya}" >> {s.vrem}/zhurnal; echo "ответ $k"; exit $k'

    def zayavka(s, fayly, kod, **sreda):
        s.kommit(fayly)
        return s.pusk('zayavka', kod=kod, PROVERKA_BAZA='HEAD~1', **{'PROVERKA_POTOKI': '16', **sreda})

    def shli(s, imya):
        return prochest(s.vrem + '/zhurnal').splitlines().count('+ ' + imya)

    def test_otdelno_ulozhilsya(s):
        """Мешает сосед: пока он идёт, новый файл долгий. Второй раз новый идёт, когда общая очередь кончилась."""
        s.nastroit(sverhu='predel_fayla = 2')
        s.kommit()
        zhdem_soseda = f'until [ -e {s.vrem}/byl-sosed ]; do sleep 0.05; done; [ -e {s.vrem}/sosed-konchil ] || sleep 2.3'
        t = s.zayavka({'t/sosed.sh': s.dvazhdy('sosed', f'sleep 2.9; touch {s.vrem}/sosed-konchil'), 't/novyi.sh': s.dvazhdy('novyi', zhdem_soseda, zhdem_soseda)}, 0)
        s.assertRegex(t, r'ЗЕЛЕНО(.*\n)+  t/novyi\.sh: в тесноте [2-9] с, отдельно [012] с\n')
        s.assertEqual(2, s.shli('novyi'))

    def test_otdelno_ne_ulozhilsya(s):
        t = s.zayavka({'t/novyi.sh': s.dvazhdy('novyi', 'sleep 3.1', 'sleep 1.1')}, 2)
        s.assertRegex(t, r'нет ответа: t/novyi\.sh — новый файл идёт [12] с, предел 1: раздели; в тесноте шёл [3-9] с')
        s.assertNotIn(' с, отдельно', t)

    def test_vtoroi_raz_krasnyi(s):
        """Это ответ теста, а не помеха: он остаётся и при повторе."""
        t = s.zayavka({'t/novyi.sh': s.dvazhdy('novyi', potom='false')}, 1)
        s.assertRegex(t, r'красно: t/novyi\.sh — в тесноте зелёный за \d+ с, отдельно: код 1 .* МИГАЕТ')
        s.assertIn('красно: t/novyi.sh', s.pusk('zayavka', kod=1, PROVERKA_BAZA='HEAD~1'))

    def test_vtoroi_raz_ne_otvetil(s):
        t = s.zayavka({'t/novyi.sh': s.dvazhdy('novyi', potom='(exit 2)')}, 2)
        s.assertRegex(t, r'нет ответа: t/novyi\.sh — в тесноте зелёный за \d+ с, отдельно: код 2')
        s.assertNotIn('МИГАЕТ', t)

    def test_na_vtoroi_raz_net_vremeni(s):
        """Срок у шага один: второй замер его не продлевает."""
        s.nastroit(sverhu='predel_fayla = 1\n[sroki]\nzayavka = 4', zamena=('zashchita_net', '#'))
        s.zapisat({'proverka.toml': 'zashchita_net = ["вход", "права", "данные", "выпуск"]\n' + prochest(s.papka + '/proverka.toml')})
        s.assertRegex(s.zayavka({'t/novyi.sh': s.dvazhdy('novyi', potom='sleep 15')}, 2), r'НЕ ПРОВЕРЕНО(.*\n)+.* отдельно: (не уложился в [1-3] с|не дошла очередь)')

    def test_staryi_bystryi_krasnyi_i_molchashchii_idut_odin_raz(s):
        s.nastroit(sverhu='predel_fayla = 2')
        s.kommit({'t/staryi.sh': s.dvazhdy('staryi', 'sleep 2.3')})
        s.zayavka({'t/staryi.sh': prochest(s.papka + '/t/staryi.sh') + ' # правка', 't/novyi.sh': s.dvazhdy('novyi', 'sleep 2.3'), 't/bystryi.sh': s.dvazhdy('bystryi', ':'), 't/krasnyi.sh': s.dvazhdy('krasnyi', 'sleep 2.3; false'),
                   't/molchit.sh': s.dvazhdy('molchit', 'sleep 2.3; (exit 2)')}, 1)
        zhdem = {'staryi': 1, 'novyi': 2, 'bystryi': 1, 'krasnyi': 1, 'molchit': 1}
        s.assertEqual(zhdem, {x: s.shli(x) for x in zhdem})

    def test_chetvert_mest_no_ne_bolshe_chetyreh(s):
        """Четверо ждут друг друга: меньше мест — не дождутся. Пятый рядом с ними — уже теснота."""
        s.nastroit(sverhu='predel_fayla = 2')
        for mest, razom in ((32, 4), (7, 1), (3, 1)):
            vstrecha = f'for _ in $(seq 60); do [ $(grep -c "+ vtoroi" {s.vrem}/zhurnal) -ge {razom} ] && break; sleep 0.05; done; sleep 0.2; [ $(grep -c "+ vtoroi" {s.vrem}/zhurnal) -ge {razom} ]'
            s.zayavka({f't/n{mest}-{i}.sh': s.dvazhdy(f'n{mest}-{i}', 'sleep 2.3', f'echo "+ vtoroi" >> {s.vrem}/zhurnal; {vstrecha}; k=$?; echo "- vtoroi" >> {s.vrem}/zhurnal; (exit $k)') for i in range(razom + 1)}, 0, PROVERKA_POTOKI=str(mest))
            idut, bolshe = 0, 0
            for x in prochest(s.vrem + '/zhurnal').splitlines():
                idut += {'+ vtoroi': 1, '- vtoroi': -1}.get(x, 0)
                bolshe = max(bolshe, idut)
            s.assertEqual(razom, bolshe, f'мест {mest}')
            os.remove(s.vrem + '/zhurnal')
            s.git('rm', '-q', 't/n*')
            s.kommit()

    def test_obshchii_zapusk_delitsya_po_faylu(s):
        """С {vse} все идут одним процессом. Отдельно — это каждый своим, но по очереди: порт или база у команды бывают одни на всех."""
        s.nastroit(sverhu='predel_fayla = 30', zamena=('komanda = "bash {}"\nsrok = 20', 'komanda = "bash obshchii {otchet} {vse}"'))
        s.kommit({'obshchii': f'mkdir {s.vrem}/zanyato || exit 3; sleep 0.2; rmdir {s.vrem}/zanyato; ' + 'o=$1; shift; (echo "<x>"; for f; do echo "<testcase classname=\'$f\' time=\'$((20 * $#))\'/>"; done; echo "</x>") > $o'})
        t = s.zayavka({'t/novyi.sh': '', 't/vtoroi.sh': ''}, 0)
        for f in ('novyi', 'vtoroi'):
            s.assertIn(f't/{f}.sh: в тесноте 80 с, отдельно 20 с', t)

    def test_vtoroi_raz_ostavil_fayl(s):
        """Папку сверяют после второго раза: зелёное на забытом файле — не зелёное."""
        s.assertIn('в папке не то, что в git: ?? zabyt', s.zayavka({'t/novyi.sh': s.dvazhdy('novyi', potom='touch zabyt')}, 2))


if __name__ == '__main__':
    unittest.main()
