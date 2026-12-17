from functools import wraps

from django.contrib.auth.mixins import AccessMixin
from django.contrib.auth.views import redirect_to_login
from django.shortcuts import redirect


def staff_required(view):
    """Solo personal del local (admin / barberos). Los clientes van a su portal."""
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if not request.user.is_staff:
            return redirect('portal_inicio')
        return view(request, *args, **kwargs)
    return wrapper


class StaffRequiredMixin(AccessMixin):
    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if not request.user.is_staff:
            return redirect('portal_inicio')
        return super().dispatch(request, *args, **kwargs)


def cliente_required(view):
    """Solo clientes con cuenta. El personal va al panel de administración."""
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if request.user.is_staff:
            return redirect('dashboard')
        from .models import Cliente
        cliente = getattr(request.user, 'cliente', None)
        if cliente is None:   # cuenta creada por el admin sin ficha: se crea una básica
            u = request.user
            cliente = Cliente.objects.create(
                nombre=u.first_name or u.get_username(), apellido=u.last_name,
                telefono='', email=u.email or None, usuario=u)
        request.cliente = cliente
        return view(request, *args, **kwargs)
    return wrapper
