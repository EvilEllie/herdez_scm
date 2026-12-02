function agregarRenglon() {
  var tabla = document.getElementById('tabla-productos');
  var nuevo = tabla.getElementsByClassName('renglon-producto')[0].cloneNode(true);
  nuevo.getElementsByTagName('select')[0].value = '';
  nuevo.getElementsByTagName('input')[0].value = '';
  tabla.getElementsByTagName('tbody')[0].appendChild(nuevo);
}

function confirmar(mensaje) {
  return window.confirm(mensaje);
}
