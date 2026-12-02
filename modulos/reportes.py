import csv
import io
from flask import Blueprint, render_template, request, Response
import db
import logica
import seguridad

bp = Blueprint('reportes', __name__, url_prefix='/reportes')


def nivel(valor, optimo, precaucion, mayor_es_mejor=True):
    if mayor_es_mejor:
        if valor >= optimo:
            return 'Óptimo'
        return 'Precaución' if valor >= precaucion else 'Crítico'
    if valor <= optimo:
        return 'Óptimo'
    return 'Precaución' if valor <= precaucion else 'Crítico'


def estado_scm(p):
    if p['estado_envio']:
        return p['estado_envio']
    if p['fecha_salida_almacen']:
        return 'Surtido'
    return 'Por surtir'


def calcular(desde, hasta):
    entregados = db.consultar("SELECT e.*, p.fecha AS fecha_pedido, r.nombre AS ruta FROM envios e "
                              "JOIN pedidos p ON p.id_pedido = e.id_pedido JOIN rutas r ON r.id_ruta = e.id_ruta "
                              "WHERE e.estado = 'Entregado' AND e.fecha_entrega >= %s AND e.fecha_entrega <= %s", (desde, hasta))
    total_dias = 0
    for e in entregados:
        total_dias = total_dias + db.dias_entre(e['fecha_pedido'], e['fecha_entrega'])
    promedio = round(total_dias / float(len(entregados)), 1) if len(entregados) > 0 else 0

    salidas = db.consultar_uno("SELECT COALESCE(SUM(m.cantidad), 0) AS total FROM movimientos_almacen m JOIN lotes l ON l.id_lote = m.id_lote "
                               "JOIN articulos a ON a.id_articulo = l.id_articulo WHERE m.tipo = 'Salida' AND a.tipo = 'producto_terminado' "
                               "AND m.fecha >= %s AND m.fecha <= %s", (desde, hasta))
    existencia = db.consultar_uno("SELECT COALESCE(SUM(l.cantidad), 0) AS total FROM lotes l JOIN articulos a ON a.id_articulo = l.id_articulo "
                                  "WHERE a.tipo = 'producto_terminado' AND l.estado_calidad = 'Liberado'")
    rotacion = round(float(salidas['total']) / float(existencia['total']), 2) if float(existencia['total']) > 0 else 0

    inspecciones = db.consultar('SELECT resultado FROM inspecciones_calidad WHERE fecha >= %s AND fecha <= %s', (desde, hasta))
    rechazados = len([i for i in inspecciones if i['resultado'] == 'Rechazado'])
    porcentaje_rechazo = round(rechazados * 100.0 / len(inspecciones), 1) if len(inspecciones) > 0 else 0

    por_caducar = logica.lotes_por_caducar()

    indicadores = [
        {'nombre': 'Días promedio del pedido a la entrega', 'valor': logica.formato_numero(promedio) + (' día' if promedio == 1 else ' días'),
         'detalle': str(len(entregados)) + (' entrega' if len(entregados) == 1 else ' entregas') + ' en el periodo',
         'barra': min(promedio * 10, 100), 'nivel': nivel(promedio, 3, 5, False)},
        {'nombre': 'Rotación de inventario (producto terminado)', 'valor': logica.formato_numero(rotacion) + ' veces',
         'detalle': logica.formato_numero(salidas['total']) + ' cajas surtidas / ' + logica.formato_numero(existencia['total']) + ' en existencia',
         'barra': min(rotacion * 100, 100), 'nivel': nivel(rotacion, 1, 0.5)},
        {'nombre': 'Lotes rechazados por calidad', 'valor': logica.formato_numero(porcentaje_rechazo) + ' %',
         'detalle': str(rechazados) + ' de ' + str(len(inspecciones)) + ' inspecciones', 'barra': porcentaje_rechazo,
         'nivel': nivel(porcentaje_rechazo, 10, 20, False)},
        {'nombre': 'Lotes por caducar', 'valor': str(len(por_caducar)) + (' lote' if len(por_caducar) == 1 else ' lotes'),
         'detalle': 'Perecederos: 5 días · resto: 30 días', 'barra': min(len(por_caducar) * 20, 100),
         'nivel': nivel(len(por_caducar), 0, 2, False)},
    ]

    por_ruta = {}
    for e in entregados:
        por_ruta.setdefault(e['ruta'], []).append(db.dias_entre(e['fecha_salida'], e['fecha_entrega']))
    tiempos = []
    mayor = 1
    for ruta in por_ruta:
        dias = round(sum(por_ruta[ruta]) / float(len(por_ruta[ruta])), 1)
        mayor = max(mayor, dias)
        tiempos.append({'ruta': ruta, 'dias': dias, 'entregas': len(por_ruta[ruta])})
    for t in tiempos:
        t['ancho'] = round(t['dias'] * 100 / mayor)
    tiempos.sort(key=lambda t: t['dias'], reverse=True)

    pedidos = db.consultar("SELECT p.id_pedido, p.fecha, c.razon_social AS cliente, e.estado AS estado_envio, e.fecha_entrega, "
                           "(SELECT MIN(m.fecha) FROM movimientos_almacen m WHERE m.id_pedido = p.id_pedido AND m.tipo = 'Salida') AS fecha_salida_almacen "
                           "FROM pedidos p JOIN clientes c ON c.id_cliente = p.id_cliente LEFT JOIN envios e ON e.id_pedido = p.id_pedido "
                           "WHERE DATE(p.fecha) >= %s AND DATE(p.fecha) <= %s ORDER BY p.id_pedido", (desde, hasta))
    for p in pedidos:
        p['estado_scm'] = estado_scm(p)
    return indicadores, tiempos, pedidos, por_caducar


def leer_periodo():
    hasta = request.args.get('hasta', '') or db.hoy()
    desde = request.args.get('desde', '') or db.sumar_dias(hasta, -45)
    if desde > hasta:
        desde, hasta = hasta, desde
    return desde, hasta


@bp.route('/')
@seguridad.requiere_modulo('reportes')
def inicio():
    desde, hasta = leer_periodo()
    indicadores, tiempos, pedidos, por_caducar = calcular(desde, hasta)
    return render_template('reportes/inicio.html', desde=desde, hasta=hasta, indicadores=indicadores, tiempos=tiempos,
                           pedidos=pedidos, por_caducar=por_caducar, imprimir=request.args.get('imprimir') == '1')


@bp.route('/excel')
@seguridad.requiere_modulo('reportes')
def excel():
    desde, hasta = leer_periodo()
    indicadores, tiempos, pedidos, por_caducar = calcular(desde, hasta)
    salida = io.StringIO()
    escritor = csv.writer(salida)
    escritor.writerow(['Reporte de la cadena de suministro - Herdez SCM'])
    escritor.writerow(['Periodo', logica.formato_fecha(desde), logica.formato_fecha(hasta)])
    escritor.writerow([])
    escritor.writerow(['Indicador', 'Valor', 'Detalle', 'Nivel'])
    for i in indicadores:
        escritor.writerow([i['nombre'], i['valor'], i['detalle'], i['nivel']])
    escritor.writerow([])
    escritor.writerow(['Ruta', 'Días promedio en camino', 'Entregas'])
    for t in tiempos:
        escritor.writerow([t['ruta'], t['dias'], t['entregas']])
    escritor.writerow([])
    escritor.writerow(['Pedido', 'Cliente', 'Fecha del pedido', 'Salida de almacén', 'Entrega', 'Estado'])
    for p in pedidos:
        escritor.writerow([seguridad.folio('PED', p['id_pedido']), p['cliente'], logica.formato_fecha(p['fecha']),
                           logica.formato_fecha(p['fecha_salida_almacen']), logica.formato_fecha(p['fecha_entrega']), p['estado_scm']])
    contenido = '﻿' + salida.getvalue()
    nombre = 'reporte_scm_' + desde + '_a_' + hasta + '.csv'
    return Response(contenido, mimetype='text/csv; charset=utf-8', headers={'Content-Disposition': 'attachment; filename=' + nombre})
