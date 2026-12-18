import os
from datetime import date, timedelta
from decimal import Decimal
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Q, Count, Sum
from django.utils import timezone
from rest_framework import viewsets, permissions, status
from rest_framework.pagination import PageNumberPagination
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import AuthenticationFailed, InvalidToken

from .models import (
    AsetKelompok, AsetKategori, AsetJenis, AsetRuangan,
    Aset, AsetRiwayat, AsetPerbaikan, AsetPerbaikanLog,
    AsetPengaturan, AsetTeknisi, AsetDokumen, AsetPemeliharaan,
    AsetMutasi, AsetPeminjaman,
    AsetPenghapusan,
)
from .serializers import (
    AsetPerbaikanSerializer, AsetPerbaikanFinishSerializer, AsetPerbaikanLogSerializer,
    AsetKelompokSerializer, AsetKategoriSerializer, AsetJenisSerializer,
    AsetRuanganSerializer, AsetRiwayatSerializer,
    AsetQrLabelSerializer, build_public_aset_qr_payload,
    AsetListSerializer, AsetDetailSerializer, AsetInputSerializer,
    AsetKelayakanUpdateSerializer, AsetVerifikasiFinanceSerializer,
    AsetPengaturanSerializer, AsetTeknisiSerializer,
    AsetDokumenSerializer, AsetPemeliharaanSerializer, AsetPemeliharaanSelesaiSerializer,
    AsetMutasiSerializer, AsetPeminjamanSerializer, AsetPeminjamanKembaliSerializer,
    AsetPenghapusanSerializer, AsetPenghapusanNilaiSerializer,
    AsetPenghapusanSetujuiSerializer, AsetPenghapusanEksekusiSerializer,
    compute_aset_status_data,
    clone_mutable_request_data,
    is_financial_viewer, is_aset_manager, can_verify_aset, can_handle_aset_perbaikan, get_aset_accessible_unit_ids,
)
from .services import (
    generate_kode_aset,
    sync_kode_aset_for_asset_change,
    _resolve_kode_aset_year,
    add_months,
    compress_uploaded_aset_image,
)


def _parse_csv_query_list(request, param_name, ignore_values=('all',)):
    values = []
    for raw_val in request.query_params.getlist(param_name):
        for part in raw_val.split(','):
            cleaned = part.strip()
            if cleaned and cleaned not in ignore_values:
                values.append(cleaned)
    return values


def _scope_unit_queryset(qs, user, field_name='unit_id', allow_all=False):
    if allow_all:
        return qs
    accessible_ids = get_aset_accessible_unit_ids(user)
    if accessible_ids is None:
        return qs
    if not accessible_ids:
        return qs.none()
    return qs.filter(**{f'{field_name}__in': accessible_ids})


def _apply_unit_query_param(qs, user, unit_id, field_name='unit_id', allow_all=False):
    if not unit_id:
        return qs
    try:
        parsed_id = int(unit_id)
    except (TypeError, ValueError):
        return qs.none()
    if allow_all:
        return qs.filter(**{field_name: parsed_id})
    accessible_ids = get_aset_accessible_unit_ids(user)
    if accessible_ids is None or parsed_id in accessible_ids:
        return qs.filter(**{field_name: parsed_id})
    return qs.none()


def _resolve_non_admin_unit_id(raw_unit, accessible_ids, fallback_unit_id):
    if len(accessible_ids) <= 1:
        return fallback_unit_id or (accessible_ids[0] if accessible_ids else None)
    if raw_unit in (None, ''):
        return fallback_unit_id if fallback_unit_id in accessible_ids else accessible_ids[0]
    try:
        parsed = int(raw_unit)
    except (TypeError, ValueError):
        return None
    return parsed if parsed in accessible_ids else None
from .services import hitung_penyusutan_aset, generate_jadwal_penyusutan, catat_riwayat_kelayakan, get_ai_asset_suggestions


class IsAsetAdminOrReadOnly(permissions.BasePermission):
    """
    Hanya admin/pengelola aset atau superuser yang boleh create/update/delete master aset.
    User biasa hanya boleh membaca.
    """
    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        if request.method in permissions.SAFE_METHODS:
            return True
        return is_aset_manager(request.user)


class AsetKelompokViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = AsetKelompok.objects.all()
    serializer_class = AsetKelompokSerializer
    permission_classes = [permissions.IsAuthenticated]


class AsetKategoriViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = AsetKategori.objects.all()
    serializer_class = AsetKategoriSerializer
    permission_classes = [permissions.IsAuthenticated]


class AsetJenisViewSet(viewsets.ModelViewSet):
    queryset = AsetJenis.objects.select_related('kategori', 'kelompok_default').all()
    serializer_class = AsetJenisSerializer
    permission_classes = [permissions.IsAuthenticated, IsAsetAdminOrReadOnly]
    filterset_fields = ['kategori', 'kategori__kode']

    def perform_update(self, serializer):
        serializer.instance._updated_by = self.request.user
        serializer.save()

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop('partial', False)
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        self.perform_update(serializer)

        if getattr(instance, '_prefetched_objects_cache', None):
            instance._prefetched_objects_cache = {}

        data = dict(serializer.data)
        data['updated_aset_count'] = getattr(serializer.instance, '_synced_aset_count', 0)
        return Response(data)

    def get_queryset(self):
        qs = super().get_queryset()
        q = self.request.query_params.get('q')
        if q:
            qs = qs.filter(Q(nama__icontains=q) | Q(kode__icontains=q))
        return qs

    @action(detail=False, methods=['get'], url_path='suggest')
    def suggest(self, request):
        """
        Endpoint AI Suggestion / Kamus Standar untuk membantu mengisi Jenis Aset
        tanpa salah ketik (anti-typo) dan otomatis merekomendasikan Kelas Aset PMK 72.
        """
        q = request.query_params.get('q', '').strip()
        data = get_ai_asset_suggestions(q)
        return Response(data)


class AsetRuanganViewSet(viewsets.ModelViewSet):
    queryset = AsetRuangan.objects.all()
    serializer_class = AsetRuanganSerializer
    permission_classes = [permissions.IsAuthenticated, IsAsetAdminOrReadOnly]

    def get_queryset(self):
        qs = super().get_queryset()
        q = self.request.query_params.get('q')
        if q:
            qs = qs.filter(nama__icontains=q.strip())
        return qs


class OptionalPageNumberPagination(PageNumberPagination):
    page_size_query_param = 'page_size'
    page_size = 10
    max_page_size = 200

    def get_page_size(self, request):
        if 'page' not in request.query_params and self.page_size_query_param not in request.query_params:
            return None
        if self.page_size_query_param in request.query_params:
            return super().get_page_size(request)
        return self.page_size


class AsetViewSet(viewsets.ModelViewSet):
    queryset = Aset.objects.select_related('jenis', 'jenis__kategori', 'unit', 'ruangan', 'kelompok').all()
    serializer_class = AsetListSerializer
    pagination_class = OptionalPageNumberPagination
    permission_classes = [permissions.IsAuthenticated]

    def get_serializer_class(self):
        if self.action in ('create', 'update', 'partial_update'):
            return AsetInputSerializer
        if self.action == 'retrieve':
            return AsetDetailSerializer
        return AsetListSerializer

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        raw_target_date = self.request.query_params.get('target_date')
        raw_tahun = self.request.query_params.get('tahun_laporan')
        parsed_date = None
        if raw_target_date:
            try:
                parsed_date = date.fromisoformat(str(raw_target_date).strip()[:10])
            except ValueError:
                parsed_date = None
        elif raw_tahun and str(raw_tahun).strip().isdigit():
            tahun_int = int(str(raw_tahun).strip())
            if 1900 <= tahun_int <= 2100:
                parsed_date = date(tahun_int, 12, 31)
        if parsed_date:
            ctx['penyusutan_target_date'] = parsed_date
        return ctx

    def get_queryset(self):
        user = self.request.user
        qs = Aset.objects.select_related('jenis', 'jenis__kategori', 'unit', 'ruangan', 'kelompok').all()
        if self.action == 'retrieve':
            qs = qs.prefetch_related(
                'riwayat_list__dilakukan_oleh',
                'perbaikan_list__pelapor',
                'perbaikan_list__log_list__dibuat_oleh',
                'dokumen_list__diunggah_oleh',
                'pemeliharaan_list__dibuat_oleh',
                'pemeliharaan_list__diselesaikan_oleh',
                'peminjaman_list__unit_peminjam',
            )

        # Jika user BUKAN admin aset / financial viewer, batasi sesuai unit & sub-unit miliknya
        qs = _scope_unit_queryset(qs, user, field_name='unit_id')

        # Query Filters
        q = self.request.query_params.get('q')
        if q:
            qs = qs.filter(
                Q(kode_aset__icontains=q) |
                Q(deskripsi__icontains=q) |
                Q(merk__icontains=q) |
                Q(spesifikasi__icontains=q) |
                Q(nomor_seri__icontains=q) |
                Q(nomor_registrasi__icontains=q) |
                Q(lokasi_teks__icontains=q)
            )

        unit_id = self.request.query_params.get('unit_id')
        qs = _apply_unit_query_param(qs, user, unit_id, field_name='unit_id')

        ruangan_id = self.request.query_params.get('ruangan_id')
        if ruangan_id:
            qs = qs.filter(ruangan_id=ruangan_id)

        kategori_kode = self.request.query_params.get('kategori_kode')
        if kategori_kode:
            qs = qs.filter(jenis__kategori__kode=kategori_kode)

        jenis_id = self.request.query_params.get('jenis_id')
        if jenis_id:
            qs = qs.filter(jenis_id=jenis_id)

        kelayakan_list = [
            item.strip()
            for val in self.request.query_params.getlist('status_kelayakan')
            for item in val.split(',')
            if item.strip()
        ]
        if kelayakan_list:
            qs = qs.filter(status_kelayakan__in=kelayakan_list)

        perlu_kalibrasi = self.request.query_params.get('perlu_kalibrasi')
        if perlu_kalibrasi in ('true', '1'):
            qs = qs.filter(perlu_kalibrasi=True)
        elif perlu_kalibrasi in ('false', '0'):
            qs = qs.filter(perlu_kalibrasi=False)

        status_aset = self.request.query_params.get('status_aset')
        if status_aset:
            qs = qs.filter(status_aset=status_aset)

        status_data_list = _parse_csv_query_list(self.request, 'status_data')
        if status_data_list:
            qs = qs.filter(status_data__in=status_data_list)

        status_verif_list = _parse_csv_query_list(self.request, 'status_verifikasi')
        if status_verif_list:
            qs = qs.filter(status_verifikasi__in=status_verif_list)

        ids_param = self.request.query_params.get('ids')
        if ids_param is not None:
            raw_ids = [tok.strip() for tok in ids_param.split(',') if tok.strip().isdigit()]
            if raw_ids:
                qs = qs.filter(id__in=[int(x) for x in raw_ids])
            else:
                qs = qs.none()

        return qs.order_by('kode_aset')

    def check_object_permissions(self, request, obj):
        super().check_object_permissions(request, obj)
        user = request.user
        # Jika bukan pengelola / viewer finansial, pastikan aset berada di cakupan unit & sub-unit user
        accessible_ids = get_aset_accessible_unit_ids(user)
        if accessible_ids is not None and obj.unit_id not in accessible_ids:
            self.permission_denied(request, message="Anda tidak memiliki akses ke aset di luar unit Anda.")

    @action(detail=False, methods=['get'], url_path='preview-kode', permission_classes=[permissions.IsAuthenticated])
    def preview_kode(self, request):
        """Mengembalikan pratinjau kode aset otomatis berikutnya berdasarkan jenis dan tahun perolehan."""
        jenis_id = request.query_params.get('jenis')
        if not jenis_id:
            return Response(
                {'detail': 'Parameter jenis wajib diisi.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            jenis_pk = int(jenis_id)
        except (TypeError, ValueError):
            return Response(
                {'detail': 'Parameter jenis tidak valid.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        jenis = AsetJenis.objects.select_related('kategori').filter(pk=jenis_pk).first()
        if not jenis:
            return Response(
                {'detail': 'Jenis aset tidak ditemukan.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        raw_tahun = request.query_params.get('tahun') if is_aset_manager(request.user) else None
        tahun_param = None
        if raw_tahun:
            raw_str = str(raw_tahun).strip()
            if len(raw_str) >= 4 and raw_str[:4].isdigit():
                tahun_param = int(raw_str[:4])

        raw_exclude_id = request.query_params.get('exclude_id')
        exclude_pk = None
        existing_aset = None
        if raw_exclude_id:
            try:
                exclude_pk = int(raw_exclude_id)
                existing_aset = (
                    self.get_queryset()
                    .filter(pk=exclude_pk)
                    .first()
                )
            except (TypeError, ValueError):
                exclude_pk = None

        if tahun_param is None and existing_aset is not None:
            fallback_ref = (
                existing_aset.bulan_perolehan
                if not is_aset_manager(request.user) and existing_aset.bulan_perolehan is not None
                else existing_aset.created_at
            )
            tahun_param = _resolve_kode_aset_year(fallback_ref)

        target_year = _resolve_kode_aset_year(tahun_param)
        expected_prefix = f'{jenis.kategori.kode}-{jenis.kode}-{target_year}-'
        if existing_aset is not None and (existing_aset.kode_aset or '').startswith(expected_prefix):
            return Response({'kode_aset': existing_aset.kode_aset})

        return Response({'kode_aset': generate_kode_aset(jenis, tahun=target_year, exclude_id=exclude_pk)})

    @action(detail=False, methods=['get', 'post', 'patch'], permission_classes=[permissions.IsAuthenticated])
    def pengaturan(self, request):
        pengaturan = AsetPengaturan.get_solo()
        if request.method in ('POST', 'PATCH'):
            if not is_aset_manager(request.user):
                return Response(
                    {'detail': 'Hanya Admin Aset yang dapat mengubah pengaturan pendaftaran unit.'},
                    status=status.HTTP_403_FORBIDDEN,
                )
            serializer = AsetPengaturanSerializer(pengaturan, data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)
            serializer.save(updated_by=request.user)
            return Response(serializer.data)
        return Response(AsetPengaturanSerializer(pengaturan).data)

    def _mutable_unit_payload(self, data, unit_id):
        payload = clone_mutable_request_data(data)
        payload['unit'] = unit_id
        return payload

    def create(self, request, *args, **kwargs):
        user = request.user
        if is_aset_manager(user):
            serializer = self.get_serializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            serializer.save(
                status_verifikasi='terverifikasi',
                verified_by=user,
                verified_at=timezone.now(),
            )
            return Response(serializer.data, status=status.HTTP_201_CREATED)

        pengaturan = AsetPengaturan.get_solo()
        if not pengaturan.izinkan_pendaftaran_unit:
            return Response(
                {'detail': 'Pendaftaran aset mandiri oleh unit sedang ditutup oleh Admin Aset.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        if not user.unit_id:
            return Response(
                {'detail': 'Akun Anda belum terhubung dengan Unit penanggung jawab.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        accessible_ids = get_aset_accessible_unit_ids(user)
        target_unit_id = _resolve_non_admin_unit_id(request.data.get('unit'), accessible_ids, user.unit_id)
        if not target_unit_id:
            return Response(
                {'detail': 'Anda tidak memiliki akses untuk mendaftarkan aset di unit tersebut.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        payload = self._mutable_unit_payload(request.data, target_unit_id)
        serializer = self.get_serializer(data=payload)
        serializer.is_valid(raise_exception=True)
        serializer.save(
            status_verifikasi='menunggu_verifikasi',
            verified_by=None,
            verified_at=None,
            catatan_verifikasi='',
        )
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop('partial', False)
        instance = self.get_object()
        user = request.user

        if is_aset_manager(user):
            serializer = self.get_serializer(instance, data=request.data, partial=partial)
            serializer.is_valid(raise_exception=True)
            serializer.save()
            return Response(serializer.data)

        accessible_ids = get_aset_accessible_unit_ids(user)
        if accessible_ids is not None and instance.unit_id not in accessible_ids:
            return Response(
                {'detail': 'Anda tidak memiliki akses untuk mengubah aset unit lain.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        if instance.status_verifikasi not in ('menunggu_verifikasi', 'ditolak'):
            return Response(
                {'detail': 'Aset yang sudah terverifikasi hanya dapat diubah oleh Admin Aset.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        target_unit_id = _resolve_non_admin_unit_id(request.data.get('unit'), accessible_ids, instance.unit_id)
        if not target_unit_id:
            return Response(
                {'detail': 'Anda tidak memiliki akses untuk memindahkan aset ke unit di luar wewenang Anda.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        payload = self._mutable_unit_payload(request.data, target_unit_id)
        serializer = self.get_serializer(instance, data=payload, partial=partial)
        serializer.is_valid(raise_exception=True)
        aset = serializer.save(
            status_verifikasi='menunggu_verifikasi',
            verified_by=None,
            verified_at=None,
            catatan_verifikasi='',
        )
        AsetRiwayat.objects.create(
            aset=aset,
            aksi='update_data',
            catatan='Data pendaftaran aset diperbarui oleh unit dan diajukan kembali untuk verifikasi.',
            dilakukan_oleh=user,
        )
        return Response(serializer.data)

    @action(detail=True, methods=['post'])
    @transaction.atomic
    def verifikasi(self, request, pk=None):
        if not can_verify_aset(request.user):
            return Response(
                {'detail': 'Hanya Verifikator Aset atau Superuser yang berhak memverifikasi / menolak pengajuan aset.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        aset = self.get_object()
        catatan = (request.data.get('catatan_verifikasi') or '').strip()

        raw_buat_baru = request.data.get('buat_ruangan_baru', False)
        buat_baru = raw_buat_baru in (True, 'true', 'True', '1', 1)
        ruangan_id_param = request.data.get('ruangan')
        ruangan_lama_nama = aset.ruangan.nama if aset.ruangan else (aset.lokasi_teks or '')

        if buat_baru:
            nama_baru = (request.data.get('nama_ruangan_baru') or aset.lokasi_teks or '').strip()
            if not nama_baru:
                return Response(
                    {'nama_ruangan_baru': 'Nama ruangan baru wajib diisi untuk membuat master ruangan.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            lantai_gedung = (request.data.get('lantai_gedung') or '').strip()
            existing_room = AsetRuangan.objects.filter(nama__iexact=nama_baru).first()
            if existing_room:
                if not existing_room.is_active:
                    existing_room.is_active = True
                    existing_room.save(update_fields=['is_active'])
                aset.ruangan = existing_room
            else:
                aset.ruangan = AsetRuangan.objects.create(
                    nama=nama_baru,
                    lantai_gedung=lantai_gedung,
                    is_active=True,
                )
        elif ruangan_id_param not in (None, ''):
            room_obj = AsetRuangan.objects.filter(pk=ruangan_id_param).first()
            if not room_obj:
                return Response(
                    {'ruangan': 'Ruangan master yang dipilih tidak ditemukan.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            aset.ruangan = room_obj

        if not aset.ruangan_id:
            return Response(
                {'ruangan': 'Aset belum memiliki Ruangan Master. Pilih ruangan yang sesuai atau buat master ruangan baru sebelum memverifikasi.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        fin_serializer = AsetVerifikasiFinanceSerializer(data=request.data)
        fin_serializer.is_valid(raise_exception=True)
        fin_data = fin_serializer.validated_data
        bulan_perolehan_lama = aset.bulan_perolehan
        update_fields = [
            'ruangan', 'status_verifikasi', 'verified_by', 'verified_at',
            'catatan_verifikasi', 'updated_by', 'updated_at',
        ]
        if 'bulan_perolehan' in request.data:
            aset.bulan_perolehan = fin_data.get('bulan_perolehan')
            update_fields.append('bulan_perolehan')
        if 'harga_perolehan' in request.data:
            harga_val = fin_data.get('harga_perolehan')
            aset.harga_perolehan = harga_val if harga_val is not None else Decimal('0')
            update_fields.append('harga_perolehan')
        new_status_data = compute_aset_status_data(aset.harga_perolehan, aset.bulan_perolehan)
        if new_status_data != aset.status_data:
            aset.status_data = new_status_data
            update_fields.append('status_data')

        aset.status_verifikasi = 'terverifikasi'
        aset.verified_by = request.user
        aset.verified_at = timezone.now()
        aset.catatan_verifikasi = catatan
        aset.updated_by = request.user
        aset.save(update_fields=update_fields)

        kode_changed, old_kode, new_kode = sync_kode_aset_for_asset_change(
            aset,
            jenis_lama=aset.jenis,
            bulan_perolehan_lama=bulan_perolehan_lama,
        )

        ruangan_baru_nama = aset.ruangan.nama if aset.ruangan else aset.lokasi_teks
        extra_note = f'Ruangan dipetakan ke "{ruangan_baru_nama}".' if buat_baru or ruangan_id_param not in (None, '') else ''
        kode_note = (
            f'Kode aset otomatis disesuaikan dari {old_kode} menjadi {new_kode} sesuai tahun perolehan.'
            if kode_changed else ''
        )
        full_note = ' '.join(part for part in ['Aset diverifikasi dan disetujui.', extra_note, kode_note, catatan] if part).strip()

        AsetRiwayat.objects.create(
            aset=aset,
            aksi='update_data',
            status_kelayakan_lama=aset.status_kelayakan,
            status_kelayakan_baru=aset.status_kelayakan,
            ruangan_lama=ruangan_lama_nama,
            ruangan_baru=ruangan_baru_nama,
            catatan=full_note,
            dilakukan_oleh=request.user,
        )
        return Response(AsetDetailSerializer(aset, context={'request': request}).data)

    @action(detail=True, methods=['post'])
    def tolak_verifikasi(self, request, pk=None):
        if not can_verify_aset(request.user):
            return Response(
                {'detail': 'Hanya Verifikator Aset atau Superuser yang berhak memverifikasi / menolak pengajuan aset.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        aset = self.get_object()
        alasan = (request.data.get('catatan_verifikasi') or request.data.get('alasan') or '').strip()
        if not alasan:
            return Response(
                {'catatan_verifikasi': 'Alasan penolakan wajib diisi agar unit dapat memperbaiki data.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        aset.status_verifikasi = 'ditolak'
        aset.verified_by = request.user
        aset.verified_at = timezone.now()
        aset.catatan_verifikasi = alasan
        aset.updated_by = request.user
        aset.save(update_fields=['status_verifikasi', 'verified_by', 'verified_at', 'catatan_verifikasi', 'updated_by', 'updated_at'])

        AsetRiwayat.objects.create(
            aset=aset,
            aksi='update_data',
            status_kelayakan_lama=aset.status_kelayakan,
            status_kelayakan_baru=aset.status_kelayakan,
            catatan=f'Pengajuan aset ditolak untuk perbaikan: {alasan}',
            dilakukan_oleh=request.user,
        )
        return Response(AsetDetailSerializer(aset, context={'request': request}).data)

    def destroy(self, request, *args, **kwargs):
        if not request.user.is_superuser:
            return Response(
                {'detail': 'Hanya Super Admin yang dapat menghapus data aset secara permanen. Gunakan menu Penghapusan & Afkir untuk pelepasan aset resmi.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        return super().destroy(request, *args, **kwargs)

    @action(detail=True, methods=['post'], url_path='update_kelayakan')
    def update_kelayakan(self, request, pk=None):
        """
        Endpoint khusus untuk User Unit atau Admin mengupdate status kelayakan fisik aset.
        Langsung berlaku seketika dan tercatat di riwayat.
        """
        aset = self.get_object()
        if aset.status_verifikasi != 'terverifikasi':
            return Response(
                {'detail': 'Aset harus diverifikasi terlebih dahulu sebelum mengubah kondisi kelayakan.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        serializer = AsetKelayakanUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        status_baru = serializer.validated_data['status_kelayakan']
        rekomendasi = serializer.validated_data.get('rekomendasi_tindakan', '')
        catatan = serializer.validated_data.get('catatan', '')
        foto = compress_uploaded_aset_image(request.FILES.get('foto'))

        status_lama = aset.status_kelayakan
        aset.status_kelayakan = status_baru
        if 'rekomendasi_tindakan' in serializer.validated_data:
            aset.rekomendasi_tindakan = serializer.validated_data['rekomendasi_tindakan']
        if foto:
            aset.foto_terkini = foto
        aset.updated_by = request.user
        aset.save()
        if foto and aset.foto_terkini and aset.foto_terkini.name:
            aset.foto = aset.foto_terkini.name
            aset.save(update_fields=['foto'])

        catat_riwayat_kelayakan(
            aset=aset,
            status_baru=status_baru,
            user=request.user,
            status_lama=status_lama,
            catatan=catatan or f'Status kelayakan diubah dari {status_lama} ke {status_baru} oleh {request.user.get_full_name() or request.user.username}',
            foto=aset.foto_terkini.name if foto and aset.foto_terkini else None,
        )

        detail_serializer = AsetDetailSerializer(aset, context={'request': request})
        return Response({
            'message': f'Status kelayakan aset {aset.kode_aset} berhasil diperbarui menjadi {status_baru}.',
            'data': detail_serializer.data
        })

    @action(detail=True, methods=['get'], url_path='jadwal_penyusutan')
    def jadwal_penyusutan(self, request, pk=None):
        """
        Melihat tabel jadwal penyusutan bulanan & tahunan sesuai PMK 72/2023.
        Hanya untuk admin / akuntansi.
        """
        if not is_financial_viewer(request.user):
            return Response({'detail': 'Informasi finansial penyusutan hanya dapat diakses oleh Admin / Akuntansi.'}, status=status.HTTP_403_FORBIDDEN)

        aset = self.get_object()
        jadwal = generate_jadwal_penyusutan(aset)
        return Response(jadwal)

    @action(detail=False, methods=['get'], url_path='dashboard_summary')
    def dashboard_summary(self, request):
        """
        Ringkasan data untuk Dashboard Aset.
        Aset belum terverifikasi/ditolak tidak dihitung ke statistik resmi & laporan/penyusutan.
        """
        user = request.user
        is_admin = is_financial_viewer(user)

        scoped_qs = self.get_queryset()
        menunggu_verifikasi_count = scoped_qs.filter(status_verifikasi='menunggu_verifikasi').count()
        ditolak_count = scoped_qs.filter(status_verifikasi='ditolak').count()

        qs = scoped_qs.filter(status_verifikasi='terverifikasi')
        total_aset = qs.count()

        # Hitung kelayakan (.order_by() wajib agar GROUP BY tidak terpecah oleh ordering default kode_aset)
        kelayakan_rows = qs.values('status_kelayakan').order_by().annotate(total=Count('id'))
        kelayakan_counts = {'A': 0, 'B': 0, 'C': 0, 'D': 0, 'E': 0}
        for r in kelayakan_rows:
            if r['status_kelayakan'] in kelayakan_counts:
                kelayakan_counts[r['status_kelayakan']] = r['total']

        perlu_tindakan_count = kelayakan_counts['D'] + kelayakan_counts['E']
        belum_lengkap_count = qs.filter(status_data='belum_lengkap').count()
        kondisi_pedoman_counts = {
            'Baik': kelayakan_counts['A'] + kelayakan_counts['B'],
            'Rusak Ringan': kelayakan_counts['C'] + kelayakan_counts['D'],
            'Rusak Berat': kelayakan_counts['E'],
        }

        today = timezone.now().date()
        due_limit = today + timedelta(days=30)
        pm_aset_scope = _scope_unit_queryset(
            Aset.objects.filter(status_verifikasi='terverifikasi'),
            user,
            field_name='unit_id',
            allow_all=is_admin or can_handle_aset_perbaikan(user),
        )
        pm_qs = AsetPemeliharaan.objects.filter(aset__in=pm_aset_scope, status__in=['terjadwal', 'dalam_proses'])
        pemeliharaan_overdue_count = pm_qs.filter(tanggal_jadwal__lt=today).count()
        pemeliharaan_due_soon_count = pm_qs.filter(tanggal_jadwal__gte=today, tanggal_jadwal__lte=due_limit).count()
        kalibrasi_tanpa_jadwal_count = (
            pm_aset_scope.filter(perlu_kalibrasi=True, status_aset='aktif')
            .exclude(
                pemeliharaan_list__jenis_kegiatan='kalibrasi',
                pemeliharaan_list__status__in=['terjadwal', 'dalam_proses'],
            )
            .distinct()
            .count()
        )

        # Grouping Unit
        unit_counts = list(
            qs.values('unit__id', 'unit__nama')
            .order_by()
            .annotate(total=Count('id'))
            .order_by('-total')
        )

        # Grouping Kategori
        kategori_counts = list(
            qs.values('jenis__kategori__kode', 'jenis__kategori__nama')
            .order_by()
            .annotate(total=Count('id'))
            .order_by('-total')
        )

        # Mutasi & Peminjaman summary sesuai cakupan user
        mut_scope = _scope_unit_queryset(
            AsetMutasi.objects.all(), user, field_name='unit_asal_id', allow_all=is_admin
        )
        if not is_admin:
            acc_ids = get_aset_accessible_unit_ids(user)
            mut_scope = AsetMutasi.objects.filter(Q(unit_asal_id__in=acc_ids) | Q(unit_tujuan_id__in=acc_ids)) if acc_ids else AsetMutasi.objects.none()
        mutasi_pending_count = mut_scope.filter(status__in=['menunggu_verifikasi', 'disetujui']).count()

        if is_admin:
            pjm_scope = AsetPeminjaman.objects.all()
        else:
            acc_ids = get_aset_accessible_unit_ids(user)
            pjm_scope = (
                AsetPeminjaman.objects.filter(
                    Q(unit_pemilik_id__in=acc_ids) | Q(unit_peminjam_id__in=acc_ids) | Q(diajukan_oleh=user)
                )
                if acc_ids
                else AsetPeminjaman.objects.filter(diajukan_oleh=user)
            )
        peminjaman_pending_count = pjm_scope.filter(status='menunggu_persetujuan').count()
        peminjaman_aktif_count = pjm_scope.filter(status='dipinjam').count()
        peminjaman_terlambat_count = pjm_scope.filter(status='dipinjam', tanggal_rencana_kembali__lt=today).count()

        # Nilai Finansial (Hanya jika admin / akuntansi)
        total_harga = Decimal('0.00')
        total_akumulasi = Decimal('0.00')
        total_nilai_buku = Decimal('0.00')

        if is_admin:
            target_date = timezone.now().date()
            for aset in qs:
                calc = hitung_penyusutan_aset(aset, target_date=target_date)
                if calc['is_calculable']:
                    total_harga += Decimal(str(calc['harga_perolehan']))
                    total_akumulasi += Decimal(str(calc['akumulasi_penyusutan']))
                    total_nilai_buku += Decimal(str(calc['nilai_buku']))

        penghapusan_base = AsetPenghapusan.objects.all()
        if not (is_aset_manager(user) or is_financial_viewer(user)):
            hps_acc_ids = get_aset_accessible_unit_ids(user)
            penghapusan_base = (
                penghapusan_base.filter(aset__unit_id__in=hps_acc_ids)
                if hps_acc_ids else penghapusan_base.none()
            )
        penghapusan_aktif_count = penghapusan_base.filter(
            status__in=['menunggu_penilaian', 'dinilai_tim', 'disetujui_direktur']
        ).count()

        return Response({
            'is_financial_viewer': is_admin,
            'is_aset_manager': is_aset_manager(user),
            'unit_registration_open': AsetPengaturan.get_solo().izinkan_pendaftaran_unit,
            'total_aset': total_aset,
            'total_harga_perolehan': float(total_harga) if is_admin else None,
            'total_akumulasi_penyusutan': float(total_akumulasi) if is_admin else None,
            'total_nilai_buku': float(total_nilai_buku) if is_admin else None,
            'kelayakan_counts': kelayakan_counts,
            'kondisi_pedoman_counts': kondisi_pedoman_counts,
            'perlu_tindakan_count': perlu_tindakan_count,
            'belum_lengkap_count': belum_lengkap_count,
            'menunggu_verifikasi_count': menunggu_verifikasi_count,
            'ditolak_count': ditolak_count,
            'pemeliharaan_overdue_count': pemeliharaan_overdue_count,
            'pemeliharaan_due_soon_count': pemeliharaan_due_soon_count,
            'kalibrasi_tanpa_jadwal_count': kalibrasi_tanpa_jadwal_count,
            'mutasi_pending_count': mutasi_pending_count,
            'peminjaman_pending_count': peminjaman_pending_count,
            'peminjaman_aktif_count': peminjaman_aktif_count,
            'peminjaman_terlambat_count': peminjaman_terlambat_count,
            'penghapusan_aktif_count': penghapusan_aktif_count,
            'unit_counts': unit_counts,
            'kategori_counts': kategori_counts,
        })

    @action(detail=False, methods=['get'], url_path='evaluasi-tahunan')
    def evaluasi_tahunan(self, request):
        """
        Laporan Evaluasi KPI Manajemen Aset Tahunan & Matriks Risiko (Pedoman BAB VII, VIII & Dokumen #16).
        Khusus Admin Aset, Akuntansi, Manajer ke atas, atau Superuser.
        """
        if not is_financial_viewer(request.user):
            return Response(
                {'detail': 'Hanya Admin Aset, Akuntansi, dan Manajemen yang dapat mengakses Evaluasi KPI Tahunan.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        local_today = timezone.localdate()
        tahun_raw = request.query_params.get('tahun')
        try:
            tahun = int(tahun_raw) if tahun_raw else local_today.year
        except (TypeError, ValueError):
            tahun = local_today.year
        if tahun < 2000 or tahun > 2100:
            tahun = local_today.year

        target_date = date(tahun, 12, 31)
        verified_qs = Aset.objects.select_related('jenis', 'jenis__kategori', 'kelompok').filter(
            status_verifikasi='terverifikasi'
        )
        operational_qs = verified_qs.exclude(status_aset__in=['afkir', 'dijual', 'hilang'])

        total_terverifikasi = verified_qs.count()
        aktif = verified_qs.filter(status_aset='aktif').count()
        dipinjamkan = verified_qs.filter(status_aset='dipinjamkan').count()
        tidak_digunakan = verified_qs.filter(status_aset='tidak_digunakan').count()
        afkir_dijual_hilang = verified_qs.filter(status_aset__in=['afkir', 'dijual', 'hilang']).count()

        op_count = operational_qs.count()
        kondisi_baik = operational_qs.filter(status_kelayakan__in=['A', 'B']).count()
        kondisi_rusak_ringan = operational_qs.filter(status_kelayakan__in=['C', 'D']).count()
        kondisi_rusak_berat = operational_qs.filter(status_kelayakan='E').count()
        persen_kondisi_baik = round((kondisi_baik * 100.0) / op_count, 1) if op_count > 0 else 100.0

        total_harga = Decimal('0.00')
        total_akumulasi = Decimal('0.00')
        total_nilai_buku = Decimal('0.00')
        for aset in verified_qs.exclude(status_aset__in=['afkir', 'dijual']):
            calc = hitung_penyusutan_aset(aset, target_date=target_date)
            if calc['is_calculable']:
                total_harga += Decimal(str(calc['harga_perolehan']))
                total_akumulasi += Decimal(str(calc['akumulasi_penyusutan']))
                total_nilai_buku += Decimal(str(calc['nilai_buku']))

        # Pemeliharaan Preventif & Kalibrasi
        pm_year_qs = AsetPemeliharaan.objects.filter(
            jenis_kegiatan='preventif',
            tanggal_jadwal__year=tahun,
        ).exclude(status='dibatalkan')
        pm_total_tahun = pm_year_qs.count()
        pm_selesai_tahun = pm_year_qs.filter(status='selesai').count()
        pm_overdue_aktif = AsetPemeliharaan.objects.filter(
            status__in=['terjadwal', 'dalam_proses'],
            tanggal_jadwal__lt=local_today,
        ).count()
        kepatuhan_pm_persen = round((pm_selesai_tahun * 100.0) / pm_total_tahun, 1) if pm_total_tahun > 0 else 100.0

        wajib_kal_qs = operational_qs.filter(perlu_kalibrasi=True)
        wajib_kalibrasi_total = wajib_kal_qs.count()
        kalibrasi_terjadwal_atau_selesai = wajib_kal_qs.filter(
            pemeliharaan_list__jenis_kegiatan='kalibrasi',
            pemeliharaan_list__status__in=['terjadwal', 'dalam_proses', 'selesai'],
        ).distinct().count()
        kepatuhan_kalibrasi_persen = (
            round((kalibrasi_terjadwal_atau_selesai * 100.0) / wajib_kalibrasi_total, 1)
            if wajib_kalibrasi_total > 0 else 100.0
        )

        # Perbaikan / Pemeliharaan Korektif
        pb_year_qs = AsetPerbaikan.objects.filter(tanggal_laporan__year=tahun)
        total_tiket_tahun = pb_year_qs.count()
        selesai_tahun = pb_year_qs.filter(status_perbaikan='selesai').count()
        aktif_saat_ini = AsetPerbaikan.objects.exclude(status_perbaikan='selesai').count()
        lead_times = [
            max(0, (p.tanggal_selesai - p.tanggal_laporan).days)
            for p in pb_year_qs.filter(status_perbaikan='selesai', tanggal_selesai__isnull=False)
        ]
        rata_rata_hari_selesai = round(sum(lead_times) / len(lead_times), 1) if lead_times else 0.0
        total_biaya_perbaikan_tahun = float(
            pb_year_qs.filter(status_perbaikan='selesai').aggregate(total=Sum('biaya_perbaikan'))['total'] or 0
        )

        # Sirkulasi & Penghapusan
        mutasi_selesai_tahun = AsetMutasi.objects.filter(
            status='selesai', tanggal_serah_terima__year=tahun
        ).count()
        peminjaman_total_tahun = AsetPeminjaman.objects.filter(tanggal_pinjam__year=tahun).count()
        peminjaman_terlambat_aktif = AsetPeminjaman.objects.filter(
            status='dipinjam', tanggal_rencana_kembali__lt=local_today
        ).count()
        hps_done_qs = AsetPenghapusan.objects.filter(status='selesai', tanggal_pelaksanaan__year=tahun)
        penghapusan_selesai_tahun = hps_done_qs.count()
        nilai_buku_dihapus_tahun = float(
            hps_done_qs.aggregate(total=Sum('nilai_buku_snapshot'))['total'] or 0
        )

        # Matriks Risiko BAB VIII
        aset_hilang_count = verified_qs.filter(status_aset='hilang').count()
        data_belum_lengkap_or_verif = Aset.objects.filter(
            Q(status_verifikasi='menunggu_verifikasi') | Q(status_data='belum_lengkap')
        ).count()
        kalibrasi_unscheduled = max(0, wajib_kalibrasi_total - kalibrasi_terjadwal_atau_selesai)
        matriks_risiko = [
            {
                'risiko': 'Kehilangan / Tidak Ditemukan',
                'indikator': 'Aset berstatus hilang saat ini',
                'jumlah': aset_hilang_count,
                'level': 'tinggi' if aset_hilang_count > 0 else 'rendah',
                'pengendalian': 'Labelisasi kode inventaris, pengawasan akses, dan penghapusan administratif jika musnah.',
            },
            {
                'risiko': 'Kerusakan Berat Aset Operasional',
                'indikator': 'Aset operasional Grade E (Rusak Berat)',
                'jumlah': kondisi_rusak_berat,
                'level': 'tinggi' if kondisi_rusak_berat >= 3 else ('sedang' if kondisi_rusak_berat > 0 else 'rendah'),
                'pengendalian': 'Evaluasi kelayakan perbaikan vs usulan penghapusan / afkir tahunan.',
            },
            {
                'risiko': 'Aset Tidak Digunakan (Idle)',
                'indikator': 'Aset operasional berstatus tidak digunakan',
                'jumlah': tidak_digunakan,
                'level': 'sedang' if tidak_digunakan > 0 else 'rendah',
                'pengendalian': 'Evaluasi pemanfaatan dan redistribusi melalui mekanisme mutasi antarunit.',
            },
            {
                'risiko': 'Keterlambatan Pemeliharaan / Kalibrasi',
                'indikator': 'Jadwal PM/Kalibrasi lewat tempo + Alkes belum terjadwal kalibrasi',
                'jumlah': pm_overdue_aktif + kalibrasi_unscheduled,
                'level': 'tinggi' if (pm_overdue_aktif + kalibrasi_unscheduled) > 0 else 'rendah',
                'pengendalian': 'Penjadwalan ulang PM oleh teknisi IPSRS/Elektromedis & kepatuhan kalibrasi tahunan.',
            },
            {
                'risiko': 'Keterlambatan Peminjaman & Tindak Lanjut Perbaikan',
                'indikator': 'Peminjaman terlambat kembali + Tiket perbaikan masih terbuka',
                'jumlah': peminjaman_terlambat_aktif + aktif_saat_ini,
                'level': 'sedang' if (peminjaman_terlambat_aktif + aktif_saat_ini) > 0 else 'rendah',
                'pengendalian': 'Penagihan pengembalian aset pinjam & percepatan SLA perbaikan teknisi.',
            },
            {
                'risiko': 'Ketidaksesuaian / Kelengkapan Data Inventaris',
                'indikator': 'Aset menunggu verifikasi atau data perolehan belum lengkap',
                'jumlah': data_belum_lengkap_or_verif,
                'level': 'sedang' if data_belum_lengkap_or_verif > 0 else 'rendah',
                'pengendalian': 'Verifikasi rutin Bagian Umum dan pelengkapan nilai/bulan perolehan bersama Keuangan.',
            },
        ]

        rekomendasi = []
        if kalibrasi_unscheduled > 0:
            rekomendasi.append(
                f'Jadwalkan kalibrasi untuk {kalibrasi_unscheduled} alat kesehatan wajib kalibrasi yang belum memiliki jadwal aktif.'
            )
        if pm_overdue_aktif > 0:
            rekomendasi.append(
                f'Segera tindak lanjuti {pm_overdue_aktif} jadwal pemeliharaan preventif/kalibrasi yang sudah melewati jatuh tempo.'
            )
        if kondisi_rusak_berat > 0:
            rekomendasi.append(
                f'Review {kondisi_rusak_berat} aset berstatus Rusak Berat (Grade E) untuk diusulkan perbaikan atau penghapusan/afkir tahunan.'
            )
        if tidak_digunakan > 0:
            rekomendasi.append(
                f'Lakukan redistribusi/mutasi atas {tidak_digunakan} aset berstatus Tidak Digunakan (Idle) ke unit yang membutuhkan.'
            )
        if peminjaman_terlambat_aktif > 0:
            rekomendasi.append(
                f'Tagih pengembalian {peminjaman_terlambat_aktif} transaksi peminjaman aset yang melewati tanggal rencana kembali.'
            )
        if data_belum_lengkap_or_verif > 0:
            rekomendasi.append(
                f'Selesaikan verifikasi dan pelengkapan data keuangan untuk {data_belum_lengkap_or_verif} aset.'
            )
        if not rekomendasi:
            rekomendasi.append(
                f'Pengelolaan aset tahun {tahun} berjalan baik; pertahankan jadwal pemeliharaan preventif, kalibrasi, dan ketertiban data inventaris.'
            )

        return Response({
            'tahun': tahun,
            'generated_at': local_today.isoformat(),
            'portofolio': {
                'total_terverifikasi': total_terverifikasi,
                'aktif': aktif,
                'dipinjamkan': dipinjamkan,
                'tidak_digunakan': tidak_digunakan,
                'afkir_dijual_hilang': afkir_dijual_hilang,
                'kondisi_baik': kondisi_baik,
                'kondisi_rusak_ringan': kondisi_rusak_ringan,
                'kondisi_rusak_berat': kondisi_rusak_berat,
                'persen_kondisi_baik': persen_kondisi_baik,
                'total_harga_perolehan': float(total_harga),
                'total_akumulasi_penyusutan': float(total_akumulasi),
                'total_nilai_buku': float(total_nilai_buku),
            },
            'pemeliharaan': {
                'pm_total_tahun': pm_total_tahun,
                'pm_selesai_tahun': pm_selesai_tahun,
                'pm_overdue_aktif': pm_overdue_aktif,
                'kepatuhan_pm_persen': kepatuhan_pm_persen,
                'wajib_kalibrasi_total': wajib_kalibrasi_total,
                'kalibrasi_terjadwal_atau_selesai': kalibrasi_terjadwal_atau_selesai,
                'kepatuhan_kalibrasi_persen': kepatuhan_kalibrasi_persen,
            },
            'perbaikan': {
                'total_tiket_tahun': total_tiket_tahun,
                'selesai_tahun': selesai_tahun,
                'aktif_saat_ini': aktif_saat_ini,
                'rata_rata_hari_selesai': rata_rata_hari_selesai,
                'total_biaya_perbaikan_tahun': total_biaya_perbaikan_tahun,
            },
            'sirkulasi_penghapusan': {
                'mutasi_selesai_tahun': mutasi_selesai_tahun,
                'peminjaman_total_tahun': peminjaman_total_tahun,
                'peminjaman_terlambat_aktif': peminjaman_terlambat_aktif,
                'penghapusan_selesai_tahun': penghapusan_selesai_tahun,
                'nilai_buku_dihapus_tahun': nilai_buku_dihapus_tahun,
            },
            'matriks_risiko': matriks_risiko,
            'rekomendasi': rekomendasi,
        })

    @action(detail=False, methods=['get'], url_path='qr-batch', permission_classes=[permissions.IsAuthenticated])
    def qr_batch(self, request):
        """Ambil daftar aset terverifikasi ringan beserta link QR permanen untuk cetak stiker massal."""
        base_qs = self.get_queryset()
        total_matching = base_qs.count()
        verified_list = list(base_qs.filter(status_verifikasi='terverifikasi'))
        return Response({
            'count': len(verified_list),
            'skipped_unverified': max(0, total_matching - len(verified_list)),
            'results': AsetQrLabelSerializer(verified_list, many=True).data,
        })


class OptionalJWTAuthentication(JWTAuthentication):
    """Izinkan token kedaluwarsa/tidak valid jatuh ke tamu agar halaman hybrid QR tetap bisa diakses publik."""

    def authenticate(self, request):
        try:
            return super().authenticate(request)
        except (AuthenticationFailed, InvalidToken):
            return None


class AsetQrLookupView(APIView):
    """
    Endpoint hybrid untuk scan QR dinamis aset (`https://simak.rssiaga.id/qr/a/<token>`).
    - Tamu / belum login: hanya menerima identitas aman RS & lokasi unit tanpa data finansial/sensitif.
    - User SIMAK yang login: menerima detail lengkap + izin aksi cepat sesuai unit/perannya.
    """
    authentication_classes = [OptionalJWTAuthentication]
    permission_classes = [permissions.AllowAny]

    def get(self, request, token):
        clean_token = str(token or '').strip()
        aset = (
            Aset.objects
            .select_related('jenis', 'jenis__kategori', 'unit', 'ruangan', 'kelompok')
            .filter(qr_token=clean_token)
            .first()
        )
        if not aset:
            return Response({'detail': 'QR Code aset tidak ditemukan atau tidak valid.'}, status=status.HTTP_404_NOT_FOUND)

        user = request.user
        is_auth = bool(user and user.is_authenticated)

        payload = {
            'authenticated': is_auth,
            'qr_token': aset.qr_token,
            'qr_url': aset.get_qr_url(),
            'public_info': build_public_aset_qr_payload(aset),
            'detail': None,
            'permissions': {
                'can_view_detail': False,
                'can_update_kelayakan': False,
                'can_report_repair': False,
                'is_financial_viewer': False,
            },
            'viewer': None,
        }

        if is_auth:
            accessible_ids = get_aset_accessible_unit_ids(user)
            has_unit_access = (accessible_ids is None) or (aset.unit_id in accessible_ids)
            is_fin = is_financial_viewer(user)
            can_repair_handler = can_handle_aset_perbaikan(user)
            can_view_detail = bool(
                has_unit_access or is_fin or can_repair_handler or is_aset_manager(user) or can_verify_aset(user)
            )
            is_verified = aset.status_verifikasi == 'terverifikasi'
            can_update_kelayakan = bool(is_verified and has_unit_access)
            can_report_repair = bool(is_verified and (has_unit_access or is_fin or can_repair_handler))

            payload['viewer'] = {
                'username': user.username,
                'nama': user.get_full_name() or user.username,
                'unit_nama': user.unit.nama if getattr(user, 'unit', None) else '',
            }
            payload['permissions'] = {
                'can_view_detail': can_view_detail,
                'can_update_kelayakan': can_update_kelayakan,
                'can_report_repair': can_report_repair,
                'is_financial_viewer': is_fin,
            }
            if can_view_detail:
                full_aset = (
                    Aset.objects
                    .select_related('jenis', 'jenis__kategori', 'unit', 'ruangan', 'kelompok', 'verified_by', 'created_by')
                    .prefetch_related(
                        'riwayat_list__dilakukan_oleh',
                        'perbaikan_list__pelapor',
                        'perbaikan_list__log_list__dibuat_oleh',
                        'dokumen_list__diunggah_oleh',
                        'pemeliharaan_list__dibuat_oleh',
                        'pemeliharaan_list__diselesaikan_oleh',
                        'peminjaman_list__unit_peminjam',
                    )
                    .get(pk=aset.pk)
                )
                payload['detail'] = AsetDetailSerializer(full_aset, context={'request': request}).data

        return Response(payload)



class AsetPerbaikanViewSet(viewsets.ModelViewSet):
    """
    CRUD Laporan Kerusakan & Penanganan Perbaikan Aset.
    """
    queryset = AsetPerbaikan.objects.select_related('aset', 'aset__unit', 'aset__ruangan', 'pelapor').all()
    serializer_class = AsetPerbaikanSerializer
    pagination_class = OptionalPageNumberPagination
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        qs = AsetPerbaikan.objects.select_related(
            'aset', 'aset__unit', 'aset__ruangan', 'pelapor'
        ).prefetch_related('log_list', 'log_list__dibuat_oleh').all()

        allow_all_tickets = is_financial_viewer(user) or can_handle_aset_perbaikan(user)
        # Jika bukan admin/viewer/teknisi IPSRS, batasi hanya melihat laporan di cakupan unitnya
        qs = _scope_unit_queryset(qs, user, field_name='aset__unit_id', allow_all=allow_all_tickets)

        # Query Filters
        q = self.request.query_params.get('q')
        if q:
            qs = qs.filter(
                Q(nomor_tiket__icontains=q) |
                Q(aset__kode_aset__icontains=q) |
                Q(aset__deskripsi__icontains=q) |
                Q(rincian_kerusakan__icontains=q) |
                Q(tindak_lanjut__icontains=q)
            )

        status_list = []
        for raw_val in self.request.query_params.getlist('status_perbaikan'):
            for part in raw_val.split(','):
                cleaned = part.strip()
                if cleaned:
                    status_list.append(cleaned)
        if status_list:
            qs = qs.filter(status_perbaikan__in=status_list)

        tingkat = self.request.query_params.get('tingkat_kerusakan')
        if tingkat:
            qs = qs.filter(tingkat_kerusakan=tingkat)

        kondisi = self.request.query_params.get('kondisi_setelah_perbaikan')
        if kondisi:
            qs = qs.filter(kondisi_setelah_perbaikan=kondisi)

        unit_id = self.request.query_params.get('unit_id')
        qs = _apply_unit_query_param(qs, user, unit_id, field_name='aset__unit_id', allow_all=allow_all_tickets)

        aset_id = self.request.query_params.get('aset_id')
        if aset_id:
            qs = qs.filter(aset_id=aset_id)

        return qs.order_by('-created_at')

    def check_object_permissions(self, request, obj):
        super().check_object_permissions(request, obj)
        user = request.user
        if is_financial_viewer(user) or can_handle_aset_perbaikan(user):
            return
        accessible_ids = get_aset_accessible_unit_ids(user)
        if accessible_ids is not None and obj.aset.unit_id not in accessible_ids:
            self.permission_denied(request, message='Anda tidak memiliki akses ke tiket perbaikan di luar unit Anda.')

    def perform_create(self, serializer):
        user = self.request.user
        aset_obj = serializer.validated_data.get('aset')
        if not (is_financial_viewer(user) or can_handle_aset_perbaikan(user)):
            accessible_ids = get_aset_accessible_unit_ids(user)
            if aset_obj and accessible_ids is not None and aset_obj.unit_id not in accessible_ids:
                from rest_framework.exceptions import PermissionDenied
                raise PermissionDenied('Anda hanya dapat melaporkan kerusakan untuk aset di cakupan unit Anda.')
        if aset_obj and aset_obj.status_verifikasi != 'terverifikasi':
            from rest_framework.exceptions import ValidationError
            raise ValidationError({'aset': 'Aset harus diverifikasi oleh Admin Aset terlebih dahulu sebelum dilaporkan kerusakannya.'})
        perbaikan = serializer.save(pelapor=user, tanggal_laporan=timezone.now().date())

        # Ubah status operasional aset menjadi dalam_perbaikan.
        # Catatan: status_kelayakan fisik (Grade A-E) sengaja tidak diturunkan
        # karena kelayakan fisik memerlukan penetapan/pengecekan terpisah.
        aset = perbaikan.aset
        aset.status_aset = 'dalam_perbaikan'
        aset.save(update_fields=['status_aset', 'updated_at'])

        # Catat Log Riwayat Kronologis Perbaikan
        AsetPerbaikanLog.objects.create(
            perbaikan=perbaikan,
            status_sebelum='',
            status_sesudah=perbaikan.status_perbaikan,
            tindakan=f'Laporan kerusakan dibuat: {perbaikan.rincian_kerusakan}',
            teknisi='',
            estimasi_biaya=0,
            biaya_riil=0,
            foto=perbaikan.foto_kerusakan,
            dibuat_oleh=user,
        )

        # Log riwayat umum aset
        AsetRiwayat.objects.create(
            aset=aset,
            aksi='perbaikan',
            status_kelayakan_lama=aset.status_kelayakan,
            status_kelayakan_baru=aset.status_kelayakan,
            unit_lama=aset.unit.nama if aset.unit else '',
            unit_baru=aset.unit.nama if aset.unit else '',
            ruangan_lama=aset.lokasi_teks or (aset.ruangan.nama if aset.ruangan else ''),
            ruangan_baru=aset.lokasi_teks or (aset.ruangan.nama if aset.ruangan else ''),
            catatan=f'Tiket perbaikan {perbaikan.nomor_tiket} dibuat: {perbaikan.rincian_kerusakan[:100]}',
            foto=perbaikan.foto_kerusakan,
            dilakukan_oleh=user
        )

    def update(self, request, *args, **kwargs):
        if not can_handle_aset_perbaikan(request.user):
            return Response(
                {'detail': 'Hanya Admin Aset atau Teknisi IPSRS/Elektromedis yang berhak mengisi dan memperbarui tindak lanjut perbaikan.'},
                status=status.HTTP_403_FORBIDDEN
            )
        return super().update(request, *args, **kwargs)

    def partial_update(self, request, *args, **kwargs):
        if not can_handle_aset_perbaikan(request.user):
            return Response(
                {'detail': 'Hanya Admin Aset atau Teknisi IPSRS/Elektromedis yang berhak mengisi dan memperbarui tindak lanjut perbaikan.'},
                status=status.HTTP_403_FORBIDDEN
            )
        return super().partial_update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        if not is_aset_manager(request.user):
            return Response(
                {'detail': 'Hanya pengguna dengan akses utama Manajemen Aset yang berhak menghapus tiket perbaikan.'},
                status=status.HTTP_403_FORBIDDEN
            )
        instance = self.get_object()
        aset = instance.aset
        response = super().destroy(request, *args, **kwargs)
        if not AsetPerbaikan.objects.filter(aset=aset, status_perbaikan__in=['belum_mulai', 'inspeksi', 'dalam_proses']).exists():
            if aset.status_aset == 'dalam_perbaikan':
                aset.status_aset = 'aktif'
                aset.save(update_fields=['status_aset', 'updated_at'])
        return response

    def perform_update(self, serializer):
        user = self.request.user
        instance = self.get_object()
        status_sebelum = instance.status_perbaikan
        old_teknisi = instance.teknisi
        old_hasil = instance.hasil_inspeksi
        old_tindak_lanjut = instance.tindak_lanjut

        perbaikan = serializer.save()
        aset = perbaikan.aset

        # Sinkronisasi status operasional aset saat update
        # Status kelayakan fisik tetap dipertahankan (penetapan kelayakan fisik dilakukan terpisah)
        if perbaikan.status_perbaikan == 'selesai':
            if perbaikan.kondisi_setelah_perbaikan == 'berfungsi_normal':
                aset.status_aset = 'aktif'
                aset.save(update_fields=['status_aset', 'updated_at'])
            elif perbaikan.kondisi_setelah_perbaikan == 'masih_bermasalah':
                aset.status_aset = 'dalam_perbaikan'
                aset.save(update_fields=['status_aset', 'updated_at'])
        elif perbaikan.status_perbaikan in ('belum_mulai', 'inspeksi', 'dalam_proses'):
            if aset.status_aset != 'dalam_perbaikan':
                aset.status_aset = 'dalam_perbaikan'
                aset.save(update_fields=['status_aset', 'updated_at'])

        # Catat Log Riwayat Kronologis Perbaikan secara akurat per tahapan / progres terbaru
        if status_sebelum == 'belum_mulai' and perbaikan.status_perbaikan == 'inspeksi':
            parts = [f'Penugasan teknisi: {perbaikan.teknisi}']
            if perbaikan.tindak_lanjut and perbaikan.tindak_lanjut != old_tindak_lanjut:
                parts.append(f'Catatan awal: {perbaikan.tindak_lanjut}')
            tindakan_text = ' • '.join(parts)
        elif status_sebelum != 'dalam_proses' and perbaikan.status_perbaikan == 'dalam_proses':
            parts = []
            if perbaikan.hasil_inspeksi:
                parts.append(f'Hasil Inspeksi: {perbaikan.hasil_inspeksi}')
            if perbaikan.tindak_lanjut:
                parts.append(f'Tindak Lanjut: {perbaikan.tindak_lanjut}')
            tindakan_text = ' • '.join(parts) or 'Memulai proses perbaikan'
        elif perbaikan.tindak_lanjut and perbaikan.tindak_lanjut != old_tindak_lanjut:
            tindakan_text = perbaikan.tindak_lanjut
        elif perbaikan.hasil_inspeksi and perbaikan.hasil_inspeksi != old_hasil:
            tindakan_text = f'Hasil Inspeksi diperbarui: {perbaikan.hasil_inspeksi}'
        elif perbaikan.teknisi and perbaikan.teknisi != old_teknisi:
            tindakan_text = f'Teknisi diperbarui: {perbaikan.teknisi}'
        else:
            tindakan_text = (
                perbaikan.tindak_lanjut
                or perbaikan.hasil_inspeksi
                or f'Pembaruan status tiket ke {perbaikan.get_status_perbaikan_display()}'
            )

        AsetPerbaikanLog.objects.create(
            perbaikan=perbaikan,
            status_sebelum=status_sebelum,
            status_sesudah=perbaikan.status_perbaikan,
            tindakan=tindakan_text,
            teknisi=perbaikan.teknisi,
            estimasi_biaya=perbaikan.estimasi_biaya,
            biaya_riil=perbaikan.biaya_perbaikan,
            kondisi_setelah_perbaikan=perbaikan.kondisi_setelah_perbaikan or '',
            tindak_lanjut_berikutnya=perbaikan.tindak_lanjut_berikutnya or '',
            foto=perbaikan.foto_setelah_perbaikan or perbaikan.foto_kerusakan,
            dibuat_oleh=user,
        )

        # Catat riwayat umum aset
        kondisi_str = perbaikan.get_kondisi_setelah_perbaikan_display() or '-'
        catatan_text = f'Update tiket {perbaikan.nomor_tiket}: {perbaikan.get_status_perbaikan_display()} - Kondisi: {kondisi_str}.'
        if perbaikan.tindak_lanjut:
            catatan_text += f' Tindak lanjut: {perbaikan.tindak_lanjut[:100]}'
        if perbaikan.tindak_lanjut_berikutnya:
            catatan_text += f' Next: {perbaikan.tindak_lanjut_berikutnya[:100]}'

        AsetRiwayat.objects.create(
            aset=aset,
            aksi='perbaikan',
            status_kelayakan_lama=aset.status_kelayakan,
            status_kelayakan_baru=aset.status_kelayakan,
            unit_lama=aset.unit.nama if aset.unit else '',
            unit_baru=aset.unit.nama if aset.unit else '',
            ruangan_lama=aset.lokasi_teks or (aset.ruangan.nama if aset.ruangan else ''),
            ruangan_baru=aset.lokasi_teks or (aset.ruangan.nama if aset.ruangan else ''),
            catatan=catatan_text,
            foto=perbaikan.foto_setelah_perbaikan or perbaikan.foto_kerusakan,
            dilakukan_oleh=user
        )

    @action(detail=True, methods=['post'], url_path='finish')
    def finish(self, request, pk=None):
        """
        Action penyelesaian perbaikan (Finish Pop-up):
        - Kondisi setelah perbaikan (berfungsi normal / masih bermasalah)
        - Update penetapan status kelayakan fisik aset (Grade A-E)
        - Biaya perbaikan riil
        - Tindak lanjut berikutnya (jika masih bermasalah)
        - Foto bukti setelah perbaikan
        """
        if not can_handle_aset_perbaikan(request.user):
            return Response(
                {'detail': 'Hanya Admin Aset atau Teknisi IPSRS/Elektromedis yang berhak menyelesaikan tiket perbaikan.'},
                status=status.HTTP_403_FORBIDDEN
            )

        perbaikan = self.get_object()
        serializer = AsetPerbaikanFinishSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        data = serializer.validated_data
        kondisi = data.get('kondisi_setelah_perbaikan') or 'berfungsi_normal'
        kondisi_ringkas = (data.get('kondisi_ringkas') or '').strip()
        status_kelayakan_baru = data['status_kelayakan_baru']
        biaya_riil = data['biaya_riil']
        tindak_lanjut_berikutnya = data.get('tindak_lanjut_berikutnya', '')
        catatan_penutupan = data.get('catatan_penutupan', '')
        tanggal_selesai = data.get('tanggal_selesai') or timezone.now().date()
        foto_setelah = compress_uploaded_aset_image(request.FILES.get('foto_setelah_perbaikan'))

        status_sebelum = perbaikan.status_perbaikan
        perbaikan.status_perbaikan = 'selesai'
        perbaikan.kondisi_setelah_perbaikan = kondisi
        perbaikan.biaya_perbaikan = biaya_riil
        perbaikan.tindak_lanjut_berikutnya = tindak_lanjut_berikutnya
        perbaikan.tanggal_selesai = tanggal_selesai
        if foto_setelah:
            perbaikan.foto_setelah_perbaikan = foto_setelah
        if catatan_penutupan and not perbaikan.tindak_lanjut:
            perbaikan.tindak_lanjut = catatan_penutupan
        perbaikan.save()

        # Update Master Aset (Kelayakan Fisik & Status Operasional)
        aset = perbaikan.aset
        kelayakan_lama = aset.status_kelayakan
        aset.status_kelayakan = status_kelayakan_baru
        aset.status_aset = 'aktif'
        aset.save(update_fields=['status_kelayakan', 'status_aset', 'updated_at'])

        # Catat Log Riwayat Kronologis Perbaikan
        kondisi_desc = kondisi_ringkas or perbaikan.get_kondisi_setelah_perbaikan_display()
        tindakan_log = f'Perbaikan selesai. Kondisi setelah perbaikan: {kondisi_desc}.'
        if catatan_penutupan:
            tindakan_log += f' Catatan: {catatan_penutupan}'
        if tindak_lanjut_berikutnya:
            tindakan_log += f' RTL: {tindak_lanjut_berikutnya}'

        AsetPerbaikanLog.objects.create(
            perbaikan=perbaikan,
            status_sebelum=status_sebelum,
            status_sesudah='selesai',
            tindakan=tindakan_log,
            teknisi=perbaikan.teknisi,
            estimasi_biaya=perbaikan.estimasi_biaya,
            biaya_riil=biaya_riil,
            kondisi_setelah_perbaikan=kondisi,
            tindak_lanjut_berikutnya=tindak_lanjut_berikutnya,
            foto=perbaikan.foto_setelah_perbaikan,
            dibuat_oleh=request.user,
        )

        # Catat Riwayat Aset (Perubahan Kelayakan & Selesai Servis)
        AsetRiwayat.objects.create(
            aset=aset,
            aksi='perbaikan',
            status_kelayakan_lama=kelayakan_lama,
            status_kelayakan_baru=status_kelayakan_baru,
            unit_lama=aset.unit.nama if aset.unit else '',
            unit_baru=aset.unit.nama if aset.unit else '',
            ruangan_lama=aset.lokasi_teks or (aset.ruangan.nama if aset.ruangan else ''),
            ruangan_baru=aset.lokasi_teks or (aset.ruangan.nama if aset.ruangan else ''),
            catatan=f'Tiket {perbaikan.nomor_tiket} diselesaikan (Biaya: Rp {biaya_riil:,.0f}). Kelayakan fisik diperbarui menjadi Grade {status_kelayakan_baru}.',
            foto=perbaikan.foto_setelah_perbaikan,
            dilakukan_oleh=request.user
        )

        return Response(AsetPerbaikanSerializer(perbaikan, context={'request': request}).data)

    @action(detail=False, methods=['get'], url_path='teknisi_options', permission_classes=[permissions.IsAuthenticated])
    def teknisi_options(self, request):
        from django.apps import apps
        from django.contrib.auth import get_user_model

        entries = {}
        kategori_order = {'teknisi_ipsrs': 0, 'elektromedis': 1, 'it': 2}

        def clean_kategori_label(kat):
            return {
                'teknisi_ipsrs': 'Teknisi IPSRS',
                'elektromedis': 'Elektromedis',
                'it': 'Teknisi IT / Sarpras',
            }.get(kat, 'Teknisi')

        def add_option(nama, kategori='teknisi_ipsrs', kategori_label='', sumber=''):
            clean = ' '.join(str(nama or '').strip().split())
            if not clean:
                return
            key = clean.lower()
            if key not in entries:
                label_kat = kategori_label or clean_kategori_label(kategori)
                entries[key] = {
                    'value': clean,
                    'label': clean,
                    'kategori': kategori,
                    'kategori_label': label_kat,
                    'subtext': label_kat,
                    'sumber': sumber,
                }

        # 1. Master AsetTeknisi
        for t in AsetTeknisi.objects.filter(is_active=True):
            add_option(t.nama, t.kategori, t.get_kategori_display(), 'master')

        # 2. Akun User SIMAK di unit IPSRS / Elektromedis / ATEM
        UserModel = get_user_model()
        tech_users = UserModel.objects.filter(is_active=True, unit__isnull=False).filter(
            Q(unit__nama__icontains='ipsrs')
            | Q(unit__nama__icontains='elektro')
            | Q(unit__nama__icontains='atem')
        ).select_related('unit')
        for u in tech_users:
            unit_lower = (u.unit.nama or '').lower()
            kat = 'elektromedis' if ('elektro' in unit_lower or 'atem' in unit_lower) else 'teknisi_ipsrs'
            add_option(u.get_full_name() or u.username, kat, clean_kategori_label(kat), 'user')

        # 3. Data Master SDM Pegawai IPSRS / Elektromedis / Teknisi
        try:
            Pegawai = apps.get_model('sdm', 'Pegawai')
            pegawai_qs = Pegawai.objects.filter(is_active=True).filter(
                Q(unit_kerja__icontains='ipsrs')
                | Q(unit_kerja__icontains='elektro')
                | Q(unit_kerja__icontains='atem')
                | Q(jabatan__icontains='teknis')
                | Q(jabatan__icontains='elektro')
                | Q(jabatan__icontains='atem')
                | Q(jabatan__icontains='ipsrs')
            )
            for p in pegawai_qs:
                text_check = f'{p.unit_kerja} {p.jabatan}'.lower()
                kat = 'elektromedis' if ('elektro' in text_check or 'atem' in text_check) else 'teknisi_ipsrs'
                add_option(p.nama, kat, clean_kategori_label(kat), 'pegawai')
        except LookupError:
            pass

        result = sorted(entries.values(), key=lambda x: (kategori_order.get(x['kategori'], 9), x['label'].lower()))
        return Response(result)


class AsetTeknisiViewSet(viewsets.ModelViewSet):
    """
    Master daftar Teknisi IPSRS & Elektromedis untuk dropdown perbaikan aset.
    """
    queryset = AsetTeknisi.objects.all()
    serializer_class = AsetTeknisiSerializer
    permission_classes = [permissions.IsAuthenticated, IsAsetAdminOrReadOnly]

    def get_queryset(self):
        qs = super().get_queryset()
        aktif = self.request.query_params.get('is_active')
        if aktif in ('true', '1', 'True'):
            qs = qs.filter(is_active=True)
        return qs


class AsetDokumenViewSet(viewsets.ModelViewSet):
    """
    CRUD Arsip Dokumen Legalitas, Garansi, Sertifikat Kalibrasi, Manual, BAST, & Faktur Aset.
    """
    queryset = AsetDokumen.objects.select_related('aset', 'aset__unit', 'diunggah_oleh').all()
    serializer_class = AsetDokumenSerializer
    pagination_class = OptionalPageNumberPagination
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        qs = AsetDokumen.objects.select_related('aset', 'aset__unit', 'diunggah_oleh').all()
        allow_all = is_financial_viewer(user) or can_handle_aset_perbaikan(user)
        qs = _scope_unit_queryset(qs, user, field_name='aset__unit_id', allow_all=allow_all)
        if not is_financial_viewer(user):
            qs = qs.exclude(kategori='faktur')

        aset_id = self.request.query_params.get('aset_id')
        if aset_id:
            qs = qs.filter(aset_id=aset_id)
        kategori = self.request.query_params.get('kategori')
        if kategori:
            qs = qs.filter(kategori=kategori)
        q = self.request.query_params.get('q')
        if q:
            qs = qs.filter(
                Q(judul__icontains=q)
                | Q(nomor_dokumen__icontains=q)
                | Q(aset__kode_aset__icontains=q)
                | Q(aset__deskripsi__icontains=q)
            )
        return qs.order_by('-created_at')

    def check_object_permissions(self, request, obj):
        super().check_object_permissions(request, obj)
        user = request.user
        allow_all = is_financial_viewer(user) or can_handle_aset_perbaikan(user)
        if not allow_all:
            accessible_ids = get_aset_accessible_unit_ids(user)
            if accessible_ids is not None and obj.aset.unit_id not in accessible_ids:
                self.permission_denied(request, message='Anda tidak memiliki akses dokumen aset di luar unit Anda.')
        if obj.kategori == 'faktur' and not is_financial_viewer(user):
            self.permission_denied(request, message='Dokumen faktur pembelian hanya dapat diakses oleh Admin / Keuangan.')

    def perform_create(self, serializer):
        user = self.request.user
        aset_obj = serializer.validated_data.get('aset')
        kategori = serializer.validated_data.get('kategori')

        if is_aset_manager(user):
            pass
        elif can_handle_aset_perbaikan(user):
            if kategori not in ('kalibrasi', 'manual', 'lainnya'):
                raise PermissionDenied('Teknisi hanya dapat mengunggah dokumen kalibrasi, manual, atau lampiran teknis.')
        else:
            accessible_ids = get_aset_accessible_unit_ids(user)
            if not aset_obj or (accessible_ids is not None and aset_obj.unit_id not in accessible_ids):
                raise PermissionDenied('Anda hanya dapat mengunggah dokumen untuk aset di unit Anda.')
            if aset_obj.status_verifikasi not in ('menunggu_verifikasi', 'ditolak'):
                raise PermissionDenied('Dokumen aset terverifikasi hanya dapat ditambahkan oleh Admin Aset atau Teknisi.')
            if kategori == 'faktur':
                raise PermissionDenied('Dokumen faktur hanya dapat diunggah oleh Admin Aset / Keuangan.')

        serializer.save(diunggah_oleh=user)

    def update(self, request, *args, **kwargs):
        if not is_aset_manager(request.user):
            return Response(
                {'detail': 'Hanya Admin Aset yang dapat mengubah metadata dokumen.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        return super().update(request, *args, **kwargs)

    def partial_update(self, request, *args, **kwargs):
        if not is_aset_manager(request.user):
            return Response(
                {'detail': 'Hanya Admin Aset yang dapat mengubah metadata dokumen.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        return super().partial_update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        obj = self.get_object()
        user = request.user
        if is_aset_manager(user):
            return super().destroy(request, *args, **kwargs)
        if can_handle_aset_perbaikan(user) and obj.diunggah_oleh_id == user.id:
            return super().destroy(request, *args, **kwargs)
        accessible_ids = get_aset_accessible_unit_ids(user)
        if (
            accessible_ids is not None
            and obj.aset.unit_id in accessible_ids
            and obj.aset.status_verifikasi in ('menunggu_verifikasi', 'ditolak')
            and obj.diunggah_oleh_id == user.id
        ):
            return super().destroy(request, *args, **kwargs)
        return Response(
            {'detail': 'Anda tidak memiliki izin menghapus dokumen aset ini.'},
            status=status.HTTP_403_FORBIDDEN,
        )


class AsetPemeliharaanViewSet(viewsets.ModelViewSet):
    """
    CRUD Jadwal Pemeliharaan Preventif & Kalibrasi Berkala Aset.
    """
    queryset = AsetPemeliharaan.objects.select_related(
        'aset', 'aset__unit', 'aset__ruangan', 'dibuat_oleh', 'diselesaikan_oleh'
    ).all()
    serializer_class = AsetPemeliharaanSerializer
    pagination_class = OptionalPageNumberPagination
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        qs = AsetPemeliharaan.objects.select_related(
            'aset', 'aset__unit', 'aset__ruangan', 'dibuat_oleh', 'diselesaikan_oleh'
        ).all()
        allow_all = is_financial_viewer(user) or can_handle_aset_perbaikan(user)
        qs = _scope_unit_queryset(qs, user, field_name='aset__unit_id', allow_all=allow_all)

        q = self.request.query_params.get('q')
        if q:
            qs = qs.filter(
                Q(nomor_jadwal__icontains=q)
                | Q(judul__icontains=q)
                | Q(nomor_sertifikat__icontains=q)
                | Q(aset__kode_aset__icontains=q)
                | Q(aset__deskripsi__icontains=q)
            )

        jenis = self.request.query_params.get('jenis_kegiatan')
        if jenis:
            qs = qs.filter(jenis_kegiatan=jenis)

        status_list = []
        for raw_val in self.request.query_params.getlist('status'):
            for part in raw_val.split(','):
                cleaned = part.strip()
                if cleaned:
                    status_list.append(cleaned)
        if status_list:
            qs = qs.filter(status__in=status_list)

        unit_id = self.request.query_params.get('unit_id')
        qs = _apply_unit_query_param(qs, user, unit_id, field_name='aset__unit_id', allow_all=allow_all)

        aset_id = self.request.query_params.get('aset_id')
        if aset_id:
            qs = qs.filter(aset_id=aset_id)

        jatuh_tempo = self.request.query_params.get('jatuh_tempo')
        today = timezone.now().date()
        if jatuh_tempo == 'terlambat':
            qs = qs.filter(status__in=['terjadwal', 'dalam_proses'], tanggal_jadwal__lt=today)
        elif jatuh_tempo == 'segera':
            qs = qs.filter(
                status__in=['terjadwal', 'dalam_proses'],
                tanggal_jadwal__gte=today,
                tanggal_jadwal__lte=today + timedelta(days=30),
            )

        return qs.order_by('tanggal_jadwal', '-created_at')

    def check_object_permissions(self, request, obj):
        super().check_object_permissions(request, obj)
        user = request.user
        if is_financial_viewer(user) or can_handle_aset_perbaikan(user):
            return
        accessible_ids = get_aset_accessible_unit_ids(user)
        if accessible_ids is not None and obj.aset.unit_id not in accessible_ids:
            self.permission_denied(request, message='Anda tidak memiliki akses jadwal pemeliharaan unit lain.')

    def create(self, request, *args, **kwargs):
        if not can_handle_aset_perbaikan(request.user):
            return Response(
                {'detail': 'Hanya Admin Aset atau Teknisi IPSRS/Elektromedis yang dapat menjadwalkan pemeliharaan / kalibrasi.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        return super().create(request, *args, **kwargs)

    def perform_create(self, serializer):
        serializer.save(dibuat_oleh=self.request.user)

    def update(self, request, *args, **kwargs):
        if not can_handle_aset_perbaikan(request.user):
            return Response(
                {'detail': 'Hanya Admin Aset atau Teknisi IPSRS/Elektromedis yang dapat mengubah jadwal pemeliharaan.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        return super().update(request, *args, **kwargs)

    def partial_update(self, request, *args, **kwargs):
        if not can_handle_aset_perbaikan(request.user):
            return Response(
                {'detail': 'Hanya Admin Aset atau Teknisi IPSRS/Elektromedis yang dapat mengubah jadwal pemeliharaan.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        return super().partial_update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        if not is_aset_manager(request.user):
            return Response(
                {'detail': 'Hanya Admin Aset yang berhak menghapus jadwal pemeliharaan.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        return super().destroy(request, *args, **kwargs)

    @action(detail=True, methods=['post'], url_path='selesaikan')
    @transaction.atomic
    def selesaikan(self, request, pk=None):
        if not can_handle_aset_perbaikan(request.user):
            return Response(
                {'detail': 'Hanya Admin Aset atau Teknisi IPSRS/Elektromedis yang berhak menyelesaikan pemeliharaan / kalibrasi.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        pemeliharaan = self.get_object()
        serializer = AsetPemeliharaanSelesaiSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        vdata = serializer.validated_data

        tgl_laksana = vdata.get('tanggal_pelaksanaan') or timezone.now().date()
        hasil = vdata['hasil']
        pelaksana = (vdata.get('pelaksana') or pemeliharaan.pelaksana or '').strip()
        nomor_sertifikat = (vdata.get('nomor_sertifikat') or pemeliharaan.nomor_sertifikat or '').strip()
        biaya = vdata.get('biaya') if vdata.get('biaya') is not None else pemeliharaan.biaya
        catatan = (vdata.get('catatan') or '').strip()
        lampiran_file = compress_uploaded_aset_image(request.FILES.get('lampiran'))
        buat_berikutnya = vdata.get('buat_jadwal_berikutnya', True)
        simpan_ke_dokumen = vdata.get('simpan_ke_dokumen', True)

        next_date = None
        if pemeliharaan.interval_bulan and pemeliharaan.interval_bulan > 0:
            next_date = add_months(tgl_laksana, pemeliharaan.interval_bulan)

        pemeliharaan.tanggal_pelaksanaan = tgl_laksana
        pemeliharaan.tanggal_berikutnya = next_date
        pemeliharaan.status = 'selesai'
        pemeliharaan.hasil = hasil
        pemeliharaan.pelaksana = pelaksana
        pemeliharaan.nomor_sertifikat = nomor_sertifikat
        pemeliharaan.biaya = biaya or Decimal('0')
        if catatan:
            pemeliharaan.catatan = catatan
        if lampiran_file:
            pemeliharaan.lampiran = lampiran_file
        pemeliharaan.diselesaikan_oleh = request.user
        pemeliharaan.save()

        next_schedule_obj = None
        if next_date and buat_berikutnya:
            already_exists = AsetPemeliharaan.objects.filter(
                aset=pemeliharaan.aset,
                jenis_kegiatan=pemeliharaan.jenis_kegiatan,
                status__in=['terjadwal', 'dalam_proses'],
                tanggal_jadwal=next_date,
            ).exists()
            if not already_exists:
                next_schedule_obj = AsetPemeliharaan.objects.create(
                    aset=pemeliharaan.aset,
                    jenis_kegiatan=pemeliharaan.jenis_kegiatan,
                    judul=pemeliharaan.judul,
                    interval_bulan=pemeliharaan.interval_bulan,
                    tanggal_jadwal=next_date,
                    pelaksana=pelaksana,
                    status='terjadwal',
                    dibuat_oleh=request.user,
                )

        # Auto-arsipkan lampiran kalibrasi ke AsetDokumen dengan copy file mandiri
        if (
            simpan_ke_dokumen
            and pemeliharaan.jenis_kegiatan == 'kalibrasi'
            and pemeliharaan.lampiran
            and pemeliharaan.lampiran.name
        ):
            with pemeliharaan.lampiran.open('rb') as fp:
                file_bytes = fp.read()
            dok = AsetDokumen(
                aset=pemeliharaan.aset,
                kategori='kalibrasi',
                judul=f'{pemeliharaan.judul} ({pemeliharaan.nomor_jadwal})',
                nomor_dokumen=nomor_sertifikat,
                tanggal_dokumen=tgl_laksana,
                tanggal_berlaku_sampai=next_date,
                catatan=catatan or f'Diarsipkan otomatis dari pelaksanaan kalibrasi {pemeliharaan.nomor_jadwal}.',
                diunggah_oleh=request.user,
            )
            dok.file.save(os.path.basename(pemeliharaan.lampiran.name), ContentFile(file_bytes), save=True)

        # Pengamanan keselamatan pasien (BAB VIII): hentikan operasional jika tidak laik pakai
        aset = pemeliharaan.aset
        safety_note = ''
        if hasil == 'tidak_laik' and aset.status_aset != 'tidak_digunakan':
            aset.status_aset = 'tidak_digunakan'
            aset.save(update_fields=['status_aset', 'updated_at'])
            safety_note = ' Status aset dihentikan sementara (Tidak Digunakan) karena dinyatakan Tidak Laik Pakai.'

        AsetRiwayat.objects.create(
            aset=aset,
            aksi='perbaikan',
            status_kelayakan_lama=aset.status_kelayakan,
            status_kelayakan_baru=aset.status_kelayakan,
            unit_lama=aset.unit.nama if aset.unit else '',
            unit_baru=aset.unit.nama if aset.unit else '',
            ruangan_lama=aset.lokasi_teks or (aset.ruangan.nama if aset.ruangan else ''),
            ruangan_baru=aset.lokasi_teks or (aset.ruangan.nama if aset.ruangan else ''),
            catatan=(
                f'{pemeliharaan.get_jenis_kegiatan_display()} {pemeliharaan.nomor_jadwal} selesai: '
                f'{pemeliharaan.get_hasil_display()}.{safety_note}'
            ),
            dilakukan_oleh=request.user,
        )

        resp_data = dict(AsetPemeliharaanSerializer(pemeliharaan, context={'request': request}).data)
        resp_data['jadwal_berikutnya'] = (
            AsetPemeliharaanSerializer(next_schedule_obj, context={'request': request}).data
            if next_schedule_obj else None
        )
        return Response(resp_data)

    @action(detail=False, methods=['get'], url_path='ringkasan', permission_classes=[permissions.IsAuthenticated])
    def ringkasan(self, request):
        user = request.user
        base_pm = self.get_queryset()
        today = timezone.now().date()
        due_limit = today + timedelta(days=30)

        active_pm = base_pm.filter(status__in=['terjadwal', 'dalam_proses'])
        overdue_count = active_pm.filter(tanggal_jadwal__lt=today).count()
        due_soon_count = active_pm.filter(tanggal_jadwal__gte=today, tanggal_jadwal__lte=due_limit).count()
        terjadwal_count = active_pm.count()
        selesai_count = base_pm.filter(status='selesai').count()

        allow_all = is_financial_viewer(user) or can_handle_aset_perbaikan(user)
        scoped_aset_qs = _scope_unit_queryset(
            Aset.objects.select_related('unit').filter(status_verifikasi='terverifikasi', status_aset='aktif'),
            user,
            field_name='unit_id',
            allow_all=allow_all,
        )
        unscheduled_qs = (
            scoped_aset_qs.filter(perlu_kalibrasi=True)
            .exclude(
                pemeliharaan_list__jenis_kegiatan='kalibrasi',
                pemeliharaan_list__status__in=['terjadwal', 'dalam_proses'],
            )
            .distinct()
            .order_by('kode_aset')
        )
        kalibrasi_tanpa_jadwal_count = unscheduled_qs.count()
        unscheduled_list = [
            {
                'id': a.id,
                'kode_aset': a.kode_aset,
                'deskripsi': a.deskripsi,
                'unit_nama': a.unit.nama if a.unit else '',
            }
            for a in unscheduled_qs[:20]
        ]

        return Response({
            'overdue_count': overdue_count,
            'due_soon_count': due_soon_count,
            'terjadwal_count': terjadwal_count,
            'selesai_count': selesai_count,
            'kalibrasi_tanpa_jadwal_count': kalibrasi_tanpa_jadwal_count,
            'aset_wajib_kalibrasi_unscheduled': unscheduled_list,
        })


def _complete_mutasi_transfer(mutasi, user, tanggal_serah_terima=None, foto_serah_terima=None):
    """Memindahkan unit/ruangan/lokasi master aset saat mutasi selesai & mencatat riwayat."""
    aset = mutasi.aset
    unit_lama_nama = aset.unit.nama if aset.unit else ''
    ruangan_lama_nama = aset.ruangan.nama if aset.ruangan else (aset.lokasi_teks or '')

    aset.unit = mutasi.unit_tujuan
    aset.ruangan = mutasi.ruangan_tujuan
    aset.lokasi_teks = (
        (mutasi.lokasi_tujuan or '').strip()
        or (mutasi.ruangan_tujuan.nama if mutasi.ruangan_tujuan else '')
        or mutasi.lokasi_asal
    )
    aset.updated_by = user
    aset.save(update_fields=['unit', 'ruangan', 'lokasi_teks', 'updated_by', 'updated_at'])

    mutasi.status = 'selesai'
    mutasi.tanggal_serah_terima = tanggal_serah_terima or timezone.now().date()
    mutasi.diserahkan_oleh = user
    if foto_serah_terima:
        mutasi.foto_serah_terima = foto_serah_terima
    mutasi.save()

    ruangan_baru_nama = aset.ruangan.nama if aset.ruangan else (aset.lokasi_teks or '')
    AsetRiwayat.objects.create(
        aset=aset,
        aksi='mutasi_ruangan',
        status_kelayakan_lama=aset.status_kelayakan,
        status_kelayakan_baru=aset.status_kelayakan,
        unit_lama=unit_lama_nama,
        unit_baru=aset.unit.nama if aset.unit else '',
        ruangan_lama=ruangan_lama_nama,
        ruangan_baru=ruangan_baru_nama,
        catatan=f'Mutasi {mutasi.nomor_mutasi} selesai ({unit_lama_nama} -> {aset.unit.nama}). Alasan: {mutasi.alasan_mutasi[:120]}',
        foto=mutasi.foto_serah_terima,
        dilakukan_oleh=user,
    )


class AsetMutasiViewSet(viewsets.ModelViewSet):
    """
    Pengajuan, Persetujuan, dan Serah Terima Mutasi / Pemindahan Aset antar Unit & Ruangan.
    """
    queryset = AsetMutasi.objects.select_related(
        'aset', 'unit_asal', 'ruangan_asal', 'unit_tujuan', 'ruangan_tujuan',
        'diajukan_oleh', 'disetujui_oleh', 'diserahkan_oleh',
    ).all()
    serializer_class = AsetMutasiSerializer
    pagination_class = OptionalPageNumberPagination
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        qs = AsetMutasi.objects.select_related(
            'aset', 'unit_asal', 'ruangan_asal', 'unit_tujuan', 'ruangan_tujuan',
            'diajukan_oleh', 'disetujui_oleh', 'diserahkan_oleh',
        ).all()
        if not is_financial_viewer(user):
            acc_ids = get_aset_accessible_unit_ids(user)
            if not acc_ids:
                return qs.none()
            qs = qs.filter(Q(unit_asal_id__in=acc_ids) | Q(unit_tujuan_id__in=acc_ids))

        q = self.request.query_params.get('q')
        if q:
            qs = qs.filter(
                Q(nomor_mutasi__icontains=q)
                | Q(aset__kode_aset__icontains=q)
                | Q(aset__deskripsi__icontains=q)
                | Q(alasan_mutasi__icontains=q)
            )
        st_list = _parse_csv_query_list(self.request, 'status')
        if st_list:
            qs = qs.filter(status__in=st_list)
        unit_id = self.request.query_params.get('unit_id')
        if unit_id:
            try:
                uid = int(unit_id)
                qs = qs.filter(Q(unit_asal_id=uid) | Q(unit_tujuan_id=uid))
            except (TypeError, ValueError):
                return qs.none()
        aset_id = self.request.query_params.get('aset_id')
        if aset_id:
            qs = qs.filter(aset_id=aset_id)
        return qs.order_by('-created_at')

    def perform_create(self, serializer):
        user = self.request.user
        aset_obj = serializer.validated_data['aset']
        if not is_aset_manager(user):
            acc_ids = get_aset_accessible_unit_ids(user)
            if acc_ids is not None and aset_obj.unit_id not in acc_ids:
                raise PermissionDenied('Anda hanya dapat mengajukan mutasi untuk aset milik unit Anda.')
        serializer.save(
            unit_asal=aset_obj.unit,
            ruangan_asal=aset_obj.ruangan,
            lokasi_asal=aset_obj.lokasi_teks or (aset_obj.ruangan.nama if aset_obj.ruangan else ''),
            kondisi_saat_mutasi=aset_obj.status_kelayakan,
            diajukan_oleh=user,
        )

    def update(self, request, *args, **kwargs):
        if not is_aset_manager(request.user):
            return Response({'detail': 'Gunakan aksi persetujuan atau ajukan mutasi baru.'}, status=status.HTTP_403_FORBIDDEN)
        instance = self.get_object()
        if instance.status != 'menunggu_verifikasi':
            return Response({'detail': 'Mutasi yang sudah diproses tidak dapat diedit.'}, status=status.HTTP_400_BAD_REQUEST)
        return super().update(request, *args, **kwargs)

    def partial_update(self, request, *args, **kwargs):
        return self.update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        if not is_aset_manager(request.user):
            return Response({'detail': 'Hanya Admin Aset yang dapat menghapus data mutasi.'}, status=status.HTTP_403_FORBIDDEN)
        return super().destroy(request, *args, **kwargs)

    @action(detail=True, methods=['post'], url_path='setujui')
    @transaction.atomic
    def setujui(self, request, pk=None):
        if not is_aset_manager(request.user):
            return Response({'detail': 'Hanya Admin Aset yang berhak menyetujui mutasi aset.'}, status=status.HTTP_403_FORBIDDEN)
        mutasi = self.get_object()
        if mutasi.status != 'menunggu_verifikasi':
            return Response({'detail': 'Hanya mutasi berstatus Menunggu Verifikasi yang dapat disetujui.'}, status=status.HTTP_400_BAD_REQUEST)

        catatan = (request.data.get('catatan_persetujuan') or '').strip()
        raw_langsung = request.data.get('langsung_selesai', True)
        langsung_selesai = raw_langsung in (True, 'true', 'True', '1', 1)
        raw_tgl = request.data.get('tanggal_serah_terima')
        tgl_st = None
        if raw_tgl:
            try:
                tgl_st = date.fromisoformat(str(raw_tgl).strip()[:10])
            except ValueError:
                return Response({'tanggal_serah_terima': 'Format tanggal serah terima tidak valid.'}, status=status.HTTP_400_BAD_REQUEST)

        mutasi.disetujui_oleh = request.user
        mutasi.disetujui_at = timezone.now()
        mutasi.catatan_persetujuan = catatan
        foto_st = compress_uploaded_aset_image(request.FILES.get('foto_serah_terima'))

        if langsung_selesai:
            _complete_mutasi_transfer(mutasi, request.user, tanggal_serah_terima=tgl_st, foto_serah_terima=foto_st)
        else:
            mutasi.status = 'disetujui'
            if foto_st:
                mutasi.foto_serah_terima = foto_st
            mutasi.save()

        return Response(AsetMutasiSerializer(mutasi, context={'request': request}).data)

    @action(detail=True, methods=['post'], url_path='serah_terima')
    @transaction.atomic
    def serah_terima(self, request, pk=None):
        mutasi = self.get_object()
        user = request.user
        if not is_aset_manager(user):
            acc_ids = get_aset_accessible_unit_ids(user) or []
            if mutasi.unit_asal_id not in acc_ids and mutasi.unit_tujuan_id not in acc_ids:
                return Response({'detail': 'Anda tidak memiliki wewenang menyelesaikan serah terima mutasi ini.'}, status=status.HTTP_403_FORBIDDEN)
        if mutasi.status != 'disetujui':
            return Response({'detail': 'Serah terima hanya dapat dilakukan setelah mutasi disetujui.'}, status=status.HTTP_400_BAD_REQUEST)

        raw_tgl = request.data.get('tanggal_serah_terima')
        tgl_st = None
        if raw_tgl:
            try:
                tgl_st = date.fromisoformat(str(raw_tgl).strip()[:10])
            except ValueError:
                return Response({'tanggal_serah_terima': 'Format tanggal serah terima tidak valid.'}, status=status.HTTP_400_BAD_REQUEST)

        foto_st = compress_uploaded_aset_image(request.FILES.get('foto_serah_terima'))
        _complete_mutasi_transfer(mutasi, user, tanggal_serah_terima=tgl_st, foto_serah_terima=foto_st)
        return Response(AsetMutasiSerializer(mutasi, context={'request': request}).data)

    @action(detail=True, methods=['post'], url_path='tolak')
    def tolak(self, request, pk=None):
        if not is_aset_manager(request.user):
            return Response({'detail': 'Hanya Admin Aset yang berhak menolak pengajuan mutasi.'}, status=status.HTTP_403_FORBIDDEN)
        mutasi = self.get_object()
        if mutasi.status != 'menunggu_verifikasi':
            return Response({'detail': 'Hanya mutasi berstatus Menunggu Verifikasi yang dapat ditolak.'}, status=status.HTTP_400_BAD_REQUEST)
        alasan = (request.data.get('catatan_persetujuan') or request.data.get('alasan') or '').strip()
        if not alasan:
            return Response({'catatan_persetujuan': 'Alasan penolakan wajib diisi.'}, status=status.HTTP_400_BAD_REQUEST)
        mutasi.status = 'ditolak'
        mutasi.disetujui_oleh = request.user
        mutasi.disetujui_at = timezone.now()
        mutasi.catatan_persetujuan = alasan
        mutasi.save(update_fields=['status', 'disetujui_oleh', 'disetujui_at', 'catatan_persetujuan', 'updated_at'])
        return Response(AsetMutasiSerializer(mutasi, context={'request': request}).data)

    @action(detail=True, methods=['post'], url_path='batalkan')
    def batalkan(self, request, pk=None):
        mutasi = self.get_object()
        user = request.user
        if not is_aset_manager(user) and mutasi.diajukan_oleh_id != user.id:
            return Response({'detail': 'Hanya pengaju atau Admin Aset yang dapat membatalkan mutasi.'}, status=status.HTTP_403_FORBIDDEN)
        if mutasi.status not in ('menunggu_verifikasi', 'disetujui'):
            return Response({'detail': 'Mutasi yang sudah selesai atau ditolak tidak dapat dibatalkan.'}, status=status.HTTP_400_BAD_REQUEST)
        mutasi.status = 'dibatalkan'
        mutasi.save(update_fields=['status', 'updated_at'])
        return Response(AsetMutasiSerializer(mutasi, context={'request': request}).data)

    @action(detail=False, methods=['get'], url_path='ringkasan', permission_classes=[permissions.IsAuthenticated])
    def ringkasan(self, request):
        qs = self.get_queryset()
        return Response({
            'menunggu_count': qs.filter(status='menunggu_verifikasi').count(),
            'disetujui_count': qs.filter(status='disetujui').count(),
            'selesai_count': qs.filter(status='selesai').count(),
            'ditolak_count': qs.filter(status='ditolak').count(),
        })


class AsetPeminjamanViewSet(viewsets.ModelViewSet):
    """
    Pengajuan, Persetujuan, Pemantauan, dan Pengembalian Peminjaman Aset (Internal / Eksternal).
    """
    queryset = AsetPeminjaman.objects.select_related(
        'aset', 'unit_pemilik', 'unit_peminjam',
        'diajukan_oleh', 'disetujui_oleh', 'dikembalikan_oleh',
    ).all()
    serializer_class = AsetPeminjamanSerializer
    pagination_class = OptionalPageNumberPagination
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        qs = AsetPeminjaman.objects.select_related(
            'aset', 'unit_pemilik', 'unit_peminjam',
            'diajukan_oleh', 'disetujui_oleh', 'dikembalikan_oleh',
        ).all()
        if not is_financial_viewer(user):
            acc_ids = get_aset_accessible_unit_ids(user)
            if acc_ids:
                qs = qs.filter(
                    Q(unit_pemilik_id__in=acc_ids) | Q(unit_peminjam_id__in=acc_ids) | Q(diajukan_oleh=user)
                )
            else:
                qs = qs.filter(diajukan_oleh=user)

        q = self.request.query_params.get('q')
        if q:
            qs = qs.filter(
                Q(nomor_peminjaman__icontains=q)
                | Q(nama_peminjam__icontains=q)
                | Q(aset__kode_aset__icontains=q)
                | Q(aset__deskripsi__icontains=q)
                | Q(keperluan__icontains=q)
            )
        st_list = _parse_csv_query_list(self.request, 'status')
        if st_list:
            qs = qs.filter(status__in=st_list)
        tipe = self.request.query_params.get('peminjam_tipe')
        if tipe:
            qs = qs.filter(peminjam_tipe=tipe)
        tempo = self.request.query_params.get('tempo')
        today = timezone.now().date()
        if tempo == 'terlambat':
            qs = qs.filter(status='dipinjam', tanggal_rencana_kembali__lt=today)
        elif tempo == 'segera':
            qs = qs.filter(status='dipinjam', tanggal_rencana_kembali__gte=today, tanggal_rencana_kembali__lte=today + timedelta(days=3))
        unit_id = self.request.query_params.get('unit_id')
        if unit_id:
            try:
                uid = int(unit_id)
                qs = qs.filter(Q(unit_pemilik_id=uid) | Q(unit_peminjam_id=uid))
            except (TypeError, ValueError):
                return qs.none()
        aset_id = self.request.query_params.get('aset_id')
        if aset_id:
            qs = qs.filter(aset_id=aset_id)
        return qs.order_by('-created_at')

    def perform_create(self, serializer):
        user = self.request.user
        aset_obj = serializer.validated_data['aset']
        unit_peminjam = serializer.validated_data.get('unit_peminjam')
        if not is_aset_manager(user):
            acc_ids = get_aset_accessible_unit_ids(user)
            if acc_ids is not None:
                pemilik_ok = aset_obj.unit_id in acc_ids
                peminjam_ok = bool(unit_peminjam and unit_peminjam.id in acc_ids)
                if not pemilik_ok and not peminjam_ok:
                    raise PermissionDenied('Anda hanya dapat mengajukan peminjaman terkait unit Anda.')
        serializer.save(
            unit_pemilik=aset_obj.unit,
            kondisi_pinjam=aset_obj.status_kelayakan,
            diajukan_oleh=user,
        )

    def update(self, request, *args, **kwargs):
        if not is_aset_manager(request.user):
            return Response({'detail': 'Hanya Admin Aset yang dapat mengubah data peminjaman.'}, status=status.HTTP_403_FORBIDDEN)
        instance = self.get_object()
        if instance.status != 'menunggu_persetujuan':
            return Response({'detail': 'Peminjaman yang sudah berjalan/selesai tidak dapat diedit.'}, status=status.HTTP_400_BAD_REQUEST)
        return super().update(request, *args, **kwargs)

    def partial_update(self, request, *args, **kwargs):
        return self.update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        if not is_aset_manager(request.user):
            return Response({'detail': 'Hanya Admin Aset yang dapat menghapus data peminjaman.'}, status=status.HTTP_403_FORBIDDEN)
        return super().destroy(request, *args, **kwargs)

    @action(detail=True, methods=['post'], url_path='setujui')
    @transaction.atomic
    def setujui(self, request, pk=None):
        if not is_aset_manager(request.user):
            return Response({'detail': 'Hanya Admin Aset yang berhak menyetujui peminjaman aset.'}, status=status.HTTP_403_FORBIDDEN)
        pjm = self.get_object()
        if pjm.status != 'menunggu_persetujuan':
            return Response({'detail': 'Hanya peminjaman berstatus Menunggu Persetujuan yang dapat disetujui.'}, status=status.HTTP_400_BAD_REQUEST)
        aset = Aset.objects.select_for_update().get(pk=pjm.aset_id)
        if aset.status_aset != 'aktif':
            return Response({'detail': f'Aset tidak dapat dipinjam karena berstatus "{aset.get_status_aset_display()}".'}, status=status.HTTP_400_BAD_REQUEST)

        pjm.status = 'dipinjam'
        pjm.disetujui_oleh = request.user
        pjm.disetujui_at = timezone.now()
        pjm.catatan_persetujuan = (request.data.get('catatan_persetujuan') or '').strip()
        foto_pinjam = compress_uploaded_aset_image(request.FILES.get('foto_pinjam'))
        if foto_pinjam:
            pjm.foto_pinjam = foto_pinjam
        pjm.save()

        aset.status_aset = 'dipinjamkan'
        aset.updated_by = request.user
        aset.save(update_fields=['status_aset', 'updated_by', 'updated_at'])

        AsetRiwayat.objects.create(
            aset=aset,
            aksi='update_data',
            status_kelayakan_lama=aset.status_kelayakan,
            status_kelayakan_baru=aset.status_kelayakan,
            unit_lama=aset.unit.nama if aset.unit else '',
            unit_baru=aset.unit.nama if aset.unit else '',
            ruangan_lama=aset.lokasi_teks or (aset.ruangan.nama if aset.ruangan else ''),
            ruangan_baru=aset.lokasi_teks or (aset.ruangan.nama if aset.ruangan else ''),
            catatan=(
                f'Peminjaman {pjm.nomor_peminjaman} disetujui. Dipinjam oleh {pjm.nama_peminjam}'
                f'{f" ({pjm.unit_peminjam.nama})" if pjm.unit_peminjam else ""} s/d {pjm.tanggal_rencana_kembali}.'
            ),
            foto=pjm.foto_pinjam,
            dilakukan_oleh=request.user,
        )
        return Response(AsetPeminjamanSerializer(pjm, context={'request': request}).data)

    @action(detail=True, methods=['post'], url_path='kembalikan')
    @transaction.atomic
    def kembalikan(self, request, pk=None):
        pjm = self.get_object()
        user = request.user
        if not is_aset_manager(user):
            acc_ids = get_aset_accessible_unit_ids(user) or []
            if pjm.unit_pemilik_id not in acc_ids:
                return Response({'detail': 'Hanya Admin Aset atau unit pemilik aset yang dapat mencatat pengembalian.'}, status=status.HTTP_403_FORBIDDEN)
        if pjm.status != 'dipinjam':
            return Response({'detail': 'Pengembalian hanya dapat dicatat untuk peminjaman berstatus Sedang Dipinjam.'}, status=status.HTTP_400_BAD_REQUEST)

        serializer = AsetPeminjamanKembaliSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        vdata = serializer.validated_data

        tgl_kembali = vdata.get('tanggal_kembali_aktual') or timezone.now().date()
        kondisi_kembali = vdata['kondisi_kembali']
        catatan_kembali = (vdata.get('catatan_kembali') or '').strip()
        foto_kembali = compress_uploaded_aset_image(request.FILES.get('foto_kembali'))

        pjm.status = 'dikembalikan'
        pjm.tanggal_kembali_aktual = tgl_kembali
        pjm.kondisi_kembali = kondisi_kembali
        pjm.catatan_kembali = catatan_kembali
        pjm.dikembalikan_oleh = user
        if foto_kembali:
            pjm.foto_kembali = foto_kembali
        pjm.save()

        aset = Aset.objects.select_for_update().get(pk=pjm.aset_id)
        kelayakan_lama = aset.status_kelayakan
        aset.status_kelayakan = kondisi_kembali
        aset.status_aset = 'tidak_digunakan' if kondisi_kembali == 'E' else 'aktif'
        aset.updated_by = user
        aset.save(update_fields=['status_kelayakan', 'status_aset', 'updated_by', 'updated_at'])

        safety_note = ' Status aset diubah ke Tidak Digunakan (Grade E / Rusak Berat).' if kondisi_kembali == 'E' else ''
        AsetRiwayat.objects.create(
            aset=aset,
            aksi='update_data',
            status_kelayakan_lama=kelayakan_lama,
            status_kelayakan_baru=kondisi_kembali,
            unit_lama=aset.unit.nama if aset.unit else '',
            unit_baru=aset.unit.nama if aset.unit else '',
            ruangan_lama=aset.lokasi_teks or (aset.ruangan.nama if aset.ruangan else ''),
            ruangan_baru=aset.lokasi_teks or (aset.ruangan.nama if aset.ruangan else ''),
            catatan=f'Pengembalian {pjm.nomor_peminjaman} dicatat pada {tgl_kembali} dengan kondisi Grade {kondisi_kembali}.{safety_note}',
            foto=pjm.foto_kembali,
            dilakukan_oleh=user,
        )
        return Response(AsetPeminjamanSerializer(pjm, context={'request': request}).data)

    @action(detail=True, methods=['post'], url_path='tolak')
    def tolak(self, request, pk=None):
        if not is_aset_manager(request.user):
            return Response({'detail': 'Hanya Admin Aset yang berhak menolak pengajuan peminjaman.'}, status=status.HTTP_403_FORBIDDEN)
        pjm = self.get_object()
        if pjm.status != 'menunggu_persetujuan':
            return Response({'detail': 'Hanya peminjaman berstatus Menunggu Persetujuan yang dapat ditolak.'}, status=status.HTTP_400_BAD_REQUEST)
        alasan = (request.data.get('catatan_persetujuan') or request.data.get('alasan') or '').strip()
        if not alasan:
            return Response({'catatan_persetujuan': 'Alasan penolakan wajib diisi.'}, status=status.HTTP_400_BAD_REQUEST)
        pjm.status = 'ditolak'
        pjm.disetujui_oleh = request.user
        pjm.disetujui_at = timezone.now()
        pjm.catatan_persetujuan = alasan
        pjm.save(update_fields=['status', 'disetujui_oleh', 'disetujui_at', 'catatan_persetujuan', 'updated_at'])
        return Response(AsetPeminjamanSerializer(pjm, context={'request': request}).data)

    @action(detail=True, methods=['post'], url_path='batalkan')
    def batalkan(self, request, pk=None):
        pjm = self.get_object()
        user = request.user
        if not is_aset_manager(user) and pjm.diajukan_oleh_id != user.id:
            return Response({'detail': 'Hanya pengaju atau Admin Aset yang dapat membatalkan peminjaman.'}, status=status.HTTP_403_FORBIDDEN)
        if pjm.status != 'menunggu_persetujuan':
            return Response({'detail': 'Peminjaman yang sudah disetujui/selesai tidak dapat dibatalkan.'}, status=status.HTTP_400_BAD_REQUEST)
        pjm.status = 'dibatalkan'
        pjm.save(update_fields=['status', 'updated_at'])
        return Response(AsetPeminjamanSerializer(pjm, context={'request': request}).data)

    @action(detail=False, methods=['get'], url_path='ringkasan', permission_classes=[permissions.IsAuthenticated])
    def ringkasan(self, request):
        qs = self.get_queryset()
        today = timezone.now().date()
        return Response({
            'menunggu_count': qs.filter(status='menunggu_persetujuan').count(),
            'dipinjam_count': qs.filter(status='dipinjam').count(),
            'terlambat_count': qs.filter(status='dipinjam', tanggal_rencana_kembali__lt=today).count(),
            'dikembalikan_count': qs.filter(status='dikembalikan').count(),
        })


class AsetPenghapusanViewSet(viewsets.ModelViewSet):
    """
    Pengajuan, Penilaian Tim, Persetujuan Direktur, dan Eksekusi Penghapusan / Pemusnahan Aset
    (Dokumen #14 & #15 Pedoman Manajemen Aset).
    """
    queryset = AsetPenghapusan.objects.select_related(
        'aset', 'aset__unit', 'aset__ruangan', 'aset__jenis', 'aset__jenis__kategori',
        'diajukan_oleh', 'dinilai_oleh', 'disetujui_oleh', 'dieksekusi_oleh',
    ).all()
    serializer_class = AsetPenghapusanSerializer
    pagination_class = OptionalPageNumberPagination
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        qs = AsetPenghapusan.objects.select_related(
            'aset', 'aset__unit', 'aset__ruangan', 'aset__jenis', 'aset__jenis__kategori',
            'diajukan_oleh', 'dinilai_oleh', 'disetujui_oleh', 'dieksekusi_oleh',
        ).all()
        if not (is_aset_manager(user) or is_financial_viewer(user)):
            acc_ids = get_aset_accessible_unit_ids(user)
            if not acc_ids:
                return qs.none()
            qs = qs.filter(aset__unit_id__in=acc_ids)

        q = self.request.query_params.get('q')
        if q:
            qs = qs.filter(
                Q(nomor_penghapusan__icontains=q)
                | Q(aset__kode_aset__icontains=q)
                | Q(aset__deskripsi__icontains=q)
                | Q(nomor_sk_persetujuan__icontains=q)
                | Q(uraian_alasan__icontains=q)
            )
        status_list = _parse_csv_query_list(self.request, 'status')
        if status_list:
            qs = qs.filter(status__in=status_list)
        alasan_param = self.request.query_params.get('alasan')
        if alasan_param:
            qs = qs.filter(alasan=alasan_param)
        metode_param = self.request.query_params.get('metode')
        if metode_param:
            qs = qs.filter(metode_penghapusan=metode_param)
        unit_param = self.request.query_params.get('unit')
        if unit_param and str(unit_param).isdigit():
            qs = qs.filter(aset__unit_id=int(unit_param))
        tahun_param = self.request.query_params.get('tahun')
        if tahun_param and str(tahun_param).isdigit():
            qs = qs.filter(tanggal_usulan__year=int(tahun_param))
        return qs

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user = request.user
        aset_obj = serializer.validated_data['aset']
        if not is_aset_manager(user):
            acc_ids = get_aset_accessible_unit_ids(user)
            if aset_obj.unit_id not in acc_ids:
                return Response(
                    {'detail': 'Anda hanya dapat mengusulkan penghapusan untuk aset milik unit Anda sendiri.'},
                    status=status.HTTP_403_FORBIDDEN,
                )

        tanggal_usulan = serializer.validated_data.get('tanggal_usulan') or timezone.localdate()
        calc = hitung_penyusutan_aset(aset_obj, target_date=tanggal_usulan)
        harga_snap = Decimal(str(calc['harga_perolehan'])) if calc.get('is_calculable') else (aset_obj.harga_perolehan or Decimal('0.00'))
        akum_snap = Decimal(str(calc['akumulasi_penyusutan'])) if calc.get('is_calculable') else Decimal('0.00')
        buku_snap = Decimal(str(calc['nilai_buku'])) if calc.get('is_calculable') else Decimal('0.00')

        metode = serializer.validated_data.get('metode_penghapusan') or 'pemusnahan'
        kategori_kode = ''
        if getattr(aset_obj, 'jenis', None) and getattr(aset_obj.jenis, 'kategori', None):
            kategori_kode = (aset_obj.jenis.kategori.kode or '').upper()
        if 'perlu_limbah_b3' in request.data:
            perlu_b3 = bool(serializer.validated_data.get('perlu_limbah_b3')) or metode == 'limbah_b3'
        else:
            perlu_b3 = metode == 'limbah_b3' or kategori_kode.startswith('AM')

        obj = serializer.save(
            tanggal_usulan=tanggal_usulan,
            perlu_limbah_b3=perlu_b3,
            kondisi_saat_usulan=aset_obj.status_kelayakan or 'E',
            harga_perolehan_snapshot=harga_snap,
            akumulasi_penyusutan_snapshot=akum_snap,
            nilai_buku_snapshot=buku_snap,
            diajukan_oleh=user,
            status='menunggu_penilaian',
        )
        return Response(
            AsetPenghapusanSerializer(obj, context={'request': request}).data,
            status=status.HTTP_201_CREATED,
        )

    def update(self, request, *args, **kwargs):
        return Response(
            {'detail': 'Gunakan endpoint aksi (nilai, setujui, eksekusi, tolak, batalkan) untuk memproses penghapusan.'},
            status=status.HTTP_405_METHOD_NOT_ALLOWED,
        )

    @action(detail=True, methods=['post'], url_path='nilai')
    def nilai(self, request, pk=None):
        obj = self.get_object()
        if not is_aset_manager(request.user):
            return Response({'detail': 'Hanya Admin Aset yang dapat mencatat penilaian tim penghapusan.'}, status=status.HTTP_403_FORBIDDEN)
        if obj.status != 'menunggu_penilaian':
            return Response({'detail': 'Penilaian tim hanya dapat dilakukan pada usulan berstatus Menunggu Penilaian Tim.'}, status=status.HTTP_400_BAD_REQUEST)

        ser = AsetPenghapusanNilaiSerializer(data=request.data, context={'penghapusan': obj})
        ser.is_valid(raise_exception=True)
        vd = ser.validated_data

        if vd.get('metode_penghapusan'):
            obj.metode_penghapusan = vd['metode_penghapusan']
        if 'perlu_limbah_b3' in vd:
            obj.perlu_limbah_b3 = bool(vd['perlu_limbah_b3']) or obj.metode_penghapusan == 'limbah_b3'
        elif obj.metode_penghapusan == 'limbah_b3':
            obj.perlu_limbah_b3 = True

        obj.tim_penilai = (vd.get('tim_penilai') or '').strip()
        obj.tanggal_penilaian = vd.get('tanggal_penilaian') or timezone.localdate()
        if 'nilai_taksiran' in vd:
            obj.nilai_taksiran = vd['nilai_taksiran']
        obj.catatan_penilaian = (vd.get('catatan_penilaian') or '').strip()
        obj.catatan_limbah_b3 = (vd.get('catatan_limbah_b3') or '').strip()
        obj.dinilai_oleh = request.user
        obj.status = 'dinilai_tim'
        obj.save()
        return Response(AsetPenghapusanSerializer(obj, context={'request': request}).data)

    @action(detail=True, methods=['post'], url_path='setujui')
    def setujui(self, request, pk=None):
        obj = self.get_object()
        if not is_aset_manager(request.user):
            return Response({'detail': 'Hanya Admin Aset / Manajemen yang dapat mencatat persetujuan Direktur.'}, status=status.HTTP_403_FORBIDDEN)
        if obj.status != 'dinilai_tim':
            return Response({'detail': 'Usulan harus dinilai tim terlebih dahulu sebelum disetujui.'}, status=status.HTTP_400_BAD_REQUEST)

        ser = AsetPenghapusanSetujuiSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        vd = ser.validated_data

        obj.nomor_sk_persetujuan = (vd.get('nomor_sk_persetujuan') or '').strip()
        obj.nama_penyetuju = (vd.get('nama_penyetuju') or '').strip() or 'Dr. dr. H. M. Sadik Sahil, M.Kes, M.K.M'
        obj.tanggal_persetujuan = vd.get('tanggal_persetujuan') or timezone.localdate()
        obj.catatan_persetujuan = (vd.get('catatan_persetujuan') or '').strip()
        obj.disetujui_oleh = request.user
        obj.status = 'disetujui_direktur'
        obj.save()
        return Response(AsetPenghapusanSerializer(obj, context={'request': request}).data)

    @action(detail=True, methods=['post'], url_path='eksekusi')
    def eksekusi(self, request, pk=None):
        obj = self.get_object()
        if not is_aset_manager(request.user):
            return Response({'detail': 'Hanya Admin Aset yang dapat mengeksekusi penghapusan aset.'}, status=status.HTTP_403_FORBIDDEN)
        if obj.status != 'disetujui_direktur':
            return Response({'detail': 'Penghapusan hanya dapat dieksekusi setelah memperoleh persetujuan Direktur.'}, status=status.HTTP_400_BAD_REQUEST)

        ser = AsetPenghapusanEksekusiSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        vd = ser.validated_data

        with transaction.atomic():
            obj.tanggal_pelaksanaan = vd.get('tanggal_pelaksanaan') or timezone.localdate()
            obj.pelaksana_penghapusan = (vd.get('pelaksana_penghapusan') or '').strip()
            obj.nomor_manifest_b3 = (vd.get('nomor_manifest_b3') or '').strip()
            if 'nilai_hasil_pelepasan' in vd and vd['nilai_hasil_pelepasan'] is not None:
                obj.nilai_hasil_pelepasan = vd['nilai_hasil_pelepasan']
            obj.catatan_pelaksanaan = (vd.get('catatan_pelaksanaan') or '').strip()
            if vd.get('dokumen_bukti') is not None:
                obj.dokumen_bukti = vd['dokumen_bukti']
            obj.dieksekusi_oleh = request.user
            obj.status = 'selesai'
            obj.save()

            aset = obj.aset
            if obj.metode_penghapusan == 'penjualan':
                new_status = 'dijual'
            elif obj.metode_penghapusan == 'hapus_hilang':
                new_status = 'hilang'
            else:
                new_status = 'afkir'

            aset.status_aset = new_status
            aset.updated_by = request.user
            aset.save(update_fields=['status_aset', 'updated_by', 'updated_at'])

            AsetRiwayat.objects.create(
                aset=aset,
                aksi='penghapusan',
                status_kelayakan_lama=aset.status_kelayakan,
                status_kelayakan_baru=aset.status_kelayakan,
                catatan=f'Penghapusan {obj.nomor_penghapusan} ({obj.get_metode_penghapusan_display()}): {obj.get_alasan_display()}. {obj.catatan_pelaksanaan}'.strip(),
                dilakukan_oleh=request.user,
            )

            if obj.dokumen_bukti and vd.get('simpan_ke_dokumen', True):
                with obj.dokumen_bukti.open('rb') as f:
                    raw_bytes = f.read()
                doc = AsetDokumen(
                    aset=aset,
                    kategori='bast',
                    judul=f'BA Penghapusan {obj.nomor_penghapusan}',
                    nomor_dokumen=obj.nomor_penghapusan,
                    tanggal_dokumen=obj.tanggal_pelaksanaan,
                    catatan=obj.catatan_pelaksanaan or obj.uraian_alasan,
                    diunggah_oleh=request.user,
                )
                doc.file.save(os.path.basename(obj.dokumen_bukti.name), ContentFile(raw_bytes), save=True)

        return Response(AsetPenghapusanSerializer(obj, context={'request': request}).data)

    @action(detail=True, methods=['post'], url_path='tolak')
    def tolak(self, request, pk=None):
        obj = self.get_object()
        if not is_aset_manager(request.user):
            return Response({'detail': 'Hanya Admin Aset yang dapat menolak usulan penghapusan.'}, status=status.HTTP_403_FORBIDDEN)
        if obj.status not in ('menunggu_penilaian', 'dinilai_tim'):
            return Response({'detail': 'Usulan ini sudah diproses final dan tidak dapat ditolak.'}, status=status.HTTP_400_BAD_REQUEST)

        catatan = (request.data.get('catatan_persetujuan') or request.data.get('catatan') or '').strip()
        if not catatan:
            return Response({'catatan_persetujuan': 'Alasan penolakan wajib diisi.'}, status=status.HTTP_400_BAD_REQUEST)

        obj.status = 'ditolak'
        obj.catatan_persetujuan = catatan
        obj.disetujui_oleh = request.user
        obj.save(update_fields=['status', 'catatan_persetujuan', 'disetujui_oleh', 'updated_at'])
        return Response(AsetPenghapusanSerializer(obj, context={'request': request}).data)

    @action(detail=True, methods=['post'], url_path='batalkan')
    def batalkan(self, request, pk=None):
        obj = self.get_object()
        user = request.user
        if not is_aset_manager(user) and obj.diajukan_oleh_id != user.id:
            return Response({'detail': 'Hanya pengusul atau Admin Aset yang dapat membatalkan usulan ini.'}, status=status.HTTP_403_FORBIDDEN)
        if obj.status != 'menunggu_penilaian':
            return Response({'detail': 'Usulan yang sudah dinilai/disetujui tidak dapat dibatalkan.'}, status=status.HTTP_400_BAD_REQUEST)

        obj.status = 'dibatalkan'
        obj.save(update_fields=['status', 'updated_at'])
        return Response(AsetPenghapusanSerializer(obj, context={'request': request}).data)

    @action(detail=False, methods=['get'], url_path='ringkasan', permission_classes=[permissions.IsAuthenticated])
    def ringkasan(self, request):
        qs = self.get_queryset()
        today = timezone.localdate()
        is_fin = is_financial_viewer(request.user)
        selesai_tahun_qs = qs.filter(status='selesai', tanggal_pelaksanaan__year=today.year)
        total_nbv = None
        if is_fin:
            total_nbv = float(selesai_tahun_qs.aggregate(total=Sum('nilai_buku_snapshot'))['total'] or 0)
        return Response({
            'menunggu_penilaian_count': qs.filter(status='menunggu_penilaian').count(),
            'dinilai_tim_count': qs.filter(status='dinilai_tim').count(),
            'disetujui_direktur_count': qs.filter(status='disetujui_direktur').count(),
            'selesai_tahun_ini_count': selesai_tahun_qs.count(),
            'total_nilai_buku_dihapus_tahun_ini': total_nbv,
        })

