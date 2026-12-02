from flask import Blueprint, render_template, request, redirect, url_for, flash, session, abort
import db
import logica
import seguridad

bp = Blueprint('compras', __name__, url_prefix='/compras')


def lista_compras():
    compras = db.consultar("SELECT c.*, p.nombre AS proveedor, e.nombre AS empleado FROM compras c "
                           "JOIN proveedores p ON p.id_proveedor = c.id_proveedor LEFT JOIN empleados e ON e.id_empleado = c.id_usuario "
                           "ORDER BY CASE c.estado WHEN 'Pendiente' THEN 0 WHEN 'Recibida' THEN 1 ELSE 2 END, c.id_compra DESC")
    for c in compras:
        c['renglones'] = db.consultar("SELECT d.cantidad, a.nombre, a.unidad FROM detalles_compra d "
                                      "JOIN articulos a ON a.id_articulo = d.id_articulo WHERE d.id_compra = %s ORDER BY d.id_detalle_compra",
                                      (c['id_compra'],))
    return compras


@bp.route('/')
@seguridad.requiere_modulo('compras')
def inicio():
    proveedores = db.consultar('SELECT * FROM proveedores ORDER BY nombre')
    for p in proveedores:
        p['materiales'] = db.consultar("SELECT a.nombre FROM proveedor_articulos pa JOIN articulos a ON a.id_articulo = pa.id_articulo "
                                       "WHERE pa.id_proveedor = %s ORDER BY a.nombre", (p['id_proveedor'],))
    materiales = db.consultar("SELECT * FROM articulos WHERE tipo = 'materia_prima' ORDER BY codigo")
    solicitudes = db.consultar("SELECT s.*, a.nombre, a.unidad FROM solicitudes_reabastecimiento s "
                               "JOIN articulos a ON a.id_articulo = s.id_articulo WHERE s.estado = 'Pendiente' "
                               "ORDER BY s.id_solicitud_reabastecimiento")
    elegida = None
    id_solicitud = request.args.get('solicitud', '')
    for s in solicitudes:
        if str(s['id_solicitud_reabastecimiento']) == id_solicitud:
            elegida = s
            s['proveedor_sugerido'] = db.consultar_uno('SELECT id_proveedor FROM proveedor_articulos WHERE id_articulo = %s '
                                                       'ORDER BY id_proveedor', (s['id_articulo'],))
    return render_template('compras/inicio.html', compras=lista_compras(), proveedores=proveedores, materiales=materiales,
                           solicitudes=solicitudes, elegida=elegida, minimo=db.sumar_dias(db.hoy(), 1))


@bp.route('/nueva', methods=['POST'])
@seguridad.requiere_modulo('compras')
def nueva():
    id_proveedor = request.form.get('id_proveedor', '')
    fecha_requerida = request.form.get('fecha_requerida', '')
    articulos = request.form.getlist('id_articulo')
    cantidades = request.form.getlist('cantidad')
    proveedor = db.consultar_uno('SELECT * FROM proveedores WHERE id_proveedor = %s', (id_proveedor,))
    if proveedor is None or fecha_requerida == '':
        flash('Elige el proveedor y la fecha en que debe llegar la compra.', 'error')
        return redirect(url_for('compras.inicio'))
    if fecha_requerida < db.hoy():
        flash('La fecha requerida no puede ser anterior a hoy.', 'error')
        return redirect(url_for('compras.inicio'))

    surte = []
    for fila in db.consultar('SELECT id_articulo FROM proveedor_articulos WHERE id_proveedor = %s', (id_proveedor,)):
        surte.append(str(fila['id_articulo']))
    renglones = []
    for i in range(len(articulos)):
        if articulos[i] == '':
            continue
        try:
            cantidad = float(cantidades[i])
        except (ValueError, IndexError):
            cantidad = 0
        if cantidad <= 0:
            flash('Escribe una cantidad mayor a cero en cada material.', 'error')
            return redirect(url_for('compras.inicio'))
        articulo = db.consultar_uno('SELECT * FROM articulos WHERE id_articulo = %s', (articulos[i],))
        if articulo is None or articulo['tipo'] != 'materia_prima':
            flash('Solo se compra materia prima.', 'error')
            return redirect(url_for('compras.inicio'))
        if len(surte) > 0 and articulos[i] not in surte:
            flash(proveedor['nombre'] + ' no surte ' + articulo['nombre'] + '.', 'error')
            return redirect(url_for('compras.inicio'))
        renglones.append((articulos[i], cantidad))
    if len(renglones) == 0:
        flash('Agrega al menos un material a la compra.', 'error')
        return redirect(url_for('compras.inicio'))

    id_compra = db.ejecutar("INSERT INTO compras (id_proveedor, fecha_registro, fecha_requerida, estado, id_usuario) "
                            "VALUES (%s, %s, %s, 'Pendiente', %s)", (id_proveedor, db.hoy(), fecha_requerida, session['id_empleado']))
    for id_articulo, cantidad in renglones:
        db.ejecutar('INSERT INTO detalles_compra (id_compra, id_articulo, cantidad) VALUES (%s, %s, %s)', (id_compra, id_articulo, cantidad))
        db.ejecutar("UPDATE solicitudes_reabastecimiento SET estado = 'Atendida' WHERE id_articulo = %s AND estado = 'Pendiente'", (id_articulo,))
    numero = seguridad.folio('COM', id_compra)
    id_rol = db.id_rol('empleado')
    if id_rol:
        db.ejecutar("INSERT INTO avisos (tipo, mensaje, id_rol_destino, fecha, estado, id_compra) VALUES ('Compra por recibir', %s, %s, %s, 'Pendiente', %s)",
                    ('La compra ' + numero + ' de ' + proveedor['nombre'] + ' llega el ' + logica.formato_fecha(fecha_requerida) + '.',
                     id_rol, db.hoy(), id_compra))
    flash('Compra ' + numero + ' registrada. Almacén la recibirá cuando llegue.', 'ok')
    return redirect(url_for('compras.inicio'))


@bp.route('/<int:id_compra>/pagar', methods=['POST'])
@seguridad.requiere_modulo('compras')
def pagar(id_compra):
    compra = db.consultar_uno('SELECT * FROM compras WHERE id_compra = %s', (id_compra,))
    if compra is None:
        abort(404)
    if compra['estado'] != 'Recibida':
        flash('Solo se pagan compras ya recibidas.', 'error')
        return redirect(url_for('compras.inicio'))
    try:
        monto = round(float(request.form.get('monto', '')), 2)
    except ValueError:
        monto = 0
    if monto <= 0:
        flash('Escribe el monto pagado al proveedor.', 'error')
        return redirect(url_for('compras.inicio'))
    db.registrar_movimiento('egreso', monto, 'Pago compra #' + str(id_compra))
    db.ejecutar("UPDATE compras SET estado = 'Pagada' WHERE id_compra = %s", (id_compra,))
    flash('Pago de ' + logica.formato_dinero(monto) + ' registrado en contabilidad para la compra ' + seguridad.folio('COM', id_compra) + '.', 'ok')
    return redirect(url_for('compras.inicio'))
