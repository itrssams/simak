from decimal import Decimal
from django.test import SimpleTestCase, TestCase
from django.core.exceptions import ValidationError
from django.utils import timezone

from rest_framework.test import APIClient
from users.models import User, Unit
from gudang.models import (
    Gudang, GolonganBarang, Satuan, Barang, Ruang,
    Permintaan, PermintaanItem, Pengeluaran, PengeluaranItem,
    StokSaldo, StokLedger
)
from gudang.services.stock import StockService
from gudang.services.distribution import DistributionService


class DistributionTestCase(TestCase):
    def setUp(self):
        self.gudang, _ = Gudang.objects.get_or_create(kode='GUDANG-TEST-DIST', defaults={'nama': 'Gudang Test Dist', 'is_default': True})
        self.gol, _ = GolonganBarang.objects.get_or_create(kode='B1-DIST', defaults={'nama': 'ATK Dist', 'prefix_kode': 'B1'})
        self.sat_pcs, _ = Satuan.objects.get_or_create(kode='PCS-DIST', defaults={'nama': 'Pieces'})
        self.ruang, _ = Ruang.objects.get_or_create(kode='R-IGD-TEST', defaults={'nama': 'IGD TEST'})

        self.barang, _ = Barang.objects.get_or_create(
            kode='B1-DIST-01',
            defaults={
                'nama': 'PULPEN STANDAR TEST',
                'golongan': self.gol,
                'satuan_dasar': self.sat_pcs,
                'merk': 'STANDAR'
            }
        )

        StokLedger.objects.filter(barang=self.barang, reversal_of__isnull=False).delete()
        StokLedger.objects.filter(barang=self.barang).delete()
        StokSaldo.objects.filter(barang=self.barang).delete()

        self.user_unit, _ = User.objects.get_or_create(username='petugas_igd', defaults={'role': 'karyawan'})
        self.user_gudang, _ = User.objects.get_or_create(username='petugas_gudang', defaults={'role': 'karyawan'})

    def tearDown(self):
        Pengeluaran.objects.filter(ruang=self.ruang).delete()
        Permintaan.objects.filter(ruang=self.ruang).delete()
        StokLedger.objects.filter(barang=self.barang, reversal_of__isnull=False).delete()
        StokLedger.objects.filter(barang=self.barang).delete()
        StokSaldo.objects.filter(barang=self.barang).delete()

    def test_distribution_flow_with_stock_deduction(self):
        # 1. Isi stok awal barang: 50 PCS @ Rp 3.000
        StockService.record_in(
            barang=self.barang,
            gudang=self.gudang,
            qty=Decimal('50'),
            harga_unit=Decimal('3000'),
            sumber_tipe='INIT',
            sumber_id='1',
            sumber_nomor='INIT-01',
            user=self.user_gudang
        )

        # 2. Ruangan mengajukan permintaan: 10 PCS
        req = DistributionService.create_permintaan(
            ruang=self.ruang,
            items_data=[{
                'barang': self.barang,
                'qty_minta': Decimal('10')
            }],
            user=self.user_unit,
            auto_submit=True
        )

        self.assertEqual(req.status, Permintaan.STATUS_MENUNGGU)
        self.assertTrue(req.nomor.startswith('REQ-'))

        # 3. Petugas gudang menyetujui permintaan
        req = DistributionService.approve_permintaan(req, user=self.user_gudang)
        self.assertEqual(req.status, Permintaan.STATUS_DISETUJUI)

        req_item = req.items.first()

        # 4. Buat draft pengeluaran fisik (bon serah terima)
        out = DistributionService.create_pengeluaran(
            ruang=self.ruang,
            permintaan=req,
            gudang=self.gudang,
            items_data=[{
                'barang': self.barang,
                'permintaan_item': req_item,
                'qty': Decimal('10')
            }],
            penerima_nama='Sdr. Budi (Perawat IGD)',
            user=self.user_gudang
        )

        self.assertEqual(out.status, Pengeluaran.STATUS_DRAFT)
        self.assertTrue(out.nomor.startswith('OUT-'))

        # 5. Serah terima fisik & persetujuan pengeluaran (Stok dipotong)
        out = DistributionService.approve_pengeluaran(out, user=self.user_gudang)

        self.assertEqual(out.status, Pengeluaran.STATUS_DISETUJUI)
        self.assertEqual(out.total_nilai, Decimal('30000.00'))  # 10 PCS * Rp 3.000

        # Verifikasi saldo stok berkurang dari 50 menjadi 40
        saldo = StokSaldo.objects.get(barang=self.barang, gudang=self.gudang)
        self.assertEqual(saldo.qty, Decimal('40.000'))
        self.assertEqual(saldo.nilai, Decimal('120000.00'))

        # Verifikasi permintaan berubah menjadi SELESAI
        req.refresh_from_db()
        self.assertEqual(req.status, Permintaan.STATUS_SELESAI)

    def test_out_rejected_if_stock_insufficient(self):
        # Stok awal hanya 5 PCS
        StockService.record_in(
            barang=self.barang,
            gudang=self.gudang,
            qty=Decimal('5'),
            harga_unit=Decimal('3000'),
            sumber_tipe='INIT',
            sumber_id='2',
            sumber_nomor='INIT-02',
            user=self.user_gudang
        )

        # Coba keluarkan 10 PCS -> harus gagal
        out = DistributionService.create_pengeluaran(
            ruang=self.ruang,
            gudang=self.gudang,
            items_data=[{
                'barang': self.barang,
                'qty': Decimal('10')
            }],
            user=self.user_gudang
        )

        with self.assertRaises(ValidationError):
            DistributionService.approve_pengeluaran(out, user=self.user_gudang)

    def test_create_permintaan_auto_resolves_ruang_for_unit_without_ruang(self):
        StockService.record_in(
            barang=self.barang,
            gudang=self.gudang,
            qty=Decimal('10'),
            harga_unit=Decimal('3000'),
            sumber_tipe='INIT',
            sumber_id='3',
            sumber_nomor='INIT-03',
            user=self.user_gudang
        )
        unit_penunjang, _ = Unit.objects.get_or_create(
            nama='Penunjang Medis Test',
            defaults={'kategori': 'bidang', 'is_active': True}
        )
        Ruang.objects.filter(unit=unit_penunjang).delete()
        pemohon, _ = User.objects.get_or_create(
            username='ade_test',
            defaults={'role': 'kepala_seksi', 'unit': unit_penunjang}
        )
        pemohon.unit = unit_penunjang
        pemohon.save(update_fields=['unit'])

        client = APIClient()
        client.force_authenticate(user=pemohon)
        res = client.post(
            '/api/gudang/permintaan/',
            {
                'items': [{'barang': self.barang.id, 'qty_minta': 2, 'satuan': self.sat_pcs.kode}],
                'catatan': 'Kebutuhan unit tanpa ruang awal',
            },
            format='json',
        )
        self.assertEqual(res.status_code, 201, res.content)
        created_ruang = Ruang.objects.filter(unit=unit_penunjang).first()
        self.assertIsNotNone(created_ruang)
        self.assertEqual(res.data['ruang'], created_ruang.id)
        Permintaan.objects.filter(ruang=created_ruang).delete()
        created_ruang.delete()

    def test_zero_stock_split_followup_and_per_item_rejection_flow(self):
        # Siapkan 3 barang:
        # 1) self.barang -> stok 10 (akan di-ACC parsial 4 oleh Mas Febri tanpa backorder)
        # 2) barang_kosong -> stok 0 (akan masuk antrean SEDANG_DIAJUKAN lalu restock & ACC susulan)
        # 3) barang_ditolak -> stok 10 (akan ditolak dengan alasan jelas)
        barang_kosong, _ = Barang.objects.get_or_create(
            kode='B1-DIST-02',
            defaults={'nama': 'TINTA PRINTER TEST', 'golongan': self.gol, 'satuan_dasar': self.sat_pcs, 'merk': 'STD'}
        )
        barang_ditolak, _ = Barang.objects.get_or_create(
            kode='B1-DIST-03',
            defaults={'nama': 'MAP PLASTIK TEST', 'golongan': self.gol, 'satuan_dasar': self.sat_pcs, 'merk': 'STD'}
        )
        StokLedger.objects.filter(barang__in=[barang_kosong, barang_ditolak], reversal_of__isnull=False).delete()
        StokLedger.objects.filter(barang__in=[barang_kosong, barang_ditolak]).delete()
        StokSaldo.objects.filter(barang__in=[barang_kosong, barang_ditolak]).delete()

        default_gudang = Gudang.get_default()
        StockService.record_in(
            barang=self.barang, gudang=default_gudang, qty=Decimal('10'), harga_unit=Decimal('2000'),
            sumber_tipe='INIT', sumber_id='10', sumber_nomor='INIT-10', user=self.user_gudang
        )
        StockService.record_in(
            barang=barang_ditolak, gudang=default_gudang, qty=Decimal('10'), harga_unit=Decimal('1000'),
            sumber_tipe='INIT', sumber_id='11', sumber_nomor='INIT-11', user=self.user_gudang
        )

        # User approver (Mas Febri)
        approver, _ = User.objects.get_or_create(
            username='febri_kasi_test',
            defaults={'role': 'kepala_seksi', 'is_logistik': True}
        )
        approver.role = 'kepala_seksi'
        approver.is_logistik = True
        approver.save(update_fields=['role', 'is_logistik'])

        client = APIClient()
        client.force_authenticate(user=self.user_unit)

        # 1. Unit mengajukan 3 barang termasuk barang_kosong (stok 0) -> HARUS BERHASIL
        res_create = client.post(
            '/api/gudang/permintaan/',
            {
                'ruang': self.ruang.id,
                'items': [
                    {'barang': self.barang.id, 'qty_minta': 8, 'satuan': self.sat_pcs.kode},
                    {'barang': barang_kosong.id, 'qty_minta': 5, 'satuan': self.sat_pcs.kode},
                    {'barang': barang_ditolak.id, 'qty_minta': 3, 'satuan': self.sat_pcs.kode},
                ],
                'catatan': 'Permintaan campuran stok ada dan kosong',
            },
            format='json',
        )
        self.assertEqual(res_create.status_code, 201, res_create.content)
        req_id = res_create.data['id']
        items_by_barang = {it['barang']: it for it in res_create.data['items']}
        pi_ready = items_by_barang[self.barang.id]
        pi_empty = items_by_barang[barang_kosong.id]
        pi_reject = items_by_barang[barang_ditolak.id]

        # 2. Approver (Mas Febri) mencoba Tolak tanpa alasan -> ditolak sistem
        client.force_authenticate(user=approver)
        res_bad_reject = client.post(
            f'/api/gudang/permintaan/{req_id}/approve/',
            {
                'items': [
                    {'id': pi_ready['id'], 'keputusan': 'SETUJUI', 'qty_disetujui': 4},
                    {'id': pi_empty['id'], 'keputusan': 'AJUKAN', 'qty_disetujui': 0},
                    {'id': pi_reject['id'], 'keputusan': 'TOLAK', 'qty_disetujui': 0, 'alasan_tolak': ''},
                ]
            },
            format='json',
        )
        self.assertEqual(res_bad_reject.status_code, 400)

        # 3. Approver memberi keputusan per baris:
        #    - self.barang -> SETUJUI 4 (dari 8 diminta, kontrol ketat tanpa backorder)
        #    - barang_kosong -> AJUKAN (SEDANG_DIAJUKAN)
        #    - barang_ditolak -> TOLAK dengan alasan jelas
        res_acc = client.post(
            f'/api/gudang/permintaan/{req_id}/approve/',
            {
                'items': [
                    {'id': pi_ready['id'], 'keputusan': 'SETUJUI', 'qty_disetujui': 4},
                    {'id': pi_empty['id'], 'keputusan': 'AJUKAN', 'qty_disetujui': 0},
                    {'id': pi_reject['id'], 'keputusan': 'TOLAK', 'qty_disetujui': 0, 'alasan_tolak': 'Tidak sesuai kebutuhan ruang'},
                ]
            },
            format='json',
        )
        self.assertEqual(res_acc.status_code, 200, res_acc.content)
        self.assertEqual(res_acc.data['status'], Permintaan.STATUS_PROSES_SEBAGIAN)
        self.assertTrue(res_acc.data['can_issue'])
        acc_map = {it['id']: it for it in res_acc.data['items']}
        self.assertEqual(acc_map[pi_ready['id']]['status'], PermintaanItem.STATUS_DISETUJUI)
        self.assertEqual(Decimal(str(acc_map[pi_ready['id']]['qty_disetujui'])), Decimal('4'))
        self.assertEqual(acc_map[pi_empty['id']]['status'], PermintaanItem.STATUS_SEDANG_DIAJUKAN)
        self.assertEqual(acc_map[pi_reject['id']]['status'], PermintaanItem.STATUS_DITOLAK)
        self.assertEqual(acc_map[pi_reject['id']]['alasan_tolak'], 'Tidak sesuai kebutuhan ruang')

        # 4. Tahap 1 penyerahan fisik (hanya self.barang qty 4), Permintaan tetap PROSES_SEBAGIAN
        res_serah1 = client.post(
            f'/api/gudang/permintaan/{req_id}/serahkan/',
            {'penerima_nama': 'Ns. Sari IGD'},
            format='json',
        )
        self.assertEqual(res_serah1.status_code, 200, res_serah1.content)
        p1 = res_serah1.data['permintaan']
        self.assertEqual(p1['status'], Permintaan.STATUS_PROSES_SEBAGIAN)
        self.assertFalse(p1['can_issue'])
        self.assertEqual(len(p1['pengeluaran_list']), 1)
        s1_map = {it['id']: it for it in p1['items']}
        self.assertEqual(s1_map[pi_ready['id']]['status'], PermintaanItem.STATUS_SELESAI)
        self.assertEqual(Decimal(str(s1_map[pi_ready['id']]['qty_dikeluarkan'])), Decimal('4'))

        # 5. Alert dashboard: barang_kosong masih awaiting_stock
        res_alerts1 = client.get('/api/gudang/permintaan/procurement-alerts/')
        self.assertEqual(res_alerts1.status_code, 200)
        awaiting_ids = [x['id'] for x in res_alerts1.data['awaiting_stock']]
        self.assertIn(pi_empty['id'], awaiting_ids)

        # 6. Stok barang_kosong masuk via Penerimaan (GRN) -> 3 unit (kurang dari minta 5)
        StockService.record_in(
            barang=barang_kosong, gudang=default_gudang, qty=Decimal('3'), harga_unit=Decimal('50000'),
            sumber_tipe='GRN', sumber_id='99', sumber_nomor='GRN-99', user=approver
        )
        res_alerts2 = client.get('/api/gudang/permintaan/procurement-alerts/')
        ready_ids = [x['id'] for x in res_alerts2.data['ready_for_followup']]
        self.assertIn(pi_empty['id'], ready_ids)

        # 7. Mas Febri melakukan ACC susulan dengan kontrol qty (setujui 2 dari 3 stok tersedia)
        res_followup = client.post(
            f'/api/gudang/permintaan/{req_id}/approve-followup/',
            {
                'items': [
                    {'id': pi_empty['id'], 'keputusan': 'SETUJUI', 'qty_disetujui': 2}
                ]
            },
            format='json',
        )
        self.assertEqual(res_followup.status_code, 200, res_followup.content)
        self.assertEqual(res_followup.data['status'], Permintaan.STATUS_DISETUJUI)
        self.assertTrue(res_followup.data['can_issue'])

        # 8. Tahap 2 penyerahan fisik -> menerbitkan Bon OUT ke-2 & Permintaan resmi SELESAI
        res_serah2 = client.post(
            f'/api/gudang/permintaan/{req_id}/serahkan/',
            {'penerima_nama': 'Ns. Budi IGD'},
            format='json',
        )
        self.assertEqual(res_serah2.status_code, 200, res_serah2.content)
        p2 = res_serah2.data['permintaan']
        self.assertEqual(p2['status'], Permintaan.STATUS_SELESAI)
        self.assertEqual(len(p2['pengeluaran_list']), 2)

        StokLedger.objects.filter(barang__in=[barang_kosong, barang_ditolak], reversal_of__isnull=False).delete()
        StokLedger.objects.filter(barang__in=[barang_kosong, barang_ditolak]).delete()
        StokSaldo.objects.filter(barang__in=[barang_kosong, barang_ditolak]).delete()

    def test_close_procurement_item_resolves_permintaan_status(self):
        barang_kosong, _ = Barang.objects.get_or_create(
            kode='B1-DIST-04',
            defaults={'nama': 'KERTAS HVS TEST', 'golongan': self.gol, 'satuan_dasar': self.sat_pcs, 'merk': 'STD'}
        )
        StokLedger.objects.filter(barang=barang_kosong, reversal_of__isnull=False).delete()
        StokLedger.objects.filter(barang=barang_kosong).delete()
        StokSaldo.objects.filter(barang=barang_kosong).delete()

        approver, _ = User.objects.get_or_create(
            username='febri_kasi_test',
            defaults={'role': 'kepala_seksi', 'is_logistik': True}
        )
        approver.role = 'kepala_seksi'
        approver.is_logistik = True
        approver.save(update_fields=['role', 'is_logistik'])

        req = DistributionService.create_permintaan(
            ruang=self.ruang,
            items_data=[{'barang': barang_kosong, 'qty_minta': Decimal('5')}],
            user=self.user_unit,
            auto_submit=True,
        )
        pi = req.items.first()
        DistributionService.approve_permintaan(
            req,
            user=approver,
            items_approval=[{'id': pi.id, 'keputusan': 'AJUKAN', 'qty_disetujui': 0}],
        )
        req.refresh_from_db()
        self.assertEqual(req.status, Permintaan.STATUS_PROSES_SEBAGIAN)

        client = APIClient()
        client.force_authenticate(user=approver)
        res_close = client.post(
            f'/api/gudang/permintaan/{req.id}/close-item/',
            {'item_id': pi.id, 'alasan': 'Barang dihentikan / tidak diadakan'},
            format='json',
        )
        self.assertEqual(res_close.status_code, 200, res_close.content)
        self.assertEqual(res_close.data['status'], Permintaan.STATUS_DITOLAK)
        self.assertEqual(res_close.data['items'][0]['status'], PermintaanItem.STATUS_BATAL_PENGADAAN)

    def test_unit_and_logistik_can_cancel_unfinished_permintaan(self):
        unit_igd, _ = Unit.objects.get_or_create(nama='UNIT TEST CANCEL IGD')
        unit_lain, _ = Unit.objects.get_or_create(nama='UNIT TEST LAIN')
        self.ruang.unit = unit_igd
        self.ruang.save(update_fields=['unit'])

        creator, _ = User.objects.get_or_create(
            username='pemohon_cancel_test',
            defaults={'role': 'karyawan', 'unit': unit_igd},
        )
        creator.unit = unit_igd
        creator.save(update_fields=['unit'])

        colleague, _ = User.objects.get_or_create(
            username='rekan_cancel_test',
            defaults={'role': 'karyawan', 'unit': unit_igd},
        )
        colleague.unit = unit_igd
        colleague.save(update_fields=['unit'])

        outsider, _ = User.objects.get_or_create(
            username='unit_lain_cancel_test',
            defaults={'role': 'karyawan', 'unit': unit_lain},
        )
        outsider.unit = unit_lain
        outsider.save(update_fields=['unit'])

        approver, _ = User.objects.get_or_create(
            username='approver_cancel_test',
            defaults={'role': 'kepala_seksi', 'is_logistik': True},
        )
        approver.role = 'kepala_seksi'
        approver.is_logistik = True
        approver.save(update_fields=['role', 'is_logistik'])

        StockService.record_in(
            barang=self.barang,
            gudang=self.gudang,
            qty=Decimal('20'),
            harga_unit=Decimal('5000'),
            sumber_tipe='INIT',
            sumber_id='10',
            sumber_nomor='INIT-CANCEL',
            user=approver,
        )

        # 1. Buat & setujui permintaan (belum diserahkan) -> unit rekan sekantor bisa membatalkan
        req = DistributionService.create_permintaan(
            ruang=self.ruang,
            items_data=[{'barang': self.barang, 'qty_minta': Decimal('4')}],
            user=creator,
            auto_submit=True,
        )
        pi = req.items.first()
        DistributionService.approve_permintaan(
            req,
            user=approver,
            items_approval=[{'id': pi.id, 'keputusan': 'SETUJUI', 'qty_disetujui': 4}],
        )

        # Draft bon pengeluaran yang belum disetujui ikut dibatalkan saat permintaan dibatalkan
        draft_out = DistributionService.create_pengeluaran(
            ruang=self.ruang,
            permintaan=req,
            gudang=self.gudang,
            items_data=[{'barang': self.barang, 'permintaan_item': pi, 'qty': Decimal('4')}],
            penerima_nama='Perawat IGD',
            user=approver,
        )

        client_other = APIClient()
        client_other.force_authenticate(user=outsider)
        res_other = client_other.post(
            f'/api/gudang/permintaan/{req.id}/batal/',
            {'alasan': 'Bukan unit kami'},
            format='json',
        )
        self.assertIn(res_other.status_code, (403, 404))

        client_unit = APIClient()
        client_unit.force_authenticate(user=colleague)
        res_list = client_unit.get(f'/api/gudang/permintaan/{req.id}/')
        self.assertEqual(res_list.status_code, 200)
        self.assertTrue(res_list.data['can_cancel'])

        res_cancel = client_unit.post(
            f'/api/gudang/permintaan/{req.id}/batal/',
            {'alasan': 'Salah input barang, diganti amprahan baru'},
            format='json',
        )
        self.assertEqual(res_cancel.status_code, 200, res_cancel.content)
        self.assertEqual(res_cancel.data['status'], Permintaan.STATUS_BATAL)
        self.assertFalse(res_cancel.data['can_cancel'])
        self.assertEqual(res_cancel.data['alasan_tolak'], 'Salah input barang, diganti amprahan baru')

        draft_out.refresh_from_db()
        self.assertEqual(draft_out.status, Pengeluaran.STATUS_BATAL)

        # 2. Permintaan yang sudah SELESAI diserahkan tidak dapat dibatalkan
        req_done = DistributionService.create_permintaan(
            ruang=self.ruang,
            items_data=[{'barang': self.barang, 'qty_minta': Decimal('2')}],
            user=creator,
            auto_submit=True,
        )
        pi_done = req_done.items.first()
        DistributionService.approve_permintaan(
            req_done,
            user=approver,
            items_approval=[{'id': pi_done.id, 'keputusan': 'SETUJUI', 'qty_disetujui': 2}],
        )
        out_done = DistributionService.create_pengeluaran(
            ruang=self.ruang,
            permintaan=req_done,
            gudang=self.gudang,
            items_data=[{'barang': self.barang, 'permintaan_item': pi_done, 'qty': Decimal('2')}],
            penerima_nama='Perawat IGD',
            user=approver,
        )
        DistributionService.approve_pengeluaran(out_done, user=approver)
        req_done.refresh_from_db()
        self.assertEqual(req_done.status, Permintaan.STATUS_SELESAI)

        res_cancel_done = client_unit.post(
            f'/api/gudang/permintaan/{req_done.id}/batal/',
            {'alasan': 'Coba batal setelah selesai'},
            format='json',
        )
        self.assertEqual(res_cancel_done.status_code, 400)

        # 3. Pengeluaran DRAFT dapat dibatalkan, namun Pengeluaran DISETUJUI tidak dapat dibatalkan
        req2 = DistributionService.create_permintaan(
            ruang=self.ruang,
            items_data=[{'barang': self.barang, 'qty_minta': Decimal('1')}],
            user=creator,
            auto_submit=True,
        )
        pi2 = req2.items.first()
        out_draft2 = DistributionService.create_pengeluaran(
            ruang=self.ruang,
            permintaan=req2,
            gudang=self.gudang,
            items_data=[{'barang': self.barang, 'permintaan_item': pi2, 'qty': Decimal('1')}],
            penerima_nama='Perawat IGD',
            user=approver,
        )
        client_logistik = APIClient()
        client_logistik.force_authenticate(user=approver)
        res_out_batal = client_logistik.post(
            f'/api/gudang/pengeluaran/{out_draft2.id}/batal/',
            {'alasan': 'Draft dibatalkan petugas'},
            format='json',
        )
        self.assertEqual(res_out_batal.status_code, 200, res_out_batal.content)
        self.assertEqual(res_out_batal.data['status'], Pengeluaran.STATUS_BATAL)
        self.assertEqual(res_out_batal.data['alasan_batal'], 'Draft dibatalkan petugas')

        res_out_done_batal = client_logistik.post(
            f'/api/gudang/pengeluaran/{out_done.id}/batal/',
            {'alasan': 'Sudah dipotong stok'},
            format='json',
        )
        self.assertEqual(res_out_done_batal.status_code, 400)

    def test_concurrent_duplicate_request_warnings_across_open_statuses(self):
        StockService.record_in(
            barang=self.barang,
            gudang=self.gudang,
            qty=Decimal('100'),
            harga_unit=Decimal('5000'),
            sumber_tipe='INIT',
            sumber_id='99',
            sumber_nomor='INIT-99',
            user=self.user_gudang,
        )

        barang_empty, _ = Barang.objects.get_or_create(
            kode='B1-DIST-EMPTY',
            defaults={'nama': 'AIR MINERAL GALON TEST', 'golongan': self.gol, 'satuan_dasar': self.sat_pcs, 'merk': 'CLEO'}
        )
        StokLedger.objects.filter(barang=barang_empty, reversal_of__isnull=False).delete()
        StokLedger.objects.filter(barang=barang_empty).delete()
        StokSaldo.objects.filter(barang=barang_empty).delete()

        other_ruang, _ = Ruang.objects.get_or_create(kode='R-POLI-TEST', defaults={'nama': 'POLI TEST'})
        approver, _ = User.objects.get_or_create(
            username='approver_dup_test',
            defaults={'role': 'kepala_seksi', 'is_logistik': True},
        )
        approver.role = 'kepala_seksi'
        approver.is_logistik = True
        approver.save(update_fields=['role', 'is_logistik'])

        # 1. UGD mengajukan Cleo 10 pcs (REQ-1 MENUNGGU)
        req1 = DistributionService.create_permintaan(
            ruang=self.ruang,
            items_data=[
                {'barang': self.barang, 'qty_minta': Decimal('10')},
                {'barang': barang_empty, 'qty_minta': Decimal('5')},
            ],
            user=self.user_unit,
            auto_submit=True,
        )

        # Ruangan lain meminta barang yang sama tidak dianggap duplikat untuk UGD
        req_other_ruang = DistributionService.create_permintaan(
            ruang=other_ruang,
            items_data=[{'barang': self.barang, 'qty_minta': Decimal('3')}],
            user=self.user_unit,
            auto_submit=True,
        )

        client = APIClient()
        client.force_authenticate(user=approver)

        # 2. Pre-submit check saat UGD hendak membuat permintaan ke-2 -> mendeteksi REQ-1 status MENUNGGU
        chk1 = client.post(
            '/api/gudang/permintaan/check-duplicates/',
            {'ruang': self.ruang.id, 'barang_ids': [self.barang.id]},
            format='json',
        )
        self.assertEqual(chk1.status_code, 200, chk1.content)
        self.assertTrue(chk1.data['has_duplicates'])
        self.assertEqual(len(chk1.data['duplicates']), 1)
        entry1 = chk1.data['duplicates'][0]['active_requests'][0]
        self.assertEqual(entry1['nomor'], req1.nomor)
        self.assertEqual(entry1['item_status'], PermintaanItem.STATUS_MENUNGGU)
        self.assertEqual(entry1['item_status_label'], 'Menunggu ACC')
        self.assertEqual(entry1['qty_minta'], 10.0)

        # 3. UGD tetap lanjut membuat REQ-2 (Cleo 20 pcs) -> list & detail REQ-2 tampilkan alert REQ-1 (dan sebaliknya)
        req2 = DistributionService.create_permintaan(
            ruang=self.ruang,
            items_data=[{'barang': self.barang, 'qty_minta': Decimal('20')}],
            user=self.user_unit,
            auto_submit=True,
        )

        res_list = client.get(f'/api/gudang/permintaan/?ruang={self.ruang.id}')
        self.assertEqual(res_list.status_code, 200)
        by_id = {r['id']: r for r in res_list.data['results']}
        self.assertEqual(by_id[req2.id]['concurrent_duplicate_count'], 1)
        req2_item = by_id[req2.id]['items'][0]
        self.assertEqual(len(req2_item['concurrent_active_requests']), 1)
        self.assertEqual(req2_item['concurrent_active_requests'][0]['nomor'], req1.nomor)
        self.assertEqual(req2_item['concurrent_active_requests'][0]['item_status_label'], 'Menunggu ACC')

        # 4. REQ-1 disetujui parsial (self.barang DISETUJUI 10 belum diambil, barang_empty SEDANG_DIAJUKAN)
        pi_ready = req1.items.get(barang=self.barang)
        pi_empty = req1.items.get(barang=barang_empty)
        DistributionService.approve_permintaan(
            req1,
            user=approver,
            items_approval=[
                {'id': pi_ready.id, 'keputusan': 'SETUJUI', 'qty_disetujui': 10},
                {'id': pi_empty.id, 'keputusan': 'AJUKAN', 'qty_disetujui': 0},
            ],
        )

        res_detail_req2 = client.get(f'/api/gudang/permintaan/{req2.id}/')
        self.assertEqual(res_detail_req2.status_code, 200)
        conc_after_acc = res_detail_req2.data['items'][0]['concurrent_active_requests'][0]
        self.assertEqual(conc_after_acc['item_status'], PermintaanItem.STATUS_DISETUJUI)
        self.assertEqual(conc_after_acc['item_status_label'], 'Disetujui (Belum Diambil)')
        self.assertEqual(conc_after_acc['sisa_belum_serah'], 10.0)

        # Cek status SEDANG_DIAJUKAN (Menunggu Pengadaan)
        chk_empty = client.post(
            '/api/gudang/permintaan/check-duplicates/',
            {'ruang': self.ruang.id, 'barang_ids': [barang_empty.id]},
            format='json',
        )
        self.assertTrue(chk_empty.data['has_duplicates'])
        self.assertEqual(
            chk_empty.data['duplicates'][0]['active_requests'][0]['item_status_label'],
            'Menunggu Pengadaan',
        )

        # 5. Setelah barang REQ-1 selesai diserahkan fisik (qty_dikeluarkan == qty_disetujui),
        #    self.barang di REQ-1 tidak lagi dianggap gantung meski REQ-1 masih PROSES_SEBAGIAN (karena barang_empty)
        out1 = DistributionService.create_pengeluaran(
            ruang=self.ruang,
            permintaan=req1,
            gudang=self.gudang,
            items_data=[{'barang': self.barang, 'permintaan_item': pi_ready, 'qty': Decimal('10')}],
            penerima_nama='Perawat UGD',
            user=approver,
        )
        DistributionService.approve_pengeluaran(out1, user=approver)

        res_detail_req2_done = client.get(f'/api/gudang/permintaan/{req2.id}/')
        self.assertEqual(res_detail_req2_done.data['concurrent_duplicate_count'], 0)
        self.assertEqual(res_detail_req2_done.data['items'][0]['concurrent_active_requests'], [])

        # Cleanup
        req_other_ruang.delete()
        other_ruang.delete()
        Permintaan.objects.filter(id=req1.id).delete()
        Permintaan.objects.filter(id=req2.id).delete()
        barang_empty.delete()

    def test_reverse_pengeluaran_returns_permintaan_to_siap_serah_and_restores_stock(self):
        StockService.record_in(
            barang=self.barang,
            gudang=self.gudang,
            qty=Decimal('20'),
            harga_unit=Decimal('5000'),
            sumber_tipe='INIT',
            sumber_id='REV-TEST-1',
            sumber_nomor='INIT-REV-1',
            user=self.user_gudang,
        )

        req = DistributionService.create_permintaan(
            ruang=self.ruang,
            items_data=[{'barang': self.barang, 'qty_minta': Decimal('6')}],
            user=self.user_unit,
            auto_submit=True,
        )
        req = DistributionService.approve_permintaan(req, user=self.user_gudang)
        req_item = req.items.first()

        out1 = DistributionService.create_pengeluaran(
            ruang=self.ruang,
            permintaan=req,
            gudang=self.gudang,
            items_data=[{'barang': self.barang, 'permintaan_item': req_item, 'qty': Decimal('6')}],
            penerima_nama='Petugas Unit',
            user=self.user_gudang,
        )
        out1 = DistributionService.approve_pengeluaran(out1, user=self.user_gudang)

        saldo_after_out = StokSaldo.objects.get(barang=self.barang, gudang=self.gudang)
        self.assertEqual(saldo_after_out.qty, Decimal('14.000'))
        req.refresh_from_db()
        req_item.refresh_from_db()
        self.assertEqual(req.status, Permintaan.STATUS_SELESAI)
        self.assertEqual(req_item.status, PermintaanItem.STATUS_SELESAI)
        self.assertEqual(req_item.qty_dikeluarkan, Decimal('6.000'))

        # Reverse pengeluaran karena barang belum diserahkan ke unit
        rev_out = DistributionService.reverse_pengeluaran(
            out1,
            user=self.user_gudang,
            alasan='Barang belum diambil oleh unit',
        )
        self.assertEqual(rev_out.status, Pengeluaran.STATUS_BATAL)
        self.assertEqual(rev_out.alasan_batal, 'Barang belum diambil oleh unit')

        # Stok & ledger REV_OUT pulih sempurna
        saldo_after_rev = StokSaldo.objects.get(barang=self.barang, gudang=self.gudang)
        self.assertEqual(saldo_after_rev.qty, Decimal('20.000'))
        self.assertEqual(saldo_after_rev.nilai, Decimal('100000.00'))
        self.assertEqual(saldo_after_rev.avg_cost, Decimal('5000.0000'))
        rev_ledger = StokLedger.objects.get(jenis='REV_OUT', sumber_nomor=out1.nomor)
        self.assertEqual(rev_ledger.qty_dasar, Decimal('6.000'))
        self.assertEqual(rev_ledger.nilai_total, Decimal('30000.00'))

        # Permintaan & PermintaanItem kembali ke DISETUJUI (Siap Serah)
        req.refresh_from_db()
        req_item.refresh_from_db()
        self.assertEqual(req.status, Permintaan.STATUS_DISETUJUI)
        self.assertEqual(req_item.status, PermintaanItem.STATUS_DISETUJUI)
        self.assertEqual(req_item.qty_dikeluarkan, Decimal('0.000'))

        # Tidak boleh double-reverse
        with self.assertRaises(ValidationError):
            DistributionService.reverse_pengeluaran(rev_out, user=self.user_gudang)

        # Bisa diserahkan ulang lewat serahkan / create_pengeluaran + approve_pengeluaran
        out2 = DistributionService.create_pengeluaran(
            ruang=self.ruang,
            permintaan=req,
            gudang=self.gudang,
            items_data=[{'barang': self.barang, 'permintaan_item': req_item, 'qty': Decimal('6')}],
            penerima_nama='Petugas Unit (Aktual)',
            user=self.user_gudang,
        )
        DistributionService.approve_pengeluaran(out2, user=self.user_gudang)
        req.refresh_from_db()
        self.assertEqual(req.status, Permintaan.STATUS_SELESAI)
        self.assertEqual(StokSaldo.objects.get(barang=self.barang, gudang=self.gudang).qty, Decimal('14.000'))

    def test_kartu_stok_ledger_api_hides_batal_out_and_reversed_out_pair(self):
        StockService.record_in(
            barang=self.barang,
            gudang=self.gudang,
            qty=Decimal('10'),
            harga_unit=Decimal('4000'),
            sumber_tipe='GRN',
            sumber_id='LGR-1',
            sumber_nomor='GRN-LGR-1',
            user=self.user_gudang,
        )

        req = DistributionService.create_permintaan(
            ruang=self.ruang,
            items_data=[{'barang': self.barang, 'qty_minta': Decimal('4')}],
            user=self.user_unit,
            auto_submit=True,
        )
        req = DistributionService.approve_permintaan(req, user=self.user_gudang)
        pi = req.items.first()
        out = DistributionService.create_pengeluaran(
            ruang=self.ruang,
            permintaan=req,
            gudang=self.gudang,
            items_data=[{'barang': self.barang, 'permintaan_item': pi, 'qty': Decimal('4')}],
            penerima_nama='Perawat',
            user=self.user_gudang,
        )
        out = DistributionService.approve_pengeluaran(out, user=self.user_gudang)
        DistributionService.reverse_pengeluaran(out, user=self.user_gudang, alasan='Belum diambil')

        client = APIClient()
        client.force_authenticate(user=self.user_gudang)

        res_default = client.get(f'/api/gudang/ledger/?barang={self.barang.id}')
        self.assertEqual(res_default.status_code, 200)
        rows = res_default.data.get('results', res_default.data)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['jenis'], 'IN')
        self.assertEqual(rows[0]['sumber_nomor'], 'GRN-LGR-1')

        # Audit trail immutable di DB tetap ada & masih bisa diakses dengan include_reversed=1
        res_all = client.get(f'/api/gudang/ledger/?barang={self.barang.id}&include_reversed=1')
        self.assertEqual(res_all.status_code, 200)
        all_rows = res_all.data.get('results', res_all.data)
        self.assertEqual([r['jenis'] for r in all_rows], ['REV_OUT', 'OUT', 'IN'])

    def test_serahkan_supports_zero_and_partial_qty_with_shortage_actions(self):
        barang_b, _ = Barang.objects.get_or_create(
            kode='B1-DIST-ZERO',
            defaults={'nama': 'SPIDOL PAPAN TEST', 'golongan': self.gol, 'satuan_dasar': self.sat_pcs, 'merk': 'STD'},
        )
        StokLedger.objects.filter(barang=barang_b, reversal_of__isnull=False).delete()
        StokLedger.objects.filter(barang=barang_b).delete()
        StokSaldo.objects.filter(barang=barang_b).delete()

        default_gudang = Gudang.get_default()
        StockService.record_in(
            barang=self.barang, gudang=default_gudang, qty=Decimal('20'), harga_unit=Decimal('2000'),
            sumber_tipe='INIT', sumber_id='Z1', sumber_nomor='INIT-Z1', user=self.user_gudang,
        )
        StockService.record_in(
            barang=barang_b, gudang=default_gudang, qty=Decimal('10'), harga_unit=Decimal('3000'),
            sumber_tipe='INIT', sumber_id='Z2', sumber_nomor='INIT-Z2', user=self.user_gudang,
        )

        approver, _ = User.objects.get_or_create(
            username='febri_zero_test',
            defaults={'role': 'kepala_seksi', 'is_logistik': True},
        )
        approver.role = 'kepala_seksi'
        approver.is_logistik = True
        approver.save(update_fields=['role', 'is_logistik'])

        client = APIClient()
        client.force_authenticate(user=approver)

        # Skenario A: 2 item disetujui, saat serahkan barang_b stok ternyata habis -> diisi 0 (TUTUP),
        # barang utama diserahkan 5 -> Bon OUT hanya berisi barang utama, status dokumen SELESAI
        req_a = DistributionService.create_permintaan(
            ruang=self.ruang,
            items_data=[
                {'barang': self.barang, 'qty_minta': Decimal('5')},
                {'barang': barang_b, 'qty_minta': Decimal('10')},
            ],
            user=self.user_unit,
            auto_submit=True,
        )
        req_a = DistributionService.approve_permintaan(req_a, user=approver)
        pi_a1 = req_a.items.get(barang=self.barang)
        pi_a2 = req_a.items.get(barang=barang_b)

        # No-op (semua 0 dengan SISAKAN) ditolak 400
        res_noop = client.post(
            f'/api/gudang/permintaan/{req_a.id}/serahkan/',
            {
                'penerima_nama': '',
                'items': [
                    {'permintaan_item': pi_a1.id, 'qty': 0, 'sisa_action': 'SISAKAN'},
                    {'permintaan_item': pi_a2.id, 'qty': 0, 'sisa_action': 'SISAKAN'},
                ],
            },
            format='json',
        )
        self.assertEqual(res_noop.status_code, 400)

        res_a = client.post(
            f'/api/gudang/permintaan/{req_a.id}/serahkan/',
            {
                'penerima_nama': 'Ns. Ani',
                'items': [
                    {'permintaan_item': pi_a1.id, 'qty': 5, 'sisa_action': 'SISAKAN'},
                    {
                        'permintaan_item': pi_a2.id,
                        'qty': 0,
                        'sisa_action': 'TUTUP',
                        'alasan_sisa': 'Stok fisik spidol kosong saat penyerahan',
                    },
                ],
            },
            format='json',
        )
        self.assertEqual(res_a.status_code, 200, res_a.content)
        self.assertIsNotNone(res_a.data['pengeluaran_id'])
        self.assertEqual(res_a.data['permintaan']['status'], Permintaan.STATUS_SELESAI)
        bon_a = Pengeluaran.objects.get(pk=res_a.data['pengeluaran_id'])
        self.assertEqual(bon_a.items.count(), 1)
        self.assertEqual(bon_a.items.first().barang_id, self.barang.id)
        pi_a2.refresh_from_db()
        self.assertEqual(pi_a2.status, PermintaanItem.STATUS_BATAL_PENGADAAN)
        self.assertEqual(pi_a2.qty_disetujui, Decimal('0.000'))

        # Skenario B: Penyerahan parsial (ACC 10, serah 4 karena stok kurang) + tutup sisa -> SELESAI dgn ACC disinkron ke 4
        req_b = DistributionService.create_permintaan(
            ruang=self.ruang,
            items_data=[{'barang': barang_b, 'qty_minta': Decimal('10')}],
            user=self.user_unit,
            auto_submit=True,
        )
        req_b = DistributionService.approve_permintaan(req_b, user=approver)
        pi_b = req_b.items.first()
        res_b = client.post(
            f'/api/gudang/permintaan/{req_b.id}/serahkan/',
            {
                'penerima_nama': 'Ns. Budi',
                'items': [{'permintaan_item': pi_b.id, 'qty': 4, 'sisa_action': 'TUTUP'}],
            },
            format='json',
        )
        self.assertEqual(res_b.status_code, 200, res_b.content)
        self.assertEqual(res_b.data['permintaan']['status'], Permintaan.STATUS_SELESAI)
        pi_b.refresh_from_db()
        self.assertEqual(pi_b.qty_disetujui, Decimal('4.000'))
        self.assertEqual(pi_b.qty_dikeluarkan, Decimal('4.000'))
        self.assertEqual(pi_b.status, PermintaanItem.STATUS_SELESAI)

        # Skenario C: Semua item diserahkan 0 (tanpa penerima_nama) dialihkan ke PENGADAAN -> tidak terbit Bon OUT,
        # status menjadi PROSES_SEBAGIAN, lalu bisa di-ACC susulan & diserahkan nanti
        req_c = DistributionService.create_permintaan(
            ruang=self.ruang,
            items_data=[{'barang': barang_b, 'qty_minta': Decimal('6')}],
            user=self.user_unit,
            auto_submit=True,
        )
        req_c = DistributionService.approve_permintaan(req_c, user=approver)
        pi_c = req_c.items.first()
        res_c = client.post(
            f'/api/gudang/permintaan/{req_c.id}/serahkan/',
            {
                'penerima_nama': '',
                'items': [{'permintaan_item': pi_c.id, 'qty': 0, 'sisa_action': 'PENGADAAN'}],
            },
            format='json',
        )
        self.assertEqual(res_c.status_code, 200, res_c.content)
        self.assertIsNone(res_c.data['pengeluaran_id'])
        self.assertEqual(res_c.data['permintaan']['status'], Permintaan.STATUS_PROSES_SEBAGIAN)
        pi_c.refresh_from_db()
        self.assertEqual(pi_c.status, PermintaanItem.STATUS_SEDANG_DIAJUKAN)

        # Cleanup
        Pengeluaran.objects.filter(ruang=self.ruang).delete()
        Permintaan.objects.filter(id__in=[req_a.id, req_b.id, req_c.id]).delete()
        StokLedger.objects.filter(barang=barang_b, reversal_of__isnull=False).delete()
        StokLedger.objects.filter(barang=barang_b).delete()
        StokSaldo.objects.filter(barang=barang_b).delete()
        barang_b.delete()

    def test_cancel_item_approval_per_item_actions(self):
        default_gudang = Gudang.get_default()
        StockService.record_in(
            barang=self.barang, gudang=default_gudang, qty=Decimal('15'), harga_unit=Decimal('2500'),
            sumber_tipe='INIT', sumber_id='CA1', sumber_nomor='INIT-CA1', user=self.user_gudang,
        )
        approver, _ = User.objects.get_or_create(
            username='febri_cancel_acc_test',
            defaults={'role': 'kepala_seksi', 'is_logistik': True},
        )
        approver.role = 'kepala_seksi'
        approver.is_logistik = True
        approver.save(update_fields=['role', 'is_logistik'])

        req = DistributionService.create_permintaan(
            ruang=self.ruang,
            items_data=[{'barang': self.barang, 'qty_minta': Decimal('8')}],
            user=self.user_unit,
            auto_submit=True,
        )
        req = DistributionService.approve_permintaan(req, user=approver)
        pi = req.items.first()
        self.assertEqual(req.status, Permintaan.STATUS_DISETUJUI)

        client = APIClient()
        # Non-logistik tidak berhak
        client.force_authenticate(user=self.user_unit)
        res_forbid = client.post(
            f'/api/gudang/permintaan/{req.id}/cancel-item-approval/',
            {'item_id': pi.id, 'action': 'KEMBALIKAN_MENUNGGU'},
            format='json',
        )
        self.assertEqual(res_forbid.status_code, 403)

        # Kembalikan item ke MENUNGGU ACC -> status Permintaan kembali ke MENUNGGU
        client.force_authenticate(user=approver)
        res_revert = client.post(
            f'/api/gudang/permintaan/{req.id}/cancel-item-approval/',
            {'item_id': pi.id, 'action': 'KEMBALIKAN_MENUNGGU', 'alasan': 'Cek ulang stok fisik'},
            format='json',
        )
        self.assertEqual(res_revert.status_code, 200, res_revert.content)
        self.assertEqual(res_revert.data['status'], Permintaan.STATUS_MENUNGGU)
        self.assertEqual(res_revert.data['items'][0]['status'], PermintaanItem.STATUS_MENUNGGU)
        self.assertTrue(res_revert.data['can_approve'])

        # Setujui ulang 8, serahkan sebagian 3, lalu batalkan sisa via cancel-item-approval -> KEMBALIKAN_MENUNGGU ditolak,
        # alihkan ke PENGADAAN berhasil lalu bisa ACC susulan tambahan 2
        req.refresh_from_db()
        req = DistributionService.approve_permintaan(req, user=approver)
        res_part = client.post(
            f'/api/gudang/permintaan/{req.id}/serahkan/',
            {'penerima_nama': 'Ns. Cita', 'items': [{'permintaan_item': pi.id, 'qty': 3, 'sisa_action': 'SISAKAN'}]},
            format='json',
        )
        self.assertEqual(res_part.status_code, 200)

        res_bad_revert = client.post(
            f'/api/gudang/permintaan/{req.id}/cancel-item-approval/',
            {'item_id': pi.id, 'action': 'KEMBALIKAN_MENUNGGU'},
            format='json',
        )
        self.assertEqual(res_bad_revert.status_code, 400)

        res_proc = client.post(
            f'/api/gudang/permintaan/{req.id}/cancel-item-approval/',
            {'item_id': pi.id, 'action': 'PENGADAAN', 'alasan': 'Sisa menunggu stok datang'},
            format='json',
        )
        self.assertEqual(res_proc.status_code, 200, res_proc.content)
        self.assertEqual(res_proc.data['status'], Permintaan.STATUS_PROSES_SEBAGIAN)
        pi.refresh_from_db()
        self.assertEqual(pi.status, PermintaanItem.STATUS_SEDANG_DIAJUKAN)
        self.assertEqual(pi.qty_dikeluarkan, Decimal('3.000'))

        # ACC susulan sisa 2 -> total qty_disetujui menjadi 3 + 2 = 5 -> sisa serah = 2
        res_followup = client.post(
            f'/api/gudang/permintaan/{req.id}/approve-followup/',
            {'items': [{'id': pi.id, 'keputusan': 'SETUJUI', 'qty_disetujui': 2}]},
            format='json',
        )
        self.assertEqual(res_followup.status_code, 200, res_followup.content)
        pi.refresh_from_db()
        self.assertEqual(pi.qty_disetujui, Decimal('5.000'))
        self.assertEqual(res_followup.data['items'][0]['sisa_belum_serah'], 2.0)

        Pengeluaran.objects.filter(ruang=self.ruang).delete()
        Permintaan.objects.filter(id=req.id).delete()

    def test_edit_permintaan_menunggu_and_restrictions(self):
        from django.core.exceptions import PermissionDenied as DjangoPermissionDenied

        unit_poli, _ = Unit.objects.get_or_create(
            nama='Poli Anak Test Edit',
            defaults={'kategori': 'unit', 'is_active': True},
        )
        unit_lain, _ = Unit.objects.get_or_create(
            nama='Unit Farmasi Lain Edit',
            defaults={'kategori': 'unit', 'is_active': True},
        )
        ruang_poli, _ = Ruang.objects.get_or_create(
            kode='R-POLI-EDIT-TST',
            defaults={'nama': 'POLI ANAK EDIT TEST', 'unit': unit_poli},
        )
        if ruang_poli.unit_id != unit_poli.id:
            ruang_poli.unit = unit_poli
            ruang_poli.save(update_fields=['unit'])

        ruang_lain, _ = Ruang.objects.get_or_create(
            kode='R-LAIN-EDIT-TST',
            defaults={'nama': 'FARMASI LAIN EDIT', 'unit': unit_lain},
        )
        if ruang_lain.unit_id != unit_lain.id:
            ruang_lain.unit = unit_lain
            ruang_lain.save(update_fields=['unit'])

        creator, _ = User.objects.get_or_create(username='pemohon_edit_a', defaults={'role': 'karyawan', 'unit': unit_poli})
        creator.unit = unit_poli
        creator.save(update_fields=['unit'])

        teammate, _ = User.objects.get_or_create(username='pemohon_edit_b', defaults={'role': 'karyawan', 'unit': unit_poli})
        teammate.unit = unit_poli
        teammate.save(update_fields=['unit'])

        outsider, _ = User.objects.get_or_create(username='outsider_edit_u', defaults={'role': 'karyawan', 'unit': unit_lain})
        outsider.unit = unit_lain
        outsider.save(update_fields=['unit'])

        approver, _ = User.objects.get_or_create(
            username='approver_edit_tst',
            defaults={'role': 'koordinator', 'is_logistik': True},
        )
        approver.role = 'koordinator'
        approver.is_logistik = True
        approver.save(update_fields=['role', 'is_logistik'])

        barang_kedua, _ = Barang.objects.get_or_create(
            kode='B1-DIST-02',
            defaults={
                'nama': 'SPIDOL TEST EDIT',
                'golongan': self.gol,
                'satuan_dasar': self.sat_pcs,
                'merk': 'SNOWMAN',
            },
        )

        default_gudang = Gudang.get_default()
        StockService.record_in(
            barang=self.barang, gudang=default_gudang, qty=Decimal('25'), harga_unit=Decimal('3000'),
            sumber_tipe='INIT', sumber_id='ED1', sumber_nomor='INIT-ED1', user=self.user_gudang,
        )

        client = APIClient()
        client.force_authenticate(user=creator)

        # 1. Buat permintaan baru -> status MENUNGGU, can_edit=True
        res_create = client.post(
            '/api/gudang/permintaan/',
            {
                'ruang': ruang_poli.id,
                'catatan': 'Kebutuhan awal',
                'auto_submit': True,
                'items': [{'barang': self.barang.id, 'qty_minta': 5, 'satuan': self.sat_pcs.kode, 'keterangan': 'Hitam'}],
            },
            format='json',
        )
        self.assertEqual(res_create.status_code, 201, res_create.content)
        self.assertEqual(res_create.data['status'], Permintaan.STATUS_MENUNGGU)
        self.assertTrue(res_create.data['can_edit'])
        req_id = res_create.data['id']
        nomor_awal = res_create.data['nomor']

        # 2. Pembuat edit permintaan (ubah catatan & ganti/tambah item) -> 200 OK
        res_put = client.put(
            f'/api/gudang/permintaan/{req_id}/',
            {
                'ruang': ruang_poli.id,
                'catatan': 'Revisi kebutuhan ruang',
                'items': [
                    {'barang': self.barang.id, 'qty_minta': 8, 'satuan': self.sat_pcs.kode, 'keterangan': 'Biru'},
                    {'barang': barang_kedua.id, 'qty_minta': 3, 'satuan': self.sat_pcs.kode, 'keterangan': 'Baru tambah'},
                ],
            },
            format='json',
        )
        self.assertEqual(res_put.status_code, 200, res_put.content)
        self.assertEqual(res_put.data['nomor'], nomor_awal)
        self.assertEqual(res_put.data['status'], Permintaan.STATUS_MENUNGGU)
        self.assertEqual(res_put.data['catatan'], 'Revisi kebutuhan ruang')
        self.assertEqual(len(res_put.data['items']), 2)
        self.assertEqual(float(res_put.data['items'][0]['qty_minta']), 8.0)

        # 3. Rekan satu unit juga boleh edit selama masih MENUNGGU
        client.force_authenticate(user=teammate)
        res_patch = client.patch(
            f'/api/gudang/permintaan/{req_id}/',
            {
                'items': [{'barang': self.barang.id, 'qty_minta': 4, 'satuan': self.sat_pcs.kode, 'keterangan': 'Sesuai rekan'}],
            },
            format='json',
        )
        self.assertEqual(res_patch.status_code, 200, res_patch.content)
        self.assertEqual(len(res_patch.data['items']), 1)
        self.assertEqual(float(res_patch.data['items'][0]['qty_minta']), 4.0)

        # Unit non-logistik tidak boleh mengganti ruang ke unit lain
        res_spoof_ruang = client.put(
            f'/api/gudang/permintaan/{req_id}/',
            {
                'ruang': ruang_lain.id,
                'catatan': 'Coba pindah unit',
                'items': [{'barang': self.barang.id, 'qty_minta': 4, 'satuan': self.sat_pcs.kode}],
            },
            format='json',
        )
        self.assertEqual(res_spoof_ruang.status_code, 403)

        # Validasi items kosong & qty <= 0
        res_empty = client.put(
            f'/api/gudang/permintaan/{req_id}/',
            {'catatan': 'Kosong', 'items': []},
            format='json',
        )
        self.assertEqual(res_empty.status_code, 400)

        res_zero = client.put(
            f'/api/gudang/permintaan/{req_id}/',
            {'items': [{'barang': self.barang.id, 'qty_minta': 0}]},
            format='json',
        )
        self.assertEqual(res_zero.status_code, 400)

        # 4. User unit lain ditolak
        req_obj = Permintaan.objects.get(pk=req_id)
        self.assertFalse(DistributionService.can_user_edit_permintaan(outsider, req_obj))
        with self.assertRaises(DjangoPermissionDenied):
            DistributionService.update_permintaan(
                req_obj,
                user=outsider,
                items_data=[{'barang': self.barang.id, 'qty_minta': 1}],
            )

        # 5. Setelah disetujui -> can_edit=False & edit ditolak 400
        req_obj = DistributionService.approve_permintaan(req_obj, user=approver)
        self.assertEqual(req_obj.status, Permintaan.STATUS_DISETUJUI)

        client.force_authenticate(user=creator)
        res_detail_after = client.get(f'/api/gudang/permintaan/{req_id}/')
        self.assertEqual(res_detail_after.status_code, 200)
        self.assertFalse(res_detail_after.data['can_edit'])

        res_edit_after_acc = client.put(
            f'/api/gudang/permintaan/{req_id}/',
            {'items': [{'barang': self.barang.id, 'qty_minta': 9}]},
            format='json',
        )
        self.assertEqual(res_edit_after_acc.status_code, 400)

        # Cleanup
        Permintaan.objects.filter(id=req_id).delete()
        Ruang.objects.filter(id__in=[ruang_poli.id, ruang_lain.id]).delete()
        barang_kedua.delete()


class DistributionStatusFilterTests(SimpleTestCase):
    def test_apply_status_filter_expands_belum_selesai_alias(self):
        from unittest.mock import MagicMock
        from gudang.views.distribution import _apply_status_filter

        qs = MagicMock()
        _apply_status_filter(qs, 'BELUM_SELESAI', ('DRAFT', 'MENUNGGU', 'DISETUJUI', 'PROSES_SEBAGIAN'))
        qs.filter.assert_called_once_with(status__in=['DRAFT', 'MENUNGGU', 'DISETUJUI', 'PROSES_SEBAGIAN'])

        qs_single = MagicMock()
        _apply_status_filter(qs_single, 'BELUM_SELESAI', ('DRAFT',))
        qs_single.filter.assert_called_once_with(status='DRAFT')

    def test_permintaan_and_pengeluaran_belum_selesai_query(self):
        from types import SimpleNamespace
        from unittest.mock import MagicMock, patch
        from rest_framework.request import Request
        from rest_framework.test import APIRequestFactory
        from gudang.views.distribution import PermintaanViewSet, PengeluaranViewSet

        user_logistik = SimpleNamespace(
            id=5, pk=5, username='petugas_filter_gdg',
            is_authenticated=True, is_superuser=False, is_logistik=True, role='karyawan',
        )
        factory = APIRequestFactory()
        req = Request(factory.get('/api/gudang/permintaan/?status=BELUM_SELESAI'))
        req._user = user_logistik
        view = PermintaanViewSet()
        view.request = req
        view.format_kwarg = None

        qs_mock = MagicMock()
        with patch.object(Permintaan.objects, 'select_related') as mock_sr:
            mock_sr.return_value.prefetch_related.return_value.all.return_value = qs_mock
            view.get_queryset()
        qs_mock.filter.assert_called_once_with(
            status__in=[
                Permintaan.STATUS_DRAFT,
                Permintaan.STATUS_MENUNGGU,
                Permintaan.STATUS_DISETUJUI,
                Permintaan.STATUS_PROSES_SEBAGIAN,
            ]
        )

        req_out = Request(factory.get('/api/gudang/pengeluaran/?status=BELUM_SELESAI'))
        req_out._user = user_logistik
        view_out = PengeluaranViewSet()
        view_out.request = req_out
        view_out.format_kwarg = None

        qs_out_mock = MagicMock()
        with patch.object(Pengeluaran.objects, 'select_related') as mock_sr_out:
            mock_sr_out.return_value.prefetch_related.return_value.all.return_value = qs_out_mock
            view_out.get_queryset()
        qs_out_mock.filter.assert_called_once_with(status=Pengeluaran.STATUS_DRAFT)







