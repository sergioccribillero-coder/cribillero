# Asesor de Portafolios Inteligentes · seis métodos · v2.0

Curso 012755 Construcción de Portafolios Inteligentes · CENTRUM PUCP

Servidor que recibe del agente de Copilot Studio el monto, el perfil de riesgo, la
pérdida máxima tolerada y, si el usuario lo elige, el método de reparto. Devuelve el
reparto del portafolio, cuánto riesgo aporta cada activo, su riesgo (VaR, CVaR y máxima
caída), la prueba fuera de muestra de los seis métodos y el backtest frente al S&P 500.
También guarda el informe que redacta el agente y entrega dos enlaces para descargarlo:
en formato .md y en Word (.docx) con seis gráficos.

## Los seis métodos

| Método | Qué hace | Lo propone el perfil |
|---|---|---|
| Máximo Sharpe | Markowitz: el mayor rendimiento por unidad de riesgo | agresivo |
| Mínima varianza | Markowitz: la menor volatilidad posible | conservador |
| Pesos iguales | El mismo capital en cada activo | |
| Volatilidad inversa | Más capital al activo más tranquilo | |
| Paridad de riesgo | Cada activo aporta el mismo riesgo (ERC) | moderado |
| HRP | Paridad de riesgo jerárquica (López de Prado, 2016) | |

## Archivos

| Archivo | Qué contiene |
|---|---|
| modelo.py | Todo el cálculo financiero |
| app.py | El servidor (FastAPI): rutas /health, /analizar, /informe, /descargar/{id} y /descargar/{id}/word |
| graficos.py | Los seis gráficos del informe en Word, al estilo TradingView |
| precios.csv | Precios de cierre ajustados de Yahoo Finance, 2015-2024 |
| requirements.txt | Bibliotecas que instala Railway |
| Procfile | Comando con que Railway arranca el servidor |

Prueba local: `uvicorn app:app --reload` y abrir http://127.0.0.1:8000/docs

## Historial de versiones

| Versión | Cambio |
|---|---|
| 2.0 | Seis métodos de reparto; el perfil propone uno y el usuario puede elegir otro (campo «metodo»). Riesgo que aporta cada activo, prueba fuera de muestra de los seis métodos con su rotación, y crecimiento anual y máxima caída de los pesos iguales y del S&P 500 en el backtest. |
