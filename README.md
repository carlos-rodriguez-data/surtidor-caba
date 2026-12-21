# Surtidor CABA: precios de combustibles en la Ciudad de Buenos Aires

Análisis de los precios de nafta, gasoil y GNC en las estaciones de servicio de la Ciudad de Buenos Aires: cuánto cuestan hoy, qué bandera es más barata, dónde cargar y cómo evolucionaron desde 2017. Es un proyecto personal de análisis de datos con el circuito completo: extracción por API, limpieza en Python, dashboard en Power BI y un tablero web.

## Vistazo

**Tablero web: estaciones ordenadas por precio, detalle y ubicación**

![Tablero web: estaciones ordenadas por precio, detalle y ubicación](documentacion/imagenes/tablero_web.png)

**Evolución del precio de la nafta súper y aumento por año**

![Evolución del precio de la nafta súper y aumento por año](documentacion/imagenes/evolucion_precios.png)

## Qué responde

- ¿Cuánto cuesta hoy cada combustible en la ciudad, y cuál es la estación más barata?
- ¿Qué bandera (YPF, Shell, Axion, Puma) es más barata para cada combustible?
- ¿Cómo evolucionó el precio mes a mes desde 2017, y cuánto subió cada año?
- ¿Cuántas estaciones informan sus precios al día?

## Resultados principales

Datos al 18 de noviembre de 2026.

- **Precios de hoy (mediana de la ciudad):** nafta súper $ 2.189 por litro, nafta premium $ 2.489, gasoil común $ 2.379, gasoil premium $ 2.679 y GNC $ 694 por m³.
- **Bandera más barata:** YPF tiene el promedio más bajo en las naftas y los gasoils (súper $ 2.067, contra $ 2.202 de Shell), aunque con solo dos estaciones con precio al día. En GNC la más barata es Puma ($ 668).
- **Evolución:** la mediana de la nafta súper pasó de $ 18,45 en enero de 2017 a $ 2.189 en octubre de 2026. El salto más grande fue en 2024, cuando la mediana del año subió 362 % respecto de 2023; en 2025 subió 32 %.
- **Estaciones al día:** de las 298 estaciones de CABA del padrón, solo 60 tienen precio actualizado de nafta súper en los últimos 90 días. El 69 % de los precios publicados (1.123 de 1.630) están desactualizados.

## Fuentes de datos

| Dato | Fuente | Cómo se obtiene |
| --- | --- | --- |
| Precios vigentes por estación, producto y horario | Secretaría de Energía, [Precios en surtidor, Resolución 314/2016](http://datos.energia.gob.ar/dataset/precios-en-surtidor) (recurso "Precios vigentes", actualización diaria) | Scripts `extraer_combustibles_caba.py` y `exportar_powerbi.py`, por la API CKAN del portal |
| Precios históricos mensuales por estación, desde 2017 | El mismo dataset (recurso "Precios históricos", unos 780 MB para todo el país) | Script `exportar_powerbi.py` |

Las estaciones están obligadas a informar sus precios a la Secretaría de Energía. Los datos no piden registro ni clave.

## Estructura del proyecto

```
nafta-pipeline/
├── data/                # datos descargados y procesados (no se suben a Git)
│   ├── raw/             # precios vigentes de CABA, tal cual vienen
│   ├── processed/       # resumen por producto y bandera, y precios descartados
│   └── powerbi/         # las cuatro tablas para Power BI
├── src/
│   ├── extraer_combustibles_caba.py
│   ├── exportar_powerbi.py
│   ├── generar_tablero.py
│   ├── plantilla_tablero.html
│   └── plantilla_tablero_v2.html
├── reports/
│   ├── tablero_combustibles.html      # tablero web
│   ├── tablero_combustibles_v2.html   # tablero web, versión con formato de aplicación
│   └── precios_combustibles_caba.pbix # informe de Power BI (no se sube a Git)
├── documentacion/
│   └── power_bi.md      # guía para armar el informe de Power BI
└── requirements.txt
```

## Cómo reproducirlo

1. Crear y activar el entorno virtual e instalar las dependencias:
   ```
   python -m venv venv
   .\venv\Scripts\activate
   pip install -r requirements.txt
   ```
2. Con acceso a internet, exportar los datos para Power BI:
   ```
   cd src
   python exportar_powerbi.py
   ```
   La primera vez baja el histórico completo (unos 780 MB, un minuto aproximadamente) y genera las cuatro tablas en `data/powerbi/`. Para actualizar solo los precios del día, sin volver a bajar el histórico:
   ```
   python exportar_powerbi.py --sin-historico
   ```
   El histórico se publica una vez por mes, así que alcanza con bajarlo completo una vez al mes.
3. Generar los dos tableros web en `reports/`:
   ```
   python generar_tablero.py
   ```
   Son archivos HTML que se abren con cualquier navegador.
4. Abrir el informe de Power BI y actualizar los datos. La guía para armarlo desde cero está en [documentacion/power_bi.md](documentacion/power_bi.md).

Para ver solo un resumen rápido en la terminal, sin Power BI: `python extraer_combustibles_caba.py`.

## Decisiones y correcciones sobre los datos

- **Precios congelados.** Muchas estaciones dejan de informar y su último precio queda publicado como vigente: hay registros de 2017 con nafta a $ 20. Se descartan los precios con más de 90 días sin actualizar (opción `--dias`). Por eso algunas banderas aparecen con pocas estaciones; por ejemplo, las de bandera blanca no actualizan nafta ni gasoil desde agosto de 2025.
- **Errores de carga.** Entre los precios recientes, se descartan los que se alejan más de 1,5 veces de la mediana del mismo producto y horario (opción `--factor`).
- **Precios descartados a la vista.** Los descartados no se borran: quedan en `precios_vigentes.csv` con `estado = Descartado` y el motivo, para poder revisarlos.
- **Horario diurno.** Los resúmenes usan el precio diurno; el nocturno casi siempre repite el mismo valor y duplicaría los conteos.
- **Mediana y no promedio.** El precio de la ciudad y la evolución mensual usan la mediana: una estación que carga mal un precio mueve el promedio y casi no mueve la mediana.
- **Histórico limpio.** Se quitan los años mal cargados (hay registros con año 1, 25, 2044 o 6202) y, si una estación informó varias veces en un mes, queda el último precio del mes.
- **Unidades.** El GNC se vende por m³ y el resto por litro.

## Dashboard de Power BI y tableros web

El informe de Power BI tiene tres páginas:

1. **Precios hoy:** segmentador de combustible, tarjetas con el precio mediano, el más barato, el más caro y las estaciones al día, barras por bandera y una matriz producto por bandera.
2. **Evolución:** línea de la mediana mensual desde 2017 (en escala logarítmica, para ver el ritmo de aumento), tarjetas con la variación mensual e interanual, y columnas con el aumento de cada año.
3. **Mapa de estaciones:** cada estación ubicada por sus coordenadas, con el precio, y una tabla de las más baratas.

Los tableros web muestran la misma información en una sola página, sin necesidad de Power BI, y suman cuántas estaciones de cada bandera tienen el precio al día. La segunda versión se organiza como una aplicación: los combustibles a la izquierda, la lista de estaciones con un buscador en el medio y, a la derecha, el detalle de la estación elegida con los precios de sus otros combustibles.

El archivo `.pbix` no se sube al repositorio.

## Limitaciones

- **Depende de que las estaciones informen.** Solo una de cada tres estaciones tiene precio al día; el resto queda afuera. Los resultados por bandera con pocas estaciones (como YPF, con dos) son poco representativos.
- **Precios nominales.** Los valores están en pesos de cada momento, sin ajustar por inflación.
- **El histórico registra cambios, no días.** Un mes refleja solo las estaciones que actualizaron su precio en ese mes.
- **Sin mapa de fondo.** El mapa del tablero web ubica las estaciones por sus coordenadas, sin calles de fondo.
- **2026 parcial.** El aumento de 2026 compara el precio mediano de enero a octubre contra el de todo 2025.
