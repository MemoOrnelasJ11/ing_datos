"""
Predictor de salarios en Datos e IA — Proyecto final · Fundamentos de Ingeniería de Datos

Ejecutar desde esta carpeta:
    pip install -r requirements.txt
    streamlit run app.py

La app lee SOLO archivos de esta carpeta (rutas relativas):
    serving.db     -> esquema estrella (capa SERVING) con DuckDB
    modelo.joblib  -> pipeline de scikit-learn entrenado en Codes/MODELO_PREDICTIVO.ipynb
    banner.png     -> imagen del encabezado
"""
import duckdb
import joblib
import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st

AZUL = '#005391'
PALETA = ['#005391', '#2a9d8f', '#e9c46a', '#f4a261', '#e76f51', '#8ecae6', '#6d597a', '#90be6d']

st.set_page_config(page_title='Predictor de salarios · Datos e IA', page_icon='💼', layout='wide')


# ═════════════════════════════════════════════════════════════════════════════
# 1. Conexión a los datos y al modelo (solo lectura, una vez por sesión del servidor)
# ═════════════════════════════════════════════════════════════════════════════
@st.cache_resource
def conectar():
    return duckdb.connect('serving.db', read_only=True)


@st.cache_resource
def cargar_modelo():
    return joblib.load('modelo.joblib')


@st.cache_data(show_spinner=False)
def consulta(sql, params=None):
    """Ejecuta una consulta sobre serving.db y regresa un DataFrame (resultado en caché)."""
    return conectar().cursor().execute(sql, params or []).df()


paquete = cargar_modelo()
modelo = paquete['modelo']


def usd(x):
    return f'${x:,.0f}'


def estilo(fig, alto=380):
    fig.update_layout(template='plotly_white', height=alto, margin=dict(l=10, r=10, t=40, b=10),
                      font=dict(size=13), legend_title_text='')
    return fig


# ═════════════════════════════════════════════════════════════════════════════
# 2. Catálogos para el formulario (desde las dimensiones, ordenados por número de registros)
# ═════════════════════════════════════════════════════════════════════════════
puestos = consulta('''
    SELECT p.puesto, p.familia, COUNT(*) AS registros
    FROM fact_salarios AS f JOIN dim_puesto AS p USING (puesto_id)
    GROUP BY p.puesto, p.familia ORDER BY registros DESC, p.puesto''')
paises = consulta('''
    SELECT pr.codigo_iso2, pr.pais, pr.region, COUNT(*) AS registros
    FROM fact_salarios AS f JOIN dim_pais AS pr ON pr.pais_id = f.residencia_pais_id
    GROUP BY pr.codigo_iso2, pr.pais, pr.region ORDER BY registros DESC''')
niveles     = consulta('SELECT codigo, nivel FROM dim_experiencia ORDER BY orden')
empleos     = consulta('SELECT codigo, tipo FROM dim_empleo ORDER BY empleo_id')
modalidades = consulta('SELECT remote_ratio, modalidad FROM dim_modalidad ORDER BY remote_ratio')
tamanos     = consulta('SELECT codigo, tamano FROM dim_tamano_empresa ORDER BY orden')
anios       = consulta('SELECT anio FROM dim_tiempo ORDER BY anio DESC')['anio'].tolist()

# ═════════════════════════════════════════════════════════════════════════════
# 3. Encabezado
# ═════════════════════════════════════════════════════════════════════════════
st.image('banner.png', width='stretch')
st.title('¿Cuánto debería ganar en datos e IA?')
st.caption('Predicción del salario anual en USD según puesto, experiencia, país, modalidad y tamaño de empresa · '
           'Datos de serving.db · Fundamentos de Ingeniería de Datos')

tab_pred, tab_analytics, tab_modelo = st.tabs(['🔮 Predicción', '📊 Analytics', '🧪 El modelo'])

# ═════════════════════════════════════════════════════════════════════════════
# 4. PREDICCIÓN
# ═════════════════════════════════════════════════════════════════════════════
with tab_pred:
    st.subheader('Captura el perfil y obtén un salario de referencia')

    with st.form('perfil'):
        c1, c2, c3 = st.columns(3)
        lista_puestos = puestos['puesto'].tolist()
        puesto = c1.selectbox('Puesto', lista_puestos, index=lista_puestos.index('Data Scientist'),
                              help='Ordenados del más al menos común en los datos.')
        nivel = c2.selectbox('Nivel de experiencia', niveles['codigo'], index=1,
                             format_func=lambda c: niveles.set_index('codigo').loc[c, 'nivel'])
        empleo = c3.selectbox('Tipo de empleo', empleos['codigo'],
                              index=int(np.flatnonzero(empleos['codigo'] == 'FT')[0]),
                              format_func=lambda c: empleos.set_index('codigo').loc[c, 'tipo'])

        c4, c5, c6 = st.columns(3)
        lista_paises = paises['codigo_iso2'].tolist()
        pais = c4.selectbox('País donde vive', lista_paises,
                            index=lista_paises.index('MX') if 'MX' in lista_paises else 0,
                            format_func=lambda c: paises.set_index('codigo_iso2').loc[c, 'pais'])
        tamano = c5.selectbox('Tamaño de la empresa', tamanos['codigo'], index=1,
                              format_func=lambda c: tamanos.set_index('codigo').loc[c, 'tamano'])
        anio = c6.selectbox('Año', anios, index=0)

        c7, c8 = st.columns([2, 1])
        modalidad = c7.radio('Modalidad', modalidades['remote_ratio'], horizontal=True,
                             format_func=lambda r: modalidades.set_index('remote_ratio').loc[r, 'modalidad'])
        misma = c8.checkbox('La empresa está en el mismo país', value=True)

        enviado = st.form_submit_button('Predecir salario', type='primary', width='stretch')

    if enviado:
        familia = puestos.set_index('puesto').loc[puesto, 'familia']
        region = paises.set_index('codigo_iso2').loc[pais, 'region']
        entrada = pd.DataFrame([{
            'experiencia':     nivel,
            'empleo':          empleo,
            'puesto_modelo':   puesto if puesto in paquete['puestos_frecuentes'] else 'Otro',
            'familia':         familia,
            'pais_modelo':     pais if pais in paquete['paises_frecuentes'] else 'Otro',
            'region':          region,
            'modalidad':       str(modalidad),
            'tamano':          tamano,
            'anio':            int(anio),
            'misma_ubicacion': int(misma),
        }])[paquete['variables']]

        pred = float(np.exp(modelo.predict(entrada)[0]))
        bajo, alto = pred * paquete['rango_error']['p10'], pred * paquete['rango_error']['p90']

        st.divider()
        m1, m2, m3 = st.columns(3)
        m1.metric('Salario anual estimado', usd(pred))
        m2.metric('Rango de referencia (80%)', f'{usd(bajo)} – {usd(alto)}')
        m3.metric('Equivale a (mensual)', usd(pred / 12))
        if puesto not in paquete['puestos_frecuentes'] or pais not in paquete['paises_frecuentes']:
            st.info('Este puesto o país tiene pocos registros: el modelo se apoya en la familia de puesto '
                    f'(**{familia}**) y en la región (**{region}**).')

        # ── Comparación con salarios reales del mismo puesto y nivel (consulta hechos + dimensiones) ──
        reales = consulta('''
            SELECT f.salario_usd, pr.codigo_iso2 = ? AS mismo_pais
            FROM fact_salarios   AS f
            JOIN dim_puesto      AS p  USING (puesto_id)
            JOIN dim_experiencia AS x  USING (experiencia_id)
            JOIN dim_pais        AS pr ON pr.pais_id = f.residencia_pais_id
            WHERE p.puesto = ? AND x.codigo = ? AND NOT f.es_atipico''', [pais, puesto, nivel])

        st.markdown(f'#### ¿Cómo se compara con salarios reales de **{puesto}** · '
                    f'**{niveles.set_index("codigo").loc[nivel, "nivel"]}**?')
        if len(reales) >= 5:
            k1, k2, k3 = st.columns(3)
            k1.metric('Registros reales (todos los países)', f'{len(reales):,}')
            k2.metric('Mediana real (todos los países)', usd(reales['salario_usd'].median()))
            en_pais = reales[reales['mismo_pais']]
            k3.metric(f'Mediana real en {paises.set_index("codigo_iso2").loc[pais, "pais"]}',
                      usd(en_pais['salario_usd'].median()) if len(en_pais) >= 3 else 'pocos datos',
                      help=f'{len(en_pais)} registros')
            fig = px.histogram(reales, x='salario_usd', nbins=40, color_discrete_sequence=[AZUL],
                               labels={'salario_usd': 'Salario anual (USD)'})
            fig.add_vline(x=pred, line_color='#e76f51', line_width=3,
                          annotation_text='Tu estimación', annotation_position='top')
            fig.update_yaxes(title='Registros')
            st.plotly_chart(estilo(fig, 320), width='stretch')
            st.caption('La línea naranja es la predicción del modelo; las barras son salarios reales del mismo puesto y nivel '
                       '(en todos los países, sin atípicos). La diferencia muestra cuánto pesa el país y la modalidad.')
        else:
            st.write('Hay muy pocos registros reales con este puesto y nivel para comparar.')

# ═════════════════════════════════════════════════════════════════════════════
# 5. ANALYTICS
# ═════════════════════════════════════════════════════════════════════════════
def seccion_analytics():
    st.subheader('Analytics del dataset')

    f1, f2, f3 = st.columns(3)
    sel_anios = f1.multiselect('Años', sorted(anios), default=[a for a in anios if a >= 2023])
    sel_niveles = f2.multiselect('Nivel de experiencia', niveles['codigo'].tolist(), default=niveles['codigo'].tolist(),
                                 format_func=lambda c: niveles.set_index('codigo').loc[c, 'nivel'])
    sel_mod = f3.multiselect('Modalidad', modalidades['remote_ratio'].tolist(), default=modalidades['remote_ratio'].tolist(),
                             format_func=lambda r: modalidades.set_index('remote_ratio').loc[r, 'modalidad'])
    incluir_atipicos = st.toggle('Incluir salarios atípicos', value=True)

    if not (sel_anios and sel_niveles and sel_mod):
        st.warning('Elige al menos una opción en cada filtro.')
        return

    # Filtro común (parámetros: años, niveles, modalidades, incluir atípicos)
    FILTRO = '''f.anio IN (SELECT UNNEST(?::SMALLINT[]))
                AND x.codigo IN (SELECT UNNEST(?::VARCHAR[]))
                AND f.remote_ratio IN (SELECT UNNEST(?::TINYINT[]))
                AND (? OR NOT f.es_atipico)'''
    P = [list(map(int, sel_anios)), list(sel_niveles), list(map(int, sel_mod)), bool(incluir_atipicos)]

    kpi = consulta(f'''
        SELECT COUNT(*) AS registros, MEDIAN(f.salario_usd) AS mediana, AVG(f.salario_usd) AS promedio,
               COUNT(DISTINCT f.residencia_pais_id) AS paises, COUNT(DISTINCT f.puesto_id) AS puestos
        FROM fact_salarios AS f JOIN dim_experiencia AS x USING (experiencia_id)
        WHERE {FILTRO}''', P).iloc[0]
    if kpi['registros'] == 0:
        st.warning('No hay registros con esos filtros.')
        return

    k = st.columns(5)
    k[0].metric('Registros', f"{int(kpi['registros']):,}")
    k[1].metric('Mediana', usd(kpi['mediana']))
    k[2].metric('Promedio', usd(kpi['promedio']))
    k[3].metric('Países', int(kpi['paises']))
    k[4].metric('Puestos distintos', int(kpi['puestos']))

    # ── Gráfica 1: mediana por nivel de experiencia ──
    g1, g2 = st.columns(2)
    por_nivel = consulta(f'''
        SELECT x.nivel, x.orden, COUNT(*) AS registros, MEDIAN(f.salario_usd) AS mediana
        FROM fact_salarios AS f JOIN dim_experiencia AS x USING (experiencia_id)
        WHERE {FILTRO} GROUP BY x.nivel, x.orden ORDER BY x.orden''', P)
    fig = px.bar(por_nivel, x='nivel', y='mediana', text_auto='.3s', color_discrete_sequence=[AZUL],
                 labels={'nivel': '', 'mediana': 'Mediana (USD)'}, title='1 · Mediana por nivel de experiencia',
                 hover_data={'registros': ':,'})
    g1.plotly_chart(estilo(fig), width='stretch')
    g1.caption('Responde: ¿cuánto sube el salario al ganar experiencia? Cada nivel paga más que el anterior.')

    # ── Gráfica 2: evolución por año ──
    por_anio = consulta(f'''
        SELECT f.anio, x.nivel, x.orden, COUNT(*) AS registros, MEDIAN(f.salario_usd) AS mediana
        FROM fact_salarios AS f JOIN dim_experiencia AS x USING (experiencia_id)
        WHERE {FILTRO} GROUP BY f.anio, x.nivel, x.orden HAVING COUNT(*) >= 20 ORDER BY x.orden, f.anio''', P)
    fig = px.line(por_anio, x='anio', y='mediana', color='nivel', markers=True, color_discrete_sequence=PALETA,
                  labels={'anio': 'Año', 'mediana': 'Mediana (USD)'}, title='2 · Evolución de la mediana por año',
                  hover_data={'registros': ':,'})
    fig.update_xaxes(dtick=1)
    g2.plotly_chart(estilo(fig), width='stretch')
    g2.caption('Responde: ¿los salarios están subiendo? Solo se grafican combinaciones con al menos 20 registros.')

    # ── Gráfica 3: top puestos ──
    g3, g4 = st.columns(2)
    top_puestos = consulta(f'''
        SELECT p.puesto, p.familia, COUNT(*) AS registros, MEDIAN(f.salario_usd) AS mediana
        FROM fact_salarios AS f
        JOIN dim_puesto AS p USING (puesto_id) JOIN dim_experiencia AS x USING (experiencia_id)
        WHERE {FILTRO} GROUP BY p.puesto, p.familia HAVING COUNT(*) >= 100
        ORDER BY mediana DESC LIMIT 15''', P)
    fig = px.bar(top_puestos.sort_values('mediana'), x='mediana', y='puesto', orientation='h', color='familia',
                 color_discrete_sequence=PALETA, labels={'mediana': 'Mediana (USD)', 'puesto': ''},
                 title='3 · Los 15 puestos mejor pagados (≥ 100 registros)', hover_data={'registros': ':,'})
    fig.update_yaxes(categoryorder='total ascending')
    fig.update_layout(legend=dict(orientation='h', yanchor='top', y=-0.18, x=0))
    g3.plotly_chart(estilo(fig, 460), width='stretch')
    g3.caption('Responde: ¿qué puestos pagan más? El color indica la familia de puesto.')

    # ── Gráfica 4: familia de puesto ──
    por_familia = consulta(f'''
        SELECT p.familia, COUNT(*) AS registros, MEDIAN(f.salario_usd) AS mediana
        FROM fact_salarios AS f
        JOIN dim_puesto AS p USING (puesto_id) JOIN dim_experiencia AS x USING (experiencia_id)
        WHERE {FILTRO} GROUP BY p.familia ORDER BY mediana''', P)
    fig = px.bar(por_familia, x='mediana', y='familia', orientation='h', text='registros',
                 color_discrete_sequence=['#2a9d8f'], labels={'mediana': 'Mediana (USD)', 'familia': ''},
                 title='4 · Mediana por familia de puesto (texto = registros)')
    fig.update_traces(texttemplate='%{text:,}', textposition='inside')
    g4.plotly_chart(estilo(fig, 460), width='stretch')
    g4.caption('Responde: ¿qué área de datos paga mejor? Machine Learning e IA y dirección están arriba; '
               'análisis y gobierno de datos, abajo.')

    # ── Gráfica 5: mapa ──
    por_pais = consulta(f'''
        SELECT pr.pais, pr.iso3, COUNT(*) AS registros, MEDIAN(f.salario_usd) AS mediana
        FROM fact_salarios AS f
        JOIN dim_pais AS pr ON pr.pais_id = f.residencia_pais_id JOIN dim_experiencia AS x USING (experiencia_id)
        WHERE {FILTRO} AND pr.iso3 IS NOT NULL GROUP BY pr.pais, pr.iso3 HAVING COUNT(*) >= 10''', P)
    g7, g8 = st.columns([3, 2])
    fig = px.choropleth(por_pais, locations='iso3', color='mediana', hover_name='pais',
                        hover_data={'iso3': False, 'registros': ':,', 'mediana': ':$,.0f'},
                        color_continuous_scale='Blues', labels={'mediana': 'Mediana (USD)'},
                        title='5 · Mapa: mediana por país de residencia (≥ 10 registros)')
    fig.update_geos(showframe=False, showcoastlines=False, projection_type='natural earth')
    g7.plotly_chart(estilo(fig, 470), width='stretch')
    top_paises = por_pais.sort_values('registros', ascending=False).head(15)
    fig = px.bar(top_paises, x='mediana', y='pais', orientation='h', text='registros',
                 color_discrete_sequence=[AZUL], labels={'mediana': 'Mediana (USD)', 'pais': ''},
                 title='Los 15 países con más registros')
    fig.update_traces(texttemplate='%{text:,}', textposition='inside')
    fig.update_yaxes(categoryorder='total ascending')
    g8.plotly_chart(estilo(fig, 470), width='stretch')
    st.caption('Responde: ¿cuánto pesa el país? Para el mismo trabajo, Estados Unidos paga varias veces más que la mayoría '
               'de los países (texto de las barras = registros). Ojo: la mayoría de los registros son de EE. UU. '
               'El mapa necesita internet para dibujar las fronteras.')

    # ── Gráfica 6: modalidad x tamaño de empresa ──
    g5, g6 = st.columns(2)
    mod_tam = consulta(f'''
        SELECT mo.modalidad, te.tamano, te.orden, COUNT(*) AS registros, MEDIAN(f.salario_usd) AS mediana
        FROM fact_salarios AS f
        JOIN dim_modalidad AS mo USING (remote_ratio)
        JOIN dim_tamano_empresa AS te USING (tamano_id)
        JOIN dim_experiencia AS x USING (experiencia_id)
        WHERE {FILTRO} GROUP BY mo.modalidad, te.tamano, te.orden HAVING COUNT(*) >= 10 ORDER BY te.orden''', P)
    fig = px.bar(mod_tam, x='tamano', y='mediana', color='modalidad', barmode='group', color_discrete_sequence=PALETA,
                 labels={'tamano': 'Tamaño de empresa', 'mediana': 'Mediana (USD)'},
                 title='6 · Mediana por modalidad y tamaño de empresa', hover_data={'registros': ':,'})
    g5.plotly_chart(estilo(fig), width='stretch')
    g5.caption('Responde: ¿pagan distinto el trabajo remoto y las empresas grandes? Solo grupos con ≥ 10 registros.')

    # ── Gráfica 7: distribución ──
    dist = consulta(f'''
        SELECT f.salario_usd, x.nivel
        FROM fact_salarios AS f JOIN dim_experiencia AS x USING (experiencia_id)
        WHERE {FILTRO}''', P)
    fig = px.box(dist, x='nivel', y='salario_usd', color='nivel', color_discrete_sequence=PALETA, points=False,
                 category_orders={'nivel': por_nivel['nivel'].tolist()},
                 labels={'nivel': '', 'salario_usd': 'Salario anual (USD)'}, title='7 · Distribución del salario por nivel')
    fig.update_layout(showlegend=False)
    g6.plotly_chart(estilo(fig), width='stretch')
    g6.caption('Responde: ¿qué tanto varía el salario dentro de un mismo nivel? La caja va del percentil 25 al 75.')


with tab_analytics:
    seccion_analytics()

# ═════════════════════════════════════════════════════════════════════════════
# 6. EL MODELO (métricas)
# ═════════════════════════════════════════════════════════════════════════════
with tab_modelo:
    met = paquete['metricas']
    st.subheader(f"Modelo: {paquete['nombre_modelo']} (scikit-learn {paquete['version_sklearn']})")
    st.write(f"Entrenado con **{paquete['registros_entrenamiento']:,}** registros de `serving.db` y evaluado con "
             f"**{paquete['registros_prueba']:,}** registros que el modelo nunca vio (80/20). "
             'Predice `log(salario_usd)` y la app lo regresa a dólares.')

    m = st.columns(4)
    m[0].metric('Error absoluto medio (MAE)', usd(met['MAE (USD)']))
    m[1].metric('Error mediano', usd(met['Mediana error (USD)']))
    m[2].metric('R² (en USD)', f"{met['R² (USD)']:.3f}")
    m[3].metric('Error porcentual medio', f"{met['MAPE (%)']:.1f}%")

    c1, c2 = st.columns(2)
    muestra = pd.DataFrame(paquete['muestra_prueba'])
    fig = px.scatter(muestra, x='real', y='predicho', opacity=0.35, color_discrete_sequence=[AZUL],
                     labels={'real': 'Salario real (USD)', 'predicho': 'Salario predicho (USD)'},
                     title='Real vs. predicho (3,000 registros de prueba)')
    tope = float(np.percentile(muestra[['real', 'predicho']].values, 99.5))
    fig.add_shape(type='line', x0=0, y0=0, x1=tope, y1=tope, line=dict(color='#e76f51', dash='dash'))
    c1.plotly_chart(estilo(fig, 420), width='stretch')
    c1.caption('Si el modelo fuera perfecto, todos los puntos estarían sobre la línea punteada.')

    imp = pd.DataFrame(paquete['importancia'])
    nombres = {'experiencia': 'Nivel de experiencia', 'empleo': 'Tipo de empleo', 'puesto_modelo': 'Puesto',
               'familia': 'Familia de puesto', 'pais_modelo': 'País', 'region': 'Región', 'modalidad': 'Modalidad',
               'tamano': 'Tamaño de empresa', 'anio': 'Año', 'misma_ubicacion': 'Empresa en el mismo país'}
    imp['variable'] = imp['variable'].map(nombres)
    fig = px.bar(imp.sort_values('importancia'), x='importancia', y='variable', orientation='h',
                 color_discrete_sequence=['#2a9d8f'], labels={'importancia': 'Aumento del error al revolverla', 'variable': ''},
                 title='¿Qué variables pesan más? (importancia por permutación)')
    c2.plotly_chart(estilo(fig, 420), width='stretch')
    c2.caption('Se revuelve una variable a la vez: cuanto más empeora el error, más depende el modelo de ella.')

    st.markdown('#### Comparación de modelos (conjunto de prueba)')
    comp = pd.DataFrame(paquete['comparacion']).set_index('modelo')
    st.dataframe(comp.style.format({'MAE (USD)': '${:,.0f}', 'Mediana error (USD)': '${:,.0f}', 'RMSE (USD)': '${:,.0f}',
                                    'R² (USD)': '{:.3f}', 'R² (log)': '{:.3f}', 'MAPE (%)': '{:.1f}%'}),
                 width='stretch')
    st.info('**Cómo leerlo.** El salario depende de cosas que el dataset no tiene (empresa, ciudad, habilidades, '
            'negociación), así que ningún modelo lo explica por completo. Por eso la app da un **rango de referencia**: '
            f"el 80% de los salarios reales de prueba cayó entre {paquete['rango_error']['p10']:.2f}× y "
            f"{paquete['rango_error']['p90']:.2f}× la predicción.")

st.divider()
st.caption('Fuente: Kaggle · adilshamim8/salaries-for-data-science-jobs · pipeline del curso '
           '(RAW → EXTRACTED → TRANSFORMED → SERVING) · Equipo: Bethzy Salcido · Guillermo Ornelas')
