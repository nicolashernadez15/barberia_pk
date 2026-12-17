import random
from datetime import time, timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from core.models import Barbero, Cliente, Gasto, Reserva, Servicio

TAG = '[DEMO]'


class Command(BaseCommand):
    help = 'Carga datos de ejemplo (6 meses de reservas) para probar estadísticas. Use --limpiar para borrarlos.'

    def add_arguments(self, parser):
        parser.add_argument('--limpiar', action='store_true', help='Elimina solo los datos de ejemplo')

    def handle(self, *args, **opts):
        if opts['limpiar']:
            Reserva.objects.filter(observaciones=TAG).delete()
            Gasto.objects.filter(descripcion__startswith=TAG).delete()
            Cliente.objects.filter(observaciones=TAG).delete()
            Barbero.objects.filter(especialidad=TAG).delete()
            Servicio.objects.filter(descripcion=TAG).delete()
            from django.contrib.auth import get_user_model
            get_user_model().objects.filter(username='cliente.demo@barberia.cl').delete()
            self.stdout.write(self.style.SUCCESS('Datos de ejemplo eliminados.'))
            return

        rnd = random.Random(42)
        hoy = timezone.localdate()

        barberos = [Barbero.objects.create(nombre=n, apellido=a, telefono='9' + str(rnd.randint(10**7, 10**8 - 1)),
                                           especialidad=TAG)
                    for n, a in [('Pablo', 'Kramer'), ('Diego', 'Rojas'), ('Matías', 'Soto')]]
        servicios = [Servicio.objects.create(nombre=n, duracion=d, precio=p, descripcion=TAG)
                     for n, d, p in [('Corte clásico', 30, 10000), ('Corte + barba', 60, 15000),
                                     ('Fade', 45, 12000), ('Perfilado de barba', 30, 7000),
                                     ('Corte niño', 30, 8000)]]
        nombres = ['Juan', 'Pedro', 'Luis', 'Carlos', 'Andrés', 'Felipe', 'Jorge', 'Camilo', 'Nicolás', 'Tomás',
                   'Iván', 'Rodrigo', 'Sergio', 'Héctor', 'Víctor', 'Cristian', 'Marcelo', 'Gonzalo', 'Álvaro', 'Pablo']
        clientes = []
        for i, n in enumerate(nombres):
            c = Cliente.objects.create(nombre=n, apellido=f'Demo{i + 1}', telefono=f'9{rnd.randint(10**7, 10**8 - 1)}',
                                       observaciones=TAG)
            # repartir fechas de registro en los últimos 6 meses
            Cliente.objects.filter(pk=c.pk).update(
                fecha_registro=timezone.now() - timedelta(days=rnd.randint(0, 180)))
            clientes.append(c)

        # Cuenta de cliente de ejemplo para probar el portal
        from django.contrib.auth import get_user_model
        demo_user = get_user_model().objects.create_user(
            'cliente.demo@barberia.cl', 'cliente.demo@barberia.cl', 'Demo-Cliente-123',
            first_name='Cliente', last_name='Demo')
        clientes[0].usuario = demo_user
        clientes[0].email = 'cliente.demo@barberia.cl'
        clientes[0].save()

        total = 0
        for delta in range(-180, 15):
            dia = hoy + timedelta(days=delta)
            if dia.weekday() == 6 or dia.weekday() == 0:   # domingo y lunes cerrado
                continue
            for b in barberos:
                horas = rnd.sample(range(10, 20), rnd.randint(3, 7))
                for h in horas:
                    if delta < 0:
                        estado = rnd.choices(['ATENDIDA', 'CANCELADA', 'NO_ASISTIO'], [85, 8, 7])[0]
                    else:
                        estado = rnd.choice(['PENDIENTE', 'CONFIRMADA'])
                    Reserva.objects.create(
                        cliente=rnd.choice(clientes), barbero=b, servicio=rnd.choice(servicios),
                        fecha=dia, hora=time(h, 0), estado=estado, observaciones=TAG,
                        metodo_pago=rnd.choice(['EFECTIVO', 'DEBITO', 'DEBITO', 'CREDITO', 'TRANSFERENCIA'])
                        if estado == 'ATENDIDA' else '')
                    total += 1
        # Gastos de ejemplo de los últimos 7 meses
        fijos = [('ARRIENDO', 'NEGOCIO', 450000), ('LUZ', 'NEGOCIO', 45000), ('AGUA', 'NEGOCIO', 18000),
                 ('INTERNET', 'NEGOCIO', 25000), ('HOGAR', 'PERSONAL', 120000)]
        for m in range(7):
            ref = (hoy.replace(day=1) - timedelta(days=30 * m)).replace(day=1)
            for cat, ambito, monto in fijos:
                Gasto.objects.create(fecha=ref.replace(day=5), categoria=cat, ambito=ambito,
                                     descripcion=f'{TAG} {cat.title()}', monto=monto + rnd.randint(-5000, 5000))
            for _ in range(rnd.randint(2, 4)):
                cat = rnd.choice(['INSUMOS', 'INSUMOS', 'EQUIPOS', 'PUBLICIDAD', 'MANTENCION', 'COMPRAS'])
                Gasto.objects.create(fecha=ref.replace(day=rnd.randint(1, 27)), categoria=cat, ambito='NEGOCIO',
                                     descripcion=f'{TAG} {cat.title()}', monto=rnd.randint(8, 90) * 1000,
                                     metodo_pago=rnd.choice(['EFECTIVO', 'DEBITO', 'TRANSFERENCIA']))
        self.stdout.write(self.style.SUCCESS(
            'Cuenta de cliente de ejemplo -> usuario: cliente.demo@barberia.cl  clave: Demo-Cliente-123\n'
            f'Listo: {len(barberos)} barberos, {len(servicios)} servicios, {len(clientes)} clientes y {total} reservas de ejemplo.'))
