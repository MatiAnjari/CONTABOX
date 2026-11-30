"""Configuración común de las pruebas.

Las pruebas usan una base SEPARADA (contabox_pruebas) que se crea vacía al comenzar,
así nunca tocan los datos reales de la base 'contabox'.
"""
import os
import subprocess
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ["MYSQL_DATABASE"] = os.environ.get("CONTABOX_BASE_PRUEBAS", "contabox_pruebas")
sys.path.insert(0, RAIZ)

# Base de pruebas limpia (schema.sql + triggers.sql) antes de importar la aplicación.
subprocess.run([sys.executable, os.path.join(RAIZ, "init_db.py"), "--reset"], check=True, cwd=RAIZ,
               stdout=subprocess.DEVNULL)
