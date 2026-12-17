(function () {
  const root = document.getElementById('disp');
  if (!root) return;
  const $ = (id) => document.getElementById(id);
  const barbero = $('id_barbero'), servicio = $('id_servicio'), fecha = $('id_fecha'), hora = $('id_hora');
  const dias = $('disp-dias'), slots = $('disp-slots'), msg = $('disp-msg'), titulo = $('disp-titulo');
  let ultimo = null;

  const etiquetas = {libre: 'Con horas libres', pocos: 'Quedan pocas horas', lleno: 'Sin horas libres', cerrado: 'Local cerrado'};

  function fechaLarga(iso) {
    const [y, m, d] = iso.split('-').map(Number);
    return new Date(y, m - 1, d).toLocaleDateString('es-CL', {weekday: 'long', day: 'numeric', month: 'long'});
  }

  function marcarSeleccion() {
    slots.querySelectorAll('.slot').forEach((b) => b.classList.toggle('sel', b.dataset.hora === hora.value));
  }

  function pintar(data) {
    ultimo = data;
    dias.innerHTML = '';
    data.dias.forEach((d) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'dia ' + d.estado + (d.fecha === fecha.value ? ' sel' : '');
      b.title = etiquetas[d.estado] + (d.libres ? ' (' + d.libres + ')' : '');
      b.innerHTML = '<span>' + d.texto + '</span>' + (d.estado === 'cerrado' ? '<small>cerrado</small>'
        : d.estado === 'lleno' ? '<small>lleno</small>' : '<small>' + d.libres + ' libres</small>');
      b.disabled = d.estado === 'cerrado';
      b.onclick = () => { fecha.value = d.fecha; hora.value = ''; cargar(); };
      dias.appendChild(b);
    });
    slots.innerHTML = '';
    titulo.textContent = '— ' + fechaLarga(data.fecha);
    if (!data.abierto) { msg.textContent = 'El local está cerrado ese día.'; return; }
    msg.textContent = 'Horario de atención: ' + data.horario + '. Las horas en rojo ya están reservadas.';
    if (!data.slots.length) { msg.textContent += ' No hay horas para este servicio ese día.'; }
    data.slots.forEach((s) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.dataset.hora = s.hora;
      b.className = 'slot ' + s.estado;
      b.textContent = s.hora;
      b.disabled = s.estado !== 'libre';
      b.title = s.estado === 'ocupado' ? 'Ya reservada' : s.estado === 'pasado' ? 'Hora pasada' : 'Disponible';
      b.onclick = () => { hora.value = s.hora; hora.dispatchEvent(new Event('change')); marcarSeleccion(); };
      slots.appendChild(b);
    });
    marcarSeleccion();
  }

  async function cargar() {
    if (!barbero.value || !servicio.value) {
      dias.innerHTML = ''; slots.innerHTML = ''; titulo.textContent = '';
      msg.textContent = 'Elige barbero y servicio para ver los horarios.';
      return;
    }
    const q = new URLSearchParams({barbero: barbero.value, servicio: servicio.value,
                                   fecha: fecha.value || '', excluir: root.dataset.excluir || ''});
    msg.textContent = 'Cargando…';
    try {
      const r = await fetch(root.dataset.url + '?' + q.toString(), {credentials: 'same-origin'});
      if (!r.ok) throw new Error();
      const data = await r.json();
      if (!fecha.value) fecha.value = data.fecha;
      pintar(data);
    } catch (e) {
      msg.textContent = 'No se pudo cargar la disponibilidad. Intenta nuevamente.';
    }
  }

  [barbero, servicio, fecha].forEach((el) => el.addEventListener('change', cargar));
  hora.addEventListener('input', marcarSeleccion);
  hora.addEventListener('change', marcarSeleccion);
  cargar();
})();
