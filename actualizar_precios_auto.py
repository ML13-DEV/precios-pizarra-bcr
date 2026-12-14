"""Actualiza los precios pizarra (BCR) y el dólar divisa compra (BNA) sin descargar nada a mano.

Fuentes:
- Dólar divisa compra BNA: API pública que usa la página de Errepar
  (https://api.errepar.com/syserrepar/apidolar/api/CotizacionesBNAII/byDates).
- Precios pizarra Rosario: consulta de la Cámara Arbitral de Cereales de la BCR
  (https://www.cac.bcr.com.ar/es/precios-de-pizarra/consultas), leída como tabla HTML.

Método (el mismo de update_precios.py):
- diario: precio en USD = precio pizarra (ARS/t) / divisa compra del día;
- días sin cotización (S/C): último precio anterior;
- si no hay pizarra, se usa el precio estimativo de la Cámara; si tampoco hay, el último precio (los cuatro granos);
- semanal: promedio de los días de cada semana, semanas que cierran el domingo.

La historia semanal hasta el 31/05/2026 está en base_semanal_hasta_2026-05-31.csv, y la composición de cada semana
(días con pizarra, estimativo o repetidos) en base_composicion_hasta_2026-05-31.csv. No se vuelven a bajar. Las dos se
armaron con la historia diaria completa de la BCR desde 2002 (auditada el 14/12/2026 contra los Excel: soja, maíz y trigo
coinciden día por día en la pizarra; los cuatro granos se rearmaron con la regla del estimativo).
Desde el 01/06/2026 todo se baja de nuevo en cada corrida. Mayo de 2026 se baja también y se compara con
los archivos de control: si la fuente cambió algún valor viejo, el script frena sin escribir nada.

Uso: python actualizar_precios_auto.py <carpeta de salida>
Sale con código 1 si algo no cierra. En ese caso no hay que subir nada.
"""
import json
import re
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import requests

AQUI = Path(__file__).resolve().parent
OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)
DATOS = OUT / 'datos'
DATOS.mkdir(exist_ok=True)

CORTE = pd.Timestamp('2026-05-31')          # último domingo de la base
CONTROL_DESDE = pd.Timestamp('2026-05-01')  # mes que se baja de nuevo para controlar
HOY = pd.Timestamp(date.today())
CULTIVOS = {'girasol': 9, 'maiz': 3, 'soja': 13, 'trigo': 8}  # código de producto en la BCR
CON_ESTIMATIVO = set(CULTIVOS)  # si no hay pizarra, estimativo de la Cámara (los cuatro granos desde el 14/12/2026)

API_BNA = 'https://api.errepar.com/syserrepar/apidolar/api/CotizacionesBNAII/byDates'
BCR = 'https://www.cac.bcr.com.ar/es/precios-de-pizarra/consultas'
S = requests.Session()
S.headers['User-Agent'] = 'Mozilla/5.0 (actualizacion semanal de precios; uso interno)'

log, avisos = [], []


def falla(msg):
    (OUT / 'resumen_corrida.json').write_text(json.dumps({'ok': False, 'error': msg, 'log': log}, ensure_ascii=False, indent=1))
    print('ERROR:', msg)
    sys.exit(1)


def get(url, params, intentos=3):
    for i in range(intentos):
        try:
            r = S.get(url, params=params, timeout=40)
            r.raise_for_status()
            return r
        except requests.RequestException as e:
            if i == intentos - 1:
                falla(f'no se pudo leer {url} {params}: {e}')
            time.sleep(5 * (i + 1))


# ---------------------------------------------------------------- dólar BNA
def bajar_dolar(desde, hasta):
    filas = []
    ini = desde
    while ini <= hasta:  # de a 6 meses
        fin = min(ini + pd.DateOffset(months=6), hasta)
        j = get(API_BNA, {'fechaInicial': ini.strftime('%Y-%m-%d'), 'fechaFinal': fin.strftime('%Y-%m-%d')}).json()
        if not j.get('isSuccess'):
            falla(f'la API del dólar respondió con error: {j}')
        filas += [(r['fecha'][:10], float(r['divisaCompra'])) for r in j['data']]
        ini = fin + pd.Timedelta(days=1)
    d = pd.DataFrame(filas, columns=['Fecha', 'Divisa Compra'])
    d['Fecha'] = pd.to_datetime(d['Fecha'])
    return d.drop_duplicates('Fecha').sort_values('Fecha').reset_index(drop=True)


# ---------------------------------------------------------------- pizarra BCR
FECHA = re.compile(r'^\d{2}/\d{2}/\d{4}$')


def _filas_tabla(html):
    i = html.find('<table class="table table-bordered')
    if i < 0:
        falla('la página de la BCR no trae la tabla de precios: puede haber cambiado el formato')
    tabla = html[i:html.find('</table>', i)]
    filas = []
    for tr in re.findall(r'<tr[^>]*>(.*?)</tr>', tabla, re.S):
        celdas = [re.sub(r'\s+', ' ', re.sub('<[^>]+>', '', c)).strip() for c in re.findall(r'<td[^>]*>(.*?)</td>', tr, re.S)]
        if celdas and FECHA.match(celdas[0]):
            filas.append((celdas[0], celdas[-1]))
    return filas


def _precio(txt):
    t = txt.replace('$', '').replace('.', '').replace(',', '.').strip()
    try:
        return float(t)
    except ValueError:
        if txt.strip() in ('S/C', 'S/E', ''):
            return np.nan
        falla(f'precio de la BCR con formato desconocido: {txt!r}')


def bajar_bcr(cod, tipo, desde, hasta):
    filas, vistas = [], set()
    for page in range(1, 500):  # la paginación empieza en 1 (page=0 repite la primera página)
        p = {'product': cod, 'type': tipo, 'date_start': desde.strftime('%Y-%m-%d'),
             'date_end': hasta.strftime('%Y-%m-%d'), 'period': 'day', 'page': page}
        nuevas = [f for f in _filas_tabla(get(BCR, p).text) if f[0] not in vistas]
        if not nuevas:
            break
        vistas.update(f[0] for f in nuevas)
        filas += nuevas
        time.sleep(0.7)
    d = pd.DataFrame(filas, columns=['Fecha', 'txt'])
    d['Fecha'] = pd.to_datetime(d['Fecha'], format='%d/%m/%Y')
    d['Precio'] = d['txt'].map(_precio)
    return d[['Fecha', 'Precio']].sort_values('Fecha').reset_index(drop=True)


# ---------------------------------------------------------------- 1) bajar
dolar = bajar_dolar(CONTROL_DESDE, HOY)
dolar = dolar[dolar.Fecha < HOY]  # el valor de hoy no es definitivo hasta el cierre
log.append(f'dólar BNA: {len(dolar)} días, último {dolar.Fecha.max().date()} ({dolar["Divisa Compra"].iloc[-1]:,.2f})')

ctl_dol = pd.read_csv(AQUI / 'control_dolar_mayo_2026.csv', parse_dates=['Fecha'])
x = ctl_dol.merge(dolar, on='Fecha', suffixes=('_v', '_n'))
if len(x) != len(ctl_dol) or not np.allclose(x['Divisa Compra_v'], x['Divisa Compra_n']):
    falla('el dólar de mayo 2026 no coincide con el control: la fuente cambió valores viejos')

ctl_pre = pd.read_csv(AQUI / 'control_precios_mayo_2026.csv', parse_dates=['Fecha'])
base = pd.read_csv(AQUI / f'base_semanal_hasta_{CORTE.date()}.csv', parse_dates=['Fecha']).set_index('Fecha')

resumen = {}
for c, cod in CULTIVOS.items():
    piz = bajar_bcr(cod, 'pizarra', CONTROL_DESDE, HOY)
    if piz.empty:
        falla(f'{c}: la BCR no devolvió precios')

    # control de mayo contra lo que ya estaba (solo días con pizarra en las dos)
    cc = ctl_pre[ctl_pre.cultivo == c].merge(piz, on='Fecha', suffixes=('_v', '_n')).dropna()
    if (cc.Precio_v != cc.Precio_n).any():
        falla(f'{c}: precios de mayo 2026 distintos del control:\n{cc[cc.Precio_v != cc.Precio_n]}')

    d = piz.rename(columns={'Precio': 'pizarra'})
    d['fuente'] = np.where(d.pizarra.notna(), 'pizarra', None)
    d['Precio'] = d['pizarra']
    if c in CON_ESTIMATIVO:
        est = bajar_bcr(cod, 'estimativo', CONTROL_DESDE, HOY).rename(columns={'Precio': 'estimativo'})
        d = d.merge(est, on='Fecha', how='outer').sort_values('Fecha')
        m = d.Precio.isna() & d.estimativo.notna()
        d.loc[m, 'Precio'] = d.loc[m, 'estimativo']
        d.loc[m, 'fuente'] = 'estimativo'
    sc = d.Precio.isna()
    d['Precio'] = d['Precio'].ffill()
    d.loc[sc & d.Precio.notna(), 'fuente'] = 'repetido (S/C)'

    d = pd.merge_asof(d.sort_values('Fecha'), dolar, on='Fecha', direction='backward')  # dólar del día o el anterior
    if d['Divisa Compra'].isna().any():
        falla(f'{c}: días sin dólar: {d[d["Divisa Compra"].isna()].Fecha.dt.date.tolist()}')
    d['Precio en USD'] = d['Precio'] / d['Divisa Compra']

    nuevo = d[d.Fecha > CORTE]
    sem_nueva = nuevo.set_index('Fecha')['Precio en USD'].resample('W').mean()
    sem = pd.concat([base[c].dropna(), sem_nueva]).ffill()
    sem.rename('Precio en USD').rename_axis('Fecha').reset_index().to_csv(DATOS / f'Precios_{c}_semanal.csv', index=False)
    nuevo[['Fecha', 'Precio', 'Divisa Compra', 'Precio en USD', 'fuente']].to_csv(DATOS / f'precios_{c}_usd.csv', index=False)

    # composición de cada semana desde el corte (para marcar estimativos y días repetidos)
    comp = (nuevo.assign(semana=nuevo.Fecha.dt.to_period('W-SUN').dt.end_time.dt.normalize())
                 .groupby('semana').fuente.agg(dias='size',
                                               dias_pizarra=lambda s: (s == 'pizarra').sum(),
                                               dias_estimativo=lambda s: (s == 'estimativo').sum(),
                                               dias_repetidos=lambda s: (s == 'repetido (S/C)').sum()))
    comp.insert(0, 'cultivo', c)
    comp.reset_index().to_csv(DATOS / f'composicion_semanal_{c}.csv', index=False)

    ult = nuevo.iloc[-1]
    ult_piz = nuevo[nuevo.fuente == 'pizarra'].Fecha.max()
    resumen[c] = {
        'ultimo_dia': str(ult.Fecha.date()), 'precio_ars': float(ult.Precio), 'precio_usd': round(float(ult['Precio en USD']), 2),
        'fuente_ultimo_dia': ult.fuente, 'ultimo_dia_con_pizarra': str(ult_piz.date()) if pd.notna(ult_piz) else None,
        'ultima_semana': str(sem.index.max().date()), 'precio_semana_usd': round(float(sem.iloc[-1]), 2),
        'dias_desde_corte': int(len(nuevo)), 'dias_estimativo': int((nuevo.fuente == 'estimativo').sum()),
        'dias_repetidos': int((nuevo.fuente == 'repetido (S/C)').sum()),
    }
    log.append(f"{c}: último día {ult.Fecha.date()} ({ult.fuente}) {ult['Precio en USD']:.2f} USD/t; "
               f"desde el corte {len(nuevo)} días, {resumen[c]['dias_estimativo']} con estimativo, "
               f"{resumen[c]['dias_repetidos']} repetidos por S/C")
    if (HOY - ult.Fecha).days > 7:
        avisos.append(f'{c}: el último precio de la BCR es del {ult.Fecha.date()}, hace más de una semana')
    if pd.notna(ult_piz) and (HOY - ult_piz).days > 21:
        avisos.append(f'{c}: sin precio pizarra desde el {ult_piz.date()} (se completa con {"estimativo" if c in CON_ESTIMATIVO else "el último precio"})')

if (HOY - dolar.Fecha.max()).days > 5:
    avisos.append(f'dólar: el último dato es del {dolar.Fecha.max().date()}')
comp_base = pd.read_csv(AQUI / f'base_composicion_hasta_{CORTE.date()}.csv')  # 2002 hasta el corte, bajada de la BCR
comp = pd.concat([comp_base] + [pd.read_csv(DATOS / f'composicion_semanal_{c}.csv') for c in CULTIVOS])
comp = comp.sort_values(['cultivo', 'semana']).reset_index(drop=True)
if comp.duplicated(['cultivo', 'semana']).any():
    falla('la composición semanal tiene semanas repetidas entre la base y lo bajado')
comp.to_csv(OUT / 'precios_composicion_semanal.csv', index=False)
dolar.to_csv(DATOS / 'df_dolard.csv', index=False)

# ---------------------------------------------------------------- 2) análisis para el panel
import subprocess
r = subprocess.run([sys.executable, str(AQUI / 'analisis_series_precios.py'), str(DATOS), str(OUT)], capture_output=True, text=True)
if r.returncode != 0:
    falla(f'analisis_series_precios.py falló:\n{r.stderr[-2000:]}')

res = pd.read_csv(OUT / 'precios_resumen.csv')
for col in ('precio_actual', 'riesgo_30d_p10', 'riesgo_30d_p90'):
    if res[col].isna().any():
        falla(f'precios_resumen.csv tiene {col} vacío')
if not ((res.riesgo_30d_p10 <= res.precio_actual) & (res.precio_actual <= res.riesgo_30d_p90)).all():
    falla('precios_resumen.csv: el precio actual quedó fuera del rango de riesgo a 30 días')

(OUT / 'resumen_corrida.json').write_text(json.dumps({'ok': True, 'fecha_corrida': str(HOY.date()), 'cultivos': resumen,
                                                      'avisos': avisos, 'log': log}, ensure_ascii=False, indent=1))
print('\n'.join(log))
print('avisos:', avisos or 'ninguno')
