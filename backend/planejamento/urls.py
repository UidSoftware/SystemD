from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import PlanoOrcamentarioViewSet

router = DefaultRouter()
router.register('planos-orcamentarios', PlanoOrcamentarioViewSet, basename='planos-orcamentarios')

urlpatterns = [path('', include(router.urls))]
