"""Criar um ZIP independente de Python instalado, com uma lista explícita de arquivos."""

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import tempfile
from urllib.request import urlopen
from zipfile import ZipFile, ZIP_DEFLATED


BASE = Path(__file__).resolve().parents[1]
VERSAO = "3.13.16"
URL = "https://www.python.org/ftp/python/3.13.16/python-3.13.16-embeddable-win32.zip"
SHA256 = "9d6e5a436f8d417f70387b22e49b56f46dd6328423f8e759cee74c427aa1b6fc"
ARQUIVOS = (
    "app.py", "bling.py", "roteiro.py", "pdf_roteiro.py", "portatil.py", "modelo_roteiro.xlsx",
)


def criar_atualizacao_completa(raiz: Path, destino: Path) -> Path:
    """Atualizar a instalação inteira sem distribuir ou sobrescrever autorizações."""
    programa = raiz / "programa"
    arquivos = [raiz / nome for nome in ("1_CONFIGURAR.cmd", "2_GERAR_ROTEIRO.cmd", "LEIA-ME.txt")]
    arquivos.extend(programa / nome for nome in (*ARQUIVOS, "COMPONENTES.txt"))
    com_lojas = (programa / "lojas.json").is_file()
    if com_lojas:
        arquivos.append(programa / "lojas.json")
    for nome in ("_runtime", "_vendor"):
        arquivos.extend(sorted(arquivo for arquivo in (programa / nome).rglob("*")
                               if arquivo.is_file() and "__pycache__" not in arquivo.parts))
    instrucoes = (
        "ATUALIZAÇÃO COMPLETA DO ROTEIRO DIÁRIO\n\n"
        "1. Feche o programa de roteiro antes de atualizar.\n"
        "2. Extraia TODO o conteúdo deste ZIP dentro da pasta RomaneioDiario já utilizada,\n"
        "   onde ficam 1_CONFIGURAR.cmd, 2_GERAR_ROTEIRO.cmd e a pasta programa.\n"
        "3. Aceite substituir os arquivos existentes. Não apague a pasta antiga.\n"
        "4. Abra 2_GERAR_ROTEIRO.cmd normalmente.\n\n"
        "Não é necessário abrir 1_CONFIGURAR.cmd nem autorizar novamente no navegador.\n"
        "Este ZIP inclui o programa, Python, bibliotecas de PDF, modelo e atalhos.\n"
        "Não inclui tokens.json nem acesso.dat. As credenciais existentes são preservadas.\n"
        "A autorização fica em %LOCALAPPDATA%\\RomaneioDiario\\acesso.dat, no mesmo usuário Windows.\n"
        "Os roteiros e logs existentes também são preservados.\n"
    )
    instrucoes += ("Inclui lojas.json atualizado com os nomes e exclusões da empresa; substitui o anterior.\n"
                   if com_lojas else "A configuração de lojas existente é preservada.\n")
    with ZipFile(destino, "w", ZIP_DEFLATED, compresslevel=9) as pacote:
        for arquivo in arquivos:
            if arquivo.name.casefold() in {"tokens.json", "acesso.dat"}:
                continue
            pacote.write(arquivo, arquivo.relative_to(raiz).as_posix())
        pacote.writestr("COMO_ATUALIZAR.txt", instrucoes.replace("\n", "\r\n").encode("utf-8-sig"))
    return destino


def verificar_zip_seguro(arquivo: ZipFile) -> None:
    for item in arquivo.infolist():
        caminho = PurePosixPath(item.filename.replace("\\", "/"))
        if caminho.is_absolute() or ".." in caminho.parts or ":" in str(caminho):
            raise RuntimeError("O runtime contém um caminho inválido.")


def incluir_bibliotecas_pdf(programa: Path, downloads: Path) -> list[dict]:
    manifesto = json.loads((BASE / "tools/dependencias_pdf.json").read_text(encoding="utf-8"))
    vendor = programa / "_vendor"
    vendor.mkdir()
    for item in manifesto:
        arquivo = downloads / item["arquivo"]
        if not arquivo.exists():
            temporario = arquivo.with_suffix(".download")
            with urlopen(item["url"], timeout=60) as entrada, temporario.open("wb") as saida:
                shutil.copyfileobj(entrada, saida)
            temporario.replace(arquivo)
        if hashlib.sha256(arquivo.read_bytes()).hexdigest() != item["sha256"]:
            raise RuntimeError("SHA256 inválido na biblioteca de PDF: " + item["arquivo"])
        with ZipFile(arquivo) as pacote:
            verificar_zip_seguro(pacote)
            pacote.extractall(vendor)
    return manifesto


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--com-credenciais", action="store_true",
                        help="Incluir Client ID e Secret de tokens.json; nunca incluir tokens de acesso.")
    parser.add_argument("--com-lojas", action="store_true",
                        help="Incluir lojas.json local nos pacotes, sem exigir credenciais do aplicativo.")
    args = parser.parse_args()
    credenciais = None
    lojas = None
    if args.com_credenciais:
        sys.path.insert(0, str(BASE))
        import bling
        credenciais = bling.carregar_aplicacao(BASE / "tokens.json")
        if not credenciais:
            raise RuntimeError("Crie tokens.json com as credenciais do aplicativo antes de empacotar.")
    if args.com_lojas or args.com_credenciais:
        # Pacote interno da empresa: preservar nomes de lojas e exclusões já conferidos.
        if (BASE / "lojas.json").is_file():
            sys.path.insert(0, str(BASE))
            import roteiro
            lojas = roteiro.carregar_lojas(BASE / "lojas.json")
        elif args.com_lojas:
            raise RuntimeError("Crie lojas.json com os nomes e exclusões da empresa antes de empacotar.")
    build = BASE / ".build"
    downloads = build / "downloads"
    downloads.mkdir(parents=True, exist_ok=True)
    download = downloads / f"python-{VERSAO}-win32.zip"
    if not download.exists():
        temporario = download.with_suffix(".download")
        with urlopen(URL, timeout=60) as entrada, temporario.open("wb") as saida:
            shutil.copyfileobj(entrada, saida)
        temporario.replace(download)
    digest = hashlib.sha256(download.read_bytes()).hexdigest()
    if digest != SHA256:
        raise RuntimeError("O SHA256 do Python não corresponde ao manifesto oficial. Pacote não criado.")

    # Pasta nova a cada build: não apaga nem incorpora arquivos de uma execução anterior.
    trabalho = Path(tempfile.mkdtemp(prefix="portatil_", dir=build)).resolve()
    if not trabalho.is_relative_to(build.resolve()):
        raise RuntimeError("Pasta de preparação fora do projeto.")
    raiz = trabalho / "RomaneioDiario"
    programa = raiz / "programa"
    runtime = programa / "_runtime"
    runtime.mkdir(parents=True)
    with ZipFile(download) as oficial:
        verificar_zip_seguro(oficial)
        oficial.extractall(runtime)
    # O programa e suas dependências pertencem somente ao pacote, sem site-packages
    # globais, variáveis PYTHONPATH, instalações do Windows ou caminhos do autor.
    arquivos_pth = list(runtime.glob("python*._pth"))
    if len(arquivos_pth) != 1:
        raise RuntimeError("Configuração inesperada no Python embutível.")
    arquivos_pth[0].write_text("python313.zip\n.\n..\n", encoding="ascii")
    for nome in ARQUIVOS:
        shutil.copy2(BASE / nome, programa / nome)
    bibliotecas = incluir_bibliotecas_pdf(programa, downloads)
    (raiz / "LEIA-ME.txt").write_bytes((BASE / "LEIA-ME.txt").read_text(encoding="utf-8").replace("\n", "\r\n").encode("utf-8-sig"))
    for nome, acao in (("1_CONFIGURAR.cmd", "configurar"), ("2_GERAR_ROTEIRO.cmd", "gerar")):
        atalho = f'''@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
if not exist "%~dp0programa\\_runtime\\python.exe" (
    echo Extraia a pasta inteira do ZIP antes de abrir este atalho.
    pause
    exit /b 1
)
"%~dp0programa\\_runtime\\python.exe" -X utf8 "%~dp0programa\\portatil.py" {acao} %*
set "resultado=%errorlevel%"
echo.
pause
exit /b %resultado%
'''
        (raiz / nome).write_bytes(atalho.replace("\n", "\r\n").encode("utf-8"))
    for nome in ("roteiros", "logs"):
        (raiz / nome).mkdir()
    componentes = f"Python {VERSAO}, Windows x86, distribuicao embutivel oficial.\nOrigem: {URL}\nSHA256: {SHA256}\nLicenca: _runtime/LICENSE.txt\n\nDocumentacao: https://docs.python.org/3/using/windows.html#the-embeddable-package\n"
    componentes += "\nBibliotecas de PDF (licencas em _vendor/*dist-info/):\n"
    for item in bibliotecas:
        componentes += f"{item['arquivo']}\nOrigem: {item['url']}\nSHA256: {item['sha256']}\n"
    (programa / "COMPONENTES.txt").write_text(componentes, encoding="utf-8")
    if credenciais:
        # Só estes três campos saem do ambiente de desenvolvimento. Nunca distribuir
        # access_token, refresh_token, acesso.dat ou autorizações de outra máquina.
        (programa / "tokens.json").write_text(json.dumps(credenciais, indent=2) + "\n", encoding="utf-8")
    if lojas is not None:
        (programa / "lojas.json").write_text(json.dumps(lojas, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Testar o Python fornecido com o ZIP. Não consulta a conta real nem agenda tarefas.
    resultado = subprocess.run([str(runtime / "python.exe"), "-X", "utf8", str(programa / "portatil.py"), "--diagnostico"],
                               cwd=trabalho, capture_output=True, text=True, encoding="utf-8", timeout=30)
    if resultado.returncode:
        raise RuntimeError("O ambiente portátil não passou na verificação: " + resultado.stderr[:1000])

    # Provar que o Python x86 realmente gera um PDF, sem bibliotecas do autor.
    teste_pdf = subprocess.run(
        [str(runtime / "python.exe"), "-X", "utf8", "-c",
         "from pathlib import Path; from datetime import date, datetime; "
         "from pdf_roteiro import salvar_pdf; "
         "salvar_pdf([], date(2026, 10, 19), datetime(2026, 10, 19, 13), Path('teste.pdf'))"],
        cwd=trabalho, capture_output=True, text=True, encoding="utf-8", timeout=30)
    if teste_pdf.returncode or not (trabalho / "teste.pdf").is_file():
        raise RuntimeError("O PDF portátil não passou na verificação: " + teste_pdf.stderr[:1000])

    saidas = BASE / "outputs" / "distribuicao"
    saidas.mkdir(parents=True, exist_ok=True)
    nome = "RomaneioDiario_Portatil_Windows"
    if credenciais:
        nome += "_Configurado"
    elif lojas is not None:
        nome += "_Com_Lojas"
    destino_zip = saidas / (nome + ".zip")
    with ZipFile(destino_zip, "w", ZIP_DEFLATED, compresslevel=9) as pacote:
        for arquivo in sorted(raiz.rglob("*")):
            if arquivo.is_file() and "__pycache__" not in arquivo.parts:
                pacote.write(arquivo, arquivo.relative_to(trabalho).as_posix())
        for nome in ("roteiros", "logs"):
            pacote.writestr(f"RomaneioDiario/{nome}/", "")
    atualizacao = saidas / "Atualizacao_Excel_e_PDF.zip"
    with ZipFile(atualizacao, "w", ZIP_DEFLATED, compresslevel=9) as pacote:
        for nome in ("app.py", "bling.py", "roteiro.py", "pdf_roteiro.py", "portatil.py", "COMPONENTES.txt"):
            pacote.write(programa / nome, "programa/" + nome)
        for arquivo in sorted((programa / "_vendor").rglob("*")):
            if arquivo.is_file() and "__pycache__" not in arquivo.parts:
                pacote.write(arquivo, "programa/" + arquivo.relative_to(programa).as_posix())
    nome_completo = "Atualizacao_Completa_Com_Lojas.zip" if lojas is not None else "Atualizacao_Completa.zip"
    atualizacao_completa = criar_atualizacao_completa(raiz, saidas / nome_completo)
    relatorio = {"zip": str(destino_zip), "bytes": destino_zip.stat().st_size,
                 "runtime_sha256": digest, "pasta_teste": str(raiz), "diagnostico": resultado.stdout.strip(),
                 "zip_sha256": hashlib.sha256(destino_zip.read_bytes()).hexdigest()}
    relatorio.update({"atualizacao": str(atualizacao), "pdf_portatil": "verificado",
                      "atualizacao_completa": str(atualizacao_completa), "com_lojas": lojas is not None})
    nome_relatorio = "verificacao_configurado.json" if credenciais else (
        "verificacao_com_lojas.json" if lojas is not None else "verificacao.json")
    (saidas / nome_relatorio).write_text(
        json.dumps(relatorio, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(relatorio, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
