import datetime
import decimal
import pymysql
from flask import g
import config


def nueva_conexion():
    return pymysql.connect(host=config.MYSQL_HOST, port=config.MYSQL_PUERTO, user=config.MYSQL_USUARIO,
                           password=config.MYSQL_CONTRASENA, database=config.MYSQL_BASE, charset='utf8mb4',
                           cursorclass=pymysql.cursors.DictCursor, autocommit=False)


def obtener_conexion():
    if 'conexion' not in g:
        g.conexion = nueva_conexion()
    return g.conexion


def cerrar_conexion(error=None):
    conexion = g.pop('conexion', None)
    if conexion is None:
        return
    if error is None:
        conexion.commit()
    else:
        conexion.rollback()
    conexion.close()


def limpiar_valor(valor):
    if isinstance(valor, datetime.datetime):
        return valor.strftime('%Y-%m-%d %H:%M:%S')
    if isinstance(valor, datetime.date):
        return valor.strftime('%Y-%m-%d')
    if isinstance(valor, decimal.Decimal):
        return float(valor)
    return valor


def limpiar_fila(fila):
    resultado = {}
    for llave in fila.keys():
        resultado[llave] = limpiar_valor(fila[llave])
    return resultado


def consultar(sql, parametros=()):
    cursor = obtener_conexion().cursor()
    cursor.execute(sql, parametros)
    filas = cursor.fetchall()
    cursor.close()
    lista = []
    for fila in filas:
        lista.append(limpiar_fila(fila))
    return lista


def consultar_uno(sql, parametros=()):
    filas = consultar(sql, parametros)
    if len(filas) == 0:
        return None
    return filas[0]


def ejecutar(sql, parametros=()):
    cursor = obtener_conexion().cursor()
    cursor.execute(sql, parametros)
    nuevo_id = cursor.lastrowid
    cursor.close()
    return nuevo_id


def registrar_movimiento(tipo, monto, concepto):
    cursor = obtener_conexion().cursor()
    cursor.execute('CALL registrar_movimiento(%s, %s, %s, NULL)', (tipo, monto, concepto))
    fila = cursor.fetchone()
    while cursor.nextset():
        pass
    cursor.close()
    return fila['id_movimiento_contable']


def id_rol(nombre):
    fila = consultar_uno('SELECT id_rol FROM roles WHERE nombre = %s', (nombre,))
    return fila['id_rol'] if fila else None


def hoy():
    return datetime.date.today().strftime('%Y-%m-%d')


def sumar_dias(fecha_texto, dias):
    fecha = datetime.datetime.strptime(fecha_texto[:10], '%Y-%m-%d').date()
    return (fecha + datetime.timedelta(days=dias)).strftime('%Y-%m-%d')


def dias_entre(fecha_inicio, fecha_fin):
    inicio = datetime.datetime.strptime(fecha_inicio[:10], '%Y-%m-%d').date()
    fin = datetime.datetime.strptime(fecha_fin[:10], '%Y-%m-%d').date()
    return (fin - inicio).days
