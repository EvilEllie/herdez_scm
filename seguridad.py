from functools import wraps
from flask import session, redirect, url_for, flash, abort
import bcrypt
from werkzeug.security import check_password_hash

OPERACION = ['catalogos', 'compras', 'inventarios', 'produccion', 'calidad', 'almacen', 'logistica']

ACCESO = {
    'director': OPERACION + ['reportes'],
    'gerente': ['reportes'],
    'empleado': OPERACION,
}

NOMBRES_ROL = {'director': 'Director', 'gerente': 'Gerente', 'empleado': 'Empleado'}

MODULOS = [
    {'clave': 'catalogos', 'nombre': 'Catálogos', 'ruta': 'catalogos.inicio'},
    {'clave': 'compras', 'nombre': 'Compras', 'ruta': 'compras.inicio'},
    {'clave': 'inventarios', 'nombre': 'Inventarios', 'ruta': 'inventarios.inicio'},
    {'clave': 'produccion', 'nombre': 'Producción', 'ruta': 'produccion.inicio'},
    {'clave': 'calidad', 'nombre': 'Calidad', 'ruta': 'calidad.inicio'},
    {'clave': 'almacen', 'nombre': 'Almacén', 'ruta': 'almacen.surtido'},
    {'clave': 'logistica', 'nombre': 'Logística', 'ruta': 'logistica.inicio'},
    {'clave': 'reportes', 'nombre': 'Reportes', 'ruta': 'reportes.inicio'},
]


def contrasena_correcta(guardada, escrita):
    if not guardada:
        return False
    if guardada.startswith('$2'):
        return bcrypt.checkpw(escrita.encode('utf-8'), guardada.encode('utf-8'))
    try:
        return check_password_hash(guardada, escrita)
    except ValueError:
        return False


def usuario_actual():
    if 'id_empleado' not in session:
        return None
    return {'id': session['id_empleado'], 'nombre': session['nombre'], 'rol': session['rol']}


def puede(modulo):
    return modulo in ACCESO.get(session.get('rol', ''), [])


def menu_del_usuario():
    menu = []
    for modulo in MODULOS:
        if puede(modulo['clave']):
            menu.append(modulo)
    return menu


def requiere_sesion(funcion):
    @wraps(funcion)
    def envoltura(*args, **kwargs):
        if 'id_empleado' not in session:
            flash('Inicia sesión para continuar.', 'aviso')
            return redirect(url_for('login'))
        return funcion(*args, **kwargs)
    return envoltura


def requiere_modulo(modulo):
    def decorador(funcion):
        @wraps(funcion)
        def envoltura(*args, **kwargs):
            if 'id_empleado' not in session:
                flash('Inicia sesión para continuar.', 'aviso')
                return redirect(url_for('login'))
            if not puede(modulo):
                abort(403)
            return funcion(*args, **kwargs)
        return envoltura
    return decorador


def folio(prefijo, numero):
    return prefijo + '-' + str(numero).zfill(4)
