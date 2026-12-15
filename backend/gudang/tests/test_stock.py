from decimal import Decimal
from django.test import TestCase
from django.core.exceptions import ValidationError
from rest_framework import status
from rest_framework.test import APIClient

from users.models import User
from gudang.models import (
    Gudang, GolonganBarang, Satuan, Barang, StokLedger, StokSaldo, NumberingSequence
)
from gudang.services.stock import StockService


class StockFoundationTestCase(TestCase):
    def setUp(self):
        self.gudang, _ = Gudang.objects.get_or_create(kode='GUDANG-TEST', defaults={'nama': 'Gudang Uji', 'is_default': True})
        self.gol, _ = GolonganBarang.objects.get_or_create(kode='B1', defaults={'nama': 'ATK', 'prefix_kode': 'B1'})
        self.sat_pcs, _ = Satuan.objects.get_or_create(kode='PCS', defaults={'nama': 'Pieces'})
        self.sat_box, _ = Satuan.objects.get_or_create(kode='BOX', defaults={'nama': 'Box'})
        self.barang, _ = Barang.objects.get_or_create(
            kode='B1-0001',
            defaults={
                'nama': 'KERTAS HVS A4 70GR',
                'golongan': self.gol,
                'satuan_dasar': self.sat_pcs,
                'merk': 'SIDU'
            }
        )
        StokLedger.objects.filter(barang=self.barang, reversal_of__isnull=False).delete()
        StokLedger.objects.filter(barang=self.barang).delete()
        StokSaldo.objects.filter(barang=self.barang).delete()

    def tearDown(self):
        StokLedger.objects.filter(barang=self.barang, reversal_of__isnull=False).delete()
        StokLedger.objects.filter(barang=self.barang).delete()
        StokSaldo.objects.filter(barang=self.barang).delete()

    def test_numbering_sequence(self):
        NumberingSequence.objects.filter(jenis__contains='TEST').delete()
        n1 = NumberingSequence.get_next('SEQ-TEST', tahun=2099)
        n2 = NumberingSequence.get_next('SEQ-TEST', tahun=2099)
        n3 = NumberingSequence.get_next('OTHER-TEST', tahun=2099)

        self.assertEqual(n1, 'SEQ-TEST-2099-00001')
        self.assertEqual(n2, 'SEQ-TEST-2099-00002')
        self.assertEqual(n3, 'OTHER-TEST-2099-00001')

    def test_stock_weighted_moving_average(self):
        # 1. Penerimaan 1: 100 PCS @ Rp 10.000
        l1 = StockService.record_in(
            barang=self.barang,
            gudang=self.gudang,
            qty=Decimal('100'),
            harga_unit=Decimal('10000'),
            sumber_tipe='GRN',
            sumber_id='1',
            sumber_nomor='GRN-2026-00001'
        )

        saldo = StokSaldo.objects.get(barang=self.barang, gudang=self.gudang)
        self.assertEqual(saldo.qty, Decimal('100'))
        self.assertEqual(saldo.nilai, Decimal('1000000.00'))
        self.assertEqual(saldo.avg_cost, Decimal('10000.0000'))
        self.assertEqual(l1.saldo_qty_setelah, Decimal('100'))
        self.assertEqual(l1.saldo_nilai_setelah, Decimal('1000000.00'))

        # 2. Penerimaan 2: 50 PCS @ Rp 13.000
        # Total nilai = 1.000.000 + 650.000 = 1.650.000
        # Total qty = 150
        # Avg baru = 1.650.000 / 150 = 11.000
        l2 = StockService.record_in(
            barang=self.barang,
            gudang=self.gudang,
            qty=Decimal('50'),
            harga_unit=Decimal('13000'),
            sumber_tipe='GRN',
            sumber_id='2',
            sumber_nomor='GRN-2026-00002'
        )

        saldo.refresh_from_db()
        self.assertEqual(saldo.qty, Decimal('150'))
        self.assertEqual(saldo.nilai, Decimal('1650000.00'))
        self.assertEqual(saldo.avg_cost, Decimal('11000.0000'))
        self.assertEqual(l2.saldo_qty_setelah, Decimal('150'))

        # 3. Pengeluaran: 30 PCS (harus keluar dengan avg Rp 11.000)
        # Nilai keluar = 30 * 11.000 = 330.000
        # Sisa nilai = 1.650.000 - 330.000 = 1.320.000
        # Sisa qty = 120
        l3 = StockService.record_out(
            barang=self.barang,
            gudang=self.gudang,
            qty=Decimal('30'),
            sumber_tipe='ISS',
            sumber_id='1',
            sumber_nomor='ISS-2026-00001'
        )

        saldo.refresh_from_db()
        self.assertEqual(saldo.qty, Decimal('120'))
        self.assertEqual(saldo.nilai, Decimal('1320000.00'))
        self.assertEqual(saldo.avg_cost, Decimal('11000.0000'))
        self.assertEqual(l3.qty_dasar, Decimal('-30'))
        self.assertEqual(l3.nilai_unit, Decimal('11000.0000'))
        self.assertEqual(l3.nilai_total, Decimal('-330000.00'))

    def test_stock_cannot_go_negative(self):
        # Coba keluarkan barang yang belum punya stok
        with self.assertRaises(ValidationError) as ctx:
            StockService.record_out(
                barang=self.barang,
                gudang=self.gudang,
                qty=Decimal('10'),
                sumber_tipe='ISS',
                sumber_id='99',
                sumber_nomor='ISS-TEST'
            )
        self.assertIn("tidak cukup", str(ctx.exception))

    def test_ledger_immutability(self):
        l = StockService.record_in(
            barang=self.barang,
            gudang=self.gudang,
            qty=Decimal('10'),
            harga_unit=Decimal('5000'),
            sumber_tipe='GRN',
            sumber_id='1',
            sumber_nomor='GRN-TEST'
        )

        # Coba edit ledger -> harus ditolak
        with self.assertRaises(ValidationError):
            l.qty_dasar = Decimal('99')
            l.save()

        # Coba delete ledger -> harus ditolak
        with self.assertRaises(ValidationError):
            l.delete()

    def test_reversal_document(self):
        # 1. Penerimaan 50 PCS @ 10.000
        l_in = StockService.record_in(
            barang=self.barang,
            gudang=self.gudang,
            qty=Decimal('50'),
            harga_unit=Decimal('10000'),
            sumber_tipe='GRN',
            sumber_id='1',
            sumber_nomor='GRN-01'
        )

        # 2. Reversal penerimaan tersebut
        rev = StockService.record_reversal(
            ledger_target=l_in,
            alasan='Faktur salah input oleh vendor'
        )

        saldo = StokSaldo.objects.get(barang=self.barang, gudang=self.gudang)
        self.assertEqual(saldo.qty, Decimal('0'))
        self.assertEqual(saldo.nilai, Decimal('0'))
        self.assertEqual(rev.jenis, 'REV_IN')
        self.assertEqual(rev.qty_dasar, Decimal('-50'))
        self.assertEqual(rev.reversal_of, l_in)


class BarangStockFilterTestCase(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            username='gudang_filter_tester',
            password='password123',
            is_logistik=True,
        )
        self.client.force_authenticate(user=self.user)

        self.gudang, _ = Gudang.objects.get_or_create(
            kode='GUDANG-FILT',
            defaults={'nama': 'Gudang Filter Test', 'is_default': True},
        )
        self.gol, _ = GolonganBarang.objects.get_or_create(
            kode='BF',
            defaults={'nama': 'Barang Filter', 'prefix_kode': 'BF'},
        )
        self.sat_pcs, _ = Satuan.objects.get_or_create(kode='PCS-F', defaults={'nama': 'Pieces'})

        def make_barang(kode, nama, stok_minimum, saldo_qty=None):
            item = Barang.objects.create(
                kode=kode,
                nama=nama,
                golongan=self.gol,
                satuan_dasar=self.sat_pcs,
                stok_minimum=Decimal(str(stok_minimum)),
                is_active=True,
            )
            if saldo_qty is not None:
                StokSaldo.objects.create(
                    barang=item,
                    gudang=self.gudang,
                    qty=Decimal(str(saldo_qty)),
                    nilai=Decimal('0'),
                    avg_cost=Decimal('0'),
                )
            return item

        self.b_no_saldo = make_barang('BF-0001', 'NO SALDO ZERO', 0, saldo_qty=None)
        self.b_habis_min = make_barang('BF-0002', 'HABIS WITH MIN', 10, saldo_qty=0)
        self.b_menipis = make_barang('BF-0003', 'MENIPIS BELOW MIN', 10, saldo_qty=4)
        self.b_tepat_min = make_barang('BF-0004', 'AT MIN EXACT', 10, saldo_qty=10)
        self.b_aman_min = make_barang('BF-0005', 'AMAN ABOVE MIN', 10, saldo_qty=15)
        self.b_aman_zero = make_barang('BF-0006', 'AMAN ZERO MIN', 0, saldo_qty=5)

    def _fetch_kodes(self, **params):
        res = self.client.get('/api/gudang/barang/', {'golongan': self.gol.id, **params})
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        rows = res.data.get('results', res.data)
        return {row['kode'] for row in rows}, [row['kode'] for row in rows]

    def test_status_stok_filters_and_ordering(self):
        kodes_all, _ = self._fetch_kodes()
        self.assertEqual(
            kodes_all,
            {'BF-0001', 'BF-0002', 'BF-0003', 'BF-0004', 'BF-0005', 'BF-0006'},
        )

        kodes_habis, _ = self._fetch_kodes(status_stok='habis')
        self.assertEqual(kodes_habis, {'BF-0001', 'BF-0002'})

        kodes_min, _ = self._fetch_kodes(status_stok='dibawah_minimum')
        self.assertEqual(kodes_min, {'BF-0002', 'BF-0003', 'BF-0004'})

        kodes_menipis, _ = self._fetch_kodes(status_stok='menipis')
        self.assertEqual(kodes_menipis, {'BF-0003', 'BF-0004'})

        kodes_combined, ordered_combined = self._fetch_kodes(
            status_stok='habis_atau_minimum',
            ordering='-stok_qty',
        )
        self.assertEqual(kodes_combined, {'BF-0001', 'BF-0002', 'BF-0003', 'BF-0004'})
        self.assertEqual(ordered_combined[:2], ['BF-0004', 'BF-0003'])

        kodes_aman, _ = self._fetch_kodes(status_stok='aman')
        self.assertEqual(kodes_aman, {'BF-0005', 'BF-0006'})

    def test_hide_stok_omits_numeric_stock_keeps_habis_flag(self):
        res_std = self.client.get('/api/gudang/barang/', {'golongan': self.gol.id})
        self.assertEqual(res_std.status_code, status.HTTP_200_OK)
        rows_std = {r['kode']: r for r in res_std.data.get('results', res_std.data)}
        self.assertIn('stok_saat_ini', rows_std['BF-0005'])
        self.assertEqual(rows_std['BF-0005']['stok_saat_ini'], 15.0)
        self.assertFalse(rows_std['BF-0005']['is_stok_habis'])
        self.assertTrue(rows_std['BF-0002']['is_stok_habis'])

        res_hidden = self.client.get('/api/gudang/barang/', {'golongan': self.gol.id, 'hide_stok': '1'})
        self.assertEqual(res_hidden.status_code, status.HTTP_200_OK)
        rows_hidden = {r['kode']: r for r in res_hidden.data.get('results', res_hidden.data)}
        for kode, row in rows_hidden.items():
            self.assertNotIn('stok_saat_ini', row, f'{kode} leaked stok_saat_ini')
            self.assertNotIn('nilai_rata_rata', row, f'{kode} leaked nilai_rata_rata')
            self.assertNotIn('is_stok_rendah', row, f'{kode} leaked is_stok_rendah')
            self.assertIn('is_stok_habis', row)

        self.assertTrue(rows_hidden['BF-0001']['is_stok_habis'])
        self.assertTrue(rows_hidden['BF-0002']['is_stok_habis'])
        self.assertFalse(rows_hidden['BF-0003']['is_stok_habis'])
        self.assertFalse(rows_hidden['BF-0005']['is_stok_habis'])


