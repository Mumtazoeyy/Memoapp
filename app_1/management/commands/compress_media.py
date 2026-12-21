import os
from django.core.management.base import BaseCommand
from app_1.image_utils import to_webp_content
from app_1.models import Item, Profile, ReadingItem


class Command(BaseCommand):
    help = "Kompres gambar lama Item, ReadingItem, dan Profile ke WebP"

    def handle(self, *args, **options):
        targets = [
            (Item, "image", (600, 900), 78),
            (ReadingItem, "image", (600, 900), 78),
            (Profile, "avatar", (400, 400), 80),
            (Profile, "cover", (1200, 600), 75),
        ]

        converted_count = 0
        skipped_count = 0

        for model, field_name, size, quality in targets:
            for obj in model.objects.all():
                field = getattr(obj, field_name, None)
                if not field or not field.name:
                    continue

                if field.name.lower().endswith(".webp"):
                    skipped_count += 1
                    continue

                old_path = None
                try:
                    old_path = field.path
                except Exception:
                    old_path = None

                if old_path and not os.path.exists(old_path):
                    skipped_count += 1
                    continue

                converted = to_webp_content(field, max_size=size, quality=quality)
                if not converted:
                    skipped_count += 1
                    continue

                new_name, content = converted
                field.save(new_name, content, save=False)
                model.objects.filter(pk=obj.pk).update(**{field_name: field.name})

                if old_path and os.path.exists(old_path) and old_path != field.path:
                    try:
                        os.remove(old_path)
                    except OSError:
                        pass

                converted_count += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Selesai. Terkompres: {converted_count}, dilewati: {skipped_count}"
            )
        )