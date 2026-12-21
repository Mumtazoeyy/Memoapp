import os
from django.db import models, transaction
from django.contrib.auth.models import User
from django.db.models.signals import post_save, post_migrate, m2m_changed, pre_save, post_delete
from django.dispatch import receiver
from django.apps import apps
from django.utils import timezone
from django.utils.text import slugify

from .image_utils import to_webp_content

from django.conf import settings
from django.core.files.storage import FileSystemStorage


def _ext_or_default(filename, default=".webp"):
    ext = os.path.splitext(filename or "")[1].lower()
    return ext if ext else default

backup_storage = FileSystemStorage(
    location=os.path.join(settings.MEDIA_ROOT, "import_backups"),
    base_url=f"{settings.MEDIA_URL.rstrip('/')}/import_backups/",
)

def avatar_upload_to(instance, filename):
    username = slugify(getattr(instance.user, "username", "") or f"user_{instance.user_id}")
    return f"avatars/avatar_{username}.webp"


def cover_upload_to(instance, filename):
    username = slugify(getattr(instance.user, "username", "") or f"user_{instance.user_id}")
    return f"covers/cover_{username}.webp"


def item_cover_upload_to(instance, filename):
    title_slug = slugify(instance.title or "") or f"item_{instance.pk or 'new'}"
    return f"item_covers/{title_slug}.webp"


def reading_cover_upload_to(instance, filename):
    title_slug = slugify(instance.title or "") or "reading"
    pk_part = f"_{instance.pk}" if instance.pk else ""
    return f"reading_covers/u{instance.user_id}_{title_slug}{pk_part}.webp"

def backup_upload_to(instance, filename):
    username = slugify(getattr(instance.user, "username", "") or f"user_{instance.user_id}")
    date_str = timezone.localdate().strftime("%Y%m%d")
    ext = _ext_or_default(filename, ".zip")
    return f"backup_{username}_{date_str}{ext}"


def _apply_webp_if_needed(instance, field_name, size, quality):
    if getattr(instance, "_skip_webp_convert", False):
        return

    field = getattr(instance, field_name, None)
    if not field:
        return

    current_name = (field.name or "").strip()
    if current_name.lower().endswith(".webp"):
        return

    should_convert = False
    if not instance.pk:
        should_convert = True
    else:
        old_name = (
            type(instance)
            .objects.filter(pk=instance.pk)
            .values_list(field_name, flat=True)
            .first()
        )
        if old_name != current_name:
            should_convert = True

    if should_convert:
        converted = to_webp_content(field, max_size=size, quality=quality)
        if converted:
            new_name, content = converted
            field.save(new_name, content, save=False)


# Model Master (Dikelola Admin/Staff)
class Item(models.Model):
    title = models.CharField(max_length=200)

    alternative_title = models.TextField(
        blank=True,
        default='',
        help_text='Pisahkan beberapa judul alternatif dengan koma atau baris baru.'
    )

    chapters = models.IntegerField(default=0)
    season = models.CharField(max_length=10, default='-', blank=True, null=True)

    status = models.ForeignKey('Status', on_delete=models.SET_DEFAULT, default=1)
    Type = models.ForeignKey('Type', on_delete=models.SET_DEFAULT, default=1)
    tags = models.ManyToManyField('Tag', blank=True)

    synopsis = models.TextField(default='-', blank=True, null=True)
    image = models.ImageField(upload_to=item_cover_upload_to, blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        _apply_webp_if_needed(self, "image", (600, 900), 78)
        super().save(*args, **kwargs)

    @property
    def total_users_enrolled(self):
        return ReadingItem.objects.filter(title=self.title).count()

    @property
    def user_ratings_list(self):
        return ReadingItem.objects.filter(title=self.title).exclude(rating='-').exclude(rating='')

    @property
    def rating_counts(self):
        ratings = ReadingItem.objects.filter(title=self.title).exclude(rating='-').exclude(rating='')
        counts = {}
        for r in ratings:
            counts[r.rating] = counts.get(r.rating, 0) + 1
        return counts


class Type(models.Model):
    name = models.CharField(max_length=100, unique=True)

    class Meta:
        verbose_name_plural = "Type"
        ordering = ['name']

    def __str__(self):
        return self.name


class Status(models.Model):
    name = models.CharField(max_length=50, unique=True)

    class Meta:
        verbose_name_plural = "Statuses"
        ordering = ['id']

    def __str__(self):
        return self.name


class ImportHistory(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, db_index=True)
    filename = models.CharField(max_length=255)
    file = models.FileField(storage=backup_storage,upload_to=backup_upload_to,null=True,blank=True,)
    imported_at = models.DateTimeField(auto_now_add=True)
    total_items = models.IntegerField()
    status = models.CharField(max_length=50, default="Success")

    def __str__(self):
        return f"{self.filename} - {self.imported_at.strftime('%Y-%m-%d %H:%M')}"


class Tag(models.Model):
    name = models.CharField(max_length=50, unique=True)

    class Meta:
        verbose_name_plural = "Tags"
        ordering = ['name']

    def __str__(self):
        return self.name


class ReadingItem(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='reading_items', db_index=True)
    title = models.CharField(max_length=200)
    alternative_title = models.TextField(blank=True, default='', help_text='Judul alternatif item')
    favorit = models.BooleanField(default=False)
    chapters = models.IntegerField(default=0)
    season = models.CharField(max_length=10, default='-', blank=True, null=True)
    status = models.ForeignKey(Status, on_delete=models.SET_DEFAULT, default=1, related_name='items')
    rating = models.CharField(max_length=10, default='-')
    Type = models.ForeignKey(Type, on_delete=models.SET_DEFAULT, default=1, related_name='items')
    tags = models.ManyToManyField(Tag, related_name='items', blank=True)
    synopsis = models.TextField(default='-', blank=True, null=True)
    notes = models.CharField(max_length=255, default='-', blank=True, null=True)
    image = models.ImageField(upload_to=reading_cover_upload_to, blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_edited_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        _apply_webp_if_needed(self, "image", (600, 900), 78)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.title


class Profile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    avatar = models.ImageField(upload_to=avatar_upload_to, blank=True, null=True)
    cover = models.ImageField(upload_to=cover_upload_to, blank=True, null=True)
    display_name = models.CharField(max_length=100, blank=True)
    bio = models.TextField(blank=True, null=True)
    location = models.CharField(max_length=100, blank=True, null=True)
    website = models.URLField(blank=True, null=True)
    social = models.CharField(max_length=100, blank=True, null=True)
    reminder_email = models.EmailField(blank=True, null=True)
    reminder_frequency = models.IntegerField(default=30)
    last_reminder_sent = models.DateTimeField(blank=True, null=True)

    def save(self, *args, **kwargs):
        _apply_webp_if_needed(self, "avatar", (400, 400), 80)
        _apply_webp_if_needed(self, "cover", (1200, 600), 75)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.user.username}'s Profile"


# --- SIGNAL DATA OTOMATIS & TAG ---

@receiver(post_migrate)
def create_initial_data(sender, **kwargs):
    if sender.name == 'app_1':
        Type = apps.get_model('app_1', 'Type')
        Status = apps.get_model('app_1', 'Status')
        Tag = apps.get_model('app_1', 'Tag')
        Item = apps.get_model('app_1', 'Item')

        Type.objects.update_or_create(id=1, defaults={'name': 'No Type'})
        Status.objects.update_or_create(id=1, defaults={'name': 'No Status'})
        Tag.objects.update_or_create(id=1, defaults={'name': 'No Tag'})

        for item in Item.objects.filter(tags__isnull=True):
            item.tags.add(1)


@receiver(m2m_changed, sender=Item.tags.through)
def manage_tags(sender, instance, action, pk_set, **kwargs):
    if action == "post_add":
        current_tags = set(instance.tags.values_list('id', flat=True))
        if len(current_tags) > 1 and 1 in current_tags:
            instance.tags.remove(1)
    elif action == "post_remove":
        if not instance.tags.exists():
            instance.tags.add(1)


@receiver(post_save, sender=User)
def create_user_profile(sender, instance, created, **kwargs):
    if created:
        Profile.objects.create(user=instance)


@receiver(post_save, sender=User)
def save_user_profile(sender, instance, **kwargs):
    instance.profile.save()


@receiver(m2m_changed, sender=ReadingItem.tags.through)
def manage_reading_item_tags(sender, instance, action, pk_set, **kwargs):
    if action == "post_add":
        current_tags = set(instance.tags.values_list('id', flat=True))
        if len(current_tags) > 1 and 1 in current_tags:
            instance.tags.remove(1)
    elif action == "post_remove":
        if not instance.tags.exists():
            instance.tags.add(1)


# --- CLEANUP FILE LAMA (DENGAN CEK REFERENSI) ---

def _is_file_still_referenced(file_name, exclude_model=None, exclude_pk=None):
    if not file_name:
        return False

    checks = [
        (Item, "image"),
        (ReadingItem, "image"),
        (Profile, "avatar"),
        (Profile, "cover"),
    ]

    for model, field_name in checks:
        qs = model.objects.filter(**{field_name: file_name})
        if exclude_model is model and exclude_pk is not None:
            qs = qs.exclude(pk=exclude_pk)
        if qs.exists():
            return True
    return False


def _delete_storage_file_if_unused(storage, file_name, model=None, pk=None):
    if not file_name or not storage:
        return
    if _is_file_still_referenced(file_name, exclude_model=model, exclude_pk=pk):
        return
    try:
        storage.delete(file_name)
    except Exception:
        pass


def _schedule_cleanup_after_commit(storage, file_name, model, pk, field_name):
    if not file_name or not storage:
        return

    def _cleanup():
        current_name = (
            model.objects.filter(pk=pk)
            .values_list(field_name, flat=True)
            .first()
            or ""
        )
        if current_name == file_name:
            return
        _delete_storage_file_if_unused(storage, file_name, model=model, pk=pk)

    transaction.on_commit(_cleanup)


@receiver(pre_save, sender=Item)
@receiver(pre_save, sender=ReadingItem)
def capture_old_item_image_before_save(sender, instance, **kwargs):
    instance._old_image_name = ""
    instance._old_image_storage = None
    if not instance.pk:
        return
    old = sender.objects.filter(pk=instance.pk).only("image").first()
    if old and old.image:
        instance._old_image_name = old.image.name
        instance._old_image_storage = old.image.storage


@receiver(post_save, sender=Item)
@receiver(post_save, sender=ReadingItem)
def cleanup_replaced_item_image(sender, instance, **kwargs):
    old_name = getattr(instance, "_old_image_name", "")
    old_storage = getattr(instance, "_old_image_storage", None)
    instance._old_image_name = ""
    instance._old_image_storage = None
    if old_name and old_storage:
        _schedule_cleanup_after_commit(old_storage, old_name, sender, instance.pk, "image")


@receiver(post_delete, sender=Item)
@receiver(post_delete, sender=ReadingItem)
def cleanup_item_image_on_delete(sender, instance, **kwargs):
    if instance.image:
        _delete_storage_file_if_unused(instance.image.storage, instance.image.name, model=sender, pk=instance.pk)


@receiver(pre_save, sender=Profile)
def capture_old_profile_images_before_save(sender, instance, **kwargs):
    instance._old_profile_files = {}
    if not instance.pk:
        return
    old = sender.objects.filter(pk=instance.pk).only("avatar", "cover").first()
    if not old:
        return
    for field_name in ("avatar", "cover"):
        f = getattr(old, field_name)
        if f:
            instance._old_profile_files[field_name] = (f.name, f.storage)


@receiver(post_save, sender=Profile)
def cleanup_replaced_profile_images(sender, instance, **kwargs):
    old_files = getattr(instance, "_old_profile_files", {}) or {}
    instance._old_profile_files = {}
    for field_name, (old_name, old_storage) in old_files.items():
        _schedule_cleanup_after_commit(old_storage, old_name, sender, instance.pk, field_name)


@receiver(post_delete, sender=Profile)
def cleanup_profile_images_on_delete(sender, instance, **kwargs):
    for field_name in ("avatar", "cover"):
        f = getattr(instance, field_name)
        if f:
            _delete_storage_file_if_unused(f.storage, f.name, model=sender, pk=instance.pk)