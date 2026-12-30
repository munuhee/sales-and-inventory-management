from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from InventoryMS.test_utils import make_item, make_user
from store.models import Item

from .models import BomLine, ProductionRun
from .services import record_production, void_production


class ManufacturingTestCase(TestCase):
    def setUp(self):
        self.manager = make_user('manager', role='EX')
        self.table = make_item('Table', quantity=1)
        self.leg = make_item('Leg', quantity=10)
        self.top = make_item('Top', quantity=5)
        self.client.force_login(self.manager)

    def add_bom(self):
        BomLine.objects.create(product=self.table, component=self.leg, quantity=4)
        BomLine.objects.create(product=self.table, component=self.top, quantity=1)

    def make(self, quantity):
        return record_production(product=self.table, quantity=quantity, user=self.manager)

    def assertStock(self, table, leg, top):
        stock = [Item.objects.get(pk=i.pk).quantity for i in (self.table, self.leg, self.top)]
        self.assertEqual(stock, [table, leg, top])


class ProductionServiceTests(ManufacturingTestCase):
    def test_uses_parts_and_adds_finished_goods(self):
        self.add_bom()
        run = self.make(2)
        self.assertStock(3, 2, 3)
        self.assertEqual({p.item: p.quantity for p in run.parts.all()}, {self.leg: 8, self.top: 2})

    def test_short_parts_change_nothing(self):
        self.add_bom()
        with self.assertRaisesMessage(ValidationError, 'Leg (10 available, 12 needed)'):
            self.make(3)
        self.assertStock(1, 10, 5)
        self.assertFalse(ProductionRun.objects.exists())

    def test_needs_a_bom_and_a_positive_quantity(self):
        with self.assertRaisesMessage(ValidationError, 'no bill of materials'):
            self.make(1)
        self.add_bom()
        for quantity in (0, -1):
            with self.subTest(quantity=quantity), self.assertRaises(ValidationError):
                self.make(quantity)

    def test_void_returns_the_parts_used_even_if_the_bom_changed(self):
        self.add_bom()
        run = self.make(2)
        BomLine.objects.filter(component=self.leg).update(quantity=1)
        void_production(run, user=self.manager)
        self.assertStock(1, 10, 5)
        with self.assertRaisesMessage(ValidationError, 'already been voided'):
            void_production(run, user=self.manager)
        self.assertStock(1, 10, 5)

    def test_cannot_void_once_finished_goods_are_gone(self):
        self.add_bom()
        run = self.make(2)
        Item.adjust_stock(self.table.pk, -2)
        with self.assertRaises(ValidationError):
            void_production(run, user=self.manager)
        self.assertStock(1, 2, 3)
        run.refresh_from_db()
        self.assertFalse(run.is_voided)


class BomTests(ManufacturingTestCase):
    def save_part(self, product, part, quantity=1):
        return self.client.post(
            reverse('bom', args=[product.slug]), {'component': part.pk, 'quantity': quantity}
        )

    def test_add_change_and_remove_a_part(self):
        self.save_part(self.table, self.leg, 3)
        self.save_part(self.table, self.leg, 4)
        line = self.table.bom_lines.get()
        self.assertEqual(line.quantity, 4)
        self.assertContains(self.client.get(reverse('bom', args=[self.table.slug])), 'can make 2')
        self.client.post(reverse('bom-line-delete', args=[line.pk]))
        self.assertFalse(self.table.bom_lines.exists())

    def test_rejects_itself_loops_and_zero(self):
        self.save_part(self.table, self.top)
        self.save_part(self.top, self.leg)
        self.assertContains(self.save_part(self.leg, self.table), 'is itself made from')
        self.assertEqual(self.save_part(self.leg, self.leg).status_code, 200)
        self.assertEqual(self.save_part(self.table, self.leg, 0).status_code, 200)
        self.assertEqual(BomLine.objects.count(), 2)
        with self.assertRaises(ValidationError):
            BomLine(product=self.leg, component=self.leg, quantity=1).full_clean()

    def test_part_in_use_cannot_be_deleted(self):
        self.add_bom()
        response = self.client.post(reverse('product-delete', args=[self.leg.slug]), follow=True)
        self.assertContains(response, 'cannot be deleted')
        self.assertTrue(Item.objects.filter(pk=self.leg.pk).exists())


class ProductionPageTests(ManufacturingTestCase):
    def test_make_and_void_through_the_pages(self):
        self.add_bom()
        url = reverse('production-create')
        self.assertContains(
            self.client.get(url, {'product': self.table.pk}), f'value="{self.table.pk}" selected'
        )
        self.assertContains(
            self.client.post(url, {'product': self.table.pk, 'quantity': 9}), 'Not enough parts'
        )
        response = self.client.post(url, {'product': self.table.pk, 'quantity': 2}, follow=True)
        self.assertContains(response, 'Parts used')
        run = ProductionRun.objects.get()
        self.assertEqual(run.created_by, self.manager)
        for name, args in (('production-list', []), ('production-void', [run.pk])):
            self.assertContains(self.client.get(reverse(name, args=args)), 'Table')
        response = self.client.post(reverse('production-void', args=[run.pk]), follow=True)
        self.assertContains(response, 'Voided')
        self.assertStock(1, 10, 5)

    def test_pages_render_empty(self):
        for name, args in (('production-list', []), ('production-create', []), ('bom', [self.table.slug])):
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(name, args=args)).status_code, 200)

    def test_operatives_see_parts_but_cannot_manage(self):
        self.add_bom()
        run = self.make(1)
        line = self.table.bom_lines.first()
        self.client.force_login(make_user('op'))
        response = self.client.get(reverse('product-detail', args=[self.table.slug]))
        self.assertContains(response, 'Made from')
        self.assertNotContains(response, reverse('bom', args=[self.table.slug]))
        for name, args in (
            ('production-list', []), ('production-create', []), ('bom', [self.table.slug]),
            ('production-detail', [run.pk]), ('production-void', [run.pk]),
            ('bom-line-delete', [line.pk]),
        ):
            with self.subTest(name=name):
                self.assertEqual(self.client.post(reverse(name, args=args)).status_code, 403)
        self.assertStock(2, 6, 4)
