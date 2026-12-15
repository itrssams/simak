from decimal import Decimal, InvalidOperation
from typing import List, Dict, Any, Optional
from django.db import transaction
from django.db.models import Q, Sum
from django.core.exceptions import PermissionDenied, ValidationError
from django.utils import timezone

from gudang.models.master import Gudang, Barang, Ruang
from gudang.models.numbering import NumberingSequence
from gudang.models.distribution import Permintaan, PermintaanItem, Pengeluaran, PengeluaranItem
from gudang.models.ledger import StokSaldo, StokLedger
from gudang.services.stock import StockService


class DistributionService:
    ACTIVE_PERMINTAAN_STATUSES = (
        Permintaan.STATUS_MENUNGGU,
        Permintaan.STATUS_DISETUJUI,
        Permintaan.STATUS_PROSES_SEBAGIAN,
    )
    ACTIVE_PERMINTAAN_ITEM_STATUSES = (
        PermintaanItem.STATUS_MENUNGGU,
        PermintaanItem.STATUS_DISETUJUI,
        PermintaanItem.STATUS_SEDANG_DIAJUKAN,
    )
    ACTIVE_ITEM_STATUS_LABELS = {
        PermintaanItem.STATUS_MENUNGGU: 'Menunggu ACC',
        PermintaanItem.STATUS_DISETUJUI: 'Disetujui (Belum Diambil)',
        PermintaanItem.STATUS_SEDANG_DIAJUKAN: 'Menunggu Pengadaan',
    }

    @classmethod
    def _serialize_active_item_entry(cls, pi: PermintaanItem) -> Optional[Dict[str, Any]]:
        qty_minta = pi.qty_minta or Decimal('0')
        qty_disetujui = pi.qty_disetujui or Decimal('0')
        qty_dikeluarkan = pi.qty_dikeluarkan or Decimal('0')
        sisa = max(Decimal('0'), qty_disetujui - qty_dikeluarkan)

        # Item yang sudah disetujui dan fisik sudah diambil penuh tidak dianggap masih gantung
        if pi.status == PermintaanItem.STATUS_DISETUJUI and sisa <= Decimal('0'):
            return None

        created_by = pi.permintaan.created_by
        created_by_nama = (created_by.get_full_name() or created_by.username) if created_by else ''
        satuan_txt = pi.satuan or (pi.barang.satuan_dasar.kode if pi.barang and pi.barang.satuan_dasar else '')

        return {
            'id': pi.id,
            'permintaan_id': pi.permintaan_id,
            'nomor': pi.permintaan.nomor,
            'tanggal': str(pi.permintaan.tanggal) if pi.permintaan.tanggal else None,
            'ruang_id': pi.permintaan.ruang_id,
            'ruang_nama': pi.permintaan.ruang_nama or (pi.permintaan.ruang.nama if pi.permintaan.ruang else '-'),
            'barang_id': pi.barang_id,
            'barang_kode': pi.barang.kode if pi.barang else '',
            'barang_nama': pi.barang.nama if pi.barang else '',
            'satuan': satuan_txt,
            'qty_minta': float(qty_minta),
            'qty_disetujui': float(qty_disetujui),
            'qty_dikeluarkan': float(qty_dikeluarkan),
            'sisa_belum_serah': float(sisa),
            'item_status': pi.status,
            'item_status_label': cls.ACTIVE_ITEM_STATUS_LABELS.get(pi.status, pi.get_status_display()),
            'permintaan_status': pi.permintaan.status,
            'permintaan_status_label': pi.permintaan.get_status_display(),
            'created_by_nama': created_by_nama,
        }

    @classmethod
    def get_concurrent_active_items_map(cls, permintaan_list: List[Permintaan]) -> Dict[tuple, List[Dict[str, Any]]]:
        """
        Ambil peta {(ruang_id, barang_id): [entry...]} untuk semua PermintaanItem lain yang belum selesai
        dalam satu query batch agar bebas N+1.
        """
        active_reqs = [p for p in permintaan_list if p and p.status in cls.ACTIVE_PERMINTAAN_STATUSES]
        if not active_reqs:
            return {}

        ruang_ids = {p.ruang_id for p in active_reqs if p.ruang_id}
        barang_ids = {pi.barang_id for p in active_reqs for pi in p.items.all()}
        if not ruang_ids or not barang_ids:
            return {}

        qs = (
            PermintaanItem.objects.filter(
                permintaan__ruang_id__in=ruang_ids,
                barang_id__in=barang_ids,
                permintaan__status__in=cls.ACTIVE_PERMINTAAN_STATUSES,
                status__in=cls.ACTIVE_PERMINTAAN_ITEM_STATUSES,
            )
            .select_related('permintaan', 'permintaan__ruang', 'permintaan__created_by', 'barang', 'barang__satuan_dasar')
            .order_by('-permintaan__tanggal', '-permintaan_id', 'id')
        )

        grouped: Dict[tuple, List[Dict[str, Any]]] = {}
        for pi in qs:
            entry = cls._serialize_active_item_entry(pi)
            if not entry:
                continue
            key = (pi.permintaan.ruang_id, pi.barang_id)
            grouped.setdefault(key, []).append(entry)
        return grouped

    @classmethod
    def find_active_duplicate_items_for_ruang(
        cls,
        ruang_id: int,
        barang_ids: List[int],
        exclude_permintaan_id: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """
        Cek apakah suatu ruangan masih memiliki permintaan aktif (belum selesai)
        untuk daftar barang tertentu, dikelompokkan per barang.
        """
        if not ruang_id or not barang_ids:
            return []

        qs = PermintaanItem.objects.filter(
            permintaan__ruang_id=ruang_id,
            barang_id__in=barang_ids,
            permintaan__status__in=cls.ACTIVE_PERMINTAAN_STATUSES,
            status__in=cls.ACTIVE_PERMINTAAN_ITEM_STATUSES,
        )
        if exclude_permintaan_id:
            qs = qs.exclude(permintaan_id=exclude_permintaan_id)

        qs = qs.select_related(
            'permintaan', 'permintaan__ruang', 'permintaan__created_by', 'barang', 'barang__satuan_dasar'
        ).order_by('-permintaan__tanggal', '-permintaan_id', 'id')

        grouped_by_barang: Dict[int, Dict[str, Any]] = {}
        for pi in qs:
            entry = cls._serialize_active_item_entry(pi)
            if not entry:
                continue
            bucket = grouped_by_barang.get(pi.barang_id)
            if not bucket:
                bucket = {
                    'barang_id': pi.barang_id,
                    'barang_kode': entry['barang_kode'],
                    'barang_nama': entry['barang_nama'],
                    'satuan': entry['satuan'],
                    'active_requests': [],
                }
                grouped_by_barang[pi.barang_id] = bucket
            bucket['active_requests'].append(entry)

        return list(grouped_by_barang.values())

    @classmethod
    def _prepare_permintaan_items(cls, items_data: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        if not items_data or not isinstance(items_data, list):
            raise ValidationError("Daftar barang permintaan tidak boleh kosong.")

        prepared: List[Dict[str, Any]] = []
        for item in items_data:
            barang = item.get('barang')
            if not barang:
                raise ValidationError("Barang wajib dipilih untuk setiap baris permintaan.")
            if isinstance(barang, (int, str)):
                try:
                    barang = Barang.objects.select_related('satuan_dasar').get(id=int(barang))
                except (ValueError, TypeError, Barang.DoesNotExist):
                    raise ValidationError("Barang yang dipilih tidak ditemukan.")

            raw_qty = item.get('qty_minta') if item.get('qty_minta') is not None else item.get('qty')
            try:
                qty_minta = Decimal(str(raw_qty or 0))
            except (InvalidOperation, ValueError, TypeError):
                raise ValidationError(f"Format jumlah minta untuk '{barang.nama}' tidak valid.")
            if qty_minta <= Decimal('0'):
                raise ValidationError(f"Jumlah minta untuk '{barang.nama}' harus lebih dari 0.")

            satuan = str(item.get('satuan') or (barang.satuan_dasar.kode if barang.satuan_dasar else 'PCS')).strip()[:20]
            prepared.append({
                'barang': barang,
                'qty_minta': qty_minta,
                'satuan': satuan,
                'legacy_out_id': item.get('legacy_out_id') or None,
                'keterangan': str(item.get('keterangan') or '').strip()[:255],
            })
        return prepared

    @classmethod
    def _replace_permintaan_items(cls, permintaan: Permintaan, prepared_items: List[Dict[str, Any]]) -> None:
        permintaan.items.all().delete()
        for spec in prepared_items:
            PermintaanItem.objects.create(
                permintaan=permintaan,
                barang=spec['barang'],
                qty_minta=spec['qty_minta'],
                satuan=spec['satuan'],
                qty_disetujui=Decimal('0.000'),
                qty_dikeluarkan=Decimal('0.000'),
                status=PermintaanItem.STATUS_MENUNGGU,
                legacy_out_id=spec['legacy_out_id'],
                keterangan=spec['keterangan'],
            )

    @classmethod
    @transaction.atomic
    def create_permintaan(
        cls,
        ruang: Any,
        items_data: List[Dict[str, Any]],
        user: Any = None,
        tanggal: Optional[Any] = None,
        catatan: str = '',
        legacy_out_id: Optional[int] = None,
        auto_submit: bool = True
    ) -> Permintaan:
        """
        Membuat permohonan amprahan/barang dari unit ruangan.
        Jika auto_submit=True, status langsung MENUNGGU (siap direview gudang).
        """
        prepared_items = cls._prepare_permintaan_items(items_data)

        if isinstance(ruang, (int, str)):
            ruang = Ruang.objects.get(id=ruang)

        tgl = tanggal or timezone.now().date()
        tahun = tgl.year if hasattr(tgl, 'year') else timezone.now().year
        nomor = NumberingSequence.get_next('REQ', tahun=tahun, width=5)

        permintaan = Permintaan.objects.create(
            nomor=nomor,
            tanggal=tgl,
            ruang=ruang,
            ruang_nama=ruang.nama,
            catatan=catatan,
            legacy_out_id=legacy_out_id,
            status=Permintaan.STATUS_MENUNGGU if auto_submit else Permintaan.STATUS_DRAFT,
            created_by=user
        )

        cls._replace_permintaan_items(permintaan, prepared_items)
        return permintaan

    @classmethod
    @transaction.atomic
    def update_permintaan(
        cls,
        permintaan: Permintaan,
        user: Any,
        items_data: Optional[List[Dict[str, Any]]] = None,
        tanggal: Optional[Any] = None,
        catatan: Optional[str] = None,
        ruang: Any = None,
    ) -> Permintaan:
        """
        Memperbarui permohonan amprahan selama masih berstatus DRAFT atau MENUNGGU (belum diproses/disetujui).
        """
        permintaan = Permintaan.objects.select_for_update().get(pk=permintaan.pk)
        if permintaan.status not in (Permintaan.STATUS_DRAFT, Permintaan.STATUS_MENUNGGU):
            raise ValidationError(
                f"Permintaan {permintaan.nomor} tidak dapat diedit karena sudah berstatus {permintaan.get_status_display()}."
            )

        if not (cls._is_logistik_staff_or_admin(user) or cls._user_matches_permintaan_unit(user, permintaan)):
            raise PermissionDenied("Anda tidak berwenang mengedit permintaan unit ini.")

        if permintaan.pengeluaran_list.exists():
            raise ValidationError("Permintaan sudah memiliki dokumen pengeluaran (BPPB) terkait sehingga tidak dapat diedit.")

        if (
            permintaan.items.exclude(status=PermintaanItem.STATUS_MENUNGGU).exists()
            or permintaan.items.filter(Q(qty_disetujui__gt=0) | Q(qty_dikeluarkan__gt=0)).exists()
        ):
            raise ValidationError("Sebagian item pada permintaan ini sudah diproses sehingga tidak dapat diedit.")

        prepared_items = cls._prepare_permintaan_items(items_data) if items_data is not None else None

        update_fields = ['updated_at']
        if ruang is not None and str(ruang).strip() != '':
            if isinstance(ruang, (int, str)):
                try:
                    target_ruang = Ruang.objects.select_related('unit').get(id=int(ruang))
                except (ValueError, TypeError, Ruang.DoesNotExist):
                    raise ValidationError("Ruangan pemohon tidak ditemukan.")
            else:
                target_ruang = ruang

            if target_ruang.id != permintaan.ruang_id and not cls._is_logistik_staff_or_admin(user):
                user_unit = getattr(user, 'unit', None)
                matches_target = bool(
                    user_unit and (
                        target_ruang.unit_id == user_unit.id
                        or (target_ruang.nama or '').strip().lower() == (user_unit.nama or '').strip().lower()
                    )
                )
                if not matches_target:
                    raise PermissionDenied("Unit/ruangan pemohon tidak sesuai dengan unit akun Anda.")

            if target_ruang.id != permintaan.ruang_id:
                permintaan.ruang = target_ruang
                permintaan.ruang_nama = target_ruang.nama
                update_fields.extend(['ruang', 'ruang_nama'])

        if tanggal is not None and str(tanggal).strip() != '':
            permintaan.tanggal = tanggal
            update_fields.append('tanggal')

        if catatan is not None:
            permintaan.catatan = str(catatan)
            update_fields.append('catatan')

        permintaan.save(update_fields=update_fields)

        if prepared_items is not None:
            cls._replace_permintaan_items(permintaan, prepared_items)

        return permintaan

    @classmethod
    def _get_total_stok(cls, barang: Barang) -> Decimal:
        return StokSaldo.objects.filter(barang=barang).aggregate(total=Sum('qty'))['total'] or Decimal('0')

    @classmethod
    def recompute_permintaan_status(cls, permintaan: Permintaan, save: bool = True) -> str:
        """
        Sinkronkan status header Permintaan berdasarkan status seluruh PermintaanItem.
        """
        all_items = list(PermintaanItem.objects.filter(permintaan=permintaan))
        if not all_items:
            return permintaan.status

        if permintaan.status == Permintaan.STATUS_BATAL:
            return permintaan.status

        has_menunggu = any(pi.status == PermintaanItem.STATUS_MENUNGGU for pi in all_items)
        has_sedang_diajukan = any(pi.status == PermintaanItem.STATUS_SEDANG_DIAJUKAN for pi in all_items)
        has_siap_serah = any(
            pi.status == PermintaanItem.STATUS_DISETUJUI
            and (pi.qty_disetujui or Decimal('0')) > (pi.qty_dikeluarkan or Decimal('0'))
            for pi in all_items
        )
        has_selesai = any(
            pi.status == PermintaanItem.STATUS_SELESAI
            or (
                pi.status == PermintaanItem.STATUS_DISETUJUI
                and (pi.qty_disetujui or Decimal('0')) > Decimal('0')
                and (pi.qty_dikeluarkan or Decimal('0')) >= (pi.qty_disetujui or Decimal('0'))
            )
            for pi in all_items
        )

        if has_menunggu and permintaan.status == Permintaan.STATUS_DRAFT:
            return permintaan.status

        update_fields = ['status', 'updated_at']
        if has_sedang_diajukan or (has_menunggu and (has_siap_serah or has_selesai)):
            new_status = Permintaan.STATUS_PROSES_SEBAGIAN
        elif has_menunggu:
            new_status = Permintaan.STATUS_MENUNGGU
        elif has_siap_serah:
            new_status = Permintaan.STATUS_DISETUJUI
        elif has_selesai:
            new_status = Permintaan.STATUS_SELESAI
        else:
            new_status = Permintaan.STATUS_DITOLAK
            if not permintaan.alasan_tolak:
                reasons = [
                    f"{pi.barang.nama}: {pi.alasan_tolak}"
                    for pi in all_items
                    if pi.status in (PermintaanItem.STATUS_DITOLAK, PermintaanItem.STATUS_BATAL_PENGADAAN) and pi.alasan_tolak
                ]
                if reasons:
                    permintaan.alasan_tolak = '; '.join(reasons[:5])
                    update_fields.append('alasan_tolak')

        permintaan.status = new_status
        if save:
            permintaan.save(update_fields=update_fields)
        return new_status

    @classmethod
    @transaction.atomic
    def submit_permintaan(cls, permintaan: Permintaan, user: Any = None) -> Permintaan:
        if permintaan.status != Permintaan.STATUS_DRAFT:
            raise ValidationError(f"Hanya permintaan berstatus DRAFT yang dapat diajukan (status saat ini: {permintaan.status}).")
        permintaan.status = Permintaan.STATUS_MENUNGGU
        permintaan.save(update_fields=['status', 'updated_at'])
        return permintaan

    @classmethod
    @transaction.atomic
    def approve_permintaan(
        cls,
        permintaan: Permintaan,
        user: Any,
        items_approval: Optional[List[Dict[str, Any]]] = None
    ) -> Permintaan:
        """
        Approver (Koordinator/Kasi) meninjau permintaan barang dari unit ruangan:
        - SETUJUI: isi qty_disetujui (> 0 dan <= stok gudang). Tidak membuat backorder untuk selisih pengurangan.
        - AJUKAN: masukkan ke antrean pengadaan (SEDANG_DIAJUKAN) karena stok kosong / belum mencukupi.
        - TOLAK: tolak baris barang dengan alasan penolakan yang jelas.
        """
        if permintaan.status not in (Permintaan.STATUS_MENUNGGU, Permintaan.STATUS_DRAFT):
            raise ValidationError(f"Permintaan {permintaan.nomor} tidak dalam status menunggu persetujuan (status: {permintaan.status}).")

        if items_approval:
            approval_map = {}
            has_explicit_decision = False
            for item in items_approval:
                if 'id' not in item:
                    continue
                try:
                    pi_id = int(item['id'])
                except (ValueError, TypeError):
                    continue
                keputusan_raw = str(item.get('keputusan') or '').strip().upper()
                if keputusan_raw:
                    has_explicit_decision = True
                qty_val = Decimal('0')
                if item.get('qty_disetujui') is not None and str(item.get('qty_disetujui')).strip() != '':
                    try:
                        qty_val = Decimal(str(item['qty_disetujui']))
                    except (ValueError, TypeError):
                        raise ValidationError("Format qty disetujui tidak valid.")
                approval_map[pi_id] = {
                    'keputusan': keputusan_raw,
                    'qty_disetujui': qty_val,
                    'alasan_tolak': str(item.get('alasan_tolak') or item.get('alasan') or '').strip(),
                    'keterangan': str(item.get('keterangan') or '').strip(),
                }

            total_qty_approved = Decimal('0')
            total_sedang_diajukan = 0
            total_ditolak = 0

            for pi in permintaan.items.select_related('barang', 'barang__satuan_dasar').all():
                if pi.status in (
                    PermintaanItem.STATUS_SELESAI,
                    PermintaanItem.STATUS_DISETUJUI,
                ) and (pi.qty_dikeluarkan or Decimal('0')) > Decimal('0'):
                    continue
                cfg = approval_map.get(pi.id)
                if not cfg:
                    continue

                satuan_txt = pi.satuan or (pi.barang.satuan_dasar.kode if pi.barang.satuan_dasar else 'item')
                keputusan = cfg['keputusan']
                qty_app = cfg['qty_disetujui']
                alasan = cfg['alasan_tolak']
                catatan_verif = cfg['keterangan']

                if not keputusan:
                    # Kompatibilitas pemanggil lama yang hanya mengirim qty_disetujui
                    keputusan = 'SETUJUI' if qty_app > Decimal('0') else 'TOLAK'

                update_pi_fields = ['qty_disetujui', 'status', 'alasan_tolak']
                if keputusan == 'SETUJUI':
                    if qty_app <= Decimal('0'):
                        raise ValidationError(
                            f"Qty disetujui untuk '{pi.barang.nama}' harus lebih dari 0 jika memilih Setujui."
                        )
                    total_stok = cls._get_total_stok(pi.barang)
                    if qty_app > total_stok:
                        raise ValidationError(
                            f"Qty disetujui untuk '{pi.barang.nama}' ({qty_app} {satuan_txt}) melebihi stok gudang yang tersedia ({total_stok} {satuan_txt})."
                        )
                    pi.qty_disetujui = qty_app
                    pi.status = PermintaanItem.STATUS_DISETUJUI
                    pi.alasan_tolak = ''
                    if catatan_verif:
                        existing_ket = (pi.keterangan or '').strip()
                        pi.keterangan = (
                            f"{existing_ket} · ACC: {catatan_verif}" if existing_ket and catatan_verif not in existing_ket else catatan_verif
                        )[:255]
                        update_pi_fields.append('keterangan')
                    total_qty_approved += qty_app
                elif keputusan == 'AJUKAN':
                    total_stok = cls._get_total_stok(pi.barang)
                    if total_stok > Decimal('0'):
                        raise ValidationError(
                            f"Stok '{pi.barang.nama}' masih tersedia di gudang ({total_stok} {satuan_txt}); gunakan keputusan Setujui atau Tolak."
                        )
                    pi.qty_disetujui = Decimal('0.000')
                    pi.status = PermintaanItem.STATUS_SEDANG_DIAJUKAN
                    pi.alasan_tolak = ''
                    if catatan_verif:
                        existing_ket = (pi.keterangan or '').strip()
                        pi.keterangan = (
                            f"{existing_ket} · Pengadaan: {catatan_verif}" if existing_ket and catatan_verif not in existing_ket else catatan_verif
                        )[:255]
                        update_pi_fields.append('keterangan')
                    total_sedang_diajukan += 1
                elif keputusan == 'TOLAK':
                    reason_text = alasan or catatan_verif
                    if has_explicit_decision and not reason_text:
                        raise ValidationError(
                            f"Alasan penolakan untuk '{pi.barang.nama}' wajib diisi saat menolak item."
                        )
                    pi.qty_disetujui = Decimal('0.000')
                    pi.status = PermintaanItem.STATUS_DITOLAK
                    pi.alasan_tolak = reason_text[:255] if reason_text else 'Tidak disetujui oleh verifikator logistik'
                    total_ditolak += 1
                else:
                    raise ValidationError(f"Keputusan '{keputusan}' untuk '{pi.barang.nama}' tidak dikenal.")

                pi.save(update_fields=update_pi_fields)

            if not has_explicit_decision and total_qty_approved <= Decimal('0') and total_sedang_diajukan == 0:
                raise ValidationError(
                    "Tidak ada barang yang disetujui (seluruh kuantitas 0). Jika seluruh barang tidak disetujui atau stok kosong, silakan gunakan tombol Tolak Permintaan."
                )
        else:
            total_qty_approved = Decimal('0')
            for pi in permintaan.items.select_related('barang', 'barang__satuan_dasar').all():
                if pi.qty_minta <= Decimal('0'):
                    raise ValidationError(f"Qty minta untuk '{pi.barang.nama}' tidak boleh 0.")
                total_stok = cls._get_total_stok(pi.barang)
                if total_stok <= Decimal('0'):
                    pi.qty_disetujui = Decimal('0.000')
                    pi.status = PermintaanItem.STATUS_SEDANG_DIAJUKAN
                    pi.alasan_tolak = ''
                elif pi.qty_minta > total_stok:
                    pi.qty_disetujui = total_stok
                    pi.status = PermintaanItem.STATUS_DISETUJUI
                    pi.alasan_tolak = ''
                    total_qty_approved += total_stok
                else:
                    pi.qty_disetujui = pi.qty_minta
                    pi.status = PermintaanItem.STATUS_DISETUJUI
                    pi.alasan_tolak = ''
                    total_qty_approved += pi.qty_minta
                pi.save(update_fields=['qty_disetujui', 'status', 'alasan_tolak'])

            if total_qty_approved <= Decimal('0') and not permintaan.items.filter(status=PermintaanItem.STATUS_SEDANG_DIAJUKAN).exists():
                raise ValidationError(
                    "Seluruh barang yang diminta kosong di gudang (0 stok). Permintaan tidak dapat disetujui."
                )

        cls.recompute_permintaan_status(permintaan, save=False)
        permintaan.approved_by = user
        permintaan.approved_at = timezone.now()
        permintaan.save(update_fields=['status', 'alasan_tolak', 'approved_by', 'approved_at', 'updated_at'])
        return permintaan

    @classmethod
    @transaction.atomic
    def approve_followup_items(
        cls,
        permintaan: Permintaan,
        user: Any,
        items_approval: List[Dict[str, Any]]
    ) -> Permintaan:
        """
        Verifikasi susulan oleh Approver (Mas Febri) untuk item berstatus SEDANG_DIAJUKAN
        setelah stok gudang terisi kembali (via Penerimaan/GRN) agar qty_disetujui tetap dikontrol.
        """
        if permintaan.status not in (Permintaan.STATUS_PROSES_SEBAGIAN, Permintaan.STATUS_DISETUJUI):
            raise ValidationError(
                f"Permintaan {permintaan.nomor} tidak memiliki antrean verifikasi susulan (status: {permintaan.status})."
            )
        if not items_approval:
            raise ValidationError("Data verifikasi susulan item tidak boleh kosong.")

        pi_map = {
            pi.id: pi
            for pi in PermintaanItem.objects.select_for_update().select_related('barang', 'barang__satuan_dasar').filter(permintaan=permintaan)
        }

        processed = 0
        for item in items_approval:
            try:
                pi_id = int(item.get('id'))
            except (TypeError, ValueError):
                continue
            pi = pi_map.get(pi_id)
            if not pi or pi.status not in (PermintaanItem.STATUS_SEDANG_DIAJUKAN, PermintaanItem.STATUS_MENUNGGU):
                continue

            keputusan = str(item.get('keputusan') or 'SETUJUI').strip().upper()
            alasan = str(item.get('alasan_tolak') or item.get('alasan') or '').strip()
            satuan_txt = pi.satuan or (pi.barang.satuan_dasar.kode if pi.barang.satuan_dasar else 'item')
            already_issued = pi.qty_dikeluarkan or Decimal('0')

            if keputusan == 'AJUKAN':
                # Masih tetap menunggu pengadaan
                continue
            elif keputusan == 'SETUJUI':
                try:
                    qty_app = Decimal(str(item.get('qty_disetujui') or 0))
                except (ValueError, TypeError):
                    raise ValidationError(f"Format qty disetujui untuk '{pi.barang.nama}' tidak valid.")
                if qty_app <= Decimal('0'):
                    raise ValidationError(f"Qty disetujui susulan untuk '{pi.barang.nama}' harus lebih dari 0.")
                total_stok = cls._get_total_stok(pi.barang)
                if qty_app > total_stok:
                    raise ValidationError(
                        f"Qty disetujui untuk '{pi.barang.nama}' ({qty_app} {satuan_txt}) melebihi stok gudang saat ini ({total_stok} {satuan_txt})."
                    )
                pi.qty_disetujui = already_issued + qty_app
                pi.status = PermintaanItem.STATUS_DISETUJUI
                pi.alasan_tolak = ''
                pi.save(update_fields=['qty_disetujui', 'status', 'alasan_tolak'])
                processed += 1
            elif keputusan == 'TOLAK':
                if not alasan:
                    raise ValidationError(f"Alasan penolakan susulan untuk '{pi.barang.nama}' wajib diisi.")
                if already_issued > Decimal('0'):
                    pi.qty_disetujui = already_issued
                    pi.status = PermintaanItem.STATUS_SELESAI
                else:
                    pi.qty_disetujui = Decimal('0.000')
                    pi.status = PermintaanItem.STATUS_DITOLAK
                pi.alasan_tolak = alasan[:255]
                pi.save(update_fields=['qty_disetujui', 'status', 'alasan_tolak'])
                processed += 1
            elif keputusan in ('BATAL_PENGADAAN', 'TUTUP'):
                if already_issued > Decimal('0'):
                    pi.qty_disetujui = already_issued
                    pi.status = PermintaanItem.STATUS_SELESAI
                else:
                    pi.qty_disetujui = Decimal('0.000')
                    pi.status = PermintaanItem.STATUS_BATAL_PENGADAAN
                pi.alasan_tolak = (alasan or 'Pengadaan item ditutup oleh petugas')[:255]
                pi.save(update_fields=['qty_disetujui', 'status', 'alasan_tolak'])
                processed += 1
            else:
                raise ValidationError(f"Keputusan susulan '{keputusan}' tidak dikenal.")

        if processed == 0:
            raise ValidationError("Pilih minimal satu item pengadaan untuk disetujui, ditolak, atau ditutup.")

        cls.recompute_permintaan_status(permintaan, save=False)
        permintaan.approved_by = user
        permintaan.approved_at = timezone.now()
        permintaan.save(update_fields=['status', 'alasan_tolak', 'approved_by', 'approved_at', 'updated_at'])
        return permintaan

    @classmethod
    @transaction.atomic
    def close_procurement_item(
        cls,
        permintaan: Permintaan,
        item_id: int,
        user: Any,
        alasan: str = ''
    ) -> Permintaan:
        """
        Menutup / membatalkan sisa item yang berstatus SEDANG_DIAJUKAN secara manual
        agar dokumen permintaan tidak menggantung terbuka selamanya.
        """
        pi = PermintaanItem.objects.select_for_update().filter(permintaan=permintaan, id=item_id).first()
        if not pi:
            raise ValidationError("Item permintaan tidak ditemukan.")
        if pi.status != PermintaanItem.STATUS_SEDANG_DIAJUKAN:
            raise ValidationError(f"Hanya item berstatus SEDANG_DIAJUKAN yang dapat ditutup (status saat ini: {pi.status}).")

        pi.qty_disetujui = Decimal('0.000')
        pi.status = PermintaanItem.STATUS_BATAL_PENGADAAN
        pi.alasan_tolak = (alasan or 'Pengadaan item ditutup / tidak dilanjutkan')[:255]
        pi.save(update_fields=['qty_disetujui', 'status', 'alasan_tolak'])

        cls.recompute_permintaan_status(permintaan, save=True)
        return permintaan

    @classmethod
    def _apply_unfulfilled_item_action(
        cls,
        pi: PermintaanItem,
        action: str,
        alasan: str = '',
    ) -> None:
        """
        Menyesuaikan sisa item DISETUJUI yang tidak diserahkan penuh (misal stok gudang kurang/kosong).
        `pi.qty_dikeluarkan` harus sudah mencerminkan realisasi keluar terbaru sebelum dipanggil.
        """
        act = str(action or 'TUTUP').strip().upper()
        if act == 'SISAKAN':
            return

        reason = str(alasan or '').strip()
        total_out = pi.qty_dikeluarkan or Decimal('0.000')

        if act in ('TUTUP', 'BATAL', 'BATAL_PENGADAAN'):
            default_reason = reason or 'Stok gudang tidak mencukupi saat penyerahan fisik'
            if total_out > Decimal('0'):
                pi.qty_disetujui = total_out
                pi.status = PermintaanItem.STATUS_SELESAI
                existing_ket = (pi.keterangan or '').strip()
                note = f"Sisa ditutup ({default_reason})"
                pi.keterangan = (
                    f"{existing_ket} · {note}" if existing_ket and note not in existing_ket else note
                )[:255]
                pi.save(update_fields=['qty_disetujui', 'status', 'keterangan'])
            else:
                pi.qty_disetujui = Decimal('0.000')
                pi.status = PermintaanItem.STATUS_BATAL_PENGADAAN
                pi.alasan_tolak = default_reason[:255]
                pi.save(update_fields=['qty_disetujui', 'status', 'alasan_tolak'])
        elif act in ('PENGADAAN', 'AJUKAN'):
            pi.qty_disetujui = total_out
            pi.status = PermintaanItem.STATUS_SEDANG_DIAJUKAN
            pi.alasan_tolak = ''
            update_fields = ['qty_disetujui', 'status', 'alasan_tolak']
            if reason:
                existing_ket = (pi.keterangan or '').strip()
                note = f"Dialihkan pengadaan ({reason})"
                pi.keterangan = (
                    f"{existing_ket} · {note}" if existing_ket and note not in existing_ket else note
                )[:255]
                update_fields.append('keterangan')
            pi.save(update_fields=update_fields)
        elif act == 'KEMBALIKAN_MENUNGGU':
            if total_out > Decimal('0'):
                raise ValidationError(
                    f"Item '{pi.barang.nama}' sudah pernah diserahkan sebagian ({total_out}); gunakan Tutup Sisa atau Alihkan ke Pengadaan."
                )
            pi.qty_disetujui = Decimal('0.000')
            pi.status = PermintaanItem.STATUS_MENUNGGU
            pi.alasan_tolak = ''
            update_fields = ['qty_disetujui', 'status', 'alasan_tolak']
            if reason:
                existing_ket = (pi.keterangan or '').strip()
                note = f"ACC dibatalkan ({reason})"
                pi.keterangan = (
                    f"{existing_ket} · {note}" if existing_ket and note not in existing_ket else note
                )[:255]
                update_fields.append('keterangan')
            pi.save(update_fields=update_fields)
        else:
            raise ValidationError(f"Tindak lanjut sisa item '{action}' tidak valid.")

    @classmethod
    @transaction.atomic
    def cancel_item_approval(
        cls,
        permintaan: Permintaan,
        item_id: int,
        user: Any,
        action: str = 'TUTUP',
        alasan: str = '',
    ) -> Permintaan:
        """
        Membatalkan persetujuan (ACC) pada satu baris PermintaanItem yang masih berstatus DISETUJUI
        dan belum diserahkan penuh (misal stok fisik ternyata kurang atau batal diambil).
        """
        permintaan = Permintaan.objects.select_for_update().get(pk=permintaan.pk)
        if permintaan.status in (Permintaan.STATUS_SELESAI, Permintaan.STATUS_BATAL, Permintaan.STATUS_DITOLAK):
            raise ValidationError(f"Permintaan dengan status {permintaan.status} tidak dapat dibatalkan persetujuannya.")

        pi = (
            PermintaanItem.objects.select_for_update()
            .select_related('barang')
            .filter(permintaan=permintaan, id=item_id)
            .first()
        )
        if not pi:
            raise ValidationError("Item permintaan tidak ditemukan.")
        if pi.status != PermintaanItem.STATUS_DISETUJUI:
            raise ValidationError(f"Hanya item berstatus DISETUJUI yang dapat dibatalkan ACC-nya (status saat ini: {pi.status}).")

        sisa = (pi.qty_disetujui or Decimal('0')) - (pi.qty_dikeluarkan or Decimal('0'))
        if sisa <= Decimal('0'):
            raise ValidationError(f"Item '{pi.barang.nama}' sudah diserahkan penuh.")

        if str(action or '').strip().upper() == 'SISAKAN':
            raise ValidationError("Pilih Tutup Sisa, Alihkan ke Pengadaan, atau Kembalikan ke Menunggu ACC.")

        cls._apply_unfulfilled_item_action(pi, action=action, alasan=alasan)
        cls.recompute_permintaan_status(permintaan, save=True)
        return permintaan

    @classmethod
    @transaction.atomic
    def serahkan_permintaan(
        cls,
        permintaan_id: Any,
        user: Any,
        penerima_nama: str = '',
        tanggal: Optional[Any] = None,
        catatan: str = '',
        items_payload: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """
        Tahap 3: Penyerahan fisik oleh petugas logistik.
        Mendukung penyerahan sebagian atau 0 (misal stok berkurang setelah disetujui)
        beserta tindak lanjut sisa per baris (TUTUP, PENGADAAN, KEMBALIKAN_MENUNGGU, atau SISAKAN).
        """
        permintaan = Permintaan.objects.select_for_update().filter(id=permintaan_id).first()
        if not permintaan:
            raise ValidationError("Permintaan tidak ditemukan.")

        if permintaan.status == Permintaan.STATUS_SELESAI:
            raise ValidationError(
                f"Permintaan {permintaan.nomor} sudah SELESAI (barang fisik sudah diserahkan penuh sebelumnya)."
            )

        if permintaan.status not in (Permintaan.STATUS_DISETUJUI, Permintaan.STATUS_PROSES_SEBAGIAN):
            raise ValidationError(
                f"Hanya permintaan berstatus DISETUJUI atau PROSES_SEBAGIAN yang dapat diserahkan fisiknya (status saat ini: {permintaan.status})."
            )

        pi_map = {
            pi.id: pi
            for pi in PermintaanItem.objects.select_for_update().select_related('barang').filter(permintaan=permintaan)
        }

        items_data = []
        pending_adjustments = []

        if items_payload:
            for it in items_payload:
                pi_id = it.get('permintaan_item') or it.get('id')
                try:
                    pi = pi_map.get(int(pi_id)) if pi_id else None
                except (ValueError, TypeError):
                    pi = None

                if not pi or pi.status != PermintaanItem.STATUS_DISETUJUI:
                    continue

                target_qty = pi.qty_disetujui or Decimal('0')
                if target_qty <= Decimal('0'):
                    continue
                sisa = max(Decimal('0'), target_qty - (pi.qty_dikeluarkan or Decimal('0')))
                if sisa <= Decimal('0'):
                    continue

                raw_qty = it.get('qty') if 'qty' in it else it.get('qty_serah', 0)
                try:
                    qty_serah = Decimal(str(0 if raw_qty in (None, '') else raw_qty))
                except Exception:
                    raise ValidationError(f"Format kuantitas serah untuk '{pi.barang.nama}' tidak valid.")

                if qty_serah < Decimal('0'):
                    raise ValidationError(f"Kuantitas serah untuk '{pi.barang.nama}' tidak boleh negatif.")
                if qty_serah > sisa:
                    raise ValidationError(
                        f"Kuantitas serah untuk '{pi.barang.nama}' ({qty_serah}) melebihi sisa jatah permintaan ({sisa})."
                    )

                if qty_serah > Decimal('0'):
                    items_data.append({
                        'barang': pi.barang.id,
                        'permintaan_item': pi.id,
                        'qty': qty_serah,
                        'satuan': it.get('satuan') or pi.satuan,
                        'keterangan': it.get('keterangan') or pi.keterangan,
                    })

                if qty_serah < sisa:
                    raw_action = it.get('sisa_action')
                    default_action = 'TUTUP' if qty_serah == Decimal('0') else 'SISAKAN'
                    sisa_action = str(raw_action or default_action).strip().upper()
                    if sisa_action != 'SISAKAN':
                        alasan_sisa = str(it.get('alasan_sisa') or catatan or '').strip()
                        pending_adjustments.append((pi.id, sisa_action, alasan_sisa))
        else:
            for pi in pi_map.values():
                if pi.status != PermintaanItem.STATUS_DISETUJUI:
                    continue
                target_qty = pi.qty_disetujui or Decimal('0')
                if target_qty <= Decimal('0'):
                    continue
                remaining = max(Decimal('0'), target_qty - (pi.qty_dikeluarkan or Decimal('0')))
                if remaining > Decimal('0'):
                    items_data.append({
                        'barang': pi.barang.id,
                        'permintaan_item': pi.id,
                        'qty': remaining,
                        'satuan': pi.satuan,
                        'keterangan': pi.keterangan,
                    })

        penerima_clean = str(penerima_nama or '').strip()
        if items_data and not penerima_clean:
            raise ValidationError("Nama petugas penerima fisik dari unit ruangan wajib diisi.")

        if not items_data and not pending_adjustments:
            raise ValidationError(
                "Pilih minimal satu item dengan kuantitas diserahkan > 0, atau tutup/alihkan sisa item yang stoknya kurang."
            )

        pengeluaran = None
        if items_data:
            pengeluaran = cls.create_pengeluaran(
                ruang=permintaan.ruang,
                items_data=items_data,
                user=user,
                permintaan=permintaan,
                tanggal=tanggal,
                penerima_nama=penerima_clean,
                catatan=catatan or f"Penyerahan fisik realisasi Permintaan {permintaan.nomor}",
            )
            pengeluaran = cls.approve_pengeluaran(pengeluaran, user=user)

        for adj_pi_id, adj_action, adj_reason in pending_adjustments:
            pi_fresh = PermintaanItem.objects.select_for_update().select_related('barang').get(pk=adj_pi_id)
            cls._apply_unfulfilled_item_action(pi_fresh, action=adj_action, alasan=adj_reason)

        if pending_adjustments:
            permintaan.refresh_from_db()
            cls.recompute_permintaan_status(permintaan, save=True)

        return {'permintaan': permintaan, 'pengeluaran': pengeluaran}

    @classmethod
    @transaction.atomic
    def reject_permintaan(cls, permintaan: Permintaan, user: Any, alasan: str) -> Permintaan:
        if permintaan.status in (Permintaan.STATUS_SELESAI, Permintaan.STATUS_BATAL):
            raise ValidationError(f"Permintaan dengan status {permintaan.status} tidak dapat ditolak.")
        alasan_clean = str(alasan or '').strip()
        for pi in permintaan.items.all():
            if pi.status in (PermintaanItem.STATUS_MENUNGGU, PermintaanItem.STATUS_DISETUJUI, PermintaanItem.STATUS_SEDANG_DIAJUKAN):
                pi.qty_disetujui = Decimal('0.000')
                pi.status = PermintaanItem.STATUS_DITOLAK
                pi.alasan_tolak = alasan_clean[:255]
                pi.save(update_fields=['qty_disetujui', 'status', 'alasan_tolak'])
        permintaan.status = Permintaan.STATUS_DITOLAK
        permintaan.alasan_tolak = alasan_clean
        permintaan.approved_by = user
        permintaan.approved_at = timezone.now()
        permintaan.save(update_fields=['status', 'alasan_tolak', 'approved_by', 'approved_at', 'updated_at'])
        return permintaan

    @classmethod
    def _is_logistik_staff_or_admin(cls, user: Any) -> bool:
        if not user or not getattr(user, 'is_authenticated', False):
            return False
        role = getattr(user, 'role', '')
        return bool(
            user.is_superuser
            or getattr(user, 'username', '') == 'super'
            or getattr(user, 'is_logistik', False)
            or role in ('direktur', 'wakil_direktur', 'superadmin')
        )

    @classmethod
    def _user_matches_permintaan_unit(cls, user: Any, permintaan: Permintaan) -> bool:
        if not user or not getattr(user, 'is_authenticated', False):
            return False
        if permintaan.created_by_id == getattr(user, 'id', None):
            return True
        user_unit = getattr(user, 'unit', None)
        if user_unit:
            if permintaan.ruang and permintaan.ruang.unit_id == user_unit.id:
                return True
            unit_name = (user_unit.nama or '').strip().lower()
            ruang_name = (permintaan.ruang_nama or (permintaan.ruang.nama if permintaan.ruang else '')).strip().lower()
            if unit_name and ruang_name == unit_name:
                return True
        return False

    @classmethod
    def can_user_edit_permintaan(cls, user: Any, permintaan: Permintaan) -> bool:
        if not user or not getattr(user, 'is_authenticated', False):
            return False
        if permintaan.status not in (Permintaan.STATUS_DRAFT, Permintaan.STATUS_MENUNGGU):
            return False
        if any(True for _ in permintaan.pengeluaran_list.all()):
            return False
        for pi in permintaan.items.all():
            if pi.status != PermintaanItem.STATUS_MENUNGGU:
                return False
            if (pi.qty_disetujui or Decimal('0')) > Decimal('0') or (pi.qty_dikeluarkan or Decimal('0')) > Decimal('0'):
                return False
        return cls._is_logistik_staff_or_admin(user) or cls._user_matches_permintaan_unit(user, permintaan)

    @classmethod
    def can_user_cancel_permintaan(cls, user: Any, permintaan: Permintaan) -> bool:
        if not user or not getattr(user, 'is_authenticated', False):
            return False
        if permintaan.status not in (
            Permintaan.STATUS_DRAFT,
            Permintaan.STATUS_MENUNGGU,
            Permintaan.STATUS_DISETUJUI,
            Permintaan.STATUS_PROSES_SEBAGIAN,
        ):
            return False
        return cls._is_logistik_staff_or_admin(user) or cls._user_matches_permintaan_unit(user, permintaan)

    @classmethod
    def can_user_cancel_pengeluaran(cls, user: Any, pengeluaran: Pengeluaran) -> bool:
        if not user or not getattr(user, 'is_authenticated', False):
            return False
        if pengeluaran.status != Pengeluaran.STATUS_DRAFT:
            return False
        role = getattr(user, 'role', '')
        if (
            user.is_superuser
            or getattr(user, 'username', '') == 'super'
            or getattr(user, 'is_logistik', False)
            or role in ('direktur', 'wakil_direktur', 'superadmin')
        ):
            return True
        return pengeluaran.created_by_id == user.id

    @classmethod
    @transaction.atomic
    def batal_permintaan(cls, permintaan: Permintaan, user: Any, alasan: str = '') -> Permintaan:
        """
        Membatalkan permintaan (amprahan) yang belum selesai diserahkan
        (DRAFT, MENUNGGU, DISETUJUI, atau PROSES_SEBAGIAN).
        Penyerahan fisik yang sudah telanjur DISETUJUI tidak diubah/dihapus;
        hanya sisa item yang belum diserahkan dan bon DRAFT yang ditutup/dibatalkan.
        """
        permintaan = Permintaan.objects.select_for_update().get(pk=permintaan.pk)
        if permintaan.status == Permintaan.STATUS_SELESAI:
            raise ValidationError("Permintaan yang sudah selesai diserahkan tidak dapat dibatalkan.")
        if permintaan.status in (Permintaan.STATUS_DITOLAK, Permintaan.STATUS_BATAL):
            raise ValidationError(f"Permintaan dengan status {permintaan.status} tidak dapat dibatalkan.")

        alasan_clean = str(alasan or '').strip()

        # Batalkan bon pengeluaran DRAFT yang belum dipotong stoknya
        draft_outs = Pengeluaran.objects.select_for_update().filter(
            permintaan=permintaan,
            status=Pengeluaran.STATUS_DRAFT
        )
        for out in draft_outs:
            out.status = Pengeluaran.STATUS_BATAL
            out.alasan_batal = alasan_clean or f"Permintaan {permintaan.nomor} dibatalkan."
            out.save(update_fields=['status', 'alasan_batal', 'updated_at'])

        for pi in PermintaanItem.objects.select_for_update().filter(permintaan=permintaan):
            qty_out = pi.qty_dikeluarkan or Decimal('0.000')
            if qty_out > Decimal('0.000'):
                # Item sudah pernah diserahkan sebagian/penuh: kunci sesuai realisasi agar stok/histori konsisten
                pi.qty_disetujui = qty_out
                pi.status = PermintaanItem.STATUS_SELESAI
                pi.save(update_fields=['qty_disetujui', 'status'])
            elif pi.status in (
                PermintaanItem.STATUS_MENUNGGU,
                PermintaanItem.STATUS_DISETUJUI,
                PermintaanItem.STATUS_SEDANG_DIAJUKAN,
            ):
                pi.qty_disetujui = Decimal('0.000')
                pi.status = PermintaanItem.STATUS_BATAL_PENGADAAN
                update_pi = ['qty_disetujui', 'status']
                if alasan_clean:
                    pi.alasan_tolak = alasan_clean[:255]
                    update_pi.append('alasan_tolak')
                pi.save(update_fields=update_pi)

        permintaan.status = Permintaan.STATUS_BATAL
        if alasan_clean:
            permintaan.alasan_tolak = alasan_clean
        permintaan.save(update_fields=['status', 'alasan_tolak', 'updated_at'])
        return permintaan

    @classmethod
    @transaction.atomic
    def batal_pengeluaran(cls, pengeluaran: Pengeluaran, user: Any, alasan: str = '') -> Pengeluaran:
        pengeluaran = Pengeluaran.objects.select_for_update().get(pk=pengeluaran.pk)
        if pengeluaran.status != Pengeluaran.STATUS_DRAFT:
            raise ValidationError("Hanya bon pengeluaran berstatus DRAFT (belum diserahkan) yang dapat dibatalkan.")
        pengeluaran.status = Pengeluaran.STATUS_BATAL
        pengeluaran.alasan_batal = str(alasan or '').strip()
        pengeluaran.save(update_fields=['status', 'alasan_batal', 'updated_at'])
        return pengeluaran

    @classmethod
    @transaction.atomic
    def reverse_pengeluaran(
        cls,
        pengeluaran: Pengeluaran,
        user: Any = None,
        alasan: str = '',
    ) -> Pengeluaran:
        """
        Membalik (reverse) bon pengeluaran barang yang sudah DISETUJUI tetapi
        belum diserahkan fisiknya ke unit:
        1. Membuat mutasi pembalik REV_OUT pada StokLedger & mengembalikan StokSaldo.
        2. Mengurangi qty_dikeluarkan pada PermintaanItem & mengembalikannya ke DISETUJUI (Siap Serah).
        3. Menyinkronkan kembali status Permintaan asal agar siap diserahkan ulang.
        4. Membalik jurnal akuntansi terkait jika sempat ter-post.
        5. Menandai bon Pengeluaran ini sebagai BATAL beserta alasan reversal.
        """
        pengeluaran = Pengeluaran.objects.select_for_update().get(pk=pengeluaran.pk)
        if pengeluaran.status != Pengeluaran.STATUS_DISETUJUI:
            raise ValidationError(
                f"Hanya bon pengeluaran berstatus DISETUJUI yang dapat di-reverse (status saat ini: {pengeluaran.status})."
            )

        alasan_clean = str(alasan or '').strip() or (
            "Reversal penyerahan: barang belum diserahkan ke unit, dikembalikan ke status Siap Serah."
        )

        ledgers = list(
            StokLedger.objects.select_for_update()
            .filter(sumber_tipe='OUT', sumber_id=str(pengeluaran.id), jenis='OUT')
            .order_by('id')
        )
        if not ledgers:
            raise ValidationError(
                f"Tidak ditemukan mutasi kartu stok OUT untuk bon {pengeluaran.nomor}."
            )

        for ledger in ledgers:
            StockService.record_reversal(ledger, alasan=alasan_clean, user=user)

        for item in pengeluaran.items.select_related('permintaan_item').all():
            if not item.permintaan_item_id:
                continue
            pi = PermintaanItem.objects.select_for_update().get(pk=item.permintaan_item_id)
            new_qty_out = max(
                Decimal('0.000'),
                (pi.qty_dikeluarkan or Decimal('0.000')) - (item.qty or Decimal('0.000')),
            )
            pi.qty_dikeluarkan = new_qty_out
            update_pi_fields = ['qty_dikeluarkan']
            if (pi.qty_disetujui or Decimal('0.000')) > new_qty_out and pi.status == PermintaanItem.STATUS_SELESAI:
                pi.status = PermintaanItem.STATUS_DISETUJUI
                update_pi_fields.append('status')
            pi.save(update_fields=update_pi_fields)

        if pengeluaran.permintaan_id:
            permintaan = Permintaan.objects.select_for_update().get(pk=pengeluaran.permintaan_id)
            if permintaan.status != Permintaan.STATUS_BATAL:
                cls.recompute_permintaan_status(permintaan, save=True)

        pengeluaran.status = Pengeluaran.STATUS_BATAL
        pengeluaran.alasan_batal = alasan_clean
        pengeluaran.save(update_fields=['status', 'alasan_batal', 'updated_at'])

        from keuangan.services import AutoPostingService
        AutoPostingService._try_reverse_existing_journal(
            source_type='gudang.Pengeluaran',
            source_id=pengeluaran.id,
            user=user,
            alasan=alasan_clean,
        )

        return pengeluaran

    @classmethod
    @transaction.atomic
    def create_pengeluaran(
        cls,
        ruang: Any,
        items_data: List[Dict[str, Any]],
        user: Any = None,
        permintaan: Optional[Permintaan] = None,
        gudang: Optional[Gudang] = None,
        tanggal: Optional[Any] = None,
        penerima_nama: str = '',
        catatan: str = '',
        legacy_out_id: Optional[int] = None
    ) -> Pengeluaran:
        """
        Membuat draft pengeluaran barang (bon serah terima fisik).
        """
        if not items_data:
            raise ValidationError("Daftar barang pengeluaran tidak boleh kosong.")

        if not permintaan and not legacy_out_id:
            raise ValidationError("Pengeluaran barang fisik wajib berdasarkan dokumen Permintaan Ruangan (Amprahan). Pengeluaran langsung tanpa permintaan tidak diperbolehkan.")

        if isinstance(ruang, (int, str)):
            ruang = Ruang.objects.get(id=ruang)

        if not gudang:
            gudang = Gudang.get_default()

        tgl = tanggal or timezone.now().date()
        tahun = tgl.year if hasattr(tgl, 'year') else timezone.now().year
        nomor = NumberingSequence.get_next('OUT', tahun=tahun, width=5)

        pengeluaran = Pengeluaran.objects.create(
            nomor=nomor,
            permintaan=permintaan,
            gudang=gudang,
            ruang=ruang,
            ruang_nama=ruang.nama,
            tanggal=tgl,
            penerima_nama=str(penerima_nama or '').strip(),
            status=Pengeluaran.STATUS_DRAFT,
            catatan=catatan,
            legacy_out_id=legacy_out_id,
            created_by=user
        )

        total_nilai = Decimal('0.00')

        for item in items_data:
            barang = item['barang']
            if isinstance(barang, (int, str)):
                barang = Barang.objects.get(id=barang)

            permintaan_item = item.get('permintaan_item')
            if isinstance(permintaan_item, (int, str)):
                permintaan_item = PermintaanItem.objects.get(id=permintaan_item)

            qty = Decimal(str(item.get('qty') or 0))
            if qty <= Decimal('0'):
                raise ValidationError(f"Jumlah pengeluaran untuk '{barang.nama}' harus lebih dari 0.")

            satuan = item.get('satuan') or barang.satuan_dasar.kode

            # Dapatkan estimasi HPP berjalan dari stok saldo saat draft dibuat
            saldo = StockService.get_or_lock_saldo(barang, gudang)
            harga_unit = saldo.avg_cost
            subtotal = (qty * harga_unit).quantize(Decimal('0.01'))
            total_nilai += subtotal

            PengeluaranItem.objects.create(
                pengeluaran=pengeluaran,
                permintaan_item=permintaan_item,
                barang=barang,
                qty=qty,
                satuan=satuan,
                harga_unit=harga_unit,
                subtotal=subtotal,
                legacy_out_id=item.get('legacy_out_id') or (permintaan_item.legacy_out_id if permintaan_item else None),
                keterangan=str(item.get('keterangan') or '').strip()
            )

        pengeluaran.total_nilai = total_nilai
        pengeluaran.save(update_fields=['total_nilai'])

        return pengeluaran

    @classmethod
    @transaction.atomic
    def approve_pengeluaran(cls, pengeluaran: Pengeluaran, user: Any) -> Pengeluaran:
        """
        Persetujuan pengeluaran & serah terima fisik:
        1. Potong stok via StockService.record_out (anti stok minus aktif).
        2. Catat nilai HPP aktual dan perbarui subtotal tiap item.
        3. Perbarui qty_dikeluarkan pada permohonan ruang (PermintaanItem).
        4. Jika semua item permohonan telah terpenuhi, ubah status Permintaan jadi SELESAI.
        """
        if pengeluaran.status != Pengeluaran.STATUS_DRAFT:
            raise ValidationError(f"Pengeluaran {pengeluaran.nomor} sudah berstatus {pengeluaran.status}.")

        actual_total_nilai = Decimal('0.00')

        for item in pengeluaran.items.select_related('barang', 'permintaan_item').all():
            ledger = StockService.record_out(
                barang=item.barang,
                gudang=pengeluaran.gudang,
                qty=item.qty,
                sumber_tipe='OUT',
                sumber_id=str(pengeluaran.id),
                sumber_nomor=pengeluaran.nomor,
                keterangan=f"Pengeluaran ke {pengeluaran.ruang_nama} (Penerima: {pengeluaran.penerima_nama or '-'})",
                user=user
            )

            # Update actual HPP and subtotal from ledger
            item.harga_unit = ledger.nilai_unit
            item.subtotal = abs(ledger.nilai_total)
            item.save(update_fields=['harga_unit', 'subtotal'])

            actual_total_nilai += item.subtotal

            # Update fulfilled qty & item status on the room's requisition
            if item.permintaan_item:
                pi = item.permintaan_item
                pi.qty_dikeluarkan += item.qty
                update_pi_fields = ['qty_dikeluarkan']
                if (pi.qty_disetujui or Decimal('0')) > Decimal('0') and pi.qty_dikeluarkan >= pi.qty_disetujui:
                    pi.status = PermintaanItem.STATUS_SELESAI
                    update_pi_fields.append('status')
                pi.save(update_fields=update_pi_fields)

            # Update status di Siaga lama jika terhubung dengan legacy_out_id
            leg_id = item.legacy_out_id or (item.permintaan_item.legacy_out_id if item.permintaan_item else None)
            if leg_id:
                try:
                    from config.db_utils import get_rssams_cursor
                    with get_rssams_cursor() as cursor:
                        cursor.execute("""
                            UPDATE rssams.item_out_log
                            SET status = 'Sudah Diberikan',
                                qty = %s,
                                tgl_verif = NOW()
                            WHERE id = %s
                        """, [item.qty, leg_id])
                except Exception:
                    pass

        # Sinkronkan status permintaan asal (tetap PROSES_SEBAGIAN bila masih ada item SEDANG_DIAJUKAN)
        if pengeluaran.permintaan_id:
            permintaan = Permintaan.objects.select_for_update().get(id=pengeluaran.permintaan_id)
            cls.recompute_permintaan_status(permintaan, save=True)

        pengeluaran.total_nilai = actual_total_nilai
        pengeluaran.status = Pengeluaran.STATUS_DISETUJUI
        pengeluaran.approved_by = user
        pengeluaran.approved_at = timezone.now()
        pengeluaran.save(update_fields=['total_nilai', 'status', 'approved_by', 'approved_at', 'updated_at'])

        # 5. Auto-post Jurnal Pemakaian Persediaan ke Unit / Cost Center (FASE 3 Accounting Hook)
        from keuangan.services import AutoPostingService
        AutoPostingService.post_goods_out_approved(pengeluaran, user=user)

        return pengeluaran

    @classmethod
    @transaction.atomic
    def sync_from_legacy_siaga(cls, user: Any = None) -> Dict[str, Any]:
        """
        Menarik permohonan yang berstatus 'Belum Ditanggapi' dari rssams.item_out_log (SIMRS Siaga)
        ke dalam Permintaan Gudang v2 (gdg_permintaan) dengan status MENUNGGU.
        """
        existing_legacy_ids = set(
            PermintaanItem.objects.filter(legacy_out_id__isnull=False)
            .values_list('legacy_out_id', flat=True)
        )

        barang_map = {b.legacy_id_brg: b for b in Barang.objects.filter(legacy_id_brg__isnull=False)}
        ruang_map = {r.legacy_id_ruang: r for r in Ruang.objects.filter(legacy_id_ruang__isnull=False)}

        from config.db_utils import get_rssams_cursor
        with get_rssams_cursor() as cursor:
            cursor.execute("""
                SELECT id, id_brg, id_ruang, qty_minta, tgl
                FROM rssams.item_out_log
                WHERE status = 'Belum Ditanggapi'
                ORDER BY tgl ASC, id ASC
            """)
            rows = cursor.fetchall()

        groups = {}
        for r in rows:
            leg_id, id_brg, id_ruang, qty_minta, tgl = r
            if str(leg_id) in existing_legacy_ids:
                continue

            barang = barang_map.get(id_brg)
            ruang = ruang_map.get(id_ruang)
            if not barang or not ruang:
                continue

            tgl_date = tgl.date() if hasattr(tgl, 'date') else tgl
            key = (ruang.id, tgl_date)
            if key not in groups:
                groups[key] = {
                    'ruang': ruang,
                    'tanggal': tgl_date,
                    'items': []
                }

            groups[key]['items'].append({
                'barang': barang,
                'qty_minta': Decimal(str(qty_minta)),
                'satuan': barang.satuan_dasar.kode,
                'qty_disetujui': Decimal(str(qty_minta)),
                'legacy_out_id': str(leg_id),
                'keterangan': f'Sync Siaga {leg_id}'
            })

        permintaan_count = 0
        items_count = 0

        for key, g in groups.items():
            if not g['items']:
                continue
            p = cls.create_permintaan(
                ruang=g['ruang'],
                items_data=g['items'],
                user=user,
                tanggal=g['tanggal'],
                catatan='Sinkronisasi otomatis dari antrean Siaga RS',
                auto_submit=True
            )
            permintaan_count += 1
            items_count += len(g['items'])

        return {
            'permintaan_created': permintaan_count,
            'items_created': items_count
        }
