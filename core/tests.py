from datetime import date, time, timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .forms import ReservaForm
from .models import Barbero, Cliente, Reserva, Servicio


class BaseTest(TestCase):
    def setUp(self):
        User.objects.create_user('admin', password='x12345678', is_staff=True)
        self.client.login(username='admin', password='x12345678')
        self.cli = Cliente.objects.create(nombre='Juan', apellido='Pérez', telefono='912345678')
        self.bar = Barbero.objects.create(nombre='Pedro', apellido='K', telefono='911111111')
        self.srv = Servicio.objects.create(nombre='Corte', duracion=30, precio=10000)
        self.hoy = timezone.localdate()

    def reserva(self, hora=time(10, 0), estado='PENDIENTE', fecha=None):
        return Reserva.objects.create(cliente=self.cli, barbero=self.bar, servicio=self.srv,
                                      fecha=fecha or self.hoy, hora=hora, estado=estado)


class AccesoTests(BaseTest):
    def test_requiere_login(self):
        self.client.logout()
        r = self.client.get(reverse('dashboard'))
        self.assertEqual(r.status_code, 302)
        self.assertIn('/login/', r.url)

    def test_todas_las_paginas_cargan(self):
        self.reserva()
        for name in ['dashboard', 'cliente_lista', 'cliente_crear', 'barbero_lista', 'barbero_crear',
                     'servicio_lista', 'servicio_crear', 'gasto_lista', 'gasto_crear', 'reserva_lista', 'reserva_crear', 'caja', 'reportes']:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
        for name in ['cliente_detalle', 'cliente_editar', 'cliente_eliminar']:
            self.assertEqual(self.client.get(reverse(name, args=[self.cli.pk])).status_code, 200, name)


class CrudTests(BaseTest):
    def test_crear_cliente(self):
        r = self.client.post(reverse('cliente_crear'), {'nombre': 'Ana', 'apellido': 'Soto', 'telefono': '987654321'})
        self.assertRedirects(r, reverse('cliente_lista'))
        self.assertTrue(Cliente.objects.filter(nombre='Ana').exists())

    def test_telefono_invalido(self):
        r = self.client.post(reverse('cliente_crear'), {'nombre': 'Ana', 'apellido': 'Soto', 'telefono': 'abc'})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Cliente.objects.filter(nombre='Ana').exists())

    def test_busqueda_cliente(self):
        r = self.client.get(reverse('cliente_lista'), {'q': 'Juan'})
        self.assertContains(r, 'Juan Pérez')
        r = self.client.get(reverse('cliente_lista'), {'q': 'zzz'})
        self.assertNotContains(r, 'Juan Pérez')

    def test_eliminar_servicio(self):
        r = self.client.post(reverse('servicio_eliminar', args=[self.srv.pk]))
        self.assertRedirects(r, reverse('servicio_lista'))
        self.assertFalse(Servicio.objects.exists())


class ReservaTests(BaseTest):
    def datos(self, hora):
        return {'cliente': self.cli.pk, 'barbero': self.bar.pk, 'servicio': self.srv.pk,
                'fecha': self.hoy, 'hora': hora, 'estado': 'PENDIENTE', 'observaciones': ''}

    def test_crear_reserva(self):
        r = self.client.post(reverse('reserva_crear'), self.datos('10:00'))
        self.assertRedirects(r, reverse('reserva_lista'))

    def test_choque_de_horario(self):
        self.reserva(time(10, 0))
        form = ReservaForm(self.datos('10:15'))
        self.assertFalse(form.is_valid())
        self.assertTrue(ReservaForm(self.datos('10:30')).is_valid())

    def test_fecha_pasada(self):
        d = self.datos('10:00'); d['fecha'] = self.hoy - timedelta(days=1)
        self.assertFalse(ReservaForm(d).is_valid())

    def test_cambiar_estado(self):
        res = self.reserva()
        self.client.post(reverse('reserva_estado', args=[res.pk, 'ATENDIDA']))
        res.refresh_from_db()
        self.assertEqual(res.estado, 'ATENDIDA')

    def test_estado_get_no_permitido(self):
        res = self.reserva()
        self.assertEqual(self.client.get(reverse('reserva_estado', args=[res.pk, 'ATENDIDA'])).status_code, 405)

    def test_caja_suma_atendidas(self):
        self.reserva(estado='ATENDIDA')
        self.reserva(time(12, 0), estado='CANCELADA')
        r = self.client.get(reverse('caja'))
        self.assertEqual(r.context['total'], 10000)
        self.assertEqual(r.context['cantidad'], 1)


class EstadisticasTests(BaseTest):
    def test_calculos(self):
        hoy = self.hoy
        self.reserva(time(10, 0), 'ATENDIDA')
        self.reserva(time(11, 0), 'ATENDIDA')
        self.reserva(time(12, 0), 'NO_ASISTIO')
        # mes anterior: 1 corte -> variación +100%
        ant = hoy.replace(day=1) - timedelta(days=1)
        self.reserva(time(10, 0), 'ATENDIDA', fecha=ant)
        r = self.client.get(reverse('estadisticas'))
        self.assertEqual(r.status_code, 200)
        c = r.context
        self.assertEqual(c['cortes'], 2)
        self.assertEqual(c['ingresos'], 20000)
        self.assertEqual(c['ticket'], 10000)
        self.assertEqual(c['var_cortes'], 100)
        self.assertEqual(c['n_noshow'], 1)
        self.assertEqual(c['perdidas'], 10000)
        self.assertEqual(c['recurrentes'], 1)
        self.assertEqual(sum(c['graficos']['cortes_dia']), 2)
        self.assertEqual(c['graficos']['ingresos_mes'][hoy.month - 1], 20000)

    def test_filtros_y_mes_invalido(self):
        self.reserva(estado='ATENDIDA')
        self.assertEqual(self.client.get(reverse('estadisticas'), {'mes': 'basura'}).status_code, 200)
        r = self.client.get(reverse('estadisticas'), {'barbero': self.bar.pk + 99})
        self.assertEqual(r.context['cortes'], 0)

    def test_sin_datos(self):
        self.assertEqual(self.client.get(reverse('estadisticas')).status_code, 200)

    def test_modo_agendadas_incluye_pendientes(self):
        self.reserva(time(10, 0), 'PENDIENTE')
        self.assertEqual(self.client.get(reverse('estadisticas')).context['cortes'], 0)
        r = self.client.get(reverse('estadisticas'), {'modo': 'agendadas'})
        self.assertEqual(r.context['cortes'], 1)
        self.assertFalse(r.context['sin_datos'])


class BoletaTests(BaseTest):
    def test_cobrar_registra_pago_y_redirige_a_boleta(self):
        res = self.reserva()
        r = self.client.post(reverse('reserva_cobrar', args=[res.pk]), {'metodo_pago': 'DEBITO', 'monto': 9000})
        self.assertRedirects(r, reverse('reserva_boleta', args=[res.pk]) + '?auto=1')
        res.refresh_from_db()
        self.assertEqual((res.estado, res.metodo_pago, res.monto), ('ATENDIDA', 'DEBITO', 9000))
        self.assertEqual(res.monto_final, 9000)

    def test_boleta_muestra_datos(self):
        res = self.reserva(estado='ATENDIDA')
        r = self.client.get(reverse('reserva_boleta', args=[res.pk]))
        self.assertContains(r, 'COMPROBANTE DE PAGO')
        self.assertContains(r, f'{res.pk:06d}')
        self.assertContains(r, 'Corte')

    def test_boleta_de_pendiente_redirige_a_cobro(self):
        res = self.reserva()
        r = self.client.get(reverse('reserva_boleta', args=[res.pk]))
        self.assertRedirects(r, reverse('reserva_cobrar', args=[res.pk]))

    def test_no_cobrar_cancelada(self):
        res = self.reserva(estado='CANCELADA')
        self.assertRedirects(self.client.get(reverse('reserva_cobrar', args=[res.pk])), reverse('reserva_lista'))

    def test_monto_cobrado_alimenta_caja(self):
        res = self.reserva()
        self.client.post(reverse('reserva_cobrar', args=[res.pk]), {'metodo_pago': 'EFECTIVO', 'monto': 8000})
        self.assertEqual(self.client.get(reverse('caja')).context['total'], 8000)


class GastoTests(BaseTest):
    def test_crud_gasto(self):
        from .models import Gasto
        url = reverse('gasto_crear')
        self.assertEqual(self.client.get(url).status_code, 200)
        r = self.client.post(url, {'fecha': self.hoy, 'categoria': 'LUZ', 'ambito': 'NEGOCIO',
                                   'descripcion': 'Cuenta', 'monto': 30000, 'metodo_pago': ''})
        self.assertRedirects(r, reverse('gasto_lista'))
        g = Gasto.objects.get()
        self.assertEqual(self.client.get(reverse('gasto_lista')).context['total_negocio'], 30000)
        self.client.post(reverse('gasto_eliminar', args=[g.pk]))
        self.assertFalse(Gasto.objects.exists())

    def test_hogar_siempre_personal_y_monto_positivo(self):
        from .models import Gasto
        self.client.post(reverse('gasto_crear'), {'fecha': self.hoy, 'categoria': 'HOGAR', 'ambito': 'NEGOCIO',
                                                  'monto': 50000})
        self.assertEqual(Gasto.objects.get().ambito, 'PERSONAL')
        r = self.client.post(reverse('gasto_crear'), {'fecha': self.hoy, 'categoria': 'LUZ', 'ambito': 'NEGOCIO', 'monto': 0})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Gasto.objects.count(), 1)

    def test_utilidad_en_estadisticas(self):
        from .models import Gasto
        self.reserva(time(10, 0), 'ATENDIDA')
        Gasto.objects.create(fecha=self.hoy, categoria='INSUMOS', ambito='NEGOCIO', monto=4000)
        Gasto.objects.create(fecha=self.hoy, categoria='HOGAR', ambito='PERSONAL', monto=9000)
        c = self.client.get(reverse('estadisticas')).context
        self.assertEqual(c['ingresos_negocio'], 10000)
        self.assertEqual(c['gastos_neg'], 4000)
        self.assertEqual(c['gastos_per'], 9000)
        self.assertEqual(c['utilidad'], 6000)
        self.assertEqual(c['graficos']['utilidad_mes'][self.hoy.month - 1], 6000)
        self.assertEqual(c['cat_stats'][0]['nombre'], 'Gastos del hogar')


# =========================================================== Portal de clientes
import shutil
import tempfile
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from PIL import Image

from .models import FotoCorte


def proximo_dia_abierto(desde=None, saltar=1):
    d = (desde or timezone.localdate()) + timedelta(days=saltar)
    while d.weekday() == 6:      # domingo cerrado
        d += timedelta(days=1)
    return d


def imagen_png(nombre='corte.png', size=(3000, 2000)):
    buf = BytesIO()
    Image.new('RGB', size, (200, 30, 30)).save(buf, 'PNG')
    return SimpleUploadedFile(nombre, buf.getvalue(), content_type='image/png')


class PortalBase(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user('admin', password='x12345678', is_staff=True)
        self.bar = Barbero.objects.create(nombre='Pedro', apellido='K', telefono='911111111')
        self.srv = Servicio.objects.create(nombre='Corte', duracion=30, precio=10000)
        self.dia = proximo_dia_abierto()

    def registrar(self, email='ana@correo.cl', tel='987654321', pw='Clave-Segura-77'):
        return self.client.post(reverse('registro'), {
            'nombre': 'Ana', 'apellido': 'Soto', 'telefono': tel, 'email': email,
            'password1': pw, 'password2': pw})


class RegistroTests(PortalBase):
    def test_registro_crea_usuario_cliente_y_loguea(self):
        r = self.registrar()
        self.assertRedirects(r, reverse('portal_inicio'))
        u = User.objects.get(username='ana@correo.cl')
        self.assertFalse(u.is_staff)
        self.assertEqual(u.cliente.nombre, 'Ana')
        self.assertEqual(self.client.get(reverse('portal_inicio')).status_code, 200)

    def test_correo_duplicado_y_clave_debil(self):
        self.registrar()
        self.client.logout()
        r = self.registrar()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(User.objects.filter(username='ana@correo.cl').count(), 1)
        r = self.registrar(email='otro@correo.cl', pw='12345678')
        self.assertEqual(r.status_code, 200)
        self.assertFalse(User.objects.filter(username='otro@correo.cl').exists())

    def test_enlaza_cliente_existente_con_mismo_correo_y_telefono(self):
        previo = Cliente.objects.create(nombre='Ana', apellido='Soto', telefono='9 8765 4321', email='Ana@Correo.cl')
        self.registrar()
        previo.refresh_from_db()
        self.assertEqual(previo.usuario.username, 'ana@correo.cl')
        self.assertEqual(Cliente.objects.count(), 1)

    def test_no_enlaza_si_telefono_distinto(self):
        Cliente.objects.create(nombre='Otra', apellido='Persona', telefono='955555555', email='ana@correo.cl')
        self.registrar()
        self.assertEqual(Cliente.objects.count(), 2)

    def test_login_con_correo_en_mayusculas_y_redireccion_por_rol(self):
        self.registrar(); self.client.logout()
        r = self.client.post(reverse('login'), {'username': 'ANA@Correo.cl', 'password': 'Clave-Segura-77'})
        self.assertRedirects(r, reverse('inicio'), fetch_redirect_response=False)
        self.assertRedirects(self.client.get(reverse('inicio')), reverse('portal_inicio'))
        self.client.logout()
        self.client.post(reverse('login'), {'username': 'admin', 'password': 'x12345678'})
        self.assertRedirects(self.client.get(reverse('inicio')), reverse('dashboard'))


class SeparacionDeRolesTests(PortalBase):
    def test_cliente_no_entra_al_panel(self):
        self.registrar()
        for name in ['dashboard', 'cliente_lista', 'reserva_lista', 'gasto_lista', 'caja', 'estadisticas', 'agenda']:
            r = self.client.get(reverse(name))
            self.assertRedirects(r, reverse('portal_inicio'), msg_prefix=name)
        self.assertEqual(self.client.get('/admin/').status_code, 302)   # admin de Django exige staff

    def test_staff_no_usa_portal(self):
        self.client.login(username='admin', password='x12345678')
        self.assertRedirects(self.client.get(reverse('portal_inicio')), reverse('dashboard'))

    def test_anonimo_va_a_login(self):
        for name in ['dashboard', 'portal_inicio', 'portal_reservar']:
            self.assertIn('/login/', self.client.get(reverse(name)).url)

    def test_pagina_publica_registro_y_login(self):
        self.assertEqual(self.client.get(reverse('registro')).status_code, 200)
        self.assertEqual(self.client.get(reverse('login')).status_code, 200)


class DisponibilidadTests(PortalBase):
    def reservar_staff(self, hora, estado='CONFIRMADA'):
        c = Cliente.objects.create(nombre='X', apellido='Y', telefono='912345678')
        return Reserva.objects.create(cliente=c, barbero=self.bar, servicio=self.srv,
                                      fecha=self.dia, hora=hora, estado=estado)

    def api(self, **extra):
        p = {'barbero': self.bar.pk, 'servicio': self.srv.pk, 'fecha': self.dia.isoformat()}
        p.update(extra)
        return self.client.get(reverse('api_disponibilidad'), p)

    def test_marca_horas_ocupadas_y_libres(self):
        self.reservar_staff(time(10, 0)); self.reservar_staff(time(15, 30), 'ATENDIDA')
        self.registrar()
        d = self.api().json()
        estados = {s['hora']: s['estado'] for s in d['slots']}
        self.assertEqual(estados['10:00'], 'ocupado')
        self.assertEqual(estados['15:30'], 'ocupado')
        self.assertEqual(estados['10:30'], 'libre')
        self.assertNotIn('20:00', estados)         # el último inicio posible es 19:30
        self.assertEqual(estados['19:30'], 'libre')

    def test_servicio_largo_bloquea_horas_previas(self):
        largo = Servicio.objects.create(nombre='Completo', duracion=60, precio=20000)
        self.reservar_staff(time(11, 0))
        self.registrar()
        d = self.api(servicio=largo.pk).json()
        estados = {s['hora']: s['estado'] for s in d['slots']}
        self.assertEqual(estados['10:30'], 'ocupado')    # 10:30-11:30 choca con la de las 11:00
        self.assertEqual(estados['10:00'], 'libre')

    def test_resumen_de_dias_y_domingo_cerrado(self):
        self.registrar()
        dias = self.api().json()['dias']
        self.assertEqual(len(dias), 21)
        for d in dias:
            if date.fromisoformat(d['fecha']).weekday() == 6:
                self.assertEqual(d['estado'], 'cerrado')

    def test_dia_lleno(self):
        self.srv.duracion = 30; self.srv.save()
        t = 10 * 60
        while t < 20 * 60:
            self.reservar_staff(time(t // 60, t % 60)); t += 30
        self.registrar()
        info = next(d for d in self.api().json()['dias'] if d['fecha'] == self.dia.isoformat())
        self.assertEqual(info['estado'], 'lleno')

    def test_sin_parametros_da_400_y_requiere_login(self):
        self.registrar()
        self.assertEqual(self.client.get(reverse('api_disponibilidad')).status_code, 400)
        self.client.logout()
        self.assertEqual(self.client.get(reverse('api_disponibilidad')).status_code, 302)

    def test_cliente_no_ve_datos_personales(self):
        self.reservar_staff(time(10, 0))
        self.registrar()
        self.assertNotIn('X Y', self.api().content.decode())

    def test_staff_editando_no_se_choca_consigo_mismo(self):
        r = self.reservar_staff(time(10, 0))
        self.client.login(username='admin', password='x12345678')
        estados = {s['hora']: s['estado'] for s in self.api(excluir=r.pk).json()['slots']}
        self.assertEqual(estados['10:00'], 'libre')


class ReservaDesdePortalTests(PortalBase):
    def datos(self, hora='10:00', fecha=None, **extra):
        d = {'servicio': self.srv.pk, 'barbero': self.bar.pk, 'fecha': (fecha or self.dia).isoformat(),
             'hora': hora, 'observaciones': ''}
        d.update(extra)
        return d

    def test_cliente_reserva_y_queda_pendiente(self):
        self.registrar()
        r = self.client.post(reverse('portal_reservar'), self.datos())
        self.assertRedirects(r, reverse('portal_inicio'))
        res = Reserva.objects.get()
        self.assertEqual((res.estado, res.cliente.usuario.username), ('PENDIENTE', 'ana@correo.cl'))

    def test_no_permite_hora_ocupada(self):
        self.registrar()
        self.client.post(reverse('portal_reservar'), self.datos())
        self.client.logout(); self.registrar('b@correo.cl', '955555555')
        r = self.client.post(reverse('portal_reservar'), self.datos())
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Reserva.objects.count(), 1)

    def test_validaciones_de_fecha_y_hora(self):
        self.registrar()
        domingo = self.dia
        while domingo.weekday() != 6:
            domingo += timedelta(days=1)
        casos = [self.datos(fecha=domingo),                              # cerrado
                 self.datos(hora='07:00'),                               # antes de abrir
                 self.datos(hora='10:10'),                               # no alineada
                 self.datos(hora='20:00'),                               # al cierre
                 self.datos(fecha=timezone.localdate() - timedelta(days=1)),
                 self.datos(fecha=timezone.localdate() + timedelta(days=400))]
        for d in casos:
            self.assertEqual(self.client.post(reverse('portal_reservar'), d).status_code, 200, d)
        self.assertEqual(Reserva.objects.count(), 0)

    def test_limite_de_reservas_activas(self):
        self.registrar()
        for h in ['10:00', '11:00', '12:00']:
            self.client.post(reverse('portal_reservar'), self.datos(h))
        r = self.client.post(reverse('portal_reservar'), self.datos('13:00'))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Reserva.objects.count(), 3)

    def test_cliente_cancela_solo_las_suyas(self):
        self.registrar()
        self.client.post(reverse('portal_reservar'), self.datos())
        res = Reserva.objects.get()
        self.client.logout(); self.registrar('b@correo.cl', '955555555')
        self.assertEqual(self.client.post(reverse('portal_cancelar', args=[res.pk])).status_code, 404)
        self.client.logout()
        self.client.login(username='ana@correo.cl', password='Clave-Segura-77')
        self.assertEqual(self.client.get(reverse('portal_cancelar', args=[res.pk])).status_code, 405)
        self.client.post(reverse('portal_cancelar', args=[res.pk]))
        res.refresh_from_db()
        self.assertEqual(res.estado, 'CANCELADA')

    def test_hora_cancelada_vuelve_a_estar_libre(self):
        self.registrar()
        self.client.post(reverse('portal_reservar'), self.datos())
        self.client.post(reverse('portal_cancelar', args=[Reserva.objects.get().pk]))
        d = self.client.get(reverse('api_disponibilidad'), {'barbero': self.bar.pk, 'servicio': self.srv.pk,
                                                            'fecha': self.dia.isoformat()}).json()
        self.assertEqual({s['hora']: s['estado'] for s in d['slots']}['10:00'], 'libre')

    def test_perfil(self):
        self.registrar()
        r = self.client.post(reverse('portal_perfil'), {'nombre': 'Anita', 'apellido': 'Soto', 'telefono': '911112222'})
        self.assertRedirects(r, reverse('portal_perfil'))
        self.assertEqual(User.objects.get(username='ana@correo.cl').first_name, 'Anita')

    def test_admin_ve_choque_con_reserva_hecha_por_cliente(self):
        self.registrar()
        self.client.post(reverse('portal_reservar'), self.datos())
        self.client.logout(); self.client.login(username='admin', password='x12345678')
        c = Cliente.objects.first()
        r = self.client.post(reverse('reserva_crear'), {
            'cliente': c.pk, 'barbero': self.bar.pk, 'servicio': self.srv.pk, 'fecha': self.dia,
            'hora': '10:15', 'estado': 'PENDIENTE', 'observaciones': ''})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Reserva.objects.count(), 1)


class AgendaTests(PortalBase):
    def test_agenda_muestra_reservas_y_huecos(self):
        c = Cliente.objects.create(nombre='Luis', apellido='Mora', telefono='912345678')
        Reserva.objects.create(cliente=c, barbero=self.bar, servicio=self.srv, fecha=self.dia,
                               hora=time(10, 0), estado='CONFIRMADA')
        self.client.login(username='admin', password='x12345678')
        r = self.client.get(reverse('agenda'), {'fecha': self.dia.isoformat()})
        self.assertContains(r, 'Luis Mora')
        self.assertContains(r, 'libre')

    def test_agenda_prefill_en_nueva_reserva(self):
        self.client.login(username='admin', password='x12345678')
        r = self.client.get(reverse('reserva_crear'), {'barbero': self.bar.pk, 'fecha': self.dia.isoformat(), 'hora': '11:30'})
        self.assertContains(r, 'value="11:30"')


class FotosTests(PortalBase):
    def setUp(self):
        super().setUp()
        self._media = tempfile.mkdtemp()
        self._ctx = override_settings(MEDIA_ROOT=self._media)
        self._ctx.enable()
        self.addCleanup(lambda: (self._ctx.disable(), shutil.rmtree(self._media, ignore_errors=True)))
        self.cli = Cliente.objects.create(nombre='Juan', apellido='Pérez', telefono='912345678')

    def subir(self, archivos, **extra):
        data = {'imagenes': archivos, 'barbero': self.bar.pk, 'descripcion': 'Fade', 'fecha': timezone.localdate(),
                'visible_cliente': 'on'}
        data.update(extra)
        return self.client.post(reverse('cliente_fotos', args=[self.cli.pk]), data)

    def test_barbero_sube_varias_fotos_y_se_optimizan(self):
        self.client.login(username='admin', password='x12345678')
        r = self.subir([imagen_png('a.png'), imagen_png('b.png')])
        self.assertRedirects(r, reverse('cliente_fotos', args=[self.cli.pk]))
        self.assertEqual(self.cli.fotos.count(), 2)
        f = self.cli.fotos.first()
        self.assertEqual(f.barbero, self.bar)
        self.assertTrue(f.imagen.name.endswith('.jpg'))
        self.assertLessEqual(max(Image.open(f.imagen.path).size), 1600)

    def test_rechaza_archivos_que_no_son_imagen(self):
        self.client.login(username='admin', password='x12345678')
        falso = SimpleUploadedFile('virus.png', b'esto no es una imagen', content_type='image/png')
        r = self.subir([falso])
        self.assertEqual(r.status_code, 200)
        self.assertEqual(FotoCorte.objects.count(), 0)

    def test_eliminar_foto_borra_archivo(self):
        import os
        self.client.login(username='admin', password='x12345678')
        self.subir([imagen_png()])
        f = FotoCorte.objects.get(); ruta = f.imagen.path
        self.assertTrue(os.path.exists(ruta))
        self.client.post(reverse('foto_eliminar', args=[f.pk]))
        self.assertFalse(FotoCorte.objects.exists())
        self.assertFalse(os.path.exists(ruta))

    def test_control_de_acceso_a_las_imagenes(self):
        self.client.login(username='admin', password='x12345678')
        self.subir([imagen_png('a.png')]); self.subir([imagen_png('b.png')], visible_cliente='')
        visible, oculta = FotoCorte.objects.order_by('id')
        self.assertEqual(self.client.get(reverse('foto_archivo', args=[oculta.pk])).status_code, 200)   # staff ve todo
        self.client.logout()
        self.assertEqual(self.client.get(reverse('foto_archivo', args=[visible.pk])).status_code, 302)  # anónimo
        # un cliente cualquiera no ve fotos ajenas
        self.registrar()
        self.assertEqual(self.client.get(reverse('foto_archivo', args=[visible.pk])).status_code, 404)

    def test_cliente_ve_solo_sus_fotos_visibles(self):
        self.client.login(username='admin', password='x12345678')
        self.subir([imagen_png('a.png')]); self.subir([imagen_png('b.png')], visible_cliente='')
        self.client.logout()
        self.registrar()                       # cliente nuevo (Ana) -> no es dueña de nada
        self.assertEqual(len(self.client.get(reverse('portal_fotos')).context['fotos']), 0)
        # vincular la ficha de Juan a una cuenta y comprobar que ve solo la visible
        u = User.objects.create_user('juan@correo.cl', password='Clave-Segura-77')
        self.cli.usuario = u; self.cli.save()
        self.client.logout(); self.client.login(username='juan@correo.cl', password='Clave-Segura-77')
        fotos = self.client.get(reverse('portal_fotos')).context['fotos']
        self.assertEqual(len(fotos), 1)
        visible = fotos[0]
        self.assertEqual(self.client.get(reverse('foto_archivo', args=[visible.pk])).status_code, 200)
        oculta = FotoCorte.objects.exclude(pk=visible.pk).get()
        self.assertEqual(self.client.get(reverse('foto_archivo', args=[oculta.pk])).status_code, 404)

    def test_cliente_no_puede_subir_fotos(self):
        self.registrar()
        r = self.client.post(reverse('cliente_fotos', args=[self.cli.pk]), {'imagenes': imagen_png()})
        self.assertRedirects(r, reverse('portal_inicio'))
        self.assertEqual(FotoCorte.objects.count(), 0)
