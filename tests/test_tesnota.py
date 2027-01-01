"""Машину делят несколько проектов: в тесноте прогон начинает меньше тестов разом, а на свободной занимает все места."""
import importlib.util, os, tempfile, time, types, unittest

from uchebnyi import PROGRAMMA


def programma():
    opis = importlib.util.spec_from_file_location('proverka', PROGRAMMA)
    m = importlib.util.module_from_spec(opis)
    opis.loader.exec_module(m)
    return m


class Tesnota(unittest.TestCase):
    def progon(s, tesno, mest, testov=100):
        """Сколько тестов шло разом: самое большее за весь прогон и под конец. Часы программы идут в десять раз быстрее."""
        m, idut, razom = programma(), [], []
        m.time = types.SimpleNamespace(monotonic=lambda: time.monotonic() * 10, sleep=time.sleep)
        m.tesno = tesno

        def test(nabor, fayly, *_):
            idut.append(1)
            razom.append(len(idut))
            time.sleep(0.02)
            idut.pop()
            return {f: {'itog': m.ZEL, 'sek': 0.02} for f in fayly}
        m.zapustit = test
        nabor = {'odin': True}
        testy = [f't{i}' for i in range(testov)]
        proekt = types.SimpleNamespace(n={'nabor': [nabor]}, testy=dict.fromkeys(testy, nabor))
        otvety = m.ochered(proekt, set(testy), '.', mest, dict.fromkeys(testy, 1), 0, '')
        s.assertEqual(set(testy), set(otvety))
        return max(razom), max(razom[-testov // 4:])

    def test_prostorno_zanimaem_vse_mesta(s):
        s.assertEqual((16, 16), s.progon(lambda: False, 16))

    def test_tesno_ostaetsya_chetyre(s):
        s.assertEqual(4, s.progon(lambda: True, 8, 400)[1])

    def test_mest_menshe_chetyreh_tesnota_ne_dobavlyaet(s):
        s.assertEqual((2, 2), s.progon(lambda: True, 2))

    def test_stalo_prostornee_mesta_vernulis(s):
        sprosili = []
        s.assertEqual(8, s.progon(lambda: sprosili.append(1) or len(sprosili) < 6, 8, 600)[1])
        s.assertGreater(len(sprosili), 9)

    def test_svobodnoe_mesto_ne_prostaivaet(s):
        def skolko(mest):
            nachalo = time.monotonic()
            s.progon(lambda: True, mest, 64)
            return time.monotonic() - nachalo
        for _ in range(3):  # пять мест в тесноте — те же четыре: очередь перед ними не должна стоить времени
            rovno, s_ocheredyu = skolko(4), skolko(5)
            if s_ocheredyu < 1.5 * rovno:
                return
        s.fail(f'64 коротких теста: {s_ocheredyu:.2f} с вместо {rovno:.2f} — место стояло пустым')

    def test_chitaem_tolko_svoi_srez(s):
        m = programma()
        with tempfile.TemporaryDirectory() as p:
            os.makedirs(p + '/ci/moi')
            for put, full in (('', 90), ('/ci', 22), ('/ci/moi', 17)):
                with open(f'{p}{put}/cpu.pressure', 'w') as f:
                    f.write(f'some avg10=99.00 avg60=1.00 avg300=1.00 total=5\nfull avg10={full}.50 avg60=0.00 avg300=0.00 total=5\n')
            for srez, zhdem in (('0::/ci/moi\n', False), ('1:name=systemd:/ci/moi\n0::/ci\n', True), ('0::/net\n', False), ('', False)):
                with open(p + '/srez', 'w') as f:
                    f.write(srez)
                s.assertIs(m.tesno(p + '/srez', p), zhdem, srez)
        s.assertIs(m.tesno('/net/takogo'), False)


if __name__ == '__main__':
    unittest.main()
