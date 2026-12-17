from django.contrib.auth import views as auth_views
from django.urls import path

from . import portal, views
from .forms import LoginForm

urlpatterns = [
    # Acceso
    path('login/', auth_views.LoginView.as_view(authentication_form=LoginForm,
                                                redirect_authenticated_user=True), name='login'),
    path('registro/', views.registro, name='registro'),
    path('inicio/', views.inicio, name='inicio'),
    path('logout/', auth_views.LogoutView.as_view(), name='logout'),

    path('', views.dashboard, name='dashboard'),

    # Portal del cliente
    path('portal/', portal.portal_inicio, name='portal_inicio'),
    path('portal/reservar/', portal.portal_reservar, name='portal_reservar'),
    path('portal/reservas/<int:pk>/cancelar/', portal.portal_cancelar, name='portal_cancelar'),
    path('portal/fotos/', portal.portal_fotos, name='portal_fotos'),
    path('portal/perfil/', portal.portal_perfil, name='portal_perfil'),

    # Disponibilidad, agenda y fotos
    path('api/disponibilidad/', views.api_disponibilidad, name='api_disponibilidad'),
    path('agenda/', views.agenda, name='agenda'),
    path('fotos/<int:pk>/archivo/', views.foto_archivo, name='foto_archivo'),
    path('fotos/<int:pk>/eliminar/', views.FotoEliminar.as_view(), name='foto_eliminar'),
    path('clientes/<int:pk>/fotos/', views.cliente_fotos, name='cliente_fotos'),

    # Clientes
    path('clientes/', views.ClienteLista.as_view(), name='cliente_lista'),
    path('clientes/nuevo/', views.ClienteCrear.as_view(), name='cliente_crear'),
    path('clientes/<int:pk>/', views.ClienteDetalle.as_view(), name='cliente_detalle'),
    path('clientes/<int:pk>/editar/', views.ClienteEditar.as_view(), name='cliente_editar'),
    path('clientes/<int:pk>/eliminar/', views.ClienteEliminar.as_view(), name='cliente_eliminar'),

    # Barberos
    path('barberos/', views.BarberoLista.as_view(), name='barbero_lista'),
    path('barberos/nuevo/', views.BarberoCrear.as_view(), name='barbero_crear'),
    path('barberos/<int:pk>/editar/', views.BarberoEditar.as_view(), name='barbero_editar'),
    path('barberos/<int:pk>/eliminar/', views.BarberoEliminar.as_view(), name='barbero_eliminar'),

    # Servicios
    path('servicios/', views.ServicioLista.as_view(), name='servicio_lista'),
    path('servicios/nuevo/', views.ServicioCrear.as_view(), name='servicio_crear'),
    path('servicios/<int:pk>/editar/', views.ServicioEditar.as_view(), name='servicio_editar'),
    path('servicios/<int:pk>/eliminar/', views.ServicioEliminar.as_view(), name='servicio_eliminar'),

    # Reservas
    path('reservas/', views.ReservaLista.as_view(), name='reserva_lista'),
    path('reservas/nueva/', views.ReservaCrear.as_view(), name='reserva_crear'),
    path('reservas/<int:pk>/editar/', views.ReservaEditar.as_view(), name='reserva_editar'),
    path('reservas/<int:pk>/eliminar/', views.ReservaEliminar.as_view(), name='reserva_eliminar'),
    path('reservas/<int:pk>/cobrar/', views.reserva_cobrar, name='reserva_cobrar'),
    path('reservas/<int:pk>/boleta/', views.reserva_boleta, name='reserva_boleta'),
    path('reservas/<int:pk>/estado/<str:estado>/', views.reserva_cambiar_estado, name='reserva_estado'),

    # Gastos
    path('gastos/', views.GastoLista.as_view(), name='gasto_lista'),
    path('gastos/nuevo/', views.GastoCrear.as_view(), name='gasto_crear'),
    path('gastos/<int:pk>/editar/', views.GastoEditar.as_view(), name='gasto_editar'),
    path('gastos/<int:pk>/eliminar/', views.GastoEliminar.as_view(), name='gasto_eliminar'),

    # Caja y reportes
    path('caja/', views.caja, name='caja'),
    path('estadisticas/', views.estadisticas, name='estadisticas'),
    path('reportes/', views.reportes, name='reportes'),
]
