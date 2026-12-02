import os
from urllib.parse import urlparse, unquote

MYSQL_HOST = 'localhost'
MYSQL_PUERTO = 3306
MYSQL_USUARIO = 'root'
MYSQL_CONTRASENA = ''
MYSQL_BASE = 'erp_herdez'

CLAVE_SECRETA = os.environ.get('CLAVE_SECRETA', 'herdez-scm-erp-2026')

DIAS_POR_CADUCAR = 30
DIAS_POR_CADUCAR_PERECEDERO = 5
VIDA_UTIL_PERECEDERO = 30

if os.environ.get('MYSQL_URL'):
    url = urlparse(os.environ['MYSQL_URL'])
    MYSQL_HOST = url.hostname
    MYSQL_PUERTO = url.port or 3306
    MYSQL_USUARIO = unquote(url.username or '')
    MYSQL_CONTRASENA = unquote(url.password or '')
    MYSQL_BASE = url.path.lstrip('/')
