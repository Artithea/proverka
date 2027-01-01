import unittest

from uchebnyi import STEND, Uchebnyi


class Mashiny(Uchebnyi):
    # ── Правило 6. Тесты на нескольких машинах ──

    def test_neskolko_mashin(s):
        s.nastroit(snizu=STEND % 'заявка')
        s.kommit({'t/stend.sh': 'echo ok'})
        s.assertIn('нет ответа: t/drugoi.sh — не запускался', s.pusk('itog', 'zayavka', kod=2))
        s.pusk('zayavka', kod=0)
        s.assertIn('тестов 3, ответили 2', s.pusk('itog', 'zayavka', kod=2))
        s.pusk('mozhno', kod=2)
        s.assertIn('тестов 1', s.pusk('zayavka', '--gde', 'stend', kod=0))
        s.pusk('itog', 'zayavka', kod=0)
        s.pusk('mozhno', kod=0)
        s.pusk('itog', 'posle', kod=2)

    def test_u_kazhdoi_mashiny_svoi_tretii_shag(s):
        s.nastroit(snizu=STEND % 'после')
        for summa, zdes, na_stende in (('9\n', 1, 0), ('8\n', 0, None)):  # второй раз стенд ещё не ответил
            s.kommit({'summa': summa, 't/summa.sh': 'echo ok', 't/stend.sh': 'echo ok'})
            s.pusk('zayavka', kod=0)
            s.pusk('posle', kod=zdes)
            if na_stende is not None:
                s.pusk('posle', '--gde', 'stend', kod=na_stende)
            s.pusk('mozhno', kod=zdes)
            if zdes:
                s.kommit({'eshche': '0'})
                s.pusk('zayavka', kod=0)
                s.assertIn('t/posle.sh', s.pusk('mozhno', kod=2))  # зелёный стенд не заслоняет красное соседней машины
        s.kommit({'summa': '7\n', 't/stend.sh': 'echo x; exit 1'})
        s.pusk('zayavka', kod=0)
        s.pusk('posle', '--gde', 'stend', kod=1)
        s.kommit({'eshche': '1'})
        s.pusk('zayavka', kod=0)
        s.pusk('posle', kod=0)
        s.assertIn('t/stend.sh', s.pusk('mozhno', kod=2))  # красный стенд помнят, пока он не ответит на новой версии

    def test_mashine_v_etom_shage_nechego_delat(s):
        s.nastroit(snizu=STEND % 'после')
        s.kommit({'t/stend.sh': 'echo ok'})
        s.assertIn('тестов 0', s.pusk('zayavka', '--gde', 'stend', kod=0))
        s.assertIn('ни одного теста с gde = «stand»', s.pusk('zayavka', '--gde', 'stand', kod=2))  # опечатка — не «нечего делать»
        s.pusk('itog', 'zayavka', kod=2)
        s.pusk('zayavka', kod=0)
        s.pusk('itog', 'zayavka', kod=0)
        s.nastroit(zamena=('shag = "заявка"', 'shag = "после"'))
        s.kommit()
        for dovody in (['zayavka'], ['itog', 'zayavka']):
            s.assertIn('нет ни одного теста', s.pusk(*dovody, kod=2))

    def test_krasnoe_pomnyat_i_posle_pereezda(s):
        """Упавший после слияния тест отдали другой машине. Пока он там не ответил, выпускать нельзя."""
        s.nastroit(snizu=STEND % 'заявка')
        s.kommit({'t/stend.sh': 'echo ok', 't/posle.sh': 'echo x; exit 1'})
        s.pusk('posle', kod=1)
        s.nastroit(snizu=STEND % 'заявка', zamena=('shag = "после"', 'shag = "после"\ngde = "stend"'))
        s.kommit()
        s.pusk('zayavka', kod=0)
        s.pusk('zayavka', '--gde', 'stend', kod=0)
        s.assertIn('нет ответа: t/posle.sh', s.pusk('mozhno', kod=2))
        s.pusk('posle', kod=0)  # прежняя машина ответила за остальных, а за него — ещё никто
        s.assertIn('нет ответа: t/posle.sh', s.pusk('mozhno', kod=2))
        s.pusk('posle', '--gde', 'stend', kod=1)
        s.pusk('mozhno', kod=1)
        s.kommit({'t/posle.sh': 'echo ok'})
        s.pusk('zayavka', kod=0)
        s.pusk('zayavka', '--gde', 'stend', kod=0)
        s.pusk('mozhno', kod=2)
        s.pusk('posle', '--gde', 'stend', kod=0)
        s.pusk('mozhno', kod=0)
        s.kommit({'eshche': '1'})  # и прежняя машина больше не спрашивается
        s.pusk('zayavka', kod=0)
        s.pusk('zayavka', '--gde', 'stend', kod=0)
        s.pusk('mozhno', kod=0)

    def test_zayavka_ne_otvechaet_za_krasnoe_obshchego_koda(s):
        """Поправили один документ: содержимое то же, что в общем коде, а там красный третий шаг. Он держит выпуск, но не эту заявку."""
        s.nastroit(snizu=STEND % 'заявка')
        s.kommit({'t/stend.sh': 'echo ok', 't/posle.sh': 'echo x; exit 1'})
        s.pusk('posle', kod=1)
        s.kommit({'chitai.md': 'другой документ'})
        s.pusk('zayavka', kod=0)
        s.pusk('zayavka', '--gde', 'stend', kod=0)
        s.pusk('itog', 'zayavka', kod=0)
        s.pusk('mozhno', kod=1)

    def test_itog_zayavki_verit_otvetu_posle_sliyaniya(s):
        """В заявке правленый тест третьего шага сорвался, а на том же содержимом после слияния прошёл. Ответ на содержимое один."""
        s.kommit({'t/posle.sh': f'echo x; [ -e {s.vrem}/podnyali ] || exit 7'})
        s.pusk('zayavka', kod=2, PROVERKA_BAZA='HEAD~1')
        s.pusk('itog', 'zayavka', kod=2)
        open(s.vrem + '/podnyali', 'w').close()
        s.pusk('posle', kod=0)
        s.pusk('itog', 'zayavka', kod=0)

    def test_novuyu_mashinu_ne_zhdut_so_staryh_vremen(s):
        for bylo in ('', STEND % 'заявка'):  # её не было вовсе или был, но без третьего шага
            s.nastroit(snizu='[sroki]\nmolchanie = 3000\n' + bylo)
            s.kommit({'t/stend.sh': 'echo ok'} if bylo else {}, GIT_COMMITTER_DATE='2026-01-01T00:00:00Z')
            s.pusk('posle', kod=0)
            s.nastroit(snizu='[sroki]\nmolchanie = 3000\n' + STEND % 'после')
            s.kommit({'t/stend.sh': f'echo ok {len(bylo)}'})
            s.pusk('zayavka', kod=0)
            s.pusk('mozhno', kod=0)

    def test_stend_ne_otvetil(s):
        s.nastroit(snizu=STEND % 'после')
        s.kommit({'t/stend.sh': 'echo x; exit 7'})
        s.pusk('posle', '--gde', 'stend', kod=2)
        s.pusk('posle', kod=0)
        s.kommit({'eshche': '1'})
        s.pusk('zayavka', kod=0)
        s.assertIn('нет ответа: t/stend.sh', s.pusk('mozhno', kod=2))

    def test_stend_otvetil_so_vtorogo_raza(s):
        s.nastroit(snizu=STEND % 'после')
        s.kommit({'t/stend.sh': f'echo x; [ -e {s.vrem}/podnyali ] || exit 7'})
        s.pusk('posle', '--gde', 'stend', kod=2)
        s.pusk('posle', kod=0)
        open(s.vrem + '/podnyali', 'w').close()
        s.pusk('posle', '--gde', 'stend', kod=0)
        s.kommit({'eshche': '1'})
        s.pusk('zayavka', kod=0)
        s.pusk('mozhno', kod=0)  # прежнее «нет ответа» не осталось в файле соседней машины


if __name__ == '__main__':
    unittest.main()
