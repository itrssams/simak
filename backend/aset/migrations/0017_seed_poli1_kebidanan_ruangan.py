from django.db import migrations


def seed_poli1_kebidanan(apps, schema_editor):
    """Ensure Ruang Poli 1 exists under unit Kebidanan."""
    Unit = apps.get_model('users', 'Unit')
    AsetRuangan = apps.get_model('aset', 'AsetRuangan')

    kebidanan = Unit.objects.filter(nama__iexact='Kebidanan').first()
    if not kebidanan:
        return

    AsetRuangan.objects.get_or_create(
        unit=kebidanan,
        nama='Ruang Poli 1',
        defaults={
            'lantai_gedung': 'Lantai 1',
            'is_active': True,
            'keterangan': 'Poli Kebidanan / Poli 1',
        },
    )


def noop_reverse(apps, schema_editor):
    # Deliberately keep seeded reference room on reverse to avoid breaking existing assets.
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('aset', '0016_update_status_kepemilikan_milik_rs'),
        ('users', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(seed_poli1_kebidanan, noop_reverse),
    ]
