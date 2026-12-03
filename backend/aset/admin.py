from django.contrib import admin
from .models import (
    AsetKelompok,
    AsetKategori,
    AsetJenis,
    AsetRuangan,
    Aset,
    AsetRiwayat,
    AsetPengaturan,
    AsetTeknisi,
    AsetDokumen,
    AsetPemeliharaan,
    AsetMutasi,
    AsetPeminjaman,
    AsetPenghapusan,
)


@admin.register(AsetKelompok)
class AsetKelompokAdmin(admin.ModelAdmin):
    list_display = ('kode', 'nama', 'masa_manfaat_tahun', 'masa_manfaat_bulan', 'tarif_garis_lurus', 'disusutkan')


@admin.register(AsetKategori)
class AsetKategoriAdmin(admin.ModelAdmin):
    list_display = ('kode', 'nama', 'sort_order')


@admin.register(AsetJenis)
class AsetJenisAdmin(admin.ModelAdmin):
    list_display = ('kode', 'nama', 'kategori', 'kelompok_default')
    list_filter = ('kategori', 'kelompok_default')
    search_fields = ('kode', 'nama')


@admin.register(AsetRuangan)
class AsetRuanganAdmin(admin.ModelAdmin):
    list_display = ('nama', 'unit', 'lantai_gedung', 'is_active')
    list_filter = ('unit', 'is_active')
    search_fields = ('nama', 'unit__nama')


@admin.register(Aset)
class AsetAdmin(admin.ModelAdmin):
    list_display = ('kode_aset', 'deskripsi', 'merk', 'unit', 'ruangan', 'status_kelayakan', 'status_aset', 'status_data', 'harga_perolehan')
    list_filter = ('status_kelayakan', 'status_aset', 'status_data', 'unit', 'jenis__kategori')
    search_fields = ('kode_aset', 'deskripsi', 'merk', 'spesifikasi', 'nomor_seri', 'lokasi_teks')


@admin.register(AsetRiwayat)
class AsetRiwayatAdmin(admin.ModelAdmin):
    list_display = ('aset', 'aksi', 'status_kelayakan_lama', 'status_kelayakan_baru', 'dilakukan_oleh', 'created_at')
    list_filter = ('aksi', 'created_at')
    search_fields = ('aset__kode_aset', 'catatan')


@admin.register(AsetPengaturan)
class AsetPengaturanAdmin(admin.ModelAdmin):
    list_display = ('id', 'izinkan_pendaftaran_unit', 'updated_by', 'updated_at')


@admin.register(AsetTeknisi)
class AsetTeknisiAdmin(admin.ModelAdmin):
    list_display = ('nama', 'kategori', 'user', 'is_active')
    list_filter = ('kategori', 'is_active')
    search_fields = ('nama', 'user__username', 'user__first_name', 'user__last_name')


@admin.register(AsetDokumen)
class AsetDokumenAdmin(admin.ModelAdmin):
    list_display = ('aset', 'kategori', 'judul', 'nomor_dokumen', 'tanggal_dokumen', 'tanggal_berlaku_sampai')
    list_filter = ('kategori', 'created_at')
    search_fields = ('aset__kode_aset', 'judul', 'nomor_dokumen')


@admin.register(AsetPemeliharaan)
class AsetPemeliharaanAdmin(admin.ModelAdmin):
    list_display = ('nomor_jadwal', 'aset', 'jenis_kegiatan', 'judul', 'tanggal_jadwal', 'status', 'hasil')
    list_filter = ('jenis_kegiatan', 'status', 'hasil')
    search_fields = ('nomor_jadwal', 'aset__kode_aset', 'judul', 'nomor_sertifikat')


@admin.register(AsetMutasi)
class AsetMutasiAdmin(admin.ModelAdmin):
    list_display = ('nomor_mutasi', 'aset', 'unit_asal', 'unit_tujuan', 'tanggal_pengajuan', 'status')
    list_filter = ('status', 'tanggal_pengajuan')
    search_fields = ('nomor_mutasi', 'aset__kode_aset', 'alasan_mutasi')


@admin.register(AsetPeminjaman)
class AsetPeminjamanAdmin(admin.ModelAdmin):
    list_display = ('nomor_peminjaman', 'aset', 'peminjam_tipe', 'nama_peminjam', 'tanggal_pinjam', 'tanggal_rencana_kembali', 'status')
    list_filter = ('status', 'peminjam_tipe', 'tanggal_pinjam')
    search_fields = ('nomor_peminjaman', 'aset__kode_aset', 'nama_peminjam', 'keperluan')


@admin.register(AsetPenghapusan)
class AsetPenghapusanAdmin(admin.ModelAdmin):
    list_display = ('nomor_penghapusan', 'aset', 'alasan', 'metode_penghapusan', 'tanggal_usulan', 'status')
    list_filter = ('status', 'alasan', 'metode_penghapusan', 'perlu_limbah_b3', 'tanggal_usulan')
    search_fields = ('nomor_penghapusan', 'aset__kode_aset', 'aset__deskripsi', 'nomor_sk_persetujuan')

