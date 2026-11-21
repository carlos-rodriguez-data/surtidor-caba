"""
Exporta los precios de combustibles de CABA en tablas listas para Power BI.

Uso:
    python exportar_powerbi.py                 # vigentes + histórico (la 1ª vez baja ~780 MB)
    python exportar_powerbi.py --sin-historico # solo actualiza los vigentes y reusa el histórico ya bajado

Genera en data/powerbi/ (siempre con el mismo nombre, para que Power BI
solo tenga que hacer "Actualizar"):
    precios_vigentes.csv    -> un precio por estación, producto y horario, con su estado (Válido / Descartado)
    precios_historicos.csv  -> un precio por estación, producto, horario y mes desde 2017
    estaciones.csv          -> datos de cada estación (bandera, dirección, coordenadas)
    productos.csv           -> nombre corto y orden de cada combustible

Formato: UTF-8, separador coma, decimales con punto y fechas aaaa-mm-dd.
"""

import argparse
from datetime import datetime

import pandas as pd

from extraer_combustibles_caba import (
    BASE_DIR,
    RECURSO_HISTORICOS,
    RECURSO_VIGENTES,
    descargar_csv,
    descargar_csv_grande_caba,
    filtrar_caba,
    limpiar_historico,
    marcar_valores_raros,
    obtener_url_recurso,
)

DIR_POWERBI = BASE_DIR / "data" / "powerbi"

# Nombre corto y orden de cada producto para los gráficos
PRODUCTOS = {
    "Nafta (súper) entre 92 y 95 Ron": ("Nafta Súper", 1),
    "Nafta (premium) de más de 95 Ron": ("Nafta Premium", 2),
    "Gas Oil Grado 2": ("Gasoil Común", 3),
    "Gas Oil Grado 3": ("Gasoil Premium", 4),
    "GNC": ("GNC", 5),
}

COLUMNAS_PRECIO = ["id_estacion", "id_producto", "horario", "precio", "fecha_vigencia"]


def renombrar(df: pd.DataFrame) -> pd.DataFrame:
    return df.rename(columns={
        "idempresa": "id_estacion",
        "idproducto": "id_producto",
        "tipohorario": "horario",
        "empresabandera": "bandera",
    })


def tabla_vigentes(caba: pd.DataFrame, dias: int, factor: float) -> pd.DataFrame:
    df = renombrar(marcar_valores_raros(caba, dias, factor))
    df["estado"] = df["motivo_descarte"].isna().map({True: "Válido", False: "Descartado"})
    df["dias_sin_actualizar"] = (pd.Timestamp.now() - df["fecha_vigencia"]).dt.days
    df["fecha_extraccion"] = pd.Timestamp.now().strftime("%Y-%m-%d")
    return df[COLUMNAS_PRECIO + ["dias_sin_actualizar", "estado", "motivo_descarte", "fecha_extraccion"]]


def tabla_historicos(hist: pd.DataFrame) -> pd.DataFrame:
    df = renombrar(hist).sort_values(["periodo", "id_estacion", "id_producto"])
    df["periodo"] = df["periodo"].dt.strftime("%Y-%m-%d")
    return df[["periodo"] + COLUMNAS_PRECIO]


def tabla_estaciones(*fuentes: pd.DataFrame) -> pd.DataFrame:
    """Una fila por estación con sus datos más recientes."""
    cols = ["idempresa", "empresa", "direccion", "localidad", "empresabandera",
            "latitud", "longitud", "fecha_vigencia"]
    todas = pd.concat([f[[c for c in cols if c in f.columns]] for f in fuentes])
    est = (
        todas.sort_values("fecha_vigencia")
        .drop_duplicates("idempresa", keep="last")
        .drop(columns="fecha_vigencia")
    )
    est = renombrar(est)
    est["empresa"] = est["empresa"].str.strip()
    est["direccion"] = est["direccion"].str.strip()
    return est.sort_values("id_estacion").reset_index(drop=True)


def tabla_productos(*fuentes: pd.DataFrame) -> pd.DataFrame:
    prod = pd.concat([f[["idproducto", "producto"]] for f in fuentes]).drop_duplicates("idproducto")
    prod = renombrar(prod)
    prod["producto_corto"] = prod["producto"].map(lambda p: PRODUCTOS.get(p, (p, 99))[0])
    prod["orden"] = prod["producto"].map(lambda p: PRODUCTOS.get(p, (p, 99))[1])
    return prod.sort_values("orden").reset_index(drop=True)


def guardar(df: pd.DataFrame, nombre: str) -> None:
    ruta = DIR_POWERBI / nombre
    df.to_csv(ruta, index=False, encoding="utf-8-sig", date_format="%Y-%m-%d %H:%M:%S")
    print(f"  {nombre}: {len(df)} filas")


def main() -> None:
    parser = argparse.ArgumentParser(description="Exporta precios de CABA para Power BI")
    parser.add_argument("--sin-historico", action="store_true",
                        help="No vuelve a bajar el histórico; reusa data/powerbi/precios_historicos.csv")
    parser.add_argument("--dias", type=int, default=90,
                        help="Antigüedad máxima de un precio vigente para considerarlo válido (default: 90)")
    parser.add_argument("--factor", type=float, default=1.5,
                        help="Desvío máximo tolerado respecto de la mediana (default: 1.5)")
    args = parser.parse_args()
    DIR_POWERBI.mkdir(parents=True, exist_ok=True)
    archivo_hist = DIR_POWERBI / "precios_historicos.csv"

    caba = filtrar_caba(descargar_csv(obtener_url_recurso(RECURSO_VIGENTES)))

    hist = None
    if args.sin_historico and archivo_hist.exists():
        print(f"Reusando histórico existente: {archivo_hist}")
    else:
        hist = limpiar_historico(
            descargar_csv_grande_caba(obtener_url_recurso(RECURSO_HISTORICOS)), args.factor
        )

    print(f"\nExportando a {DIR_POWERBI}:")
    guardar(tabla_vigentes(caba, args.dias, args.factor), "precios_vigentes.csv")

    if hist is not None:
        guardar(tabla_historicos(hist), "precios_historicos.csv")
        estaciones = tabla_estaciones(hist, caba)
        productos = tabla_productos(hist, caba)
    else:
        # Sin histórico nuevo: se mantienen las estaciones ya exportadas y se
        # actualizan/agregan las que aparecen en los vigentes
        estaciones = tabla_estaciones(caba)
        archivo_est = DIR_POWERBI / "estaciones.csv"
        if archivo_est.exists():
            previas = pd.read_csv(archivo_est, encoding="utf-8-sig")
            previas = previas[~previas["id_estacion"].isin(estaciones["id_estacion"])]
            estaciones = pd.concat([previas, estaciones]).sort_values("id_estacion")
        productos = tabla_productos(caba)

    guardar(estaciones, "estaciones.csv")
    guardar(productos, "productos.csv")
    print(f"\nListo ({datetime.now():%Y-%m-%d %H:%M}). En Power BI: Inicio > Actualizar.")


if __name__ == "__main__":
    main()
