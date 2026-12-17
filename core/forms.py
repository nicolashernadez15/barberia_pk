from datetime import datetime, timedelta

from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.utils import timezone

from . import disponibilidad as disp
from .models import Cliente, Barbero, Servicio, Reserva, Gasto, FotoCorte

ESTADOS_ACTIVOS = disp.ESTADOS_OCUPAN


class BootstrapMixin:
    """Agrega las clases de Bootstrap a todos los campos."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            w = field.widget
            if isinstance(w, forms.CheckboxInput):
                css = 'form-check-input'
            elif isinstance(w, forms.Select):
                css = 'form-select'
            else:
                css = 'form-control'
            w.attrs['class'] = f"{w.attrs.get('class', '')} {css}".strip()


class ClienteForm(BootstrapMixin, forms.ModelForm):

    class Meta:
        model = Cliente
        fields = ['nombre', 'apellido', 'telefono', 'email',
                  'fecha_nacimiento', 'observaciones']
        widgets = {
            'nombre': forms.TextInput(attrs={'placeholder': 'Ingrese el nombre'}),
            'apellido': forms.TextInput(attrs={'placeholder': 'Ingrese el apellido'}),
            'telefono': forms.TextInput(attrs={'placeholder': 'Ej: 912345678'}),
            'email': forms.EmailInput(attrs={'placeholder': 'correo@ejemplo.cl'}),
            'fecha_nacimiento': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
            'observaciones': forms.Textarea(attrs={
                'rows': 4, 'placeholder': 'Preferencias del cliente...'}),
        }

    def clean_telefono(self):
        tel = self.cleaned_data['telefono'].replace(' ', '')
        if not tel.lstrip('+').isdigit() or len(tel) < 8:
            raise ValidationError('Ingrese un teléfono válido (solo números, mínimo 8 dígitos).')
        return tel


class BarberoForm(BootstrapMixin, forms.ModelForm):

    class Meta:
        model = Barbero
        fields = ['nombre', 'apellido', 'telefono', 'especialidad',
                  'activo', 'fecha_ingreso']
        widgets = {
            'especialidad': forms.TextInput(attrs={'placeholder': 'Ej: Fade, barba, corte clásico'}),
            'fecha_ingreso': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
        }


class ServicioForm(BootstrapMixin, forms.ModelForm):

    class Meta:
        model = Servicio
        fields = ['nombre', 'descripcion', 'duracion', 'precio', 'activo']
        widgets = {
            'descripcion': forms.Textarea(attrs={'rows': 3}),
            'duracion': forms.NumberInput(attrs={'min': 5, 'step': 5}),
            'precio': forms.NumberInput(attrs={'min': 0, 'step': 500}),
        }
        labels = {'duracion': 'Duración (minutos)', 'precio': 'Precio (CLP)'}

    def clean_duracion(self):
        d = self.cleaned_data['duracion']
        if d < 5:
            raise ValidationError('La duración mínima es de 5 minutos.')
        return d


class ReservaForm(BootstrapMixin, forms.ModelForm):

    class Meta:
        model = Reserva
        fields = ['cliente', 'barbero', 'servicio', 'fecha', 'hora',
                  'estado', 'observaciones']
        widgets = {
            'fecha': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
            'hora': forms.TimeInput(format='%H:%M', attrs={'type': 'time'}),
            'observaciones': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Solo barberos / servicios activos (más el que ya tenga la reserva al editar)
        self.fields['barbero'].queryset = Barbero.objects.filter(
            Q(activo=True) | Q(pk=self.instance.barbero_id))
        self.fields['servicio'].queryset = Servicio.objects.filter(
            Q(activo=True) | Q(pk=self.instance.servicio_id))
        self.fields['cliente'].queryset = Cliente.objects.order_by('nombre', 'apellido')

    def clean(self):
        data = super().clean()
        barbero, servicio = data.get('barbero'), data.get('servicio')
        fecha, hora, estado = data.get('fecha'), data.get('hora'), data.get('estado')
        if not (barbero and servicio and fecha and hora):
            return data

        if not self.instance.pk and fecha < timezone.localdate():
            self.add_error('fecha', 'No puede crear una reserva en una fecha pasada.')

        if estado in ESTADOS_ACTIVOS:
            choque = disp.hay_conflicto(barbero, fecha, hora, servicio.duracion,
                                        excluir=self.instance.pk)
            if choque:
                raise ValidationError(
                    f'{barbero} ya tiene una reserva entre '
                    f'{choque[0]:%H:%M} y {choque[1]:%H:%M} ese día.')
        return data


class CobroForm(BootstrapMixin, forms.Form):
    """Registra el pago de una reserva (y deja lista la boleta)."""
    metodo_pago = forms.ChoiceField(label='Método de pago', choices=Reserva.METODOS_PAGO)
    monto = forms.IntegerField(
        label='Monto a cobrar (CLP)', min_value=0,
        widget=forms.NumberInput(attrs={'step': 500}),
        help_text='Puede modificarlo si aplica un descuento o propina.')


class GastoForm(BootstrapMixin, forms.ModelForm):

    class Meta:
        model = Gasto
        fields = ['fecha', 'categoria', 'ambito', 'descripcion', 'monto', 'metodo_pago']
        widgets = {
            'fecha': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
            'descripcion': forms.TextInput(attrs={'placeholder': 'Ej: Cuenta de luz octubre'}),
            'monto': forms.NumberInput(attrs={'min': 1, 'step': 500}),
        }
        labels = {'monto': 'Monto (CLP)', 'metodo_pago': 'Método de pago'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['metodo_pago'].required = False
        self.fields['metodo_pago'].choices = [('', '— Sin especificar —')] + Reserva.METODOS_PAGO

    def clean_monto(self):
        m = self.cleaned_data['monto']
        if m <= 0:
            raise ValidationError('El monto debe ser mayor a 0.')
        return m

    def clean(self):
        data = super().clean()
        if data.get('categoria') == 'HOGAR':
            data['ambito'] = 'PERSONAL'   # los gastos del hogar nunca descuentan del negocio
        return data


# ===================================================== Portal de clientes
User = get_user_model()


def solo_digitos(texto):
    return ''.join(ch for ch in texto if ch.isdigit())


class LoginForm(AuthenticationForm):
    """Los clientes ingresan con su correo; el personal con su usuario."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['username'].label = 'Correo o usuario'
        self.fields['username'].widget.attrs.update({'autofocus': True, 'class': 'form-control'})
        self.fields['password'].widget.attrs['class'] = 'form-control'

    def clean_username(self):
        u = self.cleaned_data['username'].strip()
        return u.lower() if '@' in u else u


class RegistroForm(BootstrapMixin, forms.Form):
    nombre = forms.CharField(max_length=100)
    apellido = forms.CharField(max_length=100)
    telefono = forms.CharField(max_length=20, label='Teléfono',
                               widget=forms.TextInput(attrs={'placeholder': 'Ej: 912345678'}))
    email = forms.EmailField(label='Correo electrónico',
                             widget=forms.EmailInput(attrs={'placeholder': 'correo@ejemplo.cl'}))
    password1 = forms.CharField(label='Contraseña', widget=forms.PasswordInput,
                                help_text='Mínimo 8 caracteres, no solo números.')
    password2 = forms.CharField(label='Repite la contraseña', widget=forms.PasswordInput)

    def clean_telefono(self):
        tel = self.cleaned_data['telefono'].replace(' ', '')
        if len(solo_digitos(tel)) < 8:
            raise ValidationError('Ingrese un teléfono válido (mínimo 8 dígitos).')
        return tel

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if User.objects.filter(username__iexact=email).exists() or \
                User.objects.filter(email__iexact=email).exists():
            raise ValidationError('Ya existe una cuenta con este correo. Inicia sesión.')
        return email

    def clean(self):
        data = super().clean()
        p1, p2 = data.get('password1'), data.get('password2')
        if p1 and p2:
            if p1 != p2:
                self.add_error('password2', 'Las contraseñas no coinciden.')
            else:
                try:
                    validate_password(p1, User(username=data.get('email', ''),
                                               first_name=data.get('nombre', ''),
                                               last_name=data.get('apellido', ''),
                                               email=data.get('email', '')))
                except ValidationError as e:
                    self.add_error('password1', e)
        return data

    def save(self):
        d = self.cleaned_data
        user = User.objects.create_user(
            username=d['email'], email=d['email'], password=d['password1'],
            first_name=d['nombre'], last_name=d['apellido'])
        # Si el local ya tenía a esta persona (mismo correo y teléfono), se enlaza su historial
        existente = next((c for c in Cliente.objects.filter(usuario__isnull=True, email__iexact=d['email'])
                          if solo_digitos(c.telefono)[-8:] == solo_digitos(d['telefono'])[-8:]), None)
        if existente:
            existente.usuario = user
            existente.save(update_fields=['usuario'])
            return user
        Cliente.objects.create(nombre=d['nombre'], apellido=d['apellido'], telefono=d['telefono'],
                               email=d['email'], usuario=user)
        return user


class PerfilForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Cliente
        fields = ['nombre', 'apellido', 'telefono', 'fecha_nacimiento']
        widgets = {'fecha_nacimiento': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'})}

    def clean_telefono(self):
        tel = self.cleaned_data['telefono'].replace(' ', '')
        if len(solo_digitos(tel)) < 8:
            raise ValidationError('Ingrese un teléfono válido (mínimo 8 dígitos).')
        return tel


class ReservaClienteForm(BootstrapMixin, forms.Form):
    """Reserva hecha por el propio cliente desde su portal."""
    servicio = forms.ModelChoiceField(queryset=Servicio.objects.none(), empty_label='— Elige un servicio —')
    barbero = forms.ModelChoiceField(queryset=Barbero.objects.none(), empty_label='— Elige un barbero —')
    fecha = forms.DateField(widget=forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}))
    hora = forms.TimeField(
        input_formats=['%H:%M', '%H:%M:%S'],
        widget=forms.TextInput(attrs={'readonly': True, 'placeholder': 'Elige una hora disponible'}))
    observaciones = forms.CharField(required=False, label='Comentarios (opcional)',
                                    widget=forms.Textarea(attrs={'rows': 2}))

    def __init__(self, *args, cliente=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.cliente = cliente
        self.fields['servicio'].queryset = Servicio.objects.filter(activo=True).order_by('nombre')
        self.fields['barbero'].queryset = Barbero.objects.filter(activo=True).order_by('nombre')
        self.fields['servicio'].label_from_instance = lambda s: f"{s.nombre} · {s.duracion} min · ${s.precio:,}".replace(',', '.')

    def clean(self):
        data = super().clean()
        barbero, servicio = data.get('barbero'), data.get('servicio')
        fecha, hora = data.get('fecha'), data.get('hora')
        if not (barbero and servicio and fecha and hora):
            return data
        hoy = timezone.localdate()
        if fecha < hoy:
            raise ValidationError('No puedes reservar en una fecha pasada.')
        if fecha > hoy + timedelta(days=settings.DIAS_ANTICIPACION):
            raise ValidationError(f'Solo puedes reservar hasta {settings.DIAS_ANTICIPACION} días adelante.')
        if not disp.dia_abierto(fecha):
            raise ValidationError('Ese día el local está cerrado.')
        inicio = datetime.combine(fecha, hora)
        if inicio not in disp.horas_validas(fecha, servicio.duracion):
            raise ValidationError('Esa hora no está dentro del horario de atención.')
        if inicio <= disp.ahora_local():
            raise ValidationError('Esa hora ya pasó.')
        if disp.hay_conflicto(barbero, fecha, hora, servicio.duracion):
            raise ValidationError('Esa hora ya fue reservada. Elige otra disponible.')
        activas = Reserva.objects.filter(
            cliente=self.cliente, estado__in=['PENDIENTE', 'CONFIRMADA'], fecha__gte=hoy).count()
        if activas >= settings.MAX_RESERVAS_ACTIVAS:
            raise ValidationError(
                f'Ya tienes {activas} reservas activas. Cancela una o espera a ser atendido para reservar otra.')
        return data

    def save(self):
        d = self.cleaned_data
        return Reserva.objects.create(
            cliente=self.cliente, barbero=d['barbero'], servicio=d['servicio'], fecha=d['fecha'],
            hora=d['hora'], estado='PENDIENTE', observaciones=d.get('observaciones', ''))


# ============================================================ Fotos de cortes
class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault('widget', MultipleFileInput(attrs={'accept': 'image/*'}))
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        single = super().clean
        if isinstance(data, (list, tuple)):
            return [single(d, initial) for d in data]
        return [single(data, initial)]


class FotoCorteForm(BootstrapMixin, forms.Form):
    imagenes = MultipleFileField(label='Fotos del corte',
                                 help_text='Puedes elegir varias a la vez (máx. 10, 10 MB c/u).')
    barbero = forms.ModelChoiceField(queryset=Barbero.objects.all(), required=False,
                                     label='Barbero que hizo el corte', empty_label='— Sin especificar —')
    reserva = forms.ModelChoiceField(queryset=Reserva.objects.none(), required=False,
                                     label='Reserva asociada', empty_label='— Ninguna —')
    descripcion = forms.CharField(required=False, max_length=200, label='Descripción',
                                  widget=forms.TextInput(attrs={'placeholder': 'Ej: Fade bajo, barba perfilada'}))
    fecha = forms.DateField(initial=timezone.localdate,
                            widget=forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}))
    visible_cliente = forms.BooleanField(required=False, initial=True,
                                         label='Mostrar al cliente en su portal')

    def __init__(self, *args, cliente=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['reserva'].queryset = Reserva.objects.filter(cliente=cliente).select_related('servicio')
        self.fields['reserva'].label_from_instance = lambda r: f"{r.fecha:%d-%m-%Y} {r.hora:%H:%M} · {r.servicio.nombre}"

    def clean_imagenes(self):
        archivos = self.cleaned_data['imagenes']
        if len(archivos) > 10:
            raise ValidationError('Sube un máximo de 10 fotos por vez.')
        verificador = forms.ImageField()
        for f in archivos:
            if f.size > 10 * 1024 * 1024:
                raise ValidationError(f'"{f.name}" pesa más de 10 MB.')
            verificador.clean(f)   # comprueba que realmente sea una imagen
        return archivos
