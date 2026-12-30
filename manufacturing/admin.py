from django.contrib import admin

from .models import BomLine, ProductionPart, ProductionRun


@admin.register(BomLine)
class BomLineAdmin(admin.ModelAdmin):
    list_display = ('product', 'component', 'quantity')
    search_fields = ('product__name', 'component__name')
    list_select_related = ('product', 'component')


class ProductionPartInline(admin.TabularInline):
    model = ProductionPart
    extra = 0
    can_delete = False
    readonly_fields = ('item', 'quantity')

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(ProductionRun)
class ProductionRunAdmin(admin.ModelAdmin):
    """Read only: runs are recorded and voided in the app so stock stays in step."""
    list_display = ('product', 'quantity', 'status', 'created_at', 'created_by')
    search_fields = ('product__name', 'note')
    list_filter = ('status', 'created_at')
    list_select_related = ('product', 'created_by')
    inlines = [ProductionPartInline]

    def get_readonly_fields(self, request, obj=None):
        return [f.name for f in self.model._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
