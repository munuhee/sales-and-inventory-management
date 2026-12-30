"""Bill of materials and production views (managers only)."""
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect
from django.views import View
from django.views.generic import CreateView, DetailView, FormView, ListView

from accounts.permissions import ManagerRequiredMixin
from store.mixins import SearchMixin
from store.models import Item

from .forms import BomLineForm, ProductionRunForm
from .models import BomLine, ProductionRun
from .services import buildable_quantity, record_production, void_production


class BomView(ManagerRequiredMixin, FormView):
    """A product's parts list, with a form to add a part or change its quantity."""

    form_class = BomLineForm
    template_name = 'manufacturing/bom.html'

    def setup(self, request, *args, **kwargs):
        super().setup(request, *args, **kwargs)
        self.product = None

    def get_product(self):
        if self.product is None:
            self.product = get_object_or_404(Item, slug=self.kwargs['slug'])
        return self.product

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), 'instance': BomLine(product=self.get_product())}

    def get_context_data(self, **kwargs):
        lines = self.get_product().bom_lines.select_related('component')
        return super().get_context_data(
            product=self.get_product(), lines=lines, buildable=buildable_quantity(lines), **kwargs
        )

    def form_valid(self, form):
        part = form.cleaned_data['component']
        BomLine.objects.update_or_create(
            product=self.get_product(), component=part,
            defaults={'quantity': form.cleaned_data['quantity']},
        )
        messages.success(self.request, f'{part} saved.')
        return redirect('bom', slug=self.get_product().slug)


class BomLineDeleteView(ManagerRequiredMixin, View):
    http_method_names = ['post']

    def post(self, request, pk):
        line = get_object_or_404(BomLine.objects.select_related('product', 'component'), pk=pk)
        line.delete()
        messages.success(request, f'{line.component} removed.')
        return redirect('bom', slug=line.product.slug)


class ProductionListView(ManagerRequiredMixin, SearchMixin, ListView):
    model = ProductionRun
    template_name = 'manufacturing/production_list.html'
    context_object_name = 'runs'
    paginate_by = 20
    search_fields = ('product__name', 'note')

    def get_queryset(self):
        return super().get_queryset().select_related('product', 'created_by')


class ProductionDetailView(ManagerRequiredMixin, DetailView):
    queryset = ProductionRun.objects.select_related('product', 'created_by', 'voided_by')
    template_name = 'manufacturing/production_detail.html'
    context_object_name = 'run'

    def get_context_data(self, **kwargs):
        return super().get_context_data(parts=self.object.parts.select_related('item'), **kwargs)


class ProductionCreateView(ManagerRequiredMixin, CreateView):
    form_class = ProductionRunForm
    template_name = 'manufacturing/production_form.html'

    def get_initial(self):
        return {'product': self.request.GET.get('product')}

    def form_valid(self, form):
        try:
            run = record_production(user=self.request.user, **form.cleaned_data)
        except ValidationError as exc:
            form.add_error(None, exc)
            return self.form_invalid(form)
        messages.success(self.request, f'{run} made. Stock updated.')
        return redirect(run)


class ProductionVoidView(ManagerRequiredMixin, DetailView):
    model = ProductionRun
    template_name = 'manufacturing/production_void.html'

    def post(self, request, *args, **kwargs):
        run = self.get_object()
        try:
            void_production(run, user=request.user)
        except ValidationError as exc:
            messages.error(request, ' '.join(exc.messages))
        else:
            messages.success(request, 'Production run voided. Parts returned to stock.')
        return redirect(run)
