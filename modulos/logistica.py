from flask import Blueprint, render_template, request, redirect, url_for, flash, abort
import db
import logica
import seguridad

bp = Blueprint('logistica', __name__, url_prefix='/logistica')

CONCEPTOS_GASTO = ['Combustible', 'Casetas', 'Flete', 'Mantenimiento']


@bp.route('/')
@seguridad.requiere_modulo('logistica')
def inicio():
    surtidos = logica.pedidos_por_enviar()
    rutas = db.consultar('SELECT * FROM rutas ORDER BY nombre')
    for r in rutas:
        r['paradas'] = ', '.join([p['destino'] for p in db.consultar('SELECT destino FROM ruta_destinos WHERE id_ruta = %s ORDER BY orden', (r['id_ruta'],))])
    envios = db.consultar("SELECT e.*, r.nombre AS ruta, c.razon_social AS cliente, c.direccion FROM envios e "
                          "JOIN rutas r ON r.id_ruta = e.id_ruta JOIN pedidos p ON p.id_pedido = e.id_pedido "
                          "JOIN clientes c ON c.id_cliente = p.id_cliente "
                          "ORDER BY CASE e.estado WHEN 'Programado' THEN 0 WHEN 'En tránsito' THEN 1 ELSE 2 END, e.id_envio DESC")
    elegido = None
    for s in surtidos:
        if str(s['id_pedido']) == request.args.get('id_pedido', ''):
            elegido = s

    lote_buscado = request.args.get('lote', '').strip().upper()
    rastreo = None
    lote = None
    if lote_buscado != '':
        lote = db.consultar_uno('SELECT l.*, a.nombre FROM lotes l JOIN articulos a ON a.id_articulo = l.id_articulo '
                                'WHERE UPPER(l.numero_lote) = %s', (lote_buscado,))
        rastreo = db.consultar("SELECT m.cantidad, m.fecha, p.id_pedido, c.razon_social AS cliente, c.direccion, e.estado, e.fecha_entrega, "
                               "r.nombre AS ruta FROM movimientos_almacen m JOIN lotes l ON l.id_lote = m.id_lote "
                               "JOIN pedidos p ON p.id_pedido = m.id_pedido JOIN clientes c ON c.id_cliente = p.id_cliente "
                               "LEFT JOIN envios e ON e.id_pedido = p.id_pedido LEFT JOIN rutas r ON r.id_ruta = e.id_ruta "
                               "WHERE m.tipo = 'Salida' AND UPPER(l.numero_lote) = %s ORDER BY m.fecha", (lote_buscado,))
    gastos = db.consultar("SELECT * FROM movimientos_contables WHERE tipo = 'egreso' AND concepto LIKE %s "
                          "ORDER BY id_movimiento_contable DESC LIMIT 8", ('% ruta %',))
    return render_template('logistica/inicio.html', surtidos=surtidos, rutas=rutas, envios=envios, elegido=elegido,
                           lote_buscado=lote_buscado, lote=lote, rastreo=rastreo, gastos=gastos, conceptos=CONCEPTOS_GASTO, hoy=db.hoy())


@bp.route('/nuevo', methods=['POST'])
@seguridad.requiere_modulo('logistica')
def nuevo():
    id_pedido = request.form.get('id_pedido', '')
    id_ruta = request.form.get('id_ruta', '')
    fecha_salida = request.form.get('fecha_salida', '')
    if id_pedido == '' or id_ruta == '' or fecha_salida == '':
        flash('Llena todos los datos del envío.', 'error')
        return redirect(url_for('logistica.inicio'))
    if id_pedido not in [str(s['id_pedido']) for s in logica.pedidos_por_enviar()]:
        flash('Solo se envían pedidos surtidos que aún no tienen envío.', 'error')
        return redirect(url_for('logistica.inicio'))
    id_envio = db.ejecutar("INSERT INTO envios (id_pedido, id_ruta, fecha_salida, estado) VALUES (%s, %s, %s, 'Programado')",
                           (id_pedido, id_ruta, fecha_salida))
    flash('Envío ' + seguridad.folio('ENV', id_envio) + ' programado para el pedido ' + seguridad.folio('PED', id_pedido) + '.', 'ok')
    return redirect(url_for('logistica.inicio'))


@bp.route('/<int:id_envio>/estado', methods=['POST'])
@seguridad.requiere_modulo('logistica')
def cambiar_estado(id_envio):
    envio = db.consultar_uno('SELECT * FROM envios WHERE id_envio = %s', (id_envio,))
    if envio is None:
        abort(404)
    nuevo_estado = request.form.get('estado', '')
    if envio['estado'] == 'Programado' and nuevo_estado == 'En tránsito':
        db.ejecutar("UPDATE envios SET estado = 'En tránsito' WHERE id_envio = %s", (id_envio,))
    elif envio['estado'] == 'En tránsito' and nuevo_estado == 'Entregado':
        db.ejecutar("UPDATE envios SET estado = 'Entregado', fecha_entrega = %s WHERE id_envio = %s", (db.hoy(), id_envio))
    else:
        flash('Ese cambio de estado no es válido.', 'error')
        return redirect(url_for('logistica.inicio'))
    flash('Envío ' + seguridad.folio('ENV', id_envio) + ': ' + nuevo_estado + '.', 'ok')
    return redirect(url_for('logistica.inicio'))


@bp.route('/gasto', methods=['POST'])
@seguridad.requiere_modulo('logistica')
def gasto():
    ruta = db.consultar_uno('SELECT * FROM rutas WHERE id_ruta = %s', (request.form.get('id_ruta', ''),))
    concepto = request.form.get('concepto', '')
    try:
        monto = round(float(request.form.get('monto', '')), 2)
    except ValueError:
        monto = 0
    if ruta is None or concepto not in CONCEPTOS_GASTO or monto <= 0:
        flash('Elige la ruta, el concepto y escribe el monto.', 'error')
        return redirect(url_for('logistica.inicio') + '#gastos')
    nombre = ruta['nombre'] if ruta['nombre'].lower().startswith('ruta ') else 'ruta ' + ruta['nombre']
    db.registrar_movimiento('egreso', monto, concepto + ' ' + nombre)
    flash('Gasto de ' + logica.formato_dinero(monto) + ' registrado en contabilidad.', 'ok')
    return redirect(url_for('logistica.inicio') + '#gastos')
