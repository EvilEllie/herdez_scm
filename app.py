import os
from flask import Flask, render_template, request, redirect, url_for, session, flash
from markupsafe import Markup
import config
import db
import logica
import seguridad
from modulos import catalogos, compras, inventarios, produccion, calidad, almacen, logistica, reportes

app = Flask(__name__)
app.secret_key = config.CLAVE_SECRETA

for modulo in (catalogos, compras, inventarios, produccion, calidad, almacen, logistica, reportes):
    app.register_blueprint(modulo.bp)

app.teardown_appcontext(db.cerrar_conexion)


@app.template_filter('numero')
def filtro_numero(valor):
    return logica.formato_numero(valor)


@app.template_filter('dinero')
def filtro_dinero(valor):
    return logica.formato_dinero(valor)


@app.template_filter('fecha')
def filtro_fecha(valor):
    return logica.formato_fecha(valor)


@app.template_filter('tipo')
def filtro_tipo(valor):
    return logica.NOMBRE_TIPO.get(valor, valor)


@app.template_filter('clase_estado')
def filtro_clase_estado(estado):
    verdes = ['Normal', 'Liberado', 'Entregado', 'Terminada', 'Óptimo', 'Alcanza', 'Atendida', 'Surtido', 'Pagada', 'Recibida']
    amarillos = ['Por caducar', 'En proceso', 'Programada', 'Pendiente de inspección', 'Pendiente', 'Precaución',
                 'Retenido', 'Programado', 'Por surtir']
    rojos = ['Bajo el mínimo', 'Rechazado', 'Caducado', 'Falta', 'Crítico']
    azules = ['En tránsito', 'Por enviar']
    if estado in verdes:
        return 'etiqueta verde'
    if estado in amarillos:
        return 'etiqueta amarilla'
    if estado in rojos:
        return 'etiqueta roja'
    if estado in azules:
        return 'etiqueta azul'
    return 'etiqueta gris'


@app.context_processor
def datos_generales():
    return {
        'usuario': seguridad.usuario_actual(),
        'menu': seguridad.menu_del_usuario(),
        'nombre_rol': seguridad.NOMBRES_ROL.get(session.get('rol', ''), ''),
        'puede': seguridad.puede,
        'folio': lambda prefijo, numero: Markup('<span class="folio">') + seguridad.folio(prefijo, numero) + Markup('</span>'),
    }


@app.errorhandler(403)
def sin_permiso(error):
    return render_template('error.html', titulo='Sin permiso', mensaje='Tu rol no tiene acceso a esta opción.'), 403


@app.errorhandler(404)
def no_encontrado(error):
    return render_template('error.html', titulo='No encontrado', mensaje='La página o el registro que buscas no existe.'), 404


@app.route('/')
def raiz():
    if 'id_empleado' in session:
        return redirect(url_for('panel'))
    return redirect(url_for('login'))


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        correo = request.form.get('correo', '').strip().lower()
        contrasena = request.form.get('contrasena', '')
        persona = db.consultar_uno('SELECT e.*, r.nombre AS rol FROM empleados e JOIN roles r ON r.id_rol = e.id_rol '
                                   'WHERE LOWER(e.correo) = %s', (correo,))
        if persona is None or not seguridad.contrasena_correcta(persona['contrasena'], contrasena):
            flash('Correo o contraseña incorrectos.', 'error')
            return render_template('login.html', correo=correo)
        if not persona['activo']:
            flash('Esta cuenta está dada de baja.', 'error')
            return render_template('login.html', correo=correo)
        if persona['rol'] not in seguridad.ACCESO:
            flash('Tu rol no tiene acceso al sistema de cadena de suministro.', 'error')
            return render_template('login.html', correo=correo)
        session.clear()
        session['id_empleado'] = persona['id_empleado']
        session['nombre'] = persona['nombre']
        session['rol'] = persona['rol']
        return redirect(url_for('panel'))
    return render_template('login.html', correo='')


@app.route('/salir')
def salir():
    session.clear()
    flash('Sesión cerrada.', 'ok')
    return redirect(url_for('login'))


def avisos_del_rol():
    if session['rol'] == 'director':
        return db.consultar("SELECT a.*, r.nombre AS rol FROM avisos a JOIN roles r ON r.id_rol = a.id_rol_destino "
                            "WHERE a.estado = 'Pendiente' ORDER BY a.id_aviso DESC")
    return db.consultar("SELECT a.*, r.nombre AS rol FROM avisos a JOIN roles r ON r.id_rol = a.id_rol_destino "
                        "WHERE a.estado = 'Pendiente' AND r.nombre = %s ORDER BY a.id_aviso DESC", (session['rol'],))


@app.route('/panel')
@seguridad.requiere_sesion
def panel():
    alertas = []
    avisos = []
    if seguridad.puede('compras') or seguridad.puede('reportes'):
        for articulo in logica.articulos_bajo_minimo():
            alertas.append({'tipo': 'Bajo el mínimo', 'texto': articulo['nombre'],
                            'detalle': logica.formato_numero(articulo['existencia']) + ' ' + articulo['unidad'] + ' (mínimo ' + logica.formato_numero(articulo['nivel_minimo']) + ')',
                            'enlace': url_for('inventarios.inicio', buscar=articulo['codigo']) if seguridad.puede('inventarios') else None})
        for lote in logica.lotes_por_caducar():
            alertas.append({'tipo': 'Por caducar', 'texto': lote['articulo'] + ' · lote ' + lote['numero_lote'],
                            'detalle': 'Caduca el ' + logica.formato_fecha(lote['fecha_caducidad']),
                            'enlace': url_for('inventarios.inicio', buscar=lote['numero_lote']) if seguridad.puede('inventarios') else None})

    if seguridad.puede('almacen'):
        for p in logica.pedidos_por_surtir():
            alertas.append({'tipo': 'Por surtir', 'texto': 'Pedido ' + seguridad.folio('PED', p['id_pedido']),
                            'detalle': p['cliente'], 'enlace': url_for('almacen.surtir', id_pedido=p['id_pedido'])})
        for c in db.consultar("SELECT c.id_compra, c.fecha_requerida, pr.nombre AS proveedor FROM compras c "
                              "JOIN proveedores pr ON pr.id_proveedor = c.id_proveedor WHERE c.estado = 'Pendiente' ORDER BY c.fecha_requerida"):
            alertas.append({'tipo': 'Pendiente', 'texto': 'Compra ' + seguridad.folio('COM', c['id_compra']) + ' por recibir',
                            'detalle': c['proveedor'] + ' · llega el ' + logica.formato_fecha(c['fecha_requerida']),
                            'enlace': url_for('almacen.recepcion')})

    if seguridad.puede('calidad'):
        for l in db.consultar("SELECT l.numero_lote, a.nombre FROM lotes l JOIN articulos a ON a.id_articulo = l.id_articulo "
                              "WHERE l.estado_calidad = 'Pendiente'"):
            alertas.append({'tipo': 'Pendiente de inspección', 'texto': l['nombre'], 'detalle': 'Lote ' + l['numero_lote'],
                            'enlace': url_for('calidad.inicio')})

    if seguridad.puede('logistica'):
        for p in logica.pedidos_por_enviar():
            alertas.append({'tipo': 'Por enviar', 'texto': 'Pedido ' + seguridad.folio('PED', p['id_pedido']) + ' surtido',
                            'detalle': p['cliente'], 'enlace': url_for('logistica.inicio', id_pedido=p['id_pedido'])})

    if seguridad.puede('produccion') or seguridad.puede('almacen'):
        avisos = avisos_del_rol()

    return render_template('panel.html', alertas=alertas, avisos=avisos)


@app.route('/aviso/<int:id_aviso>/atender', methods=['POST'])
@seguridad.requiere_sesion
def atender_aviso(id_aviso):
    db.ejecutar("UPDATE avisos SET estado = 'Atendido' WHERE id_aviso = %s", (id_aviso,))
    flash('Aviso marcado como atendido.', 'ok')
    return redirect(request.form.get('volver') or url_for('panel'))


def revisar_base_de_datos():
    print('')
    print('=== Herdez SCM ===')
    try:
        conexion = db.nueva_conexion()
        cursor = conexion.cursor()
        cursor.execute('SELECT COUNT(*) AS total FROM articulos')
        cursor.close()
        conexion.close()
        print('  Conectado a la base', config.MYSQL_BASE, 'en', config.MYSQL_HOST)
    except Exception as error:
        print('  No se pudo usar la base', config.MYSQL_BASE + ':', error)
        print('  Revisa que MySQL esté prendido, que exista la base del ERP (erp_centralizado.sql) y la contraseña en config.py')
    print('  Abre en el navegador:  http://localhost:5000')
    print('')


revisar_base_de_datos()

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=int(os.environ.get('PORT', 5000)), debug=False)
