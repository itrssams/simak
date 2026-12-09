import re
from django.db import migrations
from django.utils import timezone

from aset.services import suggest_short_jenis_kode


def _next_available_kode_aset(Aset, prefix, year_int, exclude_id):
    year_prefix = f'{prefix}{year_int}-'
    existing = Aset.objects.filter(kode_aset__startswith=year_prefix).exclude(pk=exclude_id).values_list('kode_aset', flat=True)
    max_num = 0
    plen = len(year_prefix)
    for kd in existing:
        suf = kd[plen:]
        if suf.isdigit():
            max_num = max(max_num, int(suf))
    return f'{year_prefix}{max_num + 1:04d}'


def shorten_existing_jenis_codes(apps, schema_editor):
    AsetJenis = apps.get_model('aset', 'AsetJenis')
    Aset = apps.get_model('aset', 'Aset')
    AsetRiwayat = apps.get_model('aset', 'AsetRiwayat')

    all_jenis = list(AsetJenis.objects.select_related('kategori').order_by('id'))
    used_codes = set()
    to_update = []

    for j in all_jenis:
        cleaned = re.sub(r'[^A-Z0-9]', '', (j.kode or '').strip().upper())
        if cleaned and len(cleaned) <= 4 and cleaned == j.kode and cleaned not in used_codes:
            used_codes.add(cleaned)
        else:
            to_update.append(j)

    for j in to_update:
        old_kode = j.kode or ''
        cleaned = re.sub(r'[^A-Z0-9]', '', old_kode.strip().upper())
        if cleaned and len(cleaned) <= 4 and cleaned not in used_codes:
            new_kode = cleaned
        else:
            new_kode = suggest_short_jenis_kode(j.nama, used_codes=used_codes, current_kode=old_kode)
        used_codes.add(new_kode)

        if new_kode == old_kode:
            continue

        j.kode = new_kode
        j.save(update_fields=['kode'])

        kat_kode = j.kategori.kode if j.kategori_id else ''
        if not kat_kode:
            continue
        old_dash_upper = f'{kat_kode}-{old_kode}-'.upper()
        old_dot_upper = f'{kat_kode}.{old_kode}.'.upper()
        new_prefix = f'{kat_kode}-{new_kode}-'

        for aset in Aset.objects.filter(jenis_id=j.id).order_by('id'):
            cur = (aset.kode_aset or '').strip()
            cur_up = cur.upper()
            matched_len = None
            if cur_up.startswith(old_dash_upper):
                matched_len = len(old_dash_upper)
            elif cur_up.startswith(old_dot_upper):
                matched_len = len(old_dot_upper)
            if matched_len is None:
                continue

            rest = cur[matched_len:].replace('.', '-')
            candidate = f'{new_prefix}{rest}'
            if Aset.objects.filter(kode_aset__iexact=candidate).exclude(pk=aset.pk).exists():
                parts = rest.split('-')
                if len(parts) >= 2 and len(parts[0]) == 4 and parts[0].isdigit():
                    target_year = int(parts[0])
                elif aset.bulan_perolehan:
                    target_year = aset.bulan_perolehan.year
                elif aset.created_at:
                    target_year = aset.created_at.year
                else:
                    target_year = timezone.now().year
                new_kode_aset = _next_available_kode_aset(Aset, new_prefix, target_year, aset.pk)
            else:
                new_kode_aset = candidate

            if new_kode_aset == cur:
                continue

            aset.kode_aset = new_kode_aset
            aset.save(update_fields=['kode_aset'])
            AsetRiwayat.objects.create(
                aset_id=aset.id,
                aksi='update_data',
                status_kelayakan_lama=aset.status_kelayakan,
                status_kelayakan_baru=aset.status_kelayakan,
                catatan=(
                    f'Kode aset otomatis disesuaikan dari {cur} menjadi {new_kode_aset} '
                    f'(standarisasi singkatan Master Jenis maks. 4 huruf: {old_kode} -> {new_kode}).'
                ),
            )


class Migration(migrations.Migration):

    dependencies = [
        ('aset', '0014_seed_low_value_aset'),
    ]

    operations = [
        migrations.RunPython(shorten_existing_jenis_codes, reverse_code=migrations.RunPython.noop),
    ]
