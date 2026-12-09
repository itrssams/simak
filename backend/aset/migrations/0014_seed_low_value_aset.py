from decimal import Decimal
from django.db import migrations


def seed_low_value_aset(apps, schema_editor):
    AsetKelompok = apps.get_model('aset', 'AsetKelompok')
    AsetKategori = apps.get_model('aset', 'AsetKategori')

    AsetKelompok.objects.update_or_create(
        kode='LVA',
        defaults={
            'nama': 'Low Value Aset',
            'masa_manfaat_tahun': Decimal('0.0'),
            'masa_manfaat_bulan': 0,
            'tarif_garis_lurus': Decimal('0.00'),
            'disusutkan': False,
            'keterangan': 'Aset bernilai rendah di bawah batas kapitalisasi (dibebankan langsung / tidak disusutkan)',
            'sort_order': 10,
        },
    )

    AsetKategori.objects.update_or_create(
        kode='LVA',
        defaults={
            'nama': 'Low Value Aset',
            'keterangan': 'Aset inventaris bernilai rendah (non-kapitalisasi, tidak disusutkan)',
            'sort_order': 10,
        },
    )


class Migration(migrations.Migration):

    dependencies = [
        ('aset', '0013_alter_asetopnameitem_unique_together_and_more'),
    ]

    operations = [
        migrations.RunPython(seed_low_value_aset, reverse_code=migrations.RunPython.noop),
    ]
