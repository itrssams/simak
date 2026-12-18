from io import BytesIO
from datetime import date, timedelta
from decimal import Decimal
import tempfile
from PIL import Image

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from users.models import Unit
from .models import (
    AsetKelompok,
    AsetKategori,
    AsetJenis,
    AsetRuangan,
    Aset,
    AsetRiwayat,
    AsetPerbaikan,
    AsetPerbaikanLog,
    AsetPengaturan,
    AsetTeknisi,
    AsetDokumen,
    AsetPemeliharaan,
    AsetMutasi,
    AsetPeminjaman,
)


def make_test_image(name='test.png'):
    buf = BytesIO()
    img = Image.new('RGB', (10, 10), color='blue')
    img.save(buf, format='PNG')
    buf.seek(0)
    return SimpleUploadedFile(name, buf.read(), content_type='image/png')


def make_test_pdf(name='dokumen.pdf'):
    return SimpleUploadedFile(name, b'%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF', content_type='application/pdf')


TEMP_MEDIA_DIR = tempfile.mkdtemp()


@override_settings(ALLOWED_HOSTS=['*'], MEDIA_ROOT=TEMP_MEDIA_DIR)
class AsetAndPerbaikanTests(APITestCase):
    def setUp(self):
        User = get_user_model()
        self.unit = Unit.objects.create(nama='Unit Test Aset')
        self.admin = User.objects.create_user(
            username='admin_aset_test',
            password='password123',
            unit=self.unit,
            is_superuser=True,
            is_staff=True,
        )
        self.staff = User.objects.create_user(
            username='staff_unit_test',
            password='password123',
            unit=self.unit,
        )

        self.kelompok = AsetKelompok.objects.create(
            kode='TST_GOL1',
            nama='Kelompok 1 Test (4 Tahun)',
            masa_manfaat_tahun=4,
            masa_manfaat_bulan=48,
            tarif_garis_lurus=Decimal('25.00'),
        )
        self.kategori = AsetKategori.objects.create(kode='TST_AM', nama='Alkes Test')
        self.jenis = AsetJenis.objects.create(
            kategori=self.kategori,
            kode='TST_USG',
            nama='Mesin USG Test',
            kelompok_default=self.kelompok,
        )
        self.ruangan = AsetRuangan.objects.create(
            nama='Ruang Poli Test',
            lantai_gedung='Lantai 2',
        )

    def _valid_asset_payload(self, **overrides):
        payload = {
            'jenis': self.jenis.id,
            'deskripsi': 'USG 4D Doppler',
            'merk': 'Mindray',
            'spesifikasi': 'Portable 4D Probe',
            'unit': self.unit.id,
            'ruangan': self.ruangan.id,
            'lokasi_teks': 'Ruang Poli 1',
            'status_kelayakan': 'A',
            'status_aset': 'aktif',
            'status_kepemilikan': 'milik_rs',
            'bulan_perolehan': '2026-01-15',
            'harga_perolehan': '25000000',
            'rekomendasi_tindakan': 'Kalibrasi berkala setiap tahun',
            'catatan': 'Garansi distributor resmi 2 tahun',
            'foto_awal': make_test_image('awal.png'),
        }
        payload.update(overrides)
        return payload

    def _extract_list(self, data):
        return data.get('results', []) if isinstance(data, dict) else list(data)

    def test_aset_mandatory_fields_and_optional_exceptions(self):
        self.client.force_authenticate(user=self.admin)

        # Gagal jika deskripsi kosong (validasi field level) atau merk/spesifikasi/lokasi_teks kosong
        res_fail_desc = self.client.post(
            '/api/aset/aset/',
            self._valid_asset_payload(deskripsi=''),
            format='multipart',
        )
        self.assertEqual(res_fail_desc.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('deskripsi', res_fail_desc.data)

        missing_core = self._valid_asset_payload(merk='', spesifikasi='', lokasi_teks='')
        res_fail = self.client.post('/api/aset/aset/', missing_core, format='multipart')
        self.assertEqual(res_fail.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('merk', res_fail.data)
        self.assertIn('spesifikasi', res_fail.data)
        self.assertIn('lokasi_teks', res_fail.data)

        # Berhasil tanpa nomor_seri, nomor_registrasi, foto_terkini,
        # serta tanpa tanggal/harga perolehan, rekomendasi_tindakan, dan catatan
        minimal_payload = self._valid_asset_payload(
            bulan_perolehan='',
            harga_perolehan='',
            rekomendasi_tindakan='',
            catatan='',
        )
        res_min = self.client.post('/api/aset/aset/', minimal_payload, format='multipart')
        self.assertEqual(res_min.status_code, status.HTTP_201_CREATED)
        aset_min = Aset.objects.get(pk=res_min.data['id'])
        self.assertIsNone(aset_min.bulan_perolehan)
        self.assertEqual(aset_min.harga_perolehan, Decimal('0.00'))
        self.assertEqual(aset_min.status_data, 'belum_lengkap')
        self.assertEqual(aset_min.rekomendasi_tindakan, '')
        self.assertEqual(aset_min.catatan, '')

        # Berhasil dengan seluruh kolom terisi lengkap
        valid_payload = self._valid_asset_payload(deskripsi='USG 4D Lengkap')
        res_ok = self.client.post('/api/aset/aset/', valid_payload, format='multipart')
        self.assertEqual(res_ok.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_ok.data['nomor_seri'], '')
        self.assertEqual(res_ok.data['nomor_registrasi'], '')
        aset_ok = Aset.objects.get(pk=res_ok.data['id'])
        self.assertEqual(aset_ok.status_data, 'lengkap')
        self.assertEqual(aset_ok.status_verifikasi, 'terverifikasi')

    def test_aset_anti_duplikat_creation(self):
        self.client.force_authenticate(user=self.admin)

        res1 = self.client.post(
            '/api/aset/aset/',
            self._valid_asset_payload(
                nomor_seri='SN-USG-001',
                nomor_registrasi='REG-USG-001',
                kode_aset='AM.USG.0001',
            ),
            format='multipart',
        )
        self.assertEqual(res1.status_code, status.HTTP_201_CREATED)

        # Duplikat nomor seri dan nomor registrasi (termasuk tanda "-" maupun nilai sama) DIPERBOLEHKAN
        res_dup_sn = self.client.post(
            '/api/aset/aset/',
            self._valid_asset_payload(
                nomor_seri='SN-USG-001',
                nomor_registrasi='REG-USG-001',
                kode_aset='AM.USG.0002',
            ),
            format='multipart',
        )
        self.assertEqual(res_dup_sn.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_dup_sn.data['nomor_seri'], 'SN-USG-001')
        self.assertEqual(res_dup_sn.data['nomor_registrasi'], 'REG-USG-001')

        res_dash1 = self.client.post(
            '/api/aset/aset/',
            self._valid_asset_payload(nomor_seri='-', nomor_registrasi='-', deskripsi='Tensimeter 1'),
            format='multipart',
        )
        res_dash2 = self.client.post(
            '/api/aset/aset/',
            self._valid_asset_payload(nomor_seri='-', nomor_registrasi='-', deskripsi='Tensimeter 2'),
            format='multipart',
        )
        self.assertEqual(res_dash1.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_dash2.status_code, status.HTTP_201_CREATED)

        # Edit aset ke nomor_seri & nomor_registrasi yang sudah dipakai aset lain juga DIPERBOLEHKAN
        res_patch_dup = self.client.patch(
            f"/api/aset/aset/{res_dash2.data['id']}/",
            {'nomor_seri': 'SN-USG-001', 'nomor_registrasi': 'REG-USG-001'},
            format='multipart',
        )
        self.assertEqual(res_patch_dup.status_code, status.HTTP_200_OK)

        # Duplikat kode aset tetap ditolak
        res_dup_kd = self.client.post(
            '/api/aset/aset/',
            self._valid_asset_payload(nomor_seri='SN-USG-002', kode_aset='AM.USG.0001'),
            format='multipart',
        )
        self.assertEqual(res_dup_kd.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('kode_aset', res_dup_kd.data)

        # Nama + merk + unit + ruangan sama (tanpa nomor seri) DIPERBOLEHKAN untuk penginputan unit fisik identik
        res2 = self.client.post(
            '/api/aset/aset/',
            self._valid_asset_payload(deskripsi='Monitor Pasien', merk='Philips'),
            format='multipart',
        )
        self.assertEqual(res2.status_code, status.HTTP_201_CREATED)

        res_same_combo = self.client.post(
            '/api/aset/aset/',
            self._valid_asset_payload(deskripsi='Monitor Pasien', merk='Philips'),
            format='multipart',
        )
        self.assertEqual(res_same_combo.status_code, status.HTTP_201_CREATED)
        self.assertNotEqual(res2.data['kode_aset'], res_same_combo.data['kode_aset'])

    def test_perbaikan_lifecycle_locked_date_and_accurate_logs(self):
        aset = Aset.objects.create(
            kode_aset='AM.USG.0099',
            jenis=self.jenis,
            deskripsi='USG Diagnostic',
            merk='GE',
            spesifikasi='Color Doppler',
            unit=self.unit,
            ruangan=self.ruangan,
            lokasi_teks='Poli 2',
            status_kelayakan='A',
            status_aset='aktif',
            status_kepemilikan='milik_rs',
            bulan_perolehan=date(2025, 1, 1),
            harga_perolehan=Decimal('50000000'),
            kelompok=self.kelompok,
            masa_manfaat_bulan=48,
            rekomendasi_tindakan='Rutin cek probe',
            catatan='Aset aktif',
        )

        # 1. Buat laporan sebagai staff unit dengan mencoba mengirim tanggal_laporan masa lalu -> harus tetap terkunci TODAY
        self.client.force_authenticate(user=self.staff)
        yesterday = (timezone.now().date() - timedelta(days=5)).isoformat()
        create_res = self.client.post(
            '/api/aset/perbaikan/',
            {
                'aset': aset.id,
                'tanggal_laporan': yesterday,
                'tanggal_kerusakan': yesterday,
                'rincian_kerusakan': 'Layar berkedip dan tidak muncul gambar',
                'tingkat_kerusakan': 'sedang',
            },
            format='json',
        )
        self.assertEqual(create_res.status_code, status.HTTP_201_CREATED)
        tiket_id = create_res.data['id']
        self.assertEqual(create_res.data['tanggal_laporan'], timezone.now().date().isoformat())
        self.assertEqual(create_res.data['status_perbaikan'], 'belum_mulai')
        self.assertEqual(AsetPerbaikanLog.objects.filter(perbaikan_id=tiket_id).count(), 1)

        # 2. Pindah ke inspeksi tanpa teknisi -> ditolak
        self.client.force_authenticate(user=self.admin)
        fail_inspeksi = self.client.patch(
            f'/api/aset/perbaikan/{tiket_id}/',
            {'status_perbaikan': 'inspeksi', 'teknisi': ''},
            format='json',
        )
        self.assertEqual(fail_inspeksi.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('teknisi', fail_inspeksi.data)

        # Berhasil pindah ke inspeksi dengan teknisi
        ok_inspeksi = self.client.patch(
            f'/api/aset/perbaikan/{tiket_id}/',
            {'status_perbaikan': 'inspeksi', 'teknisi': 'PT Medika Servis - Budi'},
            format='json',
        )
        self.assertEqual(ok_inspeksi.status_code, status.HTTP_200_OK)
        self.assertEqual(ok_inspeksi.data['status_perbaikan'], 'inspeksi')

        # 3. Pindah ke dalam_proses tanpa tindak_lanjut -> ditolak
        fail_proses = self.client.patch(
            f'/api/aset/perbaikan/{tiket_id}/',
            {
                'status_perbaikan': 'dalam_proses',
                'hasil_inspeksi': 'Kabel probe longgar & board power lemah',
                'tindak_lanjut': '',
                'estimasi_biaya': '1500000',
            },
            format='json',
        )
        self.assertEqual(fail_proses.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('tindak_lanjut', fail_proses.data)

        # Berhasil pindah ke dalam_proses dengan hasil_inspeksi, tindak_lanjut, & estimasi_biaya
        ok_proses = self.client.patch(
            f'/api/aset/perbaikan/{tiket_id}/',
            {
                'status_perbaikan': 'dalam_proses',
                'hasil_inspeksi': 'Kabel probe longgar & board power lemah',
                'tindak_lanjut': 'Penggantian board power unit dan kalibrasi konektor probe',
                'estimasi_biaya': '1500000',
            },
            format='json',
        )
        self.assertEqual(ok_proses.status_code, status.HTTP_200_OK)

        # 4. Catat progres berkala saat dalam_proses -> pastikan log mencatat catatan baru, bukan mengulang hasil_inspeksi lama
        ok_progres = self.client.patch(
            f'/api/aset/perbaikan/{tiket_id}/',
            {
                'status_perbaikan': 'dalam_proses',
                'tindak_lanjut': 'Sparepart board power tiba dan sedang dipasang oleh teknisi',
            },
            format='json',
        )
        self.assertEqual(ok_progres.status_code, status.HTTP_200_OK)

        # 5. Finish pop-up -> isi kondisi setelah perbaikan (teks), update kelayakan, dan biaya riil
        finish_res = self.client.post(
            f'/api/aset/perbaikan/{tiket_id}/finish/',
            {
                'kondisi_ringkas': 'Menyala normal, suhu stabil dan tidak ada kebocoran',
                'status_kelayakan_baru': 'B',
                'biaya_riil': '1350000',
                'catatan_penutupan': 'Unit diuji 2 jam dan berjalan normal',
            },
            format='json',
        )
        self.assertEqual(finish_res.status_code, status.HTTP_200_OK)
        aset.refresh_from_db()
        self.assertEqual(aset.status_kelayakan, 'B')
        self.assertEqual(aset.status_aset, 'aktif')

        # 6. Verifikasi seluruh log kronologis tercatat akurat (5 log: buat, inspeksi, dalam_proses, progres, finish)
        logs = list(AsetPerbaikanLog.objects.filter(perbaikan_id=tiket_id).order_by('id'))
        self.assertEqual(len(logs), 5)
        self.assertEqual([(l.status_sebelum, l.status_sesudah) for l in logs], [
            ('', 'belum_mulai'),
            ('belum_mulai', 'inspeksi'),
            ('inspeksi', 'dalam_proses'),
            ('dalam_proses', 'dalam_proses'),
            ('dalam_proses', 'selesai'),
        ])
        self.assertIn('Penugasan teknisi: PT Medika Servis - Budi', logs[1].tindakan)
        self.assertIn('Hasil Inspeksi: Kabel probe longgar & board power lemah', logs[2].tindakan)
        self.assertIn('Tindak Lanjut: Penggantian board power unit', logs[2].tindakan)
        self.assertEqual(logs[3].tindakan, 'Sparepart board power tiba dan sedang dipasang oleh teknisi')
        self.assertIn('Menyala normal, suhu stabil', logs[4].tindakan)
        self.assertEqual(logs[4].biaya_riil, Decimal('1350000.00'))
        self.assertEqual(logs[4].kondisi_setelah_perbaikan, 'berfungsi_normal')

        # Pastikan GET detail tiket mengembalikan log_list lengkap
        detail_res = self.client.get(f'/api/aset/perbaikan/{tiket_id}/')
        self.assertEqual(detail_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(detail_res.data['log_list']), 5)

    def test_dashboard_summary_kelayakan_aggregation_and_multi_filter(self):
        self.client.force_authenticate(user=self.admin)

        grades = ['A', 'A', 'A', 'B', 'D', 'E', 'E']
        for idx, grade in enumerate(grades, start=1):
            Aset.objects.create(
                jenis=self.jenis,
                kode_aset=f'TST.USG.{idx:04d}',
                deskripsi=f'Unit USG {idx}',
                merk='Mindray',
                spesifikasi='Portable',
                unit=self.unit,
                ruangan=self.ruangan,
                lokasi_teks='Poli',
                status_kelayakan=grade,
                status_aset='aktif',
                status_kepemilikan='milik_rs',
                harga_perolehan=Decimal('1000000.00'),
                status_data='lengkap',
            )

        summary_res = self.client.get('/api/aset/aset/dashboard_summary/')
        self.assertEqual(summary_res.status_code, status.HTTP_200_OK)
        self.assertEqual(summary_res.data['total_aset'], 7)
        self.assertEqual(summary_res.data['kelayakan_counts'], {
            'A': 3,
            'B': 1,
            'C': 0,
            'D': 1,
            'E': 2,
        })
        self.assertEqual(summary_res.data['perlu_tindakan_count'], 3)

        de_res = self.client.get('/api/aset/aset/?status_kelayakan=D&status_kelayakan=E')
        self.assertEqual(de_res.status_code, status.HTTP_200_OK)
        results = de_res.data.get('results', []) if isinstance(de_res.data, dict) else de_res.data
        self.assertEqual(len(results), 3)
        self.assertEqual({r['status_kelayakan'] for r in results}, {'D', 'E'})

    def test_auto_generate_kode_aset_per_tahun_perolehan_and_reset(self):
        from .services import generate_kode_aset

        self.client.force_authenticate(user=self.admin)

        # Data aset format lama (tanpa segmen tahun) tidak mengganggu urutan tahun baru
        Aset.objects.create(
            jenis=self.jenis,
            kode_aset='TST_AM.TST_USG.0005',
            deskripsi='USG Legacy',
            merk='Mindray',
            spesifikasi='Legacy',
            unit=self.unit,
            ruangan=self.ruangan,
            lokasi_teks='Poli Legacy',
            status_kelayakan='B',
            status_aset='aktif',
            status_kepemilikan='milik_rs',
            bulan_perolehan=date(2022, 5, 1),
            harga_perolehan=Decimal('10000000.00'),
            status_data='lengkap',
        )

        # Aset ke-1 tahun perolehan 2026 -> mulai dari 0001
        res_2026_1 = self.client.post(
            '/api/aset/aset/',
            self._valid_asset_payload(
                deskripsi='USG 2026 Unit A',
                bulan_perolehan='2026-03-10',
                nomor_seri='SN-2026-01',
            ),
            format='multipart',
        )
        self.assertEqual(res_2026_1.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_2026_1.data['kode_aset'], 'TST_AM-TST_USG-2026-0001')

        # Aset ke-2 tahun perolehan 2026 -> lanjut ke 0002
        res_2026_2 = self.client.post(
            '/api/aset/aset/',
            self._valid_asset_payload(
                deskripsi='USG 2026 Unit B',
                bulan_perolehan='2026-11-21',
                nomor_seri='SN-2026-02',
            ),
            format='multipart',
        )
        self.assertEqual(res_2026_2.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_2026_2.data['kode_aset'], 'TST_AM-TST_USG-2026-0002')

        # Input manual di tahun 2026 dengan nomor lompat -> auto berikutnya melanjutkan di atasnya
        res_manual = self.client.post(
            '/api/aset/aset/',
            self._valid_asset_payload(
                deskripsi='USG 2026 Unit Manual',
                bulan_perolehan='2026-12-01',
                nomor_seri='SN-2026-10',
                kode_aset='TST_AM-TST_USG-2026-0010',
            ),
            format='multipart',
        )
        self.assertEqual(res_manual.status_code, status.HTTP_201_CREATED)

        res_2026_11 = self.client.post(
            '/api/aset/aset/',
            self._valid_asset_payload(
                deskripsi='USG 2026 Unit C',
                bulan_perolehan='2026-12-05',
                nomor_seri='SN-2026-11',
            ),
            format='multipart',
        )
        self.assertEqual(res_2026_11.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_2026_11.data['kode_aset'], 'TST_AM-TST_USG-2026-0011')

        # Ganti tahun perolehan ke 2027 -> reset kembali ke 0001
        res_2027_1 = self.client.post(
            '/api/aset/aset/',
            self._valid_asset_payload(
                deskripsi='USG 2027 Unit A',
                bulan_perolehan='2027-01-05',
                nomor_seri='SN-2027-01',
            ),
            format='multipart',
        )
        self.assertEqual(res_2027_1.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_2027_1.data['kode_aset'], 'TST_AM-TST_USG-2027-0001')

        # Tahun perolehan mundur (backdate 2024) mengikuti tahun bulan_perolehan
        res_2024_1 = self.client.post(
            '/api/aset/aset/',
            self._valid_asset_payload(
                deskripsi='USG 2024 Unit Backdate',
                bulan_perolehan='2024-06-15',
                nomor_seri='SN-2024-01',
            ),
            format='multipart',
        )
        self.assertEqual(res_2024_1.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_2024_1.data['kode_aset'], 'TST_AM-TST_USG-2024-0001')

        # Jenis aset berbeda tetap punya nomor urut terpisah per jenis & tahun
        kat_pe = AsetKategori.objects.create(kode='TST_PE', nama='Elektronik Test')
        jenis_ac = AsetJenis.objects.create(
            kategori=kat_pe,
            kode='TST_AC',
            nama='AC Split Test',
            kelompok_default=self.kelompok,
        )
        res_ac = self.client.post(
            '/api/aset/aset/',
            self._valid_asset_payload(
                jenis=jenis_ac.id,
                deskripsi='AC Split Daikin',
                bulan_perolehan='2026-04-01',
                nomor_seri='SN-AC-2026-01',
            ),
            format='multipart',
        )
        self.assertEqual(res_ac.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_ac.data['kode_aset'], 'TST_PE-TST_AC-2026-0001')

        # Pemanggilan langsung tanpa tahun fallback ke tahun berjalan
        current_year = timezone.now().year
        self.assertTrue(
            generate_kode_aset(jenis_ac).startswith(f'TST_PE-TST_AC-{current_year}-')
        )

    def test_unit_self_registration_toggle_and_verification_flow(self):
        User = get_user_model()
        unit_lain = Unit.objects.create(nama='Unit Lain Test')
        verifikator_febry = User.objects.create_user(
            username='febry_verifier',
            password='password123',
            unit=unit_lain,
            is_aset_admin=True,
            is_aset_verifikator=True,
        )
        manajer_non_verif = User.objects.create_user(
            username='manajer_non_verif',
            password='password123',
            unit=unit_lain,
            role='manajer',
            is_aset_verifikator=False,
        )

        # 1. Pengaturan default terbuka -> user unit bisa mendaftarkan aset
        self.client.force_authenticate(user=self.staff)
        res_cfg = self.client.get('/api/aset/aset/pengaturan/')
        self.assertEqual(res_cfg.status_code, status.HTTP_200_OK)
        self.assertTrue(res_cfg.data['izinkan_pendaftaran_unit'])

        # Unit mencoba mengirim unit_lain, harus terkunci ke unit milik user sendiri (self.unit)
        payload = self._valid_asset_payload(
            unit=unit_lain.id,
            deskripsi='Infusion Pump Unit',
            bulan_perolehan='',
            harga_perolehan='',
            rekomendasi_tindakan='',
            catatan='',
        )
        res_unit_post = self.client.post('/api/aset/aset/', payload, format='multipart')
        self.assertEqual(res_unit_post.status_code, status.HTTP_201_CREATED)
        aset_unit = Aset.objects.get(pk=res_unit_post.data['id'])
        self.assertEqual(aset_unit.unit_id, self.unit.id)
        self.assertEqual(aset_unit.status_verifikasi, 'menunggu_verifikasi')

        # Aset menunggu verifikasi tidak masuk statistik resmi maupun query KIR terverifikasi
        res_summary = self.client.get('/api/aset/aset/dashboard_summary/')
        self.assertEqual(res_summary.status_code, status.HTTP_200_OK)
        self.assertEqual(res_summary.data['total_aset'], 0)
        self.assertEqual(res_summary.data['menunggu_verifikasi_count'], 1)

        res_kir = self.client.get('/api/aset/aset/?status_verifikasi=terverifikasi')
        self.assertEqual(res_kir.status_code, status.HTTP_200_OK)
        self.assertEqual(len(self._extract_list(res_kir.data)), 0)

        # Belum boleh lapor perbaikan atau update kelayakan sebelum diverifikasi
        res_pbk_block = self.client.post(
            '/api/aset/perbaikan/',
            {'aset': aset_unit.id, 'rincian_kerusakan': 'Tes belum verif', 'tingkat_kerusakan': 'ringan'},
            format='json',
        )
        self.assertEqual(res_pbk_block.status_code, status.HTTP_400_BAD_REQUEST)

        res_kel_block = self.client.post(
            f'/api/aset/aset/{aset_unit.id}/update_kelayakan/',
            {'status_kelayakan': 'B'},
            format='json',
        )
        self.assertEqual(res_kel_block.status_code, status.HTTP_400_BAD_REQUEST)

        # Unit tetap bisa mengedit pengajuannya selama belum diverifikasi
        res_unit_edit = self.client.patch(
            f'/api/aset/aset/{aset_unit.id}/',
            {'deskripsi': 'Infusion Pump Terumo Unit'},
            format='multipart',
        )
        self.assertEqual(res_unit_edit.status_code, status.HTTP_200_OK)
        aset_unit.refresh_from_db()
        self.assertEqual(aset_unit.deskripsi, 'Infusion Pump Terumo Unit')

        # Manajer lain tanpa toggle is_aset_verifikator ditolak saat verifikasi / tolak_verifikasi
        self.client.force_authenticate(user=manajer_non_verif)
        res_mgr_verif_forbidden = self.client.post(
            f'/api/aset/aset/{aset_unit.id}/verifikasi/',
            {'catatan_verifikasi': 'Coba verifikasi tanpa toggle'},
            format='json',
        )
        self.assertEqual(res_mgr_verif_forbidden.status_code, status.HTTP_403_FORBIDDEN)
        res_mgr_tolak_forbidden = self.client.post(
            f'/api/aset/aset/{aset_unit.id}/tolak_verifikasi/',
            {'catatan_verifikasi': 'Coba tolak tanpa toggle'},
            format='json',
        )
        self.assertEqual(res_mgr_tolak_forbidden.status_code, status.HTTP_403_FORBIDDEN)

        # 2. Verifikator menolak tanpa alasan -> 400; dengan alasan -> status ditolak
        self.client.force_authenticate(user=verifikator_febry)
        res_tolak_empty = self.client.post(
            f'/api/aset/aset/{aset_unit.id}/tolak_verifikasi/',
            {'catatan_verifikasi': ''},
            format='json',
        )
        self.assertEqual(res_tolak_empty.status_code, status.HTTP_400_BAD_REQUEST)

        res_tolak = self.client.post(
            f'/api/aset/aset/{aset_unit.id}/tolak_verifikasi/',
            {'catatan_verifikasi': 'Lengkapi tipe seri pompa infus'},
            format='json',
        )
        self.assertEqual(res_tolak.status_code, status.HTTP_200_OK)
        aset_unit.refresh_from_db()
        self.assertEqual(aset_unit.status_verifikasi, 'ditolak')

        # Unit mengedit ulang aset ditolak -> status kembali menunggu_verifikasi
        self.client.force_authenticate(user=self.staff)
        res_reedit = self.client.patch(
            f'/api/aset/aset/{aset_unit.id}/',
            {'spesifikasi': 'TE-171 Volumetric'},
            format='multipart',
        )
        self.assertEqual(res_reedit.status_code, status.HTTP_200_OK)
        aset_unit.refresh_from_db()
        self.assertEqual(aset_unit.status_verifikasi, 'menunggu_verifikasi')

        # 3. Verifikator menyetujui -> masuk statistik resmi dan terkunci dari edit unit biasa
        self.client.force_authenticate(user=verifikator_febry)
        res_verify = self.client.post(
            f'/api/aset/aset/{aset_unit.id}/verifikasi/',
            {'catatan_verifikasi': 'Data fisik sesuai'},
            format='json',
        )
        self.assertEqual(res_verify.status_code, status.HTTP_200_OK)
        aset_unit.refresh_from_db()
        self.assertEqual(aset_unit.status_verifikasi, 'terverifikasi')

        res_summary_after = self.client.get('/api/aset/aset/dashboard_summary/')
        self.assertEqual(res_summary_after.data['total_aset'], 1)
        self.assertEqual(res_summary_after.data['menunggu_verifikasi_count'], 0)

        # Unit tidak lagi bisa edit setelah terverifikasi, & tidak boleh ubah toggle pengaturan
        self.client.force_authenticate(user=self.staff)
        res_locked_edit = self.client.patch(
            f'/api/aset/aset/{aset_unit.id}/',
            {'deskripsi': 'Coba Ubah'},
            format='multipart',
        )
        self.assertEqual(res_locked_edit.status_code, status.HTTP_403_FORBIDDEN)

        res_toggle_forbidden = self.client.patch(
            '/api/aset/aset/pengaturan/',
            {'izinkan_pendaftaran_unit': False},
            format='json',
        )
        self.assertEqual(res_toggle_forbidden.status_code, status.HTTP_403_FORBIDDEN)

        # 4. Admin menutup pendaftaran unit -> unit diblokir, admin tetap bisa membuat aset
        self.client.force_authenticate(user=verifikator_febry)
        res_close = self.client.patch(
            '/api/aset/aset/pengaturan/',
            {'izinkan_pendaftaran_unit': False},
            format='json',
        )
        self.assertEqual(res_close.status_code, status.HTTP_200_OK)
        self.assertFalse(res_close.data['izinkan_pendaftaran_unit'])

        self.client.force_authenticate(user=self.staff)
        res_unit_blocked = self.client.post(
            '/api/aset/aset/',
            self._valid_asset_payload(deskripsi='Coba Saat Ditutup', bulan_perolehan='', harga_perolehan=''),
            format='multipart',
        )
        self.assertEqual(res_unit_blocked.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=verifikator_febry)
        res_admin_open = self.client.post(
            '/api/aset/aset/',
            self._valid_asset_payload(deskripsi='Admin Input Langsung', bulan_perolehan='', harga_perolehan=''),
            format='multipart',
        )
        self.assertEqual(res_admin_open.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Aset.objects.get(pk=res_admin_open.data['id']).status_verifikasi, 'terverifikasi')

    def test_perbaikan_multiselect_status_and_teknisi_options(self):
        User = get_user_model()
        unit_ipsrs = Unit.objects.create(nama='IPSRS Test Unit')
        User.objects.create_user(
            username='teknisi_ipsrs_tst',
            first_name='Budi',
            last_name='IPSRS',
            password='password123',
            unit=unit_ipsrs,
        )
        AsetTeknisi.objects.create(nama='Rina Elektromedis', kategori='elektromedis', is_active=True)

        aset = Aset.objects.create(
            jenis=self.jenis,
            kode_aset='TST.USG.2026.0777',
            deskripsi='USG Multi Filter',
            merk='Mindray',
            spesifikasi='DC-40',
            unit=self.unit,
            ruangan=self.ruangan,
            lokasi_teks='Poli',
            status_kelayakan='B',
            status_aset='dalam_perbaikan',
            status_kepemilikan='milik_rs',
            status_data='belum_lengkap',
            status_verifikasi='terverifikasi',
        )

        statuses = ['belum_mulai', 'inspeksi', 'dalam_proses', 'selesai']
        for idx, st in enumerate(statuses, start=1):
            AsetPerbaikan.objects.create(
                nomor_tiket=f'PBK-TST-{idx:04d}',
                aset=aset,
                tanggal_laporan=date.today(),
                rincian_kerusakan=f'Keluhan {st}',
                tingkat_kerusakan='sedang',
                status_perbaikan=st,
                pelapor=self.staff,
            )

        self.client.force_authenticate(user=self.admin)

        # Multiselect via comma-separated query param
        res_multi = self.client.get('/api/aset/perbaikan/?status_perbaikan=belum_mulai,dalam_proses')
        self.assertEqual(res_multi.status_code, status.HTTP_200_OK)
        items_multi = self._extract_list(res_multi.data)
        self.assertEqual({x['status_perbaikan'] for x in items_multi}, {'belum_mulai', 'dalam_proses'})

        # Multiselect via repeated query params
        res_repeat = self.client.get('/api/aset/perbaikan/?status_perbaikan=inspeksi&status_perbaikan=selesai')
        self.assertEqual(res_repeat.status_code, status.HTTP_200_OK)
        items_repeat = self._extract_list(res_repeat.data)
        self.assertEqual({x['status_perbaikan'] for x in items_repeat}, {'inspeksi', 'selesai'})

        # Dropdown teknisi + elektromedis options
        res_tek = self.client.get('/api/aset/perbaikan/teknisi_options/')
        self.assertEqual(res_tek.status_code, status.HTTP_200_OK)
        names = {t['label'] for t in res_tek.data}
        self.assertIn('Budi IPSRS', names)
        self.assertIn('Rina Elektromedis', names)

    def test_seed_area_tunggu_poli_naming(self):
        from .management.commands.seed_aset_excel import LOKASI_TO_UNIT_RUANGAN

        self.assertEqual(LOKASI_TO_UNIT_RUANGAN['Antara Poli 2 & 3'][1], 'Area Tunggu Poli 2 & 3')
        self.assertEqual(LOKASI_TO_UNIT_RUANGAN['Antara Poli 4 & 6'][1], 'Area Tunggu Poli 4 & 6')

    def test_unit_unlisted_room_submission_and_verifier_mapping(self):
        User = get_user_model()
        unit_it = Unit.objects.create(nama='IT Test Unit')
        staff_it = User.objects.create_user(
            username='staff_it_tst',
            password='password123',
            unit=unit_it,
        )

        # Unit non-admin tidak bisa langsung create ke master AsetRuangan
        self.client.force_authenticate(user=staff_it)
        res_room_forbidden = self.client.post(
            '/api/aset/ruangan/',
            {'nama': 'Ruang IT Ilegal'},
            format='json',
        )
        self.assertEqual(res_room_forbidden.status_code, status.HTTP_403_FORBIDDEN)

        # Unit dapat mengajukan aset tanpa memilih ruangan master jika ruangan belum ada (lokasi_teks wajib)
        payload_unlisted = self._valid_asset_payload(
            unit=unit_it.id,
            ruangan='',
            lokasi_teks='Office IT Lt. 2',
            deskripsi='PC Rakitan IT',
            bulan_perolehan='',
            harga_perolehan='',
        )
        res_create = self.client.post('/api/aset/aset/', payload_unlisted, format='multipart')
        self.assertEqual(res_create.status_code, status.HTTP_201_CREATED)
        aset_unlisted = Aset.objects.get(pk=res_create.data['id'])
        self.assertIsNone(aset_unlisted.ruangan)
        self.assertEqual(aset_unlisted.lokasi_teks, 'Office IT Lt. 2')
        self.assertEqual(aset_unlisted.status_verifikasi, 'menunggu_verifikasi')

        # Admin membuat aset langsung tanpa ruangan -> tetap ditolak (wajib ruangan master)
        self.client.force_authenticate(user=self.admin)
        res_admin_no_room = self.client.post(
            '/api/aset/aset/',
            self._valid_asset_payload(
                unit=unit_it.id,
                ruangan='',
                lokasi_teks='Ruang Admin Tanpa Master',
                deskripsi='Server Admin',
                bulan_perolehan='',
                harga_perolehan='',
            ),
            format='multipart',
        )
        self.assertEqual(res_admin_no_room.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('ruangan', res_admin_no_room.data)

        # Verifikasi tanpa memilih/membuat ruangan -> ditolak 400
        res_verify_missing = self.client.post(
            f'/api/aset/aset/{aset_unlisted.id}/verifikasi/',
            {'catatan_verifikasi': 'Coba setujui tanpa ruangan'},
            format='json',
        )
        self.assertEqual(res_verify_missing.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('ruangan', res_verify_missing.data)

        # Verifikasi sambil membuat master ruangan baru dari lokasi pengajuan
        res_verify_create = self.client.post(
            f'/api/aset/aset/{aset_unlisted.id}/verifikasi/',
            {
                'buat_ruangan_baru': True,
                'nama_ruangan_baru': 'Ruang Office IT',
                'lantai_gedung': 'Lantai 2',
                'catatan_verifikasi': 'Ruangan diresmikan',
            },
            format='json',
        )
        self.assertEqual(res_verify_create.status_code, status.HTTP_200_OK)
        aset_unlisted.refresh_from_db()
        self.assertEqual(aset_unlisted.status_verifikasi, 'terverifikasi')
        self.assertIsNotNone(aset_unlisted.ruangan)
        self.assertEqual(aset_unlisted.ruangan.nama, 'Ruang Office IT')
        self.assertEqual(aset_unlisted.lokasi_teks, 'Office IT Lt. 2')

        # Pengajuan kedua di unit IT tanpa ruangan dapat dipetakan ke Ruangan Master yang baru dibuat
        self.client.force_authenticate(user=staff_it)
        res_create_2 = self.client.post(
            '/api/aset/aset/',
            self._valid_asset_payload(
                unit=unit_it.id,
                ruangan='',
                lokasi_teks='Pojok Server IT',
                deskripsi='Mikrotik Core Router',
                bulan_perolehan='',
                harga_perolehan='',
            ),
            format='multipart',
        )
        self.assertEqual(res_create_2.status_code, status.HTTP_201_CREATED)
        aset_2_id = res_create_2.data['id']

        self.client.force_authenticate(user=self.admin)
        # Ruangan bersifat lintas-unit: pemetaan aset unit IT ke ruangan master mana pun diperbolehkan
        res_verify_map = self.client.post(
            f'/api/aset/aset/{aset_2_id}/verifikasi/',
            {'ruangan': self.ruangan.id},
            format='json',
        )
        self.assertEqual(res_verify_map.status_code, status.HTTP_200_OK)
        self.assertEqual(Aset.objects.get(pk=aset_2_id).ruangan_id, self.ruangan.id)

    def test_kasi_descendant_unit_visibility_and_submission(self):
        from users.serializers import UserSerializer

        User = get_user_model()
        AsetPengaturan.objects.update_or_create(pk=1, defaults={'izinkan_pendaftaran_unit': True})

        seksi = Unit.objects.create(nama='Seksi Rajal Test', kategori='seksi')
        unit_igd = Unit.objects.create(nama='IGD Test', kategori='unit', parent=seksi)
        unit_poli = Unit.objects.create(nama='Poli Test', kategori='unit', parent=seksi)
        unit_lab = Unit.objects.create(nama='Lab Lain Test', kategori='unit')

        ruang_igd = AsetRuangan.objects.create(nama='Ruang IGD Test')
        ruang_lab = AsetRuangan.objects.create(nama='Ruang Lab Test')

        kasi = User.objects.create_user(
            username='kasi_rajal_tst',
            password='password123',
            role='kepala_seksi',
            unit=seksi,
        )

        self.client.force_authenticate(user=self.admin)
        self.client.post(
            '/api/aset/aset/',
            self._valid_asset_payload(unit=unit_igd.id, ruangan=ruang_igd.id, deskripsi='Monitor IGD', lokasi_teks='IGD'),
            format='multipart',
        )
        res_lab = self.client.post(
            '/api/aset/aset/',
            self._valid_asset_payload(unit=unit_lab.id, ruangan=ruang_lab.id, deskripsi='Centrifuge Lab', lokasi_teks='Lab'),
            format='multipart',
        )
        lab_id = res_lab.data['id']

        serialized_kasi = UserSerializer(kasi).data
        self.assertCountEqual(serialized_kasi['aset_accessible_unit_ids'], [seksi.id, unit_igd.id, unit_poli.id])
        self.assertFalse(serialized_kasi['can_handle_aset_perbaikan'])

        self.client.force_authenticate(user=kasi)
        res_list = self.client.get('/api/aset/aset/')
        self.assertEqual(res_list.status_code, status.HTTP_200_OK)
        rows = self._extract_list(res_list.data)
        self.assertEqual([r['unit'] for r in rows], [unit_igd.id])
        self.assertIsNone(rows[0]['harga_perolehan'])

        # Filter unit anak diizinkan; unit luar dikosongkan dan detail ditolak 404/403
        res_filter_lab = self.client.get(f'/api/aset/aset/?unit_id={unit_lab.id}')
        self.assertEqual(len(self._extract_list(res_filter_lab.data)), 0)
        res_detail_lab = self.client.get(f'/api/aset/aset/{lab_id}/')
        self.assertIn(res_detail_lab.status_code, (status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND))

        # Kasi bisa mendaftarkan aset di unit anak IGD, namun ditolak untuk unit luar Lab
        res_create_child = self.client.post(
            '/api/aset/aset/',
            self._valid_asset_payload(unit=unit_igd.id, ruangan=ruang_igd.id, deskripsi='ECG IGD', lokasi_teks='IGD 2'),
            format='multipart',
        )
        self.assertEqual(res_create_child.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_create_child.data['unit'], unit_igd.id)
        self.assertEqual(res_create_child.data['status_verifikasi'], 'menunggu_verifikasi')

        res_create_outside = self.client.post(
            '/api/aset/aset/',
            self._valid_asset_payload(unit=unit_lab.id, ruangan=ruang_lab.id, deskripsi='Aset Nyasar', lokasi_teks='Lab'),
            format='multipart',
        )
        self.assertEqual(res_create_outside.status_code, status.HTTP_403_FORBIDDEN)

    def test_ipsrs_technician_perbaikan_permissions_without_master_admin(self):
        from users.serializers import UserSerializer

        User = get_user_model()
        unit_ipsrs = Unit.objects.create(nama='IPSRS Test', kategori='unit')
        unit_other = Unit.objects.create(nama='Farmasi Lain Test', kategori='unit')
        ruang_other = AsetRuangan.objects.create(nama='Ruang Farmasi Test')

        tech_user = User.objects.create_user(
            username='tech_ipsrs_tst',
            password='password123',
            role='koordinator',
            unit=unit_ipsrs,
        )
        other_user = User.objects.create_user(
            username='staff_farmasi_tst',
            password='password123',
            role='karyawan',
            unit=unit_other,
        )

        self.client.force_authenticate(user=self.admin)
        res_asset = self.client.post(
            '/api/aset/aset/',
            self._valid_asset_payload(unit=unit_other.id, ruangan=ruang_other.id, deskripsi='Kulkas Vaksin', lokasi_teks='Farmasi'),
            format='multipart',
        )
        aset_id = res_asset.data['id']

        self.assertTrue(UserSerializer(tech_user).data['can_handle_aset_perbaikan'])

        # Staf biasa unit sendiri tidak bisa lapor unit lain
        self.client.force_authenticate(user=self.staff)
        res_cross_report = self.client.post(
            '/api/aset/perbaikan/',
            {'aset': aset_id, 'rincian_kerusakan': 'Rusak lintas unit', 'tingkat_kerusakan': 'ringan'},
            format='json',
        )
        self.assertEqual(res_cross_report.status_code, status.HTTP_403_FORBIDDEN)

        # Pemilik unit melaporkan kerusakan asetnya
        self.client.force_authenticate(user=other_user)
        res_ticket = self.client.post(
            '/api/aset/perbaikan/',
            {'aset': aset_id, 'rincian_kerusakan': 'Suhu kulkas naik', 'tingkat_kerusakan': 'sedang'},
            format='json',
        )
        self.assertEqual(res_ticket.status_code, status.HTTP_201_CREATED)
        ticket_id = res_ticket.data['id']

        # Teknisi IPSRS bisa lihat tiket lintas unit & menangani hingga finish, tetapi tetap dilarang hapus/edit master aset
        self.client.force_authenticate(user=tech_user)
        res_tickets = self.client.get('/api/aset/perbaikan/')
        self.assertEqual(res_tickets.status_code, status.HTTP_200_OK)
        self.assertEqual(len(self._extract_list(res_tickets.data)), 1)

        res_assign = self.client.patch(
            f'/api/aset/perbaikan/{ticket_id}/',
            {'status_perbaikan': 'inspeksi', 'teknisi': 'Iswahyudi'},
            format='json',
        )
        self.assertEqual(res_assign.status_code, status.HTTP_200_OK)

        res_finish = self.client.post(
            f'/api/aset/perbaikan/{ticket_id}/finish/',
            {
                'kondisi_setelah_perbaikan': 'berfungsi_normal',
                'kondisi_ringkas': 'Kompresor diganti & suhu normal 4C',
                'status_kelayakan_baru': 'A',
                'biaya_riil': '150000',
            },
            format='json',
        )
        self.assertEqual(res_finish.status_code, status.HTTP_200_OK)

        self.assertEqual(self.client.delete(f'/api/aset/perbaikan/{ticket_id}/').status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.delete(f'/api/aset/aset/{aset_id}/').status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.get(f'/api/aset/aset/{aset_id}/jadwal_penyusutan/').status_code, status.HTTP_403_FORBIDDEN)

    def test_acquisition_fields_restricted_to_aset_manager(self):
        User = get_user_model()
        AsetPengaturan.objects.update_or_create(pk=1, defaults={'izinkan_pendaftaran_unit': True})

        admin_flag_user = User.objects.create_user(
            username='admin_flag_acq',
            password='password123',
            unit=self.unit,
            is_aset_admin=True,
            is_aset_verifikator=True,
        )

        # 1. Unit non-admin tidak bisa menyisipkan tanggal & nominal perolehan saat POST
        self.client.force_authenticate(user=self.staff)
        res_unit = self.client.post(
            '/api/aset/aset/',
            self._valid_asset_payload(
                deskripsi='Unit Inject Attempt',
                bulan_perolehan='2022-03-10',
                harga_perolehan='12500000',
            ),
            format='multipart',
        )
        self.assertEqual(res_unit.status_code, status.HTTP_201_CREATED)
        unit_aset = Aset.objects.get(pk=res_unit.data['id'])
        current_year = timezone.now().year
        self.assertIsNone(unit_aset.bulan_perolehan)
        self.assertEqual(unit_aset.harga_perolehan, Decimal('0.00'))
        self.assertEqual(unit_aset.status_data, 'belum_lengkap')
        self.assertTrue(unit_aset.kode_aset.startswith(f'TST_AM-TST_USG-{current_year}-'))

        # Non-admin juga tidak bisa menyisipkan tanggal/nominal saat PATCH draft miliknya
        res_unit_patch = self.client.patch(
            f'/api/aset/aset/{unit_aset.id}/',
            {
                'deskripsi': 'Unit Draft Updated',
                'bulan_perolehan': '2021-02-01',
                'harga_perolehan': '9000000',
            },
            format='multipart',
        )
        self.assertEqual(res_unit_patch.status_code, status.HTTP_200_OK)
        unit_aset.refresh_from_db()
        self.assertIsNone(unit_aset.bulan_perolehan)
        self.assertEqual(unit_aset.harga_perolehan, Decimal('0.00'))
        self.assertEqual(unit_aset.deskripsi, 'Unit Draft Updated')

        # 2. Admin Aset bisa mengisi tanggal & nominal pada saat verifikasi
        self.client.force_authenticate(user=admin_flag_user)
        res_verify = self.client.post(
            f'/api/aset/aset/{unit_aset.id}/verifikasi/',
            {
                'bulan_perolehan': '2022-08-15',
                'harga_perolehan': '9500000',
                'catatan_verifikasi': 'Dilengkapi saat verifikasi',
            },
            format='json',
        )
        self.assertEqual(res_verify.status_code, status.HTTP_200_OK)
        unit_aset.refresh_from_db()
        self.assertEqual(unit_aset.status_verifikasi, 'terverifikasi')
        self.assertEqual(unit_aset.bulan_perolehan, date(2022, 8, 15))
        self.assertEqual(unit_aset.harga_perolehan, Decimal('9500000.00'))
        self.assertEqual(unit_aset.status_data, 'lengkap')
        self.assertEqual(unit_aset.kode_aset, 'TST_AM-TST_USG-2022-0001')

        # 3. Admin Aset mendaftarkan aset langsung dengan tanggal 2023 -> kode auto-generate tahun 2023
        res_admin_create = self.client.post(
            '/api/aset/aset/',
            self._valid_asset_payload(
                deskripsi='USG Pengadaan 2023',
                bulan_perolehan='2023-04-12',
                harga_perolehan='18500000',
                nomor_seri='SN-ACQ-2023',
            ),
            format='multipart',
        )
        self.assertEqual(res_admin_create.status_code, status.HTTP_201_CREATED)
        admin_aset = Aset.objects.get(pk=res_admin_create.data['id'])
        self.assertEqual(admin_aset.bulan_perolehan, date(2023, 4, 12))
        self.assertEqual(admin_aset.harga_perolehan, Decimal('18500000.00'))
        self.assertEqual(admin_aset.status_data, 'lengkap')
        self.assertTrue(admin_aset.kode_aset.startswith('TST_AM-TST_USG-2023-'))

    def test_preview_kode_aset_endpoint(self):
        # Missing / invalid / unknown jenis
        self.client.force_authenticate(user=self.staff)
        self.assertEqual(self.client.get('/api/aset/aset/preview-kode/').status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.client.get('/api/aset/aset/preview-kode/?jenis=abc').status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.client.get('/api/aset/aset/preview-kode/?jenis=999999').status_code, status.HTTP_404_NOT_FOUND)

        # Unit non-admin mendapat preview tahun berjalan (tahun query param diabaikan)
        current_year = timezone.now().year
        res_unit = self.client.get(f'/api/aset/aset/preview-kode/?jenis={self.jenis.id}&tahun=2022-05-01')
        self.assertEqual(res_unit.status_code, status.HTTP_200_OK)
        self.assertEqual(res_unit.data['kode_aset'], f'TST_AM-TST_USG-{current_year}-0001')

        # Admin Aset mendapat preview sesuai tahun tanggal perolehan dan increment setelah data tersimpan
        Aset.objects.create(
            jenis=self.jenis,
            kode_aset='TST_AM-TST_USG-2023-0004',
            deskripsi='USG 2023 Existing',
            merk='Mindray',
            spesifikasi='DP-10',
            unit=self.unit,
            ruangan=self.ruangan,
            lokasi_teks='Poli',
            status_kelayakan='A',
            status_aset='aktif',
            status_kepemilikan='milik_rs',
            bulan_perolehan=date(2023, 5, 1),
            harga_perolehan=Decimal('10000000.00'),
            status_data='lengkap',
        )
        self.client.force_authenticate(user=self.admin)
        res_admin_2023 = self.client.get(f'/api/aset/aset/preview-kode/?jenis={self.jenis.id}&tahun=2023-08-10')
        self.assertEqual(res_admin_2023.status_code, status.HTTP_200_OK)
        self.assertEqual(res_admin_2023.data['kode_aset'], 'TST_AM-TST_USG-2023-0005')

    def test_kode_aset_auto_sync_on_tahun_perolehan_edit_and_jenis_change(self):
        kat_pe = AsetKategori.objects.create(kode='TST_PE', nama='Peralatan Test Edit')
        jenis_ac = AsetJenis.objects.create(
            kategori=kat_pe,
            kode='TST_AC_E',
            nama='AC Split Test',
            kelompok_default=self.kelompok,
        )

        # 1. Admin mendaftarkan aset tahun 2024 -> TST_AM-TST_USG-2024-0001
        self.client.force_authenticate(user=self.admin)
        res_create = self.client.post(
            '/api/aset/aset/',
            self._valid_asset_payload(
                deskripsi='USG Salah Tahun',
                bulan_perolehan='2024-03-10',
                harga_perolehan='15000000',
            ),
            format='multipart',
        )
        self.assertEqual(res_create.status_code, status.HTTP_201_CREATED)
        aset_id = res_create.data['id']
        self.assertEqual(res_create.data['kode_aset'], 'TST_AM-TST_USG-2024-0001')

        # Preview dengan exclude_id pada tahun sama tetap mengembalikan kode sendiri
        res_prev_same = self.client.get(
            f'/api/aset/aset/preview-kode/?jenis={self.jenis.id}&tahun=2024-09-01&exclude_id={aset_id}'
        )
        self.assertEqual(res_prev_same.data['kode_aset'], 'TST_AM-TST_USG-2024-0001')

        # Preview pada tahun baru 2022 mempratinjau kode baru
        res_prev_2022 = self.client.get(
            f'/api/aset/aset/preview-kode/?jenis={self.jenis.id}&tahun=2022-07-01&exclude_id={aset_id}'
        )
        self.assertEqual(res_prev_2022.data['kode_aset'], 'TST_AM-TST_USG-2022-0001')

        # 2. Admin memperbaiki tahun perolehan ke 2022 -> kode otomatis pindah ke 2022-0001
        res_edit_2022 = self.client.patch(
            f'/api/aset/aset/{aset_id}/',
            {'bulan_perolehan': '2022-07-01'},
            format='multipart',
        )
        self.assertEqual(res_edit_2022.status_code, status.HTTP_200_OK)
        self.assertEqual(res_edit_2022.data['kode_aset'], 'TST_AM-TST_USG-2022-0001')
        self.assertTrue(
            AsetRiwayat.objects.filter(
                aset_id=aset_id,
                catatan__contains='TST_AM-TST_USG-2024-0001 menjadi TST_AM-TST_USG-2022-0001',
            ).exists()
        )

        # 3. Edit bulan di tahun 2022 yang sama tidak menggeser nomor urut
        res_same_year = self.client.patch(
            f'/api/aset/aset/{aset_id}/',
            {'bulan_perolehan': '2022-11-20', 'lokasi_teks': 'Poli Kandungan 2'},
            format='multipart',
        )
        self.assertEqual(res_same_year.status_code, status.HTTP_200_OK)
        self.assertEqual(res_same_year.data['kode_aset'], 'TST_AM-TST_USG-2022-0001')

        # 4. Mengosongkan bulan_perolehan kembali memakai tahun registrasi (created_at)
        current_year = timezone.now().year
        res_clear = self.client.patch(
            f'/api/aset/aset/{aset_id}/',
            {'bulan_perolehan': ''},
            format='multipart',
        )
        self.assertEqual(res_clear.status_code, status.HTTP_200_OK)
        self.assertEqual(res_clear.data['kode_aset'], f'TST_AM-TST_USG-{current_year}-0001')

        # 5. Edit jenis barang ke AC ikut mengubah prefix kode aset
        res_change_jenis = self.client.patch(
            f'/api/aset/aset/{aset_id}/',
            {'jenis': jenis_ac.id},
            format='multipart',
        )
        self.assertEqual(res_change_jenis.status_code, status.HTTP_200_OK)
        self.assertEqual(res_change_jenis.data['kode_aset'], f'TST_PE-TST_AC_E-{current_year}-0001')

    def test_master_jenis_rename_syncs_existing_kode_aset(self):
        kat_pe = AsetKategori.objects.create(kode='TST_PE2', nama='Elektronik Test Master')
        kat_am = AsetKategori.objects.create(kode='TST_AM2', nama='Medis Test Master')
        jenis_ac = AsetJenis.objects.create(
            kategori=kat_pe,
            kode='TST_AC',
            nama='AC Split',
            kelompok_default=self.kelompok,
        )
        jenis_other = AsetJenis.objects.create(
            kategori=kat_pe,
            kode='TST_OTH',
            nama='Lainnya',
            kelompok_default=self.kelompok,
        )

        def make_aset(kode, jenis_obj=jenis_ac, deskripsi='Barang', tgl=None):
            return Aset.objects.create(
                jenis=jenis_obj,
                kode_aset=kode,
                deskripsi=deskripsi,
                merk='Daikin',
                spesifikasi='1 PK',
                unit=self.unit,
                ruangan=self.ruangan,
                lokasi_teks='Poli',
                status_kelayakan='A',
                status_aset='aktif',
                status_kepemilikan='milik_rs',
                bulan_perolehan=tgl,
                harga_perolehan=Decimal('5000000.00') if tgl else Decimal('0.00'),
                status_data='lengkap' if tgl else 'belum_lengkap',
            )

        a_2024 = make_aset('TST_PE2-TST_AC-2024-0001', deskripsi='AC 2024', tgl=date(2024, 5, 1))
        a_2026 = make_aset('TST_PE2-TST_AC-2026-0002', deskripsi='AC 2026')
        a_legacy = make_aset('TST_PE2.TST_AC.0007', deskripsi='AC Legacy')
        a_manual = make_aset('MANUAL-AC-99', deskripsi='AC Manual')
        # Buat bentrok agar uji anti-collision berjalan saat rename TST_AC -> TACS
        make_aset('TST_PE2-TACS-2024-0001', jenis_obj=jenis_other, deskripsi='Bentrok', tgl=date(2024, 1, 1))

        self.client.force_authenticate(user=self.staff)
        res_forbidden = self.client.patch(f'/api/aset/jenis/{jenis_ac.id}/', {'kode': 'TACS'}, format='json')
        self.assertEqual(res_forbidden.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=self.admin)
        # Tolak kode > 4 huruf saat update
        res_too_long = self.client.patch(
            f'/api/aset/jenis/{jenis_ac.id}/',
            {'kode': 'TERMO'},
            format='json',
        )
        self.assertEqual(res_too_long.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('kode', res_too_long.data)

        res_rename = self.client.patch(
            f'/api/aset/jenis/{jenis_ac.id}/',
            {'kode': 'TACS'},
            format='json',
        )
        self.assertEqual(res_rename.status_code, status.HTTP_200_OK)
        self.assertEqual(res_rename.data['updated_aset_count'], 3)

        for obj in (a_2024, a_2026, a_legacy, a_manual):
            obj.refresh_from_db()
        self.assertEqual(a_2024.kode_aset, 'TST_PE2-TACS-2024-0002')
        self.assertEqual(a_2026.kode_aset, 'TST_PE2-TACS-2026-0002')
        self.assertEqual(a_legacy.kode_aset, 'TST_PE2-TACS-0007')
        self.assertEqual(a_manual.kode_aset, 'MANUAL-AC-99')

        # Ubah kategori pada Master Jenis juga ikut memindahkan prefix kategori aset terkait
        res_rekat = self.client.patch(
            f'/api/aset/jenis/{jenis_ac.id}/',
            {'kategori': kat_am.id},
            format='json',
        )
        self.assertEqual(res_rekat.status_code, status.HTTP_200_OK)
        a_2026.refresh_from_db()
        self.assertEqual(a_2026.kode_aset, 'TST_AM2-TACS-2026-0002')

    def test_garansi_dipinjamkan_kondisi_pedoman_and_tahun_laporan(self):
        self.client.force_authenticate(user=self.admin)

        # 1. Validasi garansi_berakhir < garansi_mulai ditolak 400
        res_bad = self.client.post(
            '/api/aset/aset/',
            self._valid_asset_payload(
                deskripsi='USG Bad Warranty',
                garansi_mulai='2026-06-01',
                garansi_berakhir='2025-12-31',
                garansi_penyedia='PT Medika',
            ),
            format='multipart',
        )
        self.assertEqual(res_bad.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('garansi_berakhir', res_bad.data)

        # 2. Sukses buat aset status aktif + garansi aktif + padanan kondisi Pedoman, lalu dipinjamkan lewat menu Peminjaman
        today = timezone.now().date()
        res_ok = self.client.post(
            '/api/aset/aset/',
            self._valid_asset_payload(
                deskripsi='USG Mobile Pinjam',
                bulan_perolehan='2024-01-10',
                harga_perolehan='48000000',
                status_aset='aktif',
                status_kelayakan='C',
                garansi_mulai='2024-01-10',
                garansi_berakhir=(today + timedelta(days=120)).isoformat(),
                garansi_penyedia='PT Siemens ID',
            ),
            format='multipart',
        )
        self.assertEqual(res_ok.status_code, status.HTTP_201_CREATED)
        aset_id = res_ok.data['id']
        res_pjm = self.client.post(
            '/api/aset/peminjaman/',
            {
                'aset': aset_id,
                'peminjam_tipe': 'internal',
                'unit_peminjam': self.unit.id,
                'nama_peminjam': 'Dr. Andi',
                'tanggal_pinjam': today.isoformat(),
                'tanggal_rencana_kembali': (today + timedelta(days=5)).isoformat(),
                'keperluan': 'Backup tindakan',
            },
            format='json',
        )
        self.assertEqual(res_pjm.status_code, status.HTTP_201_CREATED)
        res_acc = self.client.post(f'/api/aset/peminjaman/{res_pjm.data["id"]}/setujui/', {}, format='json')
        self.assertEqual(res_acc.status_code, status.HTTP_200_OK)

        res_detail = self.client.get(f'/api/aset/aset/{aset_id}/')
        self.assertEqual(res_detail.status_code, status.HTTP_200_OK)
        self.assertEqual(res_detail.data['status_aset'], 'dipinjamkan')
        self.assertEqual(res_detail.data['kondisi_pedoman'], 'Rusak Ringan')
        self.assertEqual(res_detail.data['status_garansi'], 'aktif')
        self.assertEqual(res_detail.data['garansi_penyedia'], 'PT Siemens ID')

        # 3. Filter tahun_laporan menghitung penyusutan akurat per 31 Des tahun tsb
        res_2024 = self.client.get('/api/aset/aset/?status_verifikasi=terverifikasi&tahun_laporan=2024')
        res_2026 = self.client.get('/api/aset/aset/?status_verifikasi=terverifikasi&tahun_laporan=2026')
        item_2024 = next(x for x in res_2024.data if x['id'] == aset_id)
        item_2026 = next(x for x in res_2026.data if x['id'] == aset_id)
        self.assertEqual(item_2024['penyusutan']['bulan_terpakai'], 12)
        self.assertEqual(item_2026['penyusutan']['bulan_terpakai'], 36)
        self.assertGreater(item_2026['penyusutan']['akumulasi_penyusutan'], item_2024['penyusutan']['akumulasi_penyusutan'])

    def test_aset_dokumen_upload_validation_and_permissions(self):
        self.client.force_authenticate(user=self.admin)
        aset = Aset.objects.create(
            jenis=self.jenis,
            kode_aset='TST_AM-TST_USG-2026-0091',
            deskripsi='USG Arsip Dokumen',
            merk='GE',
            spesifikasi='Voluson',
            unit=self.unit,
            ruangan=self.ruangan,
            lokasi_teks='Poli',
            status_kelayakan='A',
            status_aset='aktif',
            status_kepemilikan='milik_rs',
            status_verifikasi='terverifikasi',
        )

        # Ekstensi tidak didukung ditolak
        bad_file = SimpleUploadedFile('script.exe', b'MZ', content_type='application/octet-stream')
        res_bad = self.client.post(
            '/api/aset/dokumen/',
            {'aset': aset.id, 'kategori': 'garansi', 'judul': 'Bad', 'file': bad_file},
            format='multipart',
        )
        self.assertEqual(res_bad.status_code, status.HTTP_400_BAD_REQUEST)

        # Admin upload faktur & garansi
        res_fak = self.client.post(
            '/api/aset/dokumen/',
            {'aset': aset.id, 'kategori': 'faktur', 'judul': 'Faktur Pembelian', 'nomor_dokumen': 'INV-01', 'file': make_test_pdf('faktur.pdf')},
            format='multipart',
        )
        self.assertEqual(res_fak.status_code, status.HTTP_201_CREATED)
        res_gar = self.client.post(
            '/api/aset/dokumen/',
            {'aset': aset.id, 'kategori': 'garansi', 'judul': 'Kartu Garansi Resmi', 'file': make_test_pdf('garansi.pdf')},
            format='multipart',
        )
        self.assertEqual(res_gar.status_code, status.HTTP_201_CREATED)

        # Non-financial user unit tidak melihat dokumen kategori faktur
        self.client.force_authenticate(user=self.staff)
        res_unit_list = self.client.get(f'/api/aset/dokumen/?aset_id={aset.id}')
        self.assertEqual(res_unit_list.status_code, status.HTTP_200_OK)
        kategoris = [d['kategori'] for d in res_unit_list.data]
        self.assertNotIn('faktur', kategoris)
        self.assertIn('garansi', kategoris)

        # Non-admin tidak boleh unggah dokumen ke aset yang sudah terverifikasi
        res_unit_post = self.client.post(
            '/api/aset/dokumen/',
            {'aset': aset.id, 'kategori': 'manual', 'judul': 'Manual', 'file': make_test_pdf('m.pdf')},
            format='multipart',
        )
        self.assertEqual(res_unit_post.status_code, status.HTTP_403_FORBIDDEN)

    def test_pemeliharaan_preventif_kalibrasi_cycle_and_safety_stop(self):
        User = get_user_model()
        teknisi_unit = Unit.objects.create(nama='IPSRS', is_active=True)
        teknisi_user = User.objects.create_user(
            username='teknisi_pm_test',
            password='password123',
            unit=teknisi_unit,
        )

        self.client.force_authenticate(user=self.admin)
        aset_kal = Aset.objects.create(
            jenis=self.jenis,
            kode_aset='TST_AM-TST_USG-2026-0092',
            deskripsi='Ventilator ICU',
            merk='Drager',
            spesifikasi='Evita',
            perlu_kalibrasi=True,
            unit=self.unit,
            ruangan=self.ruangan,
            lokasi_teks='ICU',
            status_kelayakan='A',
            status_aset='aktif',
            status_kepemilikan='milik_rs',
            status_verifikasi='terverifikasi',
        )

        # Sebelum dijadwalkan, dashboard_summary mendeteksi 1 aset wajib kalibrasi tanpa jadwal
        res_sum1 = self.client.get('/api/aset/aset/dashboard_summary/')
        self.assertEqual(res_sum1.data['kalibrasi_tanpa_jadwal_count'], 1)

        # Teknisi membuat jadwal kalibrasi tahunan yang sudah lewat tanggal (terlambat)
        yesterday = (timezone.now().date() - timedelta(days=2)).isoformat()
        self.client.force_authenticate(user=teknisi_user)
        res_create = self.client.post(
            '/api/aset/pemeliharaan/',
            {
                'aset': aset_kal.id,
                'jenis_kegiatan': 'kalibrasi',
                'judul': 'Kalibrasi BPFK Tahunan',
                'interval_bulan': 12,
                'tanggal_jadwal': yesterday,
                'pelaksana': 'BPFK Surabaya',
            },
            format='json',
        )
        self.assertEqual(res_create.status_code, status.HTTP_201_CREATED)
        pm_id = res_create.data['id']
        self.assertTrue(res_create.data['nomor_jadwal'].startswith('KAL-'))
        self.assertEqual(res_create.data['status_jatuh_tempo'], 'terlambat')

        res_sum2 = self.client.get('/api/aset/aset/dashboard_summary/')
        self.assertEqual(res_sum2.data['kalibrasi_tanpa_jadwal_count'], 0)
        self.assertEqual(res_sum2.data['pemeliharaan_overdue_count'], 1)

        # Selesaikan dengan sertifikat PDF & hasil tidak_laik -> buat siklus +12 bln, arsip dokumen, & stop status aset
        tgl_exec = date(2026, 12, 1)
        res_done = self.client.post(
            f'/api/aset/pemeliharaan/{pm_id}/selesaikan/',
            {
                'tanggal_pelaksanaan': tgl_exec.isoformat(),
                'hasil': 'tidak_laik',
                'pelaksana': 'BPFK Surabaya',
                'nomor_sertifikat': 'CERT-2026-88',
                'biaya': '750000',
                'lampiran': make_test_pdf('sertifikat_kal.pdf'),
                'buat_jadwal_berikutnya': 'true',
                'simpan_ke_dokumen': 'true',
            },
            format='multipart',
        )
        self.assertEqual(res_done.status_code, status.HTTP_200_OK)
        self.assertIsNotNone(res_done.data['jadwal_berikutnya'])
        self.assertEqual(res_done.data['jadwal_berikutnya']['tanggal_jadwal'], '2027-12-01')

        aset_kal.refresh_from_db()
        self.assertEqual(aset_kal.status_aset, 'tidak_digunakan')
        self.assertTrue(
            AsetDokumen.objects.filter(
                aset=aset_kal,
                kategori='kalibrasi',
                nomor_dokumen='CERT-2026-88',
                tanggal_berlaku_sampai=date(2027, 12, 1),
            ).exists()
        )

    def test_mutasi_aset_workflow_approval_transfer_and_guard(self):
        unit_tujuan = Unit.objects.create(nama='IGD Mutasi Test', is_active=True)
        ruangan_tujuan = AsetRuangan.objects.create(nama='IGD Resusitasi')

        aset = Aset.objects.create(
            jenis=self.jenis,
            kode_aset='TST_AM-TST_USG-2026-0095',
            deskripsi='USG Portable Mutasi',
            merk='Mindray',
            spesifikasi='M7',
            unit=self.unit,
            ruangan=self.ruangan,
            lokasi_teks='Poli Kandungan',
            status_kelayakan='A',
            status_aset='aktif',
            status_kepemilikan='milik_rs',
            status_verifikasi='terverifikasi',
        )

        # 1. Unit mengajukan mutasi ke tujuan identik -> ditolak 400
        self.client.force_authenticate(user=self.staff)
        res_same = self.client.post(
            '/api/aset/mutasi/',
            {
                'aset': aset.id,
                'unit_tujuan': self.unit.id,
                'ruangan_tujuan': self.ruangan.id,
                'lokasi_tujuan': 'Poli Kandungan',
                'alasan_mutasi': 'Tes identik',
            },
            format='json',
        )
        self.assertEqual(res_same.status_code, status.HTTP_400_BAD_REQUEST)

        # 2. Pengajuan mutasi valid oleh unit -> menunggu_verifikasi
        res_create = self.client.post(
            '/api/aset/mutasi/',
            {
                'aset': aset.id,
                'unit_tujuan': unit_tujuan.id,
                'ruangan_tujuan': ruangan_tujuan.id,
                'lokasi_tujuan': 'IGD Resusitasi',
                'alasan_mutasi': 'Kebutuhan pelayanan emergensi IGD',
                'penanggung_jawab_asal': 'Sr. Ani',
                'penanggung_jawab_tujuan': 'dr. Budi',
            },
            format='json',
        )
        self.assertEqual(res_create.status_code, status.HTTP_201_CREATED)
        mut_id = res_create.data['id']
        self.assertTrue(res_create.data['nomor_mutasi'].startswith('MUT-'))
        self.assertEqual(res_create.data['status'], 'menunggu_verifikasi')

        # Duplikat mutasi aktif pada aset yang sama ditolak 400
        res_dup = self.client.post(
            '/api/aset/mutasi/',
            {
                'aset': aset.id,
                'unit_tujuan': unit_tujuan.id,
                'alasan_mutasi': 'Duplikat',
            },
            format='json',
        )
        self.assertEqual(res_dup.status_code, status.HTTP_400_BAD_REQUEST)

        # Non-admin mencoba setujui -> 403
        self.assertEqual(
            self.client.post(f'/api/aset/mutasi/{mut_id}/setujui/', {}, format='json').status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # 3. Admin menyetujui dengan langsung_selesai=False -> disetujui, lalu serah_terima -> selesai
        self.client.force_authenticate(user=self.admin)
        res_app = self.client.post(
            f'/api/aset/mutasi/{mut_id}/setujui/',
            {'langsung_selesai': False, 'catatan_persetujuan': 'Disetujui Kasi Umum'},
            format='json',
        )
        self.assertEqual(res_app.status_code, status.HTTP_200_OK)
        self.assertEqual(res_app.data['status'], 'disetujui')

        res_st = self.client.post(
            f'/api/aset/mutasi/{mut_id}/serah_terima/',
            {'tanggal_serah_terima': '2026-12-02'},
            format='json',
        )
        self.assertEqual(res_st.status_code, status.HTTP_200_OK)
        self.assertEqual(res_st.data['status'], 'selesai')

        aset.refresh_from_db()
        self.assertEqual(aset.unit_id, unit_tujuan.id)
        self.assertEqual(aset.ruangan_id, ruangan_tujuan.id)
        self.assertTrue(
            AsetRiwayat.objects.filter(
                aset=aset,
                aksi='mutasi_ruangan',
                catatan__contains=res_create.data['nomor_mutasi'],
            ).exists()
        )

        # 4. Uji tolak mutasi baru wajib alasan
        res_create2 = self.client.post(
            '/api/aset/mutasi/',
            {
                'aset': aset.id,
                'unit_tujuan': self.unit.id,
                'ruangan_tujuan': self.ruangan.id,
                'alasan_mutasi': 'Kembali ke poli',
            },
            format='json',
        )
        self.assertEqual(res_create2.status_code, status.HTTP_201_CREATED)
        mut2_id = res_create2.data['id']
        self.assertEqual(
            self.client.post(f'/api/aset/mutasi/{mut2_id}/tolak/', {'catatan_persetujuan': ''}, format='json').status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        res_tolak = self.client.post(
            f'/api/aset/mutasi/{mut2_id}/tolak/',
            {'catatan_persetujuan': 'Masih diperlukan di IGD'},
            format='json',
        )
        self.assertEqual(res_tolak.status_code, status.HTTP_200_OK)
        self.assertEqual(res_tolak.data['status'], 'ditolak')

    def test_peminjaman_aset_workflow_overdue_and_return(self):
        unit_peminjam = Unit.objects.create(nama='OK Bedah Pinjam Test', is_active=True)
        aset = Aset.objects.create(
            jenis=self.jenis,
            kode_aset='TST_AM-TST_USG-2026-0096',
            deskripsi='Patient Monitor Pinjam',
            merk='Philips',
            spesifikasi='MP20',
            unit=self.unit,
            ruangan=self.ruangan,
            lokasi_teks='Poli',
            status_kelayakan='A',
            status_aset='aktif',
            status_kepemilikan='milik_rs',
            status_verifikasi='terverifikasi',
        )

        # 1. Validasi tanggal rencana kembali < tanggal pinjam ditolak 400
        self.client.force_authenticate(user=self.staff)
        today = timezone.now().date()
        res_bad_dt = self.client.post(
            '/api/aset/peminjaman/',
            {
                'aset': aset.id,
                'peminjam_tipe': 'internal',
                'unit_peminjam': unit_peminjam.id,
                'nama_peminjam': 'Ns. Rina',
                'tanggal_pinjam': today.isoformat(),
                'tanggal_rencana_kembali': (today - timedelta(days=1)).isoformat(),
                'keperluan': 'Backup tindakan OK',
            },
            format='json',
        )
        self.assertEqual(res_bad_dt.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('tanggal_rencana_kembali', res_bad_dt.data)

        # 2. Pengajuan valid dengan tanggal kembali kemarin (supaya nanti terlambat setelah disetujui)
        yesterday = (today - timedelta(days=1)).isoformat()
        two_days_ago = (today - timedelta(days=3)).isoformat()
        res_pjm = self.client.post(
            '/api/aset/peminjaman/',
            {
                'aset': aset.id,
                'peminjam_tipe': 'internal',
                'unit_peminjam': unit_peminjam.id,
                'nama_peminjam': 'Ns. Rina',
                'tanggal_pinjam': two_days_ago,
                'tanggal_rencana_kembali': yesterday,
                'keperluan': 'Monitoring pasien OK',
            },
            format='json',
        )
        self.assertEqual(res_pjm.status_code, status.HTTP_201_CREATED)
        pjm_id = res_pjm.data['id']
        self.assertTrue(res_pjm.data['nomor_peminjaman'].startswith('PJM-'))

        # Admin menyetujui -> aset berstatus dipinjamkan
        self.client.force_authenticate(user=self.admin)
        res_app = self.client.post(f'/api/aset/peminjaman/{pjm_id}/setujui/', {'catatan_persetujuan': 'OK'}, format='json')
        self.assertEqual(res_app.status_code, status.HTTP_200_OK)
        self.assertEqual(res_app.data['status'], 'dipinjam')
        aset.refresh_from_db()
        self.assertEqual(aset.status_aset, 'dipinjamkan')

        # Mutasi maupun pinjam ulang saat dipinjamkan ditolak 400
        self.assertEqual(
            self.client.post(
                '/api/aset/mutasi/',
                {'aset': aset.id, 'unit_tujuan': unit_peminjam.id, 'alasan_mutasi': 'Pindah'},
                format='json',
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        # Terdeteksi di dashboard_summary & peminjaman_aktif detail aset
        res_sum = self.client.get('/api/aset/aset/dashboard_summary/')
        self.assertEqual(res_sum.data['peminjaman_aktif_count'], 1)
        self.assertEqual(res_sum.data['peminjaman_terlambat_count'], 1)
        res_det = self.client.get(f'/api/aset/aset/{aset.id}/')
        self.assertEqual(res_det.data['peminjaman_aktif']['nomor_peminjaman'], res_pjm.data['nomor_peminjaman'])
        self.assertEqual(res_det.data['peminjaman_aktif']['status_tempo'], 'terlambat')

        # 3. Kembalikan kondisi B -> aset kembali aktif
        res_ret = self.client.post(
            f'/api/aset/peminjaman/{pjm_id}/kembalikan/',
            {'tanggal_kembali_aktual': today.isoformat(), 'kondisi_kembali': 'B', 'catatan_kembali': 'Baik'},
            format='multipart',
        )
        self.assertEqual(res_ret.status_code, status.HTTP_200_OK)
        self.assertEqual(res_ret.data['status'], 'dikembalikan')
        aset.refresh_from_db()
        self.assertEqual(aset.status_aset, 'aktif')
        self.assertEqual(aset.status_kelayakan, 'B')

        # 4. Pinjam lagi lalu kembalikan kondisi E -> aset dihentikan (tidak_digunakan)
        res_pjm2 = self.client.post(
            '/api/aset/peminjaman/',
            {
                'aset': aset.id,
                'peminjam_tipe': 'eksternal',
                'nama_peminjam': 'Bakti Sosial RS',
                'tanggal_pinjam': today.isoformat(),
                'tanggal_rencana_kembali': (today + timedelta(days=2)).isoformat(),
                'keperluan': 'Kegiatan baksos',
            },
            format='json',
        )
        pjm2_id = res_pjm2.data['id']
        self.client.post(f'/api/aset/peminjaman/{pjm2_id}/setujui/', {}, format='json')
        res_ret_bad = self.client.post(
            f'/api/aset/peminjaman/{pjm2_id}/kembalikan/',
            {'kondisi_kembali': 'E', 'catatan_kembali': 'Terjatuh saat baksos'},
            format='multipart',
        )
        self.assertEqual(res_ret_bad.status_code, status.HTTP_200_OK)
        aset.refresh_from_db()
        self.assertEqual(aset.status_aset, 'tidak_digunakan')
        self.assertEqual(aset.status_kelayakan, 'E')

    def test_penghapusan_aset_full_lifecycle_and_b3_archive(self):
        """
        Verifikasi workflow Penghapusan Aset (Fase 4 Pedoman):
        usulan -> masking finansial non-keuangan -> validasi wajib catatan limbah B3 ->
        nilai tim -> persetujuan Direktur -> eksekusi + arsip AsetDokumen + AsetRiwayat -> status afkir.
        """
        from django.core.files.uploadedfile import SimpleUploadedFile
        from .models import AsetDokumen, AsetRiwayat

        self.client.force_authenticate(user=self.admin)
        payload = self._valid_asset_payload(
            deskripsi='Infusion Pump Rusak',
            status_kelayakan='E',
            bulan_perolehan='2022-01-01',
            harga_perolehan='12000000',
        )
        res_aset = self.client.post('/api/aset/aset/', payload, format='multipart')
        self.assertEqual(res_aset.status_code, status.HTTP_201_CREATED)
        aset_id = res_aset.data['id']
        self.client.post(f'/api/aset/aset/{aset_id}/verifikasi/', {'status_verifikasi': 'terverifikasi'}, format='json')

        # 1. Staff unit mengajukan penghapusan metode limbah B3
        self.client.force_authenticate(user=self.staff)
        res_usulan = self.client.post(
            '/api/aset/penghapusan/',
            {
                'aset': aset_id,
                'alasan': 'rusak_berat',
                'metode_penghapusan': 'limbah_b3',
                'uraian_alasan': 'Mainboard terbakar dan biaya servis melebihi harga baru',
            },
            format='json',
        )
        self.assertEqual(res_usulan.status_code, status.HTTP_201_CREATED)
        hps_id = res_usulan.data['id']
        self.assertTrue(res_usulan.data['nomor_penghapusan'].startswith('HPS-'))
        self.assertTrue(res_usulan.data['perlu_limbah_b3'])
        self.assertEqual(res_usulan.data['status'], 'menunggu_penilaian')
        # Finansial dimasking untuk non-financial user
        self.assertIsNone(res_usulan.data['harga_perolehan_snapshot'])
        self.assertIsNone(res_usulan.data['nilai_buku_snapshot'])

        # 2. Non-admin tidak boleh menilai
        res_forbid = self.client.post(
            f'/api/aset/penghapusan/{hps_id}/nilai/',
            {'tim_penilai': 'Staff Unit', 'catatan_limbah_b3': 'Ada'},
            format='json',
        )
        self.assertEqual(res_forbid.status_code, status.HTTP_403_FORBIDDEN)

        # 3. Admin menilai tanpa catatan_limbah_b3 -> 400
        self.client.force_authenticate(user=self.admin)
        res_b3_missing = self.client.post(
            f'/api/aset/penghapusan/{hps_id}/nilai/',
            {'tim_penilai': 'Tim Aset RS', 'catatan_penilaian': 'Layak afkir'},
            format='json',
        )
        self.assertEqual(res_b3_missing.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('catatan_limbah_b3', res_b3_missing.data)

        # 4. Admin menilai lengkap
        res_nilai = self.client.post(
            f'/api/aset/penghapusan/{hps_id}/nilai/',
            {
                'tim_penilai': 'Tim Penghapusan IPSRS',
                'catatan_penilaian': 'Tidak ekonomis diperbaiki',
                'catatan_limbah_b3': 'Diserahkan ke vendor pengolah limbah B3 berizin',
                'nilai_taksiran': '0',
            },
            format='json',
        )
        self.assertEqual(res_nilai.status_code, status.HTTP_200_OK)
        self.assertEqual(res_nilai.data['status'], 'dinilai_tim')
        self.assertIsNotNone(res_nilai.data['nilai_buku_snapshot'])

        # 5. Eksekusi sebelum disetujui Direktur -> 400
        res_early_exec = self.client.post(f'/api/aset/penghapusan/{hps_id}/eksekusi/', {}, format='multipart')
        self.assertEqual(res_early_exec.status_code, status.HTTP_400_BAD_REQUEST)

        # 6. Persetujuan Direktur
        res_acc = self.client.post(
            f'/api/aset/penghapusan/{hps_id}/setujui/',
            {'nomor_sk_persetujuan': 'SK/RSSAMS/DIR/01/2026', 'catatan_persetujuan': 'Disetujui untuk afkir'},
            format='json',
        )
        self.assertEqual(res_acc.status_code, status.HTTP_200_OK)
        self.assertEqual(res_acc.data['status'], 'disetujui_direktur')

        # 7. Eksekusi + lampiran bukti diarsipkan ke AsetDokumen
        ba_file = SimpleUploadedFile('ba_hapus_test.pdf', b'%PDF-1.4\n%%EOF\n', content_type='application/pdf')
        res_exec = self.client.post(
            f'/api/aset/penghapusan/{hps_id}/eksekusi/',
            {
                'pelaksana_penghapusan': 'Tim Umum & Kesling',
                'nomor_manifest_b3': 'MNF-2026-001',
                'catatan_pelaksanaan': 'Telah diserahkan ke pengolah B3',
                'dokumen_bukti': ba_file,
                'simpan_ke_dokumen': 'true',
            },
            format='multipart',
        )
        self.assertEqual(res_exec.status_code, status.HTTP_200_OK)
        self.assertEqual(res_exec.data['status'], 'selesai')

        aset_obj = Aset.objects.get(pk=aset_id)
        self.assertEqual(aset_obj.status_aset, 'afkir')
        self.assertTrue(
            AsetRiwayat.objects.filter(aset=aset_obj, aksi='penghapusan', catatan__icontains=res_exec.data['nomor_penghapusan']).exists()
        )
        self.assertTrue(
            AsetDokumen.objects.filter(aset=aset_obj, kategori='bast', nomor_dokumen=res_exec.data['nomor_penghapusan']).exists()
        )

        res_ringkasan = self.client.get('/api/aset/penghapusan/ringkasan/')
        self.assertEqual(res_ringkasan.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(res_ringkasan.data['selesai_tahun_ini_count'], 1)

        res_dash = self.client.get('/api/aset/aset/dashboard_summary/')
        self.assertEqual(res_dash.status_code, status.HTTP_200_OK)
        self.assertEqual(res_dash.data['penghapusan_aktif_count'], 0)

    def test_evaluasi_kpi_tahunan_endpoint(self):
        """
        Verifikasi endpoint Laporan Evaluasi Manajemen Aset Tahunan (Doc #16)
        dan pembatasan akses non-financial viewer.
        """
        today = timezone.localdate()

        self.client.force_authenticate(user=self.staff)
        res_forbid = self.client.get(f'/api/aset/aset/evaluasi-tahunan/?tahun={today.year}')
        self.assertEqual(res_forbid.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=self.admin)
        r_aset = self.client.post(
            '/api/aset/aset/',
            self._valid_asset_payload(deskripsi='Ventilator ICU', perlu_kalibrasi='true'),
            format='multipart',
        )
        self.assertEqual(r_aset.status_code, status.HTTP_201_CREATED)
        self.client.post(f'/api/aset/aset/{r_aset.data["id"]}/verifikasi/', {'status_verifikasi': 'terverifikasi'}, format='json')

        res_eval = self.client.get(f'/api/aset/aset/evaluasi-tahunan/?tahun={today.year}')
        self.assertEqual(res_eval.status_code, status.HTTP_200_OK)
        self.assertEqual(res_eval.data['tahun'], today.year)
        self.assertIn('portofolio', res_eval.data)
        self.assertIn('pemeliharaan', res_eval.data)
        self.assertIn('perbaikan', res_eval.data)
        self.assertIn('sirkulasi_penghapusan', res_eval.data)
        self.assertEqual(len(res_eval.data['matriks_risiko']), 6)
        self.assertGreaterEqual(len(res_eval.data['rekomendasi']), 1)
        self.assertGreaterEqual(res_eval.data['portofolio']['total_terverifikasi'], 1)

    def test_delete_aset_restricted_to_super_admin(self):
        User = get_user_model()
        aset_manager = User.objects.create_user(
            username='aset_mgr_no_delete',
            password='password123',
            unit=self.unit,
            role='manajer',
            is_aset_admin=True,
            is_superuser=False,
        )

        self.client.force_authenticate(user=aset_manager)
        res_create = self.client.post(
            '/api/aset/aset/',
            self._valid_asset_payload(deskripsi='Salah Input AC'),
            format='multipart',
        )
        self.assertEqual(res_create.status_code, status.HTTP_201_CREATED)
        aset_id = res_create.data['id']

        res_forbid_mgr = self.client.delete(f'/api/aset/aset/{aset_id}/')
        self.assertEqual(res_forbid_mgr.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=self.staff)
        res_forbid_staff = self.client.delete(f'/api/aset/aset/{aset_id}/')
        self.assertEqual(res_forbid_staff.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=self.admin)
        res_super_del = self.client.delete(f'/api/aset/aset/{aset_id}/')
        self.assertEqual(res_super_del.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Aset.objects.filter(pk=aset_id).exists())

    def test_multiselect_status_filters_across_aset_endpoints(self):
        from .models import AsetMutasi, AsetPeminjaman, AsetPenghapusan

        unit_tujuan = Unit.objects.create(nama='Unit Tujuan Multi')

        self.client.force_authenticate(user=self.admin)
        a_lengkap = Aset.objects.create(
            kode_aset='TST_AM-TST_USG-2025-9001',
            jenis=self.jenis,
            deskripsi='Alat Lengkap',
            merk='Mindray',
            spesifikasi='Std',
            unit=self.unit,
            ruangan=self.ruangan,
            lokasi_teks='Poli',
            status_kelayakan='A',
            status_aset='aktif',
            status_kepemilikan='milik_rs',
            status_data='lengkap',
            status_verifikasi='terverifikasi',
            bulan_perolehan=date(2025, 1, 1),
            harga_perolehan=Decimal('1000000.00'),
            created_by=self.admin,
        )
        a_belum = Aset.objects.create(
            kode_aset='TST_AM-TST_USG-2025-9002',
            jenis=self.jenis,
            deskripsi='Alat Belum Lengkap',
            merk='Mindray',
            spesifikasi='Std',
            unit=self.unit,
            ruangan=self.ruangan,
            lokasi_teks='Poli',
            status_kelayakan='B',
            status_aset='aktif',
            status_kepemilikan='milik_rs',
            status_data='belum_lengkap',
            status_verifikasi='terverifikasi',
            created_by=self.admin,
        )

        res_data_multi = self.client.get('/api/aset/aset/?status_verifikasi=terverifikasi&status_data=lengkap,belum_lengkap')
        self.assertEqual(res_data_multi.status_code, status.HTTP_200_OK)
        self.assertEqual({x['id'] for x in self._extract_list(res_data_multi.data)}, {a_lengkap.id, a_belum.id})

        res_data_one = self.client.get('/api/aset/aset/?status_verifikasi=terverifikasi&status_data=belum_lengkap')
        self.assertEqual(res_data_one.status_code, status.HTTP_200_OK)
        self.assertEqual({x['id'] for x in self._extract_list(res_data_one.data)}, {a_belum.id})

        AsetMutasi.objects.create(
            nomor_mutasi='MUT-TST-0001',
            aset=a_lengkap, unit_asal=self.unit, unit_tujuan=unit_tujuan,
            tanggal_pengajuan=date.today(), status='menunggu_verifikasi', diajukan_oleh=self.admin,
        )
        AsetMutasi.objects.create(
            nomor_mutasi='MUT-TST-0002',
            aset=a_belum, unit_asal=self.unit, unit_tujuan=unit_tujuan,
            tanggal_pengajuan=date.today(), status='ditolak', diajukan_oleh=self.admin,
        )
        AsetMutasi.objects.create(
            nomor_mutasi='MUT-TST-0003',
            aset=a_lengkap, unit_asal=self.unit, unit_tujuan=unit_tujuan,
            tanggal_pengajuan=date.today(), status='dibatalkan', diajukan_oleh=self.admin,
        )
        res_mut = self.client.get('/api/aset/mutasi/?status=menunggu_verifikasi,ditolak')
        self.assertEqual(res_mut.status_code, status.HTTP_200_OK)
        self.assertEqual({x['status'] for x in self._extract_list(res_mut.data)}, {'menunggu_verifikasi', 'ditolak'})

        AsetPeminjaman.objects.create(
            nomor_peminjaman='PJM-TST-0001',
            aset=a_lengkap, unit_pemilik=self.unit, peminjam_tipe='internal', unit_peminjam=unit_tujuan,
            nama_peminjam='Budi', keperluan='Pinjam test 1',
            tanggal_pinjam=date.today(), tanggal_rencana_kembali=date.today() + timedelta(days=3),
            status='menunggu_persetujuan', diajukan_oleh=self.admin,
        )
        AsetPeminjaman.objects.create(
            nomor_peminjaman='PJM-TST-0002',
            aset=a_belum, unit_pemilik=self.unit, peminjam_tipe='internal', unit_peminjam=unit_tujuan,
            nama_peminjam='Sari', keperluan='Pinjam test 2',
            tanggal_pinjam=date.today(), tanggal_rencana_kembali=date.today() + timedelta(days=3),
            status='dipinjam', diajukan_oleh=self.admin,
        )
        AsetPeminjaman.objects.create(
            nomor_peminjaman='PJM-TST-0003',
            aset=a_lengkap, unit_pemilik=self.unit, peminjam_tipe='internal', unit_peminjam=unit_tujuan,
            nama_peminjam='Rudi', keperluan='Pinjam test 3',
            tanggal_pinjam=date.today(), tanggal_rencana_kembali=date.today() + timedelta(days=3),
            status='ditolak', diajukan_oleh=self.admin,
        )
        res_pjm = self.client.get('/api/aset/peminjaman/?status=menunggu_persetujuan,dipinjam')
        self.assertEqual(res_pjm.status_code, status.HTTP_200_OK)
        self.assertEqual({x['status'] for x in self._extract_list(res_pjm.data)}, {'menunggu_persetujuan', 'dipinjam'})

        AsetPenghapusan.objects.create(
            nomor_penghapusan='HPS-TST-0001',
            aset=a_lengkap, tanggal_usulan=date.today(), alasan='rusak_berat', uraian_alasan='Test 1',
            metode_penghapusan='pemusnahan', status='menunggu_penilaian', diajukan_oleh=self.admin,
        )
        AsetPenghapusan.objects.create(
            nomor_penghapusan='HPS-TST-0002',
            aset=a_belum, tanggal_usulan=date.today(), alasan='hilang_musnah', uraian_alasan='Test 2',
            metode_penghapusan='hapus_hilang', status='disetujui_direktur', diajukan_oleh=self.admin,
        )
        AsetPenghapusan.objects.create(
            nomor_penghapusan='HPS-TST-0003',
            aset=a_lengkap, tanggal_usulan=date.today(), alasan='rusak_berat', uraian_alasan='Test 3',
            metode_penghapusan='pemusnahan', status='ditolak', diajukan_oleh=self.admin,
        )
        res_hps = self.client.get('/api/aset/penghapusan/?status=menunggu_penilaian,disetujui_direktur')
        self.assertEqual(res_hps.status_code, status.HTTP_200_OK)
        self.assertEqual({x['status'] for x in self._extract_list(res_hps.data)}, {'menunggu_penilaian', 'disetujui_direktur'})

    def test_low_value_aset_category_kelompok_and_zero_depreciation(self):
        import importlib
        from django.apps import apps

        self.client.force_authenticate(user=self.admin)

        # Pastikan data seed LVA tersedia (mendukung runner dengan migrasi maupun syncdb)
        # sekaligus memverifikasi fungsi migrasi 0014 bersifat idempoten.
        seed_mod = importlib.import_module('aset.migrations.0014_seed_low_value_aset')
        seed_mod.seed_low_value_aset(apps, None)
        seed_mod.seed_low_value_aset(apps, None)

        self.assertEqual(AsetKategori.objects.filter(kode='LVA').count(), 1)
        self.assertEqual(AsetKelompok.objects.filter(kode='LVA').count(), 1)
        lva_kat = AsetKategori.objects.get(kode='LVA')
        lva_kel = AsetKelompok.objects.get(kode='LVA')
        self.assertFalse(lva_kel.disusutkan)
        self.assertEqual(lva_kel.masa_manfaat_bulan, 0)
        self.assertEqual(lva_kel.tarif_garis_lurus, Decimal('0.00'))

        # Membuat Master Jenis dengan kategori LVA otomatis mengikat kelompok_default = LVA
        res_jenis = self.client.post(
            '/api/aset/jenis/',
            {
                'kategori': lva_kat.id,
                'kode': 'PLST',
                'nama': 'Kursi Plastik Test',
            },
            format='json',
        )
        self.assertEqual(res_jenis.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_jenis.data['kelompok_default'], lva_kel.id)
        self.assertFalse(res_jenis.data['kelompok_disusutkan'])
        self.assertEqual(res_jenis.data['masa_manfaat_bulan'], 0)

        # Mendaftarkan aset LVA bernilai Rp 350.000 tidak menghasilkan penyusutan
        res_aset = self.client.post(
            '/api/aset/aset/',
            self._valid_asset_payload(
                jenis=res_jenis.data['id'],
                deskripsi='Kursi Plastik Ruang Tunggu',
                bulan_perolehan='2025-01-10',
                harga_perolehan='350000',
            ),
            format='multipart',
        )
        self.assertEqual(res_aset.status_code, status.HTTP_201_CREATED)
        self.assertTrue(res_aset.data['kode_aset'].startswith('LVA-PLST-2025-'))
        self.assertEqual(res_aset.data['kelompok'], lva_kel.id)
        self.assertEqual(res_aset.data['masa_manfaat_bulan'], 0)

        res_detail = self.client.get(f'/api/aset/aset/{res_aset.data["id"]}/')
        self.assertEqual(res_detail.status_code, status.HTTP_200_OK)
        self.assertFalse(res_detail.data['kelompok_disusutkan'])
        peny = res_detail.data['penyusutan']
        self.assertFalse(peny['is_calculable'])
        self.assertEqual(peny['beban_bulanan'], 0.0)
        self.assertEqual(peny['akumulasi_penyusutan'], 0.0)
        self.assertEqual(peny['nilai_buku'], 350000.0)

        res_jadwal = self.client.get(f'/api/aset/aset/{res_aset.data["id"]}/jadwal_penyusutan/')
        self.assertEqual(res_jadwal.status_code, status.HTTP_200_OK)
        self.assertFalse(res_jadwal.data['is_calculable'])
        self.assertIn('tidak disusutkan', res_jadwal.data['alasan'].lower())
        self.assertEqual(res_jadwal.data['jadwal_tahunan'], [])

        # Mengubah aset standar (48 bln) menjadi jenis LVA mereset kelompok & masa_manfaat_bulan ke 0
        res_std = self.client.post(
            '/api/aset/aset/',
            self._valid_asset_payload(deskripsi='Barang Ganti Ke LVA'),
            format='multipart',
        )
        self.assertEqual(res_std.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_std.data['masa_manfaat_bulan'], 48)

        res_patch = self.client.patch(
            f'/api/aset/aset/{res_std.data["id"]}/',
            {'jenis': res_jenis.data['id']},
            format='multipart',
        )
        self.assertEqual(res_patch.status_code, status.HTTP_200_OK)
        self.assertEqual(res_patch.data['kelompok'], lva_kel.id)
        self.assertEqual(res_patch.data['masa_manfaat_bulan'], 0)

        res_patch_detail = self.client.get(f'/api/aset/aset/{res_std.data["id"]}/')
        self.assertEqual(res_patch_detail.status_code, status.HTTP_200_OK)
        self.assertFalse(res_patch_detail.data['penyusutan']['is_calculable'])

    def test_master_jenis_kode_max_4_chars_and_migration_shortener(self):
        import importlib
        from django.apps import apps

        self.client.force_authenticate(user=self.admin)

        # Tolak singkatan > 4 huruf dan simbol tidak valid
        for bad_kode in ('TERMO', 'AUTOCL', 'AC-1', 'A B'):
            res_bad = self.client.post(
                '/api/aset/jenis/',
                {
                    'kategori': self.kategori.id,
                    'kelompok_default': self.kelompok.id,
                    'kode': bad_kode,
                    'nama': f'Alat {bad_kode}',
                },
                format='json',
            )
            self.assertEqual(res_bad.status_code, status.HTTP_400_BAD_REQUEST, msg=f'Should reject {bad_kode}')
            self.assertIn('kode', res_bad.data)

        # Terima <= 4 huruf & normalisasi ke huruf kapital
        res_ok = self.client.post(
            '/api/aset/jenis/',
            {
                'kategori': self.kategori.id,
                'kelompok_default': self.kelompok.id,
                'kode': 'term',
                'nama': 'Termometer Uji',
            },
            format='json',
        )
        self.assertEqual(res_ok.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res_ok.data['kode'], 'TERM')

        # Verifikasi fungsi migrasi 0015 menyingkat data eksisting > 4 huruf & sinkronisasi kode_aset
        kat_pe = AsetKategori.objects.create(kode='PE2', nama='Elektronik Short')
        j_auto = AsetJenis.objects.create(
            kategori=kat_pe, kode='AUTOCL', nama='Autoclave', kelompok_default=self.kelompok,
        )
        j_end1 = AsetJenis.objects.create(
            kategori=kat_pe, kode='ENDSET', nama='Endodontic Set', kelompok_default=self.kelompok,
        )
        j_end2 = AsetJenis.objects.create(
            kategori=kat_pe, kode='ENDSE1', nama='Endodonty set', kelompok_default=self.kelompok,
        )
        a_auto = Aset.objects.create(
            jenis=j_auto,
            kode_aset='PE2-AUTOCL-2026-0001',
            deskripsi='Autoclave CSSD',
            merk='Hirayama',
            spesifikasi='50L',
            unit=self.unit,
            ruangan=self.ruangan,
            lokasi_teks='CSSD',
            status_kelayakan='A',
            status_aset='aktif',
            status_kepemilikan='milik_rs',
        )

        mig0015 = importlib.import_module('aset.migrations.0015_shorten_jenis_kode_max4')
        mig0015.shorten_existing_jenis_codes(apps, None)
        mig0015.shorten_existing_jenis_codes(apps, None)  # Idempoten

        for obj in (j_auto, j_end1, j_end2, a_auto):
            obj.refresh_from_db()

        self.assertEqual(j_auto.kode, 'AUTO')
        self.assertLessEqual(len(j_end1.kode), 4)
        self.assertLessEqual(len(j_end2.kode), 4)
        self.assertNotEqual(j_end1.kode, j_end2.kode)
        self.assertEqual(a_auto.kode_aset, 'PE2-AUTO-2026-0001')
        self.assertTrue(
            AsetRiwayat.objects.filter(aset=a_auto, catatan__contains='PE2-AUTOCL-2026-0001 menjadi PE2-AUTO-2026-0001').exists()
        )

    def test_status_kepemilikan_and_status_operasional_restrictions(self):
        """
        Verifikasi pembatasan Status Kepemilikan (hanya Milik RS, Hibah, KSO)
        dan Status Operasional pada form/API aset (hanya Aktif, Dalam Perbaikan, Tidak Digunakan),
        serta perlindungan status workflow (Afkir lewat menu Afkir, Dipinjamkan lewat Peminjaman).
        """
        from django.apps import apps
        import importlib
        from .models import AsetPenghapusan

        self.client.force_authenticate(user=self.admin)

        # 1. Kepemilikan valid: milik_rs, hibah, kso
        for code, expected_label in (('milik_rs', 'Milik RS'), ('hibah', 'Hibah'), ('kso', 'KSO')):
            res_own = self.client.post(
                '/api/aset/aset/',
                self._valid_asset_payload(
                    deskripsi=f'Aset {expected_label}',
                    status_kepemilikan=code,
                ),
                format='multipart',
            )
            self.assertEqual(res_own.status_code, status.HTTP_201_CREATED)
            res_det = self.client.get(f'/api/aset/aset/{res_own.data["id"]}/')
            self.assertEqual(res_det.data['status_kepemilikan'], code)
            self.assertEqual(res_det.data['status_kepemilikan_label'], expected_label)

        # 2. Kepemilikan lama / non-standar ditolak 400
        for bad_own in ('milik_sendiri', 'sewa', 'pinjam_pakai'):
            res_bad_own = self.client.post(
                '/api/aset/aset/',
                self._valid_asset_payload(
                    deskripsi=f'Aset Invalid {bad_own}',
                    status_kepemilikan=bad_own,
                ),
                format='multipart',
            )
            self.assertEqual(res_bad_own.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertIn('status_kepemilikan', res_bad_own.data)

        # 3. Status operasional valid saat create: aktif, dalam_perbaikan, tidak_digunakan
        res_valid_ops = self.client.post(
            '/api/aset/aset/',
            self._valid_asset_payload(
                deskripsi='Aset Standby',
                status_aset='tidak_digunakan',
            ),
            format='multipart',
        )
        self.assertEqual(res_valid_ops.status_code, status.HTTP_201_CREATED)
        aset_id = res_valid_ops.data['id']

        # 4. Tidak boleh set afkir/dijual/hilang/dipinjamkan langsung via POST maupun PATCH aset
        for blocked_status in ('afkir', 'dijual', 'hilang', 'dipinjamkan'):
            res_post_blocked = self.client.post(
                '/api/aset/aset/',
                self._valid_asset_payload(
                    deskripsi=f'Aset Blocked {blocked_status}',
                    status_aset=blocked_status,
                ),
                format='multipart',
            )
            self.assertEqual(res_post_blocked.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertIn('status_aset', res_post_blocked.data)

            res_patch_blocked = self.client.patch(
                f'/api/aset/aset/{aset_id}/',
                {'status_aset': blocked_status},
                format='json',
            )
            self.assertEqual(res_patch_blocked.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertIn('status_aset', res_patch_blocked.data)

        # 5. Jika aset sudah berstatus afkir (misal melalui prosedur menu Penghapusan & Afkir),
        #    edit catatan masih bisa dilakukan, namun status_aset tidak boleh diubah manual ke aktif
        aset_obj = Aset.objects.get(pk=aset_id)
        AsetPenghapusan.objects.create(
            aset=aset_obj,
            alasan='rusak_berat',
            metode_penghapusan='pemusnahan',
            uraian_alasan='Uji afkir',
            status='selesai',
            diajukan_oleh=self.admin,
        )
        aset_obj.status_aset = 'afkir'
        aset_obj.save(update_fields=['status_aset'])

        res_edit_note = self.client.patch(
            f'/api/aset/aset/{aset_id}/',
            {'catatan': 'Sudah diarsipkan berita acara'},
            format='json',
        )
        self.assertEqual(res_edit_note.status_code, status.HTTP_200_OK)
        self.assertEqual(res_edit_note.data['status_aset'], 'afkir')

        res_revert_afkir = self.client.patch(
            f'/api/aset/aset/{aset_id}/',
            {'status_aset': 'aktif'},
            format='json',
        )
        self.assertEqual(res_revert_afkir.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('status_aset', res_revert_afkir.data)

        # 6. Verifikasi fungsi migrasi 0016 mengonversi milik_sendiri / legacy -> milik_rs
        aset_legacy = Aset.objects.create(
            jenis=self.jenis,
            kode_aset='TST_AM-TST_USG-2026-8888',
            deskripsi='Aset Legacy Kepemilikan',
            merk='Mindray',
            spesifikasi='Old',
            unit=self.unit,
            ruangan=self.ruangan,
            lokasi_teks='Poli',
            status_kelayakan='A',
            status_aset='aktif',
            status_kepemilikan='milik_sendiri',
        )
        mig0016 = importlib.import_module('aset.migrations.0016_update_status_kepemilikan_milik_rs')
        mig0016.normalize_status_kepemilikan(apps, None)
        aset_legacy.refresh_from_db()
        self.assertEqual(aset_legacy.status_kepemilikan, 'milik_rs')

    def test_decouple_ruangan_migration_and_cross_unit_usage(self):
        from django.apps import apps
        import importlib

        mig0018 = importlib.import_module('aset.migrations.0018_decouple_asetruangan_from_unit')
        mig0018.deduplicate_and_ensure_poli1(apps, None)
        mig0018.deduplicate_and_ensure_poli1(apps, None)

        poli1_qs = AsetRuangan.objects.filter(nama='Ruang Poli 1', is_active=True)
        self.assertEqual(poli1_qs.count(), 1)
        poli1 = poli1_qs.first()

        # Beberapa unit berbeda (Kebidanan & Rawat Jalan) bebas memakai ruangan yang sama
        unit_bidan, _ = Unit.objects.get_or_create(nama='Kebidanan')
        unit_rajal, _ = Unit.objects.get_or_create(nama='Rawat Jalan')
        self.client.force_authenticate(user=self.admin)

        res_bidan = self.client.post(
            '/api/aset/aset/',
            self._valid_asset_payload(
                unit=unit_bidan.id,
                ruangan=poli1.id,
                lokasi_teks='Poli 1',
                deskripsi='Doppler Janin Poli 1',
            ),
            format='multipart',
        )
        self.assertEqual(res_bidan.status_code, status.HTTP_201_CREATED)

        res_rajal = self.client.post(
            '/api/aset/aset/',
            self._valid_asset_payload(
                unit=unit_rajal.id,
                ruangan=poli1.id,
                lokasi_teks='Poli 1',
                deskripsi='Meja Periksa Poli 1',
            ),
            format='multipart',
        )
        self.assertEqual(res_rajal.status_code, status.HTTP_201_CREATED)

        # Pembuatan ruangan baru dengan nama duplikat (case-insensitive) ditolak
        res_dup_room = self.client.post(
            '/api/aset/ruangan/',
            {'nama': 'ruang poli 1', 'lantai_gedung': 'Lantai 1'},
            format='json',
        )
        self.assertEqual(res_dup_room.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('nama', res_dup_room.data)

    @override_settings(GEMINI_API_KEY='test-gemini-key')
    def test_ai_asset_suggestions_web_grounded_and_kelompok_normalization(self):
        from unittest.mock import patch, MagicMock
        from .services import AI_SUGGESTION_CACHE, get_ai_asset_suggestions

        AI_SUGGESTION_CACHE.clear()
        fake_response = MagicMock()
        fake_response.status_code = 200
        fake_response.json.return_value = {
            'candidates': [
                {
                    'content': {
                        'parts': [
                            {
                                'text': '[{"nama": "Cardiotocograph (CTG)", "kode": "CTGMCH", "kategori_kode": "AM", "kelompok_kode": "K2", "penjelasan": "Alat pantau janin"}]'
                            }
                        ]
                    },
                    'groundingMetadata': {
                        'webSearchQueries': ['cardiotocograph medical device']
                    },
                }
            ]
        }

        with patch('aset.services.requests.post', return_value=fake_response) as mock_post:
            result = get_ai_asset_suggestions('CTG Kebidanan')

        self.assertEqual(mock_post.call_count, 1)
        sent_payload = mock_post.call_args.kwargs['json']
        self.assertIn('tools', sent_payload)
        self.assertEqual(result['source'], 'gemini_ai')
        self.assertTrue(result['web_grounded'])
        self.assertEqual(len(result['results']), 1)
        self.assertEqual(result['results'][0]['kode'], 'CTGM')
        self.assertEqual(result['results'][0]['kelompok_kode'], 'KEL2')

        self.client.force_authenticate(user=self.admin)
        res_api = self.client.get('/api/aset/jenis/suggest/', {'q': 'CTG Kebidanan'})
        self.assertEqual(res_api.status_code, status.HTTP_200_OK)
        self.assertEqual(res_api.data['source'], 'gemini_ai')
        self.assertTrue(res_api.data['web_grounded'])

    @override_settings(FILE_UPLOAD_MAX_MEMORY_SIZE=1024, ALLOWED_HOSTS=['*'], MEDIA_ROOT=TEMP_MEDIA_DIR)
    def test_large_temporary_uploaded_file_create_and_update(self):
        from django.test import Client
        from rest_framework_simplejwt.tokens import RefreshToken

        AsetPengaturan.objects.update_or_create(pk=1, defaults={'izinkan_pendaftaran_unit': True})

        big_buf = BytesIO()
        Image.new('RGB', (400, 400), color='green').save(big_buf, format='BMP')
        raw_bytes = big_buf.getvalue()
        self.assertGreater(len(raw_bytes), 2048)

        client = Client()
        for actor, expected_verif in ((self.staff, 'menunggu_verifikasi'), (self.admin, 'terverifikasi')):
            token = str(RefreshToken.for_user(actor).access_token)
            res_create = client.post(
                '/api/aset/aset/',
                {
                    'jenis': self.jenis.id,
                    'deskripsi': f'Foto Besar {actor.username}',
                    'merk': 'Mindray',
                    'spesifikasi': 'High-res',
                    'unit': self.unit.id,
                    'ruangan': self.ruangan.id if actor == self.admin else '',
                    'lokasi_teks': 'Ruang Humas',
                    'status_kelayakan': 'A',
                    'status_aset': 'aktif',
                    'status_kepemilikan': 'milik_rs',
                    'foto_awal': SimpleUploadedFile(f'{actor.username}.bmp', raw_bytes, content_type='image/bmp'),
                },
                HTTP_AUTHORIZATION=f'Bearer {token}',
            )
            self.assertEqual(res_create.status_code, status.HTTP_201_CREATED, res_create.content)
            aset_id = res_create.json()['id']
            self.assertEqual(res_create.json()['status_verifikasi'], expected_verif)

            from django.test.client import encode_multipart, BOUNDARY
            multipart_body = encode_multipart(
                BOUNDARY,
                {
                    'deskripsi': f'Foto Besar Updated {actor.username}',
                    'foto_awal': SimpleUploadedFile(f'upd_{actor.username}.bmp', raw_bytes, content_type='image/bmp'),
                },
            )
            res_patch = client.patch(
                f'/api/aset/aset/{aset_id}/',
                data=multipart_body,
                content_type=f'multipart/form-data; boundary={BOUNDARY}',
                HTTP_AUTHORIZATION=f'Bearer {token}',
            )
            self.assertEqual(res_patch.status_code, status.HTTP_200_OK, res_patch.content)

    def test_compress_uploaded_aset_image_shrinks_oversized_and_preserves_pdf_and_tiny(self):
        from .services import compress_uploaded_aset_image

        big_buf = BytesIO()
        Image.new('RGB', (2400, 1200), color='navy').save(big_buf, format='BMP')
        raw_bmp = big_buf.getvalue()
        uploaded_bmp = SimpleUploadedFile('alat_besar.bmp', raw_bmp, content_type='image/bmp')

        compressed = compress_uploaded_aset_image(uploaded_bmp)
        self.assertTrue(compressed.name.endswith('.jpg'))
        compressed_bytes = compressed.read()
        self.assertLess(len(compressed_bytes), len(raw_bmp))
        with Image.open(BytesIO(compressed_bytes)) as out_img:
            self.assertLessEqual(max(out_img.size), 1920)
            self.assertEqual(out_img.format, 'JPEG')

        tiny_buf = BytesIO()
        Image.new('RGB', (64, 64), color='blue').save(tiny_buf, format='JPEG', quality=80)
        tiny_file = SimpleUploadedFile('kecil.jpg', tiny_buf.getvalue(), content_type='image/jpeg')
        self.assertIs(compress_uploaded_aset_image(tiny_file), tiny_file)

        pdf_file = SimpleUploadedFile('manual.pdf', b'%PDF-1.4\n%test-doc\n', content_type='application/pdf')
        self.assertIs(compress_uploaded_aset_image(pdf_file), pdf_file)

    def test_aset_create_and_kelayakan_avoid_duplicate_disk_files(self):
        import os

        with tempfile.TemporaryDirectory() as tmp_media, override_settings(MEDIA_ROOT=tmp_media):
            self.client.force_authenticate(user=self.admin)
            img_buf = BytesIO()
            Image.new('RGB', (400, 400), color='teal').save(img_buf, format='BMP')
            raw_bytes = img_buf.getvalue()

            res_create = self.client.post(
                '/api/aset/aset/',
                {
                    'jenis': self.jenis.id,
                    'deskripsi': 'Monitor Pasien Single Copy',
                    'merk': 'Mindray',
                    'spesifikasi': 'ICU',
                    'unit': self.unit.id,
                    'ruangan': self.ruangan.id,
                    'lokasi_teks': 'Ruang ICU 1',
                    'status_kelayakan': 'A',
                    'status_aset': 'aktif',
                    'status_kepemilikan': 'milik_rs',
                    'foto_awal': SimpleUploadedFile('awal.bmp', raw_bytes, content_type='image/bmp'),
                    'foto_terkini': SimpleUploadedFile('terkini_sama.bmp', raw_bytes, content_type='image/bmp'),
                },
                format='multipart',
            )
            self.assertEqual(res_create.status_code, status.HTTP_201_CREATED, res_create.content)
            aset = Aset.objects.get(pk=res_create.data['id'])
            self.assertTrue(aset.foto_awal.name.endswith('.jpg'))
            self.assertEqual(aset.foto.name, aset.foto_awal.name)
            self.assertEqual(aset.foto_terkini.name, aset.foto_awal.name)

            files_after_create = [
                os.path.join(root, fname)
                for root, _, fnames in os.walk(tmp_media)
                for fname in fnames
            ]
            self.assertEqual(len(files_after_create), 1)

            kelayakan_buf = BytesIO()
            Image.new('RGB', (400, 400), color='orange').save(kelayakan_buf, format='BMP')
            res_kel = self.client.post(
                f'/api/aset/aset/{aset.id}/update_kelayakan/',
                {
                    'status_kelayakan': 'B',
                    'catatan': 'Kondisi baik setelah kalibrasi',
                    'foto': SimpleUploadedFile('kelayakan.bmp', kelayakan_buf.getvalue(), content_type='image/bmp'),
                },
                format='multipart',
            )
            self.assertEqual(res_kel.status_code, status.HTTP_200_OK, res_kel.content)
            aset.refresh_from_db()
            latest_riwayat = AsetRiwayat.objects.filter(aset=aset).order_by('-id').first()
            self.assertIsNotNone(latest_riwayat)
            self.assertNotEqual(aset.foto_terkini.name, aset.foto_awal.name)
            self.assertEqual(aset.foto.name, aset.foto_terkini.name)
            self.assertEqual(latest_riwayat.foto.name, aset.foto_terkini.name)

            files_after_kelayakan = [
                os.path.join(root, fname)
                for root, _, fnames in os.walk(tmp_media)
                for fname in fnames
            ]
            self.assertEqual(len(files_after_kelayakan), 2)

    def test_optimize_aset_media_dry_run_and_apply(self):
        import os
        from io import StringIO
        from django.core.management import call_command

        with tempfile.TemporaryDirectory() as tmp_media, override_settings(MEDIA_ROOT=tmp_media):
            for sub in ('aset/foto_awal', 'aset/foto', 'aset/foto_terkini', 'aset/perbaikan', 'aset/dokumen'):
                os.makedirs(os.path.join(tmp_media, *sub.split('/')), exist_ok=True)

            dup_buf = BytesIO()
            Image.new('RGB', (320, 240), color='purple').save(dup_buf, format='JPEG', quality=82)
            dup_bytes = dup_buf.getvalue()

            path_awal = 'aset/foto_awal/DUP_A.jpg'
            path_foto = 'aset/foto/DUP_B.jpg'
            path_terkini = 'aset/foto_terkini/DUP_C.jpg'
            for rel_p in (path_awal, path_foto, path_terkini):
                with open(os.path.join(tmp_media, *rel_p.split('/')), 'wb') as fp:
                    fp.write(dup_bytes)

            aset = Aset.objects.create(
                kode_aset='OPT-TEST-0001',
                jenis=self.jenis,
                deskripsi='Aset Duplikat Lama',
                merk='Omron',
                unit=self.unit,
                ruangan=self.ruangan,
                status_kelayakan='A',
                status_aset='aktif',
                status_kepemilikan='milik_rs',
                foto_awal=path_awal,
                foto=path_foto,
                foto_terkini=path_terkini,
            )

            oversized_buf = BytesIO()
            Image.new('RGB', (2400, 1200), color='crimson').save(oversized_buf, format='BMP')
            bmp_rel = 'aset/perbaikan/RUSAK_1.bmp'
            with open(os.path.join(tmp_media, *bmp_rel.split('/')), 'wb') as fp:
                fp.write(oversized_buf.getvalue())

            perbaikan = AsetPerbaikan.objects.create(
                aset=aset,
                pelapor=self.staff,
                rincian_kerusakan='Layar buram',
                foto_kerusakan=bmp_rel,
            )

            pdf_rel = 'aset/dokumen/SK_REKAM.pdf'
            pdf_bytes = b'%PDF-1.4\n%sertifikat\n'
            with open(os.path.join(tmp_media, *pdf_rel.split('/')), 'wb') as fp:
                fp.write(pdf_bytes)
            dok = AsetDokumen.objects.create(
                aset=aset,
                judul='Sertifikat Kalibrasi',
                diunggah_oleh=self.admin,
                file=pdf_rel,
            )

            out_dry = StringIO()
            call_command('optimize_aset_media', '--dry-run', stdout=out_dry)
            self.assertIn('DRY-RUN', out_dry.getvalue())
            self.assertTrue(os.path.isfile(os.path.join(tmp_media, *path_foto.split('/'))))
            self.assertTrue(os.path.isfile(os.path.join(tmp_media, *bmp_rel.split('/'))))
            aset.refresh_from_db()
            self.assertEqual(aset.foto.name, path_foto)

            out_live = StringIO()
            call_command('optimize_aset_media', stdout=out_live)
            self.assertIn('SELESAI', out_live.getvalue())

            aset.refresh_from_db()
            perbaikan.refresh_from_db()
            dok.refresh_from_db()

            # Semua field identik kini mengarah ke canonical path_awal & duplikat di disk terhapus
            self.assertEqual(aset.foto_awal.name, path_awal)
            self.assertEqual(aset.foto.name, path_awal)
            self.assertEqual(aset.foto_terkini.name, path_awal)
            self.assertTrue(os.path.isfile(os.path.join(tmp_media, *path_awal.split('/'))))
            self.assertFalse(os.path.exists(os.path.join(tmp_media, *path_foto.split('/'))))
            self.assertFalse(os.path.exists(os.path.join(tmp_media, *path_terkini.split('/'))))

            # Gambar oversized terkonversi ke JPEG <= 1920px & file .bmp lama terhapus
            self.assertEqual(perbaikan.foto_kerusakan.name, 'aset/perbaikan/RUSAK_1.jpg')
            self.assertFalse(os.path.exists(os.path.join(tmp_media, *bmp_rel.split('/'))))
            jpg_abs = os.path.join(tmp_media, *perbaikan.foto_kerusakan.name.split('/'))
            self.assertTrue(os.path.isfile(jpg_abs))
            with Image.open(jpg_abs) as opt_img:
                self.assertEqual(opt_img.format, 'JPEG')
                self.assertLessEqual(max(opt_img.size), 1920)

            # Dokumen non-gambar (PDF) tetap utuh
            self.assertEqual(dok.file.name, pdf_rel)
            with open(os.path.join(tmp_media, *pdf_rel.split('/')), 'rb') as fp:
                self.assertEqual(fp.read(), pdf_bytes)


@override_settings(ALLOWED_HOSTS=['*'], ASET_QR_BASE_URL='https://simak.rssiaga.id')
class AsetDynamicQrTests(APITestCase):
    def setUp(self):
        User = get_user_model()
        self.unit_a = Unit.objects.create(nama='Poli Bedah QR')
        self.unit_b = Unit.objects.create(nama='Poli Anak QR')
        self.admin = User.objects.create_user(
            username='qr_admin',
            password='password123',
            unit=self.unit_a,
            is_superuser=True,
            is_staff=True,
        )
        self.staff_a = User.objects.create_user(
            username='qr_staff_a',
            password='password123',
            unit=self.unit_a,
        )
        self.staff_b = User.objects.create_user(
            username='qr_staff_b',
            password='password123',
            unit=self.unit_b,
        )
        self.kelompok = AsetKelompok.objects.create(
            kode='QR_K1',
            nama='Kelompok 1 QR',
            masa_manfaat_tahun=4,
            masa_manfaat_bulan=48,
            tarif_garis_lurus=Decimal('25.00'),
        )
        self.kategori = AsetKategori.objects.create(kode='QRAM', nama='Alkes QR')
        self.jenis = AsetJenis.objects.create(
            kategori=self.kategori,
            kode='QRUS',
            nama='USG QR Test',
            kelompok_default=self.kelompok,
        )
        self.ruangan = AsetRuangan.objects.create(nama='Ruang Poli Bedah QR', is_active=True)

        self.aset_verified = Aset.objects.create(
            kode_aset='QRA-QRUS-2026-0001',
            jenis=self.jenis,
            deskripsi='USG Doppler Portable',
            merk='Mindray',
            spesifikasi='DP-10',
            nomor_seri='SN-MINDRAY-999',
            unit=self.unit_a,
            ruangan=self.ruangan,
            lokasi_teks='Ruang Poli Bedah QR',
            status_kelayakan='A',
            status_aset='aktif',
            status_verifikasi='terverifikasi',
            harga_perolehan=Decimal('35000000.00'),
            bulan_perolehan=date(2026, 1, 1),
            kelompok=self.kelompok,
            masa_manfaat_bulan=48,
        )
        self.aset_pending = Aset.objects.create(
            kode_aset='QRA-QRUS-2026-0002',
            jenis=self.jenis,
            deskripsi='Stetoskop Pending Verif',
            unit=self.unit_a,
            ruangan=self.ruangan,
            lokasi_teks='Ruang Poli Bedah QR',
            status_kelayakan='A',
            status_aset='aktif',
            status_verifikasi='menunggu_verifikasi',
            kelompok=self.kelompok,
            masa_manfaat_bulan=48,
        )

    def test_qr_token_auto_generated_and_immutable_on_kode_change(self):
        token_awal = self.aset_verified.qr_token
        self.assertTrue(token_awal)
        self.assertGreaterEqual(len(token_awal), 12)
        self.assertEqual(self.aset_verified.get_qr_url(), f'https://simak.rssiaga.id/qr/a/{token_awal}')

        self.aset_verified.kode_aset = 'QRB-QRUS-2026-0999'
        self.aset_verified.save(update_fields=['kode_aset'])
        self.aset_verified.refresh_from_db()
        self.assertEqual(self.aset_verified.qr_token, token_awal)

    def test_hybrid_qr_lookup_public_vs_stale_token_vs_staff_vs_admin(self):
        url = f'/api/aset/qr/{self.aset_verified.qr_token}/'

        # 1. Publik / Tamu: aman, tanpa serial/foto/harga
        self.client.force_authenticate(user=None)
        res_pub = self.client.get(url)
        self.assertEqual(res_pub.status_code, status.HTTP_200_OK)
        self.assertFalse(res_pub.data['authenticated'])
        self.assertIsNone(res_pub.data['detail'])
        self.assertEqual(res_pub.data['public_info']['kode_aset'], 'QRA-QRUS-2026-0001')
        self.assertEqual(res_pub.data['public_info']['unit_nama'], 'Poli Bedah QR')
        self.assertNotIn('harga_perolehan', res_pub.data['public_info'])
        self.assertNotIn('nomor_seri', res_pub.data['public_info'])

        # 2. Token JWT basi/rusak di header Authorization tidak boleh 401 — fallback ke mode publik
        res_stale = self.client.get(url, HTTP_AUTHORIZATION='Bearer token.rusak.expired')
        self.assertEqual(res_stale.status_code, status.HTTP_200_OK)
        self.assertFalse(res_stale.data['authenticated'])
        self.assertIsNone(res_stale.data['detail'])

        # 3. Staff unit lain: login tapi detail dibatasi
        self.client.force_authenticate(user=self.staff_b)
        res_b = self.client.get(url)
        self.assertEqual(res_b.status_code, status.HTTP_200_OK)
        self.assertTrue(res_b.data['authenticated'])
        self.assertFalse(res_b.data['permissions']['can_view_detail'])
        self.assertIsNone(res_b.data['detail'])

        # 4. Staff unit pemilik: detail muncul & aksi unit aktif, namun finansial disembunyikan
        self.client.force_authenticate(user=self.staff_a)
        res_a = self.client.get(url)
        self.assertEqual(res_a.status_code, status.HTTP_200_OK)
        self.assertTrue(res_a.data['authenticated'])
        self.assertTrue(res_a.data['permissions']['can_view_detail'])
        self.assertTrue(res_a.data['permissions']['can_report_repair'])
        self.assertTrue(res_a.data['permissions']['can_update_kelayakan'])
        self.assertFalse(res_a.data['permissions']['is_financial_viewer'])
        self.assertEqual(res_a.data['detail']['nomor_seri'], 'SN-MINDRAY-999')
        self.assertIsNone(res_a.data['detail']['harga_perolehan'])

        # 5. Admin / Viewer Finansial: nilai aset ikut tampil
        self.client.force_authenticate(user=self.admin)
        res_admin = self.client.get(url)
        self.assertEqual(res_admin.status_code, status.HTTP_200_OK)
        self.assertTrue(res_admin.data['permissions']['is_financial_viewer'])
        self.assertEqual(Decimal(str(res_admin.data['detail']['harga_perolehan'])), Decimal('35000000.00'))

        # 6. Token invalid -> 404
        res_404 = self.client.get('/api/aset/qr/tidakadatoken123/')
        self.assertEqual(res_404.status_code, status.HTTP_404_NOT_FOUND)

    def test_qr_batch_endpoint_filters_verified_and_respects_ids(self):
        self.client.force_authenticate(user=self.admin)
        res_all = self.client.get('/api/aset/aset/qr-batch/')
        self.assertEqual(res_all.status_code, status.HTTP_200_OK)
        self.assertEqual(res_all.data['count'], 1)
        self.assertEqual(res_all.data['skipped_unverified'], 1)
        self.assertEqual(res_all.data['results'][0]['qr_url'], self.aset_verified.get_qr_url())

        res_ids = self.client.get(f'/api/aset/aset/qr-batch/?ids={self.aset_verified.id},{self.aset_pending.id}')
        self.assertEqual(res_ids.status_code, status.HTTP_200_OK)
        self.assertEqual(res_ids.data['count'], 1)
        self.assertEqual(res_ids.data['skipped_unverified'], 1)








