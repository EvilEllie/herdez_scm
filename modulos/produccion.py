from flask import Blueprint, render_template, request, redirect, url_for, flash, session, abort
import db
import logica
import seguridad

bp = Blueprint('produccion', __name__, url_prefix='/produccion')


def datos_pantalla():
    productos = db.consultar("SELECT id_articulo, codigo, nombre FROM articulos WHERE tipo = 'producto_terminado' ORDER BY codigo")
    pedidos = logica.pedidos_por_surtir()
    ordenes = db.consultar("SELECT o.*, a.nombre AS producto, a.codigo, l.numero_lote FROM ordenes_produccion o "
                           "JOIN articulos a ON a.id_articulo = o.id_articulo LEFT JOIN lotes l ON l.id_orden_produccion = o.id_orden_produccion "
                           "ORDER BY CASE o.estado WHEN 'En proceso' THEN 0 WHEN 'Programada' THEN 1 ELSE 2 END, o.id_orden_produccion DESC")
    for o in ordenes:
        if o['estado'] != 'Terminada':
            o['alcanza'] = logica.todo_alcanza(logica.verificar_materiales(o['id_articulo'], o['cantidad_planeada']))
    avisos = db.consultar("SELECT * FROM avisos WHERE id_pedido IS NOT NULL AND estado = 'Pendiente' ORDER BY id_aviso DESC")
    return productos, pedidos, ordenes, avisos


def pantalla(formulario, verificacion=None):
    productos, pedidos, ordenes, avisos = datos_pantalla()
    return render_template('produccion/inicio.html', productos=productos, pedidos=pedidos, ordenes=ordenes, avisos=avisos,
                           formulario=formulario, verificacion=verificacion)


@bp.route('/')
@seguridad.requiere_modulo('produccion')
def inicio():
    formulario = {'id_producto': '', 'cantidad': '', 'id_pedido': '', 'fecha': db.hoy()}
    id_pedido = request.args.get('id_pedido', '')
    if id_pedido != '':
        formulario['id_pedido'] = id_pedido
        faltantes = logica.faltante_del_pedido(id_pedido)
        if len(faltantes) > 0:
            formulario['id_producto'] = str(faltantes[0]['id_producto'])
            formulario['cantidad'] = faltantes[0]['cantidad']
    return pantalla(formulario)


def leer_formulario():
    formulario = {
        'id_producto': request.form.get('id_producto', ''),
        'cantidad': request.form.get('cantidad', ''),
        'id_pedido': request.form.get('id_pedido', ''),
        'fecha': request.form.get('fecha', '') or db.hoy(),
    }
    error = None
    if formulario['id_producto'] == '':
        error = 'Selecciona el producto.'
    else:
        try:
            if float(formulario['cantidad']) <= 0:
                error = 'La cantidad debe ser mayor a cero.'
        except ValueError:
            error = 'Escribe la cantidad de cajas.'
    return formulario, error


@bp.route('/verificar', methods=['POST'])
@seguridad.requiere_modulo('produccion')
def verificar():
    formulario, error = leer_formulario()
    if error:
        flash(error, 'error')
        return pantalla(formulario)
    return pantalla(formulario, logica.verificar_materiales(formulario['id_producto'], formulario['cantidad']))


@bp.route('/nueva', methods=['POST'])
@seguridad.requiere_modulo('produccion')
def nueva():
    formulario, error = leer_formulario()
    if error:
        flash(error, 'error')
        return redirect(url_for('produccion.inicio'))
    if len(logica.verificar_materiales(formulario['id_producto'], 1)) == 0:
        flash('Ese producto no tiene receta. Agrégala en Catálogos.', 'error')
        return redirect(url_for('produccion.inicio'))
    id_pedido = formulario['id_pedido'] or None
    id_orden = db.ejecutar("INSERT INTO ordenes_produccion (id_articulo, cantidad_planeada, cantidad_producida, id_pedido, fecha_programada, estado, id_usuario) "
                           "VALUES (%s, %s, 0, %s, %s, 'Programada', %s)",
                           (formulario['id_producto'], formulario['cantidad'], id_pedido, formulario['fecha'], session['id_empleado']))
    numero = seguridad.folio('OP', id_orden)
    verificacion = logica.verificar_materiales(formulario['id_producto'], formulario['cantidad'])
    if logica.todo_alcanza(verificacion):
        flash('Orden ' + numero + ' creada. Los materiales alcanzan.', 'ok')
    else:
        faltan = [v['nombre'] for v in verificacion if not v['alcanza']]
        flash('Orden ' + numero + ' creada, pero faltan materiales: ' + ', '.join(faltan) + '. No se podrá iniciar hasta comprarlos.', 'aviso')
    return redirect(url_for('produccion.inicio'))


@bp.route('/<int:id_orden>/iniciar', methods=['POST'])
@seguridad.requiere_modulo('produccion')
def iniciar(id_orden):
    orden = db.consultar_uno('SELECT * FROM ordenes_produccion WHERE id_orden_produccion = %s', (id_orden,))
    if orden is None:
        abort(404)
    if not logica.todo_alcanza(logica.verificar_materiales(orden['id_articulo'], orden['cantidad_planeada'])):
        flash('No se puede iniciar ' + seguridad.folio('OP', id_orden) + ': faltan materiales.', 'error')
        return redirect(url_for('produccion.inicio'))
    db.ejecutar("UPDATE ordenes_produccion SET estado = 'En proceso' WHERE id_orden_produccion = %s", (id_orden,))
    flash('Orden ' + seguridad.folio('OP', id_orden) + ' en proceso.', 'ok')
    return redirect(url_for('produccion.inicio'))


def siguiente_numero_lote(prefijo):
    base = prefijo + db.hoy().replace('-', '')[2:] + '-'
    usados = [f['numero_lote'] for f in db.consultar('SELECT numero_lote FROM lotes WHERE numero_lote LIKE %s', (base + '%',))]
    numero = len(usados) + 1
    while base + str(numero).zfill(2) in usados:
        numero = numero + 1
    return base + str(numero).zfill(2)


def sede_del_empleado():
    fila = db.consultar_uno('SELECT id_sede FROM empleados WHERE id_empleado = %s AND id_sede IS NOT NULL', (session['id_empleado'],))
    if fila is None:
        fila = db.consultar_uno('SELECT id_sede FROM sedes ORDER BY id_sede')
    return fila['id_sede'] if fila else None


@bp.route('/<int:id_orden>/registrar', methods=['POST'])
@seguridad.requiere_modulo('produccion')
def registrar(id_orden):
    orden = db.consultar_uno('SELECT o.*, a.nombre, a.vida_util_dias FROM ordenes_produccion o JOIN articulos a ON a.id_articulo = o.id_articulo '
                             'WHERE o.id_orden_produccion = %s', (id_orden,))
    if orden is None:
        abort(404)
    if orden['estado'] != 'En proceso':
        flash('Primero inicia la orden.', 'error')
        return redirect(url_for('produccion.inicio'))
    try:
        producida = float(request.form.get('cantidad_producida', ''))
    except ValueError:
        producida = 0
    if producida <= 0:
        flash('La cantidad producida debe ser mayor a cero.', 'error')
        return redirect(url_for('produccion.inicio'))
    verificacion = logica.verificar_materiales(orden['id_articulo'], producida)
    if len(verificacion) == 0:
        flash('Ese producto no tiene receta. Agrégala en Catálogos.', 'error')
        return redirect(url_for('produccion.inicio'))
    if not logica.todo_alcanza(verificacion):
        flash('No alcanzan los materiales para ' + logica.formato_numero(producida) + ' cajas.', 'error')
        return redirect(url_for('produccion.inicio'))
    id_sede = sede_del_empleado()
    if id_sede is None:
        flash('No hay sedes registradas para guardar el lote.', 'error')
        return redirect(url_for('produccion.inicio'))

    numero_lote = siguiente_numero_lote('L')
    db.ejecutar("INSERT INTO lotes (numero_lote, id_articulo, id_sede, ubicacion, cantidad, fecha_entrada, fecha_caducidad, estado_calidad, id_orden_produccion) "
                "VALUES (%s, %s, %s, 'Por asignar', %s, %s, %s, 'Pendiente', %s)",
                (numero_lote, orden['id_articulo'], id_sede, producida, db.hoy(), db.sumar_dias(db.hoy(), orden['vida_util_dias']), id_orden))
    for material in verificacion:
        asignaciones, faltante = logica.asignar_fefo(material['id_material'], material['necesario'])
        for a in asignaciones:
            db.ejecutar('UPDATE lotes SET cantidad = cantidad - %s WHERE id_lote = %s', (a['cantidad'], a['lote']['id_lote']))
            db.ejecutar('INSERT INTO consumos_produccion (id_orden_produccion, id_lote, cantidad) VALUES (%s, %s, %s)',
                        (id_orden, a['lote']['id_lote'], a['cantidad']))
            db.ejecutar("INSERT INTO movimientos_almacen (tipo, id_lote, cantidad, fecha, id_usuario) VALUES ('Consumo', %s, %s, %s, %s)",
                        (a['lote']['id_lote'], a['cantidad'], db.hoy(), session['id_empleado']))
    db.ejecutar("UPDATE ordenes_produccion SET cantidad_producida = %s, fecha_termino = %s, estado = 'Terminada' WHERE id_orden_produccion = %s",
                (producida, db.hoy(), id_orden))
    if orden['id_pedido']:
        db.ejecutar("UPDATE avisos SET estado = 'Atendido' WHERE id_pedido = %s AND estado = 'Pendiente'", (orden['id_pedido'],))
    flash('Producción registrada: lote ' + numero_lote + ' con ' + logica.formato_numero(producida) + ' cajas. Queda pendiente de inspección de calidad.', 'ok')
    return redirect(url_for('produccion.inicio'))
