# -*- coding: utf-8 -*-
"""
Asesor de Portafolios Inteligentes - gráficos del informe en Word  ·  versión 2.0
Curso 012755 Construcción de Portafolios Inteligentes · CENTRUM PUCP

Dibuja, con los mismos datos y funciones de modelo.py, los seis gráficos que el
servidor inserta en el informe de Word. Estilo TradingView sobre fondo blanco:
verde para las subidas, rojo para las bajadas, eje de precios a la derecha.

  1. Reparto del dinero (barras horizontales)
  2. Velas mensuales del S&P 500 con medias móviles de 50 y 200 sesiones
  3. Comparación de los activos en base 100 (escala logarítmica)
  4. Distribución de las ganancias y pérdidas diarias con el VaR al 95 %
  5. Curva del backtest: método elegido (cualquiera de los seis), pesos iguales y S&P 500
  6. Caídas desde el máximo del portafolio y del S&P 500
"""
import io

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.ticker import FuncFormatter
import numpy as np
import pandas as pd

import modelo as m

VERSION = "2.0"
VERDE, ROJO, AZUL, NARANJA, MORADO, GRIS = "#26a69a", "#ef5350", "#2962ff", "#ff9800", "#7e57c2", "#787b86"
COLORES = {"META": "#e53935", "NVDA": "#00897b", "AAPL": "#6d4c41", "SMMT": "#8e24aa",
           "BTC-USD": "#f9a825", "^GSPC": AZUL}
NOMBRES = {"META": "Meta", "NVDA": "NVIDIA", "AAPL": "Apple", "SMMT": "Summit",
           "BTC-USD": "Bitcoin", "^GSPC": "S&P 500"}

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 9, "axes.edgecolor": "#d1d4dc",
    "axes.labelcolor": "#131722", "xtick.color": "#434651", "ytick.color": "#434651",
    "axes.grid": True, "grid.color": "#eef0f3", "grid.linewidth": 0.8,
    "axes.spines.top": False, "axes.spines.left": False, "figure.dpi": 100,
})


PALETA = ["#e53935", "#00897b", "#6d4c41", "#8e24aa", "#f9a825", "#3949ab", "#43a047", "#fb8c00", "#00acc1", "#d81b60"]


def _color(t):
    """Color fijo para los activos del curso; para otros activos, uno de la paleta."""
    if t in COLORES:
        return COLORES[t]
    activos = m.ACCIONES + m.CRIPTO
    return PALETA[activos.index(t) % len(PALETA)] if t in activos else GRIS


def _nombre(t):
    """Nombre conocido del activo o, si no está en la lista, su símbolo."""
    return NOMBRES.get(t, t)


def _miles(x, _=None):
    return f"{x:,.0f}".replace(",", " ")


def _pct(x, _=None):
    return f"{x:.0f} %"


def _figura(alto=3.6):
    fig, ax = plt.subplots(figsize=(6.6, alto))
    ax.yaxis.tick_right()
    ax.yaxis.set_label_position("right")
    return fig, ax


def _png(fig):
    buf = io.BytesIO()
    fig.tight_layout()
    fig.savefig(buf, format="png", dpi=200, facecolor="white")
    plt.close(fig)
    return buf.getvalue()


def _titulo(ax, texto, sub=""):
    ax.set_title(texto, loc="left", fontsize=10.5, fontweight="bold", color="#131722", pad=14)
    if sub:
        ax.text(0, 1.015, sub, transform=ax.transAxes, fontsize=8, color=GRIS, va="bottom")


def graficos(monto, perfil, perdida_maxima_usd=None, metodo=None):
    """Devuelve una lista de (clave, título, png) con los seis gráficos."""
    perfil, metodo, activos, _ = m.elegir(perfil, metodo)
    w = m.METODOS[metodo](m.LOG[activos])
    salida = []
    ini, fin = m.PRECIOS.index[0], m.PRECIOS.index[-1]
    periodo = f"{ini:%Y}-{fin:%Y}"

    # 1. Reparto del dinero -------------------------------------------------
    orden = [i for i in np.argsort(w) if w[i] >= 0.0005]
    fig, ax = _figura(0.55 * len(orden) + 1.4)
    etiquetas = [f"{_nombre(activos[i])} ({activos[i]})" if _nombre(activos[i]) != activos[i] else activos[i] for i in orden]
    dolares = [w[i] * monto for i in orden]
    barras = ax.barh(etiquetas, dolares, color=[_color(activos[i]) for i in orden], height=0.6)
    ax.yaxis.tick_left()
    ax.xaxis.set_major_formatter(FuncFormatter(_miles))
    ax.set_xlabel("Dólares")
    for b, i in zip(barras, orden):
        ax.text(b.get_width() + monto * 0.01, b.get_y() + b.get_height() / 2,
                f"{m.pct(w[i])} · {m.usd(w[i] * monto)}", va="center", fontsize=8.5)
    ax.set_xlim(0, max(dolares) * 1.35)
    ax.grid(axis="y", visible=False)
    _titulo(ax, f"Reparto de {m.usd(monto)} · perfil {perfil}", f"Método: {m.NOMBRE_LARGO[metodo]} · modelo {m.VERSION}")
    salida.append(("reparto", "Reparto del dinero entre los activos del portafolio recomendado.", _png(fig)))

    # 2. Velas mensuales del S&P 500 -----------------------------------------
    sp = m.PRECIOS[m.INDICE]
    velas = sp.resample("ME").agg(["first", "max", "min", "last"])
    velas.columns = ["apertura", "maximo", "minimo", "cierre"]
    sma50, sma200 = sp.rolling(50).mean().resample("ME").last(), sp.rolling(200).mean().resample("ME").last()
    fig, ax = _figura(3.8)
    ancho = 20
    for fecha, f in velas.iterrows():
        color = VERDE if f.cierre >= f.apertura else ROJO
        ax.vlines(fecha, f.minimo, f.maximo, color=color, linewidth=0.8)
        ax.bar(fecha, abs(f.cierre - f.apertura) or sp.iloc[-1] * 0.002, bottom=min(f.apertura, f.cierre),
               width=ancho, color=color, edgecolor=color, linewidth=0.5)
    ax.plot(sma50.index, sma50.values, color=NARANJA, linewidth=1.2, label="Media móvil 50 sesiones")
    ax.plot(sma200.index, sma200.values, color=MORADO, linewidth=1.2, label="Media móvil 200 sesiones")
    ax.yaxis.set_major_formatter(FuncFormatter(_miles))
    ax.xaxis.set_major_locator(mdates.YearLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.legend(loc="upper left", frameon=False, fontsize=8)
    _titulo(ax, "S&P 500 · velas mensuales", f"Cada vela: primer, mayor, menor y último cierre del mes · {periodo}")
    salida.append(("velas", "Velas mensuales del S&P 500 con sus medias móviles de 50 y 200 sesiones.", _png(fig)))

    # 3. Comparación en base 100 ---------------------------------------------
    cols = m.ACCIONES + m.CRIPTO + [m.INDICE]
    base = m.PRECIOS[cols] / m.PRECIOS[cols].iloc[0] * 100
    fig, ax = _figura(3.8)
    for c in cols:
        ax.plot(base.index, base[c], color=_color(c), linewidth=1.6 if c == m.INDICE else 1.0,
                label=f"{_nombre(c)} ({m.num(base[c].iloc[-1] / 100, 1)}×)")
    ax.set_yscale("log")
    ax.yaxis.set_major_formatter(FuncFormatter(_miles))
    ax.xaxis.set_major_locator(mdates.YearLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.legend(loc="upper left", frameon=False, fontsize=7.5, ncol=2)
    _titulo(ax, "Comparación de los activos · base 100", f"Valor de 100 dólares invertidos el {ini:%d/%m/%Y} · escala logarítmica")
    salida.append(("base100", f"Evolución de cada activo y del S&P 500 desde una inversión de 100 dólares en {ini:%Y}.", _png(fig)))

    # 4. Distribución de las ganancias y pérdidas diarias --------------------
    r = m.serie_portafolio(w, activos)
    usd_dia = (np.exp(r) - 1) * monto
    var95, _ = m.var_historico(r.values, 0.95)
    fig, ax = _figura(3.4)
    n, bordes, parches = ax.hist(usd_dia, bins=80, color=VERDE, alpha=0.85)
    for p, izq in zip(parches, bordes[:-1]):
        if izq < -var95 * monto:
            p.set_facecolor(ROJO)
    ax.axvline(-var95 * monto, color=ROJO, linestyle="--", linewidth=1.3,
               label=f"VaR 95 % a un día: {m.usd(var95 * monto)}")
    if perdida_maxima_usd:
        ax.axvline(-perdida_maxima_usd, color="#131722", linestyle=":", linewidth=1.3,
                   label=f"Pérdida máxima tolerada: {m.usd(perdida_maxima_usd)}")
    ax.xaxis.set_major_formatter(FuncFormatter(_miles))
    ax.set_xlabel("Ganancia o pérdida de un día (dólares)")
    ax.set_ylabel("Número de días")
    ax.legend(loc="upper left", frameon=False, fontsize=8)
    _titulo(ax, "Ganancias y pérdidas diarias del portafolio", f"{periodo} · en rojo, los días peores que el VaR al 95 %")
    salida.append(("riesgo", "Distribución de las ganancias y pérdidas diarias del portafolio, con el VaR al 95 %.", _png(fig)))

    # 5. Curva del backtest ---------------------------------------------------
    v, _ = m.backtest(tuple(activos), metodo)
    v_ig, _ = m.backtest(tuple(m.ACCIONES), "Pesos iguales")
    sp_bt = sp.loc[v.index[0]:]
    curvas = {f"{metodo}": v / v.iloc[0] * monto,
              "Pesos iguales": v_ig / v_ig.iloc[0] * monto,
              "S&P 500": sp_bt / sp_bt.iloc[0] * monto}
    fig, ax = _figura(3.8)
    colores = {metodo: AZUL, "Pesos iguales": NARANJA, "S&P 500": GRIS}
    if metodo == "Pesos iguales":
        colores[metodo] = AZUL
    for nombre, serie in curvas.items():
        ax.plot(serie.index, serie.values, color=colores.get(nombre, AZUL), linewidth=1.5 if nombre == metodo else 1.0,
                label=f"{nombre}: {m.usd(serie.iloc[-1])}")
    elegida = curvas[metodo]
    ax.fill_between(elegida.index, monto, elegida.values, color=AZUL, alpha=0.08)
    ax.axhline(monto, color="#b2b5be", linewidth=0.8)
    ax.yaxis.set_major_formatter(FuncFormatter(_miles))
    ax.xaxis.set_major_locator(mdates.YearLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.legend(loc="upper left", frameon=False, fontsize=8)
    _titulo(ax, f"Backtest de {m.usd(monto)}", f"{v.index[0]:%d/%m/%Y} al {v.index[-1]:%d/%m/%Y} · rebalanceo mensual y costo de 0,1 %")
    salida.append(("backtest", "Crecimiento del monto invertido con el método elegido, con pesos iguales y con el S&P 500.", _png(fig)))

    # 6. Caídas desde el máximo -----------------------------------------------
    caida_p = (v / v.cummax() - 1) * 100
    caida_s = (sp_bt / sp_bt.cummax() - 1) * 100
    fig, ax = _figura(3.2)
    ax.fill_between(caida_p.index, caida_p.values, 0, color=ROJO, alpha=0.35,
                    label=f"{metodo}: peor caída {m.num(caida_p.min(), 1)} %")
    ax.plot(caida_s.index, caida_s.values, color=GRIS, linewidth=1.0,
            label=f"S&P 500: peor caída {m.num(caida_s.min(), 1)} %")
    ax.yaxis.set_major_formatter(FuncFormatter(_pct))
    ax.xaxis.set_major_locator(mdates.YearLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.legend(loc="lower left", frameon=False, fontsize=8)
    _titulo(ax, "Caídas desde el máximo", "Cuánto está el valor por debajo de su máximo anterior")
    salida.append(("caidas", "Caídas desde el máximo del portafolio del backtest y del S&P 500.", _png(fig)))
    return salida



# Colores y nombres del grupo (versión 2.1)
if 'COLORES' in globals() and isinstance(COLORES, dict): COLORES.update({'META': '#00897b', 'NVDA': '#43a047', 'AAPL': '#1565c0', 'SMMT': '#8e24aa', 'BTC-USD': '#f9a825', '^GSPC': '#2962ff'})
if 'NOMBRES' in globals() and isinstance(NOMBRES, dict): NOMBRES.update({'META': 'Meta', 'NVDA': 'NVIDIA', 'AAPL': 'Apple', 'SMMT': 'Summit', 'BTC-USD': 'Bitcoin', '^GSPC': 'S&P 500'})

if __name__ == "__main__":
    import time
    t = time.time()
    g = graficos(100000, "moderado", 2000, "HRP")
    for k, titulo, png in g:
        open(f"/tmp/g_{k}.png", "wb").write(png)
    print(len(g), round(time.time() - t, 1), "s")
