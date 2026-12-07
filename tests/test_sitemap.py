"""El lastmod de las páginas a mano (la home, las legales) sale de git."""

import subprocess

import pytest

import generar_productos as gp


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """Un repositorio de juguete con una página ya commiteada."""
    # El commit lleva una fecha fija, para poder comprobarla
    monkeypatch.setenv("GIT_COMMITTER_DATE", "2026-03-01T12:00:00")
    monkeypatch.setenv("GIT_AUTHOR_DATE", "2026-03-01T12:00:00")

    def git(*a):
        subprocess.run(["git", *a], cwd=tmp_path, check=True, capture_output=True)

    git("init", "-q")
    pagina = tmp_path / "pagina.html"
    pagina.write_text("hola", encoding="utf-8")
    git("add", "-A")
    git("-c", "user.name=x", "-c", "user.email=x@x", "commit", "-qm", "uno")
    monkeypatch.setattr(gp, "RAIZ", tmp_path)
    return pagina


def test_sin_cambios_conserva_la_fecha_del_sitemap(repo):
    previas = {"https://x/": "2026-01-15"}
    assert gp.fecha_pagina_a_mano(repo, "https://x/", previas, "2026-12-07") == "2026-01-15"


def test_cambiada_desde_el_ultimo_commit_es_de_hoy(repo):
    repo.write_text("adiós", encoding="utf-8")
    previas = {"https://x/": "2026-01-15"}
    assert gp.fecha_pagina_a_mano(repo, "https://x/", previas, "2026-12-07") == "2026-12-07"


def test_nueva_en_el_sitemap_toma_la_fecha_de_su_commit(repo):
    assert gp.fecha_pagina_a_mano(repo, "https://x/", {}, "2026-12-07") == "2026-03-01"
