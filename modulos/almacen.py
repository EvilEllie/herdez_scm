from flask import Blueprint, render_template, request, redirect, url_for, flash, session, abort
import db
import logica
import seguridad
from modulos.produccion import siguiente_numero_lote, sede_del_empleado

bp = Blueprint('almacen', __name__, url_prefix='/almacen')


def armar_surtido(id_pedido):
    lineas = db.consultar('SELECT d.id_producto, SUM(d.cantidad) AS cantidad, a.nombre FROM detalles_pedido d '
                          'JOIN articulos a ON a.id_articulo = d.id_producto WHERE d.id_pedido = %s '
                          'GROUP BY d.id_producto, a.nombre ORDER BY MIN(d.id_detalle_pedido)', (id_pedido,))
    renglones = []
    faltantes = []
    for linea in lineas:
        asignaciones, faltante = logica.asignar_fefo(linea['id_producto'], linea['cantidad'])
        for a in asignaciones:
            renglones.append({
                'clave': str(linea['id_producto']) + '-' + str(a['lote']['id_lote']),
                'producto': linea['nombre'],
                'id_lote': a['lote']['id_lote'],
                'numero_lote': a['lote']['numero_lote'],
                'ubicacion': a['lote']['ubicacion'],
                'caducidad': a['lote']['fecha_caducidad'],
                'cantidad': a['cantidad'],
            })
        if faltante > 0:
            faltantes.append({'producto': linea['nombre'], 'cantidad': faltante})
    return renglones, faltantes


def confirmados(id_pedido):
    return session.get('surtido', {}).get(str(id_pedido), [])


def guardar_confirmado(id_pedido, clave):
    todos = session.get('surtido', {})
    lista = todos.get(str(id_pedido), [])
    if clave not in lista:
        lista.append(clave)
    todos[str(id_pedido)] = lista
    session['surtido'] = todos


def pedido_por_surtir(id_pedido):
    pedido = db.consultar_uno('SELECT p.*, c.razon_social AS cliente FROM pedidos p JOIN clientes c ON c.id_cliente = p.id_cliente '
                              'WHERE p.id_pedido = %s', (id_pedido,))
    if pedido is None:
        abort(404)
    ya_salio = db.consultar_uno("SELECT 1 AS si FROM movimientos_almacen WHERE id_pedido = %s AND tipo = 'Salida' LIMIT 1", (id_pedido,))
    return pedido, ya_salio is not None


@bp.route('/surtido')
@seguridad.requiere_modulo('almacen')
def surtido():
    return render_template('almacen/surtido_lista.html', pedidos=logica.pedidos_por_surtir(), pestana='surtido')


@bp.route('/surtido/<int:id_pedido>')
@seguridad.requiere_modulo('almacen')
def surtir(id_pedido):
    pedido, ya_salio = pedido_por_surtir(id_pedido)
    if ya_salio:
        flash('El pedido ' + seguridad.folio('PED', id_pedido) + ' ya fue surtido.', 'aviso')
        return redirect(url_for('almacen.surtido'))
    renglones, faltantes = armar_surtido(id_pedido)
    listos = confirmados(id_pedido)
    completo = len(faltantes) == 0 and len(renglones) > 0
    for r in renglones:
        r['confirmado'] = r['clave'] in listos
        if not r['confirmado']:
            completo = False
    avisado = db.consultar_uno("SELECT 1 AS si FROM avisos WHERE id_pedido = %s AND estado = 'Pendiente' LIMIT 1", (id_pedido,)) is not None
    return render_template('almacen/surtir.html', pedido=pedido, renglones=renglones, faltantes=faltantes,
                           completo=completo, avisado=avisado, pestana='surtido')


@bp.route('/surtido/<int:id_pedido>/confirmar', methods=['POST'])
@seguridad.requiere_modulo('almacen')
def confirmar(id_pedido):
    guardar_confirmado(id_pedido, request.form.get('clave', ''))
    return redirect(url_for('almacen.surtir', id_pedido=id_pedido))


@bp.route('/surtido/<int:id_pedido>/escanear', methods=['POST'])
@seguridad.requiere_modulo('almacen')
def escanear(id_pedido):
    codigo = request.form.get('codigo', '').strip().upper()
    if codigo == '':
        flash('Escanea o escribe el número de lote.', 'error')
        return redirect(url_for('almacen.surtir', id_pedido=id_pedido))
    renglones, faltantes = armar_surtido(id_pedido)
    for r in renglones:
        if r['numero_lote'].upper() == codigo:
            guardar_confirmado(id_pedido, r['clave'])
            flash('Lote ' + r['numero_lote'] + ' confirmado: ' + logica.formato_numero(r['cantidad']) + ' cajas de ' + r['producto'] + '.', 'ok')
            return redirect(url_for('almacen.surtir', id_pedido=id_pedido))
    lote = db.consultar_uno('SELECT * FROM lotes WHERE UPPER(numero_lote) = %s', (codigo,))
    if lote is None:
        flash('El lote ' + codigo + ' no existe.', 'error')
    elif lote['estado_calidad'] != 'Liberado':
        flash('El lote ' + codigo + ' está ' + lote['estado_calidad'].lower() + ' por Calidad: no se puede surtir.', 'error')
    else:
        flash('El lote ' + codigo + ' no es el indicado: surte primero los lotes de la lista, que caducan antes.', 'error')
    return redirect(url_for('almacen.surtir', id_pedido=id_pedido))


@bp.route('/surtido/<int:id_pedido>/avisar', methods=['POST'])
@seguridad.requiere_modulo('almacen')
def avisar_produccion(id_pedido):
    pedido, ya_salio = pedido_por_surtir(id_pedido)
    renglones, faltantes = armar_surtido(id_pedido)
    id_rol = db.id_rol('empleado')
    if ya_salio or len(faltantes) == 0 or id_rol is None:
        return redirect(url_for('almacen.surtir', id_pedido=id_pedido))
    partes = [logica.formato_numero(f['cantidad']) + ' cajas de ' + f['producto'] for f in faltantes]
    db.ejecutar("INSERT INTO avisos (tipo, mensaje, id_rol_destino, fecha, estado, id_pedido) VALUES ('Falta de producto', %s, %s, %s, 'Pendiente', %s)",
                ('Faltan ' + ', '.join(partes) + ' para el pedido ' + seguridad.folio('PED', id_pedido) + ' de ' + pedido['cliente'] + '.',
                 id_rol, db.hoy(), id_pedido))
    flash('Se avisó a Producción del faltante.', 'ok')
    return redirect(url_for('almacen.surtir', id_pedido=id_pedido))


@bp.route('/surtido/<int:id_pedido>/salida', methods=['POST'])
@seguridad.requiere_modulo('almacen')
def registrar_salida(id_pedido):
    pedido, ya_salio = pedido_por_surtir(id_pedido)
    if ya_salio:
        flash('Ese pedido ya fue surtido.', 'error')
        return redirect(url_for('almacen.surtido'))
    renglones, faltantes = armar_surtido(id_pedido)
    if len(faltantes) > 0:
        flash('No hay existencia suficiente para surtir completo.', 'error')
        return redirect(url_for('almacen.surtir', id_pedido=id_pedido))
    listos = confirmados(id_pedido)
    for r in renglones:
        if r['clave'] not in listos:
            flash('Confirma todos los lotes antes de registrar la salida.', 'error')
            return redirect(url_for('almacen.surtir', id_pedido=id_pedido))
    for r in renglones:
        db.ejecutar('UPDATE lotes SET cantidad = cantidad - %s WHERE id_lote = %s', (r['cantidad'], r['id_lote']))
        db.ejecutar("INSERT INTO movimientos_almacen (tipo, id_lote, cantidad, fecha, id_usuario, id_pedido) VALUES ('Salida', %s, %s, %s, %s, %s)",
                    (r['id_lote'], r['cantidad'], db.hoy(), session['id_empleado'], id_pedido))
    todos = session.get('surtido', {})
    todos.pop(str(id_pedido), None)
    session['surtido'] = todos
    flash('Salida registrada. El pedido ' + seguridad.folio('PED', id_pedido) + ' quedó surtido y listo para envío.', 'ok')
    return redirect(url_for('almacen.surtido'))


@bp.route('/recepcion')
@seguridad.requiere_modulo('almacen')
def recepcion():
    compras = db.consultar("SELECT c.*, p.nombre AS proveedor FROM compras c JOIN proveedores p ON p.id_proveedor = c.id_proveedor "
                           "WHERE c.estado = 'Pendiente' ORDER BY c.fecha_requerida, c.id_compra")
    for c in compras:
        c['renglones'] = db.consultar("SELECT d.*, a.codigo, a.nombre, a.unidad, a.vida_util_dias FROM detalles_compra d "
                                      "JOIN articulos a ON a.id_articulo = d.id_articulo WHERE d.id_compra = %s ORDER BY d.id_detalle_compra",
                                      (c['id_compra'],))
        for r in c['renglones']:
            r['caducidad'] = db.sumar_dias(db.hoy(), r['vida_util_dias'])
    entradas = db.consultar("SELECT m.*, l.numero_lote, l.ubicacion, a.nombre, a.unidad, p.nombre AS proveedor FROM movimientos_almacen m "
                            "JOIN lotes l ON l.id_lote = m.id_lote JOIN articulos a ON a.id_articulo = l.id_articulo "
                            "LEFT JOIN proveedores p ON p.id_proveedor = l.id_proveedor "
                            "WHERE m.tipo = 'Entrada' AND m.id_compra IS NOT NULL ORDER BY m.fecha DESC, m.id_movimiento_almacen DESC LIMIT 8")
    return render_template('almacen/recepcion.html', compras=compras, entradas=entradas, pestana='recepcion',
                           minimo=db.sumar_dias(db.hoy(), 1))


@bp.route('/recepcion/<int:id_compra>', methods=['POST'])
@seguridad.requiere_modulo('almacen')
def recibir(id_compra):
    compra = db.consultar_uno('SELECT * FROM compras WHERE id_compra = %s', (id_compra,))
    if compra is None:
        abort(404)
    if compra['estado'] != 'Pendiente':
        flash('Esa compra ya se recibió.', 'error')
        return redirect(url_for('almacen.recepcion'))
    renglones = db.consultar('SELECT d.*, a.codigo FROM detalles_compra d JOIN articulos a ON a.id_articulo = d.id_articulo '
                             'WHERE d.id_compra = %s ORDER BY d.id_detalle_compra', (id_compra,))
    datos = []
    for r in renglones:
        clave = str(r['id_detalle_compra'])
        try:
            cantidad = float(request.form.get('cantidad_' + clave, ''))
        except ValueError:
            cantidad = -1
        caducidad = request.form.get('caducidad_' + clave, '')
        ubicacion = request.form.get('ubicacion_' + clave, '').strip().upper()
        if cantidad < 0 or caducidad == '' or ubicacion == '':
            flash('Llena cantidad, caducidad y ubicación de cada material.', 'error')
            return redirect(url_for('almacen.recepcion'))
        if caducidad <= db.hoy():
            flash('La caducidad debe ser posterior a hoy.', 'error')
            return redirect(url_for('almacen.recepcion'))
        datos.append((r, cantidad, caducidad, ubicacion))
    id_sede = sede_del_empleado()
    if id_sede is None:
        flash('No hay sedes registradas para guardar los lotes.', 'error')
        return redirect(url_for('almacen.recepcion'))
    lotes = []
    for r, cantidad, caducidad, ubicacion in datos:
        if cantidad == 0:
            continue
        numero = siguiente_numero_lote('MP')
        id_lote = db.ejecutar("INSERT INTO lotes (numero_lote, id_articulo, id_sede, ubicacion, cantidad, fecha_entrada, fecha_caducidad, estado_calidad, id_proveedor) "
                              "VALUES (%s, %s, %s, %s, %s, %s, %s, 'Liberado', %s)",
                              (numero, r['id_articulo'], id_sede, ubicacion, cantidad, db.hoy(), caducidad, compra['id_proveedor']))
        db.ejecutar("INSERT INTO movimientos_almacen (tipo, id_lote, cantidad, fecha, id_usuario, id_compra) VALUES ('Entrada', %s, %s, %s, %s, %s)",
                    (id_lote, cantidad, db.hoy(), session['id_empleado'], id_compra))
        lotes.append(numero)
    db.ejecutar("UPDATE compras SET estado = 'Recibida' WHERE id_compra = %s", (id_compra,))
    db.ejecutar("UPDATE avisos SET estado = 'Atendido' WHERE id_compra = %s AND estado = 'Pendiente'", (id_compra,))
    flash('Compra ' + seguridad.folio('COM', id_compra) + ' recibida en ' + str(len(lotes)) + (' lote: ' if len(lotes) == 1 else ' lotes: ') + ', '.join(lotes) + '.', 'ok')
    return redirect(url_for('almacen.recepcion'))


@bp.route('/ubicacion', methods=['GET', 'POST'])
@seguridad.requiere_modulo('almacen')
def ubicacion():
    if request.method == 'POST':
        id_lote = request.form.get('id_lote', '')
        nueva = request.form.get('ubicacion', '').strip().upper()
        lote = db.consultar_uno('SELECT * FROM lotes WHERE id_lote = %s', (id_lote,))
        if lote is None or nueva == '':
            flash('Escribe la ubicación.', 'error')
            return redirect(url_for('almacen.ubicacion'))
        db.ejecutar('UPDATE lotes SET ubicacion = %s WHERE id_lote = %s', (nueva, id_lote))
        if lote['ubicacion'] == 'Por asignar':
            db.ejecutar("INSERT INTO movimientos_almacen (tipo, id_lote, cantidad, fecha, id_usuario) VALUES ('Entrada', %s, %s, %s, %s)",
                        (id_lote, lote['cantidad'], db.hoy(), session['id_empleado']))
        flash('Lote ' + lote['numero_lote'] + ' ubicado en ' + nueva + '.', 'ok')
        return redirect(url_for('almacen.ubicacion'))

    por_ubicar = db.consultar("SELECT l.*, a.nombre FROM lotes l JOIN articulos a ON a.id_articulo = l.id_articulo "
                              "WHERE l.ubicacion = 'Por asignar' AND l.estado_calidad = 'Liberado' AND l.cantidad > 0 ORDER BY l.id_lote")
    en_espera = db.consultar("SELECT l.*, a.nombre FROM lotes l JOIN articulos a ON a.id_articulo = l.id_articulo "
                             "WHERE l.estado_calidad = 'Pendiente' ORDER BY l.id_lote")
    return render_template('almacen/ubicacion.html', por_ubicar=por_ubicar, en_espera=en_espera, pestana='ubicacion')
