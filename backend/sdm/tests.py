from django.test import SimpleTestCase, TestCase
from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework.test import APIClient
from rest_framework import status
from datetime import time, date
from sdm.models import IzinKeluar, IzinKeluarLog
from users.models import Unit

User = get_user_model()


class SdmIzinKeluarTestCase(TestCase):
    def setUp(self):
        self.unit = Unit.objects.create(nama='IT Center')
        self.user_karyawan = User.objects.create_user(
            username='karyawan1',
            password='password123',
            first_name='Karyawan',
            last_name='Satu',
            role='karyawan',
            unit=self.unit,
            is_sdm=False
        )
        self.user_sdm = User.objects.create_user(
            username='sdm_staff',
            password='password123',
            first_name='Staff',
            last_name='SDM',
            role='karyawan',
            unit=self.unit,
            is_sdm=True
        )
        self.user_lain = User.objects.create_user(
            username='karyawan2',
            password='password123',
            first_name='Karyawan',
            last_name='Dua',
            role='karyawan',
            unit=self.unit,
            is_sdm=False
        )
        self.client = APIClient()

    def test_create_izin_and_adjustment_and_return(self):
        # 1. Karyawan login & create izin
        self.client.force_authenticate(user=self.user_karyawan)
        payload = {
            'tanggal': str(date.today()),
            'kategori': 'dinas',
            'keperluan': 'Mengantar berkas dinas ke Dinkes',
            'jam_keluar': '09:00',
            'jam_kembali': '11:00',
        }
        res = self.client.post('/api/sdm/izin-keluar/', payload, format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        izin_id = res.data['id']

        izin = IzinKeluar.objects.get(id=izin_id)
        self.assertEqual(izin.status, 'berjalan')
        self.assertEqual(str(izin.jam_keluar_awal)[:5], '09:00')
        self.assertEqual(str(izin.jam_kembali_awal)[:5], '11:00')
        self.assertEqual(izin.is_adjusted, False)

        # 2. Sesuaikan jam karena macet
        adjust_payload = {
            'jam_kembali': '12:30',
            'alasan_penyesuaian': 'Macet total di simpang jalan'
        }
        res_adj = self.client.post(f'/api/sdm/izin-keluar/{izin_id}/sesuaikan-jam/', adjust_payload, format='json')
        self.assertEqual(res_adj.status_code, status.HTTP_200_OK)

        izin.refresh_from_db()
        self.assertEqual(izin.is_adjusted, True)
        self.assertEqual(str(izin.jam_kembali)[:5], '12:30')
        # Waktu awal tetap terjaga
        self.assertEqual(str(izin.jam_kembali_awal)[:5], '11:00')

        # Cek log jejak audit
        self.assertEqual(izin.logs.count(), 1)
        log = izin.logs.first()
        self.assertEqual(str(log.jam_kembali_sebelum)[:5], '11:00')
        self.assertEqual(str(log.jam_kembali_sesudah)[:5], '12:30')
        self.assertEqual(log.alasan_penyesuaian, 'Macet total di simpang jalan')
        self.assertEqual(log.created_by, self.user_karyawan)

        # 3. Konfirmasi Kembali
        return_payload = {
            'jam_kembali_aktual': '12:25',
            'catatan_kembali': 'Urusan selesai tepat waktu setelah macet'
        }
        res_ret = self.client.post(f'/api/sdm/izin-keluar/{izin_id}/konfirmasi-kembali/', return_payload, format='json')
        self.assertEqual(res_ret.status_code, status.HTTP_200_OK)

        izin.refresh_from_db()
        self.assertEqual(izin.status, 'selesai')
        self.assertEqual(str(izin.jam_kembali_aktual)[:5], '12:25')

    def test_permission_and_visibility(self):
        # Buat izin untuk karyawan 1
        izin1 = IzinKeluar.objects.create(
            user=self.user_karyawan,
            tanggal=date.today(),
            kategori='dinas',
            keperluan='Dinas Luar 1',
            jam_keluar_awal=time(8, 0),
            jam_kembali_awal=time(10, 0),
            jam_keluar=time(8, 0),
            jam_kembali=time(10, 0),
            status='berjalan'
        )

        # Karyawan 2 login -> tidak boleh melihat izin milik karyawan 1
        self.client.force_authenticate(user=self.user_lain)
        res_lain = self.client.get('/api/sdm/izin-keluar/')
        self.assertEqual(res_lain.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res_lain.data), 0)

        # Karyawan 2 tidak boleh export excel
        res_export_denied = self.client.get('/api/sdm/izin-keluar/export-excel/')
        self.assertEqual(res_export_denied.status_code, status.HTTP_403_FORBIDDEN)

        # Staf SDM login -> bisa melihat izin seluruh RS
        self.client.force_authenticate(user=self.user_sdm)
        res_sdm = self.client.get('/api/sdm/izin-keluar/')
        self.assertEqual(res_sdm.status_code, status.HTTP_200_OK)
        self.assertEqual(len(res_sdm.data), 1)
        self.assertEqual(res_sdm.data[0]['id'], izin1.id)

        # Staf SDM bisa export excel
        res_export_sdm = self.client.get('/api/sdm/izin-keluar/export-excel/')
        self.assertEqual(res_export_sdm.status_code, status.HTTP_200_OK)
        self.assertEqual(
            res_export_sdm['Content-Type'],
            'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )


class JadwalRebuildAndEngineTestCase(TestCase):
    def setUp(self):
        import datetime
        from django.utils import timezone
        from sdm.models import Pegawai, Shift, JadwalMaster, JadwalKoreksi, JadwalDinas, LogPresensi

        self.pegawai = Pegawai.objects.create(
            nama='Nakes Uji',
            pin='9901',
            kategori='SHIFT',
            unit_kerja='IGD'
        )
        self.shift_p, _ = Shift.objects.update_or_create(
            kelompok='UMUM',
            kode='P',
            defaults={
                'nama': 'Shift Pagi',
                'jam_masuk': time(7, 30),
                'jam_pulang': time(14, 30),
                'batas_tepat_waktu': time(7, 30, 0),
                'toleransi_terlambat_menit': 0,
                'is_libur': False,
            }
        )
        self.shift_s, _ = Shift.objects.update_or_create(
            kelompok='UMUM',
            kode='S',
            defaults={
                'nama': 'Shift Siang',
                'jam_masuk': time(14, 30),
                'jam_pulang': time(21, 30),
                'batas_tepat_waktu': time(14, 30, 0),
                'toleransi_terlambat_menit': 0,
                'is_libur': False,
            }
        )
        self.shift_p1, _ = Shift.objects.update_or_create(
            kelompok='UMUM',
            kode='P1',
            defaults={
                'nama': 'Pagi Non-Shift',
                'jam_masuk': time(8, 0),
                'jam_pulang': time(16, 0),
                'batas_tepat_waktu': time(8, 0, 59),
                'toleransi_terlambat_menit': 1,
                'is_libur': False,
            }
        )
        self.shift_p2, _ = Shift.objects.update_or_create(
            kelompok='UMUM',
            kode='P2',
            defaults={
                'nama': 'Pagi Sabtu',
                'jam_masuk': time(8, 0),
                'jam_pulang': time(13, 0),
                'batas_tepat_waktu': time(7, 59, 59),
                'toleransi_terlambat_menit': 0,
                'is_libur': False,
            }
        )
        self.shift_ps, _ = Shift.objects.update_or_create(
            kelompok='UMUM',
            kode='PS',
            defaults={
                'nama': 'Pagi-Siang',
                'jam_masuk': time(7, 0),
                'jam_pulang': time(21, 0),
                'batas_tepat_waktu': time(7, 30, 0),
                'toleransi_terlambat_menit': 0,
                'is_libur': False,
            }
        )
        self.shift_ip, _ = Shift.objects.update_or_create(
            kelompok='UMUM',
            kode='IP',
            defaults={
                'nama': 'Izin Pagi',
                'is_libur': True,
            }
        )
        self.shift_cs_p, _ = Shift.objects.update_or_create(
            kelompok='CS',
            kode='P',
            defaults={
                'nama': 'Pagi CS',
                'jam_masuk': time(7, 0),
                'jam_pulang': time(14, 0),
                'batas_tepat_waktu': time(7, 0, 0),
                'is_libur': False,
            }
        )

    def test_rebuild_master_koreksi_and_idempotency(self):
        from sdm.models import JadwalMaster, JadwalKoreksi, JadwalDinas
        from sdm.services.jadwal_service import rebuild_jadwal_final, validate_shift_for_pegawai

        tgl = date(2026, 10, 7)

        # (a) Hanya Master
        JadwalMaster.objects.create(pegawai=self.pegawai, tanggal=tgl, shift=self.shift_p)
        res1 = rebuild_jadwal_final(pegawai_ids=[self.pegawai.id], start=tgl, end=tgl)
        self.assertEqual(res1['from_master'], 1)
        jd = JadwalDinas.objects.get(pegawai=self.pegawai, tanggal=tgl)
        self.assertEqual(jd.shift, self.shift_p)
        self.assertEqual(jd.shift_master, self.shift_p)
        self.assertEqual(jd.sumber, 'master')

        # (b) Master + Koreksi -> Koreksi menang
        kor = JadwalKoreksi.objects.create(
            pegawai=self.pegawai,
            tanggal=tgl,
            shift=self.shift_s,
            jenis='tukar_shift',
            alasan='Tukar dengan rekan'
        )
        res2 = rebuild_jadwal_final(pegawai_ids=[self.pegawai.id], start=tgl, end=tgl)
        self.assertEqual(res2['from_koreksi'], 1)
        jd.refresh_from_db()
        self.assertEqual(jd.shift, self.shift_s)
        self.assertEqual(jd.shift_master, self.shift_p)
        self.assertEqual(jd.sumber, 'koreksi')
        self.assertEqual(jd.koreksi, kor)

        # (d) Idempotent (jalankan ulang tanpa perubahan -> 0 create, 0 update)
        res_idem = rebuild_jadwal_final(pegawai_ids=[self.pegawai.id], start=tgl, end=tgl)
        self.assertEqual(res_idem['created'], 0)
        self.assertEqual(res_idem['updated'], 0)

        # (c) Koreksi dihapus -> kembali ke Master
        kor.delete()
        rebuild_jadwal_final(pegawai_ids=[self.pegawai.id], start=tgl, end=tgl)
        jd.refresh_from_db()
        self.assertEqual(jd.shift, self.shift_p)
        self.assertEqual(jd.sumber, 'master')
        self.assertIsNone(jd.koreksi)

        # Validasi kelompok shift
        with self.assertRaises(ValueError):
            validate_shift_for_pegawai(self.pegawai, self.shift_cs_p)

    def test_excel_attendance_rules(self):
        import datetime
        from django.utils import timezone
        from sdm.models import JadwalDinas, LogPresensi
        from sdm.attendance_engine import calculate_attendance_record

        def make_logs(tgl, t_in, t_out):
            dt1 = timezone.make_aware(datetime.datetime.combine(tgl, t_in))
            dt2 = timezone.make_aware(datetime.datetime.combine(tgl, t_out))
            return [
                LogPresensi(pegawai=self.pegawai, pin=self.pegawai.pin, waktu=dt1, tipe_punch=0),
                LogPresensi(pegawai=self.pegawai, pin=self.pegawai.pin, waktu=dt2, tipe_punch=1),
            ]

        tgl = date(2026, 10, 8)
        # 1. P 07:30 -> tepat waktu, 07:31 -> telat 1m
        jd_p = JadwalDinas(pegawai=self.pegawai, tanggal=tgl, shift=self.shift_p)
        r_ok = calculate_attendance_record(self.pegawai, tgl, jadwal=jd_p, logs_for_pegawai=make_logs(tgl, time(7, 30), time(14, 35)))
        self.assertEqual(r_ok['status'], 'hadir')
        self.assertEqual(r_ok['menit_keterlambatan'], 0)

        r_late = calculate_attendance_record(self.pegawai, tgl, jadwal=jd_p, logs_for_pegawai=make_logs(tgl, time(7, 31), time(14, 35)))
        self.assertEqual(r_late['status'], 'terlambat')
        self.assertEqual(r_late['menit_keterlambatan'], 1)

        # 2. P1 08:00 -> tepat waktu, 08:01 -> telat 1m
        jd_p1 = JadwalDinas(pegawai=self.pegawai, tanggal=tgl, shift=self.shift_p1)
        r_p1_ok = calculate_attendance_record(self.pegawai, tgl, jadwal=jd_p1, logs_for_pegawai=make_logs(tgl, time(8, 0), time(16, 5)))
        self.assertEqual(r_p1_ok['status'], 'hadir')
        self.assertEqual(r_p1_ok['menit_keterlambatan'], 0)

        r_p1_late = calculate_attendance_record(self.pegawai, tgl, jadwal=jd_p1, logs_for_pegawai=make_logs(tgl, time(8, 1), time(16, 5)))
        self.assertEqual(r_p1_late['status'], 'terlambat')
        self.assertEqual(r_p1_late['menit_keterlambatan'], 1)

        # 3. P2 08:00 -> terlambat (tap harus < 08:00), 07:59 -> hadir
        jd_p2 = JadwalDinas(pegawai=self.pegawai, tanggal=tgl, shift=self.shift_p2)
        r_p2_ok = calculate_attendance_record(self.pegawai, tgl, jadwal=jd_p2, logs_for_pegawai=make_logs(tgl, time(7, 59), time(13, 5)))
        self.assertEqual(r_p2_ok['status'], 'hadir')
        r_p2_late = calculate_attendance_record(self.pegawai, tgl, jadwal=jd_p2, logs_for_pegawai=make_logs(tgl, time(8, 0), time(13, 5)))
        self.assertEqual(r_p2_late['status'], 'terlambat')

        # 4. PS (jam masuk 07:00, batas 07:30) -> tap 07:25 hadir, tap 07:31 telat 31m
        jd_ps = JadwalDinas(pegawai=self.pegawai, tanggal=tgl, shift=self.shift_ps)
        r_ps_ok = calculate_attendance_record(self.pegawai, tgl, jadwal=jd_ps, logs_for_pegawai=make_logs(tgl, time(7, 25), time(21, 5)))
        self.assertEqual(r_ps_ok['status'], 'hadir')
        self.assertEqual(r_ps_ok['menit_keterlambatan'], 0)
        r_ps_late = calculate_attendance_record(self.pegawai, tgl, jadwal=jd_ps, logs_for_pegawai=make_logs(tgl, time(7, 31), time(21, 5)))
        self.assertEqual(r_ps_late['status'], 'terlambat')
        self.assertEqual(r_ps_late['menit_keterlambatan'], 31)

        # 5. IP -> selalu izin ONTIME, telat 0 menit meskipun ada tap
        jd_ip = JadwalDinas(pegawai=self.pegawai, tanggal=tgl, shift=self.shift_ip)
        r_ip = calculate_attendance_record(self.pegawai, tgl, jadwal=jd_ip, logs_for_pegawai=make_logs(tgl, time(9, 15), time(14, 30)))
        self.assertEqual(r_ip['status'], 'izin')
        self.assertEqual(r_ip['menit_keterlambatan'], 0)


class BotRuntimeAutomationTestCase(SimpleTestCase):
    def setUp(self):
        self.client = APIClient()

    def tearDown(self):
        from sdm.services.automation_config import invalidate_automation_cache
        invalidate_automation_cache()

    def test_empty_sdm_token_never_falls_back_to_prod_polling(self):
        import os
        from unittest.mock import patch
        from sdm.services.automation_config import (
            get_sdm_bot_polling_token,
            get_sdm_bot_token,
            get_telegram_bot_token,
        )

        env = {
            'TELEGRAM_BOT_TOKEN': '99999:DEV_BOT_TOKEN',
            'TELEGRAM_BOT_USERNAME': 'rssams_dev_bot',
            'TELEGRAM_SDM_BOT_TOKEN': '',
        }
        with patch.dict(os.environ, env, clear=False):
            self.assertEqual(get_telegram_bot_token(), '99999:DEV_BOT_TOKEN')
            self.assertIsNone(get_sdm_bot_polling_token())
            self.assertEqual(get_sdm_bot_token(), '99999:DEV_BOT_TOKEN')

    def test_sandbox_redirect_and_missing_chat_id_guard(self):
        from unittest.mock import MagicMock, patch
        from sdm.services.telegram_service import send_telegram_message

        mock_res = MagicMock(status_code=200)
        mock_res.json.return_value = {'ok': True, 'result': {'message_id': 1}}

        with patch('sdm.services.telegram_service.get_automation_state', return_value={
            'sandbox_redirect_enabled': True,
            'sandbox_chat_id': '1396250295',
        }), patch('sdm.services.telegram_service.requests.post', return_value=mock_res) as mocked_post:
            ok, _ = send_telegram_message('8912439956', 'Halo Pak Saleh', bot_token='123:ABC')
            self.assertTrue(ok)
            sent_payload = mocked_post.call_args.kwargs['json']
            self.assertEqual(sent_payload['chat_id'], '1396250295')
            self.assertIn('[DEV SANDBOX]', sent_payload['text'])
            self.assertIn('8912439956', sent_payload['text'])

        # Jika sandbox aktif namun sandbox_chat_id kosong -> blokir agar tidak bocor ke prod
        with patch('sdm.services.telegram_service.get_automation_state', return_value={
            'sandbox_redirect_enabled': True,
            'sandbox_chat_id': '',
        }), patch('sdm.services.telegram_service.requests.post') as mocked_post:
            ok, err = send_telegram_message('8912439956', 'Tidak boleh terkirim', bot_token='123:ABC')
            self.assertFalse(ok)
            self.assertIn('diblokir', err.lower())
            mocked_post.assert_not_called()

    def test_bot_runtime_endpoint_permissions_and_presets(self):
        import os
        from types import SimpleNamespace
        from unittest.mock import MagicMock, patch

        regular_user = SimpleNamespace(
            id=99, pk=99, username='bot_staf', is_authenticated=True,
            is_superuser=False, is_sdm=False, role='karyawan',
        )
        sdm_user = SimpleNamespace(
            id=13, pk=13, username='bot_sdm', is_authenticated=True,
            is_superuser=False, is_sdm=True, role='karyawan',
        )
        super_user = SimpleNamespace(
            id=1, pk=1, username='super', is_authenticated=True,
            is_superuser=True, is_sdm=False, role='karyawan',
        )

        class FakeConfig:
            def __init__(self):
                self.pk = 1
                self.mode = 'dev'
                self.bot_polling_enabled = True
                self.auto_sync_enabled = False
                self.sandbox_redirect_enabled = True
                self.sandbox_chat_id = '1396250295'
                self.updated_by = None
                self.updated_at = None

            def save(self, update_fields=None):
                return None

        fake_cfg = FakeConfig()
        fake_qs = MagicMock()
        fake_qs.get_or_create.return_value = (fake_cfg, False)

        with patch.dict(os.environ, {'TELEGRAM_BOT_USERNAME': 'rssams_dev_bot'}, clear=False), \
             patch('sdm.models.SdmAutomationConfig.objects.select_related', return_value=fake_qs), \
             patch('sdm.models.SdmAutomationConfig.objects.get_or_create', return_value=(fake_cfg, False)):
            # Karyawan biasa & admin SDM non-superuser ditolak (khusus akun super)
            for non_super in (regular_user, sdm_user):
                self.client.force_authenticate(user=non_super)
                self.assertEqual(self.client.get('/api/sdm/mesin/bot-runtime/').status_code, status.HTTP_403_FORBIDDEN)
                self.assertEqual(
                    self.client.post('/api/sdm/mesin/bot-runtime/', {'preset': 'paused'}, format='json').status_code,
                    status.HTTP_403_FORBIDDEN,
                )

            self.client.force_authenticate(user=super_user)
            res_get = self.client.get('/api/sdm/mesin/bot-runtime/')
            self.assertEqual(res_get.status_code, status.HTTP_200_OK)
            self.assertTrue(res_get.data['can_manage'])
            self.assertEqual(res_get.data['bot_username'], 'rssams_dev_bot')

            res_paused = self.client.post('/api/sdm/mesin/bot-runtime/', {'preset': 'paused'}, format='json')
            self.assertEqual(res_paused.status_code, status.HTTP_200_OK)
            self.assertEqual(res_paused.data['mode'], 'paused')
            self.assertFalse(res_paused.data['bot_polling_enabled'])
            self.assertFalse(res_paused.data['auto_sync_enabled'])

            res_prod = self.client.post('/api/sdm/mesin/bot-runtime/', {'preset': 'prod'}, format='json')
            self.assertEqual(res_prod.status_code, status.HTTP_200_OK)
            self.assertEqual(res_prod.data['mode'], 'prod')
            self.assertFalse(res_prod.data['sandbox_redirect_enabled'])
            self.assertTrue(res_prod.data['auto_sync_enabled'])

            res_dev = self.client.post('/api/sdm/mesin/bot-runtime/', {'preset': 'dev'}, format='json')
            self.assertEqual(res_dev.status_code, status.HTTP_200_OK)
            self.assertEqual(res_dev.data['mode'], 'dev')
            self.assertTrue(res_dev.data['sandbox_redirect_enabled'])


class SdmRosterImportMasterTests(TestCase):
    def setUp(self):
        self.unit = Unit.objects.create(nama='SDM Center')
        self.user_karyawan = User.objects.create_user(
            username='roster_karyawan',
            password='password123',
            role='karyawan',
            unit=self.unit,
            is_sdm=False,
        )
        self.user_sdm = User.objects.create_user(
            username='roster_sdm',
            password='password123',
            role='karyawan',
            unit=self.unit,
            is_sdm=True,
        )

        from sdm.models import Pegawai, Shift

        self.peg1 = Pegawai.objects.create(
            nama='dr. Sadik Test',
            pin='001',
            jabatan='Direksi',
            unit_kerja='Direksi',
            kategori='NON_SHIFT',
        )
        self.peg2 = Pegawai.objects.create(
            nama='Aldyan Test',
            pin='304',
            jabatan='APOTIK',
            unit_kerja='APOTIK',
            kategori='SHIFT',
        )

        self.shift_p1 = Shift.objects.create(
            kelompok='UMUM', kode='P1', nama='Pagi Non-Shift',
            jam_masuk=time(8, 0), jam_pulang=time(16, 0), warna='#3b82f6',
        )
        self.shift_s = Shift.objects.create(
            kelompok='UMUM', kode='S', nama='Shift Siang',
            jam_masuk=time(14, 0), jam_pulang=time(21, 0), warna='#d97706',
        )
        self.shift_p = Shift.objects.create(
            kelompok='UMUM', kode='P', nama='Shift Pagi',
            jam_masuk=time(7, 30), jam_pulang=time(14, 30), warna='#10b981',
        )
        self.shift_l = Shift.objects.create(
            kelompok='UMUM', kode='L', nama='Libur',
            is_libur=True, warna='#475569',
        )
        self.shift_ct = Shift.objects.create(
            kelompok='UMUM', kode='CT', nama='Cuti',
            is_libur=True, warna='#ec4899',
        )
        self.client = APIClient()

    def _build_master_workbook_bytes(self, day1_code_peg2='P'):
        import io
        import openpyxl
        from datetime import datetime as dt, timedelta

        wb = openpyxl.Workbook()
        ws_other = wb.active
        ws_other.title = 'Sheet1'
        ws_other['A1'] = 'Catatan'

        ws = wb.create_sheet(title='MASTER')
        ws['B3'] = 'JADWAL DINAS'
        ws['B5'] = 'Bulan November 2026'

        # Row 6 header: Col B No., Col D NAMA, Col G..AK dates 1 Nov .. 1 Des (31 col rollover)
        ws.cell(row=6, column=2, value='No.')
        ws.cell(row=6, column=4, value='NAMA')
        ws.cell(row=6, column=5, value='NIK')
        ws.cell(row=6, column=6, value='JABATAN')
        start_dt = dt(2026, 11, 1)
        for offset in range(31):
            ws.cell(row=6, column=7 + offset, value=start_dt + timedelta(days=offset))

        # Row 7 hari
        ws.cell(row=7, column=7, value='Minggu')

        # Row 9 Pegawai 1 (PIN 001)
        ws.cell(row=9, column=1, value='NON SHIFT')
        ws.cell(row=9, column=2, value=1)
        ws.cell(row=9, column=3, value='001')
        ws.cell(row=9, column=4, value='dr. Sadik Test')
        ws.cell(row=9, column=6, value='Direksi')
        ws.cell(row=9, column=7, value='P1')     # 2026-11-01
        ws.cell(row=9, column=8, value='L')      # 2026-11-02
        ws.cell(row=9, column=11, value='P1')    # 2026-11-05 (akan di-override koreksi CT)
        ws.cell(row=9, column=36, value='P1')    # 2026-11-30
        ws.cell(row=9, column=37, value='P1')    # 2026-12-01 (rollover - wajib diabaikan)

        # Row 10 Pegawai 2 (PIN 304, lowercase 's' & typo 'LS')
        ws.cell(row=10, column=1, value='SHIF')
        ws.cell(row=10, column=2, value=2)
        ws.cell(row=10, column=3, value=304)
        ws.cell(row=10, column=4, value='Aldyan Test')
        ws.cell(row=10, column=6, value='APOTIK')
        ws.cell(row=10, column=7, value=day1_code_peg2)  # 2026-11-01
        ws.cell(row=10, column=8, value='s')             # 2026-11-02 lowercase
        ws.cell(row=10, column=9, value='LS')            # 2026-11-03 typo unknown
        ws.cell(row=10, column=37, value='S')            # 2026-12-01 (rollover - wajib diabaikan)

        # Row 11 Pegawai tidak terdaftar
        ws.cell(row=11, column=1, value='SHIF')
        ws.cell(row=11, column=2, value=3)
        ws.cell(row=11, column=3, value='9999')
        ws.cell(row=11, column=4, value='Pegawai Tidak Terdaftar')
        ws.cell(row=11, column=7, value='P')

        # Row 13+ footer summary table seperti di Excel asli
        ws.cell(row=13, column=4, value='Kerohanian')
        ws.cell(row=13, column=6, value='P1')
        ws.cell(row=13, column=7, value=36)
        ws.cell(row=14, column=4, value='=IF(G7="Minggu","L","P")')
        ws.cell(row=14, column=7, value='P')

        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        return buf.getvalue()

    def test_import_master_excel_permissions_dry_run_persist_and_overwrite(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from sdm.models import JadwalMaster, JadwalKoreksi, JadwalDinas

        xlsx_bytes = self._build_master_workbook_bytes(day1_code_peg2='P')

        # 1. Non-SDM ditolak (403)
        self.client.force_authenticate(user=self.user_karyawan)
        res_forbid = self.client.post(
            '/api/sdm/roster/import_master_excel/',
            {'file': SimpleUploadedFile('jadwal_nov.xlsx', xlsx_bytes), 'dry_run': 'true'},
            format='multipart',
        )
        self.assertEqual(res_forbid.status_code, status.HTTP_403_FORBIDDEN)

        # 2. Dry-run oleh SDM tidak menulis DB
        self.client.force_authenticate(user=self.user_sdm)
        res_dry = self.client.post(
            '/api/sdm/roster/import_master_excel/',
            {'file': SimpleUploadedFile('jadwal_nov.xlsx', xlsx_bytes), 'dry_run': 'true'},
            format='multipart',
        )
        self.assertEqual(res_dry.status_code, status.HTTP_200_OK)
        self.assertTrue(res_dry.data['dry_run'])
        self.assertEqual(res_dry.data['sheet_name'], 'MASTER')
        self.assertEqual(res_dry.data['bulan'], 11)
        self.assertEqual(res_dry.data['tahun'], 2026)
        self.assertEqual(res_dry.data['matched_pegawai_count'], 2)
        self.assertEqual(res_dry.data['unmatched_pegawai_count'], 1)
        self.assertEqual(res_dry.data['invalid_cells_count'], 1)
        self.assertEqual(res_dry.data['invalid_cells'][0]['kode'], 'LS')
        self.assertEqual(res_dry.data['total_valid_cells'], 6)  # 4 cells peg1 (Nov only) + 2 cells peg2 (Nov only)
        self.assertEqual(JadwalMaster.objects.count(), 0)

        # 3. Buat koreksi CT di 2026-11-05 sebelum import; harus tetap terjaga sebagai koreksi saat import
        JadwalKoreksi.objects.create(
            pegawai=self.peg1,
            tanggal=date(2026, 11, 5),
            shift=self.shift_ct,
            jenis='cuti',
            alasan='Cuti tahunan',
            created_by=self.user_sdm,
        )

        res_imp = self.client.post(
            '/api/sdm/roster/import_master_excel/',
            {'file': SimpleUploadedFile('jadwal_nov.xlsx', xlsx_bytes), 'dry_run': 'false', 'overwrite': 'true'},
            format='multipart',
        )
        self.assertEqual(res_imp.status_code, status.HTTP_200_OK)
        self.assertFalse(res_imp.data['dry_run'])
        self.assertEqual(res_imp.data['created_count'], 6)

        # Pastikan rollover 2026-12-01 tidak masuk JadwalMaster
        self.assertFalse(JadwalMaster.objects.filter(tanggal=date(2026, 12, 1)).exists())

        # Pastikan lowercase 's' terpetakan ke Shift S
        jm_peg2_d2 = JadwalMaster.objects.get(pegawai=self.peg2, tanggal=date(2026, 11, 2))
        self.assertEqual(jm_peg2_d2.shift_id, self.shift_s.id)

        # Pastikan JadwalDinas tgl 5 Nov tetap memakai koreksi CT dan shift_master P1
        jd_d5 = JadwalDinas.objects.get(pegawai=self.peg1, tanggal=date(2026, 11, 5))
        self.assertEqual(jd_d5.sumber, 'koreksi')
        self.assertEqual(jd_d5.shift_id, self.shift_ct.id)
        self.assertEqual(jd_d5.shift_master_id, self.shift_p1.id)

        # 4. Uji overwrite=false vs overwrite=true saat sel tgl 1 Nov berubah dari P -> S
        xlsx_changed = self._build_master_workbook_bytes(day1_code_peg2='S')
        res_skip = self.client.post(
            '/api/sdm/roster/import_master_excel/',
            {'file': SimpleUploadedFile('jadwal_nov_v2.xlsx', xlsx_changed), 'dry_run': 'false', 'overwrite': 'false'},
            format='multipart',
        )
        self.assertEqual(res_skip.status_code, status.HTTP_200_OK)
        self.assertEqual(res_skip.data['updated_count'], 0)
        self.assertGreaterEqual(res_skip.data['skipped_count'], 1)
        self.assertEqual(
            JadwalMaster.objects.get(pegawai=self.peg2, tanggal=date(2026, 11, 1)).shift_id,
            self.shift_p.id,
        )

        res_over = self.client.post(
            '/api/sdm/roster/import_master_excel/',
            {'file': SimpleUploadedFile('jadwal_nov_v2.xlsx', xlsx_changed), 'dry_run': 'false', 'overwrite': 'true'},
            format='multipart',
        )
        self.assertEqual(res_over.status_code, status.HTTP_200_OK)
        self.assertEqual(res_over.data['updated_count'], 1)
        self.assertEqual(
            JadwalMaster.objects.get(pegawai=self.peg2, tanggal=date(2026, 11, 1)).shift_id,
            self.shift_s.id,
        )



