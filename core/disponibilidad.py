"""Lógica de horarios: qué horas están ocupadas / libres para un barbero."""
from datetime import datetime, timedelta

from django.conf import settings
from django.utils import timezone

from .models import Reserva

# Estados que ocupan el horario del barbero
ESTADOS_OCUPAN = ['PENDIENTE', 'CONFIRMADA', 'ATENDIDA']
DIAS = ['Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb', 'Dom']


def config():
    return settings.HORARIO_ATENCION


def dia_abierto(fecha):
    return fecha.weekday() not in config()['dias_cerrados']


def ahora_local():
    return timezone.localtime().replace(tzinfo=None)


def ocupaciones(barbero, desde, hasta, excluir=None):
    """{fecha: [(inicio, fin), ...]} con las reservas que ocupan al barbero."""
    qs = (Reserva.objects
          .filter(barbero=barbero, fecha__range=(desde, hasta), estado__in=ESTADOS_OCUPAN)
          .select_related('servicio'))
    if excluir:
        qs = qs.exclude(pk=excluir)
    res = {}
    for r in qs:
        ini = datetime.combine(r.fecha, r.hora)
        res.setdefault(r.fecha, []).append((ini, ini + timedelta(minutes=r.servicio.duracion)))
    return res


def solapa(ini, fin, ocupados):
    return any(ini < f and i < fin for i, f in ocupados)


def hay_conflicto(barbero, fecha, hora, duracion, excluir=None):
    """Devuelve (inicio, fin) de la reserva que choca, o None."""
    ini = datetime.combine(fecha, hora)
    fin = ini + timedelta(minutes=duracion)
    for i, f in ocupaciones(barbero, fecha, fecha, excluir).get(fecha, []):
        if ini < f and i < fin:
            return i, f
    return None


def horas_validas(fecha, duracion):
    """Horas de inicio posibles ese día (según horario y duración del servicio)."""
    c = config()
    if not dia_abierto(fecha):
        return []
    t = datetime.combine(fecha, c['apertura'])
    cierre = datetime.combine(fecha, c['cierre'])
    dur, paso = timedelta(minutes=duracion), timedelta(minutes=c['intervalo'])
    out = []
    while t + dur <= cierre:
        out.append(t)
        t += paso
    return out


def slots_dia(fecha, ocupados, duracion, ignorar_pasado=False):
    ahora, dur = ahora_local(), timedelta(minutes=duracion)
    out = []
    for t in horas_validas(fecha, duracion):
        if solapa(t, t + dur, ocupados):
            estado = 'ocupado'
        elif not ignorar_pasado and t <= ahora:
            estado = 'pasado'
        else:
            estado = 'libre'
        out.append({'hora': t.strftime('%H:%M'), 'estado': estado})
    return out


def resumen_dias(barbero, duracion, desde, n=21, excluir=None, ignorar_pasado=False):
    ocup = ocupaciones(barbero, desde, desde + timedelta(days=n - 1), excluir)
    out = []
    for k in range(n):
        f = desde + timedelta(days=k)
        if not dia_abierto(f):
            estado, libres = 'cerrado', 0
        else:
            libres = sum(1 for s in slots_dia(f, ocup.get(f, []), duracion, ignorar_pasado)
                         if s['estado'] == 'libre')
            estado = 'lleno' if libres == 0 else ('pocos' if libres <= 3 else 'libre')
        out.append({'fecha': f.isoformat(), 'texto': f'{DIAS[f.weekday()]} {f.day}',
                    'estado': estado, 'libres': libres})
    return out
