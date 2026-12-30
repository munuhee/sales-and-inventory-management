from django import forms

from store.models import Item

from .models import BomLine, ProductionRun


class BomLineForm(forms.ModelForm):
    """Add a part to a BOM. The instance must already have its product set."""

    class Meta:
        model = BomLine
        fields = ['component', 'quantity']
        widgets = {
            'component': forms.Select(attrs={'class': 'form-select'}),
            'quantity': forms.NumberInput(attrs={'class': 'form-control', 'min': 1, 'step': 1}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['component'].queryset = Item.objects.exclude(pk=self.instance.product_id)
        self.fields['component'].empty_label = 'Choose a part'


class ProductionRunForm(forms.ModelForm):
    class Meta:
        model = ProductionRun
        fields = ['product', 'quantity', 'note']
        widgets = {
            'product': forms.Select(attrs={'class': 'form-select'}),
            'quantity': forms.NumberInput(attrs={'class': 'form-control', 'min': 1, 'step': 1}),
            'note': forms.TextInput(attrs={'class': 'form-control'}),
        }
        help_texts = {'product': 'Only products with a bill of materials are listed.'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        products = Item.objects.filter(bom_lines__isnull=False).distinct()
        self.fields['product'].queryset = products
        self.fields['product'].empty_label = 'Choose a product'
        self.has_products = products.exists()
