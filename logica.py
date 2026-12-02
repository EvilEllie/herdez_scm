import db
import config

NOMBRE_TIPO = {'materia_prima': 'Materia prima', 'producto_terminado': 'Producto terminado'}


def existencia_disponible(id_articulo):
    fila = db.consultar_uno(
        "SELECT COALESCE(SUM(cantidad), 0) AS total FROM lotes "
        "WHERE id_articulo = %s AND estado_calidad = 'Liberado' AND cantidad > 0 AND fecha_caducidad > %s",
        (id_articulo, db.hoy()))
    return float(fila['total'])


def lotes_fefo(id_articulo):
    return db.consultar(
        "SELECT l.*, a.nombre AS articulo, a.unidad FROM lotes l JOIN articulos a ON a.id_articulo = l.id_articulo "
        "WHERE l.id_articulo = %s AND l.estado_calidad = 'Liberado' AND l.cantidad > 0 AND l.fecha_caducidad > %s "
        "ORDER BY l.fecha_caducidad, l.id_lote",
        (id_articulo, db.hoy()))


def asignar_fefo(id_articulo, cantidad):
    asignaciones = []
    pendiente = float(cantidad)
    for lote in lotes_fefo(id_articulo):
        if pendiente <= 0:
            break
        tomar = min(pendiente, float(lote['cantidad']))
        asignaciones.append({'lote': lote, 'cantidad': tomar})
        pendiente = pendiente - tomar
    return asignaciones, max(pendiente, 0)


def verificar_materiales(id_producto, cajas):
    receta = db.consultar(
        "SELECT r.id_material, r.cantidad_por_caja, a.nombre, a.unidad, a.codigo FROM recetas r "
        "JOIN articulos a ON a.id_articulo = r.id_material WHERE r.id_producto = %s ORDER BY a.codigo",
        (id_producto,))
    resultado = []
    for renglon in receta:
        necesario = round(float(renglon['cantidad_por_caja']) * float(cajas), 2)
        disponible = existencia_disponible(renglon['id_material'])
        resultado.append({
            'id_material': renglon['id_material'],
            'codigo': renglon['codigo'],
            'nombre': renglon['nombre'],
            'unidad': renglon['unidad'],
            'necesario': necesario,
            'disponible': disponible,
            'alcanza': disponible >= necesario,
            'faltante': max(round(necesario - disponible, 2), 0),
        })
    return resultado


def todo_alcanza(verificacion):
    for renglon in verificacion:
        if not renglon['alcanza']:
            return False
    return True


def dias_de_aviso(tipo, vida_util_dias):
    if tipo == 'materia_prima' and int(vida_util_dias) <= config.VIDA_UTIL_PERECEDERO:
        return config.DIAS_POR_CADUCAR_PERECEDERO
    return config.DIAS_POR_CADUCAR


def estado_lote(lote, existencia_total, nivel_minimo):
    if lote['estado_calidad'] in ('Retenido', 'Rechazado'):
        return lote['estado_calidad']
    if lote['estado_calidad'] == 'Pendiente':
        return 'Pendiente de inspección'
    if lote['fecha_caducidad'] <= db.hoy():
        return 'Caducado'
    if lote['fecha_caducidad'] <= db.sumar_dias(db.hoy(), dias_de_aviso(lote['tipo'], lote['vida_util_dias'])):
        return 'Por caducar'
    if existencia_total <= float(nivel_minimo):
        return 'Bajo el mínimo'
    return 'Normal'


def articulos_bajo_minimo():
    lista = []
    for articulo in db.consultar('SELECT * FROM articulos ORDER BY codigo'):
        total = existencia_disponible(articulo['id_articulo'])
        if total <= float(articulo['nivel_minimo']):
            articulo['existencia'] = total
            lista.append(articulo)
    return lista


def lotes_por_caducar():
    lotes = db.consultar(
        "SELECT l.*, a.nombre AS articulo, a.unidad, a.tipo, a.vida_util_dias FROM lotes l "
        "JOIN articulos a ON a.id_articulo = l.id_articulo "
        "WHERE l.cantidad > 0 AND l.estado_calidad = 'Liberado' AND l.fecha_caducidad > %s ORDER BY l.fecha_caducidad",
        (db.hoy(),))
    lista = []
    for lote in lotes:
        if lote['fecha_caducidad'] <= db.sumar_dias(db.hoy(), dias_de_aviso(lote['tipo'], lote['vida_util_dias'])):
            lista.append(lote)
    return lista


SALIDA_DEL_PEDIDO = "EXISTS (SELECT 1 FROM movimientos_almacen m WHERE m.id_pedido = p.id_pedido AND m.tipo = 'Salida')"
NO_CANCELADO = "LOWER(p.estado) NOT LIKE 'cancel%%'"


def pedidos_por_surtir():
    return db.consultar(
        "SELECT p.id_pedido, p.fecha, c.razon_social AS cliente, c.direccion, "
        "(SELECT SUM(d.cantidad) FROM detalles_pedido d WHERE d.id_pedido = p.id_pedido) AS cajas "
        "FROM pedidos p JOIN clientes c ON c.id_cliente = p.id_cliente "
        "WHERE NOT " + SALIDA_DEL_PEDIDO + " AND " + NO_CANCELADO + " ORDER BY p.fecha, p.id_pedido")


def pedidos_por_enviar():
    return db.consultar(
        "SELECT p.id_pedido, p.fecha, c.razon_social AS cliente, c.direccion FROM pedidos p "
        "JOIN clientes c ON c.id_cliente = p.id_cliente "
        "WHERE " + SALIDA_DEL_PEDIDO + " AND NOT EXISTS (SELECT 1 FROM envios e WHERE e.id_pedido = p.id_pedido) "
        "ORDER BY p.id_pedido")


def faltante_del_pedido(id_pedido):
    lineas = db.consultar(
        "SELECT d.id_producto, SUM(d.cantidad) AS cantidad, a.nombre FROM detalles_pedido d "
        "JOIN articulos a ON a.id_articulo = d.id_producto WHERE d.id_pedido = %s GROUP BY d.id_producto, a.nombre",
        (id_pedido,))
    faltantes = []
    for linea in lineas:
        disponible = existencia_disponible(linea['id_producto'])
        if disponible < float(linea['cantidad']):
            faltantes.append({'id_producto': linea['id_producto'], 'producto': linea['nombre'],
                              'cantidad': int(float(linea['cantidad']) - disponible + 0.999)})
    return faltantes


def formato_numero(valor):
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return valor
    if numero == int(numero):
        return '{:,.0f}'.format(numero)
    return '{:,.2f}'.format(numero).rstrip('0').rstrip('.')


def formato_dinero(valor):
    try:
        return '$' + '{:,.2f}'.format(float(valor))
    except (TypeError, ValueError):
        return valor


def formato_fecha(texto):
    if not texto:
        return '—'
    partes = str(texto)[:10].split('-')
    if len(partes) != 3:
        return texto
    return partes[2] + '/' + partes[1] + '/' + partes[0]
