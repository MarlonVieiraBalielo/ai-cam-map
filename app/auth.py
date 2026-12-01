"""Acesso por PIN. O cookie HMAC-SHA256 guarda o papel e a validade da sessão."""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

COOKIE = "sessao"
DURACAO_S = 30 * 24 * 3600  # 30 dias
TENTATIVAS_POR_MIN = 5

# Rotas sem login (a tela de entrar e o que ela carrega).
PUBLICAS = re.compile(r"^/(entrar|api/entrar|api/sair|manifest\.webmanifest|static/.*)$")
# O que o garçom pode: tela dele, estado das mesas, "Atendi" e o WebSocket.
DO_GARCOM = re.compile(r"^/(garcom|api/state|api/tables/[^/]+/atendi|ws)$")
PAGINAS = {"/", "/garcom"}


@dataclass
class Auth:
    pin_gerente: str
    pin_garcom: str
    segredo: str
    _tentativas: dict = field(default_factory=dict)

    def papel_do_pin(self, pin: str) -> Optional[str]:
        """Compara em tempo constante; None = PIN errado."""
        pin = (pin or "").strip()
        if hmac.compare_digest(pin, self.pin_gerente):
            return "gerente"
        if hmac.compare_digest(pin, self.pin_garcom):
            return "garcom"
        return None

    def pode_tentar(self, ip: str, agora: Optional[float] = None) -> bool:
        """No máximo TENTATIVAS_POR_MIN tentativas por IP a cada minuto."""
        agora = time.time() if agora is None else agora
        recentes = [t for t in self._tentativas.get(ip, []) if agora - t < 60]
        if len(recentes) >= TENTATIVAS_POR_MIN:
            self._tentativas[ip] = recentes
            return False
        recentes.append(agora)
        self._tentativas[ip] = recentes
        return True

    def _assinar(self, dados: str) -> str:
        return hmac.new(self.segredo.encode(), dados.encode(), hashlib.sha256).hexdigest()

    def criar_sessao(self, papel: str, agora: Optional[float] = None) -> str:
        expira = int((time.time() if agora is None else agora) + DURACAO_S)
        dados = f"{papel}.{expira}"
        return f"{dados}.{self._assinar(dados)}"

    def ler_sessao(self, valor: Optional[str], agora: Optional[float] = None) -> Optional[str]:
        """Papel da sessão válida, ou None (ausente, adulterada ou vencida)."""
        try:
            papel, expira, assinatura = (valor or "").split(".")
        except ValueError:
            return None
        if not hmac.compare_digest(assinatura, self._assinar(f"{papel}.{expira}")):
            return None
        if not expira.isdigit() or int(expira) < (time.time() if agora is None else agora):
            return None
        return papel if papel in ("gerente", "garcom") else None

    @staticmethod
    def exige(caminho: str) -> Optional[str]:
        """None = público; 'garcom' = garçom ou gerente; 'gerente' = só gerente."""
        if PUBLICAS.match(caminho):
            return None
        if DO_GARCOM.match(caminho):
            return "garcom"
        return "gerente"

    @staticmethod
    def permite(papel: Optional[str], exigido: Optional[str]) -> bool:
        if exigido is None:
            return True
        if papel == "gerente":
            return True
        return papel == "garcom" and exigido == "garcom"


def _pin_novo(evitar: str = "") -> str:
    while True:
        pin = f"{secrets.randbelow(10**6):06d}"
        if pin != evitar:
            return pin


def garantir_segredos(caminho_env: Path, ambiente: dict) -> dict:
    """Gera no .env o que faltar (PINs e segredo da sessão). Devolve o que criou."""
    novos: dict = {}
    if not ambiente.get("PIN_GERENTE"):
        novos["PIN_GERENTE"] = _pin_novo()
    if not ambiente.get("PIN_GARCOM"):
        novos["PIN_GARCOM"] = _pin_novo(novos.get("PIN_GERENTE") or ambiente.get("PIN_GERENTE", ""))
    if not ambiente.get("SESSAO_SEGREDO"):
        novos["SESSAO_SEGREDO"] = secrets.token_urlsafe(32)
    if novos:
        texto = caminho_env.read_text(encoding="utf-8") if caminho_env.exists() else ""
        # Remove linhas vazias antigas das mesmas chaves (ex.: copiadas do .env.example).
        linhas = [l for l in texto.splitlines() if l.split("=", 1)[0].strip() not in novos]
        linhas += ["", "# Acesso (gerado na primeira vez; troque se precisar)."]
        linhas += [f"{k}={v}" for k, v in novos.items()]
        caminho_env.write_text("\n".join(linhas).strip() + "\n", encoding="utf-8")
    return novos
