"""Las mismas pruebas de subidas_fotos.py y subidas_fallas.py, con Postgres.

    python pruebas/subidas_postgres.py [palabra]

Usa el Postgres de prueba del taller (base.postgres), uno nuevo para cada archivo porque los dos
siembran los mismos homenajes. Si no está, lo dice y no corre nada.
"""
import json
import os
import subprocess
import sys

import base


def main():
    mal = 0
    for archivo in ("subidas_fotos.py", "subidas_fallas.py"):
        print(archivo, flush=True)
        try:
            with base.postgres() as url:
                entorno = json.dumps({"DATABASE_URL": url, "DB_SSL_REQUIRED": "false"})
                mal += subprocess.run([sys.executable, "-u", os.path.join(base.AQUI, archivo)] + sys.argv[1:],
                                      env=dict(os.environ, PRUEBA_ENTORNO=entorno)).returncode
        except base.Omitida as e:
            print("omitidas:", e)
    return mal


if __name__ == "__main__":
    sys.exit(main())
