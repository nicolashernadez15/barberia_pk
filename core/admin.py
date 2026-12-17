
    
from django.contrib import admin
from .models import Cliente, Barbero, Servicio, Reserva, Gasto, FotoCorte


@admin.register(Cliente)
class ClienteAdmin(admin.ModelAdmin):

    list_display = (
        'id',
        'nombre',
        'apellido',
        'telefono',
        'email',
        'fecha_registro',
    )

    search_fields = (
        'nombre',
        'apellido',
        'telefono',
    )


@admin.register(Barbero)
class BarberoAdmin(admin.ModelAdmin):

    list_display = (
        'id',
        'nombre',
        'apellido',
        'telefono',
        'especialidad',
        'activo',
    )

    search_fields = (
        'nombre',
        'apellido',
        'telefono',
    )

    list_filter = (
        'activo',
    )


@admin.register(Servicio)
class ServicioAdmin(admin.ModelAdmin):

    list_display = (
        'id',
        'nombre',
        'duracion',
        'precio',
        'activo',
    )

    search_fields = (
        'nombre',
    )

    list_filter = (
        'activo',
    )


@admin.register(Reserva)
class ReservaAdmin(admin.ModelAdmin):

    list_display = (
        'id',
        'fecha',
        'hora',
        'cliente',
        'barbero',
        'servicio',
        'estado',
        'metodo_pago',
    )

    search_fields = (
        'cliente__nombre',
        'cliente__apellido',
        'barbero__nombre',
        'barbero__apellido',
        'servicio__nombre',
    )

    list_filter = (
        'fecha',
        'estado',
        'barbero',
        'servicio',
    )

    ordering = (
        'fecha',
        'hora',
    )


@admin.register(Gasto)
class GastoAdmin(admin.ModelAdmin):
    list_display = ('fecha', 'categoria', 'ambito', 'descripcion', 'monto')
    list_filter = ('ambito', 'categoria', 'fecha')
    search_fields = ('descripcion',)



@admin.register(FotoCorte)
class FotoCorteAdmin(admin.ModelAdmin):
    list_display = ('id', 'cliente', 'barbero', 'fecha', 'visible_cliente')
    list_filter = ('barbero', 'visible_cliente', 'fecha')
    search_fields = ('cliente__nombre', 'cliente__apellido', 'descripcion')
