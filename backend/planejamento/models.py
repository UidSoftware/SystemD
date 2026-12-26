"""Planejamento orçamentário (Planejado x Realizado).

O planejado mora aqui; o realizado NUNCA é gravado: é calculado na hora a
partir de Receita/Despesa por competência (referencia_mes), com os mesmos
filtros do DRE (ver services/realizado.py). Assim os dois números batem
sempre e não existe segunda fonte da verdade pra divergir.

Nome do app é "planejamento" (e não "orcamento") de propósito: o app
"orcamentos" já existe e é a proposta comercial pro cliente.
"""
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q

from common.models import BaseModel


class StatusPlano(models.TextChoices):
    RASCUNHO  = 'RASCUNHO',  'Rascunho'
    APROVADO  = 'APROVADO',  'Aprovado'
    ARQUIVADO = 'ARQUIVADO', 'Arquivado'


class PlanoOrcamentario(BaseModel):
    ano         = models.PositiveSmallIntegerField(validators=[MinValueValidator(2000), MaxValueValidator(2100)])
    versao      = models.PositiveSmallIntegerField(default=1)
    status      = models.CharField(max_length=10, choices=StatusPlano.choices, default=StatusPlano.RASCUNHO)
    descricao   = models.CharField(max_length=200, blank=True)
    aprovado_em = models.DateTimeField(null=True, blank=True)
    aprovado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name='+',
    )
    created_by  = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name='+',
    )

    class Meta:
        db_table = 'fin_plano_orcamentario'
        ordering = ['-ano', '-versao']
        constraints = [
            models.UniqueConstraint(
                fields=['ano', 'versao'], condition=Q(is_active=True),
                name='plano_ano_versao_unico',
            ),
            # Só um plano vale por ano: aprovar uma versão nova arquiva a anterior.
            models.UniqueConstraint(
                fields=['ano'], condition=Q(is_active=True, status='APROVADO'),
                name='plano_um_aprovado_por_ano',
            ),
        ]

    @property
    def editavel(self):
        return self.status == StatusPlano.RASCUNHO

    def __str__(self):
        return f'Plano {self.ano} v{self.versao} ({self.status})'


class PlanoOrcamentarioItem(BaseModel):
    """Valor planejado de uma categoria (ou subcategoria) num mês.

    subcategoria nula = a categoria "geral", ou seja, o que não tem
    subcategoria. O total planejado da categoria é a soma da linha geral com
    as linhas de subcategoria (sem dupla contagem), mesmo critério do
    realizado: lançamento com subcategoria vai pra linha dela, sem
    subcategoria vai pra linha geral.
    """
    plano        = models.ForeignKey(PlanoOrcamentario, on_delete=models.PROTECT, related_name='itens')
    categoria    = models.ForeignKey('financeiro.Categoria', on_delete=models.PROTECT, related_name='+')
    subcategoria = models.ForeignKey(
        'financeiro.SubCategoria', null=True, blank=True,
        on_delete=models.PROTECT, related_name='+',
    )
    mes             = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(12)])
    valor_planejado = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal('0'),
        validators=[MinValueValidator(Decimal('0'))],
    )

    class Meta:
        db_table = 'fin_plano_orcamentario_item'
        ordering = ['categoria__nome', 'subcategoria__nome', 'mes']
        constraints = [
            models.UniqueConstraint(
                fields=['plano', 'categoria', 'subcategoria', 'mes'],
                condition=Q(is_active=True), nulls_distinct=False,
                name='plano_item_unico',
            ),
            models.CheckConstraint(condition=Q(mes__gte=1, mes__lte=12), name='plano_item_mes_valido'),
            models.CheckConstraint(condition=Q(valor_planejado__gte=0), name='plano_item_valor_nao_negativo'),
        ]

    def clean(self):
        if self.subcategoria_id and self.subcategoria.categoria_id != self.categoria_id:
            raise ValidationError({'subcategoria': 'Subcategoria não pertence a esta categoria.'})

    def __str__(self):
        return f'{self.plano} · {self.categoria} · {self.mes:02d} · {self.valor_planejado}'
