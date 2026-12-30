from django.urls import path

from . import views

urlpatterns = [
    path('bom/<slug:slug>/', views.BomView.as_view(), name='bom'),
    path('bom-line/<int:pk>/delete/', views.BomLineDeleteView.as_view(), name='bom-line-delete'),

    path('production/', views.ProductionListView.as_view(), name='production-list'),
    path('new-production/', views.ProductionCreateView.as_view(), name='production-create'),
    path('production/<int:pk>/', views.ProductionDetailView.as_view(), name='production-detail'),
    path('production/<int:pk>/void/', views.ProductionVoidView.as_view(), name='production-void'),
]
