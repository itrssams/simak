import hashlib
import os
from collections import defaultdict

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction

from aset.models import (
    Aset,
    AsetDokumen,
    AsetMutasi,
    AsetPemeliharaan,
    AsetPeminjaman,
    AsetPenghapusan,
    AsetPerbaikan,
    AsetPerbaikanLog,
    AsetRiwayat,
)
from aset.services import compress_existing_image_bytes


DOCUMENT_EXTS = {
    '.pdf',
    '.doc',
    '.docx',
    '.xls',
    '.xlsx',
    '.csv',
    '.txt',
    '.zip',
    '.rar',
    '.ppt',
    '.pptx',
}

MEDIA_FIELD_SPECS = (
    (Aset, 'foto_awal', 0, False),
    (Aset, 'foto', 1, False),
    (Aset, 'foto_terkini', 2, False),
    (AsetRiwayat, 'foto', 3, False),
    (AsetPerbaikan, 'foto_kerusakan', 4, False),
    (AsetPerbaikan, 'foto_setelah_perbaikan', 5, False),
    (AsetPerbaikanLog, 'foto', 6, False),
    (AsetMutasi, 'foto_serah_terima', 7, False),
    (AsetPeminjaman, 'foto_pinjam', 8, False),
    (AsetPeminjaman, 'foto_kembali', 9, False),
    (AsetDokumen, 'file', 10, True),
    (AsetPemeliharaan, 'lampiran', 11, True),
    (AsetPenghapusan, 'dokumen_bukti', 12, True),
)


def _norm_rel(path_str):
    return (path_str or '').replace('\\', '/').strip().lstrip('/')


def _abs_media_path(media_root, rel_path):
    parts = [p for p in _norm_rel(rel_path).split('/') if p and p not in ('.', '..')]
    return os.path.join(media_root, *parts)


def _norm_fs_key(abs_path):
    return os.path.normcase(os.path.abspath(abs_path))


def _sha256_bytes(raw_bytes):
    return hashlib.sha256(raw_bytes).hexdigest()


def _scan_db_references():
    """
    Scan seluruh kolom FileField/ImageField modul Aset dan kelompokkan berdasarkan path relatif.
    """
    refs_by_path = defaultdict(list)
    total_refs = 0

    for model_cls, field_name, priority, is_mixed_doc in MEDIA_FIELD_SPECS:
        rows = model_cls.objects.exclude(**{field_name: ''}).exclude(**{f'{field_name}__isnull': True}).values_list('pk', field_name)
        for pk, raw_val in rows:
            rel_path = _norm_rel(raw_val)
            if not rel_path:
                continue
            total_refs += 1
            refs_by_path[rel_path].append((model_cls, field_name, pk, priority, is_mixed_doc))

    return refs_by_path, total_refs


def _choose_canonical_path(paths, refs_by_path):
    def _sort_key(rel_path):
        refs = refs_by_path.get(rel_path, [])
        min_prio = min((r[3] for r in refs), default=999)
        primary_folder_rank = 0 if '/foto_awal/' in rel_path or '/foto/' in rel_path else 1
        return (min_prio, primary_folder_rank, len(rel_path), rel_path)

    return min(paths, key=_sort_key)


def _safe_delete_unreferenced(media_root, candidate_rel_paths):
    """
    Hapus file kandidat hanya jika setelah update DB tidak ada 1 pun record yang masih merujuknya.
    """
    if not candidate_rel_paths:
        return 0, 0

    refs_after, _ = _scan_db_references()
    still_referenced_fs = {
        _norm_fs_key(_abs_media_path(media_root, rel_p))
        for rel_p in refs_after.keys()
    }

    deleted_count = 0
    freed_bytes = 0
    seen_abs = set()
    for rel_p in sorted(set(candidate_rel_paths)):
        abs_p = _abs_media_path(media_root, rel_p)
        fs_key = _norm_fs_key(abs_p)
        if fs_key in seen_abs or fs_key in still_referenced_fs:
            continue
        seen_abs.add(fs_key)
        if os.path.isfile(abs_p):
            size_b = os.path.getsize(abs_p)
            os.remove(abs_p)
            deleted_count += 1
            freed_bytes += size_b

    return deleted_count, freed_bytes


def _apply_path_updates(updates):
    """
    updates: list of (model_cls, field_name, pk, target_rel_path)
    """
    if not updates:
        return 0
    grouped = defaultdict(list)
    for model_cls, field_name, pk, target_rel in updates:
        grouped[(model_cls, field_name, target_rel)].append(pk)

    updated_rows = 0
    with transaction.atomic():
        for (model_cls, field_name, target_rel), pks in grouped.items():
            updated_rows += model_cls.objects.filter(pk__in=pks).update(**{field_name: target_rel})
    return updated_rows


class Command(BaseCommand):
    help = 'Deduplikasi file media aset identik (SHA-256) dan kompres gambar oversized dengan aman.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Simulasikan hasil optimasi tanpa mengubah database atau file di disk.',
        )
        parser.add_argument(
            '--max-kb',
            type=int,
            default=500,
            help='Target ukuran maksimal hasil kompresi dalam KB (default: 500).',
        )
        parser.add_argument(
            '--min-skip-kb',
            type=int,
            default=500,
            help='Lewati kompresi ulang untuk file gambar yang ukurannya <= nilai ini dalam KB (default: 500).',
        )
        parser.add_argument(
            '--max-dim',
            type=int,
            default=1920,
            help='Dimensi maksimal lebar/tinggi gambar dalam piksel (default: 1920).',
        )
        parser.add_argument(
            '--quality',
            type=int,
            default=78,
            help='Kualitas JPEG kompresi (default: 78).',
        )

    def handle(self, *args, **options):
        dry_run = bool(options['dry_run'])
        max_kb = int(options['max_kb'])
        min_skip_kb = int(options['min_skip_kb'])
        max_dim = int(options['max_dim'])
        quality = int(options['quality'])

        media_root = os.path.abspath(str(settings.MEDIA_ROOT))
        mode_label = 'DRY-RUN' if dry_run else 'APPLY'
        self.stdout.write(f'[{mode_label}] Scanning media Aset di {media_root} ...')

        stats = {
            'dry_run': dry_run,
            'total_refs': 0,
            'unique_paths_initial': 0,
            'total_bytes_initial': 0,
            'missing_paths': 0,
            'dedup_files_merged': 0,
            'dedup_rows_updated': 0,
            'dedup_bytes_saved': 0,
            'compressed_files': 0,
            'compressed_rows_updated': 0,
            'compressed_bytes_saved': 0,
            'deleted_files': 0,
            'freed_bytes': 0,
        }

        refs_by_path, total_refs = _scan_db_references()
        stats['total_refs'] = total_refs
        stats['unique_paths_initial'] = len(refs_by_path)

        existing_paths = {}
        for rel_p in refs_by_path.keys():
            abs_p = _abs_media_path(media_root, rel_p)
            if os.path.isfile(abs_p):
                existing_paths[rel_p] = abs_p
                stats['total_bytes_initial'] += os.path.getsize(abs_p)
            else:
                stats['missing_paths'] += 1

        # Tahap 1: Deduplikasi file identik (SHA-256)
        dedup_updates, dedup_old_paths, dedup_stats = self._plan_dedup(
            refs_by_path, existing_paths
        )
        stats['dedup_files_merged'] += dedup_stats['merged_files']
        stats['dedup_bytes_saved'] += dedup_stats['saved_bytes']
        stats['dedup_rows_updated'] += len(dedup_updates)

        if not dry_run and dedup_updates:
            _apply_path_updates(dedup_updates)
            deleted_cnt, freed_b = _safe_delete_unreferenced(media_root, dedup_old_paths)
            stats['deleted_files'] += deleted_cnt
            stats['freed_bytes'] += freed_b

        # Refresh referensi untuk tahap kompresi
        if not dry_run:
            active_refs, _ = _scan_db_references()
            active_existing = {
                rel_p: _abs_media_path(media_root, rel_p)
                for rel_p in active_refs.keys()
                if os.path.isfile(_abs_media_path(media_root, rel_p))
            }
        else:
            # Simulasikan state setelah dedup untuk perhitungan dry-run yang akurat
            merged_set = set(dedup_old_paths)
            active_refs = {
                rel_p: entries
                for rel_p, entries in refs_by_path.items()
                if rel_p not in merged_set
            }
            active_existing = {
                rel_p: abs_p
                for rel_p, abs_p in existing_paths.items()
                if rel_p not in merged_set
            }

        # Tahap 2: Kompresi gambar oversized / resolusi tinggi (> max_dim / > min_skip_kb)
        comp_updates, comp_old_paths, comp_stats = self._process_compression(
            media_root=media_root,
            refs_by_path=active_refs,
            existing_paths=active_existing,
            max_kb=max_kb,
            min_skip_kb=min_skip_kb,
            max_dim=max_dim,
            quality=quality,
            dry_run=dry_run,
        )
        stats['compressed_files'] += comp_stats['compressed_files']
        stats['compressed_bytes_saved'] += comp_stats['saved_bytes']
        stats['compressed_rows_updated'] += len(comp_updates)

        if not dry_run:
            if comp_updates:
                _apply_path_updates(comp_updates)
            if comp_old_paths:
                deleted_cnt, freed_b = _safe_delete_unreferenced(media_root, comp_old_paths)
                stats['deleted_files'] += deleted_cnt
                stats['freed_bytes'] += freed_b

            # Tahap 3: Deduplikasi ulang jika ada dua file berbeda yang hasil kompresinya menjadi identik
            post_refs, _ = _scan_db_references()
            post_existing = {
                rel_p: _abs_media_path(media_root, rel_p)
                for rel_p in post_refs.keys()
                if os.path.isfile(_abs_media_path(media_root, rel_p))
            }
            post_updates, post_old_paths, post_stats = self._plan_dedup(post_refs, post_existing)
            if post_updates:
                stats['dedup_files_merged'] += post_stats['merged_files']
                stats['dedup_bytes_saved'] += post_stats['saved_bytes']
                stats['dedup_rows_updated'] += len(post_updates)
                _apply_path_updates(post_updates)
                deleted_cnt, freed_b = _safe_delete_unreferenced(media_root, post_old_paths)
                stats['deleted_files'] += deleted_cnt
                stats['freed_bytes'] += freed_b

        self._print_summary(stats)

    def _plan_dedup(self, refs_by_path, existing_paths):
        sha_groups = defaultdict(list)
        file_sizes = {}
        for rel_p, abs_p in existing_paths.items():
            try:
                with open(abs_p, 'rb') as fp:
                    data = fp.read()
                file_sizes[rel_p] = len(data)
                sha_groups[_sha256_bytes(data)].append(rel_p)
            except OSError:
                continue

        updates = []
        old_paths = []
        merged_files = 0
        saved_bytes = 0

        for paths in sha_groups.values():
            if len(paths) <= 1:
                continue
            canonical_rel = _choose_canonical_path(paths, refs_by_path)
            for dup_rel in paths:
                if dup_rel == canonical_rel:
                    continue
                merged_files += 1
                saved_bytes += file_sizes.get(dup_rel, 0)
                old_paths.append(dup_rel)
                for model_cls, field_name, pk, _, _ in refs_by_path.get(dup_rel, []):
                    updates.append((model_cls, field_name, pk, canonical_rel))

        return updates, old_paths, {'merged_files': merged_files, 'saved_bytes': saved_bytes}

    def _process_compression(
        self,
        media_root,
        refs_by_path,
        existing_paths,
        max_kb,
        min_skip_kb,
        max_dim,
        quality,
        dry_run,
    ):
        updates = []
        old_paths = []
        compressed_files = 0
        saved_bytes = 0

        for rel_p, abs_p in sorted(existing_paths.items()):
            ext = os.path.splitext(rel_p)[1].lower()
            refs = refs_by_path.get(rel_p, [])
            has_mixed_doc = any(r[4] for r in refs)
            if ext in DOCUMENT_EXTS and has_mixed_doc:
                continue
            if ext in DOCUMENT_EXTS:
                continue

            try:
                with open(abs_p, 'rb') as fp:
                    raw_bytes = fp.read()
            except OSError:
                continue

            new_bytes, did_compress = compress_existing_image_bytes(
                raw_bytes,
                max_size_kb=max_kb,
                max_dim=max_dim,
                quality=quality,
                min_skip_kb=min_skip_kb,
            )
            if not did_compress or not new_bytes:
                continue

            orig_size = len(raw_bytes)
            new_size = len(new_bytes)
            # Hanya terapkan jika ukuran mengecil atau format non-JPEG konversi
            if new_size >= orig_size and ext in ('.jpg', '.jpeg'):
                continue

            compressed_files += 1
            saved_bytes += max(0, orig_size - new_size)

            if ext in ('.jpg', '.jpeg'):
                target_rel = rel_p
            else:
                target_rel = self._pick_non_colliding_jpg_rel(media_root, rel_p)

            if dry_run:
                if target_rel != rel_p:
                    for model_cls, field_name, pk, _, _ in refs:
                        updates.append((model_cls, field_name, pk, target_rel))
                continue

            target_abs = _abs_media_path(media_root, target_rel)
            os.makedirs(os.path.dirname(target_abs), exist_ok=True)
            tmp_abs = f'{target_abs}.tmp_opt'
            with open(tmp_abs, 'wb') as out_fp:
                out_fp.write(new_bytes)
            os.replace(tmp_abs, target_abs)

            if _norm_fs_key(target_abs) != _norm_fs_key(abs_p):
                old_paths.append(rel_p)
                for model_cls, field_name, pk, _, _ in refs:
                    updates.append((model_cls, field_name, pk, target_rel))

        return updates, old_paths, {'compressed_files': compressed_files, 'saved_bytes': saved_bytes}

    def _pick_non_colliding_jpg_rel(self, media_root, rel_path):
        stem = os.path.splitext(_norm_rel(rel_path))[0]
        candidate = f'{stem}.jpg'
        idx = 1
        src_fs = _norm_fs_key(_abs_media_path(media_root, rel_path))
        while True:
            cand_abs = _abs_media_path(media_root, candidate)
            if not os.path.exists(cand_abs) or _norm_fs_key(cand_abs) == src_fs:
                return candidate
            candidate = f'{stem}_opt{idx}.jpg'
            idx += 1

    def _print_summary(self, stats):
        init_mb = stats['total_bytes_initial'] / (1024 * 1024)
        dedup_mb = stats['dedup_bytes_saved'] / (1024 * 1024)
        comp_mb = stats['compressed_bytes_saved'] / (1024 * 1024)
        freed_mb = stats['freed_bytes'] / (1024 * 1024)
        mode_label = 'DRY-RUN' if stats['dry_run'] else 'SELESAI'
        self.stdout.write(
            self.style.SUCCESS(
                f'[{mode_label}] Ringkasan Optimasi Media Aset:\n'
                f'  - Referensi DB aktif    : {stats["total_refs"]} record '
                f'({stats["unique_paths_initial"]} file unik awal, {init_mb:.2f} MB; '
                f'missing di disk: {stats["missing_paths"]})\n'
                f'  - Duplikat SHA-256      : {stats["dedup_files_merged"]} file digabung '
                f'({stats["dedup_rows_updated"]} kolom DB diupdate, hemat {dedup_mb:.2f} MB)\n'
                f'  - Gambar dikompres      : {stats["compressed_files"]} file '
                f'({stats["compressed_rows_updated"]} kolom DB diupdate, hemat {comp_mb:.2f} MB)\n'
                f'  - File dihapus di disk  : {stats["deleted_files"]} file (ruang bebas {freed_mb:.2f} MB)'
            )
        )
