from rest_framework import serializers

from .models import PlanoOrcamentario


class PlanoOrcamentarioSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(source='pk', read_only=True)
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    aprovado_por_nome = serializers.CharField(source='aprovado_por.nome', read_only=True, default=None)
    editavel = serializers.BooleanField(read_only=True)

    class Meta:
        model = PlanoOrcamentario
        fields = [
            'id', 'ano', 'versao', 'status', 'status_display', 'descricao', 'editavel',
            'aprovado_em', 'aprovado_por', 'aprovado_por_nome', 'created_at', 'updated_at',
        ]
        read_only_fields = ['versao', 'status', 'aprovado_em', 'aprovado_por', 'created_at', 'updated_at']

    def validate_ano(self, value):
        if self.instance is not None and value != self.instance.ano:
            raise serializers.ValidationError('O ano do plano não pode ser alterado.')
        return value
