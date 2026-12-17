import calendar
import math
from datetime import date, datetime, timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth import login
from django.http import FileResponse, Http404, JsonResponse
from django.contrib.messages.views import SuccessMessageMixin
from django.db.models import Count, Q, Sum
from django.db.models.functions import Coalesce, ExtractHour, ExtractMonth, ExtractWeekDay
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.html import format_html
from django.views.decorators.http import require_POST
from django.views.generic import (CreateView, DeleteView, DetailView,
                                  ListView, UpdateView)

from . import disponibilidad as disp
from .forms import (BarberoForm, ClienteForm, CobroForm, FotoCorteForm, GastoForm,
                    RegistroForm, ReservaForm, ServicioForm)
from .models import Barbero, Cliente, FotoCorte, Gasto, Reserva, Servicio
from .permisos import StaffRequiredMixin, staff_required

# Ingreso real de una reserva: monto cobrado, o el precio del servicio si no se registró
INGRESO = Coalesce('monto', 'servicio__precio')

ESTADO_COLOR = {
    'PENDIENTE': 'warning text-dark',
    'CONFIRMADA': 'primary',
    'ATENDIDA': 'success',
    'CANCELADA': 'secondary',
    'NO_ASISTIO': 'danger',
}


def badge(texto, color):
    return format_html('<span class="badge bg-{}">{}</span>', color, texto)


def si_no(valor):
    return badge('Activo', 'success') if valor else badge('Inactivo', 'secondary')


def parse_fecha(valor, default):
    try:
        return date.fromisoformat(valor)
    except (TypeError, ValueError):
        return default


# ---------------------------------------------------------------- Dashboard
@staff_required
def dashboard(request):
    hoy = timezone.localdate()
    inicio_mes = hoy.replace(day=1)
    proximas = (Reserva.objects
                .filter(fecha__gte=hoy, estado__in=['PENDIENTE', 'CONFIRMADA'])
                .select_related('cliente', 'barbero', 'servicio')
                .order_by('fecha', 'hora')[:8])
    ingresos_mes = (Reserva.objects
                    .filter(estado='ATENDIDA', fecha__gte=inicio_mes, fecha__lte=hoy)
                    .aggregate(t=Sum(INGRESO))['t'] or 0)
    gastos_mes = (Gasto.objects.filter(ambito='NEGOCIO', fecha__gte=inicio_mes, fecha__lte=hoy)
                  .aggregate(t=Sum('monto'))['t'] or 0)
    context = {
        'gastos_mes': gastos_mes,
        'utilidad_mes': ingresos_mes - gastos_mes,
        'clientes': Cliente.objects.count(),
        'barberos': Barbero.objects.filter(activo=True).count(),
        'servicios': Servicio.objects.filter(activo=True).count(),
        'reservas': Reserva.objects.count(),
        'reservas_hoy': Reserva.objects.filter(fecha=hoy).exclude(
            estado__in=['CANCELADA', 'NO_ASISTIO']).count(),
        'ingresos_mes': ingresos_mes,
        'proximas': proximas,
        'estado_color': ESTADO_COLOR,
    }
    return render(request, 'core/dashboard.html', context)


# ------------------------------------------------------------ CRUD genérico
class ListaBase(StaffRequiredMixin, ListView):
    template_name = 'core/lista.html'
    paginate_by = 15
    titulo = ''
    encabezados = []
    campos_busqueda = []
    url_crear = url_editar = url_eliminar = ''
    url_detalle = None

    def get_queryset(self):
        qs = super().get_queryset()
        q = self.request.GET.get('q', '').strip()
        if q and self.campos_busqueda:
            cond = Q()
            for campo in self.campos_busqueda:
                cond |= Q(**{f'{campo}__icontains': q})
            qs = qs.filter(cond)
        return qs

    def celdas(self, obj):
        raise NotImplementedError

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        params = self.request.GET.copy()
        params.pop('page', None)
        ctx.update(
            titulo=self.titulo, encabezados=self.encabezados,
            url_crear=self.url_crear, url_editar=self.url_editar,
            url_eliminar=self.url_eliminar, url_detalle=self.url_detalle,
            q=self.request.GET.get('q', ''), querystring=params.urlencode(),
            filas=[{'obj': o, 'celdas': self.celdas(o)} for o in ctx['object_list']],
        )
        return ctx


class FormBase(StaffRequiredMixin, SuccessMessageMixin):
    template_name = 'core/form.html'
    titulo = ''
    url_volver = ''

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.update(titulo=self.titulo, url_volver=self.url_volver)
        return ctx


class EliminarBase(StaffRequiredMixin, DeleteView):
    template_name = 'core/confirmar_eliminar.html'
    advertencia = ''
    url_volver = ''

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.update(advertencia=self.advertencia, url_volver=self.url_volver,
                   volver_url=self.get_volver_url())
        return ctx

    def get_volver_url(self):
        return None

    def form_valid(self, form):
        messages.success(self.request, 'Registro eliminado correctamente.')
        return super().form_valid(form)


# ----------------------------------------------------------------- Clientes
class ClienteLista(ListaBase):
    model = Cliente
    ordering = ['nombre', 'apellido']
    titulo = 'Clientes'
    encabezados = ['Nombre', 'Teléfono', 'Email', 'Registro', 'Cuenta']
    campos_busqueda = ['nombre', 'apellido', 'telefono', 'email']
    url_crear, url_editar = 'cliente_crear', 'cliente_editar'
    url_eliminar, url_detalle = 'cliente_eliminar', 'cliente_detalle'

    def celdas(self, c):
        return [f'{c.nombre} {c.apellido}', c.telefono, c.email or '—',
                c.fecha_registro.strftime('%d-%m-%Y'),
                badge('Con cuenta', 'success') if c.usuario_id else badge('Sin cuenta', 'secondary')]


class ClienteDetalle(StaffRequiredMixin, DetailView):
    model = Cliente
    template_name = 'core/cliente_detalle.html'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        reservas = self.object.reservas.select_related(
            'barbero', 'servicio').order_by('-fecha', '-hora')
        ctx['reservas'] = reservas
        ctx['total_gastado'] = reservas.filter(estado='ATENDIDA').aggregate(
            t=Sum(INGRESO))['t'] or 0
        ctx['estado_color'] = ESTADO_COLOR
        ctx['fotos'] = self.object.fotos.all()[:6]
        ctx['total_fotos'] = self.object.fotos.count()
        return ctx


class ClienteCrear(FormBase, CreateView):
    model, form_class = Cliente, ClienteForm
    titulo, url_volver = 'Nuevo cliente', 'cliente_lista'
    success_url = reverse_lazy('cliente_lista')
    success_message = 'Cliente creado correctamente.'


class ClienteEditar(FormBase, UpdateView):
    model, form_class = Cliente, ClienteForm
    titulo, url_volver = 'Editar cliente', 'cliente_lista'
    success_url = reverse_lazy('cliente_lista')
    success_message = 'Cliente actualizado correctamente.'


class ClienteEliminar(EliminarBase):
    model = Cliente
    success_url = reverse_lazy('cliente_lista')
    url_volver = 'cliente_lista'
    advertencia = 'También se eliminarán todas las reservas de este cliente.'


# ----------------------------------------------------------------- Barberos
class BarberoLista(ListaBase):
    model = Barbero
    ordering = ['nombre', 'apellido']
    titulo = 'Barberos'
    encabezados = ['Nombre', 'Teléfono', 'Especialidad', 'Estado']
    campos_busqueda = ['nombre', 'apellido', 'telefono', 'especialidad']
    url_crear, url_editar, url_eliminar = 'barbero_crear', 'barbero_editar', 'barbero_eliminar'

    def celdas(self, b):
        return [f'{b.nombre} {b.apellido}', b.telefono, b.especialidad or '—', si_no(b.activo)]


class BarberoCrear(FormBase, CreateView):
    model, form_class = Barbero, BarberoForm
    titulo, url_volver = 'Nuevo barbero', 'barbero_lista'
    success_url = reverse_lazy('barbero_lista')
    success_message = 'Barbero creado correctamente.'


class BarberoEditar(FormBase, UpdateView):
    model, form_class = Barbero, BarberoForm
    titulo, url_volver = 'Editar barbero', 'barbero_lista'
    success_url = reverse_lazy('barbero_lista')
    success_message = 'Barbero actualizado correctamente.'


class BarberoEliminar(EliminarBase):
    model = Barbero
    success_url = reverse_lazy('barbero_lista')
    url_volver = 'barbero_lista'
    advertencia = ('También se eliminarán sus reservas. '
                   'Si solo dejó de trabajar, mejor márquelo como inactivo.')


# ---------------------------------------------------------------- Servicios
class ServicioLista(ListaBase):
    model = Servicio
    ordering = ['nombre']
    titulo = 'Servicios'
    encabezados = ['Servicio', 'Duración', 'Precio', 'Estado']
    campos_busqueda = ['nombre', 'descripcion']
    url_crear, url_editar, url_eliminar = 'servicio_crear', 'servicio_editar', 'servicio_eliminar'

    def celdas(self, s):
        return [s.nombre, f'{s.duracion} min', f"${s.precio:,}".replace(',', '.'), si_no(s.activo)]


class ServicioCrear(FormBase, CreateView):
    model, form_class = Servicio, ServicioForm
    titulo, url_volver = 'Nuevo servicio', 'servicio_lista'
    success_url = reverse_lazy('servicio_lista')
    success_message = 'Servicio creado correctamente.'


class ServicioEditar(FormBase, UpdateView):
    model, form_class = Servicio, ServicioForm
    titulo, url_volver = 'Editar servicio', 'servicio_lista'
    success_url = reverse_lazy('servicio_lista')
    success_message = 'Servicio actualizado correctamente.'


class ServicioEliminar(EliminarBase):
    model = Servicio
    success_url = reverse_lazy('servicio_lista')
    url_volver = 'servicio_lista'
    advertencia = ('También se eliminarán las reservas con este servicio. '
                   'Si ya no se ofrece, mejor márquelo como inactivo.')


# ----------------------------------------------------------------- Reservas
class ReservaLista(ListaBase):
    model = Reserva
    template_name = 'core/reserva_lista.html'
    titulo = 'Reservas'
    encabezados = ['Fecha', 'Hora', 'Cliente', 'Barbero', 'Servicio', 'Estado']
    campos_busqueda = ['cliente__nombre', 'cliente__apellido',
                       'barbero__nombre', 'servicio__nombre']
    url_crear, url_editar, url_eliminar = 'reserva_crear', 'reserva_editar', 'reserva_eliminar'

    def get_queryset(self):
        qs = (super().get_queryset()
              .select_related('cliente', 'barbero', 'servicio')
              .order_by('-fecha', '-hora'))
        g = self.request.GET
        if g.get('fecha'):
            qs = qs.filter(fecha=parse_fecha(g['fecha'], None))
        if g.get('estado'):
            qs = qs.filter(estado=g['estado'])
        if g.get('barbero', '').isdigit():
            qs = qs.filter(barbero_id=g['barbero'])
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        g = self.request.GET
        ctx.update(estados=Reserva.ESTADOS, barberos=Barbero.objects.all(),
                   f_fecha=g.get('fecha', ''), f_estado=g.get('estado', ''),
                   f_barbero=g.get('barbero', ''))
        return ctx

    def celdas(self, r):
        return [r.fecha.strftime('%d-%m-%Y'), r.hora.strftime('%H:%M'),
                str(r.cliente), str(r.barbero), r.servicio.nombre,
                badge(r.get_estado_display(), ESTADO_COLOR[r.estado])]


class ReservaCrear(FormBase, CreateView):
    model, form_class = Reserva, ReservaForm
    titulo, url_volver = 'Nueva reserva', 'reserva_lista'
    success_url = reverse_lazy('reserva_lista')
    success_message = 'Reserva creada correctamente.'
    template_name = 'core/reserva_form.html'

    def get_initial(self):
        initial = super().get_initial()
        initial['fecha'] = timezone.localdate()
        g = self.request.GET
        for campo in ('cliente', 'barbero'):
            if g.get(campo, '').isdigit():
                initial[campo] = g[campo]
        if g.get('fecha'):
            initial['fecha'] = parse_fecha(g['fecha'], initial['fecha'])
        if g.get('hora'):
            initial['hora'] = g['hora']
        return initial


class ReservaEditar(FormBase, UpdateView):
    model, form_class = Reserva, ReservaForm
    titulo, url_volver = 'Editar reserva', 'reserva_lista'
    success_url = reverse_lazy('reserva_lista')
    success_message = 'Reserva actualizada correctamente.'
    template_name = 'core/reserva_form.html'


class ReservaEliminar(EliminarBase):
    model = Reserva
    success_url = reverse_lazy('reserva_lista')
    url_volver = 'reserva_lista'


@staff_required
@require_POST
def reserva_cambiar_estado(request, pk, estado):
    reserva = get_object_or_404(Reserva, pk=pk)
    if estado not in dict(Reserva.ESTADOS):
        messages.error(request, 'Estado no válido.')
    else:
        reserva.estado = estado
        reserva.save(update_fields=['estado'])
        messages.success(request, f'Reserva marcada como {reserva.get_estado_display().lower()}.')
    return redirect(request.POST.get('next') or 'reserva_lista')


# ------------------------------------------------------------ Cobro y boleta
@staff_required
def reserva_cobrar(request, pk):
    reserva = get_object_or_404(Reserva.objects.select_related('cliente', 'barbero', 'servicio'), pk=pk)
    if reserva.estado in ('CANCELADA', 'NO_ASISTIO'):
        messages.error(request, 'No se puede cobrar una reserva cancelada o con inasistencia.')
        return redirect('reserva_lista')
    form = CobroForm(request.POST or None, initial={
        'metodo_pago': reserva.metodo_pago or 'EFECTIVO', 'monto': reserva.monto_final})
    if request.method == 'POST' and form.is_valid():
        reserva.estado = 'ATENDIDA'
        reserva.metodo_pago = form.cleaned_data['metodo_pago']
        reserva.monto = form.cleaned_data['monto']
        reserva.save(update_fields=['estado', 'metodo_pago', 'monto'])
        messages.success(request, 'Cobro registrado. Boleta lista para imprimir.')
        return redirect(reverse('reserva_boleta', args=[reserva.pk]) + '?auto=1')
    return render(request, 'core/form.html', {
        'form': form, 'titulo': 'Cobrar reserva', 'url_volver': 'reserva_lista',
        'subtitulo': f'{reserva.cliente} · {reserva.servicio.nombre} · '
                     f'{reserva.fecha:%d-%m-%Y} {reserva.hora:%H:%M} · atiende {reserva.barbero}',
    })


@staff_required
def reserva_boleta(request, pk):
    reserva = get_object_or_404(Reserva.objects.select_related('cliente', 'barbero', 'servicio'), pk=pk)
    if reserva.estado != 'ATENDIDA':
        messages.warning(request, 'Cobra la reserva primero para poder imprimir la boleta.')
        return redirect('reserva_cobrar', pk=pk)
    return render(request, 'core/boleta.html', {
        'r': reserva, 'negocio': settings.NEGOCIO, 'numero': f'{reserva.pk:06d}',
        'ahora': timezone.localtime(), 'auto': request.GET.get('auto') == '1',
        'ajuste': reserva.monto_final - reserva.servicio.precio,
        'ajuste_abs': abs(reserva.monto_final - reserva.servicio.precio),
    })


# ------------------------------------------------------------------- Gastos
def parse_mes(valor):
    try:
        anio, mes = (int(x) for x in valor.split('-'))
        return date(anio, mes, 1)
    except (ValueError, AttributeError):
        return None


class GastoLista(ListaBase):
    model = Gasto
    template_name = 'core/gasto_lista.html'
    titulo = 'Gastos'
    encabezados = ['Fecha', 'Categoría', 'Descripción', 'Ámbito', 'Pago', 'Monto']
    campos_busqueda = ['descripcion']
    url_crear, url_editar, url_eliminar = 'gasto_crear', 'gasto_editar', 'gasto_eliminar'

    def filtros(self):
        g = self.request.GET
        mes = parse_mes(g['mes']) if 'mes' in g else timezone.localdate().replace(day=1)
        return mes, g.get('categoria', ''), g.get('ambito', '')

    def get_queryset(self):
        qs = super().get_queryset()
        mes, categoria, ambito = self.filtros()
        if mes:
            qs = qs.filter(fecha__year=mes.year, fecha__month=mes.month)
        if categoria:
            qs = qs.filter(categoria=categoria)
        if ambito:
            qs = qs.filter(ambito=ambito)
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        mes, categoria, ambito = self.filtros()
        qs = self.object_list
        ctx.update(
            categorias=Gasto.CATEGORIAS, ambitos=Gasto.AMBITOS,
            f_mes=mes.strftime('%Y-%m') if mes else '', f_categoria=categoria, f_ambito=ambito,
            total=qs.aggregate(t=Sum('monto'))['t'] or 0,
            total_negocio=qs.filter(ambito='NEGOCIO').aggregate(t=Sum('monto'))['t'] or 0,
            total_personal=qs.filter(ambito='PERSONAL').aggregate(t=Sum('monto'))['t'] or 0,
        )
        return ctx

    def celdas(self, g):
        return [g.fecha.strftime('%d-%m-%Y'), g.get_categoria_display(), g.descripcion or '—',
                badge(g.get_ambito_display(), 'dark' if g.ambito == 'NEGOCIO' else 'info text-dark'),
                g.get_metodo_pago_display() or '—', f"${g.monto:,}".replace(',', '.')]


class GastoCrear(FormBase, CreateView):
    model, form_class = Gasto, GastoForm
    titulo, url_volver = 'Registrar gasto', 'gasto_lista'
    success_url = reverse_lazy('gasto_lista')
    success_message = 'Gasto registrado correctamente.'


class GastoEditar(FormBase, UpdateView):
    model, form_class = Gasto, GastoForm
    titulo, url_volver = 'Editar gasto', 'gasto_lista'
    success_url = reverse_lazy('gasto_lista')
    success_message = 'Gasto actualizado correctamente.'


class GastoEliminar(EliminarBase):
    model = Gasto
    success_url = reverse_lazy('gasto_lista')
    url_volver = 'gasto_lista'


# ------------------------------------------------------------- Caja / Reportes
@staff_required
def caja(request):
    hoy = timezone.localdate()
    desde = parse_fecha(request.GET.get('desde'), hoy)
    hasta = parse_fecha(request.GET.get('hasta'), hoy)
    atendidas = (Reserva.objects.filter(estado='ATENDIDA', fecha__range=(desde, hasta))
                 .select_related('cliente', 'barbero', 'servicio')
                 .order_by('-fecha', '-hora'))
    total = atendidas.aggregate(t=Sum(INGRESO))['t'] or 0
    por_barbero = (atendidas.values('barbero__nombre', 'barbero__apellido')
                   .annotate(n=Count('id'), total=Sum(INGRESO))
                   .order_by('-total'))
    nombres_metodo = dict(Reserva.METODOS_PAGO)
    por_metodo = [{'metodo': nombres_metodo.get(m['metodo_pago'], 'Sin registrar'), 'n': m['n'], 'total': m['total']}
                  for m in atendidas.values('metodo_pago').annotate(
                      n=Count('id'), total=Sum(INGRESO)).order_by('-total')]
    gastos_rango = (Gasto.objects.filter(ambito='NEGOCIO', fecha__range=(desde, hasta))
                    .aggregate(t=Sum('monto'))['t'] or 0)
    return render(request, 'core/caja.html', {
        'por_metodo': por_metodo, 'gastos_rango': gastos_rango, 'saldo': total - gastos_rango,
        'desde': desde, 'hasta': hasta, 'atendidas': atendidas,
        'total': total, 'cantidad': atendidas.count(), 'por_barbero': por_barbero,
    })


def _con_porcentaje(filas, clave):
    maximo = max((f[clave] or 0 for f in filas), default=0)
    for f in filas:
        f['pct'] = round((f[clave] or 0) * 100 / maximo) if maximo else 0
    return filas


@staff_required
def reportes(request):
    hoy = timezone.localdate()
    desde = parse_fecha(request.GET.get('desde'), hoy - timedelta(days=30))
    hasta = parse_fecha(request.GET.get('hasta'), hoy)
    rango = Reserva.objects.filter(fecha__range=(desde, hasta))
    atendidas = rango.filter(estado='ATENDIDA')

    nombres = dict(Reserva.ESTADOS)
    por_estado = [{'estado': nombres[e['estado']], 'n': e['n'], 'color': ESTADO_COLOR[e['estado']]}
                  for e in rango.values('estado').annotate(n=Count('id')).order_by('-n')]

    top_servicios = _con_porcentaje(list(
        atendidas.values('servicio__nombre')
        .annotate(n=Count('id'), total=Sum(INGRESO)).order_by('-n')[:5]), 'n')
    top_barberos = _con_porcentaje(list(
        atendidas.values('barbero__nombre', 'barbero__apellido')
        .annotate(n=Count('id'), total=Sum(INGRESO)).order_by('-total')[:5]), 'total')
    top_clientes = list(
        atendidas.values('cliente__nombre', 'cliente__apellido')
        .annotate(n=Count('id'), total=Sum(INGRESO)).order_by('-n', '-total')[:5])

    total_reservas = rango.count()
    canceladas = rango.filter(estado__in=['CANCELADA', 'NO_ASISTIO']).count()
    return render(request, 'core/reportes.html', {
        'desde': desde, 'hasta': hasta, 'total_reservas': total_reservas,
        'ingresos': atendidas.aggregate(t=Sum(INGRESO))['t'] or 0,
        'atendidas_n': atendidas.count(),
        'tasa_cancelacion': round(canceladas * 100 / total_reservas) if total_reservas else 0,
        'por_estado': por_estado, 'top_servicios': top_servicios,
        'top_barberos': top_barberos, 'top_clientes': top_clientes,
    })


# ------------------------------------------------------------- Estadísticas
MESES = ['Ene', 'Feb', 'Mar', 'Abr', 'May', 'Jun', 'Jul', 'Ago', 'Sep', 'Oct', 'Nov', 'Dic']
DIAS_SEMANA = ['Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb', 'Dom']


def variacion(actual, anterior):
    """% de cambio respecto al período anterior (None si no hay base)."""
    if not anterior:
        return None
    return round((actual - anterior) * 100 / anterior)


@staff_required
def estadisticas(request):
    hoy = timezone.localdate()
    try:
        anio, mes = (int(x) for x in request.GET.get('mes', '').split('-'))
        date(anio, mes, 1)
    except (ValueError, TypeError):
        anio, mes = hoy.year, hoy.month

    barbero_id = request.GET.get('barbero', '')
    base = Reserva.objects.all()
    if barbero_id.isdigit():
        base = base.filter(barbero_id=barbero_id)
    modo = request.GET.get('modo', 'atendidas')
    if modo == 'agendadas':      # incluye pendientes y confirmadas (proyección)
        estados_modo = ['PENDIENTE', 'CONFIRMADA', 'ATENDIDA']
    else:
        modo, estados_modo = 'atendidas', ['ATENDIDA']
    atendidas = base.filter(estado__in=estados_modo)
    todas_ing = Reserva.objects.filter(estado__in=estados_modo)   # sin filtro de barbero (para utilidad)

    dias_mes = calendar.monthrange(anio, mes)[1]
    mes_ini, mes_fin = date(anio, mes, 1), date(anio, mes, dias_mes)
    prev_fin = mes_ini - timedelta(days=1)
    prev_ini = prev_fin.replace(day=1)

    del_mes = atendidas.filter(fecha__range=(mes_ini, mes_fin))
    del_prev = atendidas.filter(fecha__range=(prev_ini, prev_fin))
    cortes = del_mes.count()
    ingresos = del_mes.aggregate(t=Sum(INGRESO))['t'] or 0
    cortes_prev = del_prev.count()
    ingresos_prev = del_prev.aggregate(t=Sum(INGRESO))['t'] or 0

    # --- Cortes e ingresos por día del mes seleccionado
    por_dia = {r['fecha'].day: r for r in del_mes.values('fecha').annotate(
        n=Count('id'), total=Sum(INGRESO))}
    cortes_dia = [por_dia.get(d, {}).get('n', 0) for d in range(1, dias_mes + 1)]
    ingresos_dia = [por_dia.get(d, {}).get('total', 0) or 0 for d in range(1, dias_mes + 1)]
    mejor_dia = max(por_dia.items(), key=lambda x: x[1]['n'], default=None)
    dias_transcurridos = min(hoy.day, dias_mes) if (anio, mes) == (hoy.year, hoy.month) else dias_mes

    # --- Cortes e ingresos por mes del año
    por_mes = {r['m']: r for r in atendidas.filter(fecha__year=anio).annotate(
        m=ExtractMonth('fecha')).values('m').annotate(n=Count('id'), total=Sum(INGRESO))}
    cortes_mes = [por_mes.get(m, {}).get('n', 0) for m in range(1, 13)]
    ingresos_mes = [por_mes.get(m, {}).get('total', 0) or 0 for m in range(1, 13)]
    mejor_mes = max(range(12), key=lambda i: ingresos_mes[i]) if any(ingresos_mes) else None

    # --- Día de la semana y hora (todo el año)
    del_anio = atendidas.filter(fecha__year=anio)
    sem = {r['d']: r['n'] for r in del_anio.annotate(d=ExtractWeekDay('fecha'))
           .values('d').annotate(n=Count('id'))}
    # Django: 1 = domingo ... 7 = sábado  ->  ordenamos lunes a domingo
    cortes_semana = [sem.get(d, 0) for d in (2, 3, 4, 5, 6, 7, 1)]
    horas = {r['h']: r['n'] for r in del_anio.annotate(h=ExtractHour('hora'))
             .values('h').annotate(n=Count('id'))}
    horas_rango = range(min(horas, default=9), max(horas, default=19) + 1)
    cortes_hora = [horas.get(h, 0) for h in horas_rango]

    # --- Servicios, barberos y clientes del mes
    servicios = list(del_mes.values('servicio__nombre').annotate(
        n=Count('id'), total=Sum(INGRESO)).order_by('-n'))
    barberos_stats = list(del_mes.values('barbero__nombre', 'barbero__apellido').annotate(
        n=Count('id'), total=Sum(INGRESO)).order_by('-total'))
    top_clientes = list(del_mes.values('cliente__nombre', 'cliente__apellido').annotate(
        n=Count('id'), total=Sum(INGRESO)).order_by('-n', '-total')[:5])

    # --- Clientes: nuevos vs recurrentes
    ids_mes = set(del_mes.values_list('cliente_id', flat=True))
    recurrentes = (Reserva.objects.filter(estado='ATENDIDA', fecha__lt=mes_ini, cliente_id__in=ids_mes)
                   .values('cliente_id').distinct().count()) if ids_mes else 0
    nuevos_registrados = Cliente.objects.filter(
        fecha_registro__year=anio, fecha_registro__month=mes).count()
    nuevos_por_mes = {r['m']: r['n'] for r in Cliente.objects.filter(fecha_registro__year=anio)
                      .annotate(m=ExtractMonth('fecha_registro')).values('m').annotate(n=Count('id'))}

    # --- Finanzas: ingresos vs gastos (los gastos no se asignan por barbero)
    nombres_cat = dict(Gasto.CATEGORIAS)
    ing_total_mes = [0] * 12
    for r in todas_ing.filter(fecha__year=anio).annotate(m=ExtractMonth('fecha')).values('m').annotate(
            total=Sum(INGRESO)):
        ing_total_mes[r['m'] - 1] = r['total'] or 0
    g_neg_mes, g_per_mes = [0] * 12, [0] * 12
    for r in Gasto.objects.filter(fecha__year=anio).annotate(m=ExtractMonth('fecha')).values(
            'm', 'ambito').annotate(t=Sum('monto')):
        (g_neg_mes if r['ambito'] == 'NEGOCIO' else g_per_mes)[r['m'] - 1] = r['t'] or 0
    utilidad_mes = [i - g for i, g in zip(ing_total_mes, g_neg_mes)]

    gastos_del_mes = Gasto.objects.filter(fecha__range=(mes_ini, mes_fin))
    gastos_neg = g_neg_mes[mes - 1]
    gastos_per = g_per_mes[mes - 1]
    gastos_neg_prev = (Gasto.objects.filter(ambito='NEGOCIO', fecha__range=(prev_ini, prev_fin))
                       .aggregate(t=Sum('monto'))['t'] or 0)
    ingresos_negocio = ing_total_mes[mes - 1]
    utilidad = ingresos_negocio - gastos_neg
    ticket_negocio = round(ingresos_negocio / todas_ing.filter(fecha__range=(mes_ini, mes_fin)).count()) \
        if ingresos_negocio else 0
    cat_stats = [{'nombre': nombres_cat[c['categoria']], 'ambito': c['ambito'], 't': c['t']}
                 for c in gastos_del_mes.values('categoria', 'ambito').annotate(t=Sum('monto')).order_by('-t')]
    nombres_metodo = dict(Reserva.METODOS_PAGO)
    metodos = [{'nombre': nombres_metodo.get(m['metodo_pago'], 'Sin registrar'), 'n': m['n'], 't': m['t'] or 0}
               for m in del_mes.values('metodo_pago').annotate(n=Count('id'), t=Sum(INGRESO)).order_by('-t')]

    # --- Asistencia
    mes_total = base.filter(fecha__range=(mes_ini, mes_fin))
    n_total = mes_total.count()
    n_cancel = mes_total.filter(estado='CANCELADA').count()
    n_noshow = mes_total.filter(estado='NO_ASISTIO').count()
    perdidas = mes_total.filter(estado__in=['CANCELADA', 'NO_ASISTIO']).aggregate(
        t=Sum(INGRESO))['t'] or 0

    graficos = {
        'dias': list(range(1, dias_mes + 1)), 'cortes_dia': cortes_dia, 'ingresos_dia': ingresos_dia,
        'meses': MESES, 'cortes_mes': cortes_mes, 'ingresos_mes': ingresos_mes,
        'nuevos_mes': [nuevos_por_mes.get(m, 0) for m in range(1, 13)],
        'semana': DIAS_SEMANA, 'cortes_semana': cortes_semana,
        'horas': [f'{h}:00' for h in horas_rango], 'cortes_hora': cortes_hora,
        'servicios': [s['servicio__nombre'] for s in servicios], 'servicios_n': [s['n'] for s in servicios],
        'ing_total_mes': ing_total_mes, 'gastos_neg_mes': g_neg_mes, 'gastos_per_mes': g_per_mes,
        'utilidad_mes': utilidad_mes,
        'cat_labels': [c['nombre'] for c in cat_stats], 'cat_totales': [c['t'] for c in cat_stats],
        'metodo_labels': [m['nombre'] for m in metodos], 'metodo_totales': [m['t'] for m in metodos],
        'barberos': [f"{b['barbero__nombre']} {b['barbero__apellido']}" for b in barberos_stats],
        'barberos_total': [b['total'] or 0 for b in barberos_stats],
    }
    return render(request, 'core/estadisticas.html', {
        'gastos_neg': gastos_neg, 'gastos_per': gastos_per, 'ingresos_negocio': ingresos_negocio,
        'var_gastos': variacion(gastos_neg, gastos_neg_prev), 'utilidad': utilidad,
        'margen': round(utilidad * 100 / ingresos_negocio) if ingresos_negocio else 0,
        'cortes_equilibrio': math.ceil(gastos_neg / ticket_negocio) if ticket_negocio else 0,
        'cat_stats': cat_stats, 'metodos': metodos, 'utilidad_libre': utilidad - gastos_per,
        'ingresos_anio_neg': sum(ing_total_mes),
        'utilidad_anio': sum(utilidad_mes), 'gastos_anio': sum(g_neg_mes),
        'modo': modo, 'sin_datos': not any(cortes_mes),
        'graficos': graficos, 'mes_valor': f'{anio}-{mes:02d}', 'anio': anio,
        'nombre_mes': f'{MESES[mes - 1]} {anio}', 'barbero_sel': barbero_id,
        'barberos': Barbero.objects.all(),
        'cortes': cortes, 'ingresos': ingresos,
        'var_cortes': variacion(cortes, cortes_prev), 'var_ingresos': variacion(ingresos, ingresos_prev),
        'ticket': round(ingresos / cortes) if cortes else 0,
        'promedio_dia': round(cortes / dias_transcurridos, 1) if dias_transcurridos else 0,
        'mejor_dia': (f'{mejor_dia[0]} de {MESES[mes - 1]}', mejor_dia[1]['n']) if mejor_dia else None,
        'mejor_mes': (MESES[mejor_mes], ingresos_mes[mejor_mes]) if mejor_mes is not None else None,
        'ingresos_anio': sum(ingresos_mes), 'cortes_anio': sum(cortes_mes),
        'servicios': servicios, 'barberos_stats': barberos_stats, 'top_clientes': top_clientes,
        'clientes_mes': len(ids_mes), 'recurrentes': recurrentes,
        'nuevos_clientes': len(ids_mes) - recurrentes, 'nuevos_registrados': nuevos_registrados,
        'n_total': n_total, 'n_cancel': n_cancel, 'n_noshow': n_noshow, 'perdidas': perdidas,
        'tasa_asistencia': round(cortes * 100 / n_total) if n_total else 0,
        'retencion': round(recurrentes * 100 / len(ids_mes)) if ids_mes else 0,
    })


# ------------------------------------------------- Disponibilidad y agenda
@login_required
def api_disponibilidad(request):
    """Horas y fechas ya pedidas de un barbero (sin datos personales)."""
    g = request.GET
    if not (g.get('barbero', '').isdigit() and g.get('servicio', '').isdigit()):
        return JsonResponse({'error': 'Faltan barbero o servicio.'}, status=400)
    barbero = get_object_or_404(Barbero, pk=g['barbero'])
    servicio = get_object_or_404(Servicio, pk=g['servicio'])
    staff = request.user.is_staff
    excluir = int(g['excluir']) if staff and g.get('excluir', '').isdigit() else None
    hoy = timezone.localdate()
    fecha = parse_fecha(g.get('fecha'), hoy)
    dias = disp.resumen_dias(barbero, servicio.duracion, hoy, excluir=excluir, ignorar_pasado=staff)
    ocup = disp.ocupaciones(barbero, fecha, fecha, excluir)
    c = disp.config()
    return JsonResponse({
        'fecha': fecha.isoformat(),
        'abierto': disp.dia_abierto(fecha),
        'slots': disp.slots_dia(fecha, ocup.get(fecha, []), servicio.duracion, ignorar_pasado=staff),
        'dias': dias,
        'horario': f"{c['apertura']:%H:%M} a {c['cierre']:%H:%M}",
    })


@staff_required
def agenda(request):
    hoy = timezone.localdate()
    fecha = parse_fecha(request.GET.get('fecha'), hoy)
    c = disp.config()
    barberos = list(Barbero.objects.filter(activo=True))
    por_barbero = {b.pk: [] for b in barberos}
    reservas = (Reserva.objects.filter(fecha=fecha).exclude(estado__in=['CANCELADA', 'NO_ASISTIO'])
                .select_related('cliente', 'servicio'))
    for r in reservas:
        if r.barbero_id in por_barbero:
            por_barbero[r.barbero_id].append(r)
    paso = timedelta(minutes=c['intervalo'])
    t, cierre = datetime.combine(fecha, c['apertura']), datetime.combine(fecha, c['cierre'])
    filas = []
    while t < cierre:
        celdas = []
        for b in barberos:
            celda = {'tipo': 'libre', 'barbero': b}
            for r in por_barbero[b.pk]:
                ri = datetime.combine(r.fecha, r.hora)
                rf = ri + timedelta(minutes=r.servicio.duracion)
                if ri < t + paso and t < rf:
                    celda = {'tipo': 'inicio' if t <= ri else 'cont', 'reserva': r, 'barbero': b}
                    break
            celdas.append(celda)
        filas.append({'hora': t.time(), 'celdas': celdas})
        t += paso
    return render(request, 'core/agenda.html', {
        'fecha': fecha, 'abierto': disp.dia_abierto(fecha), 'barberos': barberos, 'filas': filas,
        'anterior': fecha - timedelta(days=1), 'siguiente': fecha + timedelta(days=1), 'hoy': hoy,
        'total': sum(len(v) for v in por_barbero.values()),
    })


# ------------------------------------------------------ Acceso y registro
def inicio(request):
    """Después de iniciar sesión cada uno va a su sección."""
    if not request.user.is_authenticated:
        return redirect('login')
    return redirect('dashboard' if request.user.is_staff else 'portal_inicio')


def registro(request):
    if request.user.is_authenticated:
        return redirect('inicio')
    form = RegistroForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user = form.save()
        login(request, user, backend='django.contrib.auth.backends.ModelBackend')
        messages.success(request, '¡Cuenta creada! Ya puedes reservar tu hora.')
        return redirect('portal_inicio')
    return render(request, 'registration/registro.html', {'form': form})


# -------------------------------------------------------------- Fotos de cortes
@login_required
def foto_archivo(request, pk):
    """Entrega la imagen solo al personal o al dueño de la foto."""
    foto = get_object_or_404(FotoCorte, pk=pk)
    if not request.user.is_staff:
        cliente = getattr(request.user, 'cliente', None)
        if cliente is None or foto.cliente_id != cliente.pk or not foto.visible_cliente:
            raise Http404
    resp = FileResponse(foto.imagen.open('rb'), content_type='image/jpeg')
    resp['Cache-Control'] = 'private, max-age=3600'
    return resp


@staff_required
def cliente_fotos(request, pk):
    cliente = get_object_or_404(Cliente, pk=pk)
    form = FotoCorteForm(request.POST or None, request.FILES or None, cliente=cliente)
    if request.method == 'POST' and form.is_valid():
        d = form.cleaned_data
        for archivo in d['imagenes']:
            FotoCorte.objects.create(
                cliente=cliente, barbero=d['barbero'], reserva=d['reserva'], imagen=archivo,
                descripcion=d['descripcion'], fecha=d['fecha'], visible_cliente=d['visible_cliente'])
        messages.success(request, f"{len(d['imagenes'])} foto(s) guardada(s).")
        return redirect('cliente_fotos', pk=cliente.pk)
    return render(request, 'core/cliente_fotos.html', {
        'cliente': cliente, 'form': form,
        'fotos': cliente.fotos.select_related('barbero', 'reserva__servicio')})


class FotoEliminar(EliminarBase):
    model = FotoCorte
    url_volver = 'cliente_lista'

    def get_volver_url(self):
        return reverse('cliente_fotos', args=[self.object.cliente_id])

    def get_success_url(self):
        return self.get_volver_url()
