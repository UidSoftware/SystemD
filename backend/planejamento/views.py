from datetime import date
from decimal import Decimal, InvalidOperation

from django.db import IntegrityError
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet

from usuarios.permissions import IsAdminOrFinanceiro, IsAdminOrFinanceiroOrContabilidade

from .models import PlanoOrcamentario, StatusPlano
from .serializers import PlanoOrcamentarioSerializer
from .services import plano as svc
from .services.comparativo import LIMITE_PADRAO, montar_comparativo, montar_grade

ACOES_LEITURA = ('list', 'retrieve', 'comparativo')


class PlanoOrcamentarioViewSet(ModelViewSet):
    """Plano orçamentário anual (Planejado x Realizado por competência).

    Leitura (lista, grade, comparativo): ADMIN, FINANCEIRO e CONTABILIDADE.
    Escrita: ADMIN e FINANCEIRO. Plano APROVADO/ARQUIVADO é imutável.
    """
    serializer_class = PlanoOrcamentarioSerializer
    filterset_fields = ['ano', 'status']
    http_method_names = ['get', 'post', 'patch', 'put', 'delete', 'head', 'options']

    def get_queryset(self):
        return PlanoOrcamentario.objects.filter(is_active=True).select_related('aprovado_por')

    def get_permissions(self):
        # get_permissions ignora permission_classes do @action: tratar aqui.
        leitura = self.action in ACOES_LEITURA or (self.action == 'grade' and self.request.method == 'GET')
        return [IsAdminOrFinanceiroOrContabilidade()] if leitura else [IsAdminOrFinanceiro()]

    def perform_create(self, serializer):
        ano = serializer.validated_data['ano']
        serializer.save(versao=svc.proxima_versao(ano), created_by=self.request.user)

    def create(self, request, *args, **kwargs):
        try:
            return super().create(request, *args, **kwargs)
        except IntegrityError:
            return Response({'detail': 'Já existe um plano com essa versão para o ano. Tente de novo.'}, status=409)

    def update(self, request, *args, **kwargs):
        plano = self.get_object()
        if not plano.editavel:
            return self._bloqueado()
        return super().update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        plano = self.get_object()
        if plano.status == StatusPlano.APROVADO:
            return Response({'detail': 'Plano aprovado não pode ser excluído. Aprove outra versão antes.'}, status=400)
        plano.is_active = False
        plano.save(update_fields=['is_active', 'updated_at'])
        plano.itens.filter(is_active=True).update(is_active=False)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @staticmethod
    def _bloqueado(msg=None):
        return Response({'detail': msg or 'Plano aprovado ou arquivado não pode ser alterado. Crie uma nova versão.'}, status=400)

    @action(detail=True, methods=['get', 'put'])
    def grade(self, request, pk=None):
        plano = self.get_object()
        if request.method == 'PUT':
            try:
                criados, atualizados = svc.gravar_grade(plano, request.data.get('itens'))
            except svc.PlanoBloqueado as e:
                return self._bloqueado(str(e))
            except svc.DadosInvalidos as e:
                return Response({'detail': str(e)}, status=400)
            plano.refresh_from_db()
        dados = montar_grade(plano)
        dados['plano'] = PlanoOrcamentarioSerializer(plano).data
        return Response(dados)

    @action(detail=True, methods=['get'])
    def comparativo(self, request, pk=None):
        plano = self.get_object()
        try:
            hoje = date.today()
            mes_padrao = hoje.month if hoje.year == plano.ano else 12
            mes = int(request.query_params.get('mes', mes_padrao))
            limite = Decimal(request.query_params.get('limite', LIMITE_PADRAO))
        except (ValueError, InvalidOperation):
            return Response({'detail': 'Parâmetros mes/limite inválidos.'}, status=400)
        if not 1 <= mes <= 12 or limite < 0:
            return Response({'detail': 'mes deve ser 1 a 12 e limite >= 0.'}, status=400)
        return Response(montar_comparativo(plano, mes, limite))

    @action(detail=True, methods=['post'])
    def aprovar(self, request, pk=None):
        try:
            plano = svc.aprovar(self.get_object(), request.user)
        except svc.PlanoBloqueado:
            return self._bloqueado('Só um plano em rascunho pode ser aprovado.')
        return Response(PlanoOrcamentarioSerializer(plano).data)

    @action(detail=True, methods=['post'], url_path='nova-versao')
    def nova_versao(self, request, pk=None):
        try:
            novo = svc.nova_versao(self.get_object(), request.user)
        except IntegrityError:
            return Response({'detail': 'Conflito ao numerar a versão. Tente de novo.'}, status=409)
        return Response(PlanoOrcamentarioSerializer(novo).data, status=201)

    @action(detail=True, methods=['post'], url_path='copiar-realizado')
    def copiar_realizado(self, request, pk=None):
        plano = self.get_object()
        try:
            ano_base = int(request.data.get('ano_base') or plano.ano - 1)
            svc.copiar_realizado(plano, ano_base)
        except svc.PlanoBloqueado as e:
            return self._bloqueado(str(e))
        except (TypeError, ValueError):
            return Response({'detail': 'ano_base inválido.'}, status=400)
        dados = montar_grade(plano)
        dados['plano'] = PlanoOrcamentarioSerializer(plano).data
        return Response(dados)

    @action(detail=True, methods=['post'])
    def reajustar(self, request, pk=None):
        plano = self.get_object()
        try:
            svc.reajustar(plano, request.data.get('percentual'), request.data.get('lado') or None)
        except svc.PlanoBloqueado as e:
            return self._bloqueado(str(e))
        except svc.DadosInvalidos as e:
            return Response({'detail': str(e)}, status=400)
        dados = montar_grade(plano)
        dados['plano'] = PlanoOrcamentarioSerializer(plano).data
        return Response(dados)
