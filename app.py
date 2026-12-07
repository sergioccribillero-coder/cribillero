# -*- coding: utf-8 -*-
"""
Servidor del Asesor de Portafolios Inteligentes - modelo del TAF con seis métodos  ·  versión 2.0
Recibe los datos que envía el agente de Copilot Studio, llama al modelo y
devuelve el resultado en JSON. Guarda el informe que redacta el agente y entrega
dos enlaces para descargarlo: en formato .md y en Word (.docx) con seis gráficos
al estilo TradingView (graficos.py).

Desde la versión 2.0, /analizar recibe además el campo opcional «metodo»: si viene
vacío, se usa el método que propone el perfil; si trae uno de los seis métodos
(Máximo Sharpe, Mínima varianza, Pesos iguales, Volatilidad inversa, Paridad de
riesgo, HRP), se usa ese.

Rutas:
  GET  /                  información del servicio
  GET  /health            comprobación de que el servidor está vivo
  POST /analizar          cálculo del portafolio
  POST /informe           guarda el informe del agente y devuelve el enlace de descarga
  GET  /descargar/{id}    descarga el informe como archivo .md
  GET  /descargar/{id}/word  descarga el mismo informe como archivo de Word (.docx)
  GET  /docs              página de prueba que genera FastAPI
"""
import io
import re
import unicodedata
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt

import graficos
import modelo

VERSION_SERVIDOR = "2.0"
MAX_INFORMES = 500                      # informes que se conservan en memoria
LIMA = timezone(timedelta(hours=-5))    # hora de Lima para el nombre del archivo
INFORMES = {}
ANALISIS = {}          # último análisis por empresa: (monto, perfil, pérdida máxima, método)
IMAGENES = {}          # gráficos ya dibujados por informe

app = FastAPI(title="Asesor de Portafolios Inteligentes · seis métodos",
              version=VERSION_SERVIDOR,
              description="Modelo del TAF del curso 012755 · CENTRUM PUCP")


class Solicitud(BaseModel):
    monto: float = Field(..., gt=0, description="Monto a invertir en dólares", examples=[100000])
    perfil: str = Field(..., description="conservador, moderado o agresivo", examples=["conservador"])
    empresa: Optional[str] = Field("", description="Nombre de la empresa", examples=["Alicorp S.A.A."])
    perdida_maxima_usd: Optional[float] = Field(None, description="Pérdida máxima tolerada en un día, en dólares",
                                                examples=[2000])
    metodo: Optional[str] = Field(None, description="Opcional: Máximo Sharpe, Mínima varianza, Pesos iguales, "
                                  "Volatilidad inversa, Paridad de riesgo o HRP. Vacío: el que propone el perfil",
                                  examples=["Paridad de riesgo"])


class Informe(BaseModel):
    empresa: Optional[str] = Field("", description="Nombre de la empresa", examples=["Alicorp S.A.A."])
    contenido: str = Field(..., min_length=20, description="Texto completo del informe en formato Markdown")


def _nombre_archivo(empresa: str) -> str:
    """Informe_Alicorp_S_A_A_2026-11-08_1130.md (sin tildes ni símbolos)."""
    base = unicodedata.normalize("NFKD", empresa or "empresa").encode("ascii", "ignore").decode()
    base = re.sub(r"[^A-Za-z0-9]+", "_", base).strip("_")[:60] or "empresa"
    return f"Informe_{base}_{datetime.now(LIMA):%Y-%m-%d_%H%M}.md"


def _direccion_publica(request: Request) -> str:
    """Dirección https del servidor tal como la ve el agente (Railway usa un proxy)."""
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    esquema = request.headers.get("x-forwarded-proto", "https")
    if host.startswith(("localhost", "127.0.0.1")):
        esquema = request.url.scheme
    return f"{esquema}://{host}"



def _clave_empresa(empresa) -> str:
    t = unicodedata.normalize("NFKD", empresa or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]", "", t)


def _numero(texto: str) -> float:
    """Convierte «100 000», «100.000», «100,000.00» o «100 000,50» en número."""
    t = re.sub(r"[\s\u00a0]", "", texto)
    if "," in t and "." in t:                       # el último signo es el decimal
        decimal = "," if t.rfind(",") > t.rfind(".") else "."
        miles = "." if decimal == "," else ","
        t = t.replace(miles, "").replace(decimal, ".")
    elif re.fullmatch(r"\d{1,3}([.,]\d{3})+", t):    # solo separadores de miles
        t = re.sub(r"[.,]", "", t)
    else:
        t = t.replace(",", ".")
    return float(t)


def _parametros_del_texto(texto: str):
    """Si no hubo análisis previo, lee el monto, el perfil, la pérdida máxima y el método del propio informe."""
    perfil = re.search(r"\b(conservador|moderado|agresivo)\b", texto, re.I)
    monto = re.search(r"Monto[^0-9]{0,40}([0-9][0-9 .,\u00a0]*[0-9])", texto)
    if not (perfil and monto):
        return None
    try:
        cifra = _numero(monto.group(1))
        perdida = re.search(r"m[aá]xim[oa] tolerad[oa][^0-9]{0,30}([0-9][0-9 .,\u00a0]*[0-9])", texto, re.I)
        tope = _numero(perdida.group(1)) if perdida else None
    except ValueError:
        return None
    metodo = None
    limpio = modelo._sin_tildes(texto)
    for nombre in sorted(modelo.ALIAS, key=len, reverse=True):
        if nombre != "sharpe" and re.search(r"(?<![a-z0-9])" + re.escape(nombre) + r"(?![a-z0-9])", limpio):
            metodo = modelo.ALIAS[nombre]
            break
    return (cifra, perfil.group(1).lower(), tope, metodo) if cifra > 0 else None

# ----------------------------------------------------------------------------------
# Conversión del informe en Markdown a Word (.docx): títulos (#), listas (- y 1.),
# tablas (| a | b |) y negritas (**texto**). Times New Roman 12, A4, márgenes de 25 mm.
# ----------------------------------------------------------------------------------
def _texto_con_negritas(parrafo, texto: str, tam=None):
    for i, trozo in enumerate(re.split(r"\*\*(.+?)\*\*", texto)):
        if not trozo:
            continue
        r = parrafo.add_run(trozo.replace("`", ""))
        r.bold = (i % 2 == 1)
        if tam:
            r.font.size = Pt(tam)


def _celdas(linea: str):
    return [c.strip() for c in linea.strip().strip("|").split("|")]


def _sombrear(celda, color="E7E7E7"):
    tcPr = celda._tc.get_or_add_tcPr()
    sh = OxmlElement("w:shd")
    sh.set(qn("w:val"), "clear"); sh.set(qn("w:color"), "auto"); sh.set(qn("w:fill"), color)
    tcPr.append(sh)


SECCIONES_GRAFICOS = [("reparto", ["reparto"]), ("riesgo", ["riesgo"]),
                      ("fuera de muestra", ["base100", "velas"]), ("backtest", ["backtest", "caidas"])]


def _insertar_graficos(doc, pendientes, imagenes, contador):
    for clave in pendientes:
        if clave not in imagenes:
            continue
        titulo, png = imagenes.pop(clave)
        contador[0] += 1
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.keep_with_next = True
        p.paragraph_format.space_before = Pt(6)
        p.add_run().add_picture(io.BytesIO(png), width=Mm(160))
        pie = doc.add_paragraph()
        pie.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = pie.add_run(f"Figura {contador[0]}. {titulo} Fuente: modelo {modelo.VERSION}.")
        r.italic = True
        r.font.size = Pt(10)
    pendientes.clear()


def _a_word(texto: str, graficos_informe=None) -> bytes:
    imagenes = {k: (t, png) for k, t, png in (graficos_informe or [])}
    pendientes, contador = [], [0]
    doc = Document()
    sec = doc.sections[0]
    sec.page_height, sec.page_width = Mm(297), Mm(210)
    sec.top_margin = sec.bottom_margin = sec.left_margin = sec.right_margin = Mm(25)
    normal = doc.styles["Normal"]
    normal.font.name = "Times New Roman"; normal.font.size = Pt(12)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.widow_control = True

    lineas = texto.splitlines()
    i = 0
    while i < len(lineas):
        linea = lineas[i].rstrip()
        limpia = linea.strip()
        if not limpia or re.fullmatch(r"[-*_]{3,}", limpia):
            i += 1
            continue
        # Tabla: filas seguidas que empiezan con |
        if limpia.startswith("|"):
            filas = []
            while i < len(lineas) and lineas[i].strip().startswith("|"):
                fila = _celdas(lineas[i])
                if not all(re.fullmatch(r":?-{2,}:?", c or "--") for c in fila):
                    filas.append(fila)
                i += 1
            if not filas:                               # tabla sin filas: se omite
                continue
            ncol = max(len(f) for f in filas)
            tabla = doc.add_table(rows=0, cols=ncol)
            tabla.style = "Table Grid"
            for n, fila in enumerate(filas):
                celdas = tabla.add_row().cells
                for j in range(ncol):
                    p = celdas[j].paragraphs[0]
                    p.paragraph_format.space_after = Pt(0)
                    p.paragraph_format.keep_with_next = n < len(filas) - 1
                    _texto_con_negritas(p, fila[j] if j < len(fila) else "", tam=10.5)
                    if n == 0:
                        for r in p.runs:
                            r.bold = True
                        _sombrear(celdas[j])
            doc.add_paragraph().paragraph_format.space_after = Pt(2)
            continue
        m = re.match(r"^(#{1,6})\s*(.+)$", limpia)
        if m:                                           # títulos
            _insertar_graficos(doc, pendientes, imagenes, contador)
            encabezado = m.group(2).lower()
            for palabra, claves in SECCIONES_GRAFICOS:
                if palabra in encabezado:
                    pendientes.extend(c for c in claves if c in imagenes)
                    break
            nivel = len(m.group(1))
            p = doc.add_paragraph()
            p.paragraph_format.keep_with_next = True
            p.paragraph_format.space_before = Pt(14 if nivel <= 2 else 8)
            if nivel == 1:
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            r = p.add_run(m.group(2).replace("**", "").strip())
            r.bold = True
            r.font.size = Pt({1: 16, 2: 14}.get(nivel, 12))
            i += 1
            continue
        m = re.match(r"^[-*•]\s+(.+)$", limpia)
        if m:                                           # viñetas
            p = doc.add_paragraph(style="List Bullet")
            _texto_con_negritas(p, m.group(1))
            i += 1
            continue
        m = re.match(r"^(\d+)[.)]\s+(.+)$", limpia)
        if m:                                           # listas numeradas
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Mm(6)
            p.paragraph_format.first_line_indent = Mm(-6)
            _texto_con_negritas(p, f"{m.group(1)}. {m.group(2)}")
            i += 1
            continue
        p = doc.add_paragraph()                         # párrafo normal
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        _texto_con_negritas(p, limpia)
        i += 1

    _insertar_graficos(doc, pendientes, imagenes, contador)
    if imagenes:                                        # gráficos cuya sección no apareció
        p = doc.add_paragraph()
        p.paragraph_format.keep_with_next = True
        p.paragraph_format.space_before = Pt(14)
        r = p.add_run("Gráficos del análisis")
        r.bold = True
        r.font.size = Pt(14)
        _insertar_graficos(doc, [k for k, _, _ in (graficos_informe or []) if k in imagenes], imagenes, contador)
    salida = io.BytesIO()
    doc.save(salida)
    return salida.getvalue()


@app.get("/")
def inicio():
    return {"servicio": "Asesor de Portafolios Inteligentes · seis métodos", "version": VERSION_SERVIDOR,
            "version_modelo": modelo.VERSION, "perfiles": list(modelo.PERFILES),
            "metodos": list(modelo.METODOS),
            "metodo_por_perfil": {p: d["metodo"] for p, d in modelo.PERFILES.items()},
            "rutas": ["/health", "/analizar", "/informe", "/descargar/{id}", "/descargar/{id}/word", "/docs"]}


@app.get("/health")
def salud():
    return {"estado": "ok", "version": VERSION_SERVIDOR, "version_modelo": modelo.VERSION,
            "sesiones": len(modelo.LOG)}


@app.post("/analizar")
def analizar(s: Solicitud):
    try:
        resultado = modelo.analizar(s.monto, s.perfil, s.empresa or "", s.perdida_maxima_usd, s.metodo)
        parametros = (s.monto, resultado["perfil"], s.perdida_maxima_usd, resultado["metodo"])
        ANALISIS[_clave_empresa(s.empresa)] = parametros
        ANALISIS[""] = parametros                        # el último, por si el informe no trae empresa
        return resultado
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/informe")
def guardar_informe(i: Informe, request: Request):
    if len(INFORMES) >= MAX_INFORMES:                 # descarta el más antiguo
        INFORMES.pop(next(iter(INFORMES)))
    clave = uuid.uuid4().hex[:12]
    nombre = _nombre_archivo(i.empresa or "")
    INFORMES[clave] = (nombre, i.contenido.strip() + "\n",
                       ANALISIS.get(_clave_empresa(i.empresa)) or _parametros_del_texto(i.contenido)
                       or ANALISIS.get(""))
    enlace = f"{_direccion_publica(request)}/descargar/{clave}"
    enlace_word = f"{enlace}/word"
    return {"enlace_descarga": enlace, "enlace_word": enlace_word, "archivo": nombre,
            "archivo_word": nombre[:-3] + ".docx",
            "mensaje": (f"Informe guardado. Descarga el informe en formato .md: {enlace} · "
                        f"Descarga el informe en Word: {enlace_word}")}


@app.get("/descargar/{clave}")
def descargar(clave: str):
    if clave not in INFORMES:
        raise HTTPException(status_code=404,
                            detail="El informe ya no está disponible. Pide al agente que lo vuelva a guardar.")
    nombre, texto = INFORMES[clave][:2]
    return Response(content=texto.encode("utf-8"), media_type="text/markdown; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{nombre}"'})


@app.get("/descargar/{clave}/word")
def descargar_word(clave: str):
    if clave not in INFORMES:
        raise HTTPException(status_code=404,
                            detail="El informe ya no está disponible. Pide al agente que lo vuelva a guardar.")
    nombre, texto, parametros = INFORMES[clave]
    if clave not in IMAGENES:
        try:
            IMAGENES[clave] = graficos.graficos(*parametros) if parametros else []
        except Exception:                               # sin gráficos, pero el Word igual se entrega
            IMAGENES[clave] = []
        if len(IMAGENES) > 50:
            IMAGENES.pop(next(iter(IMAGENES)))
    return Response(content=_a_word(texto, IMAGENES[clave]),
                    media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    headers={"Content-Disposition": f'attachment; filename="{nombre[:-3]}.docx"'})
