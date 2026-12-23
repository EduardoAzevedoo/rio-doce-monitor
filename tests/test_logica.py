import datetime as dt
import unittest

from monitor import run


class TestLogica(unittest.TestCase):
    def test_curva_reproduz_picos(self):
        self.assertAlmostEqual(run.cota_de_vazao(5489.3), 606, delta=5)
        self.assertAlmostEqual(run.cota_de_vazao(4060.8), 513, delta=10)  # curva-chave muda entre anos
        self.assertAlmostEqual(run.cota_de_vazao(973.27), 255, delta=5)

    def test_faixas(self):
        self.assertEqual(run.faixa(200), 0)
        self.assertEqual(run.faixa(255), 1)
        self.assertEqual(run.faixa(320), 2)
        self.assertEqual(run.faixa(339), 2)
        self.assertEqual(run.faixa(345), 4)   # rua calibrada em 341 cm vem antes da inundação oficial

    def test_histerese(self):
        self.assertEqual(run.faixa_com_histerese(315, 2), 2)   # 5 cm abaixo: segura
        self.assertEqual(run.faixa_com_histerese(309, 2), 1)   # 11 cm abaixo: desce
        self.assertEqual(run.faixa_com_histerese(330, 1), 2)   # sobe na hora

    def test_lamina_rua_bate_observacoes(self):
        self.assertLess(run.lamina_rua(367), 15)          # 2026: abaixo do meio-fio
        self.assertGreater(run.lamina_rua(376), 15)       # 2025: acima do meio-fio
        self.assertAlmostEqual(run.lamina_rua(606), 130, delta=10)  # 2022: ~1,3 m

    def test_subida_rapida(self):
        t0 = dt.datetime(2026, 1, 1, 12)
        serie = [{"t": t0 - dt.timedelta(hours=3), "nivel_cm": 300, "vazao_m3s": None, "chuva_mm": None},
                 {"t": t0, "nivel_cm": 318, "vazao_m3s": None, "chuva_mm": None}]
        run.agora = lambda: t0
        a = run.analisar({"gv": serie, "montante": [], "glofas": None, "chuva": None})
        evs = run.eventos(a, {"sgb": None}, {})
        self.assertTrue(any("Subida rápida" in e for e in evs))


class TestEntrega(unittest.TestCase):
    def test_falha_do_telegram_nao_perde_alerta(self):
        import json, os, tempfile
        from monitor import config as C
        tmp = tempfile.mkdtemp()
        C.STATE_PATH, C.LOG_CSV = os.path.join(tmp, "state.json"), os.path.join(tmp, "log.csv")
        json.dump({"faixa": 1, "relatorio_dia": "2026-01-20"}, open(C.STATE_PATH, "w"))
        t0 = dt.datetime(2026, 1, 20, 12)
        run.agora = lambda: t0
        serie = [{"t": t0 - dt.timedelta(hours=h), "nivel_cm": 330.0 - h, "vazao_m3s": 2000.0, "chuva_mm": None}
                 for h in reversed(range(0, 30))]
        run.coletar = lambda leve=False: {"gv": serie, "montante": [], "chuva": None, "glofas": None,
                                          "sgb": None, "previsao": None, "falhas": []}
        enviados = []
        def falha(m, dry):
            raise RuntimeError("Telegram fora do ar")
        run.enviar_telegram = falha
        self.assertEqual(run.main(["--leve"]), 2)
        self.assertEqual(json.loads(open(C.STATE_PATH).read())["faixa"], 1)     # alerta NÃO marcado como enviado
        run.enviar_telegram = lambda m, dry: enviados.append(m)
        self.assertEqual(run.main(["--leve"]), 0)
        self.assertTrue(any("ALERTA" in m for m in enviados))           # reenviado na rodada seguinte
        self.assertEqual(json.loads(open(C.STATE_PATH).read())["faixa"], 2)


class TestDadoVelho(unittest.TestCase):
    def test_falha_isolada_da_ana_nao_vira_dado_velho(self):
        t0 = dt.datetime(2026, 12, 14, 14, 1)
        run.agora = lambda: t0
        a = run.analisar({"gv": [], "montante": [], "glofas": None, "chuva": None})
        st = {"ultimo_log": "2026-12-14T12:15:00"}
        run.eventos(a, {"sgb": None}, st)
        self.assertFalse(st["aviso_dado_velho"])          # 1h46 sem leitura nova: ainda não é "cego"
        st = {"ultimo_log": "2026-12-14T10:00:00"}
        evs = run.eventos(a, {"sgb": None}, st)
        self.assertTrue(st["aviso_dado_velho"])           # 4h: aí sim
        self.assertTrue(any("ANA" in e for e in evs))


class TestOnda(unittest.TestCase):
    def _a(self, gv, var6):
        from monitor import config as C
        t0 = dt.datetime(2026, 1, 20, 12)
        run.agora = lambda: t0
        p = C.MONTANTE[3]  # Naque Velho
        return {"t": t0, "gv": {"t": t0, "nivel_cm": gv}, "faixa": 1, "idade_h": 0.5, "previsao": None,
                "montante": [{"p": p, "r": {"t": t0, "nivel_cm": 400}, "var6": var6, "idade_h": 0.5, "status": "ok"}]}

    def test_onda_com_rio_alto_avisa_uma_vez(self):
        st = {"faixa": 2}
        e1 = run.eventos(self._a(300, 45), {"sgb": None}, st)
        e2 = run.eventos(self._a(300, 50), {"sgb": None}, st)
        self.assertTrue(any("Onda rio acima" in e for e in e1))
        self.assertFalse(any("Onda rio acima" in e for e in e2))   # pausa de 12h

    def test_onda_com_rio_baixo_nao_avisa(self):
        st = {"faixa": 0}
        e = run.eventos(self._a(215, 75), {"sgb": None}, st)       # caso de 21–22/12/2026
        self.assertFalse(any("Onda rio acima" in x for x in e))


class TestPrevisao(unittest.TestCase):
    def test_modelo_carrega_e_preve(self):
        import pandas as pd
        from monitor import previsao
        t0 = dt.datetime(2026, 1, 20, 12)
        gv = [{"t": t0 - dt.timedelta(minutes=15 * i), "nivel_cm": 250.0, "vazao_m3s": 1000.0, "chuva_mm": None}
              for i in range(0, 4 * 72)]
        idx = pd.date_range(t0 - dt.timedelta(hours=72), t0 + dt.timedelta(hours=144), freq="1h")
        chuva = pd.DataFrame({f"r_{k}": 0.0 for k in ["piranga", "piracicaba", "santoantonio", "docemedio", "gv"]},
                             index=idx)
        r = previsao.prever(gv, [], chuva=chuva)
        self.assertEqual(len(r["prev"]), 8)
        for p in r["prev"]:
            self.assertLessEqual(p["baixo"], p["p50"])
            self.assertLessEqual(p["p50"], p["alto"])
            self.assertLess(abs(p["p50"] - 250), 60)   # sem chuva e rio estável: não inventa cheia


class TestColetaReserva(unittest.TestCase):
    """Teste de 23/12: legada com 3 conexões; API nova só cobre o que faltou."""
    T = dt.datetime(2026, 12, 23, 10, 0)
    INI, FIM = dt.date(2026, 12, 20), dt.date(2026, 12, 23)

    def serie(self, v=200):
        return [{"t": self.T - dt.timedelta(hours=h), "nivel_cm": v, "vazao_m3s": None, "chuva_mm": None}
                for h in range(12, -1, -1)]

    def test_paralelo_limitado(self):
        import threading, time as tm
        from monitor import config as C
        ativos, pico, trava = [0], [0], threading.Lock()
        def leg(cod):
            with trava:
                ativos[0] += 1; pico[0] = max(pico[0], ativos[0])
            tm.sleep(0.05)
            with trava:
                ativos[0] -= 1
            return self.serie()
        res, falhas, info, _ = run.coletar_niveis(self.T, self.INI, self.FIM, leg, lambda c: {}, False)
        self.assertLessEqual(pico[0], C.LEGADO_PARALELO)
        self.assertEqual(falhas, [])
        self.assertEqual(info["novo_motivo"], "")    # 10h: não é hora de comparação, nova não consultada

    def test_nova_cobre_valadares(self):
        from monitor import config as C
        chamados = []
        def leg(cod):
            if cod == C.GV["cod"]:
                raise RuntimeError("HTTP 504")
            return self.serie()
        def nova(cods):
            chamados.append(cods)
            return {C.GV["cod"]: self.serie(215)}
        res, falhas, info, _ = run.coletar_niveis(self.T, self.INI, self.FIM, leg, nova, True)
        self.assertEqual(chamados, [[C.GV["cod"]]])      # só o posto que faltou
        self.assertEqual(res["gv"][-1]["nivel_cm"], 215)
        self.assertEqual(falhas, [])
        self.assertEqual(info["cobertos_novo"], "gv")
        self.assertEqual(info["cegos"], "")

    def test_as_duas_falham(self):
        def leg(cod):
            raise RuntimeError("HTTP 504")
        def nova(cods):
            raise RuntimeError("HTTP 503")
        res, falhas, info, _ = run.coletar_niveis(self.T, self.INI, self.FIM, leg, nova, True)
        self.assertTrue(any("Valadares" in f and "API nova" in f for f in falhas))
        self.assertIn("gv", info["cegos"])

    def test_comparacao_a_cada_6h(self):
        from monitor import config as C
        t = dt.datetime(2026, 12, 23, 12, 0)
        chamados = []
        def nova(cods):
            chamados.append(cods)
            return {c: self.serie() for c in cods}
        _, _, info, cmp_ = run.coletar_niveis(t, self.INI, self.FIM, lambda c: self.serie(), nova, True)
        self.assertEqual(info["novo_motivo"], "comparacao")
        self.assertEqual(len(chamados[0]), 1 + len(C.MONTANTE))
        self.assertEqual(cmp_["dif_media_cm"], 0.0)


if __name__ == "__main__":
    unittest.main()
