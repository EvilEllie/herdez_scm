from flask import Blueprint, render_template, request, redirect, url_for, flash, session
import db
import logica
import seguridad

bp = Blueprint('inventarios', __name__, url_prefix='/inventarios')

ESTADOS = ['Normal', 'Por caducar', 'Bajo el mínimo', 'Pendiente de inspección', 'Retenido', 'Caducado']


@bp.route('/')
@seguridad.requiere_modulo('inventarios')
def inicio():
    tipo = request.args.get('tipo', '')
    estado = request.args.get('estado', '')
    buscar = request.args.get('buscar', '').strip()

    sql = ("SELECT l.*, a.codigo, a.nombre AS articulo, a.tipo, a.unidad, a.nivel_minimo, a.vida_util_dias, s.nombre AS sede "
           "FROM lotes l JOIN articulos a ON a.id_articulo = l.id_articulo JOIN sedes s ON s.id_sede = l.id_sede "
           "WHERE (l.cantidad > 0 OR l.estado_calidad IN ('Pendiente', 'Retenido'))")
    parametros = []
    if tipo != '':
        sql = sql + ' AND a.tipo = %s'
        parametros.append(tipo)
    if buscar != '':
        sql = sql + ' AND (a.nombre LIKE %s OR a.codigo LIKE %s OR l.numero_lote LIKE %s)'
        texto = '%' + buscar + '%'
        parametros.extend([texto, texto, texto])
    sql = sql + ' ORDER BY a.codigo, l.fecha_caducidad'

    totales = {}
    lotes = []
    for lote in db.consultar(sql, tuple(parametros)):
        if lote['id_articulo'] not in totales:
            totales[lote['id_articulo']] = logica.existencia_disponible(lote['id_articulo'])
        lote['estado'] = logica.estado_lote(lote, totales[lote['id_articulo']], lote['nivel_minimo'])
        if estado == '' or lote['estado'] == estado:
            lotes.append(lote)

    articulos = db.consultar('SELECT * FROM articulos ORDER BY tipo DESC, codigo')
    for a in articulos:
        a['existencia'] = logica.existencia_disponible(a['id_articulo'])
        a['bajo'] = a['existencia'] <= float(a['nivel_minimo'])
    solicitudes = db.consultar("SELECT s.*, a.nombre, a.unidad, e.nombre AS empleado FROM solicitudes_reabastecimiento s "
                               "JOIN articulos a ON a.id_articulo = s.id_articulo LEFT JOIN empleados e ON e.id_empleado = s.id_usuario "
                               "ORDER BY s.id_solicitud_reabastecimiento DESC")
    return render_template('inventarios/inicio.html', lotes=lotes, articulos=articulos, solicitudes=solicitudes,
                           tipos=logica.NOMBRE_TIPO, estados=ESTADOS, tipo=tipo, estado=estado, buscar=buscar)


@bp.route('/minimo/<int:id_articulo>', methods=['POST'])
@seguridad.requiere_modulo('inventarios')
def cambiar_minimo(id_articulo):
    try:
        minimo = float(request.form.get('nivel_minimo', ''))
    except ValueError:
        minimo = -1
    if minimo < 0:
        flash('El nivel mínimo debe ser un número mayor o igual a cero.', 'error')
        return redirect(url_for('inventarios.inicio') + '#minimos')
    articulo = db.consultar_uno('SELECT nombre FROM articulos WHERE id_articulo = %s', (id_articulo,))
    db.ejecutar('UPDATE articulos SET nivel_minimo = %s WHERE id_articulo = %s', (minimo, id_articulo))
    flash('Nivel mínimo de ' + articulo['nombre'] + ' actualizado.', 'ok')
    return redirect(url_for('inventarios.inicio') + '#minimos')


@bp.route('/solicitud', methods=['POST'])
@seguridad.requiere_modulo('inventarios')
def solicitar():
    id_articulo = request.form.get('id_articulo', '')
    try:
        cantidad = float(request.form.get('cantidad', ''))
    except ValueError:
        cantidad = 0
    if cantidad <= 0:
        flash('La cantidad debe ser mayor a cero.', 'error')
        return redirect(url_for('inventarios.inicio') + '#minimos')
    articulo = db.consultar_uno('SELECT nombre, unidad, tipo FROM articulos WHERE id_articulo = %s', (id_articulo,))
    if articulo is None or articulo['tipo'] != 'materia_prima':
        flash('Solo se reabastece materia prima.', 'error')
        return redirect(url_for('inventarios.inicio') + '#minimos')
    nuevo = db.ejecutar("INSERT INTO solicitudes_reabastecimiento (id_articulo, cantidad, fecha, estado, id_usuario) "
                        "VALUES (%s, %s, %s, 'Pendiente', %s)", (id_articulo, cantidad, db.hoy(), session['id_empleado']))
    flash('Solicitud ' + seguridad.folio('SOL', nuevo) + ' creada: ' + logica.formato_numero(cantidad) + ' ' + articulo['unidad'] + ' de ' + articulo['nombre'] + '.', 'ok')
    return redirect(url_for('inventarios.inicio') + '#solicitudes')
