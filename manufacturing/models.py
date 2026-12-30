"""
Bills of materials and production runs.

A bill of materials (BOM) lists the parts, and how many of each, that go into
one unit of a product. Both sides are ordinary inventory items, so a part can
itself be a manufactured product (a sub-assembly).
"""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.urls import reverse

from store.models import Item

MAX_QUANTITY = 100000
QUANTITY_VALIDATORS = [MinValueValidator(1), MaxValueValidator(MAX_QUANTITY)]


class BomLine(models.Model):
    """One part in a product's bill of materials."""

    product = models.ForeignKey(Item, on_delete=models.CASCADE, related_name='bom_lines')
    component = models.ForeignKey(
        Item, on_delete=models.PROTECT, related_name='used_in', verbose_name='Part'
    )
    quantity = models.PositiveIntegerField(
        default=1, validators=QUANTITY_VALIDATORS, verbose_name='Quantity per unit'
    )

    class Meta:
        ordering = ['component__name']
        verbose_name = 'BOM line'
        constraints = [
            models.UniqueConstraint(fields=['product', 'component'], name='unique_bom_component'),
        ]

    def __str__(self):
        return f'{self.product}: {self.quantity} x {self.component}'

    def clean(self):
        if not self.product_id or not self.component_id:
            return
        if self.product_id == self.component_id:
            raise ValidationError({'component': 'A product cannot be a part of itself.'})
        # Walk down the part's own BOM: it must never lead back to the product.
        seen = set()
        pending = {self.component_id}
        while pending:
            seen |= pending
            pending = set(
                BomLine.objects.filter(product_id__in=pending).values_list('component_id', flat=True)
            ) - seen
        if self.product_id in seen:
            raise ValidationError({
                'component': f'{self.component} is itself made from {self.product}.'
            })


class ProductionRun(models.Model):
    """
    A completed production run. Created and voided only through
    manufacturing.services, which keeps stock in step. Runs are voided, never
    deleted, so the history stays intact.
    """

    STATUS_COMPLETED = 'C'
    STATUS_VOIDED = 'V'
    STATUS_CHOICES = [(STATUS_COMPLETED, 'Completed'), (STATUS_VOIDED, 'Voided')]

    product = models.ForeignKey(Item, on_delete=models.PROTECT, related_name='production_runs')
    quantity = models.PositiveIntegerField(
        default=1, validators=QUANTITY_VALIDATORS, verbose_name='Quantity to make'
    )
    note = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='production_runs',
    )
    status = models.CharField(max_length=1, choices=STATUS_CHOICES, default=STATUS_COMPLETED)
    voided_at = models.DateTimeField(null=True, blank=True)
    voided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='production_runs_voided',
    )

    class Meta:
        ordering = ['-created_at', '-id']

    def __str__(self):
        return f'{self.quantity} x {self.product}'

    def get_absolute_url(self):
        return reverse('production-detail', kwargs={'pk': self.pk})

    @property
    def is_voided(self):
        return self.status == self.STATUS_VOIDED


class ProductionPart(models.Model):
    """
    Parts used by a run, copied from the BOM at the time so that later BOM
    changes do not alter history or what a void returns to stock.
    """

    run = models.ForeignKey(ProductionRun, on_delete=models.CASCADE, related_name='parts')
    item = models.ForeignKey(Item, on_delete=models.PROTECT, related_name='production_parts')
    quantity = models.PositiveIntegerField(help_text='Total used by the run.')

    class Meta:
        ordering = ['item__name']

    def __str__(self):
        return f'{self.quantity} x {self.item}'
