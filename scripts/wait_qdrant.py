"""Espera HTTP acotada de infraestructura antes de ejecutar el importador."""
import os
import sys
import time

import httpx


def wait_ready(url, timeout=30, interval=0.25, *, client=None, clock=time.monotonic, sleep=time.sleep):
    if not 0 < timeout <= 120 or interval <= 0:
        raise ValueError('Plazo de Qdrant fuera de rango')
    own_client = client is None
    client = client or httpx.Client(trust_env=False, follow_redirects=False)
    deadline = clock() + timeout
    try:
        while True:
            remaining = deadline - clock()
            if remaining <= 0:
                break
            try:
                response = client.get(url.rstrip('/') + '/readyz', timeout=min(2, remaining))
                if response.status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            remaining = deadline - clock()
            if remaining > 0:
                sleep(min(interval, remaining))
        raise TimeoutError('Qdrant no alcanzó HTTP /readyz dentro del plazo')
    finally:
        if own_client:
            client.close()


def main():
    if len(sys.argv) < 2:
        raise SystemExit('Se requiere el comando de importación')
    try:
        wait_ready(os.environ.get('QDRANT_URL', 'http://qdrant:6333'), timeout=float(os.environ.get('QDRANT_READY_TIMEOUT', '30')))
    except (TimeoutError, ValueError) as error:
        raise SystemExit(str(error)) from None
    os.execvp(sys.argv[1], sys.argv[1:])


if __name__ == '__main__':
    main()
