from django.core.management.base import BaseCommand
from django.db import transaction

from aset.models import AsetRuangan
from aset.management.commands.seed_aset_excel import LOKASI_TO_UNIT_RUANGAN


def seed_standard_rooms(dry_run=False):
    renamed = 0
    for legacy_room in AsetRuangan.objects.filter(nama__iexact='Area poli'):
        if not AsetRuangan.objects.filter(nama__iexact='Area Tunggu Poli').exists():
            if not dry_run:
                legacy_room.nama = 'Area Tunggu Poli'
                legacy_room.save(update_fields=['nama'])
            renamed += 1

    room_names = ['Ruang Poli 1']
    seen_names = {'ruang poli 1'}
    for _, room_name in LOKASI_TO_UNIT_RUANGAN.values():
        key = ' '.join((room_name or '').split()).lower()
        if not key or key in seen_names:
            continue
        seen_names.add(key)
        room_names.append(room_name)

    created = 0
    existing = 0

    for room_name in room_names:
        already = AsetRuangan.objects.filter(nama__iexact=room_name).first()
        if already:
            existing += 1
            continue

        if not dry_run:
            AsetRuangan.objects.create(
                nama=room_name,
                is_active=True,
                keterangan='Ruangan standar rumah sakit.',
            )
        created += 1

    return {
        'renamed': renamed,
        'created': created,
        'existing': existing,
        'skipped': [],
        'total_rooms': AsetRuangan.objects.count(),
    }


class Command(BaseCommand):
    help = 'Seed master AsetRuangan standar (termasuk Area Tunggu Poli 2 & 3, 4 & 6) tanpa menyentuh data Aset'

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true', help='Simulasikan tanpa menyimpan ke database')

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        with transaction.atomic():
            res = seed_standard_rooms(dry_run=dry_run)
            if dry_run:
                transaction.set_rollback(True)

        self.stdout.write(
            f"Seed AsetRuangan selesai (dry_run={dry_run}): "
            f"created={res['created']}, existing={res['existing']}, renamed={res['renamed']}, total={res['total_rooms']}"
        )
        if res['skipped']:
            self.stdout.write(self.style.WARNING(f"Skipped (unit tidak ditemukan): {res['skipped']}"))
