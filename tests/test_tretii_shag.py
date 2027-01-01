import unittest

from uchebnyi import Uchebnyi


class TretiiShag(Uchebnyi):
    # ── Правило 6. После слияния ──

    def test_krasnyi_tretii_shag_derzhit_vypusk(s):
        s.kommit({'summa': '9\n', 't/summa.sh': 'echo ok'})
        s.pusk('zayavka', kod=0)
        s.pusk('mozhno', kod=0)
        s.pusk('posle', kod=1)
        s.assertIn('красно: t/posle.sh', s.pusk('mozhno', kod=1))
        for i in range(25):  # сколько бы правок ни прошло
            s.kommit({'eshche': str(i)})
        s.assertIn('тестов 2', s.pusk('zayavka', kod=0, PROVERKA_BAZA='HEAD~1'))  # слиянию чужое красное не мешает, и заявка на него не тратится
        s.pusk('itog', 'zayavka', kod=0)
        s.assertIn('нет ответа: t/posle.sh — после прошлого слияния не позеленел', s.pusk('mozhno', kod=2))
        s.kommit({'summa': '8\n'})
        s.pusk('zayavka', kod=0)
        s.assertIn('нет ответа: t/posle.sh', s.pusk('mozhno', kod=2))
        s.pusk('posle', kod=0)
        s.pusk('mozhno', kod=0)  # та, что чинит, выходит, как только на ней позеленело
        s.kommit({'eshche': 'починено'})
        s.pusk('zayavka', kod=0)
        s.pusk('mozhno', kod=0)  # судит последний третий шаг, а не прежние

    def test_bitye_nastroiki_v_obshchem_kode(s):
        """Две заявки добавили одну строку, git слил их без спора. Починка проходит, а красное до поломки помнят."""
        s.kommit({'t/posle.sh': 'echo x; exit 1'})
        s.pusk('posle', kod=1)
        s.nastroit(sverhu='predel_fayla = 30\npredel_fayla = 30')
        s.kommit()
        s.assertIn('proverka.toml', s.pusk('zayavka', kod=2))
        s.nastroit()
        s.kommit({'eshche': '1'})
        s.pusk('zayavka', kod=0, PROVERKA_BAZA='HEAD~1')
        s.assertIn('нет ответа: t/posle.sh', s.pusk('mozhno', kod=2))

    def test_kommity_vetki_ne_zhdut_otveta(s):
        """Третий шаг идёт после слияния. За коммиты внутри ветки никто отвечать и не должен."""
        s.nastroit(snizu='[sroki]\nmolchanie = 3000')
        s.kommit(GIT_COMMITTER_DATE='2026-01-01T00:00:00Z')
        s.pusk('posle', kod=0)
        s.git('checkout', '-qb', 'pravka')
        s.kommit({'summa': '4'}, GIT_COMMITTER_DATE='2026-01-02T00:00:00Z')
        s.git('checkout', '-q', 'main')
        s.git('merge', '-q', '--no-ff', '--no-edit', 'pravka')
        s.pusk('zayavka', kod=0)
        s.pusk('mozhno', kod=0)

    def test_tretii_shag_bez_raboty_tozhe_zakonchen(s):
        s.nastroit(snizu='[sroki]\nmolchanie = 0')
        s.kommit({'t/posle.sh': 'echo inache'})
        s.pusk('zayavka', kod=0, PROVERKA_BAZA='HEAD~1')
        s.assertIn('молчат', s.pusk('mozhno', kod=2))
        s.assertIn('шли 0', s.pusk('posle', kod=0))
        s.pusk('mozhno', kod=0)

    def test_molchashchii_tretii_shag_derzhit_vypusk(s):
        s.nastroit(snizu='[sroki]\nmolchanie = 60')
        s.kommit(GIT_COMMITTER_DATE='2026-01-01T00:00:00Z')
        s.pusk('zayavka', kod=0)
        s.assertIn('тесты после слияния молчат', s.pusk('mozhno', kod=2))
        s.pusk('posle', kod=0)
        s.pusk('mozhno', kod=0)
        s.kommit({'chitai.md': 'другой документ'}, GIT_COMMITTER_DATE='2026-01-02T00:00:00Z')
        s.pusk('mozhno', kod=0)  # содержимое то же, ответ уже есть


if __name__ == '__main__':
    unittest.main()
