from decimal import Decimal, ROUND_HALF_UP
from django.db import transaction
from django.utils import timezone
from django.core.exceptions import PermissionDenied, ValidationError

from gudang.models import (
    SuratPesanan, SuratPesananItem, Penerimaan, PenerimaanItem,
    NumberingSequence, Gudang, Barang
)
from gudang.services.stock import StockService


class PurchasingService:
    @staticmethod
    def _check_approver_permission(user, creator):
        """
        Validasi aturan approval:
        1. Khusus superuser atau username 'super' bisa semuanya tanpa batasan
        2. Role minimal kepala_seksi ke atas (kepala_seksi, manajer, wakil_direktur, direktur)
        3. Pembuat dokumen TIDAK BOLEH menyetujui dokumen buatannya sendiri (creator != approver)
        """
        if not user or not user.is_authenticated:
            raise ValidationError("Pengguna harus login untuk menyetujui dokumen.")

        if user.is_superuser or getattr(user, 'username', '') == 'super':
            return True

        role = getattr(user, 'role', None)
        valid_roles = ['koordinator', 'kepala_seksi', 'manajer', 'wakil_direktur', 'direktur']
        if role not in valid_roles:
            raise ValidationError("Hanya Koordinator, Kepala Seksi, Manajer, Wadir, atau Direktur yang dapat memberikan persetujuan.")

        if creator and creator.id == user.id:
            raise ValidationError("Pembuat dokumen tidak boleh menyetujui dokumen buatannya sendiri.")

        return True

    @staticmethod
    def _check_grn_cancel_permission(user, grn):
        if not user or not user.is_authenticated:
            raise PermissionDenied("Pengguna harus login untuk membatalkan Penerimaan (GRN).")
        if user.is_superuser or getattr(user, 'username', '') == 'super':
            return True
        role = getattr(user, 'role', None)
        is_approver = role in ['koordinator', 'kepala_seksi', 'manajer', 'wakil_direktur', 'direktur']
        has_logistik = bool(getattr(user, 'is_logistik', False))
        if grn.status == Penerimaan.STATUS_DRAFT:
            if is_approver or has_logistik or getattr(user, 'view_logistik', False) or grn.created_by_id == user.id:
                return True
            raise PermissionDenied("Hanya pembuat dokumen, petugas logistik, atau Koordinator yang dapat membatalkan Draft GRN.")
        if is_approver or has_logistik:
            return True
        raise PermissionDenied("Hanya petugas Logistik, Koordinator ke atas, atau Superuser yang dapat membatalkan GRN yang sudah disetujui.")

    @staticmethod
    def _check_draft_editor_permission(user, creator):
        if not user or not user.is_authenticated:
            raise PermissionDenied("Pengguna harus login untuk mengedit Draft PO.")
        if (
            user.is_superuser
            or getattr(user, 'username', '') == 'super'
            or getattr(user, 'is_logistik', False)
            or getattr(user, 'view_logistik', False)
            or getattr(user, 'role', None) in ['koordinator', 'kepala_seksi', 'manajer', 'wakil_direktur', 'direktur']
            or (creator and creator.id == user.id)
        ):
            return True
        raise PermissionDenied("Hanya pembuat dokumen, petugas logistik, atau Koordinator yang dapat mengedit Draft PO ini.")

    @classmethod
    def _replace_po_items(cls, po, items_data):
        po.items.all().delete()
        for item in items_data:
            barang = item['barang']
            if isinstance(barang, (int, str)):
                barang = Barang.objects.get(id=barang)

            kemasan = str(item.get('kemasan') or barang.satuan_dasar.kode).strip().upper()
            isi = Decimal(str(item.get('isi') or 1))
            qty_kemasan = Decimal(str(item.get('qty_kemasan') or 0))
            harga_kemasan = Decimal(str(item.get('harga_kemasan') or 0))

            if qty_kemasan <= 0:
                raise ValidationError(f"Jumlah pesanan untuk {barang.nama} harus lebih dari 0.")

            SuratPesananItem.objects.create(
                po=po,
                barang=barang,
                kemasan=kemasan,
                isi=isi,
                qty_kemasan=qty_kemasan,
                harga_kemasan=harga_kemasan
            )
        po.recalculate_total()

    @classmethod
    @transaction.atomic
    def create_po(cls, tanggal, vendor_nama, items_data, user=None, vendor_id=None, catatan=''):
        tahun = tanggal.year if hasattr(tanggal, 'year') else timezone.now().year
        nomor = NumberingSequence.get_next('PO', tahun=tahun, width=5)

        po = SuratPesanan.objects.create(
            nomor=nomor,
            tanggal=tanggal,
            vendor_id=vendor_id,
            vendor_nama=str(vendor_nama).strip(),
            catatan=catatan,
            status=SuratPesanan.STATUS_DRAFT,
            created_by=user
        )

        cls._replace_po_items(po, items_data)
        return po

    @classmethod
    @transaction.atomic
    def update_po(cls, po, tanggal, vendor_nama, items_data, user=None, vendor_id=None, catatan=''):
        po = SuratPesanan.objects.select_for_update().get(pk=po.pk)
        if po.status != SuratPesanan.STATUS_DRAFT:
            raise ValidationError(f"Hanya PO berstatus Draft yang dapat diedit (status saat ini: {po.status}).")
        if po.penerimaan_list.exists():
            raise ValidationError("PO sudah memiliki dokumen penerimaan (GRN) terkait dan tidak dapat diedit.")
        if not items_data:
            raise ValidationError("Minimal 1 item barang harus dimasukkan.")

        cls._check_draft_editor_permission(user, po.created_by)

        po.tanggal = tanggal
        po.vendor_id = vendor_id
        po.vendor_nama = str(vendor_nama).strip()
        po.catatan = catatan
        po.save(update_fields=['tanggal', 'vendor_id', 'vendor_nama', 'catatan', 'updated_at'])

        cls._replace_po_items(po, items_data)
        return po

    @classmethod
    def submit_po(cls, po, user):
        if po.status != SuratPesanan.STATUS_DRAFT:
            raise ValidationError("Hanya PO berstatus Draft yang dapat diajukan.")
        if not po.items.exists():
            raise ValidationError("PO tidak memiliki item barang.")

        po.status = SuratPesanan.STATUS_MENUNGGU
        po.submitted_at = timezone.now()
        po.save(update_fields=['status', 'submitted_at', 'updated_at'])
        return po

    @classmethod
    def approve_po(cls, po, user):
        if po.status != SuratPesanan.STATUS_MENUNGGU:
            raise ValidationError("Hanya PO berstatus Menunggu Approval yang dapat disetujui.")

        cls._check_approver_permission(user, po.created_by)

        po.status = SuratPesanan.STATUS_DISETUJUI
        po.approved_by = user
        po.approved_at = timezone.now()
        po.catatan_tolak = ''
        po.save(update_fields=['status', 'approved_by', 'approved_at', 'catatan_tolak', 'updated_at'])
        return po

    @classmethod
    def reject_po(cls, po, user, catatan_tolak=''):
        if po.status != SuratPesanan.STATUS_MENUNGGU:
            raise ValidationError("Hanya PO berstatus Menunggu Approval yang dapat ditolak.")

        cls._check_approver_permission(user, po.created_by)

        po.status = SuratPesanan.STATUS_DITOLAK
        po.approved_by = user
        po.approved_at = timezone.now()
        po.catatan_tolak = str(catatan_tolak or '').strip()
        po.save(update_fields=['status', 'approved_by', 'approved_at', 'catatan_tolak', 'updated_at'])
        return po

    @classmethod
    def _normalize_diskon_items(cls, diskon_items):
        if not diskon_items:
            return [], Decimal('0.00')
        if not isinstance(diskon_items, list):
            raise ValidationError("Format baris diskon tidak valid.")

        cleaned = []
        total_diskon = Decimal('0.00')
        for idx, row in enumerate(diskon_items, start=1):
            if not isinstance(row, dict):
                raise ValidationError(f"Format baris diskon #{idx} tidak valid.")
            desc = str(row.get('deskripsi') or '').strip()
            raw_val = row.get('nilai')
            has_val = raw_val not in (None, '', 0, '0')
            if has_val:
                try:
                    val = Decimal(str(raw_val)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
                except Exception:
                    raise ValidationError(f"Nominal potongan pada baris diskon #{idx} tidak valid.")
            else:
                val = Decimal('0.00')

            if desc and val <= Decimal('0.00'):
                raise ValidationError(f"Baris diskon #{idx} memiliki keterangan '{desc}', tetapi nominal potongan harus lebih dari 0.")
            if not desc and val > Decimal('0.00'):
                raise ValidationError(f"Baris diskon #{idx} memiliki nominal potongan, tetapi keterangan diskonnya masih kosong.")
            if desc and val > Decimal('0.00'):
                cleaned.append({'deskripsi': desc[:150], 'nilai': float(val)})
                total_diskon += val

        return cleaned, total_diskon

    @classmethod
    def _normalize_ppn(cls, ppn_persen, ppn_nominal, dpp):
        try:
            pct = Decimal(str(ppn_persen if ppn_persen not in (None, '') else 0)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        except Exception:
            raise ValidationError("Persentase PPN tidak valid.")
        if pct < Decimal('0.00') or pct > Decimal('100.00'):
            raise ValidationError("Persentase PPN harus antara 0% sampai 100%.")

        if ppn_nominal not in (None, ''):
            try:
                nom = Decimal(str(ppn_nominal)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
            except Exception:
                raise ValidationError("Nominal PPN tidak valid.")
            if nom < Decimal('0.00'):
                raise ValidationError("Nominal PPN tidak boleh negatif.")
        elif pct > Decimal('0.00') and dpp > Decimal('0.00'):
            nom = (dpp * pct / Decimal('100.00')).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        else:
            nom = Decimal('0.00')

        return pct, nom

    @classmethod
    @transaction.atomic
    def create_grn(cls, tanggal, vendor_nama, items_data, user=None, po=None,
                   gudang=None, vendor_id=None, no_faktur='', tgl_jatuh_tempo=None,
                   metode_pembayaran='Kredit', kirim_keuangan=False, catatan='', tutup_po=True,
                   diskon_items=None, ppn_persen=0, ppn_nominal=None):
        if po is not None:
            po = SuratPesanan.objects.select_for_update().get(pk=po.pk)
            if po.status != SuratPesanan.STATUS_DISETUJUI:
                raise ValidationError(
                    f"Surat Pesanan {po.nomor} sudah berstatus {po.get_status_display()} dan tidak dapat dibuatkan penerimaan baru."
                )
            existing_draft = po.penerimaan_list.filter(status=Penerimaan.STATUS_DRAFT).order_by('id').first()
            if existing_draft:
                raise ValidationError(
                    f"Surat Pesanan {po.nomor} sudah memiliki Draft Penerimaan ({existing_draft.nomor}). "
                    f"Setujui atau batalkan draft tersebut terlebih dahulu sebelum membuat penerimaan baru."
                )

        tahun = tanggal.year if hasattr(tanggal, 'year') else timezone.now().year
        nomor = NumberingSequence.get_next('GRN', tahun=tahun, width=5)

        if not gudang:
            gudang = Gudang.get_default()

        cleaned_diskon, total_diskon = cls._normalize_diskon_items(diskon_items)

        grn = Penerimaan.objects.create(
            nomor=nomor,
            po=po,
            gudang=gudang,
            tanggal=tanggal,
            vendor_id=vendor_id or (po.vendor_id if po else None),
            vendor_nama=str(vendor_nama).strip(),
            no_faktur=str(no_faktur or '').strip(),
            tgl_jatuh_tempo=tgl_jatuh_tempo,
            metode_pembayaran=metode_pembayaran,
            diskon_items=cleaned_diskon,
            diskon_total=total_diskon,
            status=Penerimaan.STATUS_DRAFT,
            tutup_po=bool(tutup_po),
            kirim_keuangan=kirim_keuangan,
            catatan=catatan,
            created_by=user
        )

        subtotal_bruto = Decimal('0.00')
        for item in items_data:
            barang = item['barang']
            if isinstance(barang, (int, str)):
                barang = Barang.objects.get(id=barang)

            po_item = item.get('po_item')
            if isinstance(po_item, (int, str)):
                po_item = SuratPesananItem.objects.get(id=po_item)

            kemasan = str(item.get('kemasan') or barang.satuan_dasar.kode).strip().upper()
            isi = Decimal(str(item.get('isi') or 1))
            qty_kemasan = Decimal(str(item.get('qty_kemasan') or 0))
            harga_kemasan = Decimal(str(item.get('harga_kemasan') or 0))

            if qty_kemasan <= 0:
                raise ValidationError(f"Jumlah penerimaan untuk {barang.nama} harus lebih dari 0.")

            if po_item is not None:
                po_item = SuratPesananItem.objects.select_for_update().get(pk=po_item.pk)
                sisa_dasar = (po_item.qty_dasar or Decimal('0.000')) - (po_item.qty_diterima or Decimal('0.000'))
                qty_dasar_masuk = qty_kemasan * (isi if isi > 0 else Decimal('1.000'))
                if sisa_dasar <= Decimal('0.000'):
                    raise ValidationError(f"Item {barang.nama} pada {po.nomor if po else 'PO'} sudah diterima seluruhnya.")
                if qty_dasar_masuk > sisa_dasar:
                    raise ValidationError(
                        f"Jumlah penerimaan untuk {barang.nama} ({qty_dasar_masuk} {barang.satuan_dasar.kode}) "
                        f"melebihi sisa pesanan PO ({sisa_dasar} {barang.satuan_dasar.kode})."
                    )

            pi = PenerimaanItem.objects.create(
                penerimaan=grn,
                po_item=po_item,
                barang=barang,
                kemasan=kemasan,
                isi=isi,
                qty_kemasan=qty_kemasan,
                harga_kemasan=harga_kemasan,
                batch_no=str(item.get('batch_no') or '').strip(),
                exp_date=item.get('exp_date')
            )
            subtotal_bruto += pi.subtotal

        if total_diskon > subtotal_bruto:
            raise ValidationError(
                f"Total potongan diskon (Rp {total_diskon:,.0f}) tidak boleh melebihi subtotal nilai barang (Rp {subtotal_bruto:,.0f})."
            )

        dpp = max(Decimal('0.00'), subtotal_bruto - total_diskon)
        clean_ppn_persen, clean_ppn_nominal = cls._normalize_ppn(ppn_persen, ppn_nominal, dpp)
        grn.ppn_persen = clean_ppn_persen
        grn.ppn_nominal = clean_ppn_nominal
        grn.save(update_fields=['ppn_persen', 'ppn_nominal'])

        grn.recalculate_total()
        return grn

    @classmethod
    @transaction.atomic
    def approve_grn(cls, grn, user):
        grn = Penerimaan.objects.select_for_update().get(pk=grn.pk)
        if grn.status != Penerimaan.STATUS_DRAFT:
            raise ValidationError("Hanya Penerimaan berstatus Draft yang dapat disetujui.")

        cls._check_approver_permission(user, grn.created_by)

        po = None
        if grn.po_id:
            po = SuratPesanan.objects.select_for_update().get(pk=grn.po_id)
            if po.status != SuratPesanan.STATUS_DISETUJUI:
                raise ValidationError(
                    f"Surat Pesanan {po.nomor} sudah berstatus {po.get_status_display()} "
                    f"(kemungkinan sudah diproses melalui penerimaan lain)."
                )

        items = list(grn.items.select_related('barang', 'po_item').all())
        if not items:
            raise ValidationError("Penerimaan tidak memiliki item barang.")

        if po:
            for item in items:
                if item.po_item_id:
                    po_item = SuratPesananItem.objects.select_for_update().get(pk=item.po_item_id)
                    sisa_dasar = (po_item.qty_dasar or Decimal('0.000')) - (po_item.qty_diterima or Decimal('0.000'))
                    if item.qty_dasar > sisa_dasar:
                        raise ValidationError(
                            f"Tidak dapat menyetujui {grn.nomor}: jumlah {item.barang.nama} ({item.qty_dasar}) "
                            f"melebihi sisa pesanan PO {po.nomor} ({sisa_dasar})."
                        )

        grn.recalculate_total()

        # Hitung HPP net per unit (prorata proporsional bila GRN memiliki potongan diskon atau PPN)
        has_discount = grn.diskon_total > Decimal('0.00')
        has_ppn = grn.ppn_nominal > Decimal('0.00')
        needs_prorata = (has_discount or has_ppn) and grn.subtotal_bruto > Decimal('0.00')
        item_hpp_map = {}
        if needs_prorata:
            positive_items = [it for it in items if it.subtotal > Decimal('0.00')]
            remaining_net = grn.total_nilai
            for idx, it in enumerate(positive_items):
                if idx == len(positive_items) - 1:
                    item_net = max(Decimal('0.00'), remaining_net)
                else:
                    item_net = (it.subtotal * grn.total_nilai / grn.subtotal_bruto).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
                    remaining_net -= item_net
                item_hpp_map[it.id] = (item_net / it.qty_dasar).quantize(Decimal('0.0001'), rounding=ROUND_HALF_UP) if it.qty_dasar > 0 else Decimal('0.0000')

        prorata_tags = []
        if has_discount:
            prorata_tags.append("Diskon")
        if has_ppn:
            prorata_tags.append("PPN")
        ket_prorata = f" · Prorata {' & '.join(prorata_tags)} GRN" if prorata_tags else ""

        # 1. Tambah stok via StockService & update PO fulfillment
        for item in items:
            harga_unit_hpp = item_hpp_map.get(item.id, item.harga_dasar)
            StockService.record_in(
                barang=item.barang,
                gudang=grn.gudang,
                qty=item.qty_dasar,
                harga_unit=harga_unit_hpp,
                sumber_tipe='GRN',
                sumber_id=str(grn.id),
                sumber_nomor=grn.nomor,
                keterangan=f"Penerimaan {grn.nomor} dari {grn.vendor_nama} (Faktur: {grn.no_faktur or '-'}){ket_prorata}",
                user=user
            )

            if item.po_item:
                po_item = item.po_item
                po_item.qty_diterima += item.qty_dasar
                po_item.save(update_fields=['qty_diterima'])

        # 2. Cek apakah PO ditutup (default: tutup_po=True langsung SELESAI, atau jika all_fulfilled)
        if grn.po:
            po = grn.po
            tutup = getattr(grn, 'tutup_po', True)
            if tutup:
                po.status = SuratPesanan.STATUS_SELESAI
                po.save(update_fields=['status', 'updated_at'])
            else:
                all_fulfilled = True
                for pi in po.items.all():
                    if pi.qty_diterima < pi.qty_dasar:
                        all_fulfilled = False
                        break
                if all_fulfilled:
                    po.status = SuratPesanan.STATUS_SELESAI
                    po.save(update_fields=['status', 'updated_at'])

        grn.status = Penerimaan.STATUS_DISETUJUI
        grn.approved_by = user
        grn.approved_at = timezone.now()
        grn.save(update_fields=['status', 'approved_by', 'approved_at', 'updated_at'])

        # 3. Auto-sync UtangSupplier & Auto-post Jurnal Pembelian (FASE 3 Accounting Hook)
        from keuangan.services import AutoPostingService
        AutoPostingService.post_grn_approved(grn, user=user)

        return grn

    @classmethod
    @transaction.atomic
    def batal_grn(cls, grn, user, alasan=''):
        """
        Membatalkan Penerimaan (GRN) baik berstatus DRAFT maupun DISETUJUI:
        - Jika DRAFT: ubah status menjadi BATAL beserta alasan.
        - Jika DISETUJUI: buat mutasi reversal REV_IN di StokLedger (menarik kembali stok & nilai),
          kurangi po_item.qty_diterima, sinkronkan status PO bila perlu, dan balik Jurnal/Utang terkait.
        """
        grn = Penerimaan.objects.select_for_update().get(pk=grn.pk)
        if grn.status == Penerimaan.STATUS_BATAL:
            raise ValidationError("Penerimaan (GRN) ini sudah dibatalkan sebelumnya.")

        cls._check_grn_cancel_permission(user, grn)

        alasan_clean = str(alasan or '').strip()
        if not alasan_clean:
            raise ValidationError("Alasan pembatalan penerimaan (GRN) wajib diisi.")

        po = SuratPesanan.objects.select_for_update().get(pk=grn.po_id) if grn.po_id else None

        if grn.status == Penerimaan.STATUS_DISETUJUI:
            from gudang.models import StokLedger
            from keuangan.models import UtangSupplier
            from keuangan.services import AutoPostingService

            utang_filters = UtangSupplier.objects.filter(
                app_siaga_faktur_id=f'GRN-{grn.id}',
                sumber=UtangSupplier.SUMBER_LOGISTIK,
            )
            if grn.utang_supplier_id:
                utang_filters = UtangSupplier.objects.filter(id=grn.utang_supplier_id) | utang_filters
            linked_utang = list(utang_filters.distinct())
            for ut in linked_utang:
                if ut.status not in (UtangSupplier.STATUS_BELUM_DIBAYAR, UtangSupplier.STATUS_DIBATALKAN):
                    raise ValidationError(
                        f"Tidak dapat membatalkan {grn.nomor} karena catatan utang supplier ({ut.nomor_faktur}) "
                        f"sudah berstatus {ut.get_status_display()}."
                    )

            ledgers = list(
                StokLedger.objects.select_for_update()
                .filter(sumber_tipe='GRN', sumber_id=str(grn.id), jenis='IN')
                .order_by('id')
            )
            for ledger in ledgers:
                if not ledger.reversed_by.exists():
                    StockService.record_reversal(ledger, alasan=alasan_clean, user=user)

            for item in grn.items.select_related('po_item').all():
                if item.po_item_id:
                    po_item = SuratPesananItem.objects.select_for_update().get(pk=item.po_item_id)
                    po_item.qty_diterima = max(
                        Decimal('0.000'),
                        (po_item.qty_diterima or Decimal('0.000')) - (item.qty_dasar or Decimal('0.000')),
                    )
                    po_item.save(update_fields=['qty_diterima'])

            if po and po.status == SuratPesanan.STATUS_SELESAI:
                other_closed = po.penerimaan_list.filter(
                    status=Penerimaan.STATUS_DISETUJUI,
                    tutup_po=True,
                ).exclude(pk=grn.pk).exists()
                all_fulfilled = all(
                    (it.qty_diterima or Decimal('0.000')) >= (it.qty_dasar or Decimal('0.000'))
                    for it in po.items.all()
                )
                if not other_closed and not all_fulfilled:
                    po.status = SuratPesanan.STATUS_DISETUJUI
                    po.save(update_fields=['status', 'updated_at'])

            AutoPostingService._try_reverse_existing_journal(
                source_type='gudang.Penerimaan',
                source_id=grn.id,
                user=user,
                alasan=alasan_clean,
            )
            for ut in linked_utang:
                if ut.status == UtangSupplier.STATUS_BELUM_DIBAYAR:
                    ut.status = UtangSupplier.STATUS_DIBATALKAN
                    ut.alasan_batal = alasan_clean
                    ut.dibatalkan_by = user if getattr(user, 'is_authenticated', False) else None
                    ut.dibatalkan_at = timezone.now()
                    ut.save(update_fields=['status', 'alasan_batal', 'dibatalkan_by', 'dibatalkan_at', 'updated_at'])

        grn.status = Penerimaan.STATUS_BATAL
        grn.alasan_batal = alasan_clean
        grn.save(update_fields=['status', 'alasan_batal', 'updated_at'])
        return grn
