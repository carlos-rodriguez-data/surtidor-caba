"""
Genera un tablero web (un único archivo HTML) con los precios de combustibles de CABA.

Uso:
    python exportar_powerbi.py --sin-historico   # primero, actualizar los datos
    python generar_tablero.py

Lee los CSV de data/powerbi/, calcula los resúmenes y los inserta en la
plantilla src/plantilla_tablero.html. El resultado queda en
reports/tablero_combustibles.html y se abre con cualquier navegador.
"""

import json
from pathlib import Path

import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
DIR_POWERBI = BASE_DIR / "data" / "powerbi"
PLANTILLA = Path(__file__).resolve().parent / "plantilla_tablero.html"
SALIDA = BASE_DIR / "reports" / "tablero_combustibles.html"
# Segunda version: mismo contenido con el estilo de la skill design-taste-frontend
PLANTILLA_V2 = Path(__file__).resolve().parent / "plantilla_tablero_v2.html"
SALIDA_V2 = BASE_DIR / "reports" / "tablero_combustibles_v2.html"

# El GNC se vende por metro cúbico; el resto por litro
UNIDADES = {"GNC": "m³"}


def leer(nombre: str, **kwargs) -> pd.DataFrame:
    return pd.read_csv(DIR_POWERBI / nombre, encoding="utf-8-sig", **kwargs)


def redondear(x, dec=0):
    return None if pd.isna(x) else round(float(x), dec)


def armar_datos() -> dict:
    """Lee los CSV exportados y arma los resúmenes que usan el tablero y el sitio."""
    vig = leer("precios_vigentes.csv", parse_dates=["fecha_vigencia"])
    hist = leer("precios_historicos.csv", parse_dates=["periodo"])
    est = leer("estaciones.csv")
    prod = leer("productos.csv").sort_values("orden")

    # Solo horario diurno: el nocturno casi siempre repite el precio
    vig = vig[vig["horario"] == "Diurno"].merge(est, on="id_estacion")
    hist = hist[hist["horario"] == "Diurno"]
    validos = vig[vig["estado"] == "Válido"]

    datos = {
        "fecha": str(vig["fecha_extraccion"].max()),
        "productos": [
            {"id": int(r.id_producto), "nombre": r.producto_corto,
             "unidad": UNIDADES.get(r.producto_corto, "litro")}
            for r in prod.itertuples()
        ],
        "vigentes": {},
        "historico": {},
        "anual": {},
        "calidad": {},
    }

    # Estaciones con algún precio válido (para el mapa y el ranking)
    ids_validos = set(validos["id_estacion"])
    datos["estaciones"] = {
        int(r.id_estacion): [r.empresa, r.direccion, r.bandera,
                             redondear(r.latitud, 5), redondear(r.longitud, 5)]
        for r in est[est["id_estacion"].isin(ids_validos)].itertuples()
        if pd.notna(r.latitud)
    }

    for pid in prod["id_producto"]:
        clave = str(int(pid))
        v = validos[validos["id_producto"] == pid]
        banderas = (
            v.groupby("bandera")["precio"]
            .agg(["mean", "min", "max", "count"])
            .sort_values("mean")
        )
        datos["vigentes"][clave] = {
            "mediana": redondear(v["precio"].median()),
            "min": redondear(v["precio"].min()),
            "max": redondear(v["precio"].max()),
            "estaciones": int(v["id_estacion"].nunique()),
            "banderas": [
                [b, redondear(r["mean"]), redondear(r["min"]), redondear(r["max"]), int(r["count"])]
                for b, r in banderas.iterrows()
            ],
            "precios": [
                [int(i), redondear(p, 2)]
                for i, p in v.groupby("id_estacion")["precio"].mean().items()
            ],
        }

        # Mediana mensual
        h = hist[hist["id_producto"] == pid]
        mensual = h.groupby("periodo")["precio"].agg(["median", "count"])
        datos["historico"][clave] = [
            [p.strftime("%Y-%m"), redondear(r["median"], 2), int(r["count"])]
            for p, r in mensual.iterrows()
        ]

        # Variación del precio mediano de cada año respecto del anterior
        anual = h.groupby(h["periodo"].dt.year)["precio"].median()
        ultimo_anio = int(h["periodo"].max().year)
        ultimo_mes = int(h.loc[h["periodo"].dt.year == ultimo_anio, "periodo"].max().month)
        datos["anual"][clave] = [
            [int(a), redondear(var * 100, 1), int(a) == ultimo_anio and ultimo_mes < 12]
            for a, var in anual.pct_change().dropna().items()
        ]

        # Cuántas estaciones de cada bandera tienen el precio actualizado
        todas = vig[vig["id_producto"] == pid]
        cal = todas.groupby(["bandera", "estado"])["id_estacion"].nunique().unstack(fill_value=0)
        datos["calidad"][clave] = [
            [b, int(r.get("Válido", 0)), int(r.get("Descartado", 0))]
            for b, r in cal.iterrows()
        ]
    return datos


def main() -> None:
    datos = armar_datos()
    json_datos = json.dumps(datos, ensure_ascii=False, separators=(",", ":"))
    for plantilla, salida in ((PLANTILLA, SALIDA), (PLANTILLA_V2, SALIDA_V2)):
        html = plantilla.read_text(encoding="utf-8").replace("/*__DATOS__*/null", json_datos)
        salida.parent.mkdir(parents=True, exist_ok=True)
        salida.write_text(html, encoding="utf-8")
        print(f"Tablero generado: {salida} ({len(html) / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
