from datetime import date, time

from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.test import APITestCase

from users.models import Unit
from .models import Logbook, UraianTugas


User = get_user_model()


class LogbookSearchAndUnitTransferTests(APITestCase):
    def setUp(self):
        self.unit_lama = Unit.objects.create(nama='Humas & Pengembangan')
        self.unit_baru = Unit.objects.create(nama='Humas')

        self.super_user = User.objects.create_superuser(
            username='super_lb',
            password='pw',
            email='super_lb@example.com',
            first_name='Super',
            last_name='Admin',
        )
        self.elok = User.objects.create_user(
            username='elok_test',
            password='pw',
            first_name='Nadila',
            last_name='Elok Awaliyah',
            role='karyawan',
            unit=self.unit_lama,
        )
        self.uraian = UraianTugas.objects.create(
            user=self.elok,
            deskripsi='Publikasi media sosial rumah sakit',
        )
        self.logbook = Logbook.objects.create(
            user=self.elok,
            tanggal=date(2026, 12, 9),
            jam_mulai=time(8, 0),
            jam_selesai=time(10, 0),
            uraian_tugas=self.uraian,
            nama_aktivitas='Koordinasi konten humas',
            deskripsi='Membuat materi sosialisasi layanan baru',
            durasi_kerja=120,
        )

    def test_search_logbook_single_and_multi_term_matches_uraian_deskripsi_and_user(self):
        self.client.force_authenticate(user=self.super_user)
        for q in ('elok', 'Nadila Elok', 'publikasi', 'publikasi sosialisasi'):
            res = self.client.get('/api/logbook/', {'monitoring': 'true', 'q': q})
            self.assertEqual(res.status_code, status.HTTP_200_OK, res.content)
            self.assertEqual(len(res.data), 1, f'Query {q!r} should find 1 entry')
            self.assertEqual(res.data[0]['id'], self.logbook.id)

        self.client.force_authenticate(user=self.elok)
        res_mine = self.client.get('/api/logbook/', {'mine': 'true', 'q': 'publikasi sosial'})
        self.assertEqual(res_mine.status_code, status.HTTP_200_OK, res_mine.content)
        self.assertEqual(len(res_mine.data), 1)

    def test_logbooks_follow_user_when_unit_changes(self):
        self.elok.unit = self.unit_baru
        self.elok.save(update_fields=['unit'])

        # Dari sisi pegawai bersangkutan, semua logbook tetap utuh
        self.client.force_authenticate(user=self.elok)
        res_mine = self.client.get('/api/logbook/', {'mine': 'true'})
        self.assertEqual(res_mine.status_code, status.HTTP_200_OK, res_mine.content)
        self.assertEqual(len(res_mine.data), 1)
        self.assertEqual(res_mine.data[0]['unit_id'], self.unit_baru.id)
        self.assertEqual(res_mine.data[0]['unit_nama'], 'Humas')

        # Dari sisi monitoring/laporan, pencarian nama & filter unit baru tetap menemukan logbook user tsb
        self.client.force_authenticate(user=self.super_user)
        res_mon = self.client.get(
            '/api/logbook/',
            {'monitoring': 'true', 'unit_id': self.unit_baru.id, 'q': 'elok'},
        )
        self.assertEqual(res_mon.status_code, status.HTTP_200_OK, res_mon.content)
        self.assertEqual(len(res_mon.data), 1)
        self.assertEqual(res_mon.data[0]['user_username'], 'elok_test')
