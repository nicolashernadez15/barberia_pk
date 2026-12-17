"""Vistas de la sección de clientes (portal)."""
from datetime import datetime

from . import disponibilidad as disp
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import PerfilForm, ReservaClienteForm
from .models import Reserva
from .permisos import cliente_required


@cliente_required
def portal_inicio(request):
    cliente, hoy = request.cliente, timezone.localdate()
    reservas = cliente.reservas.select_related('barbero', 'servicio')
    proximas = reservas.filter(fecha__gte=hoy, estado__in=['PENDIENTE', 'CONFIRMADA']).order_by('fecha', 'hora')
    historial = reservas.exclude(pk__in=proximas.values('pk')).order_by('-fecha', '-hora')[:6]
    return render(request, 'portal/inicio.html', {
        'cliente': cliente, 'proximas': proximas, 'historial': historial,
        'fotos': cliente.fotos.filter(visible_cliente=True)[:4],
        'visitas': reservas.filter(estado='ATENDIDA').count(),
    })


@cliente_required
def portal_reservar(request):
    form = ReservaClienteForm(request.POST or None, cliente=request.cliente)
    if request.method == 'POST' and form.is_valid():
        r = form.save()
        messages.success(request, f'¡Reserva registrada para el {r.fecha:%d-%m-%Y} a las {r.hora:%H:%M}! '
                                  'El local la confirmará pronto.')
        return redirect('portal_inicio')
    return render(request, 'portal/reservar.html', {'form': form})


@cliente_required
@require_POST
def portal_cancelar(request, pk):
    r = get_object_or_404(Reserva, pk=pk, cliente=request.cliente)
    if r.estado in ('PENDIENTE', 'CONFIRMADA') and datetime.combine(r.fecha, r.hora) > disp.ahora_local():
        r.estado = 'CANCELADA'
        r.save(update_fields=['estado'])
        messages.success(request, 'Reserva cancelada.')
    else:
        messages.error(request, 'Esta reserva ya no se puede cancelar.')
    return redirect('portal_inicio')


@cliente_required
def portal_fotos(request):
    return render(request, 'portal/fotos.html', {
        'fotos': request.cliente.fotos.filter(visible_cliente=True).select_related('barbero')})


@cliente_required
def portal_perfil(request):
    form = PerfilForm(request.POST or None, instance=request.cliente)
    if request.method == 'POST' and form.is_valid():
        c = form.save()
        u = request.user
        u.first_name, u.last_name = c.nombre, c.apellido
        u.save(update_fields=['first_name', 'last_name'])
        messages.success(request, 'Datos actualizados.')
        return redirect('portal_perfil')
    return render(request, 'portal/perfil.html', {'form': form})
