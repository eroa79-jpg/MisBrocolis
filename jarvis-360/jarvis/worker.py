"""Worker independiente: `python -m jarvis.worker` (no depende de la API ni de Claude Code)."""
import time

from . import db as dbm
from .automation import run_due

if __name__ == "__main__":
    dbm.configure()
    print("JARVIS worker iniciado")
    while True:
        s = dbm.session()
        try:
            n = run_due(s)
            if n:
                print(f"{n} automatizaciones ejecutadas", flush=True)
        finally:
            s.close()
        time.sleep(60)
