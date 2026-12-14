"""Análisis de serie temporal de los precios pizarra (USD/tn) para la sección "Precios y riesgo" del panel.

Todo se calcula acá, fuera del panel, y se guarda en CSV: el panel solo lee.
Período de análisis: desde 2010. Se marca la ventana sep-2022 a ene-2024 (programas de "dólar soja"
y devaluación de diciembre 2023), donde el precio en USD al tipo de cambio oficial está distorsionado.

Salidas:
- precios_semanales.csv: historia semanal + media móvil 52 semanas + volatilidad 52 semanas + marca de distorsión
- precios_estacionalidad.csv: índice estacional por mes (cuánto se aparta el precio de su tendencia en cada mes)
- precios_resumen.csv: una fila por cultivo con precio actual, extremos, variaciones, volatilidad, tendencia,
  estacionariedad y rangos de riesgo a 30/60/90 días
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from statsmodels.tsa.stattools import adfuller

DATA = Path(sys.argv[1])
OUT = Path(sys.argv[2])
CULTIVOS = ['girasol', 'maiz', 'soja', 'trigo']
DESDE = '2010-01-01'
DIST_INI, DIST_FIN = pd.Timestamp('2022-09-01'), pd.Timestamp('2024-01-31')
HORIZ = {15: 2, 30: 4, 60: 8, 90: 13}

sem_all, est_all, res_all = [], [], []
for c in CULTIVOS:
    s = (pd.read_csv(DATA / f'Precios_{c}_semanal.csv', parse_dates=['Fecha'])
           .set_index('Fecha')['Precio en USD'])
    ult_dato = pd.read_csv(DATA / f'precios_{c}_usd.csv', parse_dates=['Fecha']).Fecha.max()
    distor = (s.index >= DIST_INI) & (s.index <= DIST_FIN)
    ret = s.pct_change()

    # 1) semanal para gráficos
    sem = pd.DataFrame({
        'cultivo': c,
        'fecha': s.index,
        'precio_usd_tn': s.values,
        'media_movil_52': s.rolling(52).mean().values,
        'volatilidad_52_pct': (ret.rolling(52).std() * np.sqrt(52) * 100).values,
        'distorsion_cambiaria': distor,
    })
    sem_all.append(sem[sem.fecha >= '2015-01-01'])

    # 2) estacionalidad: precio mensual / media móvil centrada de 12 meses, mediana por mes
    m = s.loc[DESDE:].resample('MS').mean()
    tend = m.rolling(12, center=True).mean().rolling(2).mean().shift(-1)  # 2x12 MA, centrada
    ratio = (m / tend - 1) * 100
    ratio = ratio[~((ratio.index >= DIST_INI) & (ratio.index <= DIST_FIN))].dropna()
    g = ratio.groupby(ratio.index.month)
    est = pd.DataFrame({
        'cultivo': c,
        'mes': g.median().index,
        'indice_pct': g.median().round(2).values,
        'p25_pct': g.quantile(0.25).round(2).values,
        'p75_pct': g.quantile(0.75).round(2).values,
        'pct_anios_arriba_tendencia': (g.apply(lambda x: (x > 0).mean() * 100)).round(0).values,
        'anios': g.size().values,
    })
    est_all.append(est)

    # 3) resumen
    h = s.loc[DESDE:]
    h_sin = h[~((h.index >= DIST_INI) & (h.index <= DIST_FIN))]
    u12 = s.loc[s.index[-1] - pd.Timedelta(weeks=52):]
    u10 = s.loc[s.index[-1] - pd.Timedelta(weeks=520):]
    actual = s.iloc[-1]
    y52 = np.log(u12.values)
    pendiente = np.polyfit(np.arange(len(y52)), y52, 1)[0] * 52 * 100   # % anual aproximado
    adf_nivel = adfuller(h.values, autolag='AIC', result_object=False)[1]
    adf_ret = adfuller(ret.loc[DESDE:].dropna().values, autolag='AIC', result_object=False)[1]
    pico = h_sin.cummax()
    caida = (h_sin / pico - 1) * 100
    # volatilidad histórica sin la ventana de distorsión ni saltos semanales mayores a 50% (errores de carga
    # o cambios de régimen cambiario, ver girasol dic-2023 / ene-2024 y trigo jun-2013)
    ret_h = ret.loc[DESDE:]
    ret_h = ret_h[~((ret_h.index >= DIST_INI) & (ret_h.index <= DIST_FIN)) & (ret_h.abs() <= 0.5)]
    mejor_mes = est.loc[est.indice_pct.idxmax()]
    peor_mes = est.loc[est.indice_pct.idxmin()]
    fila = {
        'cultivo': c,
        'fecha_ultimo_dato': ult_dato.date(),
        'precio_actual': round(actual, 2),
        'var_4s_pct': round((actual / s.iloc[-5] - 1) * 100, 1),
        'var_13s_pct': round((actual / s.iloc[-14] - 1) * 100, 1),
        'var_52s_pct': round((actual / s.iloc[-53] - 1) * 100, 1),
        'min_12m': round(u12.min(), 2), 'fecha_min_12m': u12.idxmin().date(),
        'max_12m': round(u12.max(), 2), 'fecha_max_12m': u12.idxmax().date(),
        'min_desde_2010': round(h.min(), 2), 'fecha_min_desde_2010': h.idxmin().date(),
        'max_desde_2010': round(h.max(), 2), 'fecha_max_desde_2010': h.idxmax().date(),
        'min_sin_distorsion': round(h_sin.min(), 2), 'fecha_min_sin_distorsion': h_sin.idxmin().date(),
        'max_sin_distorsion': round(h_sin.max(), 2), 'fecha_max_sin_distorsion': h_sin.idxmax().date(),
        'promedio_desde_2010': round(h_sin.mean(), 2),
        'percentil_actual_10_anios': round((u10 < actual).mean() * 100, 0),
        'media_movil_52': round(s.iloc[-52:].mean(), 2),
        'tendencia_12m_pct_anual': round(pendiente, 1),
        'volatilidad_12m_pct': round(ret.iloc[-52:].std() * np.sqrt(52) * 100, 1),
        'volatilidad_historica_pct': round(ret_h.std() * np.sqrt(52) * 100, 1),
        'mayor_caida_desde_2010_pct': round(caida.min(), 1),
        'adf_pvalor_precio': round(adf_nivel, 3),
        'adf_pvalor_variaciones': round(adf_ret, 4),
        'precio_estacionario': adf_nivel < 0.05,
        'mes_mas_alto': int(mejor_mes.mes), 'mes_mas_alto_pct': mejor_mes.indice_pct,
        'mes_mas_bajo': int(peor_mes.mes), 'mes_mas_bajo_pct': peor_mes.indice_pct,
    }
    for d, k in HORIZ.items():
        r = (s.shift(-k) / s).loc[DESDE:].dropna()
        fila[f'riesgo_{d}d_p10'] = round(actual * r.quantile(0.10), 2)
        fila[f'riesgo_{d}d_p90'] = round(actual * r.quantile(0.90), 2)
        fila[f'mov_promedio_{d}d_pct'] = round((r - 1).abs().mean() * 100, 1)
    fila['confiabilidad'] = 'baja' if c == 'girasol' else 'normal'
    res_all.append(fila)

pd.concat(sem_all).round({'precio_usd_tn': 2, 'media_movil_52': 2, 'volatilidad_52_pct': 1}).to_csv(OUT / 'precios_semanales.csv', index=False)
pd.concat(est_all).to_csv(OUT / 'precios_estacionalidad.csv', index=False)
res = pd.DataFrame(res_all)
res.to_csv(OUT / 'precios_resumen.csv', index=False)
print(res.T.to_string())
print(pd.concat(est_all).pivot(index='mes', columns='cultivo', values='indice_pct'))
