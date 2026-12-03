from django.db import migrations


def migrate_kode_aset_to_dash(apps, schema_editor):
    Aset = apps.get_model('aset', 'Aset')
    existing_upper = {
        (k or '').strip().upper(): pk
        for pk, k in Aset.objects.values_list('id', 'kode_aset')
    }

    for aset in Aset.objects.filter(kode_aset__contains='.').order_by('id'):
        old_kode = (aset.kode_aset or '').strip()
        if not old_kode or '.' not in old_kode:
            continue

        candidate = old_kode.replace('.', '-')
        conflict_pk = existing_upper.get(candidate.upper())
        if conflict_pk is not None and conflict_pk != aset.id:
            parts = candidate.rsplit('-', 1)
            prefix = f'{parts[0]}-' if len(parts) == 2 else f'{candidate}-'
            max_num = 0
            plen = len(prefix)
            for k_upper in existing_upper.keys():
                if k_upper.startswith(prefix.upper()):
                    suf = k_upper[plen:]
                    if suf.isdigit():
                        max_num = max(max_num, int(suf))
            candidate = f'{prefix}{max_num + 1:04d}'

        existing_upper.pop(old_kode.upper(), None)
        existing_upper[candidate.upper()] = aset.id
        aset.kode_aset = candidate
        aset.save(update_fields=['kode_aset'])


class Migration(migrations.Migration):

    dependencies = [
        ('aset', '0007_aset_garansi_berakhir_aset_garansi_mulai_and_more'),
    ]

    operations = [
        migrations.RunPython(migrate_kode_aset_to_dash, migrations.RunPython.noop),
    ]
