from django.contrib import admin

from .models import PlanoOrcamentario, PlanoOrcamentarioItem


@admin.register(PlanoOrcamentario)
class PlanoOrcamentarioAdmin(admin.ModelAdmin):
    list_display = ('ano', 'versao', 'status', 'is_active', 'aprovado_em')
    list_filter = ('ano', 'status', 'is_active')

    def has_delete_permission(self, request, obj=None):
        return False  # soft delete only


@admin.register(PlanoOrcamentarioItem)
class PlanoOrcamentarioItemAdmin(admin.ModelAdmin):
    list_display = ('plano', 'categoria', 'subcategoria', 'mes', 'valor_planejado', 'is_active')
    list_filter = ('plano', 'mes')

    def has_delete_permission(self, request, obj=None):
        return False  # soft delete only
