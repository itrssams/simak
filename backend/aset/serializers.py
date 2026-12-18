import os
import re
from collections.abc import Mapping
from datetime import timedelta
from decimal import Decimal
from django.db import transaction
from django.http import QueryDict
from django.utils import timezone
from rest_framework import serializers
from .models import (
    AsetKelompok, AsetKategori, AsetJenis, AsetRuangan,
    Aset, AsetRiwayat, AsetPerbaikan, AsetPerbaikanLog,
    AsetPengaturan, AsetTeknisi, AsetDokumen, AsetPemeliharaan,
    AsetMutasi, AsetPeminjaman,
    AsetPenghapusan,
)
from .services import (
    hitung_penyusutan_aset,
    generate_kode_aset,
    sync_kode_aset_for_asset_change,
    catat_riwayat_kelayakan,
    catat_mutasi_ruangan,
    map_kelayakan_to_kondisi_pedoman,
    compress_uploaded_aset_image,
    compute_file_sha256,
)


def _compute_status_garansi(garansi_berakhir):
    if not garansi_berakhir:
        return 'tidak_ada'
    today = timezone.now().date()
    if garansi_berakhir < today:
        return 'berakhir'
    if garansi_berakhir <= today + timedelta(days=30):
        return 'segera_habis'
    return 'aktif'


def _display_user_name(user):
    if not user:
        return None
    return user.get_full_name() or user.username


def is_financial_viewer(user):
    """
    Menentukan apakah user boleh melihat nominal uang (harga perolehan, penyusutan, nilai buku).
    Hanya admin aset, akuntansi, manajer ke atas, atau superuser.
    """
    if not user or not user.is_authenticated:
        return False
    if is_aset_manager(user):
        return True
    if user.is_staff or getattr(user, 'is_akuntansi', False):
        return True
    return False


def is_aset_manager(user):
    """
    Menentukan apakah user memiliki hak akses utama manajemen aset
    (verifikasi aset unit, tindak lanjut perbaikan, update status aset, pendaftaran aset admin, dsb).
    """
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser or getattr(user, 'is_aset_admin', False):
        return True
    if getattr(user, 'role', '') in ('direktur', 'wakil_direktur', 'manajer'):
        return True
    if getattr(user, 'role', '') == 'kepala_seksi' and getattr(user, 'unit', None) and 'umum' in user.unit.nama.lower():
        return True
    return False


def can_verify_aset(user):
    """
    Menentukan apakah user berhak memverifikasi / menolak pendaftaran aset unit.
    Hanya user dengan toggle Verifikator Aset atau Superuser.
    """
    if not user or not user.is_authenticated:
        return False
    return bool(user.is_superuser or getattr(user, 'is_aset_verifikator', False))


def _is_technician_unit_name(nama):
    lower = (nama or '').lower()
    return any(kw in lower for kw in ('ipsrs', 'elektro', 'atem'))


def is_aset_technician(user):
    """Menentukan apakah user merupakan teknisi IPSRS / Elektromedis yang menangani tiket perbaikan."""
    if not user or not user.is_authenticated:
        return False
    if getattr(user, 'unit_id', None) and getattr(user, 'unit', None):
        if _is_technician_unit_name(user.unit.nama):
            return True
    return AsetTeknisi.objects.filter(user=user, is_active=True).exists()


def can_handle_aset_perbaikan(user):
    """Menentukan apakah user berhak melihat seluruh tiket perbaikan serta mengupdate/finish progres."""
    return bool(is_aset_manager(user) or is_aset_technician(user))


def get_aset_accessible_unit_ids(user):
    """
    Mengembalikan daftar unit_id yang boleh diakses user di Manajemen Aset,
    atau None jika user berhak melihat seluruh unit.
    """
    if not user or not user.is_authenticated:
        return []
    if is_financial_viewer(user) or can_verify_aset(user):
        return None
    unit_id = getattr(user, 'unit_id', None)
    if not unit_id:
        return []
    if getattr(user, 'role', '') == 'kepala_seksi' and getattr(user, 'unit', None):
        return user.unit.get_descendant_ids(include_self=True)
    return [unit_id]


class AsetKelompokSerializer(serializers.ModelSerializer):
    class Meta:
        model = AsetKelompok
        fields = '__all__'


class AsetKategoriSerializer(serializers.ModelSerializer):
    class Meta:
        model = AsetKategori
        fields = '__all__'


class AsetJenisSerializer(serializers.ModelSerializer):
    kategori_nama = serializers.CharField(source='kategori.nama', read_only=True)
    kategori_kode = serializers.CharField(source='kategori.kode', read_only=True)
    kelompok_nama = serializers.CharField(source='kelompok_default.nama', read_only=True)
    kelompok_kode = serializers.CharField(source='kelompok_default.kode', read_only=True, default=None)
    kelompok_disusutkan = serializers.BooleanField(source='kelompok_default.disusutkan', read_only=True, default=True)
    masa_manfaat_bulan = serializers.IntegerField(source='kelompok_default.masa_manfaat_bulan', read_only=True)

    class Meta:
        model = AsetJenis
        fields = [
            'id', 'kategori', 'kategori_nama', 'kategori_kode',
            'kode', 'nama', 'kelompok_default', 'kelompok_nama', 'kelompok_kode', 'kelompok_disusutkan',
            'masa_manfaat_bulan', 'sort_order'
        ]

    def validate_kode(self, value):
        cleaned = (value or '').strip().upper()
        if not cleaned:
            raise serializers.ValidationError('Kode singkatan / prefix aset wajib diisi.')
        if len(cleaned) > 4:
            raise serializers.ValidationError('Kode singkatan / prefix aset maksimal 4 huruf/karakter.')
        if not re.fullmatch(r'[A-Z0-9]{1,4}', cleaned):
            raise serializers.ValidationError(
                'Kode singkatan hanya boleh berisi huruf atau angka tanpa spasi/simbol (maksimal 4 karakter).'
            )
        return cleaned

    def validate(self, data):
        kategori = data.get('kategori', getattr(self.instance, 'kategori', None) if self.instance else None)
        kelompok_default = data.get(
            'kelompok_default',
            getattr(self.instance, 'kelompok_default', None) if self.instance else None,
        )
        # Kategori Low Value Aset (LVA) selalu dipasangkan dengan kelompok tidak disusutkan
        if kategori and kategori.kode == 'LVA':
            if kelompok_default is None or kelompok_default.disusutkan:
                lva_kelompok = (
                    AsetKelompok.objects.filter(kode='LVA').first()
                    or AsetKelompok.objects.filter(disusutkan=False).order_by('-sort_order', 'id').first()
                )
                if lva_kelompok:
                    data['kelompok_default'] = lva_kelompok
        return data


class AsetRuanganSerializer(serializers.ModelSerializer):
    aset_count = serializers.SerializerMethodField()

    class Meta:
        model = AsetRuangan
        fields = ['id', 'nama', 'lantai_gedung', 'is_active', 'keterangan', 'aset_count']

    def validate_nama(self, value):
        cleaned = ' '.join((value or '').split())
        if not cleaned:
            raise serializers.ValidationError('Nama ruangan wajib diisi.')
        qs = AsetRuangan.objects.filter(nama__iexact=cleaned)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError(f'Ruangan "{cleaned}" sudah terdaftar di Master Ruangan.')
        return cleaned

    def get_aset_count(self, obj):
        return obj.aset_list.count()


def clean_media_url(url):
    if not url or not isinstance(url, str):
        return url
    if 'backend:8000' in url:
        return url.replace('http://backend:8000', '')
    return url


class AsetRiwayatSerializer(serializers.ModelSerializer):
    aksi_label = serializers.CharField(source='get_aksi_display', read_only=True)
    dilakukan_oleh_nama = serializers.SerializerMethodField()

    class Meta:
        model = AsetRiwayat
        fields = [
            'id', 'aksi', 'aksi_label',
            'status_kelayakan_lama', 'status_kelayakan_baru',
            'unit_lama', 'unit_baru',
            'ruangan_lama', 'ruangan_baru',
            'catatan', 'foto', 'dilakukan_oleh', 'dilakukan_oleh_nama',
            'created_at'
        ]

    def get_dilakukan_oleh_nama(self, obj):
        if obj.dilakukan_oleh:
            return obj.dilakukan_oleh.get_full_name() or obj.dilakukan_oleh.username
        return 'Sistem'

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if data.get('foto'):
            data['foto'] = clean_media_url(data['foto'])
        return data


class AsetQrLabelSerializer(serializers.ModelSerializer):
    unit_nama = serializers.CharField(source='unit.nama', read_only=True)
    ruangan_nama = serializers.CharField(source='ruangan.nama', read_only=True)
    status_aset_label = serializers.CharField(source='get_status_aset_display', read_only=True)
    qr_url = serializers.SerializerMethodField()

    class Meta:
        model = Aset
        fields = [
            'id', 'kode_aset', 'qr_token', 'qr_url',
            'deskripsi', 'merk', 'spesifikasi', 'nomor_seri',
            'unit', 'unit_nama', 'ruangan', 'ruangan_nama', 'lokasi_teks',
            'status_aset', 'status_aset_label', 'status_verifikasi',
        ]

    def get_qr_url(self, obj):
        return obj.get_qr_url()


def build_public_aset_qr_payload(aset):
    """Data aman non-sensitif saat QR aset di-scan sebelum login SIMAK."""
    return {
        'hospital_name': 'RS Siaga Al-Munawwarah',
        'kode_aset': aset.kode_aset,
        'deskripsi': aset.deskripsi,
        'merk': aset.merk or '',
        'spesifikasi': aset.spesifikasi or '',
        'jenis_nama': aset.jenis.nama if aset.jenis else '',
        'kategori_nama': aset.jenis.kategori.nama if (aset.jenis and aset.jenis.kategori) else '',
        'kategori_kode': aset.jenis.kategori.kode if (aset.jenis and aset.jenis.kategori) else '',
        'unit_nama': aset.unit.nama if aset.unit else '',
        'ruangan_nama': aset.ruangan.nama if aset.ruangan else '',
        'lokasi_teks': aset.lokasi_teks or '',
        'status_aset': aset.status_aset,
        'status_aset_label': aset.get_status_aset_display(),
        'status_verifikasi': aset.status_verifikasi,
        'status_verifikasi_label': aset.get_status_verifikasi_display(),
    }


class AsetListSerializer(serializers.ModelSerializer):
    jenis_nama = serializers.CharField(source='jenis.nama', read_only=True)
    jenis_kode = serializers.CharField(source='jenis.kode', read_only=True)
    kategori_nama = serializers.CharField(source='jenis.kategori.nama', read_only=True)
    kategori_kode = serializers.CharField(source='jenis.kategori.kode', read_only=True)
    unit_nama = serializers.CharField(source='unit.nama', read_only=True)
    ruangan_nama = serializers.CharField(source='ruangan.nama', read_only=True)
    kelompok_nama = serializers.CharField(source='kelompok.nama', read_only=True)
    kelompok_kode = serializers.CharField(source='kelompok.kode', read_only=True, default=None)
    kelompok_disusutkan = serializers.BooleanField(source='kelompok.disusutkan', read_only=True, default=True)
    status_kelayakan_label = serializers.CharField(source='get_status_kelayakan_display', read_only=True)
    status_aset_label = serializers.CharField(source='get_status_aset_display', read_only=True)
    status_kepemilikan_label = serializers.CharField(source='get_status_kepemilikan_display', read_only=True)
    status_data_label = serializers.CharField(source='get_status_data_display', read_only=True)
    status_verifikasi_label = serializers.CharField(source='get_status_verifikasi_display', read_only=True)
    verified_by_nama = serializers.SerializerMethodField()
    created_by_nama = serializers.SerializerMethodField()
    status_garansi = serializers.SerializerMethodField()
    kondisi_pedoman = serializers.SerializerMethodField()
    penyusutan = serializers.SerializerMethodField()
    qr_url = serializers.SerializerMethodField()

    class Meta:
        model = Aset
        fields = [
            'id', 'kode_aset', 'qr_token', 'qr_url',
            'deskripsi', 'merk', 'spesifikasi', 'nomor_seri', 'nomor_registrasi', 'perlu_kalibrasi',
            'jenis', 'jenis_nama', 'jenis_kode', 'kategori_nama', 'kategori_kode',
            'unit', 'unit_nama', 'ruangan', 'ruangan_nama', 'lokasi_teks',
            'status_kelayakan', 'status_kelayakan_label', 'kondisi_pedoman',
            'status_aset', 'status_aset_label',
            'status_data', 'status_data_label',
            'status_verifikasi', 'status_verifikasi_label',
            'verified_by', 'verified_by_nama', 'verified_at', 'catatan_verifikasi',
            'created_by', 'created_by_nama',
            'status_kepemilikan', 'status_kepemilikan_label',
            'tahun_pembuatan', 'bulan_perolehan',
            'garansi_mulai', 'garansi_berakhir', 'garansi_penyedia', 'status_garansi',
            'foto', 'foto_awal', 'foto_terkini', 'rekomendasi_tindakan', 'catatan',
            'kelompok', 'kelompok_nama', 'kelompok_kode', 'kelompok_disusutkan', 'masa_manfaat_bulan',
            'updated_at',
            # Bagian finansial (akan disensor jika bukan admin/finansial):
            'harga_perolehan', 'penyusutan'
        ]

    def get_verified_by_nama(self, obj):
        return _display_user_name(obj.verified_by)

    def get_created_by_nama(self, obj):
        return _display_user_name(obj.created_by)

    def get_status_garansi(self, obj):
        return _compute_status_garansi(obj.garansi_berakhir)

    def get_kondisi_pedoman(self, obj):
        return map_kelayakan_to_kondisi_pedoman(obj.status_kelayakan)

    def get_qr_url(self, obj):
        return obj.get_qr_url()

    def get_penyusutan(self, obj):
        request = self.context.get('request')
        user = request.user if request else None
        if not is_financial_viewer(user):
            return None
        target_date = self.context.get('penyusutan_target_date')
        return hitung_penyusutan_aset(obj, target_date=target_date)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get('request')
        user = request.user if request else None
        # Sembunyikan harga perolehan untuk user unit non-admin
        if not is_financial_viewer(user):
            data['harga_perolehan'] = None
        for key in ('foto', 'foto_awal', 'foto_terkini'):
            if data.get(key):
                data[key] = clean_media_url(data[key])
        return data


class AsetDetailSerializer(serializers.ModelSerializer):
    jenis_nama = serializers.CharField(source='jenis.nama', read_only=True)
    jenis_kode = serializers.CharField(source='jenis.kode', read_only=True)
    kategori_nama = serializers.CharField(source='jenis.kategori.nama', read_only=True)
    kategori_kode = serializers.CharField(source='jenis.kategori.kode', read_only=True)
    unit_nama = serializers.CharField(source='unit.nama', read_only=True)
    ruangan_nama = serializers.CharField(source='ruangan.nama', read_only=True)
    kelompok_nama = serializers.CharField(source='kelompok.nama', read_only=True)
    kelompok_kode = serializers.CharField(source='kelompok.kode', read_only=True, default=None)
    kelompok_disusutkan = serializers.BooleanField(source='kelompok.disusutkan', read_only=True, default=True)
    status_kelayakan_label = serializers.CharField(source='get_status_kelayakan_display', read_only=True)
    status_aset_label = serializers.CharField(source='get_status_aset_display', read_only=True)
    status_kepemilikan_label = serializers.CharField(source='get_status_kepemilikan_display', read_only=True)
    status_data_label = serializers.CharField(source='get_status_data_display', read_only=True)
    status_verifikasi_label = serializers.CharField(source='get_status_verifikasi_display', read_only=True)
    verified_by_nama = serializers.SerializerMethodField()
    created_by_nama = serializers.SerializerMethodField()
    status_garansi = serializers.SerializerMethodField()
    kondisi_pedoman = serializers.SerializerMethodField()
    penyusutan = serializers.SerializerMethodField()
    qr_url = serializers.SerializerMethodField()
    riwayat_list = AsetRiwayatSerializer(many=True, read_only=True)
    perbaikan_list = serializers.SerializerMethodField()
    dokumen_list = serializers.SerializerMethodField()
    pemeliharaan_list = serializers.SerializerMethodField()
    peminjaman_aktif = serializers.SerializerMethodField()

    def get_verified_by_nama(self, obj):
        return _display_user_name(obj.verified_by)

    def get_created_by_nama(self, obj):
        return _display_user_name(obj.created_by)

    def get_status_garansi(self, obj):
        return _compute_status_garansi(obj.garansi_berakhir)

    def get_kondisi_pedoman(self, obj):
        return map_kelayakan_to_kondisi_pedoman(obj.status_kelayakan)

    def get_perbaikan_list(self, obj):
        return AsetPerbaikanSerializer(obj.perbaikan_list.all()[:10], many=True, context=self.context).data

    def get_dokumen_list(self, obj):
        request = self.context.get('request')
        user = request.user if request else None
        qs = obj.dokumen_list.select_related('diunggah_oleh', 'aset').all()
        if not is_financial_viewer(user):
            qs = qs.exclude(kategori='faktur')
        return AsetDokumenSerializer(qs, many=True, context=self.context).data

    def get_pemeliharaan_list(self, obj):
        qs = obj.pemeliharaan_list.select_related('aset', 'aset__unit', 'aset__ruangan', 'dibuat_oleh', 'diselesaikan_oleh').all()[:15]
        return AsetPemeliharaanSerializer(qs, many=True, context=self.context).data

    def get_peminjaman_aktif(self, obj):
        active = next((p for p in obj.peminjaman_list.all() if p.status == 'dipinjam'), None)
        if not active:
            return None
        diff = (active.tanggal_rencana_kembali - timezone.now().date()).days
        status_tempo = 'terlambat' if diff < 0 else ('segera' if diff <= 3 else 'dipinjam')
        return {
            'id': active.id,
            'nomor_peminjaman': active.nomor_peminjaman,
            'peminjam_tipe': active.peminjam_tipe,
            'nama_peminjam': active.nama_peminjam,
            'unit_peminjam_nama': active.unit_peminjam.nama if active.unit_peminjam else None,
            'tanggal_pinjam': active.tanggal_pinjam,
            'tanggal_rencana_kembali': active.tanggal_rencana_kembali,
            'status_tempo': status_tempo,
            'sisa_hari': diff,
        }

    class Meta:
        model = Aset
        fields = [
            'id', 'kode_aset', 'qr_token', 'qr_url',
            'deskripsi', 'merk', 'spesifikasi', 'nomor_seri', 'nomor_registrasi', 'perlu_kalibrasi',
            'jenis', 'jenis_nama', 'jenis_kode', 'kategori_nama', 'kategori_kode',
            'unit', 'unit_nama', 'ruangan', 'ruangan_nama', 'lokasi_teks',
            'status_kelayakan', 'status_kelayakan_label', 'kondisi_pedoman',
            'status_aset', 'status_aset_label',
            'status_data', 'status_data_label',
            'status_verifikasi', 'status_verifikasi_label',
            'verified_by', 'verified_by_nama', 'verified_at', 'catatan_verifikasi',
            'created_by', 'created_by_nama',
            'status_kepemilikan', 'status_kepemilikan_label',
            'tahun_pembuatan', 'bulan_perolehan',
            'garansi_mulai', 'garansi_berakhir', 'garansi_penyedia', 'status_garansi',
            'kelompok', 'kelompok_nama', 'kelompok_kode', 'kelompok_disusutkan', 'masa_manfaat_bulan',
            'foto', 'foto_awal', 'foto_terkini', 'rekomendasi_tindakan', 'catatan',
            'created_at', 'updated_at', 'riwayat_list', 'perbaikan_list',
            'dokumen_list', 'pemeliharaan_list', 'peminjaman_aktif',
            'harga_perolehan', 'penyusutan'
        ]

    def get_penyusutan(self, obj):
        request = self.context.get('request')
        user = request.user if request else None
        if not is_financial_viewer(user):
            return None
        target_date = self.context.get('penyusutan_target_date')
        return hitung_penyusutan_aset(obj, target_date=target_date)

    def get_qr_url(self, obj):
        return obj.get_qr_url()

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get('request')
        user = request.user if request else None
        if not is_financial_viewer(user):
            data['harga_perolehan'] = None
        for key in ('foto', 'foto_awal', 'foto_terkini'):
            if data.get(key):
                data[key] = clean_media_url(data[key])
        return data


def compute_aset_status_data(harga_perolehan, bulan_perolehan):
    """Menentukan kelengkapan data finansial aset (tanggal + nominal > 0)."""
    if not harga_perolehan or harga_perolehan <= 0 or not bulan_perolehan:
        return 'belum_lengkap'
    return 'lengkap'


def clone_mutable_request_data(data):
    """Salin shallow request data agar mutable tanpa deepcopy TemporaryUploadedFile."""
    if isinstance(data, QueryDict):
        cloned = QueryDict('', mutable=True, encoding=data.encoding)
        for key, values in data.lists():
            cloned.setlist(key, list(values))
        return cloned
    if isinstance(data, Mapping):
        return dict(data)
    return data.copy() if hasattr(data, 'copy') else dict(data)


def _normalize_nullable_fields(data, fields):
    """Konversi string kosong pada field nullable menjadi None sebelum validasi DRF."""
    mutable = clone_mutable_request_data(data)
    for field in fields:
        if field in mutable:
            val = mutable.get(field)
            if isinstance(val, str) and not val.strip():
                mutable[field] = None
    return mutable


class AsetInputSerializer(serializers.ModelSerializer):
    """
    Serializer untuk input / edit aset oleh Admin Aset maupun pendaftaran mandiri unit.
    Tanggal Perolehan & Nominal Perolehan hanya dapat diisi/diubah oleh Admin Aset.
    """
    kode_aset = serializers.CharField(required=False, allow_blank=True)
    bulan_perolehan = serializers.DateField(required=False, allow_null=True)
    harga_perolehan = serializers.DecimalField(max_digits=15, decimal_places=2, required=False, allow_null=True)
    garansi_mulai = serializers.DateField(required=False, allow_null=True)
    garansi_berakhir = serializers.DateField(required=False, allow_null=True)
    garansi_penyedia = serializers.CharField(required=False, allow_blank=True, default='')
    rekomendasi_tindakan = serializers.CharField(required=False, allow_blank=True, default='')
    catatan = serializers.CharField(required=False, allow_blank=True, default='')

    class Meta:
        model = Aset
        fields = [
            'id', 'kode_aset', 'jenis', 'deskripsi', 'merk', 'spesifikasi', 'nomor_seri', 'nomor_registrasi', 'perlu_kalibrasi',
            'unit', 'ruangan', 'lokasi_teks',
            'status_kelayakan', 'status_aset', 'status_kepemilikan',
            'tahun_pembuatan', 'bulan_perolehan', 'harga_perolehan',
            'garansi_mulai', 'garansi_berakhir', 'garansi_penyedia',
            'kelompok', 'masa_manfaat_bulan',
            'rekomendasi_tindakan', 'catatan', 'foto', 'foto_awal', 'foto_terkini',
            'status_verifikasi', 'catatan_verifikasi',
        ]
        read_only_fields = ['status_verifikasi', 'catatan_verifikasi']

    def to_internal_value(self, data):
        nullable_fields = (
            'bulan_perolehan', 'harga_perolehan', 'kelompok', 'masa_manfaat_bulan',
            'tahun_pembuatan', 'ruangan', 'garansi_mulai', 'garansi_berakhir',
        )
        return super().to_internal_value(_normalize_nullable_fields(data, nullable_fields))

    def validate(self, data):
        errors = {}
        request = self.context.get('request')
        user = getattr(request, 'user', None)
        is_admin = bool(user and user.is_authenticated and is_aset_manager(user))
        requires_master_room = (
            (self.instance is None and is_admin)
            or (self.instance is not None and self.instance.status_verifikasi == 'terverifikasi')
        )

        # Tanggal & nominal perolehan (serta kode manual saat edit) hanya boleh diubah Admin Aset
        if not is_admin:
            if self.instance:
                data['bulan_perolehan'] = self.instance.bulan_perolehan
                data['harga_perolehan'] = self.instance.harga_perolehan
                data.pop('kode_aset', None)
            else:
                data['bulan_perolehan'] = None
                data['harga_perolehan'] = Decimal('0')

        # 1. Validasi Kolom Mandatori (KECUALI nomor_seri, nomor_registrasi, foto_terkini, kode_aset,
        # tanggal/harga perolehan yang khusus diisi Admin Aset & opsional, rekomendasi_tindakan, catatan,
        # serta ruangan yang boleh kosong saat unit mengajukan ruangan baru)
        required_fields = {
            'jenis': 'Jenis barang',
            'deskripsi': 'Deskripsi / nama barang',
            'merk': 'Merek (merk)',
            'spesifikasi': 'Spesifikasi / kapasitas',
            'unit': 'Unit penanggung jawab',
            'lokasi_teks': 'Lokasi akurat / keterangan ruang',
            'status_kelayakan': 'Tingkat kelayakan',
            'status_aset': 'Status operasional',
            'status_kepemilikan': 'Status kepemilikan',
        }
        if requires_master_room:
            required_fields['ruangan'] = 'Ruangan master'

        # Jika sedang edit (instance ada), gunakan value eksisting jika tidak dikirim dalam data partial
        for field, label in required_fields.items():
            val = data.get(field, getattr(self.instance, field, None) if self.instance else None)
            if val is None or (isinstance(val, str) and not val.strip()):
                errors[field] = f'{label} wajib diisi.'

        # Validasi harga perolehan opsional (boleh 0 / kosong saat pendataan awal, asal tidak negatif)
        harga = data.get('harga_perolehan', getattr(self.instance, 'harga_perolehan', None) if self.instance else None)
        if harga is None:
            harga = Decimal('0')
            if not self.instance or 'harga_perolehan' in data:
                data['harga_perolehan'] = Decimal('0')
        else:
            try:
                harga = Decimal(str(harga))
                if harga < 0:
                    errors['harga_perolehan'] = 'Harga perolehan tidak boleh bernilai negatif.'
            except Exception:
                errors['harga_perolehan'] = 'Format harga perolehan tidak valid.'

        # Validasi foto awal wajib pada pendaftaran baru
        if not self.instance:
            foto_awal = data.get('foto_awal') or data.get('foto')
            if not foto_awal:
                errors['foto_awal'] = 'Foto kondisi awal wajib diunggah saat pendaftaran aset baru.'

        # 2. Handling Anti Duplikat Kode Aset (jika diisi manual)
        # Catatan: nomor_seri dan nomor_registrasi diperbolehkan duplikat (mis. "-" atau batch identik).
        kode_aset = (data.get('kode_aset') if 'kode_aset' in data else getattr(self.instance, 'kode_aset', '')) or ''
        if kode_aset.strip():
            kd_clean = kode_aset.strip()
            kd_qs = Aset.objects.filter(kode_aset__iexact=kd_clean)
            if self.instance:
                kd_qs = kd_qs.exclude(pk=self.instance.pk)
            if kd_qs.exists():
                errors['kode_aset'] = f'Kode aset "{kd_clean}" sudah digunakan di sistem.'

        garansi_mulai = data.get('garansi_mulai', getattr(self.instance, 'garansi_mulai', None) if self.instance else None)
        garansi_berakhir = data.get('garansi_berakhir', getattr(self.instance, 'garansi_berakhir', None) if self.instance else None)
        if garansi_mulai and garansi_berakhir and garansi_berakhir < garansi_mulai:
            errors['garansi_berakhir'] = 'Tanggal berakhir garansi tidak boleh lebih awal dari tanggal mulai garansi.'

        # Validasi status operasional pada form CRUD:
        # Hanya aktif, dalam_perbaikan, dan tidak_digunakan yang dapat dipilih langsung;
        # status afkir/penghapusan dan dipinjamkan dikelola oleh modul masing-masing.
        if self.instance is not None:
            current_status = self.instance.status_aset
            incoming_status = data.get('status_aset', current_status)
            if current_status in Aset.AFKIR_MANAGED_STATUS_VALUES:
                if incoming_status != current_status:
                    errors['status_aset'] = (
                        'Aset sudah melalui prosedur Penghapusan & Afkir sehingga status operasionalnya tidak dapat diubah manual.'
                    )
            elif current_status == 'dipinjamkan':
                if incoming_status != current_status:
                    errors['status_aset'] = (
                        'Aset sedang berstatus Dipinjamkan; pengembalian aset dilakukan melalui menu Mutasi & Peminjaman.'
                    )
            elif incoming_status in Aset.AFKIR_MANAGED_STATUS_VALUES:
                errors['status_aset'] = (
                    'Untuk mengafkirkan / menghapuskan aset, gunakan prosedur di menu Penghapusan & Afkir.'
                )
            elif incoming_status not in Aset.MANUAL_STATUS_ASET_VALUES:
                errors['status_aset'] = (
                    'Status operasional hanya dapat dipilih Aktif, Dalam Perbaikan, atau Tidak Digunakan. Untuk peminjaman gunakan menu Mutasi & Peminjaman.'
                )
        else:
            incoming_status = data.get('status_aset')
            if incoming_status in Aset.AFKIR_MANAGED_STATUS_VALUES:
                errors['status_aset'] = (
                    'Untuk mengafkirkan / menghapuskan aset, gunakan prosedur di menu Penghapusan & Afkir.'
                )
            elif incoming_status and incoming_status not in Aset.MANUAL_STATUS_ASET_VALUES:
                errors['status_aset'] = (
                    'Status operasional hanya dapat dipilih Aktif, Dalam Perbaikan, atau Tidak Digunakan. Untuk peminjaman gunakan menu Mutasi & Peminjaman.'
                )

        if errors:
            raise serializers.ValidationError(errors)

        # Auto tentukan kelompok & masa manfaat dari jenis jika belum diisi atau jenis berubah
        jenis = data.get('jenis', getattr(self.instance, 'jenis', None) if self.instance else None)
        explicit_kelompok = data.get('kelompok') if 'kelompok' in data else None
        old_kelompok = getattr(self.instance, 'kelompok', None) if self.instance else None
        jenis_changed = bool(self.instance and 'jenis' in data and jenis and jenis.id != self.instance.jenis_id)

        if explicit_kelompok is not None:
            resolved_kelompok = explicit_kelompok
        elif jenis and (self.instance is None or old_kelompok is None or jenis_changed):
            resolved_kelompok = jenis.kelompok_default
            if not resolved_kelompok and jenis.kategori and jenis.kategori.kode == 'LVA':
                resolved_kelompok = AsetKelompok.objects.filter(kode='LVA').first()
            if resolved_kelompok is not None:
                data['kelompok'] = resolved_kelompok
        else:
            resolved_kelompok = old_kelompok

        masa_manfaat = data.get(
            'masa_manfaat_bulan',
            getattr(self.instance, 'masa_manfaat_bulan', None) if self.instance else None,
        )
        if resolved_kelompok:
            if not resolved_kelompok.disusutkan:
                data['masa_manfaat_bulan'] = 0
            elif not masa_manfaat or masa_manfaat == 0 or (self.instance and resolved_kelompok != old_kelompok):
                data['masa_manfaat_bulan'] = resolved_kelompok.masa_manfaat_bulan

        # Status kelengkapan data
        bulan_perolehan = data.get('bulan_perolehan', getattr(self.instance, 'bulan_perolehan', None) if self.instance else None)
        data['status_data'] = compute_aset_status_data(harga, bulan_perolehan)

        return data

    def validate_foto(self, value):
        return compress_uploaded_aset_image(value)

    def validate_foto_awal(self, value):
        return compress_uploaded_aset_image(value)

    def validate_foto_terkini(self, value):
        return compress_uploaded_aset_image(value)

    def create(self, validated_data):
        request = self.context.get('request')
        user = request.user if request else None

        # Hindari menulis salinan fisik ganda saat foto_awal, foto, atau foto_terkini berisi gambar identik
        foto_awal_file = validated_data.get('foto_awal')
        foto_file = validated_data.get('foto')
        foto_terkini_file = validated_data.get('foto_terkini')
        awal_hash = compute_file_sha256(foto_awal_file) if foto_awal_file else None
        if awal_hash and foto_file and compute_file_sha256(foto_file) == awal_hash:
            validated_data.pop('foto', None)
        sync_terkini_to_awal = False
        if awal_hash and foto_terkini_file and compute_file_sha256(foto_terkini_file) == awal_hash:
            validated_data.pop('foto_terkini', None)
            sync_terkini_to_awal = True

        # Auto kode aset jika kosong (menyertakan tahun dari tanggal perolehan)
        if not validated_data.get('kode_aset'):
            jenis = validated_data['jenis']
            bulan_perolehan = validated_data.get('bulan_perolehan')
            validated_data['kode_aset'] = generate_kode_aset(jenis, tahun=bulan_perolehan)

        if user and user.is_authenticated:
            validated_data['created_by'] = user
            validated_data['updated_by'] = user

        aset = super().create(validated_data)
        if sync_terkini_to_awal and aset.foto_awal and aset.foto_awal.name:
            aset.foto_terkini = aset.foto_awal.name
            Aset.objects.filter(pk=aset.pk).update(foto_terkini=aset.foto_awal.name)

        # Catat riwayat pendaftaran pertama kali
        catatan_riwayat = f'Aset terdaftar pertama kali dengan kode {aset.kode_aset}'
        if aset.status_verifikasi == 'menunggu_verifikasi':
            catatan_riwayat += ' (menunggu verifikasi admin aset).'
        AsetRiwayat.objects.create(
            aset=aset,
            aksi='dibuat',
            status_kelayakan_lama='',
            status_kelayakan_baru=aset.status_kelayakan,
            unit_lama='',
            unit_baru=aset.unit.nama if aset.unit else '',
            ruangan_lama='',
            ruangan_baru=aset.lokasi_teks or (aset.ruangan.nama if aset.ruangan else ''),
            catatan=catatan_riwayat,
            dilakukan_oleh=user,
        )

        return aset

    def update(self, instance, validated_data):
        request = self.context.get('request')
        user = request.user if request else None
        if user and user.is_authenticated:
            validated_data['updated_by'] = user

        # Deteksi mutasi unit, ruangan, jenis, tanggal perolehan & kode aset lama
        unit_lama = instance.unit
        ruangan_lama_nama = instance.lokasi_teks
        kelayakan_lama = instance.status_kelayakan
        jenis_lama = instance.jenis
        bulan_perolehan_lama = instance.bulan_perolehan
        kode_aset_lama = (instance.kode_aset or '').strip()

        explicit_kode = (validated_data.get('kode_aset') or '').strip() if 'kode_aset' in validated_data else None
        if 'kode_aset' in validated_data and not explicit_kode:
            validated_data.pop('kode_aset')
        kode_overridden = bool(explicit_kode and explicit_kode != kode_aset_lama)

        unit_baru = validated_data.get('unit', unit_lama)
        ruangan_baru = validated_data.get('ruangan', instance.ruangan)
        lokasi_teks_baru = validated_data.get('lokasi_teks', instance.lokasi_teks)
        kelayakan_baru = validated_data.get('status_kelayakan', kelayakan_lama)

        with transaction.atomic():
            aset = super().update(instance, validated_data)

            kode_changed, old_kode, new_kode = (
                (False, aset.kode_aset, aset.kode_aset)
                if kode_overridden
                else sync_kode_aset_for_asset_change(
                    aset,
                    jenis_lama=jenis_lama,
                    bulan_perolehan_lama=bulan_perolehan_lama,
                )
            )

            # Catat mutasi jika unit atau ruangan berubah
            if unit_baru != unit_lama or lokasi_teks_baru != ruangan_lama_nama:
                AsetRiwayat.objects.create(
                    aset=aset,
                    aksi='mutasi_ruangan',
                    unit_lama=unit_lama.nama if unit_lama else '',
                    unit_baru=unit_baru.nama if unit_baru else '',
                    ruangan_lama=ruangan_lama_nama,
                    ruangan_baru=lokasi_teks_baru or (ruangan_baru.nama if ruangan_baru else ''),
                    status_kelayakan_lama=kelayakan_lama,
                    status_kelayakan_baru=kelayakan_baru,
                    catatan='Mutasi lokasi aset diperbarui.',
                    dilakukan_oleh=user,
                )

            # Catat kelayakan jika berubah
            if kelayakan_baru != kelayakan_lama:
                AsetRiwayat.objects.create(
                    aset=aset,
                    aksi='perubahan_kelayakan',
                    status_kelayakan_lama=kelayakan_lama,
                    status_kelayakan_baru=kelayakan_baru,
                    catatan='Status kelayakan diubah.',
                    dilakukan_oleh=user,
                )

            # Catat perubahan kode aset otomatis jika tahun perolehan / jenis barang berubah
            if kode_changed:
                AsetRiwayat.objects.create(
                    aset=aset,
                    aksi='update_data',
                    status_kelayakan_lama=kelayakan_lama,
                    status_kelayakan_baru=kelayakan_baru,
                    catatan=f'Kode aset otomatis diperbarui dari {old_kode} menjadi {new_kode} karena perubahan tahun perolehan / jenis barang.',
                    dilakukan_oleh=user,
                )

        return aset


class AsetKelayakanUpdateSerializer(serializers.Serializer):
    """
    Serializer khusus untuk update status kelayakan fisik oleh User Unit atau Admin.
    """
    status_kelayakan = serializers.ChoiceField(choices=Aset.STATUS_KELAYAKAN_CHOICES)
    rekomendasi_tindakan = serializers.CharField(required=False, allow_blank=True)
    catatan = serializers.CharField(required=False, allow_blank=True)
    foto = serializers.ImageField(required=False, allow_null=True)

    def validate_foto(self, value):
        return compress_uploaded_aset_image(value)


class AsetVerifikasiFinanceSerializer(serializers.Serializer):
    """Validasi opsional tanggal & nominal perolehan saat Admin Aset memverifikasi aset."""
    bulan_perolehan = serializers.DateField(required=False, allow_null=True)
    harga_perolehan = serializers.DecimalField(
        max_digits=15,
        decimal_places=2,
        required=False,
        allow_null=True,
        min_value=Decimal('0'),
    )

    def to_internal_value(self, data):
        return super().to_internal_value(
            _normalize_nullable_fields(data, ('bulan_perolehan', 'harga_perolehan'))
        )



class AsetPerbaikanLogSerializer(serializers.ModelSerializer):
    status_sebelum_label = serializers.SerializerMethodField()
    status_sesudah_label = serializers.SerializerMethodField()
    dibuat_oleh_nama = serializers.SerializerMethodField()
    foto = serializers.SerializerMethodField()

    class Meta:
        model = AsetPerbaikanLog
        fields = [
            'id', 'perbaikan', 'status_sebelum', 'status_sebelum_label',
            'status_sesudah', 'status_sesudah_label',
            'tindakan', 'teknisi', 'estimasi_biaya', 'biaya_riil',
            'kondisi_setelah_perbaikan', 'tindak_lanjut_berikutnya',
            'foto', 'dibuat_oleh', 'dibuat_oleh_nama', 'created_at'
        ]

    def get_status_sebelum_label(self, obj):
        choices = dict(AsetPerbaikan.STATUS_PERBAIKAN_CHOICES)
        return choices.get(obj.status_sebelum, obj.status_sebelum or '-')

    def get_status_sesudah_label(self, obj):
        choices = dict(AsetPerbaikan.STATUS_PERBAIKAN_CHOICES)
        return choices.get(obj.status_sesudah, obj.status_sesudah or '-')

    def get_dibuat_oleh_nama(self, obj):
        if obj.dibuat_oleh:
            return obj.dibuat_oleh.get_full_name() or obj.dibuat_oleh.username
        return 'Sistem'

    def get_foto(self, obj):
        if obj.foto:
            return clean_media_url(obj.foto.url)
        return None


class AsetPerbaikanSerializer(serializers.ModelSerializer):
    aset_kode = serializers.CharField(source='aset.kode_aset', read_only=True)
    aset_nama = serializers.CharField(source='aset.deskripsi', read_only=True)
    aset_merk = serializers.CharField(source='aset.merk', read_only=True)
    unit_id = serializers.IntegerField(source='aset.unit.id', read_only=True)
    unit_nama = serializers.CharField(source='aset.unit.nama', read_only=True)
    ruangan_nama = serializers.CharField(source='aset.ruangan.nama', read_only=True)
    lokasi_teks = serializers.CharField(source='aset.lokasi_teks', read_only=True)
    status_kelayakan = serializers.CharField(source='aset.status_kelayakan', read_only=True)
    status_kelayakan_label = serializers.CharField(source='aset.get_status_kelayakan_display', read_only=True)

    tingkat_kerusakan_label = serializers.CharField(source='get_tingkat_kerusakan_display', read_only=True)
    status_perbaikan_label = serializers.CharField(source='get_status_perbaikan_display', read_only=True)
    kondisi_setelah_perbaikan_label = serializers.CharField(source='get_kondisi_setelah_perbaikan_display', read_only=True)
    pelapor_nama = serializers.SerializerMethodField()
    log_list = AsetPerbaikanLogSerializer(many=True, read_only=True)

    class Meta:
        model = AsetPerbaikan
        fields = [
            'id', 'nomor_tiket', 'aset', 'aset_kode', 'aset_nama', 'aset_merk',
            'unit_id', 'unit_nama', 'ruangan_nama', 'lokasi_teks',
            'status_kelayakan', 'status_kelayakan_label',
            'tanggal_laporan', 'tanggal_kerusakan', 'rincian_kerusakan',
            'tingkat_kerusakan', 'tingkat_kerusakan_label',
            'status_perbaikan', 'status_perbaikan_label',
            'teknisi', 'hasil_inspeksi', 'estimasi_biaya',
            'tindak_lanjut', 'kondisi_setelah_perbaikan', 'kondisi_setelah_perbaikan_label',
            'tindak_lanjut_berikutnya',
            'foto_kerusakan', 'foto_setelah_perbaikan',
            'biaya_perbaikan',
            'pelapor', 'pelapor_nama', 'tanggal_selesai',
            'log_list',
            'created_at', 'updated_at'
        ]
        read_only_fields = ['nomor_tiket', 'tanggal_laporan', 'created_at', 'updated_at']

    def validate_foto_kerusakan(self, value):
        return compress_uploaded_aset_image(value)

    def validate_foto_setelah_perbaikan(self, value):
        return compress_uploaded_aset_image(value)

    def get_pelapor_nama(self, obj):
        if obj.pelapor:
            return obj.pelapor.get_full_name() or obj.pelapor.username
        return '-'

    def to_representation(self, instance):
        data = super().to_representation(instance)
        for key in ('foto_kerusakan', 'foto_setelah_perbaikan'):
            if data.get(key):
                data[key] = clean_media_url(data[key])
        return data

    def validate(self, data):
        # Ambil status saat ini jika sedang update
        status_lama = self.instance.status_perbaikan if self.instance else 'belum_mulai'
        status_baru = data.get('status_perbaikan', status_lama)
        teknisi = data.get('teknisi', getattr(self.instance, 'teknisi', ''))
        hasil_inspeksi = data.get('hasil_inspeksi', getattr(self.instance, 'hasil_inspeksi', ''))
        tindak_lanjut = data.get('tindak_lanjut', getattr(self.instance, 'tindak_lanjut', ''))
        estimasi_biaya = data.get('estimasi_biaya', getattr(self.instance, 'estimasi_biaya', 0))

        # Validasi perpindahan status:
        # 1. Pindah ke inspeksi: wajib mengisi teknisi
        if status_baru == 'inspeksi' and not (teknisi and teknisi.strip()):
            raise serializers.ValidationError({
                'teknisi': 'Untuk memindahkan status ke "Inspeksi / Penugasan Teknisi", wajib mengisi nama Teknisi.'
            })

        # 2. Pindah ke dalam_proses: wajib mengisi hasil inspeksi, tindak lanjut, dan estimasi biaya
        if status_baru == 'dalam_proses':
            errors = {}
            if not (hasil_inspeksi and hasil_inspeksi.strip()):
                errors['hasil_inspeksi'] = 'Wajib mengisi hasil inspeksi teknisi untuk memulai proses perbaikan.'
            if not (tindak_lanjut and tindak_lanjut.strip()):
                errors['tindak_lanjut'] = 'Wajib mengisi rencana tindak lanjut servis untuk memulai proses perbaikan.'
            if estimasi_biaya is None or Decimal(str(estimasi_biaya)) < 0:
                errors['estimasi_biaya'] = 'Wajib mencantumkan estimasi biaya perbaikan (bisa Rp 0 jika tanpa biaya/garansi).'
            if errors:
                raise serializers.ValidationError(errors)

        # 3. Jika selesai dengan kondisi masih_bermasalah, wajib ada tindak lanjut berikutnya
        kondisi = data.get('kondisi_setelah_perbaikan', getattr(self.instance, 'kondisi_setelah_perbaikan', None))
        tindak_lanjut_berikutnya = data.get('tindak_lanjut_berikutnya', getattr(self.instance, 'tindak_lanjut_berikutnya', ''))
        if kondisi == 'masih_bermasalah' and not (tindak_lanjut_berikutnya and tindak_lanjut_berikutnya.strip()):
            raise serializers.ValidationError({
                'tindak_lanjut_berikutnya': 'Wajib mengisi tindak lanjut berikutnya jika kondisi setelah perbaikan masih bermasalah.'
            })
        return data


class AsetPerbaikanFinishSerializer(serializers.Serializer):
    """
    Serializer khusus saat menyelesaikan perbaikan (Finish Pop-up):
    - Kondisi setelah perbaikan (normal vs masih bermasalah)
    - Update penetapan status kelayakan fisik (Grade A-E)
    - Biaya perbaikan riil
    - Tindak lanjut berikutnya (jika masih bermasalah)
    - Foto bukti & tanggal selesai
    """
    kondisi_setelah_perbaikan = serializers.ChoiceField(
        choices=AsetPerbaikan.KONDISI_SETELAH_CHOICES,
        required=False,
        default='berfungsi_normal',
    )
    kondisi_ringkas = serializers.CharField(required=False, allow_blank=True)
    status_kelayakan_baru = serializers.ChoiceField(choices=Aset.STATUS_KELAYAKAN_CHOICES)
    biaya_riil = serializers.DecimalField(max_digits=15, decimal_places=2, min_value=Decimal('0'))
    tindak_lanjut_berikutnya = serializers.CharField(required=False, allow_blank=True)
    catatan_penutupan = serializers.CharField(required=False, allow_blank=True)
    tanggal_selesai = serializers.DateField(required=False, allow_null=True)
    foto_setelah_perbaikan = serializers.ImageField(required=False, allow_null=True)

    def validate_foto_setelah_perbaikan(self, value):
        return compress_uploaded_aset_image(value)

    def validate(self, data):
        if not data.get('kondisi_setelah_perbaikan'):
            data['kondisi_setelah_perbaikan'] = 'berfungsi_normal'
        return data


class AsetPengaturanSerializer(serializers.ModelSerializer):
    updated_by_nama = serializers.SerializerMethodField()

    class Meta:
        model = AsetPengaturan
        fields = ['id', 'izinkan_pendaftaran_unit', 'updated_by', 'updated_by_nama', 'updated_at']
        read_only_fields = ['id', 'updated_by', 'updated_by_nama', 'updated_at']

    def get_updated_by_nama(self, obj):
        return _display_user_name(obj.updated_by)


class AsetTeknisiSerializer(serializers.ModelSerializer):
    kategori_label = serializers.CharField(source='get_kategori_display', read_only=True)
    user_username = serializers.CharField(source='user.username', read_only=True, default=None)

    class Meta:
        model = AsetTeknisi
        fields = ['id', 'nama', 'kategori', 'kategori_label', 'user', 'user_username', 'is_active', 'created_at', 'updated_at']
        read_only_fields = ['id', 'created_at', 'updated_at']


ALLOWED_DOKUMEN_EXTS = {'pdf', 'jpg', 'jpeg', 'png', 'webp', 'doc', 'docx', 'xls', 'xlsx'}
MAX_DOKUMEN_BYTES = 10 * 1024 * 1024


def _validate_aset_attachment(file_obj):
    if not file_obj:
        return file_obj
    ext = os.path.splitext(getattr(file_obj, 'name', '') or '')[1].lstrip('.').lower()
    if ext not in ALLOWED_DOKUMEN_EXTS:
        raise serializers.ValidationError(
            f'Format file ".{ext or "?"}" tidak didukung. Gunakan PDF, gambar (JPG/PNG/WEBP), Word, atau Excel.'
        )
    if ext in {'jpg', 'jpeg', 'png', 'webp'}:
        file_obj = compress_uploaded_aset_image(file_obj)
    if getattr(file_obj, 'size', 0) > MAX_DOKUMEN_BYTES:
        raise serializers.ValidationError('Ukuran file maksimal 10 MB.')
    return file_obj


class AsetDokumenSerializer(serializers.ModelSerializer):
    aset_kode = serializers.CharField(source='aset.kode_aset', read_only=True)
    aset_nama = serializers.CharField(source='aset.deskripsi', read_only=True)
    kategori_label = serializers.CharField(source='get_kategori_display', read_only=True)
    diunggah_oleh_nama = serializers.SerializerMethodField()
    file_name = serializers.SerializerMethodField()
    tanggal_dokumen = serializers.DateField(required=False, allow_null=True)
    tanggal_berlaku_sampai = serializers.DateField(required=False, allow_null=True)

    class Meta:
        model = AsetDokumen
        fields = [
            'id', 'aset', 'aset_kode', 'aset_nama',
            'kategori', 'kategori_label', 'judul', 'nomor_dokumen',
            'tanggal_dokumen', 'tanggal_berlaku_sampai',
            'file', 'file_name', 'catatan',
            'diunggah_oleh', 'diunggah_oleh_nama', 'created_at',
        ]
        read_only_fields = ['id', 'diunggah_oleh', 'diunggah_oleh_nama', 'created_at']

    def to_internal_value(self, data):
        return super().to_internal_value(
            _normalize_nullable_fields(data, ('tanggal_dokumen', 'tanggal_berlaku_sampai'))
        )

    def get_diunggah_oleh_nama(self, obj):
        return _display_user_name(obj.diunggah_oleh)

    def get_file_name(self, obj):
        if obj.file and obj.file.name:
            return os.path.basename(obj.file.name)
        return ''

    def validate_file(self, value):
        return _validate_aset_attachment(value)

    def validate(self, data):
        tgl_dok = data.get('tanggal_dokumen', getattr(self.instance, 'tanggal_dokumen', None) if self.instance else None)
        tgl_exp = data.get('tanggal_berlaku_sampai', getattr(self.instance, 'tanggal_berlaku_sampai', None) if self.instance else None)
        if tgl_dok and tgl_exp and tgl_exp < tgl_dok:
            raise serializers.ValidationError({
                'tanggal_berlaku_sampai': 'Tanggal berlaku sampai tidak boleh lebih awal dari tanggal dokumen.'
            })
        return data

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if data.get('file'):
            data['file'] = clean_media_url(data['file'])
        return data


class AsetPemeliharaanSerializer(serializers.ModelSerializer):
    aset_kode = serializers.CharField(source='aset.kode_aset', read_only=True)
    aset_nama = serializers.CharField(source='aset.deskripsi', read_only=True)
    aset_unit_nama = serializers.CharField(source='aset.unit.nama', read_only=True)
    aset_ruangan_nama = serializers.SerializerMethodField()
    jenis_kegiatan_label = serializers.CharField(source='get_jenis_kegiatan_display', read_only=True)
    status_label = serializers.CharField(source='get_status_display', read_only=True)
    hasil_label = serializers.CharField(source='get_hasil_display', read_only=True)
    dibuat_oleh_nama = serializers.SerializerMethodField()
    diselesaikan_oleh_nama = serializers.SerializerMethodField()
    status_jatuh_tempo = serializers.SerializerMethodField()
    sisa_hari = serializers.SerializerMethodField()
    tanggal_pelaksanaan = serializers.DateField(required=False, allow_null=True)
    tanggal_berikutnya = serializers.DateField(required=False, allow_null=True)

    class Meta:
        model = AsetPemeliharaan
        fields = [
            'id', 'aset', 'aset_kode', 'aset_nama', 'aset_unit_nama', 'aset_ruangan_nama',
            'nomor_jadwal', 'jenis_kegiatan', 'jenis_kegiatan_label', 'judul',
            'interval_bulan', 'tanggal_jadwal', 'tanggal_pelaksanaan', 'tanggal_berikutnya',
            'status', 'status_label', 'hasil', 'hasil_label',
            'pelaksana', 'nomor_sertifikat', 'biaya', 'catatan', 'lampiran',
            'status_jatuh_tempo', 'sisa_hari',
            'dibuat_oleh', 'dibuat_oleh_nama', 'diselesaikan_oleh', 'diselesaikan_oleh_nama',
            'created_at', 'updated_at',
        ]
        read_only_fields = [
            'id', 'nomor_jadwal', 'dibuat_oleh', 'dibuat_oleh_nama',
            'diselesaikan_oleh', 'diselesaikan_oleh_nama', 'created_at', 'updated_at',
        ]

    def to_internal_value(self, data):
        return super().to_internal_value(
            _normalize_nullable_fields(data, ('tanggal_pelaksanaan', 'tanggal_berikutnya', 'biaya'))
        )

    def get_aset_ruangan_nama(self, obj):
        if obj.aset.ruangan:
            return obj.aset.ruangan.nama
        return obj.aset.lokasi_teks or ''

    def get_dibuat_oleh_nama(self, obj):
        return _display_user_name(obj.dibuat_oleh)

    def get_diselesaikan_oleh_nama(self, obj):
        return _display_user_name(obj.diselesaikan_oleh)

    def get_sisa_hari(self, obj):
        if not obj.tanggal_jadwal or obj.status in ('selesai', 'dibatalkan'):
            return None
        return (obj.tanggal_jadwal - timezone.now().date()).days

    def get_status_jatuh_tempo(self, obj):
        if obj.status == 'selesai':
            return 'selesai'
        if obj.status == 'dibatalkan':
            return 'dibatalkan'
        if not obj.tanggal_jadwal:
            return 'terjadwal'
        diff = (obj.tanggal_jadwal - timezone.now().date()).days
        if diff < 0:
            return 'terlambat'
        if diff <= 30:
            return 'segera'
        return 'terjadwal'

    def validate_lampiran(self, value):
        return _validate_aset_attachment(value)

    def validate(self, data):
        aset_obj = data.get('aset', getattr(self.instance, 'aset', None))
        if self.instance is None and aset_obj and aset_obj.status_verifikasi != 'terverifikasi':
            raise serializers.ValidationError({
                'aset': 'Aset harus terverifikasi terlebih dahulu sebelum dijadwalkan pemeliharaan / kalibrasi.'
            })
        if data.get('biaya') is None:
            data['biaya'] = Decimal('0')
        elif Decimal(str(data['biaya'])) < 0:
            raise serializers.ValidationError({'biaya': 'Biaya tidak boleh bernilai negatif.'})
        return data

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get('request')
        user = request.user if request else None
        if not is_financial_viewer(user):
            data['biaya'] = None
        if data.get('lampiran'):
            data['lampiran'] = clean_media_url(data['lampiran'])
        return data


class AsetPemeliharaanSelesaiSerializer(serializers.Serializer):
    tanggal_pelaksanaan = serializers.DateField(required=False, allow_null=True)
    hasil = serializers.ChoiceField(choices=AsetPemeliharaan.HASIL_CHOICES)
    pelaksana = serializers.CharField(required=False, allow_blank=True, default='')
    nomor_sertifikat = serializers.CharField(required=False, allow_blank=True, default='')
    biaya = serializers.DecimalField(max_digits=15, decimal_places=2, required=False, allow_null=True, min_value=Decimal('0'))
    catatan = serializers.CharField(required=False, allow_blank=True, default='')
    lampiran = serializers.FileField(required=False, allow_null=True)
    buat_jadwal_berikutnya = serializers.BooleanField(required=False, default=True)
    simpan_ke_dokumen = serializers.BooleanField(required=False, default=True)

    def to_internal_value(self, data):
        return super().to_internal_value(
            _normalize_nullable_fields(data, ('tanggal_pelaksanaan', 'biaya'))
        )

    def validate_lampiran(self, value):
        return _validate_aset_attachment(value)


class AsetMutasiSerializer(serializers.ModelSerializer):
    aset_kode = serializers.CharField(source='aset.kode_aset', read_only=True)
    aset_nama = serializers.CharField(source='aset.deskripsi', read_only=True)
    aset_merk = serializers.CharField(source='aset.merk', read_only=True)
    aset_spesifikasi = serializers.CharField(source='aset.spesifikasi', read_only=True)
    aset_nomor_seri = serializers.CharField(source='aset.nomor_seri', read_only=True)
    unit_asal_nama = serializers.CharField(source='unit_asal.nama', read_only=True)
    ruangan_asal_nama = serializers.CharField(source='ruangan_asal.nama', read_only=True, default=None)
    unit_tujuan_nama = serializers.CharField(source='unit_tujuan.nama', read_only=True)
    ruangan_tujuan_nama = serializers.CharField(source='ruangan_tujuan.nama', read_only=True, default=None)
    status_label = serializers.CharField(source='get_status_display', read_only=True)
    kondisi_saat_mutasi_label = serializers.CharField(source='get_kondisi_saat_mutasi_display', read_only=True)
    kondisi_saat_mutasi_pedoman = serializers.SerializerMethodField()
    diajukan_oleh_nama = serializers.SerializerMethodField()
    disetujui_oleh_nama = serializers.SerializerMethodField()
    diserahkan_oleh_nama = serializers.SerializerMethodField()
    ruangan_tujuan = serializers.PrimaryKeyRelatedField(
        queryset=AsetRuangan.objects.all(),
        required=False,
        allow_null=True,
    )

    class Meta:
        model = AsetMutasi
        fields = [
            'id', 'nomor_mutasi', 'aset', 'aset_kode', 'aset_nama', 'aset_merk', 'aset_spesifikasi', 'aset_nomor_seri',
            'unit_asal', 'unit_asal_nama', 'ruangan_asal', 'ruangan_asal_nama', 'lokasi_asal',
            'unit_tujuan', 'unit_tujuan_nama', 'ruangan_tujuan', 'ruangan_tujuan_nama', 'lokasi_tujuan',
            'tanggal_pengajuan', 'tanggal_serah_terima', 'alasan_mutasi',
            'penanggung_jawab_asal', 'penanggung_jawab_tujuan',
            'kondisi_saat_mutasi', 'kondisi_saat_mutasi_label', 'kondisi_saat_mutasi_pedoman',
            'status', 'status_label', 'catatan_persetujuan', 'foto_serah_terima',
            'diajukan_oleh', 'diajukan_oleh_nama', 'disetujui_oleh', 'disetujui_oleh_nama', 'disetujui_at',
            'diserahkan_oleh', 'diserahkan_oleh_nama', 'created_at', 'updated_at',
        ]
        read_only_fields = [
            'id', 'nomor_mutasi', 'unit_asal', 'ruangan_asal', 'lokasi_asal',
            'tanggal_serah_terima', 'kondisi_saat_mutasi', 'status', 'catatan_persetujuan',
            'diajukan_oleh', 'disetujui_oleh', 'disetujui_at', 'diserahkan_oleh',
            'created_at', 'updated_at',
        ]

    def to_internal_value(self, data):
        return super().to_internal_value(
            _normalize_nullable_fields(data, ('ruangan_tujuan', 'tanggal_pengajuan'))
        )

    def validate_foto_serah_terima(self, value):
        return compress_uploaded_aset_image(value)

    def get_kondisi_saat_mutasi_pedoman(self, obj):
        return map_kelayakan_to_kondisi_pedoman(obj.kondisi_saat_mutasi)

    def get_diajukan_oleh_nama(self, obj):
        return _display_user_name(obj.diajukan_oleh)

    def get_disetujui_oleh_nama(self, obj):
        return _display_user_name(obj.disetujui_oleh)

    def get_diserahkan_oleh_nama(self, obj):
        return _display_user_name(obj.diserahkan_oleh)

    def validate(self, data):
        aset_obj = data.get('aset', getattr(self.instance, 'aset', None))
        unit_tujuan = data.get('unit_tujuan', getattr(self.instance, 'unit_tujuan', None))
        ruangan_tujuan = data.get('ruangan_tujuan', getattr(self.instance, 'ruangan_tujuan', None))
        lokasi_tujuan = (data.get('lokasi_tujuan') if 'lokasi_tujuan' in data else getattr(self.instance, 'lokasi_tujuan', '')) or ''

        if self.instance is None and aset_obj:
            if aset_obj.status_verifikasi != 'terverifikasi':
                raise serializers.ValidationError({'aset': 'Aset harus terverifikasi sebelum diajukan mutasi.'})
            if aset_obj.status_aset in ('dipinjamkan', 'afkir', 'hilang', 'dijual'):
                raise serializers.ValidationError({'aset': f'Aset berstatus "{aset_obj.get_status_aset_display()}" tidak dapat dimutasi.'})
            if AsetMutasi.objects.filter(aset=aset_obj, status__in=('menunggu_verifikasi', 'disetujui')).exists():
                raise serializers.ValidationError({'aset': 'Aset ini masih memiliki pengajuan mutasi yang sedang diproses.'})

        if self.instance is None and aset_obj and unit_tujuan:
            same_unit = unit_tujuan.id == aset_obj.unit_id
            same_room = (ruangan_tujuan.id if ruangan_tujuan else None) == aset_obj.ruangan_id
            same_text = lokasi_tujuan.strip() == (aset_obj.lokasi_teks or '').strip()
            if same_unit and same_room and same_text:
                raise serializers.ValidationError({'unit_tujuan': 'Tujuan mutasi tidak boleh identik dengan unit dan ruangan aset saat ini.'})

        return data

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if data.get('foto_serah_terima'):
            data['foto_serah_terima'] = clean_media_url(data['foto_serah_terima'])
        return data


class AsetPeminjamanSerializer(serializers.ModelSerializer):
    aset_kode = serializers.CharField(source='aset.kode_aset', read_only=True)
    aset_nama = serializers.CharField(source='aset.deskripsi', read_only=True)
    aset_merk = serializers.CharField(source='aset.merk', read_only=True)
    aset_spesifikasi = serializers.CharField(source='aset.spesifikasi', read_only=True)
    aset_nomor_seri = serializers.CharField(source='aset.nomor_seri', read_only=True)
    unit_pemilik_nama = serializers.CharField(source='unit_pemilik.nama', read_only=True)
    unit_peminjam_nama = serializers.CharField(source='unit_peminjam.nama', read_only=True, default=None)
    peminjam_tipe_label = serializers.CharField(source='get_peminjam_tipe_display', read_only=True)
    status_label = serializers.CharField(source='get_status_display', read_only=True)
    kondisi_pinjam_label = serializers.CharField(source='get_kondisi_pinjam_display', read_only=True)
    kondisi_pinjam_pedoman = serializers.SerializerMethodField()
    kondisi_kembali_label = serializers.CharField(source='get_kondisi_kembali_display', read_only=True)
    kondisi_kembali_pedoman = serializers.SerializerMethodField()
    diajukan_oleh_nama = serializers.SerializerMethodField()
    disetujui_oleh_nama = serializers.SerializerMethodField()
    dikembalikan_oleh_nama = serializers.SerializerMethodField()
    status_tempo = serializers.SerializerMethodField()
    sisa_hari = serializers.SerializerMethodField()

    class Meta:
        model = AsetPeminjaman
        fields = [
            'id', 'nomor_peminjaman', 'aset', 'aset_kode', 'aset_nama', 'aset_merk', 'aset_spesifikasi', 'aset_nomor_seri',
            'unit_pemilik', 'unit_pemilik_nama', 'peminjam_tipe', 'peminjam_tipe_label',
            'unit_peminjam', 'unit_peminjam_nama', 'nama_peminjam', 'kontak_peminjam', 'keperluan',
            'tanggal_pinjam', 'tanggal_rencana_kembali', 'tanggal_kembali_aktual',
            'kondisi_pinjam', 'kondisi_pinjam_label', 'kondisi_pinjam_pedoman',
            'kondisi_kembali', 'kondisi_kembali_label', 'kondisi_kembali_pedoman',
            'status', 'status_label', 'catatan_persetujuan', 'catatan_kembali',
            'foto_pinjam', 'foto_kembali', 'status_tempo', 'sisa_hari',
            'diajukan_oleh', 'diajukan_oleh_nama', 'disetujui_oleh', 'disetujui_oleh_nama', 'disetujui_at',
            'dikembalikan_oleh', 'dikembalikan_oleh_nama', 'created_at', 'updated_at',
        ]
        read_only_fields = [
            'id', 'nomor_peminjaman', 'unit_pemilik', 'tanggal_kembali_aktual',
            'kondisi_pinjam', 'kondisi_kembali', 'status', 'catatan_persetujuan', 'catatan_kembali',
            'diajukan_oleh', 'disetujui_oleh', 'disetujui_at', 'dikembalikan_oleh',
            'created_at', 'updated_at',
        ]

    def to_internal_value(self, data):
        return super().to_internal_value(
            _normalize_nullable_fields(data, ('unit_peminjam', 'tanggal_pinjam'))
        )

    def validate_foto_pinjam(self, value):
        return compress_uploaded_aset_image(value)

    def validate_foto_kembali(self, value):
        return compress_uploaded_aset_image(value)

    def get_kondisi_pinjam_pedoman(self, obj):
        return map_kelayakan_to_kondisi_pedoman(obj.kondisi_pinjam)

    def get_kondisi_kembali_pedoman(self, obj):
        return map_kelayakan_to_kondisi_pedoman(obj.kondisi_kembali) if obj.kondisi_kembali else ''

    def get_diajukan_oleh_nama(self, obj):
        return _display_user_name(obj.diajukan_oleh)

    def get_disetujui_oleh_nama(self, obj):
        return _display_user_name(obj.disetujui_oleh)

    def get_dikembalikan_oleh_nama(self, obj):
        return _display_user_name(obj.dikembalikan_oleh)

    def get_sisa_hari(self, obj):
        if obj.status != 'dipinjam' or not obj.tanggal_rencana_kembali:
            return None
        return (obj.tanggal_rencana_kembali - timezone.now().date()).days

    def get_status_tempo(self, obj):
        if obj.status in ('dikembalikan', 'ditolak', 'dibatalkan'):
            return 'selesai'
        if obj.status == 'menunggu_persetujuan':
            return 'menunggu'
        if not obj.tanggal_rencana_kembali:
            return 'dipinjam'
        diff = (obj.tanggal_rencana_kembali - timezone.now().date()).days
        if diff < 0:
            return 'terlambat'
        if diff <= 3:
            return 'segera'
        return 'dipinjam'

    def validate(self, data):
        aset_obj = data.get('aset', getattr(self.instance, 'aset', None))
        if self.instance is None and aset_obj:
            if aset_obj.status_verifikasi != 'terverifikasi':
                raise serializers.ValidationError({'aset': 'Aset harus terverifikasi sebelum dipinjam.'})
            if aset_obj.status_aset != 'aktif':
                raise serializers.ValidationError({'aset': f'Hanya aset berstatus Aktif yang dapat dipinjam (saat ini: {aset_obj.get_status_aset_display()}).'})
            if AsetPeminjaman.objects.filter(aset=aset_obj, status__in=('menunggu_persetujuan', 'dipinjam')).exists():
                raise serializers.ValidationError({'aset': 'Aset ini masih memiliki pengajuan atau peminjaman aktif.'})

        tgl_pinjam = data.get('tanggal_pinjam') or getattr(self.instance, 'tanggal_pinjam', None) or timezone.now().date()
        tgl_kembali = data.get('tanggal_rencana_kembali', getattr(self.instance, 'tanggal_rencana_kembali', None))
        if tgl_pinjam and tgl_kembali and tgl_kembali < tgl_pinjam:
            raise serializers.ValidationError({'tanggal_rencana_kembali': 'Tanggal rencana kembali tidak boleh lebih awal dari tanggal pinjam.'})

        tipe = data.get('peminjam_tipe', getattr(self.instance, 'peminjam_tipe', 'internal'))
        unit_peminjam = data.get('unit_peminjam', getattr(self.instance, 'unit_peminjam', None))
        if tipe == 'internal' and not unit_peminjam:
            raise serializers.ValidationError({'unit_peminjam': 'Unit peminjam wajib dipilih untuk peminjaman internal.'})
        if tipe == 'eksternal':
            data['unit_peminjam'] = None

        return data

    def to_representation(self, instance):
        data = super().to_representation(instance)
        for k in ('foto_pinjam', 'foto_kembali'):
            if data.get(k):
                data[k] = clean_media_url(data[k])
        return data


class AsetPeminjamanKembaliSerializer(serializers.Serializer):
    tanggal_kembali_aktual = serializers.DateField(required=False, allow_null=True)
    kondisi_kembali = serializers.ChoiceField(choices=Aset.STATUS_KELAYAKAN_CHOICES)
    catatan_kembali = serializers.CharField(required=False, allow_blank=True, default='')
    foto_kembali = serializers.FileField(required=False, allow_null=True)

    def to_internal_value(self, data):
        return super().to_internal_value(
            _normalize_nullable_fields(data, ('tanggal_kembali_aktual',))
        )

    def validate_foto_kembali(self, value):
        file_obj = _validate_aset_attachment(value)
        return compress_uploaded_aset_image(file_obj)


class AsetPenghapusanSerializer(serializers.ModelSerializer):
    aset_kode = serializers.CharField(source='aset.kode_aset', read_only=True)
    aset_nama = serializers.CharField(source='aset.deskripsi', read_only=True)
    aset_merk = serializers.CharField(source='aset.merk', read_only=True)
    aset_spesifikasi = serializers.CharField(source='aset.spesifikasi', read_only=True)
    aset_nomor_seri = serializers.CharField(source='aset.nomor_seri', read_only=True)
    aset_unit_id = serializers.IntegerField(source='aset.unit_id', read_only=True)
    aset_unit_nama = serializers.CharField(source='aset.unit.nama', read_only=True, default=None)
    aset_lokasi = serializers.SerializerMethodField()
    aset_kategori_kode = serializers.CharField(source='aset.jenis.kategori.kode', read_only=True, default=None)
    aset_kategori_nama = serializers.CharField(source='aset.jenis.kategori.nama', read_only=True, default=None)

    alasan_label = serializers.CharField(source='get_alasan_display', read_only=True)
    metode_label = serializers.CharField(source='get_metode_penghapusan_display', read_only=True)
    status_label = serializers.CharField(source='get_status_display', read_only=True)
    kondisi_saat_usulan_label = serializers.CharField(source='get_kondisi_saat_usulan_display', read_only=True)
    kondisi_saat_usulan_pedoman = serializers.SerializerMethodField()

    diajukan_oleh_nama = serializers.SerializerMethodField()
    dinilai_oleh_nama = serializers.SerializerMethodField()
    disetujui_oleh_nama = serializers.SerializerMethodField()
    dieksekusi_oleh_nama = serializers.SerializerMethodField()

    class Meta:
        model = AsetPenghapusan
        fields = [
            'id', 'nomor_penghapusan', 'aset',
            'aset_kode', 'aset_nama', 'aset_merk', 'aset_spesifikasi', 'aset_nomor_seri',
            'aset_unit_id', 'aset_unit_nama', 'aset_lokasi',
            'aset_kategori_kode', 'aset_kategori_nama',
            'tanggal_usulan', 'alasan', 'alasan_label', 'uraian_alasan',
            'metode_penghapusan', 'metode_label', 'perlu_limbah_b3',
            'kondisi_saat_usulan', 'kondisi_saat_usulan_label', 'kondisi_saat_usulan_pedoman',
            'harga_perolehan_snapshot', 'akumulasi_penyusutan_snapshot', 'nilai_buku_snapshot',
            'tim_penilai', 'tanggal_penilaian', 'nilai_taksiran', 'catatan_penilaian', 'catatan_limbah_b3',
            'nomor_sk_persetujuan', 'nama_penyetuju', 'tanggal_persetujuan', 'catatan_persetujuan',
            'tanggal_pelaksanaan', 'pelaksana_penghapusan', 'nomor_manifest_b3',
            'nilai_hasil_pelepasan', 'catatan_pelaksanaan', 'dokumen_bukti',
            'status', 'status_label',
            'diajukan_oleh', 'diajukan_oleh_nama',
            'dinilai_oleh', 'dinilai_oleh_nama',
            'disetujui_oleh', 'disetujui_oleh_nama',
            'dieksekusi_oleh', 'dieksekusi_oleh_nama',
            'created_at', 'updated_at',
        ]
        read_only_fields = [
            'id', 'nomor_penghapusan', 'kondisi_saat_usulan',
            'harga_perolehan_snapshot', 'akumulasi_penyusutan_snapshot', 'nilai_buku_snapshot',
            'tim_penilai', 'tanggal_penilaian', 'nilai_taksiran', 'catatan_penilaian', 'catatan_limbah_b3',
            'nomor_sk_persetujuan', 'nama_penyetuju', 'tanggal_persetujuan', 'catatan_persetujuan',
            'tanggal_pelaksanaan', 'pelaksana_penghapusan', 'nomor_manifest_b3',
            'nilai_hasil_pelepasan', 'catatan_pelaksanaan', 'dokumen_bukti',
            'status', 'diajukan_oleh', 'dinilai_oleh', 'disetujui_oleh', 'dieksekusi_oleh',
            'created_at', 'updated_at',
        ]

    def to_internal_value(self, data):
        return super().to_internal_value(
            _normalize_nullable_fields(data, ('tanggal_usulan',))
        )

    def get_aset_lokasi(self, obj):
        a = obj.aset
        return a.ruangan.nama if a.ruangan else (a.lokasi_teks or '')

    def get_kondisi_saat_usulan_pedoman(self, obj):
        return map_kelayakan_to_kondisi_pedoman(obj.kondisi_saat_usulan)

    def get_diajukan_oleh_nama(self, obj):
        return _display_user_name(obj.diajukan_oleh)

    def get_dinilai_oleh_nama(self, obj):
        return _display_user_name(obj.dinilai_oleh)

    def get_disetujui_oleh_nama(self, obj):
        return _display_user_name(obj.disetujui_oleh)

    def get_dieksekusi_oleh_nama(self, obj):
        return _display_user_name(obj.dieksekusi_oleh)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get('request')
        user = getattr(request, 'user', None)
        if not is_financial_viewer(user):
            for field in (
                'harga_perolehan_snapshot',
                'akumulasi_penyusutan_snapshot',
                'nilai_buku_snapshot',
                'nilai_taksiran',
                'nilai_hasil_pelepasan',
            ):
                data[field] = None
        return data

    def validate(self, data):
        aset_obj = data.get('aset', getattr(self.instance, 'aset', None))
        if self.instance is None and aset_obj:
            if aset_obj.status_verifikasi != 'terverifikasi':
                raise serializers.ValidationError({'aset': 'Aset harus terverifikasi sebelum diusulkan untuk penghapusan.'})
            if aset_obj.status_aset in ('afkir', 'dijual'):
                raise serializers.ValidationError({'aset': f'Aset berstatus "{aset_obj.get_status_aset_display()}" sudah dihapuskan/dilepas.'})
            if aset_obj.status_aset == 'dipinjamkan' or AsetPeminjaman.objects.filter(aset=aset_obj, status='dipinjam').exists():
                raise serializers.ValidationError({'aset': 'Aset yang sedang dipinjamkan harus dikembalikan terlebih dahulu sebelum diusulkan hapus.'})
            if AsetPenghapusan.objects.filter(
                aset=aset_obj,
                status__in=('menunggu_penilaian', 'dinilai_tim', 'disetujui_direktur'),
            ).exists():
                raise serializers.ValidationError({'aset': 'Aset ini sudah memiliki usulan penghapusan yang sedang diproses.'})
        return data


class AsetPenghapusanNilaiSerializer(serializers.Serializer):
    tim_penilai = serializers.CharField(required=False, allow_blank=True, default='')
    tanggal_penilaian = serializers.DateField(required=False, allow_null=True)
    metode_penghapusan = serializers.ChoiceField(choices=AsetPenghapusan.METODE_CHOICES, required=False)
    perlu_limbah_b3 = serializers.BooleanField(required=False)
    nilai_taksiran = serializers.DecimalField(
        max_digits=15, decimal_places=2, required=False, allow_null=True, min_value=Decimal('0')
    )
    catatan_penilaian = serializers.CharField(required=False, allow_blank=True, default='')
    catatan_limbah_b3 = serializers.CharField(required=False, allow_blank=True, default='')

    def to_internal_value(self, data):
        return super().to_internal_value(
            _normalize_nullable_fields(data, ('tanggal_penilaian', 'nilai_taksiran'))
        )

    def validate(self, data):
        existing = self.context.get('penghapusan')
        metode = data.get('metode_penghapusan') or (existing.metode_penghapusan if existing else '')
        if 'perlu_limbah_b3' in data:
            is_b3 = bool(data['perlu_limbah_b3']) or metode == 'limbah_b3'
        else:
            is_b3 = bool(existing and existing.perlu_limbah_b3) or metode == 'limbah_b3'
        catatan_b3 = (data.get('catatan_limbah_b3') or '').strip()
        if is_b3 and not catatan_b3:
            raise serializers.ValidationError({
                'catatan_limbah_b3': 'Catatan penanganan limbah B3 / keselamatan wajib diisi jika memerlukan prosedur B3.'
            })
        return data


class AsetPenghapusanSetujuiSerializer(serializers.Serializer):
    nomor_sk_persetujuan = serializers.CharField(required=False, allow_blank=True, default='')
    nama_penyetuju = serializers.CharField(required=False, allow_blank=True, default='')
    tanggal_persetujuan = serializers.DateField(required=False, allow_null=True)
    catatan_persetujuan = serializers.CharField(required=False, allow_blank=True, default='')

    def to_internal_value(self, data):
        return super().to_internal_value(
            _normalize_nullable_fields(data, ('tanggal_persetujuan',))
        )


class AsetPenghapusanEksekusiSerializer(serializers.Serializer):
    tanggal_pelaksanaan = serializers.DateField(required=False, allow_null=True)
    pelaksana_penghapusan = serializers.CharField(required=False, allow_blank=True, default='')
    nomor_manifest_b3 = serializers.CharField(required=False, allow_blank=True, default='')
    nilai_hasil_pelepasan = serializers.DecimalField(
        max_digits=15, decimal_places=2, required=False, allow_null=True, min_value=Decimal('0')
    )
    catatan_pelaksanaan = serializers.CharField(required=False, allow_blank=True, default='')
    dokumen_bukti = serializers.FileField(required=False, allow_null=True)
    simpan_ke_dokumen = serializers.BooleanField(required=False, default=True)

    def to_internal_value(self, data):
        return super().to_internal_value(
            _normalize_nullable_fields(data, ('tanggal_pelaksanaan', 'nilai_hasil_pelepasan'))
        )

    def validate_dokumen_bukti(self, value):
        return _validate_aset_attachment(value)


