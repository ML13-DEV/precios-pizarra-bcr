# Precios pizarra y dólar BNA: actualización automática

Baja los precios pizarra de Rosario (Cámara Arbitral de Cereales, BCR) y el dólar divisa compra del BNA (API pública que usa la página de cotizaciones de Errepar). Con eso arma la serie semanal en USD/t de soja, maíz, trigo y girasol, y los tres CSV que lee la página Precios y riesgo del panel ABRAS.

No hace falta descargar nada a mano. Lo corre una tarea programada todos los lunes, que sube el resultado al Drive.

## Archivos

| Archivo | Qué es |
|---|---|
| `actualizar_precios_auto.py` | Baja los datos, arma la serie y corre el análisis |
| `analisis_series_precios.py` | Arma los CSV del panel (el mismo script de siempre) |
| `base_semanal_hasta_2026-05-31.csv` | Historia semanal en USD/t hasta el 31/05/2026. No se vuelve a bajar |
| `control_precios_mayo_2026.csv`, `control_dolar_mayo_2026.csv` | Mayo de 2026 tal como estaba. Si la fuente cambia esos valores, el script frena |

## Uso

```
pip install pandas numpy requests statsmodels
python actualizar_precios_auto.py salida
```

Tarda unos 4 minutos: la BCR muestra 10 días por página.

Se sube al panel lo que queda en `salida/`:

- `precios_semanales.csv`, `precios_resumen.csv` y `precios_estacionalidad.csv`: los tres CSV que lee el panel, con las mismas columnas que antes;
- `precios_composicion_semanal.csv`: por cultivo y semana, cuántos días tuvieron precio pizarra, cuántos estimativo y cuántos repitieron el anterior por S/C;
- `resumen_corrida.json`: último dato de cada cultivo, avisos y log. Si `ok` es false, no se sube nada.

`salida/datos/` tiene las series diarias y semanales intermedias.

## Método

Es el mismo de `update_precios.py`:

- precio en USD = pizarra (ARS/t) / divisa compra BNA de ese día (o del día anterior, si ese día no hay);
- días S/C: el último precio anterior;
- semana: promedio de los días con mercado, con semanas que cierran el domingo.

Hay dos diferencias con `update_precios.py`:

- **Girasol:** si no hay pizarra, se usa el precio estimativo de la Cámara. Desde junio de 2026, la BCR publicó pizarra de girasol solo 8 días (18/06, 02/07, 31/07, 10/08, 13/10, 04/12, 09/12 y 10/12). Antes, los demás días repetían el último pizarra: del 14/10 al 25/11 seguía el del 13/10 (unos 500 USD/t). Ahora usan el estimativo de cada día (474 USD/t la semana del 29/11).
- **Dólar del día de la corrida:** no se usa, porque no es definitivo hasta el cierre.

En soja, maíz y trigo, las semanas del 07/06 al 22/11/2026 dan exactamente lo mismo que la serie anterior.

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
