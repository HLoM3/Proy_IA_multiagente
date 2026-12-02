"""Servidor MCP del sistema de almacén (inventario de lotes donados).

El almacén es un sistema aparte del resto: sólo el agente de Inventario se conecta a él
(vía MCP por stdio), así que ningún otro agente puede leer ni escribir el inventario
directamente. ADK lo arranca solo; también se puede probar a mano con:

    python servidor_mcp_almacen.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from mcp.server.mcpserver import MCPServer  # noqa: E402

from sistema_banco.herramientas import inventario as inv  # noqa: E402

servidor = MCPServer(
    name="almacen_banco_alimentos",
    instructions="Inventario de lotes donados del banco de alimentos: consulta urgencias y registra cambios.",
)

for funcion in inv.HERRAMIENTAS:
    servidor.tool()(funcion)

if __name__ == "__main__":
    servidor.run("stdio")
