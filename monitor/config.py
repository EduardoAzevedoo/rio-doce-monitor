"""Configuração do monitor do Rio Doce em Governador Valadares.

Fontes dos números:
- Cotas de alerta/inundação: Boletins do SAH Doce (SGB/CPRM), tabela de cotas de referência.
- Tempos de viagem: correlação cruzada de vazões horárias da telemetria ANA em 6 cheias
  (jan/2020, mar/2020, jan/2022, dez/2022, jan/2023, jan/2025, jan/2026) — mediana, em horas.
- Curva cota-vazão de Valadares: ajuste H = a + b*Q^c sobre telemetria ANA 2024-2026
  (RMSE 0,9 cm no período do ajuste; nos picos de 2020–2026 erra de 0 a +9 cm,
  porque a curva-chave oficial muda entre anos — tende a superestimar levemente).
"""
import os

TZ = "America/Sao_Paulo"

# Estação de referência (régua oficial usada pela Defesa Civil)
GV = {"cod": "56850000", "nome": "Governador Valadares", "lat": -18.8831, "lon": -41.9508,
      "alerta": 320, "inundacao": 360}

# Calibração da rua do Eduardo (Esplanadinha), a partir do que ele observou:
#   jan/2026 367 cm → água abaixo do meio-fio · jan/2025 376 cm → acima do meio-fio ·
#   jan/2022 606 cm → ~1,3 m de água.
# Ajuste linear: lâmina na rua (cm) ≈ 0,491 × (cota GV − 341). Erro esperado ±10 cm;
# apenas 3 pontos, refinar a cada cheia observada.
# RUA_CM = cota na régua de GV em que a água começa a chegar na rua. Pode ser
# sobrescrita pela variável de repositório RUA_CM.
RUA_CM = int(os.environ["RUA_CM"]) if os.environ.get("RUA_CM", "").strip() else 341
RUA_FATOR = 0.491          # cm de água na rua por cm de régua em GV
RUA_MEIO_FIO_CM = 372      # cota GV aproximada em que a água passa do meio-fio
RUA_AVISO_ANTES_CM = 60    # começa a mostrar "faltam X cm" a partir de RUA_CM − 60

# Postos a montante: código ANA, cotas SGB (quando o posto integra o SAH Doce) e
# tempo médio de viagem da onda até Valadares (h).
MONTANTE = [
    {"cod": "56661000", "nome": "Nova Era (rio Piracicaba)", "alerta": 350, "inundacao": 470, "lag_h": 36},
    {"cod": "56110005", "nome": "Ponte Nova (rio Piranga)", "alerta": 280, "inundacao": 330, "lag_h": 30},
    {"cod": "56696000", "nome": "Mário de Carvalho (rio Piracicaba)", "alerta": 540, "inundacao": 620, "lag_h": 30},
    {"cod": "56825000", "nome": "Naque Velho (rio Santo Antônio)", "alerta": 640, "inundacao": 740, "lag_h": 20},
    {"cod": "56719998", "nome": "Belo Oriente (rio Doce)", "alerta": 860, "inundacao": 900, "lag_h": 11},
    {"cod": "56846200", "nome": "UHE Baguari – jusante", "alerta": None, "inundacao": None, "lag_h": 2.5},
]

# Curva cota-vazão de Valadares (cm a partir de m³/s)
CURVA = {"a": 31.1398, "b": 5.1108, "c": 0.5485}

# Pontos para chuva prevista (aprox. centro de cada sub-bacia que alimenta Valadares)
SUBBACIAS_CHUVA = [
    {"nome": "Piranga (cabeceira)", "lat": -20.42, "lon": -42.92},
    {"nome": "Piracicaba", "lat": -19.72, "lon": -43.12},
    {"nome": "Santo Antônio", "lat": -19.05, "lon": -42.90},
    {"nome": "Doce médio (Ipatinga–Belo Oriente)", "lat": -19.40, "lon": -42.45},
    {"nome": "Valadares (local)", "lat": -18.88, "lon": -41.95},
]

# Aviso de onda rio acima (calibrado no histórico 2019–2026: ~13 avisos/temporada,
# 76 de 103 vieram antes de Valadares chegar a 341 cm nas 48h seguintes)
ONDA_CM_6H = 40          # subida mínima num posto a montante em 6h
ONDA_GV_MIN = 280        # só avisa se Valadares já estiver nesse nível ou acima
ONDA_PAUSA_H = 12        # intervalo mínimo entre avisos do mesmo posto
HORIZONTE_MAX_BOLETIM = 72  # 96–120h foram piores que persistência em operação (dez/2026)

# Gatilhos de alerta
SUBIDA_RAPIDA_CM_H = 5.0      # média em 3h; p99 histórico acima de 250 cm é ~7,9 cm/h
NIVEL_MIN_SUBIDA = 250        # só alarma subida rápida a partir deste nível
DADO_VELHO_H = 3              # sem leitura de GV há mais que isso → aviso de dado ausente
HORA_RELATORIO = 7            # relatório diário (hora local)

STATE_PATH = os.environ.get("STATE_PATH", "data/state.json")
LOG_CSV = os.environ.get("LOG_CSV", "data/leituras_gv.csv")

# Coleta (teste de 23/12): menos carga na ANA e API nova como reserva por posto.
LEGADO_PARALELO = 3        # conexões simultâneas com a telemetria legada (antes: 7)
LEGADO_PRAZO_S = 110       # prazo total da legada antes de recorrer à API nova
COMPARACAO_A_CADA_H = 6    # com a legada completa, consulta a nova depois, a cada 6 h, para medir concordância
