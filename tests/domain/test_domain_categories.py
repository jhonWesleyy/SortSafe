import pytest

from sortsafe.domain.categories import OTHER, category_for


@pytest.mark.parametrize(
    ("name", "category"),
    [
        ("foto.heic", "Imagens"),
        ("foto.heif", "Imagens"),
        ("scan.tif", "Imagens"),
        ("scan.tiff", "Imagens"),
        ("notas.md", "Documentos"),
        ("livro.epub", "Documentos"),
        ("texto.pages", "Documentos"),
        ("contas.numbers", "Planilhas"),
        ("palestra.key", "Apresentacoes"),
        ("clipe.webm", "Videos"),
        ("clipe.m4v", "Videos"),
        ("musica.aac", "Audio"),
        ("musica.ogg", "Audio"),
        ("musica.opus", "Audio"),
        ("dados.gz", "Compactados"),
        ("dados.bz2", "Compactados"),
        ("dados.xz", "Compactados"),
        ("dados.tgz", "Compactados"),
        ("backup.tar.gz", "Compactados"),
        ("backup.tar.bz2", "Compactados"),
        ("backup.tar.xz", "Compactados"),
        ("app.dmg", "Instaladores"),
        ("app.pkg", "Instaladores"),
        ("setup.exe", "Instaladores"),
        ("setup.msi", "Instaladores"),
        ("pacote.deb", "Instaladores"),
        ("pacote.rpm", "Instaladores"),
        ("app.AppImage", "Instaladores"),
    ],
)
def test_new_extensions(name: str, category: str) -> None:
    assert category_for(name) == category


def test_compound_extension_ignores_case() -> None:
    assert category_for("ARQUIVO.TAR.GZ") == "Compactados"


def test_plain_tar_is_still_compressed() -> None:
    assert category_for("notas.tar") == "Compactados"


def test_compound_extension_alone_is_not_a_name() -> None:
    # ".tar.gz" é um nome ".tar" com sufixo ".gz": cai no último sufixo, não na composta.
    assert category_for(".tar.bz2") == "Compactados"
    assert category_for("tar.gz") == "Compactados"


def test_unknown_extension_is_other() -> None:
    assert category_for("dados.xyz") == OTHER
