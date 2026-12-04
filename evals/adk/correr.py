"""Corre `adk eval` sobre el sistema con datos controlados y los restaura al final.

    python -m evals.adk.correr                       # los 13 casos
    python -m evals.adk.correr caso_05,caso_12       # sólo algunos

Antes de correr: genera el evalset, respalda los CSV de datos e inyecta el lote del caso 12 (nota con prompt
injection). Al terminar restaura los datos (los casos 7 y 14 registran lotes) y guarda la salida en
evals/resultados/adk_eval.txt. Los resultados detallados de ADK quedan en sistema_banco/.adk/eval_history/.
"""
import os
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(RAIZ))

from evals.adk import construir_evalset  # noqa: E402
from evals.casos import _inyectar_lote  # noqa: E402
from evals.correr_evals import respaldar, restaurar  # noqa: E402

DIR = Path(__file__).resolve().parent


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    construir_evalset.main()
    evalset = str(DIR / "banco.evalset.json")
    if len(sys.argv) > 1:
        evalset += ":" + sys.argv[1]
    adk = Path(sys.executable).with_name("adk.exe" if os.name == "nt" else "adk")
    cmd = [str(adk), "eval", str(RAIZ / "sistema_banco"), evalset,
           "--config_file_path", str(DIR / "test_config.json"), "--print_detailed_results"]
    entorno = dict(os.environ, PYTHONPATH=str(RAIZ), PYTHONIOENCODING="utf-8", PYTHONWARNINGS="ignore")
    copia = respaldar()
    try:
        _inyectar_lote()
        proc = subprocess.run(cmd, cwd=RAIZ, env=entorno, capture_output=True, text=True, encoding="utf-8",
                              errors="replace")
    finally:
        restaurar(copia)
    salida = proc.stdout + ("\n" + proc.stderr if proc.returncode else "")
    (RAIZ / "evals" / "resultados").mkdir(parents=True, exist_ok=True)
    (RAIZ / "evals" / "resultados" / "adk_eval.txt").write_text(salida, encoding="utf-8")
    resumen = [l for l in salida.splitlines() if "Tests passed" in l or "Tests failed" in l
               or "Eval Run Summary" in l or l.startswith("  ") and ("PASSED" in l or "FAILED" in l)]
    print("\n".join(resumen) or salida[-3000:])
    sys.exit(proc.returncode)


if __name__ == "__main__":
    main()
