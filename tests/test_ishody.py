import os, time, unittest

from uchebnyi import Uchebnyi, prochest


class Ishody(Uchebnyi):
    # ── Три исхода ──

    def test_zeleno_krasno_ne_provereno(s):
        s.pusk('zayavka', kod=0)
        for tekst, slovo, kod in (('echo x; exit 1', 'красно: t/drugoi.sh — код 1', 1), ('echo x; exit 2', 'нет ответа: t/drugoi.sh — код 2', 2),
                                  ('true', 'ничего не напечатал', 2), ('echo x; kill -9 $$', 'оборван', 2)):
            s.kommit({'t/drugoi.sh': tekst})
            s.assertIn(slovo, s.pusk('zayavka', kod=kod))

    def test_gde_smotret_progon(s):
        s.kommit({'t/drugoi.sh': 'echo x; exit 1'})
        s.assertNotIn('/runs/', s.pusk('zayavka', kod=1, sohranit=False, GITHUB_RUN_ID=''))
        s.assertIn('код 1 · https://gh/kto/chto/actions/runs/2\n', s.pusk('zayavka', kod=1))

    def test_truba_ne_pryachet_kod(s):
        s.nastroit(zamena=('komanda = "bash {}"\nsrok', 'komanda = "bash {} | cat"\nsrok'))
        s.kommit({'t/drugoi.sh': 'echo x; exit 1'})
        s.pusk('zayavka', kod=1)

    def test_zavis_i_ostalis_processy(s):
        s.nastroit(zamena=('srok = 20', 'srok = 3'))
        s.kommit({'t/drugoi.sh': f'echo x; (sleep 4; touch {s.vrem}/zhiv) & sleep 60'})
        s.assertIn('не уложился в 3 с', s.pusk('zayavka', kod=2))
        for kak in ('TMPDIR=/', 'setsid', 'TMPDIR=/ setsid', 'PROVERKA_ZAPUSK= setsid'):  # сменил папку, ушёл из группы, ушёл и сменил одну из меток
            s.kommit({'t/drugoi.sh': f'echo x; {kak} bash -c "sleep 1 && touch {s.vrem}/zhiv" & sleep 0.3'})
            s.pusk('zayavka', kod=0)
            time.sleep(1.5)
            s.assertFalse(os.path.exists(s.vrem + '/zhiv'), kak)

    def test_propushchennoe_vidno_i_bez_otcheta(s):
        """Файл запускают сам по себе, а внутри unittest или node:test: пропустил — и код 0."""
        for slova, skolko in (('OK (skipped=1)', 1), ('ℹ skipped 2', 2), ('# todo 1', 1), ('3 skipped in 0.1s', 3), ('\033[33m1 skipped\033[39m', 1), ('ℹ skipped 0, skipped=0, 0 skipped', 0), ('ℹ skipped 1, ℹ todo 12', 13)):
            s.kommit({'t/drugoi.sh': f"printf '{slova}'"})
            s.assertEqual(skolko > 0, f'пропущено {skolko}: так и надо' in s.pusk('zayavka', kod=2 if skolko else 0), slova)

    def test_propusk_kotoryi_i_dolzhen_byt(s):
        s.nastroit(zamena=('srok = 20', 'srok = 20\n[nabor.propuski]\n"t/drugoi.sh" = 2'))
        for f, skolko, kod in (('t/drugoi.sh', 2, 0), ('t/drugoi.sh', 3, 2), ('t/drugoi.sh', 1, 0), ('t/summa.sh', 1, 2)):  # разрешили двоих — не значит, что всех
            s.kommit({f: f'echo "ещё {skolko} skipped: нужен телефон"'})
            s.pusk('zayavka', kod=kod)

    def test_sosed_ostavil_posle_sebya_fayl(s):
        """Зелёное на чужом забытом файле — не зелёное: в чистой папке этот тест упадёт. Красное остаётся."""
        s.kommit({'t/drugoi.sh': 'echo 5 | tee zabyt', 't/summa.sh': 'while ! [ -s zabyt ]; do sleep 0.1; done; echo ok'})
        s.assertIn('в папке не то, что в git: ?? zabyt', s.pusk('zayavka', kod=2))
        os.remove(s.papka + '/zabyt')
        s.assertIn('готовых ответов 0', s.pusk('zayavka', kod=2))
        os.remove(s.papka + '/zabyt')
        s.kommit({'t/summa.sh': 'while ! [ -s zabyt ]; do sleep 0.1; done; echo ok; exit 1'})
        s.pusk('zayavka', kod=1)
        os.remove(s.papka + '/zabyt')
        s.assertIn('готовых ответов 1', s.pusk('zayavka', kod=1))

    def test_sreda_ne_ta(s):
        s.nastroit(sverhu='[sreda]\n"echo $VERSIYA" = "v24"\n', zamena=('zashchita_net', '#'))
        s.zapisat({'proverka.toml': 'zashchita_net = ["вход", "права", "данные", "выпуск"]\n' + prochest(s.papka + '/proverka.toml')})
        s.kommit()
        s.assertIn('среда не та', s.pusk('zayavka', kod=2, VERSIYA='v22.1'))
        s.pusk('zayavka', kod=0, VERSIYA='v24.3')
        s.pusk('mozhno', kod=0)  # выкладке своя версия не мешает: судят по машине, где шли тесты

    def test_klyuchi_testam_ne_dostayutsya(s):
        s.kommit({'t/drugoi.sh': 'echo "[$GH_TOKEN$GITHUB_TOKEN$GITHUB_OUTPUT$GIT_DIR]"; exit 1'})
        s.assertIn('   | []', s.pusk('zayavka', kod=1, GITHUB_TOKEN='klyuch', GITHUB_STEP_SUMMARY=s.vrem + '/svodka'))
        s.assertNotIn('[]', prochest(s.vrem + '/svodka'))
        s.assertNotIn('[]', s.server.fayly[-1]['dannye'])

    def test_dlinnyi_spisok_ne_zalivaet_otvet(s):
        s.kommit({f't/{i}.sh': 'echo x; exit 1' for i in range(43)})
        t = s.pusk('zayavka', kod=1)
        s.assertEqual(40, t.count('красно: '))
        s.assertIn('… и ещё 3', t)


if __name__ == '__main__':
    unittest.main()
