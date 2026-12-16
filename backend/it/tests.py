import sqlite3
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import override_settings
from rest_framework import status
from rest_framework.test import APITestCase

from users.models import Unit


class FakeDictCursor:
    def __init__(self, sqlite_cur):
        self._cur = sqlite_cur

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self._cur.close()
        return False

    def execute(self, sql, params=None):
        q = sql.replace('%s', '?')
        if params is None:
            return self._cur.execute(q)
        return self._cur.execute(q, params)

    def fetchone(self):
        row = self._cur.fetchone()
        if row is None:
            return None
        cols = [d[0] for d in self._cur.description]
        return dict(zip(cols, row))

    def fetchall(self):
        rows = self._cur.fetchall()
        if not self._cur.description:
            return []
        cols = [d[0] for d in self._cur.description]
        return [dict(zip(cols, r)) for r in rows]


class FakeRssamsConn:
    def __init__(self):
        self.db = sqlite3.connect(':memory:')
        self._init_schema()

    def cursor(self, *args, **kwargs):
        return FakeDictCursor(self.db.cursor())

    def autocommit(self, val):
        # sqlite3 handles explicit begin/commit cleanly when isolation_level is default
        pass

    def commit(self):
        self.db.commit()

    def rollback(self):
        self.db.rollback()

    def close(self):
        # Keep :memory: sqlite open across multiple view calls in a single test; tearDown calls real_close()
        pass

    def real_close(self):
        self.db.close()

    def _init_schema(self):
        cur = self.db.cursor()
        cur.executescript("""
            CREATE TABLE regpasien (noreg TEXT PRIMARY KEY, nama TEXT);
            CREATE TABLE pbiaya (id_pembiayaan INTEGER PRIMARY KEY, pembiayaan TEXT);
            CREATE TABLE petugas (id_petugas INTEGER PRIMARY KEY, nama TEXT);
            CREATE TABLE kode_ruang (id_ruang INTEGER PRIMARY KEY, ruangan TEXT);
            CREATE TABLE dafbrg_farmasi (id_brg INTEGER PRIMARY KEY, nama_barang TEXT, satuan TEXT);
            CREATE TABLE tarif_adm (id_adm TEXT PRIMARY KEY, uraian TEXT);
            CREATE TABLE tarif_jasa_tindakan (id TEXT PRIMARY KEY, uraian TEXT);
            CREATE TABLE tarif_lab (id_lab TEXT PRIMARY KEY, jenis TEXT);
            CREATE TABLE tarif_radiologi (id_rad INTEGER PRIMARY KEY, jenis TEXT);

            CREATE TABLE kunjung (
                no TEXT PRIMARY KEY,
                noreg TEXT,
                tgl TEXT,
                tgl_masuk TEXT,
                tgl_keluar TEXT,
                no_sep TEXT,
                dpjp TEXT,
                id_pembiayaan INTEGER,
                kelas TEXT,
                adm REAL DEFAULT 0,
                jasa REAL DEFAULT 0,
                farmasi REAL DEFAULT 0,
                tindakan REAL DEFAULT 0,
                bhp REAL DEFAULT 0,
                fisio REAL DEFAULT 0,
                lab REAL DEFAULT 0,
                lab_pa REAL DEFAULT 0,
                rad REAL DEFAULT 0,
                kamar REAL DEFAULT 0,
                alat REAL DEFAULT 0,
                lainnya REAL DEFAULT 0,
                ambulan REAL DEFAULT 0,
                jmlbyr REAL DEFAULT 0,
                cek INTEGER DEFAULT 0
            );

            CREATE TABLE tb_biaya_adm (
                no TEXT PRIMARY KEY, kode TEXT, qty REAL, harga REAL, tgl TEXT, no_old TEXT
            );
            CREATE TABLE tb_biaya_jasa (
                no TEXT PRIMARY KEY, id_jasa TEXT, harga REAL, qty REAL, id_petugas INTEGER,
                tgl TEXT, ditanggung TEXT DEFAULT 'Y', no_old TEXT
            );
            CREATE TABLE tb_biaya_tindakan (
                no TEXT PRIMARY KEY, id_tindakan TEXT, tarif REAL, qty REAL, operator TEXT,
                mulai TEXT, ditanggung TEXT DEFAULT 'Y', no_old TEXT
            );
            CREATE TABLE tb_biaya_bhp (
                no TEXT PRIMARY KEY, id_bhp TEXT, uraian TEXT, harga REAL, qty REAL,
                tgl TEXT, satuan TEXT, ditanggung TEXT DEFAULT 'Y', no_old TEXT
            );
            CREATE TABLE tb_biaya_kamar (
                no TEXT PRIMARY KEY, tgl_masuk TEXT, tgl_keluar TEXT, jml_hari REAL,
                tarif REAL, kelas TEXT, no_old TEXT
            );
            CREATE TABLE tb_biaya_alat (
                no TEXT PRIMARY KEY, id_alat TEXT, nama_alat TEXT, harga REAL, qty REAL,
                tgl TEXT, ditanggung TEXT DEFAULT 'Y', no_old TEXT
            );
            CREATE TABLE tb_biaya_lain2 (
                no TEXT PRIMARY KEY, uraian TEXT, qty REAL, harga REAL, tgl TEXT,
                ket TEXT, no_old TEXT
            );

            CREATE TABLE tran_apt (
                no TEXT PRIMARY KEY, tgl TEXT, id_pasien TEXT, nama TEXT,
                total REAL, jf REAL DEFAULT 0, embalace REAL DEFAULT 0,
                id_pembiayaan INTEGER, no_kunj TEXT, no_kunj_old TEXT
            );
            CREATE TABLE item_tran_apt (
                no TEXT PRIMARY KEY, id_brg INTEGER, qty REAL, harga REAL,
                embalace REAL DEFAULT 0, total REAL, no_kunj TEXT, id_ruang INTEGER,
                tgl TEXT, ok_bpjs TEXT DEFAULT 'N', ditanggung TEXT DEFAULT 'Y',
                no_old TEXT, no_kunj_old TEXT, noreg TEXT
            );

            CREATE TABLE tran_lab (
                no TEXT PRIMARY KEY, no_kunj TEXT, tgl TEXT, noreg TEXT, nama TEXT,
                id_pembiayaan INTEGER, kelas TEXT, total REAL,
                ditanggung TEXT DEFAULT 'Y', no_kunj_old TEXT
            );
            CREATE TABLE item_tran_lab (
                no TEXT PRIMARY KEY, id_lab TEXT, bhp REAL DEFAULT 0, harga REAL, qty REAL
            );

            CREATE TABLE tran_rad (
                no TEXT PRIMARY KEY, no_kunj TEXT, tgl TEXT, noreg TEXT, nama TEXT,
                id_pembiayaan INTEGER, kelas TEXT, total REAL, no_kunj_old TEXT
            );
            CREATE TABLE item_tran_rad (
                no TEXT PRIMARY KEY, id_rad INTEGER, jasa_layan REAL, bhp REAL, qty REAL
            );
        """)
        cur.executescript("""
            INSERT INTO regpasien VALUES ('150474', 'BAMBANG EDI SUTRISNO'), ('999001', 'PASIEN LAIN');
            INSERT INTO pbiaya VALUES (71, 'BPJS KESEHATAN'), (1, 'Swadana');
            INSERT INTO petugas VALUES (19, 'dr. Andi'), (77, 'Perawat OK');
            INSERT INTO kode_ruang VALUES (54, 'Apotik'), (20, 'OK');
            INSERT INTO dafbrg_farmasi VALUES (162, 'PARACETAMOL', 'Tab'), (2948, 'KASA LIPAT', 'Pcs'), (900, 'INSULIN KRONIS', 'Pen');
            INSERT INTO tarif_jasa_tindakan VALUES ('001166', 'Konsul Sp.B'), ('000002', 'Rawat Luka'), ('000054', 'Aff Hecting'), ('000323', 'Jasa Operator');
            INSERT INTO tarif_adm VALUES ('001', 'Adm Pendaftaran');
            INSERT INTO tarif_lab VALUES ('0101', 'Darah Lengkap');
            INSERT INTO tarif_radiologi VALUES (10, 'Thorax AP');

            -- Source visit 26063652 (RI BPJS) with mixed Dec 7 & Dec 14 items + direct OK item + kronis item
            INSERT INTO kunjung (no, noreg, tgl, tgl_masuk, tgl_keluar, id_pembiayaan, kelas, jasa, farmasi, tindakan, cek)
            VALUES ('26063652', '150474', '2026-12-07', '2026-12-07 10:00:00', '2026-12-09 10:00:00', 71, '5', 4862500, 92000, 298100, 0);

            -- Target visit 26065074 (RJ BPJS)
            INSERT INTO kunjung (no, noreg, tgl, tgl_masuk, tgl_keluar, id_pembiayaan, kelas, cek)
            VALUES ('26065074', '150474', '2026-12-14', '2026-12-14 09:00:00', '2026-12-15 14:00:00', 71, '6', 0);

            -- Third visit (Swadana) to test collision + non-BPJS jmlbyr
            INSERT INTO kunjung (no, noreg, tgl, tgl_masuk, tgl_keluar, id_pembiayaan, kelas, bhp, jmlbyr, cek)
            VALUES ('26069999', '999001', '2026-12-14', '2026-12-14 11:00:00', '2026-12-14 12:00:00', 1, '6', 50000, 50000, 0);

            INSERT INTO tb_biaya_jasa VALUES
                ('26063652-001', '001166', 175000, 1, 19, '2026-12-14 09:00:43', 'Y', ''),
                ('26063652-002', '000323', 4687500, 1, 19, '2026-12-07 07:42:08', 'Y', '');
            INSERT INTO tb_biaya_tindakan VALUES
                ('26063652-001', '000002', 185550, 1, '19', '2026-12-14 09:02:56', 'Y', ''),
                ('26063652-002', '000054', 112550, 1, '77', '2026-12-14 09:19:37', 'Y', '');

            -- Existing BHP on 26069999-001 to verify PK sequence collision avoidance
            INSERT INTO tb_biaya_bhp VALUES
                ('26063652-001', '000080', 'Paket perawatan kecil', 25000, 1, '2026-12-14 09:30:00', 'Paket', 'Y', ''),
                ('26069999-001', '000080', 'Paket existing', 50000, 1, '2026-12-14 11:05:00', 'Paket', 'Y', '');

            -- Adm, Kamar, Alat, Lainnya, Lab, Rad on 26063652
            INSERT INTO tb_biaya_adm VALUES ('26063652-001', '001', 1, 10000, '2026-12-14 09:00:00', '');
            INSERT INTO tb_biaya_kamar VALUES ('26063652-001', '2026-12-07', '2026-12-09', 2, 175000, 'Kls III', '');
            INSERT INTO tb_biaya_alat VALUES ('26063652-001', 'A01', 'Syringe Pump', 100000, 1, '2026-12-14 09:10:00', 'Y', '');
            INSERT INTO tb_biaya_lain2 VALUES ('26063652-001', 'Sewa Alat', 1, 1100000, '2026-12-14 09:15:00', '', '');

            INSERT INTO tran_apt VALUES ('APT-26052485', '2026-12-14 09:08:05', '150474', 'BAMBANG EDI SUTRISNO', 18000, 0, 2000, 71, '26063652', '');
            INSERT INTO item_tran_apt VALUES
                ('APT-26052485-001', 162, 10, 1800, 2000, 20000, '26063652', 54, '2026-12-14 09:10:46', 'N', 'Y', '', '', '150474'),
                ('26063652-001', 2948, 20, 2000, 500, 40500, '26063652', 20, '2026-12-07 07:46:49', 'N', 'Y', '', '', '150474'),
                ('APT-KRONIS-001', 900, 1, 300000, 500, 300500, '26063652', 54, '2026-12-07 09:00:00', 'Y', 'Y', '', '', '150474');

            INSERT INTO tran_lab VALUES ('LAB-141226-0001', '26063652', '2026-12-14 09:20:00', '150474', 'BAMBANG EDI SUTRISNO', 71, '5', 88000, 'Y', '');
            INSERT INTO item_tran_lab VALUES ('LAB-141226-0001-01', '0101', 0, 88000, 1);

            INSERT INTO tran_rad VALUES ('RAD-141226-0001', '26063652', '2026-12-14 09:25:00', '150474', 'BAMBANG EDI SUTRISNO', 71, '5', 150000, '');
            INSERT INTO item_tran_rad VALUES ('RAD-141226-0001-01', 10, 50000, 100000, 1);
        """)
        self.db.commit()


@override_settings(ALLOWED_HOSTS=['*'])
class TransactionCorrectionMoveTests(APITestCase):
    def setUp(self):
        User = get_user_model()
        self.unit_it = Unit.objects.create(nama='IT & SIRS')
        self.unit_umum = Unit.objects.create(nama='Poliklinik')
        self.it_user = User.objects.create_user(
            username='it_tester',
            password='password123',
            unit=self.unit_it,
            is_staff=True,
        )
        self.non_it_user = User.objects.create_user(
            username='poli_tester',
            password='password123',
            unit=self.unit_umum,
        )
        self.fake_conn = FakeRssamsConn()
        self.client.force_authenticate(user=self.it_user)

    def tearDown(self):
        try:
            self.fake_conn.real_close()
        except Exception:
            pass

    def test_non_it_user_rejected(self):
        self.client.force_authenticate(user=self.non_it_user)
        with patch('it.transaction_correction.get_rssams_connection', return_value=self.fake_conn):
            res = self.client.get('/api/it/transaction-correction/preview/?no_kunj=26065074')
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_preview_and_detail_include_farmasi_lain_and_kamar_alat_lainnya(self):
        with patch('it.transaction_correction.get_rssams_connection', return_value=self.fake_conn):
            prev = self.client.get('/api/it/transaction-correction/preview/?no_kunj=26065074')
            self.assertEqual(prev.status_code, status.HTTP_200_OK)
            self.assertEqual(prev.data['nama'], 'BAMBANG EDI SUTRISNO')

            det = self.client.get('/api/it/transaction-correction/detail/?no_kunj=26063652')
            self.assertEqual(det.status_code, status.HTTP_200_OK)
            self.assertEqual(len(det.data['farmasi_lain']), 1)
            self.assertEqual(det.data['farmasi_lain'][0]['no'], '26063652-001')
            self.assertEqual(len(det.data['kamar']), 1)
            self.assertEqual(len(det.data['alat']), 1)
            self.assertEqual(len(det.data['lainnya']), 1)

    def test_batch_move_dec14_items_to_26065074_recalculates_accurately(self):
        payload = {
            'old_kunj': '26063652',
            'target_kunj': '26065074',
            'items': [
                {'table': 'jasa', 'item_no': '26063652-001'},
                {'table': 'tindakan', 'item_no': '26063652-001'},
                {'table': 'tindakan', 'item_no': '26063652-002'},
                {'table': 'farmasi', 'item_no': 'APT-26052485'},
            ],
        }
        with patch('it.transaction_correction.get_rssams_connection', return_value=self.fake_conn):
            res = self.client.post('/api/it/transaction-correction/move-item/', payload, format='json')
            self.assertEqual(res.status_code, status.HTTP_200_OK)
            self.assertEqual(len(res.data['moved']), 4)

        cur = self.fake_conn.db.cursor()
        # Verify destination kunjung subtotals (embalace included, ok_bpjs='Y' NOT included)
        cur.execute("SELECT jasa, tindakan, farmasi, jmlbyr FROM kunjung WHERE no='26065074'")
        dst = cur.fetchone()
        self.assertEqual(dst[0], 175000.0)
        self.assertEqual(dst[1], 298100.0)
        self.assertEqual(dst[2], 20000.0)  # incl. embalace 2000
        self.assertEqual(dst[3], 0.0)      # BPJS preserves jmlbyr=0

        # Verify source kunjung retains Dec 7 jasa + direct OK item_tran_apt (40500), excludes kronis ok_bpjs='Y'
        cur.execute("SELECT jasa, tindakan, farmasi FROM kunjung WHERE no='26063652'")
        src = cur.fetchone()
        self.assertEqual(src[0], 4687500.0)
        self.assertEqual(src[1], 0.0)
        self.assertEqual(src[2], 40500.0)

        # Verify no_old audit trail on moved jasa & tindakan
        cur.execute("SELECT no, no_old FROM tb_biaya_jasa WHERE no='26065074-001'")
        self.assertEqual(cur.fetchone(), ('26065074-001', '26063652-001'))
        cur.execute("SELECT no, no_old FROM tb_biaya_tindakan ORDER BY no")
        self.assertEqual(cur.fetchall(), [('26065074-001', '26063652-001'), ('26065074-002', '26063652-002')])

    def test_move_all_other_tables_and_pk_collision_and_non_bpjs_jmlbyr(self):
        payload = {
            'old_kunj': '26063652',
            'target_kunj': '26069999',
            'items': [
                {'table': 'bhp', 'item_no': '26063652-001'},
                {'table': 'adm', 'item_no': '26063652-001'},
                {'table': 'kamar', 'item_no': '26063652-001'},
                {'table': 'alat', 'item_no': '26063652-001'},
                {'table': 'lainnya', 'item_no': '26063652-001'},
                {'table': 'lab', 'item_no': 'LAB-141226-0001'},
                {'table': 'rad', 'item_no': 'RAD-141226-0001'},
                {'table': 'farmasi_item', 'item_no': '26063652-001'},
            ],
        }
        with patch('it.transaction_correction.get_rssams_connection', return_value=self.fake_conn):
            res = self.client.post('/api/it/transaction-correction/move-item/', payload, format='json')
            self.assertEqual(res.status_code, status.HTTP_200_OK)

        cur = self.fake_conn.db.cursor()
        # 26069999-001 already existed in tb_biaya_bhp, so moved row must become 26069999-002
        cur.execute("SELECT no, no_old FROM tb_biaya_bhp WHERE no LIKE '26069999-%' ORDER BY no")
        self.assertEqual(cur.fetchall(), [('26069999-001', ''), ('26069999-002', '26063652-001')])

        # Lab and Rad updated with target noreg/nama & no_kunj_old
        cur.execute("SELECT no_kunj, noreg, nama, id_pembiayaan, no_kunj_old FROM tran_lab WHERE no='LAB-141226-0001'")
        self.assertEqual(cur.fetchone(), ('26069999', '999001', 'PASIEN LAIN', 1, '26063652'))
        cur.execute("SELECT no_kunj, noreg, nama, id_pembiayaan, no_kunj_old FROM tran_rad WHERE no='RAD-141226-0001'")
        self.assertEqual(cur.fetchone(), ('26069999', '999001', 'PASIEN LAIN', 1, '26063652'))

        # Direct OK item_tran_apt re-numbered safely
        cur.execute("SELECT no, no_old, no_kunj, noreg, no_kunj_old FROM item_tran_apt WHERE no='26069999-001'")
        self.assertEqual(cur.fetchone(), ('26069999-001', '26063652-001', '26069999', '999001', '26063652'))

        # Non-BPJS target recalculates jmlbyr across all moved categories
        cur.execute("SELECT bhp, adm, kamar, alat, lainnya, lab, rad, farmasi, jmlbyr FROM kunjung WHERE no='26069999'")
        row = cur.fetchone()
        self.assertEqual(row, (75000.0, 10000.0, 350000.0, 100000.0, 1100000.0, 88000.0, 150000.0, 40500.0, 1913500.0))

    def test_move_validation_guards_and_rollback(self):
        # Reject same visit
        with patch('it.transaction_correction.get_rssams_connection', return_value=self.fake_conn):
            res = self.client.post('/api/it/transaction-correction/move-item/', {
                'old_kunj': '26063652',
                'target_kunj': '26063652',
                'table': 'jasa',
                'item_no': '26063652-001',
            }, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

        # Reject partial APT- child line move & roll back preceding move in same batch
        with patch('it.transaction_correction.get_rssams_connection', return_value=self.fake_conn):
            res = self.client.post('/api/it/transaction-correction/move-item/', {
                'old_kunj': '26063652',
                'target_kunj': '26065074',
                'items': [
                    {'table': 'jasa', 'item_no': '26063652-001'},
                    {'table': 'farmasi_item', 'item_no': 'APT-26052485-001'},
                ],
            }, format='json')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        cur = self.fake_conn.db.cursor()
        # First item must have rolled back cleanly
        cur.execute("SELECT no FROM tb_biaya_jasa WHERE no='26063652-001'")
        self.assertIsNotNone(cur.fetchone())
