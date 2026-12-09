from django.db import migrations, models


def deduplicate_and_ensure_poli1(apps, schema_editor):
    """Merge duplicate room names left from unit-scoped master rooms and ensure Ruang Poli 1 exists."""
    AsetRuangan = apps.get_model('aset', 'AsetRuangan')
    Aset = apps.get_model('aset', 'Aset')
    AsetMutasi = apps.get_model('aset', 'AsetMutasi')

    groups = {}
    for room in AsetRuangan.objects.all().order_by('-is_active', 'id'):
        clean_name = ' '.join((room.nama or '').split())
        key = clean_name.lower()
        groups.setdefault(key, []).append((room, clean_name))

    for _, items in groups.items():
        ranked = sorted(
            items,
            key=lambda pair: (
                -Aset.objects.filter(ruangan_id=pair[0].id).count(),
                0 if pair[0].is_active else 1,
                pair[0].id,
            ),
        )
        canonical, canonical_name = ranked[0]
        changed_fields = []
        if canonical_name and canonical.nama != canonical_name:
            canonical.nama = canonical_name
            changed_fields.append('nama')

        for dup, _ in ranked[1:]:
            if not canonical.is_active and dup.is_active:
                canonical.is_active = True
                if 'is_active' not in changed_fields:
                    changed_fields.append('is_active')
            if not canonical.lantai_gedung and dup.lantai_gedung:
                canonical.lantai_gedung = dup.lantai_gedung
                if 'lantai_gedung' not in changed_fields:
                    changed_fields.append('lantai_gedung')
            if not canonical.keterangan and dup.keterangan:
                canonical.keterangan = dup.keterangan
                if 'keterangan' not in changed_fields:
                    changed_fields.append('keterangan')

            Aset.objects.filter(ruangan_id=dup.id).update(ruangan_id=canonical.id)
            AsetMutasi.objects.filter(ruangan_asal_id=dup.id).update(ruangan_asal_id=canonical.id)
            AsetMutasi.objects.filter(ruangan_tujuan_id=dup.id).update(ruangan_tujuan_id=canonical.id)
            dup.delete()

        if changed_fields:
            canonical.save(update_fields=changed_fields)

    if not AsetRuangan.objects.filter(nama__iexact='Ruang Poli 1').exists():
        AsetRuangan.objects.create(
            nama='Ruang Poli 1',
            lantai_gedung='Lantai 1',
            is_active=True,
            keterangan='Poli 1 (Ruangan Bersama)',
        )


class Migration(migrations.Migration):

    dependencies = [
        ('aset', '0017_seed_poli1_kebidanan_ruangan'),
    ]

    operations = [
        migrations.AlterUniqueTogether(
            name='asetruangan',
            unique_together=set(),
        ),
        migrations.RemoveField(
            model_name='asetruangan',
            name='unit',
        ),
        migrations.RunPython(deduplicate_and_ensure_poli1, migrations.RunPython.noop),
        migrations.AlterModelOptions(
            name='asetruangan',
            options={
                'ordering': ['nama'],
                'verbose_name': 'Ruangan / Lokasi Aset',
                'verbose_name_plural': 'Daftar Ruangan',
            },
        ),
        migrations.AlterField(
            model_name='asetruangan',
            name='nama',
            field=models.CharField(max_length=120, unique=True),
        ),
    ]
