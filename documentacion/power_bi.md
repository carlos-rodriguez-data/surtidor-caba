# Informe de combustibles CABA en Power BI

Guía para armar el informe a partir de los CSV que genera `src/exportar_powerbi.py`.
Se hace una sola vez; después, para tener datos nuevos alcanza con correr el script y
apretar **Inicio > Actualizar** en Power BI.

## 1. Generar los datos

```
cd nafta-pipeline/src
python exportar_powerbi.py                  # primera vez (baja el histórico, ~1 minuto)
python exportar_powerbi.py --sin-historico  # actualizaciones diarias (solo precios vigentes)
```

El histórico se publica una vez por mes, así que alcanza con bajarlo completo una vez al mes.

Archivos en `data/powerbi/`:

| Archivo | Una fila por | Uso |
| --- | --- | --- |
| `precios_vigentes.csv` | estación + producto + horario | Precio actual. `estado` = Válido / Descartado |
| `precios_historicos.csv` | estación + producto + horario + mes | Evolución desde 2017 |
| `estaciones.csv` | estación | Bandera, dirección, coordenadas |
| `productos.csv` | combustible | Nombre corto y orden para los gráficos |

## 2. Cargar los datos (Power Query)

Los CSV usan punto decimal. Si se cargan con "Obtener datos > Texto/CSV" en una
configuración regional en español, Power BI lee `2189.5` como `21895`. Para evitarlo,
las consultas de abajo fijan la cultura `en-US`.

1. **Inicio > Transformar datos** para abrir Power Query.
2. **Inicio > Nuevo origen > Consulta en blanco**, abrir el **Editor avanzado**, pegar el
   código y renombrar la consulta con el nombre indicado. Repetir para cada una.

**`CarpetaDatos`** (parámetro, cambiar la ruta si el proyecto se mueve):

```m
"C:\ruta\a\nafta-pipeline\data\powerbi\" meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]
```

**`PreciosVigentes`**

```m
let
    Origen = Csv.Document(File.Contents(CarpetaDatos & "precios_vigentes.csv"), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),
    Encabezados = Table.PromoteHeaders(Origen, [PromoteAllScalars=true]),
    Tipos = Table.TransformColumnTypes(Encabezados, {
        {"id_estacion", Int64.Type}, {"id_producto", Int64.Type}, {"horario", type text},
        {"precio", type number}, {"fecha_vigencia", type datetime},
        {"dias_sin_actualizar", Int64.Type}, {"estado", type text},
        {"motivo_descarte", type text}, {"fecha_extraccion", type date}
    }, "en-US")
in
    Tipos
```

**`PreciosHistoricos`**

```m
let
    Origen = Csv.Document(File.Contents(CarpetaDatos & "precios_historicos.csv"), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),
    Encabezados = Table.PromoteHeaders(Origen, [PromoteAllScalars=true]),
    Tipos = Table.TransformColumnTypes(Encabezados, {
        {"periodo", type date}, {"id_estacion", Int64.Type}, {"id_producto", Int64.Type},
        {"horario", type text}, {"precio", type number}, {"fecha_vigencia", type datetime}
    }, "en-US")
in
    Tipos
```

**`Estaciones`**

```m
let
    Origen = Csv.Document(File.Contents(CarpetaDatos & "estaciones.csv"), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),
    Encabezados = Table.PromoteHeaders(Origen, [PromoteAllScalars=true]),
    Tipos = Table.TransformColumnTypes(Encabezados, {
        {"id_estacion", Int64.Type}, {"empresa", type text}, {"direccion", type text},
        {"localidad", type text}, {"bandera", type text},
        {"latitud", type number}, {"longitud", type number}
    }, "en-US")
in
    Tipos
```

**`Productos`**

```m
let
    Origen = Csv.Document(File.Contents(CarpetaDatos & "productos.csv"), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),
    Encabezados = Table.PromoteHeaders(Origen, [PromoteAllScalars=true]),
    Tipos = Table.TransformColumnTypes(Encabezados, {
        {"id_producto", Int64.Type}, {"producto", type text},
        {"producto_corto", type text}, {"orden", Int64.Type}
    }, "en-US")
in
    Tipos
```

3. **Cerrar y aplicar**.

## 3. Modelo

### Tabla calendario

**Modelado > Nueva tabla**:

```dax
Calendario =
ADDCOLUMNS (
    CALENDAR ( DATE ( 2017, 1, 1 ), TODAY () ),
    "Año", YEAR ( [Date] ),
    "Mes", MONTH ( [Date] ),
    "Mes Año", FORMAT ( [Date], "mmm yyyy" ),
    "AñoMes", YEAR ( [Date] ) * 100 + MONTH ( [Date] )
)
```

- Marcarla como tabla de fechas (**Herramientas de tabla > Marcar como tabla de fechas**, columna `Date`).
- Ordenar `Mes Año` por `AñoMes` (**Herramientas de columnas > Ordenar por columna**).
- Ordenar `Productos[producto_corto]` por `Productos[orden]`.

### Relaciones (vista de modelo, todas uno a varios)

| Desde (1) | Hacia (*) |
| --- | --- |
| `Productos[id_producto]` | `PreciosVigentes[id_producto]` |
| `Productos[id_producto]` | `PreciosHistoricos[id_producto]` |
| `Estaciones[id_estacion]` | `PreciosVigentes[id_estacion]` |
| `Estaciones[id_estacion]` | `PreciosHistoricos[id_estacion]` |
| `Calendario[Date]` | `PreciosHistoricos[periodo]` |

Power BI suele detectar solas las de `id_producto` e `id_estacion`; revisar que estén y
crear la del calendario a mano.

## 4. Medidas DAX

Conviene crear una tabla vacía para agruparlas (**Inicio > Escribir datos**, nombre `Medidas`)
y crear cada una con **Nueva medida**. Todas usan el horario diurno, porque el nocturno
casi siempre repite el mismo precio y duplicaría los conteos.

```dax
Precio Vigente Promedio =
CALCULATE (
    AVERAGE ( PreciosVigentes[precio] ),
    PreciosVigentes[estado] = "Válido",
    PreciosVigentes[horario] = "Diurno"
)

Precio Vigente Mediana =
CALCULATE (
    MEDIAN ( PreciosVigentes[precio] ),
    PreciosVigentes[estado] = "Válido",
    PreciosVigentes[horario] = "Diurno"
)

Precio Vigente Mínimo =
CALCULATE (
    MIN ( PreciosVigentes[precio] ),
    PreciosVigentes[estado] = "Válido",
    PreciosVigentes[horario] = "Diurno"
)

Precio Vigente Máximo =
CALCULATE (
    MAX ( PreciosVigentes[precio] ),
    PreciosVigentes[estado] = "Válido",
    PreciosVigentes[horario] = "Diurno"
)

Estaciones con Precio Válido =
CALCULATE (
    DISTINCTCOUNT ( PreciosVigentes[id_estacion] ),
    PreciosVigentes[estado] = "Válido"
)

% Precios Actualizados =
DIVIDE (
    CALCULATE ( COUNTROWS ( PreciosVigentes ), PreciosVigentes[estado] = "Válido" ),
    COUNTROWS ( PreciosVigentes )
)

Diferencia vs Promedio CABA =
[Precio Vigente Promedio]
    - CALCULATE ( [Precio Vigente Promedio], REMOVEFILTERS ( Estaciones ) )

Fecha de Datos =
MAX ( PreciosVigentes[fecha_extraccion] )

Precio Mensual =
CALCULATE (
    MEDIAN ( PreciosHistoricos[precio] ),
    PreciosHistoricos[horario] = "Diurno"
)

Precio Mes Anterior =
CALCULATE ( [Precio Mensual], DATEADD ( Calendario[Date], -1, MONTH ) )

Precio Hace 12 Meses =
CALCULATE ( [Precio Mensual], DATEADD ( Calendario[Date], -12, MONTH ) )

Variación Mensual % =
DIVIDE ( [Precio Mensual] - [Precio Mes Anterior], [Precio Mes Anterior] )

Variación Interanual % =
DIVIDE ( [Precio Mensual] - [Precio Hace 12 Meses], [Precio Hace 12 Meses] )
```

Formato: las medidas de precio como moneda (`$`, 0 decimales); las de `%` como porcentaje
con 1 decimal.

`Precio Mensual` usa la **mediana** de los precios informados en el mes: es más estable que
el promedio cuando pocas estaciones informan.

## 5. Páginas del informe

### Página 1: Precios hoy

- **Segmentación** por `Productos[producto_corto]` (estilo botones, selección única).
- **Tarjetas**: `Precio Vigente Mediana`, `Precio Vigente Mínimo`, `Precio Vigente Máximo`,
  `Estaciones con Precio Válido`, `Fecha de Datos`.
- **Gráfico de barras**: eje `Estaciones[bandera]`, valor `Precio Vigente Promedio`,
  ordenado de menor a mayor. Responde *¿qué bandera es más barata?*
- **Matriz**: filas `Productos[producto_corto]`, columnas `Estaciones[bandera]`,
  valores `Precio Vigente Promedio`. Formato condicional con escala de colores.

### Página 2: Evolución

- **Gráfico de líneas**: eje `Calendario[Date]` (jerarquía Año > Mes), valor `Precio Mensual`,
  leyenda `Productos[producto_corto]`.
- **Segmentación** de `Calendario[Año]` (estilo "entre", para elegir el rango).
- **Tarjetas** para el último mes: `Variación Mensual %` y `Variación Interanual %`
  (con filtro de nivel visual en `Calendario[Date]` = último mes disponible, o una
  segmentación de mes).
- **Gráfico de columnas**: eje `Calendario[Año]`, valor `Variación Interanual %` de diciembre
  de cada año. Muestra cuánto aumentó el combustible año a año.

> Los precios están en pesos corrientes (sin ajustar por inflación).

### Página 3: Mapa de estaciones

Requiere habilitar los mapas: **Archivo > Opciones y configuración > Opciones > Seguridad >
Usar elementos visuales de Mapa y Mapa coroplético**.

- **Mapa** (o Azure Maps): latitud `Estaciones[latitud]`, longitud `Estaciones[longitud]`,
  tamaño de burbuja `Precio Vigente Promedio`, leyenda `Estaciones[bandera]`.
  Información sobre herramientas: `empresa`, `direccion`, `Diferencia vs Promedio CABA`.
- **Segmentación** por producto (sincronizada con la página 1:
  **Ver > Sincronizar segmentaciones**).
- **Tabla**: `empresa`, `direccion`, `bandera`, `Precio Vigente Promedio`,
  `Diferencia vs Promedio CABA`, ordenada por precio. Sirve como "dónde cargar más barato".

### Página 4: Calidad de datos

- **Gráfico de anillo**: leyenda `PreciosVigentes[estado]`, valor recuento de filas.
- **Tarjeta**: `% Precios Actualizados`.
- **Gráfico de barras**: eje `Estaciones[bandera]`, valor recuento de `estado = Válido` vs
  `Descartado` (barras apiladas). Muestra qué banderas tienen menos estaciones actualizadas.
- **Tabla**: `empresa`, `direccion`, `producto_corto`, `precio`, `fecha_vigencia`,
  `dias_sin_actualizar`, `motivo_descarte`, filtrada en `estado = Descartado`.

Esta página explica por qué algunas banderas tienen pocas estaciones en la página 1:
muchas estaciones dejan de informar a la Secretaría de Energía y su último precio queda
congelado. Por eso se descartan los precios con más de 90 días sin actualizar.

## 6. Actualización automática (opcional)

Power BI Desktop no se actualiza solo, pero se puede programar el script con el
**Programador de tareas** de Windows (acción: iniciar `python.exe` con argumento
`exportar_powerbi.py --sin-historico` y carpeta de inicio `nafta-pipeline\src`).
Al abrir el `.pbix`, **Actualizar** toma los datos del día.
