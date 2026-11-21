"""
Extrae los precios vigentes de combustibles en Capital Federal (CABA)
desde el portal de datos abiertos de la Secretaría de Energía:
https://datos.energia.gob.ar/dataset/precios-en-surtidor  (Resolución 314/2016)

Uso:
    python extraer_combustibles_caba.py

Genera:
    data/raw/precios_surtidor_caba_<fecha>.csv      -> registros de CABA tal cual vienen
    data/processed/resumen_caba_<fecha>.csv         -> precio promedio/mín/máx por producto y bandera
    data/processed/descartados_caba_<fecha>.csv     -> registros excluidos del resumen y el motivo

Opciones del filtro de valores raros:
    --dias 90       descarta precios sin actualizar hace más de N días
    --factor 1.5    descarta precios fuera de [mediana / 1.5, mediana * 1.5]

Para exportar a Power BI (incluye el histórico mensual) usar exportar_powerbi.py.
"""

import argparse
import io
import tempfile
from datetime import date
from pathlib import Path

import pandas as pd
import requests

# API CKAN del portal datos.energia.gob.ar
CKAN_API = "http://datos.energia.gob.ar/api/3/action/package_show"
DATASET_ID = "1c181390-5045-475e-94dc-410429be4b17"
RECURSO_VIGENTES = "80ac25de-a44a-4445-9215-090cf55cfda5"
RECURSO_HISTORICOS = "f8dda0d5-2a9f-4d34-b79b-4e63de3995df"

PROVINCIA = "CAPITAL FEDERAL"
BASE_DIR = Path(__file__).resolve().parent.parent
DIR_RAW = BASE_DIR / "data" / "raw"
DIR_PROCESSED = BASE_DIR / "data" / "processed"

HEADERS = {"User-Agent": "Mozilla/5.0 (nafta-pipeline)"}

# El histórico arranca de forma consistente en 2017; antes hay muy pocos registros
ANIO_INICIO_HISTORICO = 2017


def obtener_url_recurso(resource_id: str) -> str:
    """Consulta la API CKAN para obtener la URL de descarga actual del recurso."""
    resp = requests.get(CKAN_API, params={"id": DATASET_ID}, headers=HEADERS, timeout=30)
    resp.raise_for_status()
    for recurso in resp.json()["result"]["resources"]:
        if recurso["id"] == resource_id:
            return recurso["url"]
    raise ValueError(f"No se encontró el recurso {resource_id} en el dataset")


def descargar_csv(url: str) -> pd.DataFrame:
    """Descarga el CSV completo (todo el país) y lo carga en un DataFrame."""
    print(f"Descargando {url} ...")
    resp = requests.get(url, headers=HEADERS, timeout=300)
    resp.raise_for_status()
    # El archivo viene en UTF-8 con BOM
    return pd.read_csv(io.BytesIO(resp.content), encoding="utf-8-sig", low_memory=False)


def descargar_csv_grande_caba(url: str) -> pd.DataFrame:
    """Para archivos muy grandes (el histórico pesa ~780 MB): descarga a un
    archivo temporal por partes y lee en bloques quedándose solo con CABA."""
    print(f"Descargando {url} (archivo grande, puede tardar varios minutos) ...")
    with tempfile.TemporaryDirectory() as tmp:
        destino = Path(tmp) / "historico.csv"
        with requests.get(url, headers=HEADERS, stream=True, timeout=600) as resp:
            resp.raise_for_status()
            with open(destino, "wb") as f:
                for parte in resp.iter_content(chunk_size=1024 * 1024):
                    f.write(parte)
        bloques = pd.read_csv(destino, encoding="utf-8-sig", chunksize=200_000, low_memory=False)
        return pd.concat(
            b[b["provincia"].str.strip().str.upper() == PROVINCIA] for b in bloques
        ).reset_index(drop=True)


def filtrar_caba(df: pd.DataFrame, formato_fecha: str | None = None) -> pd.DataFrame:
    """Se queda solo con Capital Federal y limpia tipos de datos.
    `formato_fecha`: el histórico usa dd/mm/aaaa hh:mm, el vigente usa formato ISO."""
    caba = df[df["provincia"].str.strip().str.upper() == PROVINCIA].copy()
    caba = caba.drop(columns=["geojson"], errors="ignore")
    caba["precio"] = pd.to_numeric(caba["precio"], errors="coerce")
    caba["fecha_vigencia"] = pd.to_datetime(caba["fecha_vigencia"], format=formato_fecha, errors="coerce")
    # Descarta precios inválidos (0 o vacíos)
    caba = caba[caba["precio"] > 0]
    return caba.reset_index(drop=True)


def marcar_desvios(df: pd.DataFrame, claves: list[str], factor: float,
                   base: pd.Series | None = None) -> pd.Series:
    """True para los precios por debajo de mediana / factor o por encima de
    mediana * factor, comparando dentro de cada grupo de `claves`.
    `base`: máscara de filas que se usan para calcular la mediana (por defecto todas)."""
    referencia = df if base is None else df[base]
    mediana = referencia.groupby(claves)["precio"].median()
    med = pd.Series(df.set_index(claves).index.map(mediana), index=df.index, dtype="float64")
    ratio = df["precio"] / med
    return (ratio < 1 / factor) | (ratio > factor)


def marcar_valores_raros(caba: pd.DataFrame, dias_max: int, factor: float) -> pd.DataFrame:
    """Agrega la columna `motivo_descarte` (vacía si el precio es válido).

    1. Antigüedad: muchas estaciones dejan de informar y su último precio
       queda congelado (hay registros de 2017 con nafta a $20). Se descartan
       los precios con fecha de vigencia de hace más de `dias_max` días.
    2. Desvío: entre los precios recientes, se descartan los que estén por debajo
       de mediana / factor o por encima de mediana * factor, comparando contra
       el mismo producto y horario (errores de carga).
    """
    df = caba.copy()
    df["motivo_descarte"] = pd.NA

    limite = pd.Timestamp.now().normalize() - pd.Timedelta(days=dias_max)
    viejo = df["fecha_vigencia"].isna() | (df["fecha_vigencia"] < limite)
    df.loc[viejo, "motivo_descarte"] = f"precio sin actualizar hace más de {dias_max} días"

    desvio = ~viejo & marcar_desvios(df, ["producto", "tipohorario"], factor, base=~viejo)
    df.loc[desvio, "motivo_descarte"] = f"precio fuera de rango (x{factor} de la mediana)"
    return df


def filtrar_valores_raros(
    caba: pd.DataFrame, dias_max: int, factor: float
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Separa los precios válidos de los raros. Devuelve (válidos, descartados)."""
    df = marcar_valores_raros(caba, dias_max, factor)
    descartados = df[df["motivo_descarte"].notna()].reset_index(drop=True)
    validos = df[df["motivo_descarte"].isna()].drop(columns="motivo_descarte")
    return validos.reset_index(drop=True), descartados


def limpiar_historico(hist: pd.DataFrame, factor: float) -> pd.DataFrame:
    """Deja un precio por estación, producto, horario y mes (el último informado
    en ese mes) y descarta años mal cargados y precios fuera de rango."""
    df = filtrar_caba(hist, formato_fecha="%d/%m/%Y %H:%M")
    df["anio"] = pd.to_numeric(df["anio"], errors="coerce")
    df["mes"] = pd.to_numeric(df["mes"], errors="coerce")
    hoy = pd.Timestamp.now()
    df = df[df["anio"].between(ANIO_INICIO_HISTORICO, hoy.year) & df["mes"].between(1, 12)]
    df["periodo"] = pd.to_datetime(
        dict(year=df["anio"].astype(int), month=df["mes"].astype(int), day=1)
    )
    df = df[df["periodo"] <= hoy]

    # Si una estación actualizó varias veces en el mes, queda la última
    df = (
        df.sort_values("fecha_vigencia")
        .drop_duplicates(["idempresa", "idproducto", "idtipohorario", "periodo"], keep="last")
    )

    df = df[~marcar_desvios(df, ["periodo", "producto", "tipohorario"], factor)]
    return df.reset_index(drop=True)


def resumir(caba: pd.DataFrame) -> pd.DataFrame:
    """Precio promedio, mínimo y máximo por producto y bandera (horario diurno)."""
    diurno = caba[caba["tipohorario"] == "Diurno"]
    return (
        diurno.groupby(["producto", "empresabandera"])
        .agg(
            estaciones=("idempresa", "nunique"),
            precio_promedio=("precio", "mean"),
            precio_min=("precio", "min"),
            precio_max=("precio", "max"),
        )
        .round(2)
        .reset_index()
        .sort_values(["producto", "precio_promedio"])
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Precios de combustibles en CABA")
    parser.add_argument("--dias", type=int, default=90,
                        help="Antigüedad máxima del precio en días (default: 90)")
    parser.add_argument("--factor", type=float, default=1.5,
                        help="Desvío máximo tolerado respecto de la mediana (default: 1.5)")
    args = parser.parse_args()

    DIR_RAW.mkdir(parents=True, exist_ok=True)
    DIR_PROCESSED.mkdir(parents=True, exist_ok=True)
    hoy = date.today().isoformat()

    df = descargar_csv(obtener_url_recurso(RECURSO_VIGENTES))
    caba = filtrar_caba(df)
    archivo_raw = DIR_RAW / f"precios_surtidor_caba_{hoy}.csv"
    caba.to_csv(archivo_raw, index=False, encoding="utf-8-sig")
    print(f"{len(caba)} registros de CABA guardados en {archivo_raw}")

    validos, descartados = filtrar_valores_raros(caba, args.dias, args.factor)
    archivo_desc = DIR_PROCESSED / f"descartados_caba_{hoy}.csv"
    descartados.to_csv(archivo_desc, index=False, encoding="utf-8-sig")
    print(f"{len(validos)} registros válidos, {len(descartados)} descartados "
          f"(detalle en {archivo_desc})")
    print(descartados["motivo_descarte"].value_counts().to_string(), "\n")

    resumen = resumir(validos)
    archivo_resumen = DIR_PROCESSED / f"resumen_caba_{hoy}.csv"
    resumen.to_csv(archivo_resumen, index=False, encoding="utf-8-sig")
    print(f"Resumen guardado en {archivo_resumen}\n")
    print(resumen.to_string(index=False))


if __name__ == "__main__":
    main()
