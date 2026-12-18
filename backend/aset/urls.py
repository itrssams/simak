from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import (
    AsetKelompokViewSet, AsetKategoriViewSet, AsetJenisViewSet,
    AsetRuanganViewSet, AsetViewSet, AsetPerbaikanViewSet,
    AsetTeknisiViewSet, AsetDokumenViewSet, AsetPemeliharaanViewSet,
    AsetMutasiViewSet, AsetPeminjamanViewSet,
    AsetPenghapusanViewSet, AsetQrLookupView,
)

router = DefaultRouter()
router.register(r'kelompok', AsetKelompokViewSet, basename='aset-kelompok')
router.register(r'kategori', AsetKategoriViewSet, basename='aset-kategori')
router.register(r'jenis', AsetJenisViewSet, basename='aset-jenis')
router.register(r'ruangan', AsetRuanganViewSet, basename='aset-ruangan')
router.register(r'teknisi', AsetTeknisiViewSet, basename='aset-teknisi')
router.register(r'perbaikan', AsetPerbaikanViewSet, basename='aset-perbaikan')
router.register(r'dokumen', AsetDokumenViewSet, basename='aset-dokumen')
router.register(r'pemeliharaan', AsetPemeliharaanViewSet, basename='aset-pemeliharaan')
router.register(r'mutasi', AsetMutasiViewSet, basename='aset-mutasi')
router.register(r'peminjaman', AsetPeminjamanViewSet, basename='aset-peminjaman')
router.register(r'penghapusan', AsetPenghapusanViewSet, basename='aset-penghapusan')
router.register(r'aset', AsetViewSet, basename='aset-master')

urlpatterns = [
    path('qr/<str:token>/', AsetQrLookupView.as_view(), name='aset-qr-lookup'),
    path('', include(router.urls)),
]

