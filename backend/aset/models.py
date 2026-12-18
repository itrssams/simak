import re
import secrets
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.conf import settings
from django.utils import timezone


QR_TOKEN_ALPHABET = '0123456789abcdefghjkmnpqrstvwxyz'


def generate_aset_qr_token(length=12):
    """Hasilkan token QR acak pendek tanpa karakter ambigu agar stiker kecil tetap mudah di-scan."""
    return ''.join(secrets.choice(QR_TOKEN_ALPHABET) for _ in range(length))


def _sanitize_kode_for_filename(raw_kode, fallback='aset'):
    kode = (raw_kode or '').strip()
    if not kode:
        return fallback
    return kode.replace('.', '_').replace('-', '_')


def foto_aset_path(instance, filename):
    kode = _sanitize_kode_for_filename(getattr(instance, 'kode_aset', ''), fallback='draft')
    ext = filename.split('.')[-1] if '.' in filename else 'jpg'
    return f'aset/foto/{kode}_{timezone.now().strftime("%Y%m%d%H%M%S")}.{ext}'


def foto_riwayat_path(instance, filename):
    ext = filename.split('.')[-1] if '.' in filename else 'jpg'
    return f'aset/riwayat/{timezone.now().strftime("%Y%m")}_{timezone.now().strftime("%Y%m%d%H%M%S")}.{ext}'


def foto_perbaikan_path(instance, filename):
    ext = filename.split('.')[-1] if '.' in filename else 'jpg'
    kode = _sanitize_kode_for_filename(
        instance.aset.kode_aset if getattr(instance, 'aset', None) else '',
        fallback='pbk',
    )
    return f'aset/perbaikan/{kode}_{timezone.now().strftime("%Y%m%d%H%M%S")}.{ext}'


def dokumen_aset_path(instance, filename):
    ext = filename.split('.')[-1] if '.' in filename else 'pdf'
    kode = _sanitize_kode_for_filename(
        instance.aset.kode_aset if getattr(instance, 'aset', None) else '',
        fallback='doc',
    )
    return f'aset/dokumen/{kode}_{timezone.now().strftime("%Y%m%d%H%M%S")}.{ext}'


def pemeliharaan_aset_path(instance, filename):
    ext = filename.split('.')[-1] if '.' in filename else 'pdf'
    kode = _sanitize_kode_for_filename(
        instance.aset.kode_aset if getattr(instance, 'aset', None) else '',
        fallback='pm',
    )
    return f'aset/pemeliharaan/{kode}_{timezone.now().strftime("%Y%m%d%H%M%S")}.{ext}'


def serah_terima_aset_path(instance, filename):
    ext = filename.split('.')[-1] if '.' in filename else 'jpg'
    kode = _sanitize_kode_for_filename(
        instance.aset.kode_aset if getattr(instance, 'aset', None) else '',
        fallback='st',
    )
    return f'aset/serah_terima/{kode}_{timezone.now().strftime("%Y%m%d%H%M%S")}.{ext}'


def opname_aset_path(instance, filename):
    # Dipertahankan untuk kompatibilitas migrasi historis 0011_asetopname_asetopnameitem_and_more
    return f'aset/opname/{filename}'


def penghapusan_aset_path(instance, filename):
    ext = filename.split('.')[-1] if '.' in filename else 'pdf'
    kode = _sanitize_kode_for_filename(
        instance.aset.kode_aset if getattr(instance, 'aset', None) else '',
        fallback='hps',
    )
    return f'aset/penghapusan/{kode}_{timezone.now().strftime("%Y%m%d%H%M%S")}.{ext}'


def _next_monthly_code(model_cls, field_name, prefix):
    month_prefix = f'{prefix}-{timezone.now().strftime("%Y%m")}-'
    existing = model_cls.objects.filter(**{f'{field_name}__startswith': month_prefix}).values_list(field_name, flat=True)
    max_num = 0
    plen = len(month_prefix)
    for item in existing:
        suf = item[plen:]
        if suf.isdigit():
            max_num = max(max_num, int(suf))
    return f'{month_prefix}{max_num + 1:04d}'


class AsetKelompok(models.Model):
    """
    Klasifikasi Harta Berwujud berdasarkan PMK No. 72 Tahun 2023.
    """
    kode = models.CharField(max_length=20, unique=True)
    nama = models.CharField(max_length=100)
    masa_manfaat_tahun = models.DecimalField(max_digits=4, decimal_places=1, default=0)
    masa_manfaat_bulan = models.PositiveIntegerField(default=0)
    tarif_garis_lurus = models.DecimalField(max_digits=5, decimal_places=2, default=0)  # dalam persen, misal 25.00
    disusutkan = models.BooleanField(default=True)
    keterangan = models.TextField(blank=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = 'aset_kelompok'
        ordering = ['sort_order', 'id']
        verbose_name = 'Kelas Aset (PMK 72/2023)'
        verbose_name_plural = 'Kelas Aset'

    def __str__(self):
        if self.disusutkan:
            return f'{self.nama} ({int(self.masa_manfaat_tahun)} Thn / {self.tarif_garis_lurus}%)'
        return f'{self.nama} (Tidak Disusutkan)'


class AsetKategori(models.Model):
    """
    Kategori besar aset rumah sakit (Alkes Medis, Elektronik, Furniture, IT, dll).
    """
    kode = models.CharField(max_length=10, unique=True)  # AM, PE, IT, FM, FU, PP, KD, TB, PL
    nama = models.CharField(max_length=120)
    keterangan = models.TextField(blank=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = 'aset_kategori'
        ordering = ['sort_order', 'nama']
        verbose_name = 'Kategori Aset'
        verbose_name_plural = 'Kategori Aset'

    def __str__(self):
        return f'{self.kode} - {self.nama}'


class AsetJenis(models.Model):
    """
    Jenis barang spesifik (AC, TV, Dispenser, USG, Bed Pasien, PC, dll).
    Menentukan kelompok penyusutan PMK secara otomatis.
    """
    kategori = models.ForeignKey(AsetKategori, on_delete=models.PROTECT, related_name='jenis_list')
    kode = models.CharField(max_length=20, unique=True)  # AC, TV, DISP, KLK, MC, PENG, USG, BED, PC
    nama = models.CharField(max_length=120)
    kelompok_default = models.ForeignKey(AsetKelompok, on_delete=models.PROTECT, related_name='jenis_list', null=True, blank=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = 'aset_jenis'
        ordering = ['kategori__sort_order', 'sort_order', 'nama']
        verbose_name = 'Jenis Aset'
        verbose_name_plural = 'Jenis Aset'

    def clean(self):
        super().clean()
        cleaned = (self.kode or '').strip().upper()
        self.kode = cleaned
        if not cleaned:
            raise ValidationError({'kode': 'Kode singkatan / prefix aset wajib diisi.'})
        if len(cleaned) > 4:
            raise ValidationError({'kode': 'Kode singkatan / prefix aset maksimal 4 huruf/karakter.'})
        if not re.fullmatch(r'[A-Z0-9]{1,4}', cleaned):
            raise ValidationError({
                'kode': 'Kode singkatan hanya boleh berisi huruf atau angka tanpa spasi/simbol (maksimal 4 karakter).'
            })

    def save(self, *args, **kwargs):
        self.kode = (self.kode or '').strip().upper()
        update_fields = kwargs.get('update_fields')
        should_check_sync = (
            self.pk is not None
            and (update_fields is None or any(f in update_fields for f in ('kode', 'kategori', 'kategori_id')))
        )
        old_data = None
        if should_check_sync:
            old_data = (
                AsetJenis.objects.filter(pk=self.pk)
                .values('kode', 'kategori__kode')
                .first()
            )
        updated_by = getattr(self, '_updated_by', None)

        with transaction.atomic():
            super().save(*args, **kwargs)
            if old_data:
                new_kat_kode = AsetKategori.objects.values_list('kode', flat=True).get(pk=self.kategori_id)
                if old_data['kode'] != self.kode or old_data['kategori__kode'] != new_kat_kode:
                    from .services import sync_kode_aset_for_jenis
                    self._synced_aset_count = sync_kode_aset_for_jenis(
                        self,
                        old_kategori_kode=old_data['kategori__kode'],
                        old_jenis_kode=old_data['kode'],
                        new_kategori_kode=new_kat_kode,
                        user=updated_by,
                    )
                else:
                    self._synced_aset_count = 0

    def __str__(self):
        return f'{self.nama} ({self.kode})'


class AsetRuangan(models.Model):
    """
    Master Ruangan / Lokasi fisik rumah sakit (lintas unit / tidak terikat unit).
    """
    nama = models.CharField(max_length=120, unique=True)
    lantai_gedung = models.CharField(max_length=80, blank=True, verbose_name='Lantai / Gedung')
    is_active = models.BooleanField(default=True)
    keterangan = models.TextField(blank=True)

    class Meta:
        db_table = 'aset_ruangan'
        ordering = ['nama']
        verbose_name = 'Ruangan / Lokasi Aset'
        verbose_name_plural = 'Daftar Ruangan'

    def __str__(self):
        return f'{self.nama} ({self.lantai_gedung})' if self.lantai_gedung else self.nama


class Aset(models.Model):
    """
    Master Data Aset Fisik & Finansial.
    """
    STATUS_KELAYAKAN_CHOICES = [
        ('A', 'Sangat Layak (A) - 90-100%'),
        ('B', 'Layak (B) - 70-89%'),
        ('C', 'Cukup Layak (C) - 50-69%'),
        ('D', 'Kurang Layak (D) - 30-49%'),
        ('E', 'Tidak Layak (E) - <30%'),
    ]

    STATUS_ASET_CHOICES = [
        ('aktif', 'Aktif'),
        ('dipinjamkan', 'Dipinjamkan'),
        ('dalam_perbaikan', 'Dalam Perbaikan'),
        ('tidak_digunakan', 'Tidak Digunakan'),
        ('afkir', 'Afkir / Dihapuskan'),
        ('dijual', 'Dijual'),
        ('hilang', 'Hilang'),
    ]

    MANUAL_STATUS_ASET_VALUES = ('aktif', 'dalam_perbaikan', 'tidak_digunakan')
    AFKIR_MANAGED_STATUS_VALUES = ('afkir', 'dijual', 'hilang')

    STATUS_DATA_CHOICES = [
        ('lengkap', 'Lengkap'),
        ('belum_lengkap', 'Data Belum Lengkap'),
    ]

    STATUS_VERIFIKASI_CHOICES = [
        ('menunggu_verifikasi', 'Menunggu Verifikasi'),
        ('terverifikasi', 'Terverifikasi'),
        ('ditolak', 'Ditolak'),
    ]

    STATUS_KEPEMILIKAN_CHOICES = [
        ('milik_rs', 'Milik RS'),
        ('hibah', 'Hibah'),
        ('kso', 'KSO'),
    ]

    kode_aset = models.CharField(max_length=50, unique=True, db_index=True)
    qr_token = models.CharField(max_length=24, unique=True, db_index=True, editable=False, blank=True)
    jenis = models.ForeignKey(AsetJenis, on_delete=models.PROTECT, related_name='aset_list')
    deskripsi = models.CharField(max_length=255, verbose_name='Deskripsi / Nama Barang')
    merk = models.CharField(max_length=120, blank=True)
    spesifikasi = models.CharField(max_length=255, blank=True, verbose_name='Spesifikasi / Ukuran / Kapasitas')
    nomor_seri = models.CharField(max_length=120, blank=True, verbose_name='Nomor Seri / Rangka')
    nomor_registrasi = models.CharField(max_length=120, blank=True, verbose_name='Nomor Registrasi (Kemenkes / AKL / Unit)')
    perlu_kalibrasi = models.BooleanField(default=False, verbose_name='Perlu Kalibrasi Berkala')

    unit = models.ForeignKey('users.Unit', on_delete=models.PROTECT, related_name='aset_unit_list')
    ruangan = models.ForeignKey(AsetRuangan, on_delete=models.SET_NULL, null=True, blank=True, related_name='aset_list')
    lokasi_teks = models.CharField(max_length=180, blank=True, verbose_name='Lokasi / Ruangan')

    status_kelayakan = models.CharField(max_length=5, choices=STATUS_KELAYAKAN_CHOICES, default='A')
    status_aset = models.CharField(max_length=25, choices=STATUS_ASET_CHOICES, default='aktif')
    status_data = models.CharField(max_length=25, choices=STATUS_DATA_CHOICES, default='lengkap')
    status_verifikasi = models.CharField(
        max_length=25,
        choices=STATUS_VERIFIKASI_CHOICES,
        default='terverifikasi',
        db_index=True,
        verbose_name='Status Verifikasi',
    )
    status_kepemilikan = models.CharField(max_length=30, choices=STATUS_KEPEMILIKAN_CHOICES, default='milik_rs')

    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='aset_verified_by',
    )
    verified_at = models.DateTimeField(null=True, blank=True)
    catatan_verifikasi = models.TextField(blank=True, verbose_name='Catatan Verifikasi / Penolakan')

    tahun_pembuatan = models.PositiveIntegerField(null=True, blank=True)
    bulan_perolehan = models.DateField(null=True, blank=True, verbose_name='Bulan/Tahun Perolehan')
    harga_perolehan = models.DecimalField(max_digits=15, decimal_places=2, default=0, verbose_name='Harga Perolehan (Rp)')
    garansi_mulai = models.DateField(null=True, blank=True, verbose_name='Mulai Garansi')
    garansi_berakhir = models.DateField(null=True, blank=True, verbose_name='Berakhir Garansi')
    garansi_penyedia = models.CharField(max_length=150, blank=True, verbose_name='Penyedia / Vendor Garansi')

    kelompok = models.ForeignKey(AsetKelompok, on_delete=models.PROTECT, related_name='aset_list', null=True, blank=True)
    masa_manfaat_bulan = models.PositiveIntegerField(default=0, verbose_name='Masa Manfaat (Bulan)')

    rekomendasi_tindakan = models.TextField(blank=True, verbose_name='Rekomendasi Tindakan')
    catatan = models.TextField(blank=True)
    foto = models.ImageField(upload_to=foto_aset_path, null=True, blank=True)
    foto_awal = models.ImageField(upload_to=foto_aset_path, null=True, blank=True, verbose_name='Foto Saat Registrasi')
    foto_terkini = models.ImageField(upload_to=foto_aset_path, null=True, blank=True, verbose_name='Foto Terkini (Unit)')

    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='aset_dibuat')
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='aset_diubah')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'aset_master'
        ordering = ['kode_aset']
        indexes = [
            models.Index(fields=['unit', 'status_aset'], name='aset_unit_status_idx'),
            models.Index(fields=['jenis', 'status_kelayakan'], name='aset_jenis_kelayakan_idx'),
            models.Index(fields=['status_data'], name='aset_status_data_idx'),
            models.Index(fields=['status_verifikasi'], name='aset_status_verifikasi_idx'),
        ]
        verbose_name = 'Master Aset'
        verbose_name_plural = 'Master Aset'

    def get_qr_url(self):
        base_url = str(getattr(settings, 'ASET_QR_BASE_URL', 'https://simak.rssiaga.id') or 'https://simak.rssiaga.id').rstrip('/')
        return f'{base_url}/qr/a/{self.qr_token}'

    def _ensure_qr_token(self):
        if self.qr_token:
            return False
        for _ in range(10):
            candidate = generate_aset_qr_token()
            if not type(self).objects.filter(qr_token=candidate).exists():
                self.qr_token = candidate
                return True
        self.qr_token = generate_aset_qr_token(16)
        return True

    def save(self, *args, **kwargs):
        generated_qr = self._ensure_qr_token()
        update_fields = kwargs.get('update_fields')
        if generated_qr and update_fields is not None and 'qr_token' not in update_fields:
            update_fields = list(update_fields)
            update_fields.append('qr_token')
            kwargs['update_fields'] = update_fields
        should_sync = update_fields is None or ('foto' in update_fields or 'foto_awal' in update_fields)
        sync_to_foto = bool(should_sync and self.foto_awal and not self.foto)
        sync_to_foto_awal = bool(should_sync and self.foto and not self.foto_awal)
        super().save(*args, **kwargs)
        if sync_to_foto and self.foto_awal and self.foto_awal.name:
            self.foto = self.foto_awal.name
            type(self).objects.filter(pk=self.pk).update(foto=self.foto_awal.name)
        elif sync_to_foto_awal and self.foto and self.foto.name:
            self.foto_awal = self.foto.name
            type(self).objects.filter(pk=self.pk).update(foto_awal=self.foto.name)

    def __str__(self):
        return f'{self.kode_aset} - {self.deskripsi} ({self.lokasi_teks or self.unit.nama})'


class AsetRiwayat(models.Model):
    """
    Log Riwayat Perubahan Status Kelayakan, Mutasi Ruangan, dan Update Data Aset.
    """
    AKSI_CHOICES = [
        ('dibuat', 'Aset Didaftarkan'),
        ('perubahan_kelayakan', 'Perubahan Status Kelayakan'),
        ('mutasi_ruangan', 'Mutasi Ruangan / Unit'),
        ('perbaikan', 'Tindakan Pemeliharaan / Servis'),
        ('update_data', 'Pembaruan Data Aset'),
        ('penghapusan', 'Penghapusan / Afkir'),
    ]

    aset = models.ForeignKey(Aset, on_delete=models.CASCADE, related_name='riwayat_list')
    aksi = models.CharField(max_length=30, choices=AKSI_CHOICES, default='update_data')

    status_kelayakan_lama = models.CharField(max_length=5, blank=True)
    status_kelayakan_baru = models.CharField(max_length=5, blank=True)

    unit_lama = models.CharField(max_length=120, blank=True)
    unit_baru = models.CharField(max_length=120, blank=True)

    ruangan_lama = models.CharField(max_length=180, blank=True)
    ruangan_baru = models.CharField(max_length=180, blank=True)

    catatan = models.TextField(blank=True)
    foto = models.ImageField(upload_to=foto_riwayat_path, null=True, blank=True)

    dilakukan_oleh = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'aset_riwayat'
        ordering = ['-created_at']
        verbose_name = 'Riwayat Aset'
        verbose_name_plural = 'Riwayat Aset'

    def __str__(self):
        return f'[{self.created_at.strftime("%Y-%m-%d %H:%M")}] {self.aset.kode_aset} - {self.get_aksi_display()}'



class AsetPerbaikan(models.Model):
    """
    Laporan Kerusakan & Riwayat Tindak Lanjut Perbaikan Aset.
    """
    TINGKAT_KERUSAKAN_CHOICES = [
        ('ringan', 'Ringan'),
        ('sedang', 'Sedang'),
        ('berat', 'Berat'),
    ]

    STATUS_PERBAIKAN_CHOICES = [
        ('belum_mulai', 'Belum Mulai'),
        ('inspeksi', 'Inspeksi / Penugasan Teknisi'),
        ('dalam_proses', 'Dalam Proses'),
        ('selesai', 'Selesai'),
    ]

    KONDISI_SETELAH_CHOICES = [
        ('berfungsi_normal', 'Berfungsi Normal'),
        ('masih_bermasalah', 'Masih Bermasalah'),
    ]

    aset = models.ForeignKey(Aset, on_delete=models.CASCADE, related_name='perbaikan_list')
    nomor_tiket = models.CharField(max_length=50, unique=True, blank=True, db_index=True)

    tanggal_laporan = models.DateField(default=timezone.now, verbose_name='Tanggal Laporan')
    tanggal_kerusakan = models.DateField(null=True, blank=True, verbose_name='Tanggal Kerusakan')
    rincian_kerusakan = models.TextField(verbose_name='Rincian / Gejala Kerusakan')
    tingkat_kerusakan = models.CharField(max_length=20, choices=TINGKAT_KERUSAKAN_CHOICES, default='ringan')

    status_perbaikan = models.CharField(max_length=25, choices=STATUS_PERBAIKAN_CHOICES, default='belum_mulai')
    tindak_lanjut = models.TextField(blank=True, verbose_name='Tindak Lanjut Penanganan')
    hasil_inspeksi = models.TextField(blank=True, verbose_name='Hasil Inspeksi Teknisi')
    kondisi_setelah_perbaikan = models.CharField(max_length=25, choices=KONDISI_SETELAH_CHOICES, null=True, blank=True)
    tindak_lanjut_berikutnya = models.TextField(blank=True, verbose_name='Tindak Lanjut Berikutnya (Wajib jika Masih Bermasalah)')

    foto_kerusakan = models.ImageField(upload_to=foto_perbaikan_path, null=True, blank=True)
    foto_setelah_perbaikan = models.ImageField(upload_to=foto_perbaikan_path, null=True, blank=True)

    estimasi_biaya = models.DecimalField(max_digits=15, decimal_places=2, default=0, verbose_name='Estimasi Biaya Perbaikan')
    biaya_perbaikan = models.DecimalField(max_digits=15, decimal_places=2, default=0, verbose_name='Biaya Riil Perbaikan')
    teknisi = models.CharField(max_length=120, blank=True, verbose_name='Teknisi / Pihak Ketiga')
    pelapor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='laporan_perbaikan_aset')
    tanggal_selesai = models.DateField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'aset_perbaikan'
        ordering = ['-created_at']
        verbose_name = 'Laporan Kerusakan & Perbaikan'
        verbose_name_plural = 'Daftar Kerusakan & Perbaikan'

    def save(self, *args, **kwargs):
        if not self.nomor_tiket:
            today_str = timezone.now().strftime('%Y%m')
            count = AsetPerbaikan.objects.filter(nomor_tiket__startswith=f'PBK-{today_str}').count() + 1
            self.nomor_tiket = f'PBK-{today_str}-{count:04d}'
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.nomor_tiket} - {self.aset.kode_aset} ({self.get_status_perbaikan_display()})'


class AsetPerbaikanLog(models.Model):
    """
    Log / Catatan Riwayat Kronologis Penanganan dan Tindak Lanjut Perbaikan.
    """
    perbaikan = models.ForeignKey(AsetPerbaikan, on_delete=models.CASCADE, related_name='log_list')
    status_sebelum = models.CharField(max_length=25, blank=True)
    status_sesudah = models.CharField(max_length=25)
    tindakan = models.TextField(verbose_name='Aktivitas / Catatan Penanganan')
    teknisi = models.CharField(max_length=120, blank=True)
    estimasi_biaya = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    biaya_riil = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    kondisi_setelah_perbaikan = models.CharField(max_length=25, blank=True)
    tindak_lanjut_berikutnya = models.TextField(blank=True)
    foto = models.ImageField(upload_to=foto_perbaikan_path, null=True, blank=True)
    dibuat_oleh = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'aset_perbaikan_log'
        ordering = ['-created_at']
        verbose_name = 'Log Riwayat Perbaikan'
        verbose_name_plural = 'Log Riwayat Perbaikan'

    def __str__(self):
        return f'[{self.created_at.strftime("%Y-%m-%d %H:%M")}] {self.perbaikan.nomor_tiket} ({self.status_sesudah})'


class AsetPengaturan(models.Model):
    """
    Pengaturan global modul Manajemen Aset (singleton), antara lain kontrol buka/tutup
    pendaftaran aset mandiri oleh seluruh unit/role saat sosialisasi & pendataan.
    """
    izinkan_pendaftaran_unit = models.BooleanField(
        default=True,
        verbose_name='Buka Pendaftaran Aset Oleh Unit',
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='aset_pengaturan_updated',
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'aset_pengaturan'
        verbose_name = 'Pengaturan Modul Aset'
        verbose_name_plural = 'Pengaturan Modul Aset'

    @classmethod
    def get_solo(cls):
        obj = cls.objects.order_by('id').first()
        if obj is None:
            obj = cls.objects.create(izinkan_pendaftaran_unit=True)
        return obj

    def __str__(self):
        state = 'Dibuka' if self.izinkan_pendaftaran_unit else 'Ditutup'
        return f'Pengaturan Aset (Pendaftaran Unit: {state})'


class AsetTeknisi(models.Model):
    """
    Master daftar Teknisi IPSRS dan Elektromedis untuk dropdown penugasan perbaikan aset.
    """
    KATEGORI_CHOICES = [
        ('teknisi_ipsrs', 'Teknisi IPSRS'),
        ('elektromedis', 'Elektromedis'),
        ('it', 'Teknisi IT / Sarpras'),
    ]

    nama = models.CharField(max_length=120, unique=True)
    kategori = models.CharField(max_length=30, choices=KATEGORI_CHOICES, default='teknisi_ipsrs')
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='aset_teknisi_profiles',
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'aset_teknisi'
        ordering = ['kategori', 'nama']
        verbose_name = 'Master Teknisi Aset'
        verbose_name_plural = 'Master Teknisi Aset'

    def __str__(self):
        return f'{self.nama} ({self.get_kategori_display()})'


class AsetDokumen(models.Model):
    """
    Arsip dokumen legalitas, garansi, sertifikat kalibrasi, manual penggunaan, dan faktur aset.
    """
    KATEGORI_CHOICES = [
        ('faktur', 'Faktur / Kwitansi Pembelian'),
        ('garansi', 'Kartu / Sertifikat Garansi'),
        ('kalibrasi', 'Sertifikat Kalibrasi'),
        ('manual', 'Manual / SOP Penggunaan'),
        ('legalitas', 'Dokumen Legalitas / Kepemilikan'),
        ('bast', 'Berita Acara Serah Terima'),
        ('lainnya', 'Dokumen Lainnya'),
    ]

    aset = models.ForeignKey(Aset, on_delete=models.CASCADE, related_name='dokumen_list')
    kategori = models.CharField(max_length=30, choices=KATEGORI_CHOICES, default='lainnya', db_index=True)
    judul = models.CharField(max_length=180)
    nomor_dokumen = models.CharField(max_length=100, blank=True)
    tanggal_dokumen = models.DateField(null=True, blank=True)
    tanggal_berlaku_sampai = models.DateField(null=True, blank=True)
    file = models.FileField(upload_to=dokumen_aset_path)
    catatan = models.TextField(blank=True)
    diunggah_oleh = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='aset_dokumen_diunggah',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'aset_dokumen'
        ordering = ['-created_at']
        verbose_name = 'Dokumen Aset'
        verbose_name_plural = 'Dokumen Aset'

    def __str__(self):
        return f'{self.aset.kode_aset} - {self.judul} ({self.get_kategori_display()})'


class AsetPemeliharaan(models.Model):
    """
    Jadwal dan realisasi pemeliharaan preventif serta kalibrasi berkala aset.
    """
    JENIS_CHOICES = [
        ('preventif', 'Pemeliharaan Preventif'),
        ('kalibrasi', 'Kalibrasi Berkala'),
    ]

    STATUS_CHOICES = [
        ('terjadwal', 'Terjadwal'),
        ('dalam_proses', 'Dalam Proses'),
        ('selesai', 'Selesai'),
        ('dibatalkan', 'Dibatalkan'),
    ]

    HASIL_CHOICES = [
        ('laik', 'Laik Pakai / Lulus Uji'),
        ('perlu_tindak_lanjut', 'Perlu Tindak Lanjut / Perbaikan'),
        ('tidak_laik', 'Tidak Laik Pakai (Hentikan Penggunaan)'),
    ]

    aset = models.ForeignKey(Aset, on_delete=models.CASCADE, related_name='pemeliharaan_list')
    nomor_jadwal = models.CharField(max_length=50, unique=True, blank=True, db_index=True)
    jenis_kegiatan = models.CharField(max_length=25, choices=JENIS_CHOICES, default='preventif', db_index=True)
    judul = models.CharField(max_length=180)
    interval_bulan = models.PositiveIntegerField(default=0)
    tanggal_jadwal = models.DateField(db_index=True)
    tanggal_pelaksanaan = models.DateField(null=True, blank=True)
    tanggal_berikutnya = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=25, choices=STATUS_CHOICES, default='terjadwal', db_index=True)
    hasil = models.CharField(max_length=30, choices=HASIL_CHOICES, blank=True)
    pelaksana = models.CharField(max_length=150, blank=True)
    nomor_sertifikat = models.CharField(max_length=120, blank=True)
    biaya = models.DecimalField(max_digits=15, decimal_places=2, default=0)
    catatan = models.TextField(blank=True)
    lampiran = models.FileField(upload_to=pemeliharaan_aset_path, null=True, blank=True)
    dibuat_oleh = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='aset_pemeliharaan_dibuat',
    )
    diselesaikan_oleh = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='aset_pemeliharaan_diselesaikan',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'aset_pemeliharaan'
        ordering = ['tanggal_jadwal', '-created_at']
        indexes = [
            models.Index(fields=['status', 'tanggal_jadwal'], name='aset_pm_status_tgl_idx'),
            models.Index(fields=['aset', 'jenis_kegiatan', 'status'], name='aset_pm_aset_jns_st_idx'),
        ]
        verbose_name = 'Jadwal Pemeliharaan & Kalibrasi'
        verbose_name_plural = 'Jadwal Pemeliharaan & Kalibrasi'

    def save(self, *args, **kwargs):
        if not self.nomor_jadwal:
            prefix = 'KAL' if self.jenis_kegiatan == 'kalibrasi' else 'PM'
            month_prefix = f'{prefix}-{timezone.now().strftime("%Y%m")}-'
            existing = AsetPemeliharaan.objects.filter(nomor_jadwal__startswith=month_prefix).values_list('nomor_jadwal', flat=True)
            max_num = 0
            plen = len(month_prefix)
            for item in existing:
                suf = item[plen:]
                if suf.isdigit():
                    max_num = max(max_num, int(suf))
            self.nomor_jadwal = f'{month_prefix}{max_num + 1:04d}'
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.nomor_jadwal} - {self.aset.kode_aset} ({self.get_jenis_kegiatan_display()})'


class AsetMutasi(models.Model):
    """
    Pengajuan, Persetujuan, dan Serah Terima Mutasi / Pemindahan Aset antar Unit / Ruangan.
    """
    STATUS_CHOICES = [
        ('menunggu_verifikasi', 'Menunggu Verifikasi'),
        ('disetujui', 'Disetujui (Menunggu Serah Terima)'),
        ('selesai', 'Selesai (Serah Terima)'),
        ('ditolak', 'Ditolak'),
        ('dibatalkan', 'Dibatalkan'),
    ]

    nomor_mutasi = models.CharField(max_length=50, unique=True, blank=True, db_index=True)
    aset = models.ForeignKey(Aset, on_delete=models.CASCADE, related_name='mutasi_list')

    unit_asal = models.ForeignKey('users.Unit', on_delete=models.PROTECT, related_name='aset_mutasi_asal')
    ruangan_asal = models.ForeignKey(AsetRuangan, on_delete=models.SET_NULL, null=True, blank=True, related_name='aset_mutasi_ruangan_asal')
    lokasi_asal = models.CharField(max_length=180, blank=True)

    unit_tujuan = models.ForeignKey('users.Unit', on_delete=models.PROTECT, related_name='aset_mutasi_tujuan')
    ruangan_tujuan = models.ForeignKey(AsetRuangan, on_delete=models.SET_NULL, null=True, blank=True, related_name='aset_mutasi_ruangan_tujuan')
    lokasi_tujuan = models.CharField(max_length=180, blank=True)

    tanggal_pengajuan = models.DateField(default=timezone.localdate)
    tanggal_serah_terima = models.DateField(null=True, blank=True)
    alasan_mutasi = models.TextField()
    penanggung_jawab_asal = models.CharField(max_length=120, blank=True)
    penanggung_jawab_tujuan = models.CharField(max_length=120, blank=True)
    kondisi_saat_mutasi = models.CharField(max_length=5, choices=Aset.STATUS_KELAYAKAN_CHOICES, default='A')

    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default='menunggu_verifikasi', db_index=True)
    catatan_persetujuan = models.TextField(blank=True)
    foto_serah_terima = models.ImageField(upload_to=serah_terima_aset_path, null=True, blank=True)

    diajukan_oleh = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='aset_mutasi_diajukan',
    )
    disetujui_oleh = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='aset_mutasi_disetujui',
    )
    disetujui_at = models.DateTimeField(null=True, blank=True)
    diserahkan_oleh = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='aset_mutasi_diserahkan',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'aset_mutasi'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status', 'tanggal_pengajuan'], name='aset_mut_status_tgl_idx'),
            models.Index(fields=['aset', 'status'], name='aset_mut_aset_status_idx'),
        ]
        verbose_name = 'Mutasi & Pemindahan Aset'
        verbose_name_plural = 'Mutasi & Pemindahan Aset'

    def save(self, *args, **kwargs):
        if not self.nomor_mutasi:
            self.nomor_mutasi = _next_monthly_code(AsetMutasi, 'nomor_mutasi', 'MUT')
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.nomor_mutasi} - {self.aset.kode_aset} ({self.get_status_display()})'


class AsetPeminjaman(models.Model):
    """
    Pengajuan, Persetujuan, Monitoring, dan Pengembalian Peminjaman Aset (Internal Unit / Pihak Luar).
    """
    TIPE_PEMINJAM_CHOICES = [
        ('internal', 'Internal (Antar Unit RS)'),
        ('eksternal', 'Pihak Luar / Eksternal'),
    ]

    STATUS_CHOICES = [
        ('menunggu_persetujuan', 'Menunggu Persetujuan'),
        ('dipinjam', 'Sedang Dipinjam'),
        ('dikembalikan', 'Sudah Dikembalikan'),
        ('ditolak', 'Ditolak'),
        ('dibatalkan', 'Dibatalkan'),
    ]

    nomor_peminjaman = models.CharField(max_length=50, unique=True, blank=True, db_index=True)
    aset = models.ForeignKey(Aset, on_delete=models.CASCADE, related_name='peminjaman_list')
    unit_pemilik = models.ForeignKey('users.Unit', on_delete=models.PROTECT, related_name='aset_peminjaman_pemilik')

    peminjam_tipe = models.CharField(max_length=20, choices=TIPE_PEMINJAM_CHOICES, default='internal')
    unit_peminjam = models.ForeignKey('users.Unit', on_delete=models.SET_NULL, null=True, blank=True, related_name='aset_peminjaman_peminjam')
    nama_peminjam = models.CharField(max_length=150)
    kontak_peminjam = models.CharField(max_length=120, blank=True)
    keperluan = models.TextField()

    tanggal_pinjam = models.DateField(default=timezone.localdate)
    tanggal_rencana_kembali = models.DateField(db_index=True)
    tanggal_kembali_aktual = models.DateField(null=True, blank=True)

    kondisi_pinjam = models.CharField(max_length=5, choices=Aset.STATUS_KELAYAKAN_CHOICES, default='A')
    kondisi_kembali = models.CharField(max_length=5, choices=Aset.STATUS_KELAYAKAN_CHOICES, blank=True)

    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default='menunggu_persetujuan', db_index=True)
    catatan_persetujuan = models.TextField(blank=True)
    catatan_kembali = models.TextField(blank=True)

    foto_pinjam = models.ImageField(upload_to=serah_terima_aset_path, null=True, blank=True)
    foto_kembali = models.ImageField(upload_to=serah_terima_aset_path, null=True, blank=True)

    diajukan_oleh = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='aset_peminjaman_diajukan',
    )
    disetujui_oleh = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='aset_peminjaman_disetujui',
    )
    disetujui_at = models.DateTimeField(null=True, blank=True)
    dikembalikan_oleh = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='aset_peminjaman_dikembalikan',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'aset_peminjaman'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status', 'tanggal_rencana_kembali'], name='aset_pjm_status_tgl_idx'),
            models.Index(fields=['aset', 'status'], name='aset_pjm_aset_status_idx'),
        ]
        verbose_name = 'Peminjaman Aset'
        verbose_name_plural = 'Peminjaman Aset'

    def save(self, *args, **kwargs):
        if not self.nomor_peminjaman:
            self.nomor_peminjaman = _next_monthly_code(AsetPeminjaman, 'nomor_peminjaman', 'PJM')
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.nomor_peminjaman} - {self.aset.kode_aset} ({self.nama_peminjam})'


class AsetPenghapusan(models.Model):
    """
    Pengajuan, Penilaian Tim, Persetujuan Direktur, dan Eksekusi Penghapusan / Pemusnahan Aset
    sesuai Pedoman Manajemen Aset RS Siaga Al Munawwarah Samarinda (BAB V & Dokumen #14-#15).
    """
    ALASAN_CHOICES = [
        ('rusak_berat', 'Rusak Berat & Tidak Ekonomis Diperbaiki'),
        ('tidak_berfungsi', 'Sudah Tidak Dapat Digunakan Sesuai Fungsinya'),
        ('tidak_dibutuhkan', 'Tidak Lagi Dibutuhkan Operasional RS'),
        ('hilang_musnah', 'Hilang / Musnah Berdasarkan Pemeriksaan'),
        ('usang_teknologi', 'Perkembangan Teknologi / Perlu Penggantian'),
        ('habis_masa_manfaat', 'Habis Masa Manfaat & Tidak Layak Digunakan'),
    ]

    METODE_CHOICES = [
        ('pemusnahan', 'Pemusnahan / Afkir Fisik'),
        ('limbah_b3', 'Pemusnahan Khusus / Limbah B3 Medis-Elektronik'),
        ('penjualan', 'Penjualan / Lelang Aset'),
        ('hibah_keluar', 'Hibah / Penyerahan Keluar'),
        ('hapus_hilang', 'Penghapusan Administratif (Hilang)'),
    ]

    STATUS_CHOICES = [
        ('menunggu_penilaian', 'Menunggu Penilaian Tim'),
        ('dinilai_tim', 'Dinilai Tim (Menunggu Persetujuan)'),
        ('disetujui_direktur', 'Disetujui (Siap Eksekusi)'),
        ('selesai', 'Selesai (Dihapuskan / Afkir)'),
        ('ditolak', 'Ditolak'),
        ('dibatalkan', 'Dibatalkan'),
    ]

    nomor_penghapusan = models.CharField(max_length=50, unique=True, blank=True, db_index=True)
    aset = models.ForeignKey(Aset, on_delete=models.CASCADE, related_name='penghapusan_list')

    tanggal_usulan = models.DateField(default=timezone.localdate)
    alasan = models.CharField(max_length=35, choices=ALASAN_CHOICES, default='rusak_berat')
    uraian_alasan = models.TextField()
    metode_penghapusan = models.CharField(max_length=30, choices=METODE_CHOICES, default='pemusnahan')
    perlu_limbah_b3 = models.BooleanField(default=False)

    kondisi_saat_usulan = models.CharField(max_length=5, choices=Aset.STATUS_KELAYAKAN_CHOICES, default='E')
    harga_perolehan_snapshot = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'))
    akumulasi_penyusutan_snapshot = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'))
    nilai_buku_snapshot = models.DecimalField(max_digits=15, decimal_places=2, default=Decimal('0.00'))

    # Tahap Penilaian Tim
    tim_penilai = models.CharField(max_length=180, blank=True)
    tanggal_penilaian = models.DateField(null=True, blank=True)
    nilai_taksiran = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True)
    catatan_penilaian = models.TextField(blank=True)
    catatan_limbah_b3 = models.TextField(blank=True)

    # Tahap Persetujuan Direktur / Pemilik
    nomor_sk_persetujuan = models.CharField(max_length=120, blank=True)
    nama_penyetuju = models.CharField(max_length=120, blank=True)
    tanggal_persetujuan = models.DateField(null=True, blank=True)
    catatan_persetujuan = models.TextField(blank=True)

    # Tahap Eksekusi & BA Penghapusan
    tanggal_pelaksanaan = models.DateField(null=True, blank=True)
    pelaksana_penghapusan = models.CharField(max_length=150, blank=True)
    nomor_manifest_b3 = models.CharField(max_length=120, blank=True)
    nilai_hasil_pelepasan = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True)
    catatan_pelaksanaan = models.TextField(blank=True)
    dokumen_bukti = models.FileField(upload_to=penghapusan_aset_path, null=True, blank=True)

    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default='menunggu_penilaian', db_index=True)

    diajukan_oleh = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='aset_penghapusan_diajukan',
    )
    dinilai_oleh = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='aset_penghapusan_dinilai',
    )
    disetujui_oleh = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='aset_penghapusan_disetujui',
    )
    dieksekusi_oleh = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='aset_penghapusan_dieksekusi',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'aset_penghapusan'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status', 'tanggal_usulan'], name='aset_hps_st_tgl_idx'),
            models.Index(fields=['aset', 'status'], name='aset_hps_aset_st_idx'),
        ]
        verbose_name = 'Usulan & Penghapusan Aset'
        verbose_name_plural = 'Usulan & Penghapusan Aset'

    def save(self, *args, **kwargs):
        if not self.nomor_penghapusan:
            self.nomor_penghapusan = _next_monthly_code(AsetPenghapusan, 'nomor_penghapusan', 'HPS')
        super().save(*args, **kwargs)

    def __str__(self):
        return f'{self.nomor_penghapusan} - {self.aset.kode_aset} ({self.get_status_display()})'
