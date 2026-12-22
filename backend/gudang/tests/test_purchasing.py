from decimal import Decimal
from django.test import TestCase
from django.core.exceptions import ValidationError
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from users.models import User
from gudang.models import (
    Gudang, GolonganBarang, Satuan, Barang,
    SuratPesanan, SuratPesananItem, Penerimaan, StokSaldo, StokLedger
)
from gudang.services.purchasing import PurchasingService


class PurchasingTestCase(TestCase):
    def setUp(self):
        self.gudang, _ = Gudang.objects.get_or_create(kode='GUDANG-TEST-PO', defaults={'nama': 'Gudang Test PO', 'is_default': True})
        self.gol, _ = GolonganBarang.objects.get_or_create(kode='B1-TEST', defaults={'nama': 'ATK Test', 'prefix_kode': 'B1'})
        self.sat_pcs, _ = Satuan.objects.get_or_create(kode='PCS-TEST', defaults={'nama': 'Pieces'})

        self.barang, _ = Barang.objects.get_or_create(
            kode='B1-9999',
            defaults={
                'nama': 'KERTAS A4 TEST',
                'golongan': self.gol,
                'satuan_dasar': self.sat_pcs,
                'merk': 'SIDU'
            }
        )
        StokSaldo.objects.filter(barang=self.barang).delete()
        StokLedger.objects.filter(barang=self.barang, reversal_of__isnull=False).delete()
        StokLedger.objects.filter(barang=self.barang).delete()

        self.user_maker, _ = User.objects.get_or_create(username='maker_gudang', defaults={'role': 'karyawan'})
        self.user_kasi, _ = User.objects.get_or_create(username='kasi_gudang', defaults={'role': 'kepala_seksi'})

    def tearDown(self):
        Penerimaan.objects.filter(vendor_nama__icontains='PT TOKO ATK MAJU').delete()
        SuratPesanan.objects.filter(vendor_nama__icontains='PT TOKO ATK MAJU').delete()
        StokSaldo.objects.filter(barang=self.barang).delete()
        StokLedger.objects.filter(barang=self.barang, reversal_of__isnull=False).delete()
        StokLedger.objects.filter(barang=self.barang).delete()

    def test_po_workflow_and_approval(self):
        # 1. Create PO (Draft)
        items = [{
            'barang': self.barang,
            'kemasan': 'BOX',
            'isi': Decimal('10'),
            'qty_kemasan': Decimal('5'),  # 50 PCS
            'harga_kemasan': Decimal('100000'),  # Rp 100.000 / BOX = Rp 10.000 / PCS
        }]

        po = PurchasingService.create_po(
            tanggal=timezone.now().date(),
            vendor_nama='PT TOKO ATK MAJU',
            items_data=items,
            user=self.user_maker
        )

        self.assertEqual(po.status, SuratPesanan.STATUS_DRAFT)
        self.assertEqual(po.total_nilai, Decimal('500000.00'))
        self.assertTrue(po.nomor.startswith('PO-'))

        # 2. Submit PO
        po = PurchasingService.submit_po(po, self.user_maker)
        self.assertEqual(po.status, SuratPesanan.STATUS_MENUNGGU)

        # 3. Creator cannot approve their own PO
        with self.assertRaises(ValidationError):
            PurchasingService.approve_po(po, self.user_maker)

        # 4. Kasi can approve PO
        po = PurchasingService.approve_po(po, self.user_kasi)
        self.assertEqual(po.status, SuratPesanan.STATUS_DISETUJUI)
        self.assertEqual(po.approved_by, self.user_kasi)

    def test_grn_approval_increases_stock_independently(self):
        # 1. Buat PO yang disetujui
        po = PurchasingService.create_po(
            tanggal=timezone.now().date(),
            vendor_nama='PT TOKO ATK MAJU',
            items_data=[{
                'barang': self.barang,
                'kemasan': 'BOX',
                'isi': Decimal('10'),
                'qty_kemasan': Decimal('2'),  # 20 PCS
                'harga_kemasan': Decimal('50000'),  # Total Rp 100.000, unit Rp 5.000
            }],
            user=self.user_maker
        )
        PurchasingService.submit_po(po, self.user_maker)
        PurchasingService.approve_po(po, self.user_kasi)

        po_item = po.items.first()

        # 2. Buat Penerimaan (GRN) dari PO
        grn = PurchasingService.create_grn(
            tanggal=timezone.now().date(),
            vendor_nama=po.vendor_nama,
            po=po,
            gudang=self.gudang,
            no_faktur='FAKTUR-001',
            tgl_jatuh_tempo=timezone.now().date(),
            metode_pembayaran='Kredit',
            items_data=[{
                'barang': self.barang,
                'po_item': po_item,
                'kemasan': 'BOX',
                'isi': Decimal('10'),
                'qty_kemasan': Decimal('2'),
                'harga_kemasan': Decimal('50000'),
            }],
            user=self.user_maker
        )

        self.assertEqual(grn.status, Penerimaan.STATUS_DRAFT)

        # 3. Setujui Penerimaan oleh Kasi
        grn = PurchasingService.approve_grn(grn, self.user_kasi)

        self.assertEqual(grn.status, Penerimaan.STATUS_DISETUJUI)

        # Saldo stok harus bertambah 20 PCS @ Rp 5.000
        saldo = StokSaldo.objects.get(barang=self.barang, gudang=self.gudang)
        self.assertEqual(saldo.qty, Decimal('20'))
        self.assertEqual(saldo.nilai, Decimal('100000.00'))
        self.assertEqual(saldo.avg_cost, Decimal('5000.0000'))

        # PO harus berstatus SELESAI karena 20 PCS terpenuhi
        po.refresh_from_db()
        self.assertEqual(po.status, SuratPesanan.STATUS_SELESAI)

    def test_grn_with_discount_rows_prorates_hpp_accurately(self):
        barang_b, _ = Barang.objects.get_or_create(
            kode='B1-9998',
            defaults={
                'nama': 'PULPEN TEST GRN',
                'golongan': self.gol,
                'satuan_dasar': self.sat_pcs,
                'merk': 'STD'
            }
        )
        StokSaldo.objects.filter(barang=barang_b).delete()
        StokLedger.objects.filter(barang=barang_b).delete()

        po = PurchasingService.create_po(
            tanggal=timezone.now().date(),
            vendor_nama='PT TOKO ATK MAJU',
            items_data=[
                {
                    'barang': self.barang,
                    'kemasan': 'BOX',
                    'isi': Decimal('10'),
                    'qty_kemasan': Decimal('1'),  # 10 PCS * 10.000 = 100.000
                    'harga_kemasan': Decimal('100000'),
                },
                {
                    'barang': barang_b,
                    'kemasan': 'BOX',
                    'isi': Decimal('10'),
                    'qty_kemasan': Decimal('2'),  # 20 PCS * 10.000 = 200.000
                    'harga_kemasan': Decimal('100000'),
                },
            ],
            user=self.user_maker
        )
        PurchasingService.submit_po(po, self.user_maker)
        PurchasingService.approve_po(po, self.user_kasi)
        po_items = list(po.items.order_by('id'))

        # Validasi baris diskon tidak lengkap -> gagal
        with self.assertRaises(ValidationError):
            PurchasingService.create_grn(
                tanggal=timezone.now().date(),
                vendor_nama=po.vendor_nama,
                po=po,
                gudang=self.gudang,
                items_data=[
                    {'barang': self.barang, 'po_item': po_items[0], 'kemasan': 'BOX', 'isi': Decimal('10'), 'qty_kemasan': Decimal('1'), 'harga_kemasan': Decimal('100000')},
                ],
                diskon_items=[{'deskripsi': 'Diskon Faktur', 'nilai': 0}],
                user=self.user_maker,
            )

        # Validasi diskon melebihi subtotal bruto -> gagal
        with self.assertRaises(ValidationError):
            PurchasingService.create_grn(
                tanggal=timezone.now().date(),
                vendor_nama=po.vendor_nama,
                po=po,
                gudang=self.gudang,
                items_data=[
                    {'barang': self.barang, 'po_item': po_items[0], 'kemasan': 'BOX', 'isi': Decimal('10'), 'qty_kemasan': Decimal('1'), 'harga_kemasan': Decimal('100000')},
                ],
                diskon_items=[{'deskripsi': 'Diskon Kebesaran', 'nilai': 150000}],
                user=self.user_maker,
            )

        # GRN valid dengan 2 baris diskon (20.000 + 10.000 = 30.000 dari bruto 300.000 -> net 270.000 = 90%)
        grn = PurchasingService.create_grn(
            tanggal=timezone.now().date(),
            vendor_nama=po.vendor_nama,
            po=po,
            gudang=self.gudang,
            no_faktur='FAKTUR-DISC-01',
            metode_pembayaran='Tunai',
            items_data=[
                {'barang': self.barang, 'po_item': po_items[0], 'kemasan': 'BOX', 'isi': Decimal('10'), 'qty_kemasan': Decimal('1'), 'harga_kemasan': Decimal('100000')},
                {'barang': barang_b, 'po_item': po_items[1], 'kemasan': 'BOX', 'isi': Decimal('10'), 'qty_kemasan': Decimal('2'), 'harga_kemasan': Decimal('100000')},
            ],
            diskon_items=[
                {'deskripsi': 'Diskon Rekanan', 'nilai': 20000},
                {'deskripsi': 'Potongan Nota', 'nilai': 10000},
            ],
            user=self.user_maker,
        )
        self.assertEqual(grn.subtotal_bruto, Decimal('300000.00'))
        self.assertEqual(grn.diskon_total, Decimal('30000.00'))
        self.assertEqual(grn.total_nilai, Decimal('270000.00'))
        self.assertEqual(len(grn.diskon_items), 2)

        grn = PurchasingService.approve_grn(grn, self.user_kasi)
        self.assertEqual(grn.status, Penerimaan.STATUS_DISETUJUI)

        saldo_a = StokSaldo.objects.get(barang=self.barang, gudang=self.gudang)
        saldo_b = StokSaldo.objects.get(barang=barang_b, gudang=self.gudang)
        self.assertEqual(saldo_a.nilai, Decimal('90000.00'))
        self.assertEqual(saldo_a.avg_cost, Decimal('9000.0000'))
        self.assertEqual(saldo_b.nilai, Decimal('180000.00'))
        self.assertEqual(saldo_b.avg_cost, Decimal('9000.0000'))
        self.assertEqual(saldo_a.nilai + saldo_b.nilai, grn.total_nilai)

        StokSaldo.objects.filter(barang=barang_b).delete()
        StokLedger.objects.filter(barang=barang_b).delete()

    def test_search_po_by_barang_name_and_deduplication(self):
        barang_kertas_2, _ = Barang.objects.get_or_create(
            kode='B1-9997',
            defaults={
                'nama': 'KERTAS THERMAL ROLL',
                'golongan': self.gol,
                'satuan_dasar': self.sat_pcs,
                'merk': 'OTANI',
            }
        )
        barang_lain, _ = Barang.objects.get_or_create(
            kode='B1-9996',
            defaults={
                'nama': 'PULPEN HITAM TEST',
                'golongan': self.gol,
                'satuan_dasar': self.sat_pcs,
                'merk': 'PILOT',
            }
        )

        # PO 1 memiliki 2 item Kertas sekaligus (harus muncul tepat 1x saat dicari)
        po_kertas = PurchasingService.create_po(
            tanggal=timezone.now().date(),
            vendor_nama='PT TOKO ATK MAJU ALPHA',
            items_data=[
                {'barang': self.barang, 'kemasan': 'BOX', 'isi': Decimal('5'), 'qty_kemasan': Decimal('1'), 'harga_kemasan': Decimal('50000')},
                {'barang': barang_kertas_2, 'kemasan': 'ROLL', 'isi': Decimal('1'), 'qty_kemasan': Decimal('2'), 'harga_kemasan': Decimal('15000')},
            ],
            user=self.user_maker,
        )
        PurchasingService.create_po(
            tanggal=timezone.now().date(),
            vendor_nama='PT TOKO ATK MAJU BETA',
            items_data=[
                {'barang': barang_lain, 'kemasan': 'PCS', 'isi': Decimal('1'), 'qty_kemasan': Decimal('5'), 'harga_kemasan': Decimal('3000')},
            ],
            user=self.user_maker,
        )

        client = APIClient()
        client.force_authenticate(user=self.user_maker)

        res = client.get('/api/gudang/po/', {'search': 'Kertas'})
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        rows = res.data.get('results', res.data)
        self.assertEqual(res.data.get('count', len(rows)), 1)
        self.assertEqual([r['nomor'] for r in rows], [po_kertas.nomor])

        res_multi = client.get('/api/gudang/po/', {'search': 'Kertas Thermal'})
        self.assertEqual(res_multi.status_code, status.HTTP_200_OK)
        rows_multi = res_multi.data.get('results', res_multi.data)
        self.assertEqual([r['nomor'] for r in rows_multi], [po_kertas.nomor])

    def test_grn_with_ppn_and_discount_prorates_hpp_and_reports_accurately(self):
        from keuangan.models import UtangSupplier

        barang_b, _ = Barang.objects.get_or_create(
            kode='B1-9995',
            defaults={
                'nama': 'AMPLOP COKLAT PPN TEST',
                'golongan': self.gol,
                'satuan_dasar': self.sat_pcs,
                'merk': 'PAPERLINE',
            }
        )
        po = PurchasingService.create_po(
            tanggal=timezone.now().date(),
            vendor_nama='PT TOKO ATK MAJU PPN',
            items_data=[
                {'barang': self.barang, 'kemasan': 'BOX', 'isi': Decimal('10'), 'qty_kemasan': Decimal('1'), 'harga_kemasan': Decimal('100000')},
                {'barang': barang_b, 'kemasan': 'BOX', 'isi': Decimal('10'), 'qty_kemasan': Decimal('2'), 'harga_kemasan': Decimal('100000')},
            ],
            user=self.user_maker,
        )
        PurchasingService.submit_po(po, self.user_maker)
        PurchasingService.approve_po(po, self.user_kasi)
        po_items = list(po.items.order_by('id'))

        client = APIClient()
        client.force_authenticate(user=self.user_maker)

        # Persentase PPN invalid (> 100%) -> ditolak 400
        bad_res = client.post('/api/gudang/penerimaan/', {
            'tanggal': str(timezone.now().date()),
            'po_id': po.id,
            'vendor_nama': po.vendor_nama,
            'no_faktur': 'INV-PPN-BAD',
            'metode_pembayaran': 'Kredit',
            'ppn_persen': 120,
            'items': [
                {'barang': self.barang.id, 'po_item': po_items[0].id, 'kemasan': 'BOX', 'isi': 10, 'qty_kemasan': 1, 'harga_kemasan': 100000},
            ],
        }, format='json')
        self.assertEqual(bad_res.status_code, status.HTTP_400_BAD_REQUEST)

        # Subtotal 300.000 - Diskon 30.000 = DPP 270.000 + PPN 11% (29.700) = Total 299.700
        res = client.post('/api/gudang/penerimaan/', {
            'tanggal': str(timezone.now().date()),
            'po_id': po.id,
            'vendor_nama': po.vendor_nama,
            'no_faktur': 'INV-PPN-01',
            'metode_pembayaran': 'Kredit',
            'ppn_persen': 11,
            'diskon_items': [{'deskripsi': 'Diskon 10%', 'nilai': 30000}],
            'items': [
                {'barang': self.barang.id, 'po_item': po_items[0].id, 'kemasan': 'BOX', 'isi': 10, 'qty_kemasan': 1, 'harga_kemasan': 100000},
                {'barang': barang_b.id, 'po_item': po_items[1].id, 'kemasan': 'BOX', 'isi': 10, 'qty_kemasan': 2, 'harga_kemasan': 100000},
            ],
        }, format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Decimal(str(res.data['subtotal_bruto'])), Decimal('300000.00'))
        self.assertEqual(Decimal(str(res.data['diskon_total'])), Decimal('30000.00'))
        self.assertEqual(Decimal(str(res.data['ppn_persen'])), Decimal('11.00'))
        self.assertEqual(Decimal(str(res.data['ppn_nominal'])), Decimal('29700.00'))
        self.assertEqual(Decimal(str(res.data['total_nilai'])), Decimal('299700.00'))

        grn = Penerimaan.objects.get(id=res.data['id'])
        grn = PurchasingService.approve_grn(grn, self.user_kasi)
        self.assertEqual(grn.status, Penerimaan.STATUS_DISETUJUI)

        saldo_a = StokSaldo.objects.get(barang=self.barang, gudang=grn.gudang)
        saldo_b = StokSaldo.objects.get(barang=barang_b, gudang=grn.gudang)
        self.assertEqual(saldo_a.nilai, Decimal('99900.00'))
        self.assertEqual(saldo_a.avg_cost, Decimal('9990.0000'))
        self.assertEqual(saldo_b.nilai, Decimal('199800.00'))
        self.assertEqual(saldo_b.avg_cost, Decimal('9990.0000'))
        self.assertEqual(saldo_a.nilai + saldo_b.nilai, grn.total_nilai)

        utang = UtangSupplier.objects.get(id=grn.utang_supplier_id)
        self.assertEqual(utang.nominal, Decimal('299700.00'))

        lap_res = client.get('/api/gudang/laporan/pembelian_vendor/', {'search': 'INV-PPN-01'})
        self.assertEqual(lap_res.status_code, status.HTTP_200_OK)
        self.assertEqual(Decimal(str(lap_res.data['summary']['total_ppn'])), Decimal('29700.00'))
        self.assertEqual(Decimal(str(lap_res.data['summary']['total_belanja'])), Decimal('299700.00'))

        # Uji PPN-only (tanpa diskon) + jurnal akuntansi CoA seimbang (Debit == Kredit)
        import calendar
        from keuangan.models import Akun, AccountMapping, AccountingPeriod, Jurnal
        today = timezone.now().date()
        last_day = calendar.monthrange(today.year, today.month)[1]
        AccountingPeriod.objects.get_or_create(
            tahun=today.year,
            bulan=today.month,
            defaults={
                'tanggal_mulai': today.replace(day=1),
                'tanggal_selesai': today.replace(day=last_day),
                'status': 'open',
            },
        )
        akun_inv, _ = Akun.objects.get_or_create(
            kode_akun='1140-TEST',
            defaults={'nama_akun': 'Persediaan Test', 'tipe': 'aset_lancar', 'kategori_laporan': 'neraca', 'saldo_normal': 'debit'},
        )
        akun_ap, _ = Akun.objects.get_or_create(
            kode_akun='2110-TEST',
            defaults={'nama_akun': 'Utang Usaha Test', 'tipe': 'kewajiban_lancar', 'kategori_laporan': 'neraca', 'saldo_normal': 'kredit', 'is_reconcilable': True},
        )
        AccountMapping.objects.get_or_create(event_code='GRN_INVENTORY', defaults={'akun': akun_inv})
        AccountMapping.objects.get_or_create(event_code='GRN_AP', defaults={'akun': akun_ap})

        po2 = PurchasingService.create_po(
            tanggal=today,
            vendor_nama='PT TOKO ATK MAJU PPN 2',
            items_data=[
                {'barang': barang_b, 'kemasan': 'BOX', 'isi': Decimal('10'), 'qty_kemasan': Decimal('1'), 'harga_kemasan': Decimal('100000')},
            ],
            user=self.user_maker,
        )
        PurchasingService.submit_po(po2, self.user_maker)
        PurchasingService.approve_po(po2, self.user_kasi)
        po2_item = po2.items.first()

        res_ppn_only = client.post('/api/gudang/penerimaan/', {
            'tanggal': str(today),
            'po_id': po2.id,
            'vendor_nama': po2.vendor_nama,
            'no_faktur': 'INV-PPN-ONLY',
            'metode_pembayaran': 'Kredit',
            'ppn_persen': 11,
            'ppn_nominal': 11005,
            'items': [
                {'barang': barang_b.id, 'po_item': po2_item.id, 'kemasan': 'BOX', 'isi': 10, 'qty_kemasan': 1, 'harga_kemasan': 100000},
            ],
        }, format='json')
        self.assertEqual(res_ppn_only.status_code, status.HTTP_201_CREATED)
        grn2 = Penerimaan.objects.get(id=res_ppn_only.data['id'])
        grn2 = PurchasingService.approve_grn(grn2, self.user_kasi)
        self.assertEqual(grn2.ppn_nominal, Decimal('11005.00'))
        self.assertEqual(grn2.total_nilai, Decimal('111005.00'))

        jurnal = Jurnal.objects.get(source_type='gudang.Penerimaan', source_id=str(grn2.id))
        j_items = list(jurnal.items.all())
        tot_debit = sum(ji.debit for ji in j_items)
        tot_kredit = sum(ji.kredit for ji in j_items)
        self.assertEqual(tot_debit, Decimal('111005.00'))
        self.assertEqual(tot_kredit, Decimal('111005.00'))

        StokSaldo.objects.filter(barang=barang_b).delete()
        StokLedger.objects.filter(barang=barang_b).delete()

    def test_edit_draft_po_only(self):
        barang_b, _ = Barang.objects.get_or_create(
            kode='B1-9994',
            defaults={
                'nama': 'MAP PLASTIK EDIT TEST',
                'golongan': self.gol,
                'satuan_dasar': self.sat_pcs,
                'merk': 'BANTEX',
            }
        )
        po = PurchasingService.create_po(
            tanggal=timezone.now().date(),
            vendor_nama='PT TOKO ATK MAJU DRAFT',
            items_data=[
                {'barang': self.barang, 'kemasan': 'BOX', 'isi': Decimal('5'), 'qty_kemasan': Decimal('2'), 'harga_kemasan': Decimal('10000')},
            ],
            catatan='Catatan awal',
            user=self.user_maker,
        )

        # User biasa bukan pembuat dan bukan logistik -> ditolak 403
        other_user, _ = User.objects.get_or_create(username='non_logistik_edit_po', defaults={'role': 'karyawan'})
        other_client = APIClient()
        other_client.force_authenticate(user=other_user)
        forbid_res = other_client.put(f'/api/gudang/po/{po.id}/', {
            'tanggal': str(po.tanggal),
            'vendor_nama': 'UBAH',
            'items': [{'barang': self.barang.id, 'kemasan': 'BOX', 'isi': 5, 'qty_kemasan': 1, 'harga_kemasan': 5000}],
        }, format='json')
        self.assertEqual(forbid_res.status_code, status.HTTP_403_FORBIDDEN)

        # Pembuat dapat mengedit Draft PO (mengubah vendor, catatan, daftar item & harga koma)
        client = APIClient()
        client.force_authenticate(user=self.user_maker)
        update_payload = {
            'tanggal': str(po.tanggal),
            'vendor_nama': 'PT TOKO ATK MAJU DRAFT REVISI',
            'catatan': 'Catatan revisi',
            'items': [
                {'barang': barang_b.id, 'kemasan': 'PCS', 'isi': 1, 'qty_kemasan': 3, 'harga_kemasan': 6792.5},
            ],
        }
        ok_res = client.put(f'/api/gudang/po/{po.id}/', update_payload, format='json')
        self.assertEqual(ok_res.status_code, status.HTTP_200_OK)
        self.assertEqual(ok_res.data['vendor_nama'], 'PT TOKO ATK MAJU DRAFT REVISI')
        self.assertEqual(ok_res.data['catatan'], 'Catatan revisi')
        self.assertEqual(len(ok_res.data['items']), 1)
        self.assertEqual(ok_res.data['items'][0]['barang'], barang_b.id)
        self.assertEqual(Decimal(str(ok_res.data['total_nilai'])), Decimal('20377.50'))

        # Setelah diajukan (MENUNGGU_APPROVAL) -> edit ditolak 400
        PurchasingService.submit_po(po, self.user_maker)
        blocked_waiting = client.put(f'/api/gudang/po/{po.id}/', update_payload, format='json')
        self.assertEqual(blocked_waiting.status_code, status.HTTP_400_BAD_REQUEST)

        # Setelah ditolak (DITOLAK) -> juga tidak bisa diedit (khusus DRAFT saja)
        PurchasingService.reject_po(po, self.user_kasi, 'Ditolak test')
        blocked_rejected = client.put(f'/api/gudang/po/{po.id}/', update_payload, format='json')
        self.assertEqual(blocked_rejected.status_code, status.HTTP_400_BAD_REQUEST)

    def test_prevent_duplicate_grn_and_batal_approved_grn(self):
        po = PurchasingService.create_po(
            tanggal=timezone.now().date(),
            vendor_nama='PT SUMBER JADI KEMASAN TEST',
            items_data=[{
                'barang': self.barang,
                'kemasan': 'BOX',
                'isi': Decimal('10'),
                'qty_kemasan': Decimal('2'),  # 20 PCS
                'harga_kemasan': Decimal('50000'),
            }],
            user=self.user_maker,
        )
        PurchasingService.submit_po(po, self.user_maker)
        PurchasingService.approve_po(po, self.user_kasi)
        po_item = po.items.first()

        client = APIClient()
        client.force_authenticate(user=self.user_maker)

        payload = {
            'tanggal': str(timezone.now().date()),
            'po_id': po.id,
            'vendor_nama': po.vendor_nama,
            'metode_pembayaran': 'Tunai',
            'items': [{
                'barang': self.barang.id,
                'po_item': po_item.id,
                'kemasan': 'BOX',
                'isi': 10,
                'qty_kemasan': 2,
                'harga_kemasan': 50000,
            }],
        }

        # 1. Buat Draft GRN pertama -> sukses
        res1 = client.post('/api/gudang/penerimaan/', payload, format='json')
        self.assertEqual(res1.status_code, status.HTTP_201_CREATED)
        grn1 = Penerimaan.objects.get(id=res1.data['id'])

        # 2. PO yang sudah punya Draft GRN tidak lagi muncul di approved_options
        opt_res = client.get('/api/gudang/po/approved_options/')
        self.assertEqual(opt_res.status_code, status.HTTP_200_OK)
        self.assertNotIn(po.id, [row['id'] for row in opt_res.data])

        # 3. Coba buat Draft GRN kedua untuk PO yang sama -> ditolak 400
        res2 = client.post('/api/gudang/penerimaan/', payload, format='json')
        self.assertEqual(res2.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(po.penerimaan_list.filter(status=Penerimaan.STATUS_DRAFT).count(), 1)

        # 4. Batalkan Draft GRN pertama -> PO muncul lagi di approved_options
        batal_draft = client.post(f'/api/gudang/penerimaan/{grn1.id}/batal/', {'alasan_batal': 'Salah input'}, format='json')
        self.assertEqual(batal_draft.status_code, status.HTTP_200_OK)
        self.assertEqual(batal_draft.data['status'], Penerimaan.STATUS_BATAL)

        opt_after_batal = client.get('/api/gudang/po/approved_options/')
        self.assertIn(po.id, [row['id'] for row in opt_after_batal.data])

        # 5. Buat GRN baru & setujui -> stok bertambah 20
        res3 = client.post('/api/gudang/penerimaan/', payload, format='json')
        self.assertEqual(res3.status_code, status.HTTP_201_CREATED)
        grn3 = Penerimaan.objects.get(id=res3.data['id'])

        kasi_client = APIClient()
        kasi_client.force_authenticate(user=self.user_kasi)
        app_res = kasi_client.post(f'/api/gudang/penerimaan/{grn3.id}/approve/')
        self.assertEqual(app_res.status_code, status.HTTP_200_OK)

        saldo = StokSaldo.objects.get(barang=self.barang, gudang=grn3.gudang)
        self.assertEqual(saldo.qty, Decimal('20.000'))
        po.refresh_from_db()
        po_item.refresh_from_db()
        self.assertEqual(po.status, SuratPesanan.STATUS_SELESAI)
        self.assertEqual(po_item.qty_diterima, Decimal('20.000'))

        # 5b. Jika masih ada draft lama untuk PO yg sudah selesai -> approve harus ditolak
        stale_draft = Penerimaan.objects.create(
            nomor='GRN-STALE-TEST',
            po=po,
            gudang=grn3.gudang,
            tanggal=timezone.now().date(),
            vendor_nama=po.vendor_nama,
            status=Penerimaan.STATUS_DRAFT,
            created_by=self.user_maker,
        )
        with self.assertRaises(ValidationError):
            PurchasingService.approve_grn(stale_draft, self.user_kasi)
        stale_draft.delete()

        # 6. Batalkan GRN yang sudah disetujui -> stok kembali 0 via REV_IN, PO kembali DISETUJUI, qty_diterima=0
        batal_ok = kasi_client.post(
            f'/api/gudang/penerimaan/{grn3.id}/batal/',
            {'alasan_batal': 'Pembatalan GRN ganda'},
            format='json',
        )
        self.assertEqual(batal_ok.status_code, status.HTTP_200_OK)
        self.assertEqual(batal_ok.data['status'], Penerimaan.STATUS_BATAL)

        saldo.refresh_from_db()
        po.refresh_from_db()
        po_item.refresh_from_db()
        self.assertEqual(saldo.qty, Decimal('0.000'))
        self.assertEqual(po_item.qty_diterima, Decimal('0.000'))
        self.assertEqual(po.status, SuratPesanan.STATUS_DISETUJUI)
        self.assertTrue(
            StokLedger.objects.filter(sumber_tipe='VOID', sumber_nomor=grn3.nomor, jenis='REV_IN').exists()
        )

        # 7. Pembatalan ulang ditolak 400
        batal_again = kasi_client.post(
            f'/api/gudang/penerimaan/{grn3.id}/batal/',
            {'alasan_batal': 'Dobel'},
            format='json',
        )
        self.assertEqual(batal_again.status_code, status.HTTP_400_BAD_REQUEST)
