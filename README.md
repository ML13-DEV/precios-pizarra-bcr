# Precios pizarra y dólar BNA: actualización automática

Baja los precios pizarra de Rosario (Cámara Arbitral de Cereales, BCR) y el dólar divisa compra del BNA (API pública que usa la página de cotizaciones de Errepar). Con eso arma la serie semanal en USD/t de soja, maíz, trigo y girasol, y los tres CSV que lee la página Precios y riesgo del panel ABRAS.

No hace falta descargar nada a mano. Lo corre una tarea programada todos los lunes, que sube el resultado al Drive.

## Archivos

| Archivo | Qué es |
|---|---|
| `actualizar_precios_auto.py` | Baja los datos, arma la serie y corre el análisis |
| `analisis_series_precios.py` | Arma los CSV del panel (el mismo script de siempre) |
| `base_semanal_hasta_2026-05-31.csv` | Historia semanal en USD/t hasta el 31/05/2026. No se vuelve a bajar |
| `base_composicion_hasta_2026-05-31.csv` | Para cada semana de la base y cada grano, cuántos días fueron pizarra, estimativo o repetidos |
| `control_precios_mayo_2026.csv`, `control_dolar_mayo_2026.csv` | Mayo de 2026 tal como estaba. Si la fuente cambia esos valores, el script frena |

## Uso

```
pip install pandas numpy requests statsmodels
python actualizar_precios_auto.py salida
```

Tarda unos 5 minutos: la BCR muestra 10 días por página.

Se sube al panel lo que queda en `salida/`:

- `precios_semanales.csv`, `precios_resumen.csv` y `precios_estacionalidad.csv`: los tres CSV que lee el panel, con las mismas columnas que antes;
- `precios_composicion_semanal.csv`: por cultivo y semana desde 2002, cuántos días tuvieron precio pizarra, cuántos estimativo y cuántos repitieron el anterior;
- `resumen_corrida.json`: último dato de cada cultivo, avisos y log. Si `ok` es false, no se sube nada.

`salida/datos/` tiene las series diarias y semanales intermedias.

## Método

Es el mismo de `update_precios.py`:

- precio en USD = pizarra (ARS/t) / divisa compra BNA de ese día (o del día anterior, si ese día no hay);
- días S/C: el último precio anterior;
- semana: promedio de los días con mercado, con semanas que cierran el domingo.

Hay dos diferencias con `update_precios.py`:

- **Días sin pizarra (S/C):** en los cuatro granos se usa el precio estimativo de la Cámara. Si tampoco hay estimativo, el último precio. Repetir el último pizarra en pesos mientras sube el dólar hace caer el precio en USD sin que se mueva el mercado. Por ejemplo, el trigo de septiembre a noviembre de 2022 bajaba de 300 a 260 USD/t repitiendo, mientras el estimativo y Chicago estaban en unos 350.
- **Dólar del día de la corrida:** no se usa, porque no es definitivo hasta el cierre.

## Auditoría de la historia (14/12/2026)

La base venía de los Excel descargados a mano. Se comparó día por día con la BCR desde el 02/01/2002 (5.946 días por grano):

- **Pizarra:** en los cuatro granos coincide todos los días, salvo dos errores. El 02 y el 03/01/2024, el girasol tenía 743.250 ARS/t, cuando la BCR no publicó precio (por eso la semana del 07/01/2024 daba 619,76 USD/t). Y los primeros días de enero de 2002 estaban completados con un precio que la BCR marca S/C.
- **Días sin pizarra:** los Excel repetían el último pizarra. Ahora la base usa el estimativo: girasol 2.957 días, trigo 1.699, maíz 1.149 y soja 581. Quedan repetidos los días sin pizarra ni estimativo: girasol 381, trigo 501, maíz 100 y soja 80.

Semanas que cambiaron desde 2015, de 596: girasol 416, trigo 154, soja 98 y maíz 65. Más de un tercio de los cambios de soja, maíz y trigo caen entre septiembre de 2022 y enero de 2024, el período con dólar soja y devaluaciones, que el panel ya marca como distorsión cambiaria.

Se probó también completar con los futuros de Chicago (relación pizarra/Chicago interpolada entre los días con pizarra). Se descartó por tres motivos: para las semanas recientes no hay pizarra posterior con la que interpolar, los datos de investing.com no se pueden publicar ni bajar solos, y después del dólar soja arrastra el precio inflado.

## Controles

El script frena con código 1, sin escribir los CSV del panel, si:

- no puede leer alguna fuente (después de 3 intentos);
- la BCR cambió el formato de la tabla o un precio viene en un formato desconocido;
- mayo de 2026 no coincide con los archivos de control;
- hay días de mercado sin dólar;
- el precio actual queda fuera del rango de riesgo a 30 días.

Deja avisos, sin frenar, si:

- el último precio de un cultivo tiene más de una semana;
- un cultivo pasa más de tres semanas sin pizarra;
- el último dólar tiene más de 5 días.
