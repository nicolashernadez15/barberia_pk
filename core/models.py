

    
import uuid
from io import BytesIO

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import models
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.utils import timezone


class Cliente(models.Model):
    nombre = models.CharField(max_length=100)
    apellido = models.CharField(max_length=100)
    telefono = models.CharField(max_length=20)
    email = models.EmailField(blank=True, null=True)
    fecha_nacimiento = models.DateField(blank=True, null=True)
    observaciones = models.TextField(blank=True, null=True)
    fecha_registro = models.DateTimeField(auto_now_add=True)

    # Cuenta de acceso del cliente (se crea cuando se registra en el portal)
    usuario = models.OneToOneField(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name='cliente'
    )

    def __str__(self):
        return f"{self.nombre} {self.apellido}"


class Barbero(models.Model):
    nombre = models.CharField(max_length=100)
    apellido = models.CharField(max_length=100)
    telefono = models.CharField(max_length=20)
    especialidad = models.CharField(max_length=150, blank=True)
    activo = models.BooleanField(default=True)
    fecha_ingreso = models.DateField(blank=True, null=True)

    def __str__(self):
        return f"{self.nombre} {self.apellido}"
    
class Servicio(models.Model):
    nombre = models.CharField(max_length=100)
    descripcion = models.TextField(blank=True)
    duracion = models.PositiveIntegerField(
        help_text="Duración en minutos"
    )
    precio = models.PositiveIntegerField()
    activo = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.nombre} - ${self.precio:,}".replace(",", ".")
    
class Reserva(models.Model):

    METODOS_PAGO = [
        ('EFECTIVO', 'Efectivo'),
        ('DEBITO', 'Tarjeta de débito'),
        ('CREDITO', 'Tarjeta de crédito'),
        ('TRANSFERENCIA', 'Transferencia'),
    ]

    ESTADOS = [
        ('PENDIENTE', 'Pendiente'),
        ('CONFIRMADA', 'Confirmada'),
        ('ATENDIDA', 'Atendida'),
        ('CANCELADA', 'Cancelada'),
        ('NO_ASISTIO', 'No asistió'),
    ]

    cliente = models.ForeignKey(
        Cliente,
        on_delete=models.CASCADE,
        related_name='reservas'
    )

    barbero = models.ForeignKey(
        Barbero,
        on_delete=models.CASCADE,
        related_name='reservas'
    )

    servicio = models.ForeignKey(
        Servicio,
        on_delete=models.CASCADE,
        related_name='reservas'
    )

    fecha = models.DateField()
    hora = models.TimeField()

    estado = models.CharField(
        max_length=20,
        choices=ESTADOS,
        default='PENDIENTE'
    )

    observaciones = models.TextField(blank=True)

    # Datos del cobro (se completan al cobrar / imprimir la boleta)
    metodo_pago = models.CharField(max_length=20, choices=METODOS_PAGO, blank=True)
    monto = models.PositiveIntegerField(
        null=True, blank=True,
        help_text="Monto realmente cobrado. Si está vacío se usa el precio del servicio."
    )

    fecha_creacion = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return (
            f"{self.fecha} {self.hora} - "
            f"{self.cliente} - {self.servicio}"
        )

    @property
    def color_estado(self):
        """Clase de color Bootstrap según el estado (no requiere migración)."""
        return {
            'PENDIENTE': 'warning text-dark',
            'CONFIRMADA': 'primary',
            'ATENDIDA': 'success',
            'CANCELADA': 'secondary',
            'NO_ASISTIO': 'danger',
        }.get(self.estado, 'secondary')


    @property
    def monto_final(self):
        """Monto cobrado; si no se registró, el precio actual del servicio."""
        return self.monto if self.monto is not None else self.servicio.precio


class Gasto(models.Model):
    """Gastos independientes de las reservas (luz, agua, insumos, hogar...)."""

    AMBITOS = [
        ('NEGOCIO', 'Negocio'),
        ('PERSONAL', 'Personal / hogar'),
    ]

    CATEGORIAS = [
        ('ARRIENDO', 'Arriendo'),
        ('LUZ', 'Luz'),
        ('AGUA', 'Agua'),
        ('GAS', 'Gas'),
        ('INTERNET', 'Internet / teléfono'),
        ('INSUMOS', 'Insumos (productos, toallas, etc.)'),
        ('EQUIPOS', 'Herramientas y equipos'),
        ('SUELDOS', 'Sueldos y comisiones'),
        ('PUBLICIDAD', 'Publicidad'),
        ('MANTENCION', 'Mantención y reparaciones'),
        ('IMPUESTOS', 'Impuestos y contabilidad'),
        ('HOGAR', 'Gastos del hogar'),
        ('COMPRAS', 'Compras varias'),
        ('OTROS', 'Otros'),
    ]

    fecha = models.DateField(default=timezone.localdate)
    categoria = models.CharField(max_length=20, choices=CATEGORIAS)
    ambito = models.CharField(max_length=10, choices=AMBITOS, default='NEGOCIO')
    descripcion = models.CharField(max_length=200, blank=True)
    monto = models.PositiveIntegerField()
    metodo_pago = models.CharField(max_length=20, choices=Reserva.METODOS_PAGO, blank=True)
    fecha_creacion = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fecha', '-id']

    def __str__(self):
        return f"{self.get_categoria_display()} - ${self.monto:,}".replace(",", ".")


def ruta_foto(instance, filename):
    return f"cortes/{instance.cliente_id}/{uuid.uuid4().hex}.jpg"


class FotoCorte(models.Model):
    """Registro fotográfico de los cortes de un cliente (lo suben los barberos)."""

    cliente = models.ForeignKey(Cliente, on_delete=models.CASCADE, related_name='fotos')
    barbero = models.ForeignKey(Barbero, on_delete=models.SET_NULL, null=True, blank=True,
                                related_name='fotos')
    reserva = models.ForeignKey(Reserva, on_delete=models.SET_NULL, null=True, blank=True,
                                related_name='fotos')
    imagen = models.ImageField(upload_to=ruta_foto)
    descripcion = models.CharField(max_length=200, blank=True)
    fecha = models.DateField(default=timezone.localdate)
    visible_cliente = models.BooleanField(
        default=True, help_text="Si está marcado, el cliente la ve en su portal.")
    fecha_creacion = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fecha', '-id']

    def __str__(self):
        return f"Foto de {self.cliente} ({self.fecha:%d-%m-%Y})"

    def save(self, *args, **kwargs):
        # Al subir: corrige la rotación, reduce a 1600 px y guarda como JPEG liviano
        if self._state.adding and self.imagen and not self.imagen._committed:
            from PIL import Image, ImageOps
            img = ImageOps.exif_transpose(Image.open(self.imagen))
            img.thumbnail((1600, 1600))
            if img.mode != 'RGB':
                img = img.convert('RGB')
            buf = BytesIO()
            img.save(buf, 'JPEG', quality=85, optimize=True)
            self.imagen.save('foto.jpg', ContentFile(buf.getvalue()), save=False)
        super().save(*args, **kwargs)


@receiver(post_delete, sender=FotoCorte)
def borrar_archivo_foto(sender, instance, **kwargs):
    if instance.imagen:
        instance.imagen.delete(save=False)
