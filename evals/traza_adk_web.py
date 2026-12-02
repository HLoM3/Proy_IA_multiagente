"""Corre una conversación contra un `adk web` local y guarda la sesión (traza) en trazas_adk_web/.

    adk web --port 8765 .        (en otra terminal, desde esta carpeta)
    python -m evals.traza_adk_web nombre "mensaje 1" "mensaje 2" ... [--confirmar si|no]

Si el sistema pide confirmación (adk_request_confirmation), responde según --confirmar.
"""
import argparse
import json
import sys
import urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:8765"
APP, USER = "sistema_banco", "coordinacion"
SALIDA = Path(__file__).resolve().parent.parent / "trazas_adk_web"


def post(ruta, datos):
    req = urllib.request.Request(BASE + ruta, data=json.dumps(datos).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=600) as r:
        return json.loads(r.read().decode("utf-8"))


def get(ruta):
    with urllib.request.urlopen(BASE + ruta, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


def correr(sesion, parte):
    eventos = post("/run", {"appName": APP, "userId": USER, "sessionId": sesion,
                            "newMessage": {"role": "user", "parts": [parte]}})
    pendientes = []
    for e in eventos:
        for p in (e.get("content") or {}).get("parts", []):
            if "functionCall" in p:
                fc = p["functionCall"]
                print(f"  [{e['author']}] -> {fc['name']}")
                if fc["name"] == "adk_request_confirmation":
                    pendientes.append(fc["id"])
            elif p.get("text"):
                print(f"  [{e['author']}] {p['text'][:300]}")
    return pendientes


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("nombre")
    ap.add_argument("mensajes", nargs="+")
    ap.add_argument("--confirmar", choices=["si", "no"], default="no")
    a = ap.parse_args()
    sesion = post(f"/apps/{APP}/users/{USER}/sessions", {})["id"]
    for m in a.mensajes:
        print(f"> {m}")
        pendientes = correr(sesion, {"text": m})
        while pendientes:
            decision = a.confirmar == "si"
            print(f"> (persona) confirmación: {decision}")
            pendientes = correr(sesion, {"functionResponse": {"id": pendientes.pop(0), "name": "adk_request_confirmation",
                                                              "response": {"confirmed": decision}}})
    SALIDA.mkdir(exist_ok=True)
    traza = get(f"/apps/{APP}/users/{USER}/sessions/{sesion}")
    (SALIDA / f"{a.nombre}.json").write_text(json.dumps(traza, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Traza guardada en {SALIDA / (a.nombre + '.json')}")


if __name__ == "__main__":
    main()
