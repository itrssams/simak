import calendar
import datetime
import io

from django.db import transaction
from django.utils import timezone
from sdm.models import Pegawai, Shift, JadwalMaster, JadwalKoreksi, JadwalDinas


def kelompok_shift_untuk(pegawai_or_kategori) -> str:
    """
    Memetakan Pegawai atau nilai kategori Pegawai ke Shift.kelompok:
    - SHIFT, NON_SHIFT -> UMUM
    - CS -> CS
    - SECURITY_DRIVER -> SECURITY_DRIVER
    - MITRA -> MITRA
    """
    if hasattr(pegawai_or_kategori, 'kategori'):
        kategori = pegawai_or_kategori.kategori
    else:
        kategori = str(pegawai_or_kategori or '').strip().upper()

    if kategori in ('SHIFT', 'NON_SHIFT', 'UMUM', ''):
        return 'UMUM'
    if kategori in ('CS', 'SECURITY_DRIVER', 'MITRA'):
        return kategori
    return 'UMUM'


def validate_shift_for_pegawai(pegawai: Pegawai, shift: Shift) -> None:
    """
    Memastikan shift.kelompok sesuai dengan kelompok shift pegawai.
    Melempar ValueError dengan pesan jelas jika tidak sesuai.
    """
    expected = kelompok_shift_untuk(pegawai)
    if shift.kelompok != expected:
        raise ValueError(
            f"Shift [{shift.kode}] berasal dari kelompok '{shift.get_kelompok_display()}' ({shift.kelompok}), "
            f"sedangkan pegawai '{pegawai.nama}' termasuk kelompok '{expected}'."
        )


def build_shifts_lookup():
    """
    Membangun dictionary lookup (kelompok, kode_upper) -> Shift
    untuk pencarian cepat tanpa query berulang.
    """
    lookup = {}
    for s in Shift.objects.all():
        lookup[(s.kelompok, s.kode.strip().upper())] = s
    return lookup


def build_pegawai_lookup():
    """
    Membangun struktur lookup Pegawai yang aman terhadap:
    - PIN dengan leading zero ('0334' vs '334')
    - Nama kembar beda PIN ('Putriani' PIN 335 vs 325, 'Nur Aisa' PIN 334 vs 323)
    - Selisih PIN di Excel vs DB ('YUDA DARMA PUTRA' PIN 332 di Excel vs 324 di DB)
    """
    exact_pin_name = {}
    exact_pin = {}
    variant_pin = {}
    by_name = {}

    all_pegawai = list(Pegawai.objects.all().order_by('id'))
    for p in all_pegawai:
        nama_low = p.nama.strip().lower()
        # Simpan yang pertama muncul agar tidak tertimpa duplikat ID lebih besar
        by_name.setdefault(nama_low, p)
        if p.pin:
            raw_p = str(p.pin).strip()
            exact_pin[raw_p] = p
            exact_pin_name[(raw_p, nama_low)] = p

    for p in all_pegawai:
        if p.pin:
            raw_p = str(p.pin).strip()
            for var in (raw_p.lstrip('0') or '0', raw_p.zfill(3), raw_p.zfill(4)):
                if var not in exact_pin:
                    variant_pin.setdefault(var, p)

    return {
        'exact_pin_name': exact_pin_name,
        'exact_pin': exact_pin,
        'variant_pin': variant_pin,
        'by_name': by_name,
    }


def find_pegawai(pin_raw, nama_raw='', lookup=None):
    """
    Mencari Pegawai dengan urutan prioritas:
    1. Exact (PIN, Nama)
    2. Variant PIN (lstrip '0' / zfill) + Exact Nama
    3. Exact Nama (menangani kasus typo PIN di Excel seperti Yuda Darma Putra PIN 332 vs Mita PIN 332)
    4. Exact PIN
    5. Variant PIN
    """
    if lookup is None:
        lookup = build_pegawai_lookup()

    pin_str = str(pin_raw).strip() if pin_raw is not None else ''
    nama_low = str(nama_raw).strip().lower() if nama_raw else ''

    # 1. Exact (PIN, Nama)
    if pin_str and nama_low and (pin_str, nama_low) in lookup['exact_pin_name']:
        return lookup['exact_pin_name'][(pin_str, nama_low)]

    # 2. Variant PIN + Exact Nama
    if pin_str and nama_low:
        for var in (pin_str.lstrip('0') or '0', pin_str.zfill(3), pin_str.zfill(4)):
            if (var, nama_low) in lookup['exact_pin_name']:
                return lookup['exact_pin_name'][(var, nama_low)]
            cand = lookup['exact_pin'].get(var) or lookup['variant_pin'].get(var)
            if cand and cand.nama.strip().lower() == nama_low:
                return cand

    # 3. Exact Nama
    if nama_low and nama_low in lookup['by_name']:
        return lookup['by_name'][nama_low]

    # 4. Exact PIN
    if pin_str and pin_str in lookup['exact_pin']:
        return lookup['exact_pin'][pin_str]

    # 5. Variant PIN
    if pin_str:
        for var in (pin_str.lstrip('0') or '0', pin_str.zfill(3), pin_str.zfill(4)):
            cand = lookup['variant_pin'].get(var) or lookup['exact_pin'].get(var)
            if cand:
                return cand

    return None


def resolve_shift_for_pegawai(pegawai_or_kategori, raw_kode: str, shifts_lookup=None):
    """
    Mencari objek Shift berdasarkan kelompok pegawai dan kode shift (case-insensitive).
    Menangani alias kode sesuai aturan Excel:
    - 'ST' <-> 'St' / 'ST'
    - 'PB' -> 'PB' untuk CS, atau alias ke 'PR' untuk UMUM & SECURITY_DRIVER
    - 'PR' -> 'PR' untuk UMUM & SECURITY_DRIVER, atau alias ke 'PB' untuk CS
    """
    if not raw_kode:
        return None

    kelompok = kelompok_shift_untuk(pegawai_or_kategori)
    kode = str(raw_kode).strip().upper()

    if shifts_lookup is None:
        shifts_lookup = build_shifts_lookup()

    shift_obj = shifts_lookup.get((kelompok, kode))
    if shift_obj:
        return shift_obj

    # Alias handling sesuai Excel
    if kode == 'PB' and kelompok in ('UMUM', 'SECURITY_DRIVER'):
        return shifts_lookup.get((kelompok, 'PR'))
    if kode == 'PR' and kelompok == 'CS':
        return shifts_lookup.get((kelompok, 'PB'))

    return None


def rebuild_jadwal_final(pegawai_ids=None, start=None, end=None):
    """
    Menghitung ulang dan menyinkronkan tabel JadwalDinas (final) dari:
        JadwalMaster (dasar) + JadwalKoreksi (override per sel)
    Aturan (setara rumus INDEX/MATCH + VLOOKUP di sheet 'JADWAL DINAS (3)' Excel):
    - Jika ada JadwalKoreksi pada (pegawai, tanggal) -> pakai shift koreksi, sumber='koreksi'
    - Jika tidak ada koreksi tetapi ada JadwalMaster -> pakai shift master, sumber='master'
    - Jika keduanya tidak ada -> hapus baris JadwalDinas pada (pegawai, tanggal) tersebut.
    Berjalan dalam transaction.atomic dan bersifat idempoten.
    """
    master_qs = JadwalMaster.objects.select_related('shift', 'pegawai', 'created_by')
    koreksi_qs = JadwalKoreksi.objects.select_related('shift', 'pegawai', 'tukar', 'created_by')
    existing_qs = JadwalDinas.objects.select_related('shift', 'shift_master', 'koreksi')

    if pegawai_ids is not None:
        p_ids = list(pegawai_ids)
        master_qs = master_qs.filter(pegawai_id__in=p_ids)
        koreksi_qs = koreksi_qs.filter(pegawai_id__in=p_ids)
        existing_qs = existing_qs.filter(pegawai_id__in=p_ids)

    if start is not None:
        master_qs = master_qs.filter(tanggal__gte=start)
        koreksi_qs = koreksi_qs.filter(tanggal__gte=start)
        existing_qs = existing_qs.filter(tanggal__gte=start)

    if end is not None:
        master_qs = master_qs.filter(tanggal__lte=end)
        koreksi_qs = koreksi_qs.filter(tanggal__lte=end)
        existing_qs = existing_qs.filter(tanggal__lte=end)

    master_map = {(m.pegawai_id, m.tanggal): m for m in master_qs}
    koreksi_map = {(k.pegawai_id, k.tanggal): k for k in koreksi_qs}
    existing_map = {(j.pegawai_id, j.tanggal): j for j in existing_qs}

    all_keys = set(master_map.keys()) | set(koreksi_map.keys())
    stale_ids = [
        j.id for key, j in existing_map.items()
        if key not in all_keys
    ]

    to_create = []
    to_update = []
    from_master_count = 0
    from_koreksi_count = 0

    for key in sorted(all_keys, key=lambda x: (x[1], x[0])):
        pid, tgl = key
        m = master_map.get(key)
        k = koreksi_map.get(key)

        shift_master_obj = m.shift if m else None

        if k is not None:
            final_shift = k.shift
            sumber = 'koreksi'
            koreksi_obj = k
            catatan = k.alasan or f"Koreksi ({k.get_jenis_display()})"
            created_by = k.created_by or (m.created_by if m else None)
            from_koreksi_count += 1
        else:
            final_shift = m.shift
            sumber = 'master'
            koreksi_obj = None
            catatan = m.catatan or 'Jadwal Master'
            created_by = m.created_by
            from_master_count += 1

        existing = existing_map.get(key)
        if existing is not None:
            changed = (
                existing.shift_id != final_shift.id or
                existing.shift_master_id != (shift_master_obj.id if shift_master_obj else None) or
                existing.sumber != sumber or
                existing.koreksi_id != (koreksi_obj.id if koreksi_obj else None) or
                existing.catatan != catatan
            )
            if changed:
                existing.shift = final_shift
                existing.shift_master = shift_master_obj
                existing.sumber = sumber
                existing.koreksi = koreksi_obj
                existing.catatan = catatan
                if created_by:
                    existing.created_by = created_by
                to_update.append(existing)
        else:
            to_create.append(
                JadwalDinas(
                    pegawai_id=pid,
                    tanggal=tgl,
                    shift=final_shift,
                    shift_master=shift_master_obj,
                    sumber=sumber,
                    koreksi=koreksi_obj,
                    catatan=catatan[:200] if catatan else '',
                    created_by=created_by,
                )
            )

    with transaction.atomic():
        deleted_count = 0
        if stale_ids:
            deleted_count, _ = JadwalDinas.objects.filter(id__in=stale_ids).delete()
        if to_create:
            JadwalDinas.objects.bulk_create(to_create, batch_size=1000)
        if to_update:
            JadwalDinas.objects.bulk_update(
                to_update,
                fields=['shift', 'shift_master', 'sumber', 'koreksi', 'catatan', 'created_by'],
                batch_size=1000,
            )

    return {
        'total_final': len(all_keys),
        'from_master': from_master_count,
        'from_koreksi': from_koreksi_count,
        'created': len(to_create),
        'updated': len(to_update),
        'deleted': deleted_count,
    }


def _normalize_excel_pin(pin_raw) -> str:
    if pin_raw is None or isinstance(pin_raw, bool):
        return ''
    if isinstance(pin_raw, int):
        return str(pin_raw)
    if isinstance(pin_raw, float):
        return str(int(pin_raw)) if pin_raw.is_integer() else str(pin_raw).strip()
    return str(pin_raw).strip()


def _is_numeric_cell(val) -> bool:
    if val is None or isinstance(val, bool):
        return False
    if isinstance(val, (int, float)):
        return True
    if isinstance(val, str):
        return val.strip().isdigit()
    return False


def _find_master_sheet_name(sheetnames):
    for s in sheetnames:
        if s.strip().lower() == 'master':
            return s
    for s in sheetnames:
        if 'master' in s.strip().lower():
            return s
    return None


def _extract_master_date_columns(rows, header_row_idx, nama_col, req_bulan=None, req_tahun=None):
    """
    Mendeteksi kolom tanggal pada sheet MASTER:
    1. Kolom date/datetime di baris header atau baris atas di kanan kolom NAMA.
    2. Fallback jika hanya sel tanggal awal yang ter-cache (=G6+1 belum dievaluasi Excel).
    3. Fallback header integer 1..31 (format Export Excel SIMAK) dengan bulan & tahun dari parameter.
    Memfilter rollover tanggal bulan berikutnya agar tidak masuk ke bulan target.
    """
    header_row = rows[header_row_idx]
    scan_rows = [header_row] + [rows[i] for i in range(0, min(header_row_idx + 2, len(rows))) if i != header_row_idx]

    raw_date_cols = {}
    for row_candidate in scan_rows:
        found = {}
        for ci in range(nama_col + 1, len(row_candidate)):
            val = row_candidate[ci]
            if isinstance(val, datetime.datetime):
                found[ci] = val.date()
            elif isinstance(val, datetime.date):
                found[ci] = val
        if found:
            raw_date_cols = found
            break

    if raw_date_cols:
        sorted_cols = sorted(raw_date_cols.items())
        first_col, first_date = sorted_cols[0]
        detected_tahun, detected_bulan = first_date.year, first_date.month

        # Fallback jika rumus =G6+1 belum di-cache Excel (hanya 1 sel tanggal terbaca)
        if len(raw_date_cols) == 1:
            _, max_days_det = calendar.monthrange(detected_tahun, detected_bulan)
            max_cols_avail = max(len(r) for r in rows[:min(15, len(rows))])
            for offset in range(1, max_days_det):
                ci = first_col + offset
                if ci >= max_cols_avail:
                    break
                raw_date_cols[ci] = first_date + datetime.timedelta(days=offset)

        if req_bulan is not None and req_tahun is not None:
            target_bulan = int(req_bulan)
            target_tahun = int(req_tahun)
            _, total_days = calendar.monthrange(target_tahun, target_bulan)
            date_cols = {}
            for ci, tgl in raw_date_cols.items():
                if tgl.year == detected_tahun and tgl.month == detected_bulan and 1 <= tgl.day <= total_days:
                    date_cols[ci] = datetime.date(target_tahun, target_bulan, tgl.day)
        else:
            target_tahun, target_bulan = detected_tahun, detected_bulan
            _, total_days = calendar.monthrange(target_tahun, target_bulan)
            date_cols = {
                ci: tgl for ci, tgl in raw_date_cols.items()
                if tgl.year == target_tahun and tgl.month == target_bulan
            }
        return target_tahun, target_bulan, total_days, date_cols

    # Fallback header integer 1..31
    int_cols = {}
    for ci in range(nama_col + 1, len(header_row)):
        val = header_row[ci]
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            day_num = int(val)
            if 1 <= day_num <= 31 and val == day_num and day_num not in int_cols.values():
                int_cols[ci] = day_num

    if int_cols:
        if req_bulan is None or req_tahun is None:
            raise ValueError(
                'Periode bulan dan tahun tidak terdeteksi otomatis dari header tanggal Excel. '
                'Silakan pilih bulan dan tahun tujuan secara manual.'
            )
        target_bulan = int(req_bulan)
        target_tahun = int(req_tahun)
        _, total_days = calendar.monthrange(target_tahun, target_bulan)
        date_cols = {
            ci: datetime.date(target_tahun, target_bulan, day_num)
            for ci, day_num in int_cols.items()
            if 1 <= day_num <= total_days
        }
        return target_tahun, target_bulan, total_days, date_cols

    raise ValueError('Kolom tanggal (1 s/d akhir bulan) tidak ditemukan pada sheet MASTER.')


def parse_and_import_master_excel(
    file_bytes: bytes,
    user=None,
    bulan=None,
    tahun=None,
    overwrite: bool = True,
    dry_run: bool = False,
):
    """
    Mem-parsing sheet MASTER dari workbook Excel jadwal dinas RS (.xlsm/.xlsx),
    memvalidasi pegawai & kode shift, lalu menyimpan ke JadwalMaster dan
    menjalankan rebuild_jadwal_final agar JadwalDinas tersinkron otomatis.
    """
    import openpyxl

    if bulan is not None:
        bulan = int(bulan)
        if not (1 <= bulan <= 12):
            raise ValueError('Parameter bulan harus antara 1 sampai 12.')
    if tahun is not None:
        tahun = int(tahun)
        if not (2000 <= tahun <= 2100):
            raise ValueError('Parameter tahun tidak valid.')

    wb = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True, read_only=True)
    try:
        sheet_name = _find_master_sheet_name(wb.sheetnames)
        if not sheet_name:
            available = ', '.join(wb.sheetnames) or '-'
            raise ValueError(
                f"Sheet 'MASTER' tidak ditemukan dalam file Excel. Sheet tersedia: {available}"
            )

        ws = wb[sheet_name]
        rows = list(ws.iter_rows(min_row=1, max_row=ws.max_row, max_col=45, values_only=True))
    finally:
        wb.close()

    if not rows:
        raise ValueError(f"Sheet '{sheet_name}' kosong.")

    # Deteksi baris header (scan baris 1..15)
    header_row_idx = None
    nama_col = None
    for idx in range(min(15, len(rows))):
        r = rows[idx]
        for ci, cell_val in enumerate(r):
            if isinstance(cell_val, str) and cell_val.strip().upper() in ('NAMA', 'NAMA PEGAWAI'):
                header_row_idx = idx
                nama_col = ci
                break
        if header_row_idx is not None:
            break

    if header_row_idx is None or nama_col is None:
        raise ValueError("Header kolom 'NAMA' tidak ditemukan pada 15 baris pertama sheet MASTER.")

    header_row = rows[header_row_idx]
    no_col = nama_col - 2 if nama_col >= 2 else -1
    pin_col = nama_col - 1 if nama_col >= 1 else -1

    for ci in range(nama_col):
        h_val = header_row[ci]
        if isinstance(h_val, str):
            h_up = h_val.strip().upper()
            if h_up in ('NO', 'NO.'):
                no_col = ci
            elif h_up in ('PIN', 'FINGERPRINT ID'):
                pin_col = ci

    target_tahun, target_bulan, total_days, date_cols = _extract_master_date_columns(
        rows, header_row_idx, nama_col, req_bulan=bulan, req_tahun=tahun
    )
    if not date_cols:
        raise ValueError(f"Tidak ada kolom tanggal valid untuk periode {target_bulan}/{target_tahun}.")

    sorted_date_cols = sorted(date_cols.items(), key=lambda x: x[0])

    peg_lookup = build_pegawai_lookup()
    shift_lookup = build_shifts_lookup()

    matched_pegawai_ids = set()
    seen_pegawai_ids = set()
    unmatched_pegawai = []
    duplicate_pegawai = []
    invalid_cells = []
    parsed_entries = {}  # (pegawai_id, date) -> shift_id
    shift_breakdown = {}

    ignored_names = {'NAMA', 'NAMA PEGAWAI', 'JUMLAH', 'TOTAL', 'RUANGAN'}

    for row_idx in range(header_row_idx + 1, len(rows)):
        r = rows[row_idx]
        excel_row_num = row_idx + 1

        nama_raw = r[nama_col] if nama_col < len(r) else None
        if nama_raw is None:
            continue
        nama_str = str(nama_raw).strip()
        if not nama_str or nama_str.startswith('=') or nama_str.startswith('"=') or nama_str.upper() in ignored_names:
            continue

        no_val = r[no_col] if 0 <= no_col < len(r) else None
        pin_raw = r[pin_col] if 0 <= pin_col < len(r) else None
        pin_str = _normalize_excel_pin(pin_raw)

        if not _is_numeric_cell(no_val) and not pin_str:
            continue

        peg = find_pegawai(pin_str, nama_str, peg_lookup)
        if not peg:
            unmatched_pegawai.append({
                'row': excel_row_num,
                'pin': pin_str or '-',
                'nama': nama_str,
            })
            continue

        matched_pegawai_ids.add(peg.id)
        if peg.id in seen_pegawai_ids:
            duplicate_pegawai.append({
                'row': excel_row_num,
                'pin': pin_str or '-',
                'nama': nama_str,
                'matched_nama': peg.nama,
            })
        seen_pegawai_ids.add(peg.id)

        for ci, tgl in sorted_date_cols:
            cell_val = r[ci] if ci < len(r) else None
            if cell_val is None or isinstance(cell_val, (int, float, bool)):
                continue
            kode_raw = str(cell_val).strip()
            if not kode_raw or kode_raw == '-' or kode_raw.startswith('='):
                continue

            shift_obj = resolve_shift_for_pegawai(peg, kode_raw, shift_lookup)
            if shift_obj is None:
                invalid_cells.append({
                    'row': excel_row_num,
                    'pin': pin_str or '-',
                    'nama': peg.nama,
                    'tanggal': tgl.isoformat(),
                    'kode': kode_raw,
                })
                continue

            parsed_entries[(peg.id, tgl)] = shift_obj.id
            shift_breakdown[shift_obj.kode] = shift_breakdown.get(shift_obj.kode, 0) + 1

    if not matched_pegawai_ids:
        raise ValueError(
            f"Tidak ada data pegawai yang cocok dengan master Pegawai SIMAK pada sheet '{sheet_name}'."
        )

    month_start = datetime.date(target_tahun, target_bulan, 1)
    month_end = datetime.date(target_tahun, target_bulan, total_days)

    existing_qs = JadwalMaster.objects.filter(
        pegawai_id__in=matched_pegawai_ids,
        tanggal__gte=month_start,
        tanggal__lte=month_end,
    )
    existing_map = {(jm.pegawai_id, jm.tanggal): jm for jm in existing_qs}

    to_create = []
    to_update = []
    skipped_count = 0
    now_ts = timezone.now()
    import_note = f'Import Excel Master ({sheet_name})'

    for (pid, tgl), new_shift_id in parsed_entries.items():
        existing = existing_map.get((pid, tgl))
        if existing is None:
            to_create.append(
                JadwalMaster(
                    pegawai_id=pid,
                    tanggal=tgl,
                    shift_id=new_shift_id,
                    catatan=import_note,
                    created_by=user,
                )
            )
        elif overwrite and existing.shift_id != new_shift_id:
            existing.shift_id = new_shift_id
            existing.catatan = import_note
            if user is not None:
                existing.created_by = user
            existing.updated_at = now_ts
            to_update.append(existing)
        else:
            skipped_count += 1

    if dry_run:
        return {
            'dry_run': True,
            'sheet_name': sheet_name,
            'bulan': target_bulan,
            'tahun': target_tahun,
            'total_days': total_days,
            'matched_pegawai_count': len(matched_pegawai_ids),
            'unmatched_pegawai_count': len(unmatched_pegawai),
            'unmatched_pegawai': unmatched_pegawai[:50],
            'duplicate_pegawai': duplicate_pegawai[:20],
            'total_valid_cells': len(parsed_entries),
            'existing_master_count': len(existing_map),
            'will_create_count': len(to_create),
            'will_update_count': len(to_update),
            'will_skip_count': skipped_count,
            'shift_breakdown': dict(sorted(shift_breakdown.items(), key=lambda x: -x[1])),
            'invalid_cells_count': len(invalid_cells),
            'invalid_cells': invalid_cells[:50],
        }

    with transaction.atomic():
        if to_create:
            JadwalMaster.objects.bulk_create(to_create, batch_size=1000)
        if to_update:
            JadwalMaster.objects.bulk_update(
                to_update,
                fields=['shift_id', 'catatan', 'created_by', 'updated_at'],
                batch_size=1000,
            )
        rebuild_summary = rebuild_jadwal_final(
            pegawai_ids=list(matched_pegawai_ids),
            start=month_start,
            end=month_end,
        )

    return {
        'detail': (
            f"Berhasil mengimpor {len(parsed_entries)} sel Jadwal Master "
            f"untuk {len(matched_pegawai_ids)} pegawai periode {target_bulan}/{target_tahun} "
            f"({len(to_create)} baru, {len(to_update)} diperbarui)."
        ),
        'dry_run': False,
        'sheet_name': sheet_name,
        'bulan': target_bulan,
        'tahun': target_tahun,
        'total_days': total_days,
        'matched_pegawai_count': len(matched_pegawai_ids),
        'unmatched_pegawai_count': len(unmatched_pegawai),
        'unmatched_pegawai': unmatched_pegawai[:50],
        'duplicate_pegawai': duplicate_pegawai[:20],
        'total_valid_cells': len(parsed_entries),
        'created_count': len(to_create),
        'updated_count': len(to_update),
        'skipped_count': skipped_count,
        'shift_breakdown': dict(sorted(shift_breakdown.items(), key=lambda x: -x[1])),
        'invalid_cells_count': len(invalid_cells),
        'invalid_cells': invalid_cells[:50],
        'rebuild_summary': rebuild_summary,
    }
