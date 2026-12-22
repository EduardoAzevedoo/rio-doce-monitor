"""Cliente da API HidroWebService da ANA (REST, com credencial).

Substituto do serviço legado telemetriaws1. Credencial pedida em hidro@ana.gov.br; fica nos
secrets do GitHub ANA_HIDRO_USUARIO e ANA_HIDRO_SENHA (nunca no código nem no repositório).

Referência: https://www.ana.gov.br/hidrowebservice/api-docs e o manual público
(manual-hidrowebservice_publica.pdf). Token de autenticação válido por 60 min.
Só biblioteca padrão.
"""
from __future__ import annotations
import datetime as dt
import json
import os
import urllib.error
import urllib.parse
import urllib.request

BASE = "https://www.ana.gov.br/hidrowebservice/EstacoesTelemetricas"
UA = {"User-Agent": "rio-doce-monitor/1.0 (monitoramento pessoal de cheia)", "Accept": "application/json"}


class ErroHidroWS(RuntimeError):
    pass


def credenciais():
    u, s = os.environ.get("ANA_HIDRO_USUARIO", "").strip(), os.environ.get("ANA_HIDRO_SENHA", "").strip()
    return (u, s) if u and s else None


def _so_ipv4():
    """Força IPv4: nas máquinas do GitHub, www.ana.gov.br resolve também para IPv6 e a rota
    não existe ('Network is unreachable' em 23 rodadas de 16–22/12)."""
    import socket
    orig = socket.getaddrinfo
    if getattr(orig, "_ipv4", False):
        return
    def gai(host, *a, **k):
        res = orig(host, *a, **k)
        v4 = [r for r in res if r[0] == socket.AF_INET]
        return v4 or res
    gai._ipv4 = True
    socket.getaddrinfo = gai


def _get(url, headers, timeout):
    _so_ipv4()
    req = urllib.request.Request(url, headers={**UA, **headers})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        corpo = e.read()[:300].decode("utf-8", "replace")
        raise ErroHidroWS(f"HTTP {e.code}: {corpo}") from None


def autenticar(timeout=40) -> str:
    cred = credenciais()
    if not cred:
        raise ErroHidroWS("credencial ausente (ANA_HIDRO_USUARIO / ANA_HIDRO_SENHA)")
    _, d = _get(f"{BASE}/OAUth/v1", {"Identificador": cred[0], "Senha": cred[1]}, timeout)
    tok = (d.get("items") or {}).get("tokenautenticacao")
    if not tok:
        raise ErroHidroWS(f"login sem token: {d.get('code')} {d.get('message')}")
    return tok


def _f(x):
    try:
        return float(x) if x not in (None, "") else None
    except (TypeError, ValueError):
        return None


# A especificação publica os nomes dos parâmetros com espaços ("Tipo Filtro Data"), e o exemplo
# do manual usa nomes sem espaço (TipoFiltroData). Tenta os dois.
def _urls(codigos, data_busca, intervalo):
    cods = ",".join(codigos)
    d = data_busca.isoformat()
    yield f"{BASE}/HidroinfoanaSerieTelemetricaAdotada/v2?" + urllib.parse.urlencode({
        "Codigos_Estacoes": cods, "Tipo Filtro Data": "DATA_LEITURA",
        "Data de Busca (yyyy-MM-dd)": d, "Range Intervalo de busca": intervalo})
    yield f"{BASE}/HidroinfoanaSerieTelemetricaAdotada/v2?" + urllib.parse.urlencode({
        "Codigos_Estacoes": cods, "TipoFiltroData": "DATA_LEITURA",
        "DataDeBusca": d, "RangeIntervaloDeBusca": intervalo})


def fetch_varias(codigos: list[str], data_busca: dt.date, intervalo="DIAS_7", token=None, timeout=60):
    """Leituras adotadas de até 10 estações numa chamada. Retorna {codigo: [registros]}.

    Registro no mesmo formato do cliente legado: {t, nivel_cm, vazao_m3s, chuva_mm}.
    Dados com status de qualidade 2 ("ruim") são descartados."""
    token = token or autenticar()
    erros = []
    for url in _urls(codigos[:10], data_busca, intervalo):
        try:
            _, d = _get(url, {"Authorization": f"Bearer {token}"}, timeout)
        except ErroHidroWS as e:
            erros.append(str(e))
            continue
        itens = d.get("items")
        if not isinstance(itens, list):
            erros.append(f"resposta sem lista: {d.get('code')} {d.get('message')}")
            continue
        out = {c: [] for c in codigos}
        for it in itens:
            cod = str(it.get("codigoestacao") or it.get("Codigo_Estacao") or "")
            th = (it.get("Data_Hora_Medicao") or "").split(".")[0]
            try:
                t = dt.datetime.strptime(th, "%Y-%m-%d %H:%M:%S")
            except ValueError:
                continue
            ruim = lambda k: str(it.get(k + "_Status", "0")) == "2"
            out.setdefault(cod, []).append({
                "t": t,
                "nivel_cm": None if ruim("Cota_Adotada") else _f(it.get("Cota_Adotada")),
                "vazao_m3s": None if ruim("Vazao_Adotada") else _f(it.get("Vazao_Adotada")),
                "chuva_mm": None if ruim("Chuva_Adotada") else _f(it.get("Chuva_Adotada")),
            })
        for c in out:
            out[c].sort(key=lambda r: r["t"])
        return out
    raise ErroHidroWS(" | ".join(erros)[:500])
