"""Los guiones viven en scripts/ y se importan entre sí por su nombre
(from rutas import ...), así que las pruebas los buscan ahí."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
