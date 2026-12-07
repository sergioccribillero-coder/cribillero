# -*- coding: utf-8 -*-
"""
Asesor de Portafolios Inteligentes - modelo del TAF con seis métodos  ·  versión 2.0
Curso 012755 Construcción de Portafolios Inteligentes · CENTRUM PUCP

Este archivo contiene TODO el cálculo financiero. El servidor (app.py) solo
recibe los datos del agente, llama a analizar() y devuelve el resultado.

Seis métodos para repartir el dinero:
  - Máximo Sharpe y mínima varianza (Markowitz)
  - Pesos iguales
  - Volatilidad inversa
  - Paridad de riesgo (igual contribución al riesgo, ERC)
  - Paridad de riesgo jerárquica (HRP, López de Prado, 2016)
El perfil de riesgo propone un método; el usuario puede elegir cualquiera de los seis.

Convenciones del TAF:
  - Precios de cierre ajustados de Yahoo Finance, 01/01/2016 - 31/12/2026.
  - Rendimientos logarítmicos diarios; año de 252 sesiones; tasa libre de riesgo 2 %.
  - Prueba fuera de muestra: se estima con 2016-2020 y se evalúa en 2021-2026.
  - Backtest: ventana móvil de 252 sesiones, rebalanceo el primer día hábil de
    cada mes y costo de 0,1 % por cada dólar que se mueve.
"""
import unicodedata
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.cluster.hierarchy import leaves_list, linkage
from scipy.optimize import minimize
from scipy.spatial.distance import squareform
from scipy.stats import norm

VERSION = "2.1"

# ----------------------------------------------------------------------------
# 1. Parámetros del modelo (cada grupo cambia aquí sus activos)
# ----------------------------------------------------------------------------
ACCIONES = ["META", "NVDA", "AAPL", "SMMT"]
CRIPTO = ["BTC-USD"]
INDICE = "^GSPC"
TASA_LIBRE = 0.02
SESIONES = 252
VENTANA = 252
COSTO = 0.001
CORTE_MUESTRA = "2020-12-31"

# Método que propone cada perfil y activos con que trabaja
PERFILES = {
    "conservador": {"metodo": "Mínima varianza", "activos": ACCIONES + CRIPTO},
    "moderado": {"metodo": "Paridad de riesgo", "activos": ACCIONES},
    "agresivo": {"metodo": "Máximo Sharpe", "activos": ACCIONES + CRIPTO},
}

# ----------------------------------------------------------------------------
# 2. Datos
# ----------------------------------------------------------------------------
ARCHIVO = Path(__file__).parent / "precios.csv"
PRECIOS = (pd.read_csv(ARCHIVO, index_col="Date", parse_dates=True)
           .loc["2016-01-01":"2026-12-31"].dropna())
LOG = np.log(PRECIOS / PRECIOS.shift(1)).dropna()      # rendimientos logarítmicos
SIMPLE = PRECIOS.pct_change().dropna()                  # para valorizar el backtest


# ----------------------------------------------------------------------------
# 3. Los seis métodos de reparto (cada uno recibe rendimientos y devuelve pesos)
# ----------------------------------------------------------------------------
def estadisticas(w, r):
    """Rendimiento, volatilidad y Sharpe anuales de los pesos w."""
    media = r.mean().values * SESIONES
    cov = r.cov().values * SESIONES
    rend = float(w @ media)
    vol = float(np.sqrt(w @ cov @ w))
    return rend, vol, (rend - TASA_LIBRE) / vol


def _optimizar(objetivo, r):
    n = r.shape[1]
    res = minimize(objetivo, np.ones(n) / n, method="SLSQP",
                   bounds=[(0, 1)] * n,
                   constraints={"type": "eq", "fun": lambda w: w.sum() - 1})
    w = np.clip(res.x, 0, None)
    return w / w.sum()


def maximo_sharpe(r):
    return _optimizar(lambda w: -estadisticas(w, r)[2], r)


def minima_varianza(r):
    return _optimizar(lambda w: estadisticas(w, r)[1], r)


def pesos_iguales(r):
    return np.ones(r.shape[1]) / r.shape[1]


def volatilidad_inversa(r):
    """w_i = (1/σ_i) / Σ(1/σ_j): ignora las correlaciones."""
    inv = 1 / r.std().values
    return inv / inv.sum()


def paridad_riesgo(r):
    """Igual contribución al riesgo (ERC), con el problema convexo de Spinu (2013)."""
    S = r.cov().values * SESIONES
    n = S.shape[0]
    b = np.ones(n) / n
    x = minimize(lambda x: 0.5 * x @ S @ x - b @ np.log(x), np.ones(n),
                 jac=lambda x: S @ x - b / x, method="L-BFGS-B",
                 bounds=[(1e-8, None)] * n, options={"ftol": 1e-15, "gtol": 1e-12}).x
    return x / x.sum()


def hrp(r):
    """Paridad de riesgo jerárquica: distancia de correlación, enlace simple,
    cuasi-diagonalización y bisección recursiva con α = 1 − V1 / (V1 + V2)."""
    S = r.cov().values * SESIONES
    d = np.sqrt(np.clip(0.5 * (1 - r.corr().values), 0, None))
    orden = list(leaves_list(linkage(squareform(d, checks=False), "single")))
    w = np.ones(S.shape[0])

    def varianza_grupo(g):
        Sg = S[np.ix_(g, g)]
        iv = 1 / np.diag(Sg)
        iv = iv / iv.sum()
        return iv @ Sg @ iv

    grupos = [orden]
    while grupos:
        siguientes = []
        for g in grupos:
            if len(g) < 2:
                continue
            g1, g2 = g[:len(g) // 2], g[len(g) // 2:]
            v1, v2 = varianza_grupo(g1), varianza_grupo(g2)
            alfa = 1 - v1 / (v1 + v2)
            w[g1] *= alfa
            w[g2] *= 1 - alfa
            siguientes += [g1, g2]
        grupos = siguientes
    return w / w.sum()


METODOS = {"Máximo Sharpe": maximo_sharpe,
           "Mínima varianza": minima_varianza,
           "Pesos iguales": pesos_iguales,
           "Volatilidad inversa": volatilidad_inversa,
           "Paridad de riesgo": paridad_riesgo,
           "HRP": hrp}

NOMBRE_LARGO = {"Máximo Sharpe": "Máximo Sharpe (Markowitz)",
                "Mínima varianza": "Mínima varianza (Markowitz)",
                "Pesos iguales": "Pesos iguales",
                "Volatilidad inversa": "Volatilidad inversa",
                "Paridad de riesgo": "Paridad de riesgo (igual contribución al riesgo, ERC)",
                "HRP": "Paridad de riesgo jerárquica (HRP)"}


def _sin_tildes(texto):
    t = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode().lower()
    return " ".join(t.replace("-", " ").replace("_", " ").split())


# Formas en que el agente puede escribir cada método
ALIAS = {"maximo sharpe": "Máximo Sharpe", "max sharpe": "Máximo Sharpe", "sharpe": "Máximo Sharpe",
         "minima varianza": "Mínima varianza", "min varianza": "Mínima varianza",
         "pesos iguales": "Pesos iguales", "igual peso": "Pesos iguales", "1/n": "Pesos iguales",
         "volatilidad inversa": "Volatilidad inversa", "inversa de la volatilidad": "Volatilidad inversa",
         "paridad de riesgo": "Paridad de riesgo", "erc": "Paridad de riesgo",
         "igual contribucion al riesgo": "Paridad de riesgo", "risk parity": "Paridad de riesgo",
         "hrp": "HRP", "paridad de riesgo jerarquica": "HRP", "hierarchical risk parity": "HRP"}


def elegir(perfil, metodo=None):
    """Devuelve (perfil, método, activos, quién eligió el método)."""
    perfil = _sin_tildes(perfil)
    if perfil not in PERFILES:
        raise ValueError("El perfil debe ser conservador, moderado o agresivo.")
    activos = PERFILES[perfil]["activos"]
    if metodo is None or not str(metodo).strip():
        return perfil, PERFILES[perfil]["metodo"], activos, "perfil"
    clave = _sin_tildes(str(metodo))
    for alias in sorted(ALIAS, key=len, reverse=True):     # el alias más largo primero
        if clave == alias or (len(alias) > 3 and alias in clave):
            return perfil, ALIAS[alias], activos, "usuario"
    raise ValueError("Método no reconocido. Use uno de estos: " + ", ".join(METODOS) + ".")


# ----------------------------------------------------------------------------
# 4. Medidas de riesgo
# ----------------------------------------------------------------------------
def serie_portafolio(w, activos, r=LOG):
    """Rendimiento diario del portafolio: suma ponderada de rendimientos logarítmicos."""
    return pd.Series(r[activos].values @ w, index=r.index)


def contribuciones(w, r):
    """Fracción del riesgo que aporta cada activo: w_i (Σw)_i / σ_p²."""
    S = r.cov().values * SESIONES
    return w * (S @ w) / (w @ S @ w)


def var_historico(r, confianza):
    q = np.quantile(r, 1 - confianza)
    return -q, -r[r <= q].mean()           # VaR y CVaR (pérdida como número positivo)


def var_parametrico(r, confianza, dias=1):
    mu, s = r.mean(), r.std(ddof=1)
    return -(mu * dias + norm.ppf(1 - confianza) * s * np.sqrt(dias))


def maxima_caida(valor):
    pico = valor.cummax()
    caida = valor / pico - 1
    fondo = caida.idxmin()
    inicio = valor.loc[:fondo].idxmax()
    rec = valor.loc[fondo:][valor.loc[fondo:] >= valor.loc[inicio]]
    dias = int(np.busday_count(fondo.date(), rec.index[0].date())) if len(rec) else None
    return float(caida.min()), dias


def resumen(r):
    """Rendimiento, volatilidad, Sharpe y máxima caída de una serie de rendimientos log."""
    rend = r.mean() * SESIONES
    vol = r.std() * np.sqrt(SESIONES)
    mdd, dias = maxima_caida(np.exp(r.cumsum()))
    return {"rend": rend, "vol": vol, "sharpe": (rend - TASA_LIBRE) / vol,
            "mdd": mdd, "dias_rec": dias}


# ----------------------------------------------------------------------------
# 5. Backtest con ventana móvil, rebalanceo mensual y costos
# ----------------------------------------------------------------------------
@lru_cache(maxsize=64)
def backtest(activos, metodo):
    activos = list(activos)
    fechas = SIMPLE.index
    meses = pd.Series(fechas, index=fechas).groupby([fechas.year, fechas.month]).first().values
    meses = [m for m in meses if (fechas < m).sum() >= VENTANA]
    valor, w_act, costos = 1.0, None, 0.0
    valores, indice = [], []
    for i, mes in enumerate(meses):
        pos = fechas.get_loc(mes)
        w_obj = METODOS[metodo](LOG[activos].iloc[pos - VENTANA:pos])
        giro = 1.0 if w_act is None else np.abs(w_obj - w_act).sum()
        pago = COSTO * giro * valor
        valor -= pago
        costos += pago
        w_act = w_obj.copy()
        fin = meses[i + 1] if i + 1 < len(meses) else None
        tramo = SIMPLE[activos].loc[mes:] if fin is None else SIMPLE[activos].loc[mes:fin].iloc[:-1]
        for fecha, fila in tramo.iterrows():
            crece = w_act * (1 + fila.values)
            valor *= crece.sum()
            w_act = crece / crece.sum()
            valores.append(valor)
            indice.append(fecha)
    return pd.Series(valores, index=indice), costos


def metricas_backtest(v):
    r = np.log(v / v.shift(1)).dropna()
    anos = len(r) / SESIONES
    mdd, _ = maxima_caida(v)
    return {"crec": (v.iloc[-1] / v.iloc[0]) ** (1 / anos) - 1,
            "sharpe": (r.mean() * SESIONES - TASA_LIBRE) / (r.std() * np.sqrt(SESIONES)),
            "mdd": mdd, "multiplo": v.iloc[-1] / v.iloc[0]}


# ----------------------------------------------------------------------------
# 6. Formato de cifras en español (1 234,5)
# ----------------------------------------------------------------------------
def usd(x):
    return "USD " + f"{x:,.0f}".replace(",", " ")


def pct(x, dec=1):
    return f"{x * 100:.{dec}f}".replace(".", ",") + " %"


def num(x, dec=2):
    return f"{x:.{dec}f}".replace(".", ",")


# ----------------------------------------------------------------------------
# 7. Función principal: la que llama el servidor
# ----------------------------------------------------------------------------
def analizar(monto, perfil, empresa="", perdida_maxima_usd=None, metodo=None):
    if monto <= 0:
        raise ValueError("El monto debe ser mayor que cero.")
    perfil, metodo, activos, elegido_por = elegir(perfil, metodo)

    # 7.1 Reparto (estimado con 2016-2026)
    w = METODOS[metodo](LOG[activos])
    rend, vol, sharpe = estadisticas(w, LOG[activos])
    orden = np.argsort(-w)
    reparto = "; ".join(f"{activos[i]}: {pct(w[i])} = {usd(w[i] * monto)}"
                        for i in orden if w[i] >= 0.0005)
    rc = contribuciones(w, LOG[activos])
    riesgo_por_activo = "; ".join(f"{activos[i]}: {pct(w[i])} del capital y {pct(rc[i])} del riesgo"
                                  for i in orden if w[i] >= 0.0005)

    # 7.2 Riesgo del portafolio
    r = serie_portafolio(w, activos)
    var95, cvar95 = var_historico(r.values, 0.95)
    var99, _ = var_historico(r.values, 0.99)
    var99_10 = var_parametrico(r, 0.99, 10)
    mdd, dias_rec = maxima_caida(np.exp(r.cumsum()))

    # 7.3 Prueba fuera de muestra: los seis métodos, con los mismos activos,
    #     pesos de 2016-2020 aplicados a 2021-2026; rotación entre ambas ventanas
    dentro = LOG.loc[:CORTE_MUESTRA, activos]
    fuera = LOG.loc[LOG.index > CORTE_MUESTRA, activos]
    comparacion = []
    for nombre, funcion in METODOS.items():
        w_d, w_f = funcion(dentro), funcion(fuera)
        promesa = estadisticas(w_d, dentro)[2]
        real = resumen(serie_portafolio(w_d, activos, fuera))
        rot = 0.5 * np.abs(w_d - w_f).sum()
        comparacion.append(f"{nombre}: Sharpe prometido {num(promesa)} y logrado {num(real['sharpe'])}, "
                           f"volatilidad {pct(real['vol'])}, máxima caída {pct(real['mdd'])}, "
                           f"rotación {pct(rot)}")
        if nombre == metodo:
            fm = (promesa, real, rot)
    sp_fm = resumen(LOG.loc[LOG.index > CORTE_MUESTRA, INDICE])
    comparacion.append(f"S&P 500: Sharpe {num(sp_fm['sharpe'])}, volatilidad {pct(sp_fm['vol'])}, "
                       f"máxima caída {pct(sp_fm['mdd'])}")

    # 7.4 Backtest 2017-2026 del método elegido, de los pesos iguales y del S&P 500
    v, costos = backtest(tuple(activos), metodo)
    bt = metricas_backtest(v)
    v_ig, _ = backtest(tuple(ACCIONES), "Pesos iguales")
    bt_ig = metricas_backtest(v_ig)
    sp = PRECIOS[INDICE].loc[v.index[0]:]
    sp_bt = metricas_backtest(sp / sp.iloc[0])

    # 7.5 Límite de pérdida fijado por la empresa
    if perdida_maxima_usd and perdida_maxima_usd > 0:
        cumple = bool(var95 * monto <= perdida_maxima_usd)
        limite = (f"El VaR al 95 % ({usd(var95 * monto)}) {'NO supera' if cumple else 'SUPERA'} "
                  f"la pérdida máxima tolerada de {usd(perdida_maxima_usd)}.")
    else:
        cumple, limite = None, "La empresa no fijó una pérdida máxima tolerada."

    salida = {
        "empresa": empresa,
        "monto_usd": round(monto, 2),
        "perfil": perfil,
        "metodo": metodo,
        "metodo_nombre_completo": NOMBRE_LARGO[metodo],
        "metodo_propuesto_por_perfil": PERFILES[perfil]["metodo"],
        "metodo_elegido_por": elegido_por,
        "metodos_disponibles": ", ".join(METODOS),
        "activos": ", ".join(activos),
        "reparto": reparto,
        "riesgo_por_activo": riesgo_por_activo,
        "rendimiento_esperado_anual_pct": round(rend * 100, 2),
        "volatilidad_anual_pct": round(vol * 100, 2),
        "ratio_sharpe": round(sharpe, 3),
        "var95_1dia_usd": round(var95 * monto, 0),
        "var99_1dia_usd": round(var99 * monto, 0),
        "cvar95_1dia_usd": round(cvar95 * monto, 0),
        "var99_10dias_usd": round(var99_10 * monto, 0),
        "maxima_caida_pct": round(mdd * 100, 1),
        "dias_recuperacion": dias_rec,
        "cumple_limite_perdida": cumple,
        "limite_perdida": limite,
        "fuera_muestra_sharpe_prometido": round(fm[0], 3),
        "fuera_muestra_sharpe_logrado": round(fm[1]["sharpe"], 3),
        "fuera_muestra_rendimiento_pct": round(fm[1]["rend"] * 100, 2),
        "fuera_muestra_volatilidad_pct": round(fm[1]["vol"] * 100, 2),
        "fuera_muestra_maxima_caida_pct": round(fm[1]["mdd"] * 100, 1),
        "rotacion_pct": round(fm[2] * 100, 1),
        "sp500_fuera_muestra_rendimiento_pct": round(sp_fm["rend"] * 100, 2),
        "comparacion_metodos": " | ".join(comparacion),
        "backtest_periodo": f"{v.index[0]:%d/%m/%Y} al {v.index[-1]:%d/%m/%Y}",
        "backtest_valor_final_usd": round(bt["multiplo"] * monto, 0),
        "backtest_crecimiento_anual_pct": round(bt["crec"] * 100, 2),
        "backtest_sharpe": round(bt["sharpe"], 3),
        "backtest_maxima_caida_pct": round(bt["mdd"] * 100, 1),
        "backtest_costos_usd": round(costos * monto, 0),
        "backtest_pesos_iguales_valor_final_usd": round(bt_ig["multiplo"] * monto, 0),
        "backtest_pesos_iguales_crecimiento_anual_pct": round(bt_ig["crec"] * 100, 2),
        "backtest_pesos_iguales_maxima_caida_pct": round(bt_ig["mdd"] * 100, 1),
        "backtest_sp500_valor_final_usd": round(sp_bt["multiplo"] * monto, 0),
        "backtest_sp500_crecimiento_anual_pct": round(sp_bt["crec"] * 100, 2),
        "backtest_sp500_maxima_caida_pct": round(sp_bt["mdd"] * 100, 1),
        "datos": f"Yahoo Finance, {PRECIOS.index[0]:%d/%m/%Y} al {PRECIOS.index[-1]:%d/%m/%Y}, "
                 f"{len(LOG)} sesiones; tasa libre de riesgo {pct(TASA_LIBRE, 0)}",
        "version_modelo": VERSION,
    }
    # números de numpy -> números de Python, para que viajen en JSON
    return {k: (v.item() if hasattr(v, "item") else v) for k, v in salida.items()}


if __name__ == "__main__":
    import json
    for p in PERFILES:
        print(json.dumps(analizar(100_000, p, "Alicorp S.A.A.", 2_000), ensure_ascii=False, indent=1))
