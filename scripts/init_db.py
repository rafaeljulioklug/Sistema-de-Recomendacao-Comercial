"""Inicializa o banco pela mesma cadeia de migrações usada no Render."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from start import executar_migracoes, criar_administrador_inicial

def init_db():
    executar_migracoes()
    criar_administrador_inicial()
    print("Migrações aplicadas.")

if __name__ == "__main__":
    init_db()
