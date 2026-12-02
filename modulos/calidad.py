from flask import Blueprint, render_template, request, redirect, url_for, flash, session, abort
import db
import seguridad

bp = Blueprint('calidad', __name__, url_prefix='/calidad')

RESULTADOS = ['Liberado', 'Retenido', 'Rechazado']


@bp.route('/')
@seguridad.requiere_modulo('calidad')
def inicio():
    pendientes = db.consultar("SELECT l.*, a.nombre AS producto, a.codigo FROM lotes l "
                              "JOIN articulos a ON a.id_articulo = l.id_articulo "
                              "WHERE l.estado_calidad IN ('Pendiente', 'Retenido') "
                              "ORDER BY CASE l.estado_calidad WHEN 'Pendiente' THEN 0 ELSE 1 END, l.id_lote")
    inspecciones = db.consultar("SELECT i.*, l.numero_lote, a.nombre AS producto, e.nombre AS responsable FROM inspecciones_calidad i "
                                "JOIN lotes l ON l.id_lote = i.id_lote JOIN articulos a ON a.id_articulo = l.id_articulo "
                                "LEFT JOIN empleados e ON e.id_empleado = i.id_usuario ORDER BY i.id_inspeccion_calidad DESC LIMIT 12")
    return render_template('calidad/inicio.html', pendientes=pendientes, inspecciones=inspecciones)


@bp.route('/<int:id_lote>', methods=['POST'])
@seguridad.requiere_modulo('calidad')
def inspeccionar(id_lote):
    resultado = request.form.get('resultado', '')
    observaciones = request.form.get('observaciones', '').strip()
    if resultado not in RESULTADOS:
        flash('Elige un resultado válido.', 'error')
        return redirect(url_for('calidad.inicio'))
    lote = db.consultar_uno('SELECT * FROM lotes WHERE id_lote = %s', (id_lote,))
    if lote is None:
        abort(404)
    if resultado != 'Liberado' and observaciones == '':
        flash('Escribe en observaciones el motivo para retener o rechazar el lote.', 'error')
        return redirect(url_for('calidad.inicio'))
    db.ejecutar('INSERT INTO inspecciones_calidad (id_lote, resultado, observaciones, fecha, id_usuario) VALUES (%s, %s, %s, %s, %s)',
                (id_lote, resultado, observaciones or None, db.hoy(), session['id_empleado']))
    if resultado == 'Liberado':
        db.ejecutar("UPDATE lotes SET estado_calidad = 'Liberado' WHERE id_lote = %s", (id_lote,))
        flash('Lote ' + lote['numero_lote'] + ' liberado. Ya se puede surtir.', 'ok')
    else:
        db.ejecutar("UPDATE lotes SET estado_calidad = %s, ubicacion = 'Cuarentena' WHERE id_lote = %s", (resultado, id_lote))
        flash('Lote ' + lote['numero_lote'] + ' ' + resultado.lower() + '. No se podrá surtir.', 'aviso')
    return redirect(url_for('calidad.inicio'))
