from django.conf import settings
from django.db import models

U = settings.AUTH_USER_MODEL

BLOCK_TYPES = ["hero", "promo_strip", "quick_links", "category_grid", "product_carousel", "promo_banner", "text_image",
               "faq", "info_strip", "text"]


class Page(models.Model):
    KINDS = [("home", "home"), ("page", "page"), ("legal", "legal"), ("landing", "landing"), ("blog", "blog")]
    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    slug = models.SlugField(max_length=120)
    kind = models.CharField(max_length=10, choices=KINDS, default="page")
    title_ar = models.CharField(max_length=200)
    title_en = models.CharField(max_length=200)
    seo_desc_ar = models.CharField(max_length=300, blank=True)
    seo_desc_en = models.CharField(max_length=300, blank=True)
    show_in_footer = models.BooleanField(default=False)
    approved_legal_text = models.BooleanField(default=False)  # legal pages must be approved before launch

    class Meta:
        constraints = [models.UniqueConstraint(fields=["company", "slug"], name="uniq_page_slug")]

    def __str__(self):
        return self.slug


class PageVersion(models.Model):
    STATE = [("draft", "draft"), ("in_review", "in_review"), ("published", "published"), ("archived", "archived")]
    page = models.ForeignKey(Page, on_delete=models.PROTECT, related_name="versions")
    version = models.PositiveIntegerField()
    blocks = models.JSONField(default=list)
    state = models.CharField(max_length=10, choices=STATE, default="draft")
    publish_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(U, on_delete=models.PROTECT, related_name="+")
    published_by = models.ForeignKey(U, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    note = models.CharField(max_length=200, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["page", "version"], name="uniq_page_version")]
        ordering = ["-version"]


class Redirect(models.Model):
    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    from_path = models.CharField(max_length=300)
    to_path = models.CharField(max_length=300)
    permanent = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["company", "from_path"], name="uniq_redirect")]


class SiteFlag(models.Model):
    company = models.OneToOneField("core.Company", on_delete=models.PROTECT)
    maintenance_mode = models.BooleanField(default=False)
    maintenance_message_ar = models.CharField(max_length=300, blank=True)
    maintenance_message_en = models.CharField(max_length=300, blank=True)
