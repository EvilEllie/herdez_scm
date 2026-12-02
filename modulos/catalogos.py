import pymysql
from flask import Blueprint, render_template, request, redirect, url_for, flash
import db
import logica
import seguridad

bp = Blueprint('catalogos', __name__, url_prefix='/catalogos')


def numero(texto, minimo=0):
    try:
        valor = float(texto)
    except (TypeError, ValueError):
        return None
    return valor if valor >= minimo else None


@bp.route('/')
@seguridad.requiere_modulo('catalogos')
def inicio():
    articulos = db.consultar('SELECT * FROM articulos ORDER BY tipo DESC, codigo')
    proveedores = db.consultar('SELECT * FROM proveedores ORDER BY nombre')
    for p in proveedores:
        p['materiales'] = db.consultar("SELECT a.nombre FROM proveedor_articulos pa JOIN articulos a ON a.id_articulo = pa.id_articulo "
                                       "WHERE pa.id_proveedor = %s ORDER BY a.nombre", (p['id_proveedor'],))
    productos = [a for a in articulos if a['tipo'] == 'producto_terminado']
    materiales = [a for a in articulos if a['tipo'] == 'materia_prima']
    for p in productos:
        p['receta'] = db.consultar("SELECT r.id_receta, r.cantidad_por_caja, a.nombre, a.unidad FROM recetas r "
                                   "JOIN articulos a ON a.id_articulo = r.id_material WHERE r.id_producto = %s ORDER BY a.codigo",
                                   (p['id_articulo'],))
    rutas = db.consultar('SELECT r.*, s.nombre AS sede FROM rutas r JOIN sedes s ON s.id_sede = r.id_sede_origen ORDER BY r.nombre')
    for r in rutas:
        r['paradas'] = db.consultar('SELECT destino FROM ruta_destinos WHERE id_ruta = %s ORDER BY orden', (r['id_ruta'],))
    sedes = db.consultar('SELECT * FROM sedes ORDER BY nombre')
    return render_template('catalogos/inicio.html', articulos=articulos, proveedores=proveedores, productos=productos,
                           materiales=materiales, rutas=rutas, sedes=sedes, tipos=logica.NOMBRE_TIPO)


@bp.route('/articulo', methods=['POST'])
@seguridad.requiere_modulo('catalogos')
def nuevo_articulo():
    codigo = request.form.get('codigo', '').strip().upper()
    nombre = request.form.get('nombre', '').strip()
    tipo = request.form.get('tipo', '')
    unidad = request.form.get('unidad', '').strip()
    vida_util = numero(request.form.get('vida_util_dias'), 1)
    minimo = numero(request.form.get('nivel_minimo'), 0)
    if codigo == '' or nombre == '' or unidad == '' or tipo not in logica.NOMBRE_TIPO or vida_util is None or minimo is None:
        flash('Llena todos los datos del artículo.', 'error')
        return redirect(url_for('catalogos.inicio') + '#articulos')
    try:
        db.ejecutar('INSERT INTO articulos (codigo, nombre, tipo, unidad, vida_util_dias, nivel_minimo) VALUES (%s, %s, %s, %s, %s, %s)',
                    (codigo, nombre, tipo, unidad, int(vida_util), minimo))
    except pymysql.err.IntegrityError:
        flash('Ya existe un artículo con el código ' + codigo + '.', 'error')
        return redirect(url_for('catalogos.inicio') + '#articulos')
    flash('Artículo ' + codigo + ' dado de alta.', 'ok')
    return redirect(url_for('catalogos.inicio') + '#articulos')


@bp.route('/proveedor', methods=['POST'])
@seguridad.requiere_modulo('catalogos')
def nuevo_proveedor():
    nombre = request.form.get('nombre', '').strip()
    if nombre == '':
        flash('Escribe el nombre del proveedor.', 'error')
        return redirect(url_for('catalogos.inicio') + '#proveedores')
    id_proveedor = db.ejecutar('INSERT INTO proveedores (nombre, contacto, telefono) VALUES (%s, %s, %s)',
                               (nombre, request.form.get('contacto', '').strip() or None, request.form.get('telefono', '').strip() or None))
    for id_articulo in set(request.form.getlist('materiales')):
        db.ejecutar('INSERT INTO proveedor_articulos (id_proveedor, id_articulo) VALUES (%s, %s)', (id_proveedor, id_articulo))
    flash('Proveedor ' + nombre + ' dado de alta.', 'ok')
    return redirect(url_for('catalogos.inicio') + '#proveedores')


@bp.route('/receta', methods=['POST'])
@seguridad.requiere_modulo('catalogos')
def agregar_a_receta():
    id_producto = request.form.get('id_producto', '')
    id_material = request.form.get('id_material', '')
    cantidad = numero(request.form.get('cantidad_por_caja'), 0.001)
    if id_producto == '' or id_material == '' or cantidad is None:
        flash('Elige el material y la cantidad por caja.', 'error')
        return redirect(url_for('catalogos.inicio') + '#recetas')
    try:
        db.ejecutar('INSERT INTO recetas (id_producto, id_material, cantidad_por_caja) VALUES (%s, %s, %s)', (id_producto, id_material, cantidad))
    except pymysql.err.IntegrityError:
        flash('Ese material ya está en la receta.', 'error')
        return redirect(url_for('catalogos.inicio') + '#recetas')
    flash('Material agregado a la receta.', 'ok')
    return redirect(url_for('catalogos.inicio') + '#recetas')


@bp.route('/receta/<int:id_receta>/quitar', methods=['POST'])
@seguridad.requiere_modulo('catalogos')
def quitar_de_receta(id_receta):
    db.ejecutar('DELETE FROM recetas WHERE id_receta = %s', (id_receta,))
    flash('Material quitado de la receta.', 'ok')
    return redirect(url_for('catalogos.inicio') + '#recetas')


@bp.route('/ruta', methods=['POST'])
@seguridad.requiere_modulo('catalogos')
def nueva_ruta():
    nombre = request.form.get('nombre', '').strip()
    id_sede = request.form.get('id_sede_origen', '')
    paradas = [p.strip() for p in request.form.get('paradas', '').splitlines() if p.strip() != '']
    if nombre == '' or id_sede == '' or len(paradas) == 0:
        flash('Escribe el nombre, la sede de salida y al menos una parada.', 'error')
        return redirect(url_for('catalogos.inicio') + '#rutas')
    id_ruta = db.ejecutar('INSERT INTO rutas (nombre, id_sede_origen) VALUES (%s, %s)', (nombre, id_sede))
    for orden, destino in enumerate(paradas, start=1):
        db.ejecutar('INSERT INTO ruta_destinos (id_ruta, orden, destino) VALUES (%s, %s, %s)', (id_ruta, orden, destino))
    flash('Ruta ' + nombre + ' dada de alta con ' + str(len(paradas)) + ' paradas.', 'ok')
    return redirect(url_for('catalogos.inicio') + '#rutas')
