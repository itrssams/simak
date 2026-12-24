from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient

from keuangan.models import Faktur, ensure_faktur_verif_no_invoice
from keuangan.serializers import FakturSerializer
from keuangan.views import (
    _fetch_kunjung_summary_map,
    _legacy_invoice_number,
    _map_verif_no_invoice_display,
    generate_nomor_faktur,
)

User = get_user_model()


class FakeRssamsCursor:
    """In-memory mock cursor for rssams queries during SQLite unit tests."""

    def __init__(self, kunjungan_rows=None, existing_verif_keys=None):
        self.kunjungan_rows = kunjungan_rows or []
        self.existing_verif_keys = set(existing_verif_keys or [])
        self.executed = []
        self.description = []
        self._results = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, query, params=None):
        q = ' '.join(str(query).split())
        p = list(params or [])
        self.executed.append((q, p))
        self._results = []
        self.description = []

        if 'FROM rssams.verif_kunjung WHERE no_invoice=%s LIMIT 1' in q:
            if p and p[0] in self.existing_verif_keys:
                self._results = [(1,)]
        elif 'FROM rssams.invoice' in q:
            self._results = [(None,)]
        elif 'FROM rssams.kunjung a' in q and 'INNER JOIN rssams.regpasien b' in q:
            if 'WHERE e.no_invoice = %s' in q:
                key = p[0] if p else ''
                cols = [
                    'no', 'noreg', 'nama', 'sex', 'tgl_masuk', 'tgl_keluar',
                    'id_pembiayaan', 'nama_pembiayaan', 'cek', 'j_lay',
                    'no_invoice', 'total_biaya', 'dp3', 'jmlbyr',
                ]
                self.description = [(c,) for c in cols]
                for row in self.kunjungan_rows:
                    if row.get('no_invoice') == key:
                        self._results.append((
                            row['no'], '119469', 'PASIEN TEST', 'P', row['tgl_masuk'],
                            row['tgl_masuk'], row['id_pembiayaan'], row['nama_pembiayaan'],
                            row['cek'], '0001000000000000010000000000000',
                            row['no_invoice'], row['total_biaya'], Decimal('0'), row['jmlbyr'],
                        ))
            elif 'WHERE c.no_invoice = %s' in q:
                key = p[0] if p else ''
                cols = [
                    'no', 'noreg', 'nama', 'adm', 'jasa', 'farmasi', 'tindakan',
                    'fisio', 'lab', 'lab_pa', 'kamar', 'rad', 'bhp', 'lainnya',
                    'ambulan', 'alat', 'jmlbyr', 'ttl', 'tgl_masuk',
                ]
                self.description = [(c,) for c in cols]
                for row in self.kunjungan_rows:
                    if row.get('no_invoice') == key:
                        self._results.append((
                            row['no'], '119469', 'PASIEN TEST', row['adm'], row['jasa'],
                            row['farmasi'], row['tindakan'], row['fisio'], row['lab'],
                            row['lab_pa'], row['kamar'], row['rad'], row['bhp'],
                            row['lainnya'], row['ambulan'], row['alat'], row['jmlbyr'],
                            row['total_biaya'], row['tgl_masuk'],
                        ))
        elif 'FROM rssams.kunjung a' in q and 'WHERE a.no IN' in q:
            wanted = set(p)
            cols = [
                'no', 'id_pembiayaan', 'nama_pembiayaan', 'cek', 'no_invoice',
                'adm', 'jasa', 'farmasi', 'tindakan', 'fisio', 'lab', 'lab_pa',
                'rad', 'kamar', 'bhp', 'lainnya', 'ambulan', 'alat',
                'total_biaya', 'jmlbyr', 'tgl_masuk',
            ]
            self.description = [(c,) for c in cols]
            for row in self.kunjungan_rows:
                if str(row['no']) in wanted:
                    self._results.append(tuple(row[c] for c in cols))
        elif 'SELECT IFNULL(no_invoice' in q:
            if self.kunjungan_rows:
                self._results = [(self.kunjungan_rows[0]['no_invoice'],)]
        elif 'SELECT COUNT(*) FROM rssams.verif_kunjung WHERE no_invoice=%s' in q:
            key = p[0] if p else ''
            cnt = sum(1 for r in self.kunjungan_rows if r.get('no_invoice') == key)
            self._results = [(cnt,)]
        elif 'UPDATE rssams.verif_kunjung SET no_invoice=' in q:
            if "no_invoice=''" in q and 'WHERE no=%s' in q:
                target_no, target_inv = p[0], p[1]
                for r in self.kunjungan_rows:
                    if str(r['no']) == str(target_no) and r.get('no_invoice') == target_inv:
                        r['no_invoice'] = ''
            elif "no_invoice=''" in q:
                target_inv = p[0]
                for r in self.kunjungan_rows:
                    if r.get('no_invoice') == target_inv:
                        r['no_invoice'] = ''
            else:
                new_inv = p[0]
                nos = set(p[1:])
                for r in self.kunjungan_rows:
                    if str(r['no']) in nos:
                        r['no_invoice'] = new_inv
        elif 'GROUP BY c.no_invoice' in q:
            keys = set(p)
            for k in keys:
                self._results.append((k, Decimal('1000.00'), Decimal('250.00')))
        elif 'COUNT(*) AS total_rows' in q:
            key = p[0] if p else ''
            matched = [r for r in self.kunjungan_rows if r.get('no_invoice') == key]
            ttl = sum((r['total_biaya'] - r['jmlbyr'] for r in matched), Decimal('0'))
            self._results = [(ttl, len(matched))]

    def fetchone(self):
        return self._results[0] if self._results else None

    def fetchall(self):
        return list(self._results)


class RevisionInvoiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(
            username='keuangan_rev',
            password='password123',
            role='karyawan',
            is_keuangan=True,
        )

    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def test_verif_no_invoice_key_generation_and_sequence_stability(self):
        with patch('keuangan.models.get_rssams_cursor', return_value=FakeRssamsCursor()):
            f_short = Faktur.objects.create(
                nomor_faktur='260511',
                tanggal=date(2026, 11, 22),
                jatuh_tempo=date(2026, 11, 22),
                id_pembiayaan='674',
                nama_pembiayaan='PT PAMAPERSADA',
                farmasi=Decimal('100000.00'),
                created_by=self.user,
            )
            self.assertEqual(ensure_faktur_verif_no_invoice(f_short), '260511')
            self.assertEqual(f_short.verif_no_invoice, '')
            self.assertEqual(f_short.kunjung_invoice_key, '260511')

            f_rev = Faktur.objects.create(
                nomor_faktur='260511-A',
                tanggal=date(2026, 12, 24),
                jatuh_tempo=date(2026, 12, 24),
                id_pembiayaan='674',
                nama_pembiayaan='PT PAMAPERSADA',
                farmasi=Decimal('862411.62'),
                created_by=self.user,
            )
            key = ensure_faktur_verif_no_invoice(f_rev)
            self.assertEqual(len(key), 6)
            self.assertEqual(f_rev.verif_no_invoice, key)
            self.assertEqual(f_rev.kunjung_invoice_key, key)
            self.assertIn('260511-A/Keu-02/RS-SAMS/XII/2026', _legacy_invoice_number(f_rev))

            with patch('keuangan.views.get_rssams_cursor', return_value=FakeRssamsCursor()):
                next_no = generate_nomor_faktur(date(2026, 12, 24))
                self.assertEqual(next_no, '260512')

    def test_create_visit_invoice_with_suffix_and_return_uses_short_key(self):
        Faktur.objects.create(
            nomor_faktur='260511',
            tanggal=date(2026, 11, 22),
            jatuh_tempo=date(2026, 11, 22),
            id_pembiayaan='674',
            nama_pembiayaan='PT PAMAPERSADA',
            farmasi=Decimal('37278896.29'),
            created_by=self.user,
        )
        fake_row = {
            'no': '26066564',
            'id_pembiayaan': 674,
            'nama_pembiayaan': 'PT PAMAPERSADA NUSANTARA DISTRIK KPCS',
            'cek': 1,
            'no_invoice': '',
            'adm': Decimal('0'),
            'jasa': Decimal('0'),
            'farmasi': Decimal('862411.62'),
            'tindakan': Decimal('0'),
            'fisio': Decimal('0'),
            'lab': Decimal('0'),
            'lab_pa': Decimal('0'),
            'rad': Decimal('0'),
            'kamar': Decimal('0'),
            'bhp': Decimal('0'),
            'lainnya': Decimal('0'),
            'ambulan': Decimal('0'),
            'alat': Decimal('0'),
            'total_biaya': Decimal('862411.62'),
            'jmlbyr': Decimal('0'),
            'tgl_masuk': date(2026, 12, 21),
        }
        fake_cursor = FakeRssamsCursor(kunjungan_rows=[fake_row])

        with patch('keuangan.views.get_rssams_cursor', return_value=fake_cursor), patch(
            'keuangan.models.get_rssams_cursor', return_value=fake_cursor
        ), patch('keuangan.serializers.get_rssams_cursor', return_value=fake_cursor), patch(
            'keuangan.views._get_pembiayaan_name', return_value='PT PAMAPERSADA NUSANTARA DISTRIK KPCS'
        ):
            res = self.client.post(
                '/api/keuangan/kunjungan-invoice/',
                {
                    'nomor_kunjungan': ['26066564'],
                    'nomor_faktur': '260511-a',
                    'tanggal': '2026-12-24',
                    'id_pembiayaan': '674',
                    'jenis': 'RAWAT JALAN',
                    'periode': '21 DESEMBER 2026',
                },
                format='json',
            )
            self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
            self.assertEqual(res.data['nomor_faktur'], '260511-A')

            created = Faktur.objects.get(nomor_faktur='260511-A')
            self.assertEqual(len(created.verif_no_invoice), 6)
            # rssams.verif_kunjung receives the 6-char key so MySQL char(6) never truncates
            self.assertEqual(fake_row['no_invoice'], created.verif_no_invoice)

            # Display mapping restores '260511-A' from 6-char key
            display_rows = [{'no': '26066564', 'no_invoice': created.verif_no_invoice}]
            _map_verif_no_invoice_display(display_rows)
            self.assertEqual(display_rows[0]['no_invoice'], '260511-A')

            # Summary map indexes by kunjung_invoice_key cleanly
            summary_map = _fetch_kunjung_summary_map([created])
            self.assertIn(created.kunjung_invoice_key, summary_map)
            self.assertEqual(summary_map[created.kunjung_invoice_key]['dp3'], Decimal('1000.00'))

            # Duplicate custom nomor is rejected
            dup_res = self.client.post(
                '/api/keuangan/kunjungan-invoice/',
                {
                    'nomor_kunjungan': ['26066564'],
                    'nomor_faktur': '260511-A',
                    'tanggal': '2026-12-24',
                    'id_pembiayaan': '674',
                },
                format='json',
            )
            self.assertEqual(dup_res.status_code, status.HTTP_400_BAD_REQUEST)

            # Deleting visit from 260511-A clears verif_kunjung using 6-char key
            del_res = self.client.delete(
                '/api/keuangan/kunjungan-invoice/',
                {'nomor_faktur': '260511-A', 'no': '26066564'},
                format='json',
            )
            self.assertEqual(del_res.status_code, status.HTTP_200_OK)
            self.assertEqual(fake_row['no_invoice'], '')

            # Re-append visit to 260511-A writes back the 6-char key and restores totals
            app_res = self.client.post(
                '/api/keuangan/kunjungan-invoice/',
                {
                    'action': 'append',
                    'nomor_kunjungan': ['26066564'],
                    'nomor_faktur': '260511-A',
                },
                format='json',
            )
            self.assertEqual(app_res.status_code, status.HTTP_200_OK, app_res.data)
            self.assertEqual(fake_row['no_invoice'], created.verif_no_invoice)
            self.assertEqual(Decimal(str(app_res.data['total_tagihan'])), Decimal('862411.62'))
            self.assertEqual(app_res.data['pasien_invoice'][0]['no_invoice'], '260511-A')

            # Returning (kembalikan) after tgl_kirim set clears verif_kunjung using 6-char key
            Faktur.objects.filter(pk=created.pk).update(tgl_kirim=date(2026, 12, 24))
            ret_res = self.client.post(
                f'/api/keuangan/faktur/{created.pk}/kembalikan/',
                {'alasan_batal': 'Tes retur revisi'},
                format='json',
            )
            self.assertEqual(ret_res.status_code, status.HTTP_200_OK, ret_res.data)
            self.assertEqual(fake_row['no_invoice'], '')

    def test_faktur_viewset_create_accepts_custom_revision_number(self):
        fake_cursor = FakeRssamsCursor()
        with patch('keuangan.views.get_rssams_cursor', return_value=fake_cursor), patch(
            'keuangan.models.get_rssams_cursor', return_value=fake_cursor
        ), patch('keuangan.serializers.get_rssams_cursor', return_value=fake_cursor):
            res = self.client.post(
                '/api/keuangan/faktur/',
                {
                    'nomor_faktur': '260511-b',
                    'tanggal': '2026-12-24',
                    'id_pembiayaan': '674',
                    'nama_pembiayaan': 'PT PAMAPERSADA',
                    'farmasi': '500000.00',
                },
                format='json',
            )
            self.assertEqual(res.status_code, status.HTTP_201_CREATED, res.data)
            self.assertEqual(res.data['nomor_faktur'], '260511-B')
            created = Faktur.objects.get(nomor_faktur='260511-B')
            self.assertEqual(len(created.verif_no_invoice), 6)
            self.assertEqual(FakturSerializer(created).data['nomor_faktur'], '260511-B')
