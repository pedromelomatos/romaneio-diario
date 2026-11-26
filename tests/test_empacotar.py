from pathlib import Path
import json
import tempfile
import unittest
from zipfile import ZipFile

from tools import empacotar_portatil as empacotar


class AtualizacaoCompletaTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.pasta = Path(self.tmp.name)
        self.origem = self.pasta / "nova" / "RomaneioDiario"
        self.instalacao = self.pasta / "antiga" / "RomaneioDiario"
        self.origem.mkdir(parents=True)
        self.instalacao.mkdir(parents=True)
        for nome in ("1_CONFIGURAR.cmd", "2_GERAR_ROTEIRO.cmd", "LEIA-ME.txt",
                     *("programa/" + nome for nome in empacotar.ARQUIVOS),
                     "programa/COMPONENTES.txt", "programa/_runtime/python.exe",
                     "programa/_runtime/python313.zip", "programa/_vendor/reportlab/__init__.py"):
            self.gravar(self.origem, nome, "atualizado")
            self.gravar(self.instalacao, nome, "antigo")
        # Mesmo em uma origem com dados locais, só os componentes do programa saem no ZIP.
        for nome in ("programa/tokens.json", "programa/acesso.dat", "programa/_runtime/acesso.dat",
                     "programa/_vendor/tokens.json", "programa/__pycache__/app.pyc",
                     "programa/_vendor/__pycache__/app.pyc", "roteiros/antigo.xlsx", "logs/execucao.log"):
            self.gravar(self.origem, nome, "não distribuir")
        self.preservados = ("programa/tokens.json", "programa/acesso.dat",
                            "roteiros/antigo.xlsx", "logs/execucao.log")
        for nome in self.preservados:
            self.gravar(self.instalacao, nome, "dados desta máquina")
        self.cofre = self.pasta / "LocalAppData" / "RomaneioDiario" / "acesso.dat"
        self.cofre.parent.mkdir(parents=True)
        self.cofre.write_bytes(b"autorizacao protegida desta maquina")

    @staticmethod
    def gravar(raiz, nome, texto):
        arquivo = raiz / nome
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        arquivo.write_text(texto, encoding="utf-8")

    def atualizar(self):
        destino = self.pasta / "atualizacao.zip"
        empacotar.criar_atualizacao_completa(self.origem, destino)
        with ZipFile(destino) as pacote:
            empacotar.verificar_zip_seguro(pacote)
            nomes = pacote.namelist()
            self.assertIn("programa/modelo_roteiro.xlsx", nomes)
            self.assertIn("programa/_runtime/python.exe", nomes)
            self.assertIn("programa/_runtime/python313.zip", nomes)
            self.assertIn("programa/_vendor/reportlab/__init__.py", nomes)
            self.assertIn("2_GERAR_ROTEIRO.cmd", nomes)
            self.assertIn("COMO_ATUALIZAR.txt", nomes)
            self.assertFalse(any(Path(n).name in {"tokens.json", "acesso.dat"}
                                 or "__pycache__" in n or n.startswith(("logs/", "roteiros/"))
                                 for n in nomes))
            pacote.extractall(self.instalacao)
        for nome in self.preservados:
            self.assertEqual((self.instalacao / nome).read_text(encoding="utf-8"), "dados desta máquina")
        self.assertEqual(self.cofre.read_bytes(), b"autorizacao protegida desta maquina")
        self.assertEqual((self.instalacao / "programa/roteiro.py").read_text(encoding="utf-8"), "atualizado")
        return nomes

    def test_extracao_atualiza_programa_e_lojas_preservando_credenciais_e_dados(self):
        lojas = {"111": "Mercado Livre", "222": "Mercado Livre", "333": None}
        self.gravar(self.origem, "programa/lojas.json", json.dumps(lojas))
        self.gravar(self.instalacao, "programa/lojas.json", '{"111":"Mercado Livre"}')
        self.assertIn("programa/lojas.json", self.atualizar())
        self.assertEqual(json.loads((self.instalacao / "programa/lojas.json").read_text()), lojas)

    def test_pacote_comum_preserva_tambem_as_lojas_existentes(self):
        self.gravar(self.instalacao, "programa/lojas.json", '{"111":null}')
        self.assertNotIn("programa/lojas.json", self.atualizar())
        self.assertEqual(json.loads((self.instalacao / "programa/lojas.json").read_text()), {"111": None})


if __name__ == "__main__":
    unittest.main()
