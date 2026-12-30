"""
Production business logic. Parts leave stock and finished goods enter it in
one transaction, with every stock row locked.
"""
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from store.models import InsufficientStock, Item

from .models import MAX_QUANTITY, ProductionPart, ProductionRun


def buildable_quantity(lines):
    """How many units the parts in stock allow. ``lines`` are BomLines."""
    return min((line.component.quantity // line.quantity for line in lines), default=0)


def _lock_items(item_ids):
    """Lock stock rows in a stable order (as sales do) to avoid deadlocks."""
    return {
        item.pk: item
        for item in Item.objects.select_for_update().filter(pk__in=item_ids).order_by('pk')
    }


def record_production(*, product, quantity, user, note=''):
    """
    Make ``quantity`` units of ``product`` from its BOM. Raises
    ValidationError, and changes nothing, if there is no BOM or a part is short.
    """
    if not 1 <= quantity <= MAX_QUANTITY:
        raise ValidationError(f'Quantity must be between 1 and {MAX_QUANTITY}.')
    with transaction.atomic():
        needed = {
            line.component_id: line.quantity * quantity for line in product.bom_lines.all()
        }
        if not needed:
            raise ValidationError(f'{product} has no bill of materials.')
        locked = _lock_items([product.pk, *needed])
        short = [
            f'{locked[pk].name} ({locked[pk].quantity} available, {amount} needed)'
            for pk, amount in needed.items() if locked[pk].quantity < amount
        ]
        if short:
            raise InsufficientStock(f'Not enough parts: {", ".join(short)}.')

        run = ProductionRun.objects.create(
            product=product, quantity=quantity, note=note, created_by=user,
        )
        ProductionPart.objects.bulk_create([
            ProductionPart(run=run, item_id=pk, quantity=amount) for pk, amount in needed.items()
        ])
        for pk, amount in needed.items():
            Item.adjust_stock(pk, -amount)
        Item.adjust_stock(product.pk, quantity)
    return run


def void_production(run, *, user):
    """
    Undo a run: remove the finished goods and return the parts. Fails if the
    finished goods are no longer in stock, for example because they were sold.
    """
    with transaction.atomic():
        run = ProductionRun.objects.select_for_update().get(pk=run.pk)
        if run.is_voided:
            raise ValidationError('This production run has already been voided.')
        parts = list(run.parts.all())
        _lock_items([run.product_id, *(part.item_id for part in parts)])
        Item.adjust_stock(run.product_id, -run.quantity)
        for part in parts:
            Item.adjust_stock(part.item_id, part.quantity)
        run.status = ProductionRun.STATUS_VOIDED
        run.voided_at = timezone.now()
        run.voided_by = user
        run.save(update_fields=['status', 'voided_at', 'voided_by'])
    return run
