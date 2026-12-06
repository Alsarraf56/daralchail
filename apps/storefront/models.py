from django.db import models


class Favourite(models.Model):
    """A product a signed-in customer saved for later (guests keep theirs in the session until they sign in)."""
    customer = models.ForeignKey("sales.Customer", on_delete=models.CASCADE, related_name="favourites")
    product = models.ForeignKey("catalog.Product", on_delete=models.CASCADE, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["customer", "product"], name="uniq_favourite")]
        indexes = [models.Index(fields=["customer", "-created_at"])]
