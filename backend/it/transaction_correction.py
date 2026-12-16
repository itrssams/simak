import datetime
from contextlib import contextmanager
from decimal import Decimal
import MySQLdb
import MySQLdb.cursors
from django.db import connection as django_connection
from rest_framework.exceptions import APIException
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .views import IsITPermission, get_rssams_connection, is_it


PREFIX_BILLING_TABLES = {
    'jasa': {
        'table': 'tb_biaya_jasa',
        'date_col': 'tgl',
        'qty_col': 'qty',
        'price_col': 'harga',
        'kunjung_col': 'jasa',
        'has_ditanggung': True,
    },
    'tindakan': {
        'table': 'tb_biaya_tindakan',
        'date_col': 'mulai',
        'qty_col': 'qty',
        'price_col': 'tarif',
        'kunjung_col': 'tindakan',
        'has_ditanggung': True,
    },
    'adm': {
        'table': 'tb_biaya_adm',
        'date_col': 'tgl',
        'qty_col': 'qty',
        'price_col': 'harga',
        'kunjung_col': 'adm',
        'has_ditanggung': False,
    },
    'bhp': {
        'table': 'tb_biaya_bhp',
        'date_col': 'tgl',
        'qty_col': 'qty',
        'price_col': 'harga',
        'kunjung_col': 'bhp',
        'has_ditanggung': True,
    },
    'kamar': {
        'table': 'tb_biaya_kamar',
        'date_col': 'tgl_masuk',
        'qty_col': 'jml_hari',
        'price_col': 'tarif',
        'kunjung_col': 'kamar',
        'has_ditanggung': False,
    },
    'alat': {
        'table': 'tb_biaya_alat',
        'date_col': 'tgl',
        'qty_col': 'qty',
        'price_col': 'harga',
        'kunjung_col': 'alat',
        'has_ditanggung': True,
    },
    'lainnya': {
        'table': 'tb_biaya_lain2',
        'date_col': 'tgl',
        'qty_col': 'qty',
        'price_col': 'harga',
        'kunjung_col': 'lainnya',
        'has_ditanggung': False,
    },
}

TABLE_KEY_ALIASES = {
    'farmasi_detail': 'farmasi_item',
    'farmasi_resep': 'farmasi',
    'lab_header': 'lab',
    'lab_resep': 'lab',
    'rad_header': 'rad',
    'rad_resep': 'rad',
}


def normalize_table_key(table_key):
    raw = str(table_key or '').strip()
    return TABLE_KEY_ALIASES.get(raw, raw)


def serialize_val(v):
    if v is None:
        return None
    if isinstance(v, datetime.datetime):
        return v.strftime('%Y-%m-%d %H:%M:%S')
    if isinstance(v, datetime.date):
        return v.strftime('%Y-%m-%d')
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, bytes):
        return v.decode('utf-8', errors='replace')
    if isinstance(v, dict):
        return {k: serialize_val(val) for k, val in v.items()}
    if isinstance(v, list):
        return [serialize_val(item) for item in v]
    return v


@contextmanager
def rssams_transaction(conn):
    """Run multiple statements atomically even when connection defaults to autocommit."""
    has_autocommit = hasattr(conn, 'autocommit')
    if has_autocommit:
        conn.autocommit(False)
    try:
        yield
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    finally:
        if has_autocommit:
            try:
                conn.autocommit(True)
            except Exception:
                pass


def _prefix_params(no_kunj):
    return [no_kunj, f"{no_kunj}-%"]


def _fetch_kunjung_summary(cursor, no_kunj):
    cursor.execute("""
        SELECT a.no, a.noreg, b.nama, a.tgl_masuk, a.tgl_keluar, a.no_sep, a.dpjp,
            a.id_pembiayaan, c.pembiayaan, a.kelas,
            a.adm, a.jasa, a.farmasi, a.tindakan, a.bhp, a.fisio,
            a.lab, a.lab_pa, a.rad, a.kamar, a.alat, a.lainnya, a.ambulan,
            a.jmlbyr, a.cek,
            CASE
                WHEN a.kelas = '1' THEN 'VVIP'
                WHEN a.kelas = '2' THEN 'VIP'
                WHEN a.kelas = '3' THEN 'Kelas I'
                WHEN a.kelas = '4' THEN 'Kelas II'
                WHEN a.kelas = '5' THEN 'Kelas III'
                WHEN a.kelas = '6' THEN 'Rawat Jalan'
                WHEN a.kelas = '8' THEN 'Covid 19'
                ELSE a.kelas
            END as kelas_nama
        FROM kunjung a
        LEFT JOIN regpasien b ON a.noreg = b.noreg
        LEFT JOIN pbiaya c ON a.id_pembiayaan = c.id_pembiayaan
        WHERE a.no = %s
    """, [no_kunj])
    return cursor.fetchone()


def recalculate_kunjung(cursor, no_kunj):
    """Recalculate all subtotal columns on kunjung from child tables."""
    totals = {}
    px = _prefix_params(no_kunj)

    for key, cfg in PREFIX_BILLING_TABLES.items():
        dit_filter = " AND UPPER(COALESCE(NULLIF(ditanggung, ''), 'Y')) = 'Y'" if cfg['has_ditanggung'] else ""
        cursor.execute(
            f"SELECT COALESCE(SUM({cfg['price_col']} * {cfg['qty_col']}), 0) as tot "
            f"FROM {cfg['table']} WHERE (no = %s OR no LIKE %s){dit_filter}",
            px,
        )
        res = cursor.fetchone()
        totals[cfg['kunjung_col']] = Decimal(str(res['tot'] if res and res['tot'] else 0))

    # Farmasi: item_tran_apt covered items (matches kunjung.farmasi incl. embalace & direct OK items, excl. ok_bpjs='Y')
    cursor.execute("""
        SELECT COALESCE(SUM(total), 0) as tot
        FROM item_tran_apt
        WHERE no_kunj = %s
          AND UPPER(COALESCE(NULLIF(ditanggung, ''), 'Y')) = 'Y'
          AND UPPER(COALESCE(NULLIF(ok_bpjs, ''), 'N')) = 'N'
    """, [no_kunj])
    res = cursor.fetchone()
    totals['farmasi'] = Decimal(str(res['tot'] if res and res['tot'] else 0))

    # Lab
    cursor.execute("""
        SELECT COALESCE(SUM(total), 0) as tot
        FROM tran_lab
        WHERE no_kunj = %s
          AND UPPER(COALESCE(NULLIF(ditanggung, ''), 'Y')) = 'Y'
    """, [no_kunj])
    res = cursor.fetchone()
    totals['lab'] = Decimal(str(res['tot'] if res and res['tot'] else 0))

    # Rad
    cursor.execute("SELECT COALESCE(SUM(total), 0) as tot FROM tran_rad WHERE no_kunj = %s", [no_kunj])
    res = cursor.fetchone()
    totals['rad'] = Decimal(str(res['tot'] if res and res['tot'] else 0))

    cursor.execute("""
        UPDATE kunjung
        SET adm=%s, jasa=%s, farmasi=%s, tindakan=%s, bhp=%s,
            lab=%s, rad=%s, kamar=%s, alat=%s, lainnya=%s
        WHERE no=%s
    """, [
        totals['adm'], totals['jasa'], totals['farmasi'], totals['tindakan'], totals['bhp'],
        totals['lab'], totals['rad'], totals['kamar'], totals['alat'], totals['lainnya'],
        no_kunj,
    ])

    # Recalculate jmlbyr ONLY IF id_pembiayaan is not BPJS (71, 72, 74)
    cursor.execute("SELECT id_pembiayaan, fisio, lab_pa, ambulan FROM kunjung WHERE no=%s", [no_kunj])
    k_data = cursor.fetchone()
    if k_data:
        id_pembiayaan = str(k_data['id_pembiayaan'] or '')
        if id_pembiayaan not in ('71', '72', '74'):
            fisio = Decimal(str(k_data.get('fisio') or 0))
            lab_pa = Decimal(str(k_data.get('lab_pa') or 0))
            ambulan = Decimal(str(k_data.get('ambulan') or 0))
            jmlbyr = sum(totals.values(), Decimal('0')) + fisio + lab_pa + ambulan
            cursor.execute("UPDATE kunjung SET jmlbyr=%s WHERE no=%s", [jmlbyr, no_kunj])


def _next_child_no(cursor, table_name, target_kunj):
    """Allocate next unused {target_kunj}-NNN primary key in table_name."""
    cursor.execute(f"SELECT no FROM {table_name} WHERE no LIKE %s", [f"{target_kunj}-%"])
    max_seq = 0
    for row in cursor.fetchall():
        raw_no = str(row['no'] or '')
        if '-' not in raw_no:
            continue
        suffix = raw_no.rsplit('-', 1)[-1]
        if suffix.isdigit():
            max_seq = max(max_seq, int(suffix))
    width = max(3, len(str(max_seq + 1)))
    return f"{target_kunj}-{str(max_seq + 1).zfill(width)}"


def _belongs_to_kunj(item_no, kunj_no):
    s = str(item_no or '')
    return s == kunj_no or s.startswith(f"{kunj_no}-")


def _move_single_item(cursor, raw_table_key, item_no, old_kunj, target_info):
    table_key = normalize_table_key(raw_table_key)
    target_kunj = str(target_info['no'])
    target_noreg = target_info['noreg']
    target_nama = target_info.get('nama') or ''
    target_pembiayaan = target_info.get('id_pembiayaan')
    target_kelas = target_info.get('kelas')

    if table_key in PREFIX_BILLING_TABLES:
        tbl = PREFIX_BILLING_TABLES[table_key]['table']
        cursor.execute(f"SELECT no FROM {tbl} WHERE no = %s", [item_no])
        row = cursor.fetchone()
        if not row:
            raise LookupError(f"Item {item_no} tidak ditemukan pada {tbl}")
        if not _belongs_to_kunj(row['no'], old_kunj):
            raise ValueError(f"Item {item_no} bukan milik kunjungan {old_kunj}")

        new_no = _next_child_no(cursor, tbl, target_kunj)
        cursor.execute(
            f"UPDATE {tbl} SET no = %s, no_old = %s WHERE no = %s",
            [new_no, item_no, item_no],
        )
        return {'table': table_key, 'old_item_no': item_no, 'new_item_no': new_no}

    if table_key == 'farmasi':
        cursor.execute("SELECT no, no_kunj FROM tran_apt WHERE no = %s", [item_no])
        row = cursor.fetchone()
        if not row:
            raise LookupError(f"Resep apotek {item_no} tidak ditemukan")
        if str(row['no_kunj']) != str(old_kunj):
            raise ValueError(f"Resep {item_no} bukan milik kunjungan {old_kunj}")

        cursor.execute(
            """
            UPDATE tran_apt
            SET no_kunj = %s, id_pasien = %s, nama = %s, id_pembiayaan = %s, no_kunj_old = %s
            WHERE no = %s
            """,
            [target_kunj, target_noreg, target_nama, target_pembiayaan, old_kunj, item_no],
        )
        cursor.execute(
            """
            UPDATE item_tran_apt
            SET no_kunj = %s, noreg = %s, no_kunj_old = %s
            WHERE (no = %s OR no LIKE %s)
            """,
            [target_kunj, target_noreg, old_kunj, item_no, f"{item_no}-%"],
        )
        return {'table': 'farmasi', 'old_item_no': item_no, 'new_item_no': item_no}

    if table_key == 'farmasi_item':
        cursor.execute("SELECT no, no_kunj FROM item_tran_apt WHERE no = %s", [item_no])
        row = cursor.fetchone()
        if not row:
            raise LookupError(f"Item farmasi {item_no} tidak ditemukan")
        if str(row['no_kunj']) != str(old_kunj):
            raise ValueError(f"Item farmasi {item_no} bukan milik kunjungan {old_kunj}")
        if str(item_no).upper().startswith('APT-'):
            raise ValueError(
                f"Item {item_no} terikat header resep APT-. Gunakan Pindah pada header resep APT- tersebut."
            )

        new_no = _next_child_no(cursor, 'item_tran_apt', target_kunj)
        cursor.execute(
            """
            UPDATE item_tran_apt
            SET no = %s, no_old = %s, no_kunj = %s, no_kunj_old = %s, noreg = %s
            WHERE no = %s
            """,
            [new_no, item_no, target_kunj, old_kunj, target_noreg, item_no],
        )
        return {'table': 'farmasi_item', 'old_item_no': item_no, 'new_item_no': new_no}

    if table_key == 'lab':
        cursor.execute("SELECT no, no_kunj FROM tran_lab WHERE no = %s", [item_no])
        row = cursor.fetchone()
        if not row:
            raise LookupError(f"Order Lab {item_no} tidak ditemukan")
        if str(row['no_kunj']) != str(old_kunj):
            raise ValueError(f"Order Lab {item_no} bukan milik kunjungan {old_kunj}")

        cursor.execute(
            """
            UPDATE tran_lab
            SET no_kunj = %s, noreg = %s, nama = %s, id_pembiayaan = %s, kelas = %s, no_kunj_old = %s
            WHERE no = %s
            """,
            [target_kunj, target_noreg, target_nama, target_pembiayaan, target_kelas, old_kunj, item_no],
        )
        return {'table': 'lab', 'old_item_no': item_no, 'new_item_no': item_no}

    if table_key == 'rad':
        cursor.execute("SELECT no, no_kunj FROM tran_rad WHERE no = %s", [item_no])
        row = cursor.fetchone()
        if not row:
            raise LookupError(f"Order Radiologi {item_no} tidak ditemukan")
        if str(row['no_kunj']) != str(old_kunj):
            raise ValueError(f"Order Radiologi {item_no} bukan milik kunjungan {old_kunj}")

        cursor.execute(
            """
            UPDATE tran_rad
            SET no_kunj = %s, noreg = %s, nama = %s, id_pembiayaan = %s, kelas = %s, no_kunj_old = %s
            WHERE no = %s
            """,
            [target_kunj, target_noreg, target_nama, target_pembiayaan, target_kelas, old_kunj, item_no],
        )
        return {'table': 'rad', 'old_item_no': item_no, 'new_item_no': item_no}

    raise ValueError(f"Jenis tabel '{raw_table_key}' tidak didukung untuk pemindahan")


def _update_item_date(cursor, raw_table_key, item_no, new_date_str):
    table_key = normalize_table_key(raw_table_key)
    if table_key in PREFIX_BILLING_TABLES:
        cfg = PREFIX_BILLING_TABLES[table_key]
        cursor.execute(f"UPDATE {cfg['table']} SET {cfg['date_col']} = %s WHERE no = %s", [new_date_str, item_no])
    elif table_key == 'farmasi_item':
        cursor.execute("UPDATE item_tran_apt SET tgl = %s WHERE no = %s", [new_date_str, item_no])
    elif table_key == 'farmasi':
        cursor.execute("UPDATE tran_apt SET tgl = %s WHERE no = %s", [new_date_str, item_no])
        cursor.execute("UPDATE item_tran_apt SET tgl = %s WHERE (no = %s OR no LIKE %s)", [new_date_str, item_no, f"{item_no}-%"])
    elif table_key == 'lab':
        cursor.execute("UPDATE tran_lab SET tgl = %s WHERE no = %s", [new_date_str, item_no])
    elif table_key == 'rad':
        cursor.execute("UPDATE tran_rad SET tgl = %s WHERE no = %s", [new_date_str, item_no])
    else:
        raise ValueError(f"Jenis tabel '{raw_table_key}' tidak valid untuk ubah tanggal")


def _sync_tran_apt_totals(cursor, resep_no):
    cursor.execute("""
        SELECT COALESCE(SUM(qty * harga), 0) as subtotal,
               COALESCE(SUM(embalace), 0) as tot_emb
        FROM item_tran_apt WHERE (no = %s OR no LIKE %s)
    """, [resep_no, f"{resep_no}-%"])
    tot_res = cursor.fetchone()
    subtotal = tot_res['subtotal'] if tot_res else 0
    tot_emb = tot_res['tot_emb'] if tot_res else 0
    return subtotal, tot_emb


class TransactionCorrectionView(APIView):
    permission_classes = [IsAuthenticated, IsITPermission]

    def check_it_permission(self, request):
        if not is_it(request.user):
            raise APIException("Akses ditolak. Harus tim IT.")

    def get(self, request, action_type):
        self.check_it_permission(request)
        conn = None
        try:
            conn = get_rssams_connection()
            with conn.cursor(MySQLdb.cursors.DictCursor) as cursor:
                if action_type == 'search':
                    q = request.query_params.get('q', '').strip()
                    if not q:
                        return Response([])
                    cursor.execute("""
                        SELECT a.no, a.noreg, b.nama, a.tgl_masuk
                        FROM kunjung a
                        LEFT JOIN regpasien b ON a.noreg = b.noreg
                        WHERE a.no = %s OR a.noreg = %s OR b.nama LIKE %s
                        ORDER BY a.tgl_masuk DESC LIMIT 50
                    """, [q, q, f"%{q}%"])
                    return Response(serialize_val(cursor.fetchall()))

                elif action_type == 'preview':
                    no_kunj = (request.query_params.get('no_kunj') or '').strip()
                    if not no_kunj:
                        return Response({"error": "no_kunj required"}, status=400)
                    pasien = _fetch_kunjung_summary(cursor, no_kunj)
                    if not pasien:
                        return Response({"error": f"Kunjungan {no_kunj} tidak ditemukan"}, status=404)
                    return Response(serialize_val(pasien))

                elif action_type == 'detail':
                    no_kunj = (request.query_params.get('no_kunj') or '').strip()
                    if not no_kunj:
                        return Response({"error": "no_kunj required"}, status=400)

                    data = {}
                    data['pasien'] = _fetch_kunjung_summary(cursor, no_kunj)
                    if not data['pasien']:
                        return Response({"error": "Kunjungan tidak ditemukan"}, status=404)

                    px = _prefix_params(no_kunj)

                    # Biaya Administrasi
                    cursor.execute("""
                        SELECT a.no, a.kode, a.qty, a.harga, a.tgl, b.uraian, (a.harga * a.qty) as total
                        FROM tb_biaya_adm a
                        LEFT JOIN tarif_adm b ON a.kode = b.id_adm
                        WHERE (a.no = %s OR a.no LIKE %s) ORDER BY a.tgl, a.no
                    """, px)
                    data['adm'] = cursor.fetchall()

                    # Biaya Farmasi (Header APT + child items + direct/non-APT item_tran_apt)
                    cursor.execute("""
                        SELECT no as no_resep, tgl, total, jf, embalace
                        FROM tran_apt WHERE no_kunj = %s ORDER BY tgl, no
                    """, [no_kunj])
                    farmasi_headers = cursor.fetchall()
                    data['farmasi'] = []
                    for fh in farmasi_headers:
                        cursor.execute("""
                            SELECT i.no, i.id_brg, b.nama_barang, i.qty, i.harga, i.embalace,
                                   i.tgl, b.satuan, i.total, i.ok_bpjs, i.ditanggung
                            FROM item_tran_apt i
                            LEFT JOIN dafbrg_farmasi b ON i.id_brg = b.id_brg
                            WHERE (i.no = %s OR i.no LIKE %s) ORDER BY i.tgl, i.no
                        """, [fh['no_resep'], f"{fh['no_resep']}-%"])
                        fh['items'] = cursor.fetchall()
                        data['farmasi'].append(fh)

                    cursor.execute("""
                        SELECT i.no, i.id_brg, b.nama_barang, i.qty, i.harga, i.embalace,
                               i.tgl, b.satuan, i.total, i.id_ruang, r.ruangan as nama_ruang,
                               i.ok_bpjs, i.ditanggung
                        FROM item_tran_apt i
                        LEFT JOIN dafbrg_farmasi b ON i.id_brg = b.id_brg
                        LEFT JOIN kode_ruang r ON i.id_ruang = r.id_ruang
                        WHERE i.no_kunj = %s AND i.no NOT LIKE %s
                        ORDER BY i.tgl, i.no
                    """, [no_kunj, 'APT-%'])
                    data['farmasi_lain'] = cursor.fetchall()

                    # Biaya Jasa
                    cursor.execute("""
                        SELECT a.no, a.id_jasa, b.uraian, a.harga, a.qty, (a.harga * a.qty) as total,
                            a.tgl, a.id_petugas, c.nama as nama_petugas, a.ditanggung, a.no_old
                        FROM tb_biaya_jasa a
                        LEFT JOIN tarif_jasa_tindakan b ON a.id_jasa = b.id
                        LEFT JOIN petugas c ON a.id_petugas = c.id_petugas
                        WHERE (a.no = %s OR a.no LIKE %s) ORDER BY a.tgl, a.no
                    """, px)
                    data['jasa'] = cursor.fetchall()

                    # Biaya Tindakan
                    cursor.execute("""
                        SELECT a.no, a.id_tindakan, b.uraian, a.tarif as harga, a.qty, (a.tarif * a.qty) as total,
                            a.mulai as tgl, a.operator as id_petugas, c.nama as nama_petugas, a.ditanggung, a.no_old
                        FROM tb_biaya_tindakan a
                        LEFT JOIN tarif_jasa_tindakan b ON a.id_tindakan = b.id
                        LEFT JOIN petugas c ON a.operator = c.id_petugas
                        WHERE (a.no = %s OR a.no LIKE %s) ORDER BY a.mulai, a.no
                    """, px)
                    data['tindakan'] = cursor.fetchall()

                    # Biaya BHP
                    cursor.execute("""
                        SELECT no, id_bhp, uraian, harga, qty, (harga * qty) as total, tgl, satuan, ditanggung, no_old
                        FROM tb_biaya_bhp WHERE (no = %s OR no LIKE %s) ORDER BY tgl, no
                    """, px)
                    data['bhp'] = cursor.fetchall()

                    # Biaya Kamar
                    cursor.execute("""
                        SELECT no, tgl_masuk as tgl, tgl_keluar, jml_hari as qty, tarif as harga, kelas, (tarif * jml_hari) as total, no_old
                        FROM tb_biaya_kamar WHERE (no = %s OR no LIKE %s) ORDER BY tgl_masuk, no
                    """, px)
                    data['kamar'] = cursor.fetchall()

                    # Biaya Lab
                    cursor.execute("SELECT no as no_lab, tgl, total, ditanggung FROM tran_lab WHERE no_kunj = %s ORDER BY tgl, no", [no_kunj])
                    lab_headers = cursor.fetchall()
                    data['lab'] = []
                    for lh in lab_headers:
                        cursor.execute("""
                            SELECT i.no, i.id_lab, b.jenis as uraian, i.qty, i.harga, i.bhp, ((i.harga + i.bhp) * i.qty) as total
                            FROM item_tran_lab i
                            LEFT JOIN tarif_lab b ON i.id_lab = b.id_lab
                            WHERE (i.no = %s OR i.no LIKE %s)
                        """, [lh['no_lab'], f"{lh['no_lab']}-%"])
                        lh['items'] = cursor.fetchall()
                        data['lab'].append(lh)

                    # Biaya Rad
                    cursor.execute("SELECT no as no_rad, tgl, total FROM tran_rad WHERE no_kunj = %s ORDER BY tgl, no", [no_kunj])
                    rad_headers = cursor.fetchall()
                    data['rad'] = []
                    for rh in rad_headers:
                        cursor.execute("""
                            SELECT i.no, i.id_rad, b.jenis as uraian, i.qty, i.jasa_layan as harga, i.bhp, ((i.jasa_layan + i.bhp) * i.qty) as total
                            FROM item_tran_rad i
                            LEFT JOIN tarif_radiologi b ON i.id_rad = b.id_rad
                            WHERE (i.no = %s OR i.no LIKE %s)
                        """, [rh['no_rad'], f"{rh['no_rad']}-%"])
                        rh['items'] = cursor.fetchall()
                        data['rad'].append(rh)

                    # Alat
                    cursor.execute("""
                        SELECT no, nama_alat as uraian, harga, qty, (harga * qty) as total, tgl, ditanggung, no_old
                        FROM tb_biaya_alat WHERE (no = %s OR no LIKE %s) ORDER BY tgl, no
                    """, px)
                    data['alat'] = cursor.fetchall()

                    # Lain-lain
                    cursor.execute("""
                        SELECT no, uraian, harga, qty, (harga * qty) as total, tgl, ket, no_old
                        FROM tb_biaya_lain2 WHERE (no = %s OR no LIKE %s) ORDER BY tgl, no
                    """, px)
                    data['lainnya'] = cursor.fetchall()

                    return Response(serialize_val(data))

                return Response({"error": "Unknown GET action"}, status=400)

        except Exception as e:
            import traceback
            traceback.print_exc()
            return Response({"error": str(e)}, status=500)
        finally:
            if conn and conn != getattr(django_connection, 'connection', None):
                try:
                    conn.close()
                except Exception:
                    pass

    def post(self, request, action_type):
        self.check_it_permission(request)
        conn = None
        try:
            conn = get_rssams_connection()
            with conn.cursor(MySQLdb.cursors.DictCursor) as cursor:
                if action_type == 'update-date':
                    table = request.data.get('table')
                    item_no = request.data.get('item_no')
                    new_date = request.data.get('new_date')
                    no_kunj = request.data.get('no_kunj')
                    if not all([table, item_no, new_date, no_kunj]):
                        return Response({"error": "Missing parameters"}, status=400)

                    new_date_str = str(new_date).replace('T', ' ')
                    with rssams_transaction(conn):
                        _update_item_date(cursor, table, item_no, new_date_str)
                    return Response({"message": "Berhasil mengubah tanggal item"})

                elif action_type == 'update-qty':
                    table = normalize_table_key(request.data.get('table'))
                    item_no = request.data.get('item_no')
                    new_qty = request.data.get('new_qty')
                    no_kunj = request.data.get('no_kunj')
                    if not all([table, item_no, new_qty is not None, no_kunj]):
                        return Response({"error": "Missing parameters"}, status=400)

                    try:
                        qty_val = float(new_qty)
                    except (TypeError, ValueError):
                        return Response({"error": "Nilai qty tidak valid"}, status=400)
                    if qty_val <= 0:
                        return Response({"error": "Qty harus lebih dari 0"}, status=400)

                    with rssams_transaction(conn):
                        if table == 'farmasi_item':
                            cursor.execute(
                                "UPDATE item_tran_apt SET qty = %s, total = (%s * harga) + COALESCE(embalace, 0) WHERE no = %s",
                                [qty_val, qty_val, item_no],
                            )
                            if str(item_no).upper().startswith('APT-') and '-' in str(item_no):
                                resep_no = str(item_no).rsplit('-', 1)[0]
                                subtotal, tot_emb = _sync_tran_apt_totals(cursor, resep_no)
                                cursor.execute("UPDATE tran_apt SET total = %s, embalace = %s WHERE no = %s", [subtotal, tot_emb, resep_no])
                            recalculate_kunjung(cursor, no_kunj)
                            return Response({"message": f"Qty obat {item_no} berhasil diubah menjadi {qty_val}"})

                        if table in PREFIX_BILLING_TABLES:
                            cfg = PREFIX_BILLING_TABLES[table]
                            cursor.execute(f"UPDATE {cfg['table']} SET {cfg['qty_col']} = %s WHERE no = %s", [qty_val, item_no])
                            recalculate_kunjung(cursor, no_kunj)
                            return Response({"message": f"Qty {table} berhasil diubah menjadi {qty_val}"})

                    return Response({"error": f"Tabel '{table}' tidak mendukung ubah qty"}, status=400)

                elif action_type == 'batch-sync-date':
                    no_kunj = request.data.get('no_kunj')
                    target_date = request.data.get('target_date')
                    items = request.data.get('items', [])
                    if not no_kunj or not target_date or not items:
                        return Response({"error": "Missing parameters"}, status=400)

                    target_date_str = str(target_date).replace('T', ' ')
                    with rssams_transaction(conn):
                        for item in items:
                            _update_item_date(cursor, item.get('table'), item.get('item_no'), target_date_str)
                    return Response({"message": f"Berhasil sinkronisasi {len(items)} item ke tanggal SEP/Target"})

                elif action_type == 'update-practitioner':
                    table = normalize_table_key(request.data.get('table'))
                    item_no = request.data.get('item_no')
                    new_petugas_id = request.data.get('new_petugas_id')
                    if not all([table, item_no, new_petugas_id]):
                        return Response({"error": "Missing parameters"}, status=400)

                    with rssams_transaction(conn):
                        if table == 'jasa':
                            cursor.execute("UPDATE tb_biaya_jasa SET id_petugas = %s WHERE no = %s", [new_petugas_id, item_no])
                        elif table == 'tindakan':
                            cursor.execute("UPDATE tb_biaya_tindakan SET operator = %s WHERE no = %s", [new_petugas_id, item_no])
                        else:
                            return Response({"error": "Tabel tidak mendukung ubah petugas"}, status=400)
                    return Response({"message": "Berhasil mengubah petugas pelaksana"})

                elif action_type in ('move-item', 'move-items', 'move-prescription'):
                    target_kunj = str(request.data.get('target_kunj') or '').strip()
                    old_kunj = str(request.data.get('old_kunj') or '').strip()
                    raw_items = request.data.get('items')

                    if not raw_items:
                        if action_type == 'move-prescription' or request.data.get('apt_no'):
                            apt_no = str(request.data.get('apt_no') or '').strip()
                            raw_items = [{'table': 'farmasi', 'item_no': apt_no}] if apt_no else []
                        else:
                            t = request.data.get('table')
                            ino = request.data.get('item_no')
                            raw_items = [{'table': t, 'item_no': ino}] if t and ino else []

                    if not target_kunj or not old_kunj or not raw_items:
                        return Response({"error": "Parameter old_kunj, target_kunj, dan item wajib diisi"}, status=400)
                    if old_kunj == target_kunj:
                        return Response({"error": "Kunjungan asal dan tujuan tidak boleh sama"}, status=400)

                    with rssams_transaction(conn):
                        cursor.execute("SELECT no FROM kunjung WHERE no = %s", [old_kunj])
                        if not cursor.fetchone():
                            return Response({"error": f"Kunjungan asal {old_kunj} tidak ditemukan"}, status=404)

                        cursor.execute("""
                            SELECT k.no, k.noreg, k.id_pembiayaan, k.kelas, r.nama
                            FROM kunjung k
                            LEFT JOIN regpasien r ON k.noreg = r.noreg
                            WHERE k.no = %s
                        """, [target_kunj])
                        k_baru = cursor.fetchone()
                        if not k_baru:
                            return Response({"error": f"Kunjungan tujuan {target_kunj} tidak ditemukan"}, status=404)

                        moved = []
                        for item in raw_items:
                            t_key = item.get('table')
                            ino = str(item.get('item_no') or '').strip()
                            if not t_key or not ino:
                                raise ValueError("Setiap item harus memiliki table dan item_no")
                            moved.append(_move_single_item(cursor, t_key, ino, old_kunj, k_baru))

                        recalculate_kunjung(cursor, old_kunj)
                        recalculate_kunjung(cursor, target_kunj)

                    msg = (
                        f"{len(moved)} item billing berhasil dipindahkan ke kunjungan {target_kunj}"
                        if len(moved) > 1
                        else f"Item {moved[0]['old_item_no']} berhasil dipindahkan ke kunjungan {target_kunj}"
                    )
                    return Response({"message": msg, "moved": moved})

                elif action_type == 'toggle-lock':
                    no_kunj = request.data.get('no_kunj')
                    new_status = request.data.get('new_status')
                    if not no_kunj or new_status is None:
                        return Response({"error": "Missing parameters"}, status=400)

                    cursor.execute("UPDATE kunjung SET cek = %s WHERE no = %s", [new_status, no_kunj])
                    status_text = "Terkunci" if str(new_status) == '1' else "Terbuka"
                    return Response({"message": f"Status billing berhasil diubah menjadi {status_text}"})

                elif action_type == 'delete-item':
                    table = normalize_table_key(request.data.get('table'))
                    item_no = request.data.get('item_no')
                    no_kunj = request.data.get('no_kunj')
                    if not all([table, item_no, no_kunj]):
                        return Response({"error": "Missing parameters"}, status=400)

                    with rssams_transaction(conn):
                        if table in PREFIX_BILLING_TABLES:
                            tbl = PREFIX_BILLING_TABLES[table]['table']
                            cursor.execute(f"DELETE FROM {tbl} WHERE no = %s", [item_no])
                        elif table == 'farmasi_item':
                            cursor.execute("DELETE FROM item_tran_apt WHERE no = %s", [item_no])
                            if str(item_no).upper().startswith('APT-') and '-' in str(item_no):
                                resep_no = str(item_no).rsplit('-', 1)[0]
                                subtotal, tot_emb = _sync_tran_apt_totals(cursor, resep_no)
                                cursor.execute("SELECT COUNT(*) as cnt FROM item_tran_apt WHERE (no = %s OR no LIKE %s)", [resep_no, f"{resep_no}-%"])
                                cnt_row = cursor.fetchone()
                                if not cnt_row or (cnt_row['cnt'] or 0) == 0:
                                    cursor.execute("DELETE FROM tran_apt WHERE no = %s", [resep_no])
                                else:
                                    cursor.execute("UPDATE tran_apt SET total = %s, embalace = %s WHERE no = %s", [subtotal, tot_emb, resep_no])
                        elif table == 'farmasi':
                            cursor.execute("DELETE FROM item_tran_apt WHERE (no = %s OR no LIKE %s)", [item_no, f"{item_no}-%"])
                            cursor.execute("DELETE FROM tran_apt WHERE no = %s", [item_no])
                        elif table == 'lab_item':
                            lab_no = str(item_no).rsplit('-', 1)[0] if '-' in str(item_no) else str(item_no)
                            cursor.execute("DELETE FROM item_tran_lab WHERE no = %s", [item_no])
                            cursor.execute("SELECT COALESCE(SUM((harga + bhp) * qty), 0) as tot FROM item_tran_lab WHERE (no = %s OR no LIKE %s)", [lab_no, f"{lab_no}-%"])
                            tot_res = cursor.fetchone()
                            tot_lab = tot_res['tot'] if tot_res else 0
                            if tot_lab == 0:
                                cursor.execute("DELETE FROM tran_lab WHERE no = %s", [lab_no])
                            else:
                                cursor.execute("UPDATE tran_lab SET total = %s WHERE no = %s", [tot_lab, lab_no])
                        elif table == 'lab':
                            cursor.execute("DELETE FROM item_tran_lab WHERE (no = %s OR no LIKE %s)", [item_no, f"{item_no}-%"])
                            cursor.execute("DELETE FROM tran_lab WHERE no = %s", [item_no])
                        elif table == 'rad_item':
                            rad_no = str(item_no).rsplit('-', 1)[0] if '-' in str(item_no) else str(item_no)
                            cursor.execute("DELETE FROM item_tran_rad WHERE no = %s", [item_no])
                            cursor.execute("SELECT COALESCE(SUM((jasa_layan + bhp) * qty), 0) as tot FROM item_tran_rad WHERE (no = %s OR no LIKE %s)", [rad_no, f"{rad_no}-%"])
                            tot_res = cursor.fetchone()
                            tot_rad = tot_res['tot'] if tot_res else 0
                            if tot_rad == 0:
                                cursor.execute("DELETE FROM tran_rad WHERE no = %s", [rad_no])
                            else:
                                cursor.execute("UPDATE tran_rad SET total = %s WHERE no = %s", [tot_rad, rad_no])
                        elif table == 'rad':
                            cursor.execute("DELETE FROM item_tran_rad WHERE (no = %s OR no LIKE %s)", [item_no, f"{item_no}-%"])
                            cursor.execute("DELETE FROM tran_rad WHERE no = %s", [item_no])
                        else:
                            return Response({"error": f"Tabel '{table}' tidak didukung untuk penghapusan"}, status=400)

                        recalculate_kunjung(cursor, no_kunj)

                    return Response({"message": "Item berhasil dihapus"})

                return Response({"error": "Unknown POST action"}, status=400)

        except LookupError as e:
            return Response({"error": str(e)}, status=404)
        except ValueError as e:
            return Response({"error": str(e)}, status=400)
        except Exception as e:
            import traceback
            traceback.print_exc()
            return Response({"error": str(e)}, status=500)
        finally:
            if conn and conn != getattr(django_connection, 'connection', None):
                try:
                    conn.close()
                except Exception:
                    pass
