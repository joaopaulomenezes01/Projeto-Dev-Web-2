from django.core.cache import cache
from django.db import transaction
from django.db.models.signals import post_delete, post_save, pre_save
from django.dispatch import receiver

from .mensageria import publicar_evento
from .models import HistoricoOrdem, OrdemServico


@receiver(pre_save, sender=OrdemServico)
def guardar_status_anterior(sender, instance, **kwargs):
    if instance.pk:
        instance._status_anterior = (
            OrdemServico.objects.filter(pk=instance.pk).values_list("status", flat=True).first()
        )
    else:
        instance._status_anterior = None


@receiver(post_save, sender=OrdemServico)
def registrar_historico(sender, instance, created, **kwargs):
    if created or instance._status_anterior != instance.status:
        HistoricoOrdem.objects.create(ordem=instance, status=instance.status)
        transaction.on_commit(lambda: publicar_evento(instance))


@receiver(post_save, sender=OrdemServico)
def invalidar_cache_apos_salvar_ordem(sender, instance, **kwargs):
    cache.delete("ordens_por_status")


@receiver(post_delete, sender=OrdemServico)
def invalidar_cache_apos_excluir_ordem(sender, instance, **kwargs):
    cache.delete("ordens_por_status")