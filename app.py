"""Interactive pension simulator (AFP, Dominican Republic).

Same model as the notebook: monthly balance update with correlated random
nominal returns and inflation (Cholesky). Salaries and results are shown in
real pesos (today's purchasing power).
"""
import re
from datetime import date, timedelta
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import streamlit as st


def _proteger_dolares(texto):
    """Streamlit interpreta $...$ como fórmula; se escapa para mostrar RD$ normal."""
    if isinstance(texto, str):
        return texto.replace("\\$", "$").replace("$", "\\$")
    return texto


def _envolver(nombre):
    original = getattr(st, nombre)
    if getattr(original, "_dolar_seguro", False):
        return

    def nuevo(body, *args, **kwargs):
        return original(_proteger_dolares(body), *args, **kwargs)

    nuevo._dolar_seguro = True
    setattr(st, nombre, nuevo)


for _nombre in ("markdown", "info", "warning", "success", "error", "caption"):
    _envolver(_nombre)

# Paleta (debe coincidir con .streamlit/config.toml)
VERDE = "#0F766E"
VERDE_OSCURO = "#134E4A"
FONDO = "#F8FAFC"
plt.rcParams.update({
    "figure.facecolor": FONDO, "axes.facecolor": FONDO,
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.alpha": 0.25,
    "axes.prop_cycle": plt.cycler(color=[VERDE, "#F59E0B", "#64748B"]),
})

# ---------------------------------------------------------------- constants
# Valores vigentes desde el 1-feb-2026 según TSS: SMN RD$23,223 y tope
# de pensiones = 20 SMN = RD$464,460. El modelo está expresado en pesos reales
# de 2026, por eso mantiene esos límites en poder adquisitivo constante.
SMN_TOPE = 23223
TOPE = 20 * SMN_TOPE
PENSION_MINIMA = 16993.20  # salario mínimo legal más bajo (microempresas), vigente desde feb-2026
APORTE_BASE = 0.084     # 8.4% a la CCI desde 2020, conforme al esquema de Ley 13-20
APORTE_CCI_ANTERIOR = 0.08  # 8.0% a la CCI bajo el esquema anterior a 2020
N_SIMS = 10_000
EDAD_MAX = 70           # edad máxima de retiro que permite la app
TASA_TECNICA = 0.05    # Circular SIPEN 77-11: tasa real anual para retiro programado
CSV = Path(__file__).parent / "Rentabilidad AFP e inflacion (2009-2026 oct).csv"
INFLACION_1991_2008 = Path(__file__).parent / "Inlfacion 1991-2008.txt"
ANIO_HOY = date.today().year
INFLACION_1991_2008_EMBEDDED = {1991: 0.079, 1992: 0.051699999999999996, 1993: 0.0279, 1994: 0.1431, 1995: 0.0922, 1996: 0.0395, 1997: 0.0837, 1998: 0.0782, 1999: 0.051, 2000: 0.0902, 2001: 0.0438, 2002: 0.105, 2003: 0.4266, 2004: 0.2874, 2005: 0.07440000000000001, 2006: 0.05, 2007: 0.0888, 2008: 0.0452}

# ---------------------------------------------------------------- model
@st.cache_data
def cargar_parametros():
    """Parámetros históricos si existe el CSV; si no, supuestos editables.

    El fallback NO se presenta como dato histórico: usa 8% nominal, 4% de
    inflación, volatilidades de 4% y 1.5%, y correlación 0.25.
    """
    if CSV.exists():
        df = pd.read_csv(CSV, encoding="latin-1")
        df.columns = ["anio", "corte", "rentabilidad_nominal", "inflacion"]
        v = ["rentabilidad_nominal", "inflacion"]
        media = df[v].mean().to_numpy()
        L = np.linalg.cholesky(df[v].cov().to_numpy())
        return media, L, True

    media = np.array([0.08, 0.04], dtype=float)
    volatilidad_nominal = 0.04
    volatilidad_inflacion = 0.015
    correlacion = 0.25
    cov = np.array([
        [volatilidad_nominal ** 2,
         correlacion * volatilidad_nominal * volatilidad_inflacion],
        [correlacion * volatilidad_nominal * volatilidad_inflacion,
         volatilidad_inflacion ** 2],
    ])
    return media, np.linalg.cholesky(cov), False


@st.cache_data
def cargar_inflacion_anual():
    """Combina la inflación aportada para 1991-2008 con el CSV 2009-2026."""
    out = {}

    # Serie histórica 1991-2008 proporcionada por el usuario, embebida para
    # que el repositorio pueda ejecutar app.py sin archivos auxiliares.
    out.update(INFLACION_1991_2008_EMBEDDED)
    if INFLACION_1991_2008.exists():
        texto = INFLACION_1991_2008.read_text(encoding="utf-8")
        for anio, tasa in re.findall(r"IPC\s+(\d{4})\s*([\d.,]+)\s*%", texto, flags=re.I):
            out[int(anio)] = float(tasa.replace(",", ".")) / 100

    # La serie 2009-2026 prevalece para esos años.
    if CSV.exists():
        df = pd.read_csv(CSV, encoding="latin-1")
        df.columns = ["anio", "corte", "rentabilidad_nominal", "inflacion"]
        anios = pd.to_numeric(df["anio"].astype(str).str.extract(r"(\d{4})")[0], errors="coerce")
        for a, i in zip(anios, df["inflacion"]):
            if pd.notna(a) and pd.notna(i):
                out[int(a)] = float(i)
    return out


def comision_legal_anual(anio):
    """Comisión máxima legal sobre saldo administrado según Ley 13-20."""
    tabla = {2020: 0.0120, 2021: 0.0115, 2022: 0.0110, 2023: 0.0105,
             2024: 0.0100, 2025: 0.0095, 2026: 0.0090, 2027: 0.0085,
             2028: 0.0080}
    if anio < 2020:
        return 0.0  # antes de 2020 regía otro esquema; no se simula aquí
    return tabla.get(int(anio), 0.0075)


@st.cache_data(max_entries=10, ttl=1800)
def simular(saldo_inicial, salarios_mensuales, tasa_aporte, nominal, inflacion,
            anio_inicio, mes_inicio=1, n_sims=N_SIMS, seed=42, meses_pre_hoy=0):
    """Simulación mensual en pesos reales; retorno aleatorio anual aplicado mes a mes.

    salarios_mensuales contiene el salario proyectado de cada mes, en pesos reales.
    tasa_aporte representa el aporte voluntario adicional: el aporte obligatorio
    acreditado a CCI cambia de 8.0% antes de 2020 a 8.4% desde 2020.
    """
    _, L, _ = cargar_parametros()
    n_meses = len(salarios_mensuales)
    n_anios = int(np.ceil(n_meses / 12))
    rng = np.random.default_rng(seed)
    z = rng.standard_normal((n_sims, n_anios, 2))
    x = np.array([nominal, inflacion]) + z @ L.T
    r_real_anual = (1 + x[:, :, 0]) / (1 + x[:, :, 1]) - 1
    r_mensual = (1 + r_real_anual) ** (1 / 12) - 1

    saldo = np.full(n_sims, float(saldo_inicial))
    tray = np.zeros((n_sims, n_anios + 1))
    tray[:, 0] = saldo
    # Factor de precios acumulado por trayectoria: permite expresar los
    # resultados reales también en pesos nominales del año de retiro.
    factor_ipc = np.ones(n_sims)
    aportes_acumulados = 0.0
    for m, salario_mes in enumerate(salarios_mensuales):
        anio_relativo = m // 12
        anio_calendario = anio_inicio + ((mes_inicio - 1 + m) // 12)
        comision = comision_legal_anual(anio_calendario)
        factor_comision_mensual = (1 - comision) ** (1 / 12)
        inflacion_mes = np.maximum(1 + x[:, anio_relativo, 1], 0.01) ** (1 / 12)
        if m >= int(meses_pre_hoy):
            factor_ipc *= inflacion_mes
        saldo = saldo * (1 + r_mensual[:, anio_relativo]) * factor_comision_mensual
        salario_cotizable = min(float(salario_mes), TOPE)
        aporte_cci_obligatorio = APORTE_CCI_ANTERIOR if anio_calendario < 2020 else APORTE_BASE
        aporte_voluntario_mes = float(tasa_aporte) if m >= int(meses_pre_hoy) else 0.0
        aporte_mes = (aporte_cci_obligatorio + aporte_voluntario_mes) * salario_cotizable
        saldo += aporte_mes
        aportes_acumulados += aporte_mes
        if (m + 1) % 12 == 0:
            tray[:, (m + 1) // 12] = saldo
    if n_meses % 12:
        tray[:, -1] = saldo
    return saldo, tray, factor_ipc, aportes_acumulados


# Tabla de mortalidad de activos EMSS 1997, Circular SIPEN 77-11.
# qx está expresada por cada 1,000 personas y se diferencia por sexo.
# La Resolución SIPEN 334-12, modificada por la 337-12, establece cómo
# convertir estos valores anuales en sobrevivientes mensuales.
EDADES_TABLA = list(range(111))
QX_HOMBRES = [
    12.7913, 1.1372, 0.4492, 0.3610, 0.3191, 0.2840, 0.2829, 0.2659, 0.2569, 0.2569,
    0.2693, 0.2931, 0.3338, 0.3983, 0.4877, 0.5963, 0.7219, 0.8611, 1.0014, 1.1203,
    1.2142, 1.2951, 1.3759, 1.4536, 1.5229, 1.5807, 1.6271, 1.6618, 1.6878, 1.7096,
    1.7323, 1.7609, 1.7988, 1.8496, 1.9147, 1.9910, 2.0712, 2.1491, 2.2230, 2.2949,
    2.3723, 2.4664, 2.5880, 2.7437, 2.9330, 3.1517, 3.3941, 3.6556, 3.9359, 4.2389,
    4.5711, 4.9399, 5.3511, 5.8076, 6.3098, 6.8578, 7.4527, 8.0969, 8.7940, 9.5490,
    10.3693, 11.2653, 12.2479, 13.3284, 14.5178, 15.8271, 17.2676, 18.8500, 20.5835,
    22.4751, 24.5296, 26.7504, 29.1394, 31.6975, 34.4243, 37.3179, 40.3756, 43.5932,
    46.9657, 50.4874, 54.1526, 59.1524, 64.6100, 70.5650, 77.0601, 84.1409, 91.8560,
    100.2570, 109.3985, 119.3378, 130.1350, 141.8522, 154.5536, 168.3044, 183.1705,
    199.2169, 216.5070, 235.1007, 255.0528, 276.4108, 299.2120, 323.4813, 349.2274,
    376.4394, 405.0831, 435.0971, 466.3885, 498.8298, 532.2552, 566.4584, 1000.0000,
]
QX_MUJERES = [
    10.5267, 0.9337, 0.3693, 0.2961, 0.2625, 0.2334, 0.2323, 0.2183, 0.2102, 0.2102,
    0.2172, 0.2300, 0.2532, 0.2845, 0.3217, 0.3600, 0.3949, 0.4239, 0.4436, 0.4506,
    0.4529, 0.3944, 0.3601, 0.3495, 0.3618, 0.3942, 0.4406, 0.4936, 0.5468, 0.5970,
    0.6440, 0.6890, 0.7330, 0.7770, 0.8231, 0.8739, 0.9309, 0.9944, 1.0645, 1.1416,
    1.2262, 1.3199, 1.4244, 1.5413, 1.6713, 1.8143, 1.9694, 2.1359, 2.3142, 2.5057,
    2.7111, 2.9313, 3.1672, 3.4203, 3.6916, 3.9827, 4.2942, 4.6263, 4.9789, 5.3522,
    5.7473, 6.1665, 6.6137, 7.0944, 7.6155, 8.1848, 8.8103, 9.5004, 10.2636, 11.1086,
    12.0439, 13.0776, 14.2174, 15.4703, 16.8427, 18.3404, 20.4069, 22.7167, 25.2992,
    28.1875, 31.4183, 35.0330, 39.0776, 43.6038, 48.6688, 54.3366, 60.6778, 67.7710,
    75.7027, 84.5679, 94.4707, 105.5243, 117.8512, 131.5828, 146.8586, 163.8251,
    182.6336, 203.4377, 226.3889, 251.6313, 279.2949, 309.4865, 342.2794, 377.6999,
    415.7137, 456.2087, 498.9791, 543.7090, 589.9590, 637.1581, 1000.0000,
]


def edad_en_meses(fecha_nacimiento, fecha_referencia):
    """Meses enteros cumplidos, según la regla de edad actuarial de SIPEN."""
    meses = (fecha_referencia.year - fecha_nacimiento.year) * 12
    meses += fecha_referencia.month - fecha_nacimiento.month
    if fecha_referencia.day < fecha_nacimiento.day:
        meses -= 1
    return max(0, meses)


def redondear_entero_half_up(valor):
    return int(np.floor(float(valor) + 0.5))


def construir_supervivientes(sexo):
    """l(x): supervivientes desde 10,000,000 a edad 0, con redondeo entero."""
    qx = QX_HOMBRES if sexo == "Hombre" else QX_MUJERES
    lx = [10_000_000]
    for edad in range(110):
        siguiente = lx[-1] * (1 - qx[edad] / 1000)
        lx.append(redondear_entero_half_up(siguiente))
    return lx


def sobrevivientes_mensuales(lx, edad_meses):
    """Interpolación lineal de l(x) entre edades anuales, como indica SIPEN."""
    anios, mes = divmod(int(edad_meses), 12)
    if anios >= 110:
        return float(lx[110])
    fraccion = mes / 12
    return lx[anios] + fraccion * (lx[anios + 1] - lx[anios])


def factor_actuarial_retiro_programado(edad_meses, sexo, tasa_tecnica=TASA_TECNICA):
    """Factor rp(13) de la Resolución SIPEN 334-12, modificada por 337-12.

    rp(13) = (13/12) * N_(x+1) / D_x; D_(x+t)=l_(x+t)*V^(x+t).
    Se aplican los redondeos normativos: V a 14 decimales, D y N a 2,
    y el factor final a 6 decimales.
    """
    x = int(edad_meses)
    if x < 55 * 12 or x >= 110 * 12:
        raise ValueError("La edad actuarial debe estar entre 55 y menos de 110 años.")
    lx = construir_supervivientes(sexo)
    v = round((1 + tasa_tecnica) ** (-1 / 12), 14)

    def d_conmutado(meses_desde_nacimiento):
        l = sobrevivientes_mensuales(lx, meses_desde_nacimiento)
        return round(l * (v ** meses_desde_nacimiento), 2)

    dx = d_conmutado(x)
    nx1 = round(sum(d_conmutado(m) for m in range(x + 1, 110 * 12 + 1)), 2)
    if dx <= 0:
        raise ValueError("No se pudo calcular el factor actuarial para esa edad.")
    return round((13 / 12) * (nx1 / dx), 6)


def pension_retiro_programado(saldo, edad_meses, sexo):
    """Pensión mensual inicial estimada aplicando el factor actuarial SIPEN."""
    factor = factor_actuarial_retiro_programado(edad_meses, sexo)
    return np.asarray(saldo, dtype=float) / factor


def rd(x):
    return f"RD$ {x:,.0f}"


def sincronizar_campo(clave, por_defecto, minimo, maximo):
    """Evita que un campo se reinicie cuando cambian otros datos.

    Si la persona todavía no lo ha tocado, sigue el valor sugerido; si ya lo tocó,
    se respeta su elección (ajustada a los límites actuales).
    """
    if not st.session_state.get(clave + "_tocado", False) or clave not in st.session_state:
        st.session_state[clave] = por_defecto
    st.session_state[clave] = min(max(st.session_state[clave], minimo), maximo)


def marcar_tocado(clave):
    st.session_state[clave + "_tocado"] = True


# ---------------------------------------------------------------- page
st.set_page_config(page_title="Simulador de pensiones AFP (RD)", page_icon="📈", layout="wide")
st.markdown(
    """
<style>
.block-container {max-width: 1180px; padding-top: 2.2rem;}
h1 {font-size: 2rem !important; font-weight: 700 !important; letter-spacing: -0.01em;}
h2, h3 {font-weight: 650 !important; letter-spacing: -0.005em;}
[data-testid="stMetric"] {
    background: #F3F7F6; border: 1px solid #E1EAE8; border-radius: 12px; padding: 12px 14px;
}
[data-testid="stMetricValue"] {font-weight: 650; color: #134E4A;}
[data-testid="stMetricLabel"] {color: #4B5563;}
[data-testid="stMetricLabel"] * {white-space: normal !important; overflow: visible !important; text-overflow: clip !important;}
[data-testid="stExpander"] {border: 1px solid #E1EAE8; border-radius: 12px;}
[data-testid="stDataFrame"] {border-radius: 10px;}
[data-testid="stSidebar"] {border-right: 1px solid #E1EAE8;}
footer {visibility: hidden;}
</style>
    """,
    unsafe_allow_html=True,
)
st.title("Simulador de pensiones AFP · República Dominicana")
st.caption(
    "Proyección personalizada del saldo y la pensión estimada según tu edad, historial salarial por etapas, "
    "aportes y supuestos de rentabilidad. Es un ejercicio educativo, no una cotización oficial de AFP."
)

media_hist, _, usa_csv_historico = cargar_parametros()
infl_hist = cargar_inflacion_anual()
if not usa_csv_historico:
    st.warning(
        "No se encontró el CSV de rentabilidad e inflación 2009–2026. La app puede funcionar sin él, "
        "pero utilizará supuestos ilustrativos (8% de rentabilidad nominal y 4% de inflación, con "
        "volatilidades supuestas), no una serie histórica de AFP. Para resultados más sólidos, "
        "sube ese CSV al mismo repositorio que app.py."
    )
nom_hist = round(float(media_hist[0]) * 100, 2)
inf_hist = round(float(media_hist[1]) * 100, 2)

with st.sidebar:
    st.header("1. Tus datos")
    fecha_nacimiento = st.date_input(
        "Fecha de nacimiento",
        value=date(ANIO_HOY - 30, date.today().month, date.today().day),
        min_value=date(ANIO_HOY - 70, date.today().month, date.today().day) + timedelta(days=1),
        max_value=date(ANIO_HOY - 18, date.today().month, date.today().day),
        help="La fecha permite calcular los meses enteros cumplidos que exige la edad actuarial.")
    edad_meses_actual = edad_en_meses(fecha_nacimiento, date.today())
    edad = edad_meses_actual // 12
    st.caption(f"Edad actual: **{edad} años y {edad_meses_actual % 12} meses** ({edad_meses_actual} meses cumplidos).")
    sexo = st.selectbox("Sexo utilizado por la tabla actuarial", ["Hombre", "Mujer"])
    sincronizar_campo("edad_ini", int(edad), 18, int(edad))
    edad_ini = st.number_input(
        "Edad a la que empezaste a cotizar", min_value=18, max_value=int(edad), step=1,
        key="edad_ini", on_change=marcar_tocado, args=("edad_ini",),
        help="Si ya llevas años cotizando, pon la edad en que empezaste. Si apenas vas a empezar, "
             "deja tu edad actual. Con esto la app sabe cuántos años llevas aportando.")
    salario = st.number_input(
        "Salario mensual con el que empezaste a cotizar (RD$)", 1_000, 1_000_000, 50_000, step=1_000,
        help="Escríbelo tal como lo ganabas y como se reportaba a la TSS en ese momento (por ejemplo, RD\\$40,000 en 2015). La app "
             "lo convierte sola a pesos de hoy usando la inflación disponible de cada año, así no tienes "
             "que hacer cuentas. Si empiezas hoy, es tu salario actual. Para pensión cuenta hasta 20 "
             "veces el salario mínimo de referencia utilizado por el modelo (tope RD\\$464,460 en pesos de 2026). El 8.4% se acredita a la cuenta individual. Los cambios posteriores (aumentos, ascensos) los "
             "pones en las etapas de abajo.")
    sincronizar_campo("salario_actual", int(salario), 1_000, 5_000_000)
    salario_actual = st.number_input(
        "Salario mensual actual (RD$ de hoy)", min_value=1_000, max_value=5_000_000, step=1_000,
        key="salario_actual", on_change=marcar_tocado, args=("salario_actual",),
        help="Tu salario mensual actual expresado en pesos de hoy. Si ya llevas años trabajando, "
             "este dato permite separar tu salario histórico de lo que ganas actualmente. Para "
             "la cotización se aplica el tope salarial correspondiente al modelo.")
    saldo0 = st.number_input(
        "Saldo actual en tu cuenta de AFP (RD$), opcional", 0, 100_000_000, 0, step=10_000,
        help="Lo que ya tienes acumulado en tu cuenta individual (lo ves en el estado de cuenta o el "
             "portal de tu AFP). Si lo pones, la app arranca desde hoy con ese saldo real, que es más "
             "exacto. Si lo dejas en 0 y ya cotizabas antes, la app reconstruye tu pasado desde que "
             "empezaste a cotizar.")
    with st.expander("Opcional: cargar mi historial mensual"):
        st.caption(
            "Solo para quien ya tiene el detalle de lo que cotizó **mes a mes** (por ejemplo, un reporte de la "
            "TSS o de su AFP). La mayoría de las personas no lo necesita: con la edad en que empezaste a cotizar "
            "y tu saldo actual alcanza. Si lo subes, la app usa tus salarios reales en lugar de reconstruirlos. "
            "Puedes descargar la plantilla aquí abajo, llenarla y subirla.")
        plantilla_hist = pd.DataFrame({
            "edad_meses": np.arange(18 * 12, edad_meses_actual + 1, dtype=int),
            "salario_cotizable": np.zeros(max(0, edad_meses_actual - 18 * 12 + 1), dtype=int),
        })
        st.download_button(
            "Descargar plantilla CSV",
            plantilla_hist.to_csv(index=False).encode("utf-8"),
            file_name="plantilla_historial_cotizaciones.csv",
            mime="text/csv"
        )
        archivo_historial = st.file_uploader(
            "Archivo CSV con tu historial",
            type=["csv"],
            help="Debe tener las columnas edad_meses y salario_cotizable, con una fila por cada mes desde que empezaste a cotizar; usa 0 si ese mes no cotizaste. edad_meses son los meses cumplidos desde tu nacimiento (por ejemplo, 23 años y 4 meses = 280)."
        )
    sincronizar_campo("edad_retiro", min(max(65, edad + 1, 55), EDAD_MAX), max(edad + 1, 55), EDAD_MAX)
    edad_retiro = st.number_input(
        "Edad de retiro proyectada", min_value=max(edad + 1, 55), max_value=EDAD_MAX, step=1,
        key="edad_retiro", on_change=marcar_tocado, args=("edad_retiro",),
        help="Edad a la que dejarías de aportar y comenzarías a cobrar. El cálculo actuarial no te permite elegir una edad final de cobro; los requisitos legales de acceso se revisan más abajo.")
    st.caption(f"Conversión actuarial proyectada: {edad_retiro} años × 12 = **{int(edad_retiro) * 12} meses** (al cumplir esa edad).")

    st.header("2. Tu salario por etapas")
    st.caption(
        "No tienes que agregar etapas si prefieres que tu salario actual se mantenga igual (en pesos de hoy) hasta el retiro. "
        "Cada etapa que agregues indica **desde qué edad cambia tu salario**. Por ejemplo, si empiezas a los 23 "
        "con RD$20,000 y a los 27 pasas a RD$40,000, la etapa de 27 años sustituye la trayectoria "
        "anterior. Entre etapas futuras tu salario se mantiene igual en pesos de hoy. "
        "Puedes introducir etapas pasadas y futuras.\n\n"
        "**Cómo escribir el salario:** si la edad de la etapa **ya pasó**, escribe lo que ganabas en "
        "ese año; la app lo convierte a pesos de hoy con el IPC disponible. Si la etapa es futura, "
        "escribe el salario en pesos de hoy (poder adquisitivo actual).")

    if "etapas" not in st.session_state:
        st.session_state.etapas = []
        st.session_state.next_id = 0

    h1, h2, h3 = st.columns([1, 2, 0.7])
    h1.caption("Desde la edad")
    h2.caption("Salario mensual (RD$)")
    borrar = None
    for e_ in st.session_state.etapas:
        c1, c2, c3 = st.columns([1, 2, 0.7], vertical_alignment="center")
        e_["edad"] = c1.number_input(
            "Edad", 18, EDAD_MAX, int(e_["edad"]), 1,
            key=f"edad_{e_['id']}", label_visibility="collapsed")
        e_["sal"] = c2.number_input(
            "Salario", 1_000, 5_000_000, int(e_["sal"]), 1_000,
            key=f"sal_{e_['id']}", label_visibility="collapsed")
        if c3.button("🗑️", key=f"del_{e_['id']}", help="Quitar esta etapa"):
            borrar = e_["id"]
    if borrar is not None:
        st.session_state.etapas = [e_ for e_ in st.session_state.etapas if e_["id"] != borrar]
        st.rerun()

    if st.button("➕ Agregar etapa", width="stretch"):
        ult = max(st.session_state.etapas, key=lambda x: x["edad"], default=None)
        st.session_state.etapas.append({
            "id": st.session_state.next_id,
            "edad": min(ult["edad"] + 5, EDAD_MAX) if ult else int(edad_ini) + 5,
            "sal": int(ult["sal"]) if ult else int(salario_actual),
        })
        st.session_state.next_id += 1
        st.rerun()

    with st.expander("¿Tuviste períodos sin cotizar?"):
        st.caption("Añade intervalos completos de edad en los que no cotizaste. Por ejemplo, desde los 28 hasta los 30 significa que no se acreditan aportes entre los cumpleaños 28 y 30. Si introdujiste tu saldo actual de AFP, los períodos anteriores a hoy ya están reflejados en ese saldo y no se descuentan otra vez.")
        if "interrupciones" not in st.session_state:
            st.session_state.interrupciones = []
            st.session_state.next_gap_id = 0
        borrar_gap = None
        for gap in st.session_state.interrupciones:
            g1, g2, g3 = st.columns([1, 1, 0.6], vertical_alignment="center")
            gap["desde"] = g1.number_input("Desde edad", 18, EDAD_MAX - 1, int(gap["desde"]), 1, key=f"gap_desde_{gap['id']}")
            gap["hasta"] = g2.number_input("Hasta edad", int(gap["desde"]) + 1, EDAD_MAX, max(int(gap["hasta"]), int(gap["desde"]) + 1), 1, key=f"gap_hasta_{gap['id']}")
            if g3.button("🗑️", key=f"gap_del_{gap['id']}", help="Quitar período"):
                borrar_gap = gap["id"]
        if borrar_gap is not None:
            st.session_state.interrupciones = [g for g in st.session_state.interrupciones if g["id"] != borrar_gap]
            st.rerun()
        if st.button("➕ Agregar período sin cotizar", key="add_gap", width="stretch"):
            st.session_state.interrupciones.append({"id": st.session_state.next_gap_id, "desde": max(edad_ini, edad), "hasta": min(max(edad_ini, edad) + 1, EDAD_MAX)})
            st.session_state.next_gap_id += 1
            st.rerun()

    st.caption("En el régimen contributivo, trabajador y empleador aportan en conjunto 9.97% (2.87% + 7.10%). A la CCI se acredita 8.0% bajo el esquema anterior a 2020 y 8.4% desde 2020; el resto financia los demás componentes del sistema. El aporte voluntario se aplica desde hoy en adelante.")
    extra = st.slider(
        "Aporte voluntario adicional (% del salario)", 0.0, 10.0, 0.0, 0.5,
        help="Dinero extra que se deposita en tu cuenta, además del aporte obligatorio acreditado a la CCI (8.4% desde 2020). Se proyecta desde hoy, no se retrotrae a tus años pasados.") / 100

    with st.expander("3. Supuestos avanzados"):
        usar_hist = st.checkbox(
            (f"Usar los promedios históricos 2009–2026 (rentabilidad {nom_hist:.2f}%, inflación {inf_hist:.2f}%)"
             if usa_csv_historico else
             f"Usar los supuestos ilustrativos (rentabilidad {nom_hist:.2f}%, inflación {inf_hist:.2f}%)"),
            usa_csv_historico)
        if usar_hist:
            nominal, inflacion = float(media_hist[0]), float(media_hist[1])
        else:
            nominal = st.number_input("Rentabilidad nominal anual esperada (%)", 4.0, 16.0, nom_hist, 0.25) / 100
            inflacion = st.number_input("Inflación anual esperada (%)", 1.0, 12.0, inf_hist, 0.25) / 100
        st.caption(
            "**Comisión AFP:** se incorpora automáticamente el calendario legal de la Ley 13-20 "
            "(0.90% en 2026, 0.85% en 2027, 0.80% en 2028 y 0.75% desde 2029). "
            f"**Retiro programado:** tasa técnica real {TASA_TECNICA:.2%} y tabla de mortalidad "
            "diferenciada por sexo, conforme a la Circular SIPEN 77-11. La AFP recalcula cada 12 meses."
        )

# ---------------------------------------------------------------- uploaded real contribution history
historial_real = None
historial_real_mapa = {}
if archivo_historial is not None:
    try:
        df_hist = pd.read_csv(archivo_historial)
        requeridas = {"edad_meses", "salario_cotizable"}
        if not requeridas.issubset(df_hist.columns):
            raise ValueError("El CSV debe contener las columnas edad_meses y salario_cotizable.")
        df_hist = df_hist[["edad_meses", "salario_cotizable"]].copy()
        df_hist["edad_meses"] = pd.to_numeric(df_hist["edad_meses"], errors="raise").astype(int)
        df_hist["salario_cotizable"] = pd.to_numeric(df_hist["salario_cotizable"], errors="raise")
        df_hist = df_hist.sort_values("edad_meses")
        if df_hist.empty:
            raise ValueError("El archivo no contiene registros.")
        if df_hist["edad_meses"].duplicated().any():
            raise ValueError("Hay meses repetidos. Debe existir una sola fila por mes.")
        if (df_hist["edad_meses"] < 18 * 12).any() or (df_hist["salario_cotizable"] < 0).any():
            raise ValueError("Revisa los meses de edad y los salarios: no pueden ser negativos y la edad debe ser de al menos 18 años.")
        if df_hist["edad_meses"].max() > edad_meses_actual:
            raise ValueError("El historial contiene meses posteriores a tu edad actual.")
        esperado = np.arange(df_hist["edad_meses"].min(), df_hist["edad_meses"].max() + 1)
        if not np.array_equal(df_hist["edad_meses"].to_numpy(), esperado):
            raise ValueError("Faltan meses dentro del historial. Incluye todos los meses y coloca 0 en salario_cotizable cuando no cotizaste.")
        historial_real = df_hist
        historial_real_mapa = dict(zip(df_hist["edad_meses"], df_hist["salario_cotizable"]))
        st.success(f"Historial cargado: {len(df_hist):,} meses, desde los {df_hist['edad_meses'].min() // 12} hasta los {df_hist['edad_meses'].max() // 12} años.")
    except Exception as exc:
        st.error(f"No pude leer el historial de cotizaciones: {exc}")
        historial_real = None
        historial_real_mapa = {}

edad = int(edad)
edad_ini = int(edad_ini)
edad_retiro = int(edad_retiro)
edad_retiro_meses = edad_retiro * 12  # retiro proyectado exactamente al cumplir esa edad
n_aporte = edad_retiro - edad_ini      # años aproximados desde inicio hasta retiro
n_tot = EDAD_MAX - edad_ini            # trayectoria salarial completa hasta los 70
anio_ini = fecha_nacimiento.year + edad_ini  # año calendario en que cumplió la edad de inicio


def a_pesos_de_hoy(monto, anio_origen):
    """Lleva un monto de un año pasado a pesos de hoy con la inflación real de cada año.

    Para los años que no están en el CSV usa la inflación promedio supuesta.
    """
    f = 1.0
    for y in range(anio_origen + 1, ANIO_HOY + 1):
        f *= 1 + infl_hist.get(y, inflacion)
    return monto * f


# ---------------------------------------------------------------- salary path
# sal_full[k]: salario a la edad edad_ini + k, expresado en pesos de hoy.
validas = pd.DataFrame(st.session_state.etapas, columns=["id", "edad", "sal"])
et = validas[(validas["edad"] > edad_ini) & (validas["edad"] <= EDAD_MAX)]
et = et.drop_duplicates("edad", keep="last")

# Etapas pasadas: el usuario las escribe en pesos de ese año y se convierten a pesos de hoy.
# Etapas de hoy en adelante: ya vienen en pesos de hoy.
mapa = {}
conversiones = []
for e_, sv in zip(et["edad"], et["sal"]):
    e_, sv = int(e_), float(sv)
    if e_ < edad:
        anio_e = fecha_nacimiento.year + e_
        sv_hoy = a_pesos_de_hoy(sv, anio_e)
        conversiones.append((e_, anio_e, sv, sv_hoy))
    else:
        sv_hoy = sv
    mapa[e_] = sv_hoy
# El salario actual es el punto de partida de la proyección futura.
mapa[edad] = float(salario_actual)
conversiones.sort()
if len(mapa) < len(validas):
    st.info("Algunas etapas se ignoraron (edad repetida, o fuera del rango "
            "entre la edad en que empezaste a cotizar y 70).")

sal_ini_hoy = a_pesos_de_hoy(salario, anio_ini)


def construir_trayectoria_salarial():
    """Salario anual en pesos de hoy según las etapas declaradas.

    Entre etapas el salario se mantiene constante (no se supone crecimiento real).
    """
    resultado = []
    actual = sal_ini_hoy
    for k in range(n_tot):
        edad_tramo = edad_ini + k
        if edad_tramo in mapa:
            actual = mapa[edad_tramo]
        resultado.append(actual)
    return resultado


sal_full = construir_trayectoria_salarial()

if max(sal_full[:n_aporte], default=0) > TOPE:
    st.info(f"Los salarios por encima del tope cotizable de 2026 ({rd(TOPE)}) se limitan a ese monto para calcular los aportes.")

# ---------------------------------------------------------------- simulation
# Con saldo actual se proyecta desde la edad actuarial exacta de hoy.
# Sin saldo, se reconstruye desde la edad declarada de inicio (aproximación).
if saldo0 > 0:
    sim_ini_meses = edad_meses_actual
elif historial_real is not None:
    sim_ini_meses = int(historial_real["edad_meses"].min())
else:
    sim_ini_meses = edad_ini * 12
sim_ini = sim_ini_meses / 12


def tramos_sin_cotizar_meses():
    """Devuelve intervalos [inicio, fin) expresados en meses de edad."""
    tramos = []
    for g in st.session_state.get("interrupciones", []):
        desde = int(g["desde"])
        hasta = int(g["hasta"])
        if hasta > desde:
            tramos.append((desde * 12, hasta * 12))
    return tramos


def tramo_mensual(hasta_edad, trayectoria_salario=None):
    """Salario cotizable real por mes; admite historial mensual cargado."""
    fin_meses = int(hasta_edad) * 12
    salarios = []
    gaps = tramos_sin_cotizar_meses()
    salario_path = sal_full if trayectoria_salario is None else trayectoria_salario
    for mes in range(sim_ini_meses, fin_meses):
        edad_entera = mes // 12
        idx = int(edad_entera - edad_ini)
        salario_mes = float(salario_path[idx]) if 0 <= idx < len(salario_path) else float(salario_actual)
        # Si se cargó un historial real y no se indicó saldo CCI, se sustituyen
        # los salarios reconstruidos de los meses históricos por los del archivo.
        if saldo0 <= 0 and historial_real is not None and mes < edad_meses_actual:
            salario_original = historial_real_mapa.get(mes, 0.0)
            anio_mes = fecha_nacimiento.year + (fecha_nacimiento.month - 1 + mes) // 12
            salario_mes = a_pesos_de_hoy(float(salario_original), anio_mes)
        if any(inicio <= mes < fin for inicio, fin in gaps):
            # El archivo mensual prevalece para el pasado; los intervalos
            # declarados se aplican al resto de la trayectoria.
            if not (saldo0 <= 0 and historial_real is not None and mes < edad_meses_actual):
                salario_mes = 0.0
        salarios.append(salario_mes)
    return tuple(salarios)


tasa_aporte = extra  # aporte voluntario adicional; el obligatorio varía según el año
salarios_mensuales = tramo_mensual(edad_retiro)
meses_simulados = len(salarios_mensuales)
anios_sim = int(np.ceil(meses_simulados / 12))
if saldo0 > 0:
    anio_inicio_sim, mes_inicio_sim = ANIO_HOY, date.today().month
else:
    anio_inicio_sim = fecha_nacimiento.year + (fecha_nacimiento.month - 1 + sim_ini_meses) // 12
    mes_inicio_sim = (fecha_nacimiento.month - 1 + sim_ini_meses) % 12 + 1
saldo, tray, factor_ipc_retiro, aportes_modelados = simular(
    saldo0, salarios_mensuales, tasa_aporte, nominal, inflacion,
    anio_inicio_sim, mes_inicio_sim,
    meses_pre_hoy=max(0, edad_meses_actual - sim_ini_meses))
pension = pension_retiro_programado(saldo, edad_retiro_meses, sexo)
pension_nominal = pension * factor_ipc_retiro
idx_sal_final = min(max(edad_retiro - 1 - edad_ini, 0), len(sal_full) - 1)
sal_final = float(min(sal_full[idx_sal_final], TOPE))
tasa = pension / sal_final
real_equiv = (1 + nominal) / (1 + inflacion) - 1

# ---------------------------------------------------------------- assumptions summary
st.subheader("Lo que estás asumiendo")
a2, a3 = st.columns(2)
a2.metric("Rentabilidad esperada del fondo", f"{nominal:.2%} nominal", f"≈ {real_equiv:.1%} real", delta_color="off")
a3.metric("Inflación anual esperada", f"{inflacion:.2%}")
st.caption(
    "**Nominal** = en pesos de cada año, con la inflación incluida. **Real** = descontando la inflación, "
    "es decir, lo que realmente puedes comprar. El saldo y la pensión se calculan en pesos reales; "
    "la simulación conserva además la inflación de cada trayectoria para estimar su equivalente nominal."
)
meses_gap_unicos = set()
for inicio, fin in tramos_sin_cotizar_meses():
    meses_gap_unicos.update(range(max(inicio, sim_ini_meses), min(fin, edad_retiro_meses)))
meses_interrupcion = len(meses_gap_unicos)
if meses_interrupcion:
    st.info(f"Se han incluido **{meses_interrupcion:,} meses sin cotizar** dentro del período proyectado. Durante esos meses no se acredita el aporte obligatorio ni el voluntario.")

if edad_ini < edad:
    if saldo0 <= 0:
        st.warning("Para una estimación mucho más confiable, introduce el saldo actual de tu CCI. Sin ese dato, los aportes y rendimientos anteriores se reconstruyen con supuestos, no con el historial real de tu AFP.")
    lineas = [
        f"- Tu salario inicial de **{rd(salario)}** en {anio_ini} equivale a "
        f"**{rd(sal_ini_hoy)}** en pesos de {ANIO_HOY}."
    ]
    for e_, anio_e, orig, hoy in conversiones:
        lineas.append(
            f"- Tu salario de {rd(orig)} a los {e_} años ({anio_e}) equivale a "
            f"**{rd(hoy)}** en pesos de {ANIO_HOY}.")
    st.info("💱 **Tus salarios pasados, convertidos a pesos de hoy** (con la inflación real de cada año)\n\n"
            + "\n".join(lineas))
    sin_dato = [y for y in range(anio_ini + 1, ANIO_HOY + 1) if y not in infl_hist]
    if sin_dato:
        st.caption(
            f"No tengo la inflación real de {min(sin_dato)}–{max(sin_dato)}; para esos años la app usa la "
            f"inflación promedio ({inflacion:.2%}), así que esa parte de la conversión es aproximada.")
    if saldo0 > 0:
        st.caption(
            f"Empezaste a cotizar a los {edad_ini} años. Como pusiste tu saldo actual, la simulación "
            "arranca desde hoy con ese saldo real.")
    else:
        st.caption(
            f"Empezaste a cotizar a los {edad_ini} años. Como no pusiste tu saldo actual, la app "
            "reconstruye tus años pasados con rentabilidades simuladas (no las reales de esos años). "
            "Si conoces tu saldo, ponlo para más exactitud.")

# ---------------------------------------------------------------- contribution history
if historial_real is not None:
    with st.expander("Tu historial de cotizaciones mes a mes", expanded=True):
        hist_vista = historial_real.copy()
        hist_vista["edad"] = hist_vista["edad_meses"] / 12
        hist_vista["salario_en_pesos_de_hoy"] = [
            a_pesos_de_hoy(float(row.salario_cotizable),
                           fecha_nacimiento.year + (fecha_nacimiento.month - 1 + int(row.edad_meses)) // 12)
            for row in hist_vista.itertuples()
        ]
        hist_vista["aporte_estimado_a_CCI"] = [
            float(row.salario_en_pesos_de_hoy) *
            (APORTE_CCI_ANTERIOR if (fecha_nacimiento.year + (fecha_nacimiento.month - 1 + int(row.edad_meses)) // 12) < 2020 else APORTE_BASE)
            for row in hist_vista.itertuples()
        ]
        hist_anual = hist_vista.assign(
            anio=[fecha_nacimiento.year + (fecha_nacimiento.month - 1 + int(m)) // 12 for m in hist_vista["edad_meses"]]
        ).groupby("anio", as_index=False).agg(
            meses_cotizados=("salario_cotizable", lambda s: int((s > 0).sum())),
            salario_cotizable_promedio=("salario_en_pesos_de_hoy", lambda s: s[s > 0].mean() if (s > 0).any() else 0),
            aporte_cci_estimado=("aporte_estimado_a_CCI", "sum"),
        )
        st.caption("Este resumen parte del archivo mensual que cargaste. Los salarios históricos se convierten a pesos de hoy; el aporte a CCI se estima con la tasa aplicable del modelo. No sustituye una certificación de la TSS ni el estado de cuenta de tu AFP.")
        st.dataframe(
            hist_anual.rename(columns={
                "anio": "Año", "meses_cotizados": "Meses con cotización",
                "salario_cotizable_promedio": "Salario cotizable promedio (RD$ de hoy)",
                "aporte_cci_estimado": "Aporte estimado a CCI (RD$ de hoy)"
            }).assign(
                **{"Salario cotizable promedio (RD$ de hoy)": lambda d: d["Salario cotizable promedio (RD$ de hoy)"].map(rd),
                   "Aporte estimado a CCI (RD$ de hoy)": lambda d: d["Aporte estimado a CCI (RD$ de hoy)"].map(rd)}
            ), hide_index=True, width="stretch"
        )
        if saldo0 > 0:
            st.info("Como introdujiste tu saldo actual, la proyección de pensión parte de ese saldo. El historial se muestra para consulta y no se vuelve a sumar, para evitar duplicar aportes.")
        else:
            st.info("La proyección utiliza los salarios mensuales de este archivo para reconstruir las cotizaciones pasadas. Los rendimientos de esos meses siguen siendo simulados porque el archivo contiene salarios, no rendimientos mensuales reales.")

# ---------------------------------------------------------------- results
st.subheader(f"Resultado a los {edad_retiro} años ({meses_simulados:,} meses proyectados de acumulación)")
c1, c2, c3, c4 = st.columns(4)
c1.metric(
    "Pensión mensual (mediana)", rd(np.median(pension)),
    help="Simulamos 10,000 futuros posibles. La mediana es el resultado del medio: en la mitad "
         "de los futuros cobras más que esto y en la otra mitad cobras menos. Es una pensión "
         "'típica', no la mejor ni la peor.")
c2.metric(
    "Tasa de reemplazo", f"{np.median(tasa):.1%}",
    help="Qué parte de tu último salario cubre tu pensión. Si es 40%, por cada RD\\$100 que ganabas "
         "trabajando cobras RD\\$40 de pensión.")
c3.metric(
    "Prob. de superar 40%", f"{(tasa > 0.40).mean():.1%}",
    help="De los 10,000 futuros simulados, en qué porcentaje tu pensión es más del 40% de tu último "
         "salario. 40% es un umbral de referencia de esta app: si la probabilidad es alta, es muy "
         "probable que tu pensión cubra una parte importante de tu sueldo.")
c4.metric(
    "Prob. bajo la pensión mínima", f"{(pension < PENSION_MINIMA).mean():.1%}",
    help="En qué porcentaje de los futuros simulados tu pensión queda por debajo de la pensión mínima actual (RD\\$16,993 al mes).")

factor_ipc_mediano = float(np.median(factor_ipc_retiro))
nominal_p50 = float(np.median(pension_nominal))
st.caption(
    f"La pensión inicial se estima con el factor actuarial de retiro programado a los {edad_retiro} años "
    f"({edad_retiro_meses} meses actuariales), usando la tabla de mortalidad de {sexo.lower()} y "
    f"una tasa técnica real de {TASA_TECNICA:.2%}. No se supone una edad de fallecimiento ni una fecha fija de término. "
    f"Los resultados principales están en **pesos de hoy**. La columna nominal convierte cada trayectoria "
    f"a los pesos corrientes estimados del año de retiro usando la inflación acumulada simulada en esa misma trayectoria. "
    f"Por eso la pensión mediana equivale aproximadamente a {rd(nominal_p50)} nominales al retirarte "
    f"(factor mediano de precios: {factor_ipc_mediano:.2f}x)."
)


pcts = [10, 50, 90]
labels_pct = ["P10 · Conservador", "P50 · Central", "P90 · Favorable"]
tabla = pd.DataFrame({
    "Escenario": labels_pct,
    "Saldo final (RD$ de hoy)": [rd(v) for v in np.percentile(saldo, pcts)],
    "Pensión mensual (RD$ de hoy)": [rd(v) for v in np.percentile(pension, pcts)],
    "Pensión nominal al retiro": [rd(v) for v in np.percentile(pension_nominal, pcts)],
    "Último salario nominal": [rd(v) for v in np.percentile(sal_final * factor_ipc_retiro, pcts)],
    "Tasa de reemplazo": [f"{v:.1%}" for v in np.percentile(tasa, pcts)],
})
st.dataframe(tabla, hide_index=True, width="stretch")
st.caption(
    f"Último salario cotizable estimado: {rd(sal_final)} al mes (pesos de hoy). "
    "P10 representa un resultado conservador y P90 uno favorable; no son garantías ni límites absolutos."
)

# ---------------------------------------------------------------- requisitos legales (Res. SIPEN 72-03)
def contar_meses_cotizados():
    """Meses cotizados proyectados hasta el retiro (descuenta los períodos sin cotizar)."""
    inicio = int(historial_real["edad_meses"].min()) if historial_real is not None else edad_ini * 12
    huecos = tramos_sin_cotizar_meses()
    total = 0
    for mes in range(inicio, edad_retiro_meses):
        if historial_real is not None and mes < edad_meses_actual:
            if historial_real_mapa.get(mes, 0) > 0:
                total += 1
        elif not any(a <= mes < b for a, b in huecos):
            total += 1
    return total


meses_cot = contar_meses_cotizados()
pension_mediana_req = float(np.median(pension))
req_vejez = edad_retiro >= 60 and meses_cot >= 360
req_anticipada = edad_retiro >= 55 and pension_mediana_req > 1.5 * PENSION_MINIMA
req_fondo = edad_retiro >= 65 and meses_cot >= 300

st.subheader("¿Cumplirías los requisitos para pensionarte?")
st.caption(
    f"Con tus datos proyectas **{meses_cot:,} meses cotizados** ({meses_cot / 12:.1f} años) "
    f"al retirarte a los {edad_retiro} años.")
filas_req = [
    {"Vía": "Pensión por vejez",
     "Requisito": "60 años o más y 360 meses cotizados",
     "¿Lo cumples?": "✅ Sí" if req_vejez else "❌ No"},
    {"Vía": "Vejez anticipada",
     "Requisito": "55 años o más y un fondo que dé una pensión superior en 50% a la pensión mínima",
     "¿Lo cumples?": "✅ Sí" if req_anticipada else "❌ No"},
    {"Vía": "Pensión mínima con apoyo del Fondo de Solidaridad",
     "Requisito": "65 años o más y 300 meses cotizados (afiliados de bajos ingresos cuyo saldo no alcanza)",
     "¿Lo cumples?": "✅ Sí" if req_fondo else "❌ No"},
]
st.dataframe(pd.DataFrame(filas_req), hide_index=True, width="stretch")
if req_vejez or req_anticipada:
    st.success("Con estos supuestos tendrías al menos una vía para pensionarte con el saldo de tu cuenta.")
elif req_fondo:
    st.info("Con estos supuestos no cumples las vías ordinarias, pero podrías acceder a la pensión mínima con apoyo del Fondo de Solidaridad si tu saldo no alcanza.")
else:
    st.warning("Con estos supuestos no cumples ninguna de las vías. Prueba retirarte más tarde, reducir los períodos sin cotizar o aumentar tu aporte voluntario.")
st.caption(
    "Fuente: Resolución SIPEN 72-03 (artículos 3, 4 y 7). Para la vía anticipada se compara tu pensión mediana "
    "proyectada, en pesos de hoy, con la pensión mínima actual (RD$16,993). Confirma los requisitos vigentes con tu AFP.")

# Lectura sencilla del resultado y poder adquisitivo
pension_p50 = float(np.median(pension))
tasa_p50 = float(np.median(tasa))
nominal_p50 = float(np.median(pension_nominal))
aporte_total_p50 = float(aportes_modelados)
saldo_p50 = float(np.median(saldo))
ganancia_neta_modelada = saldo_p50 - float(saldo0) - aporte_total_p50

st.markdown("### ¿Qué significa este resultado en la práctica?")
st.info(
    f"Con los supuestos que seleccionaste, el escenario central estima una pensión inicial de "
    f"**{rd(pension_p50)} mensuales en pesos de hoy**. Eso equivale aproximadamente al "
    f"**{tasa_p50:.1%} de tu último salario cotizable**. En otras palabras, por cada RD$100 "
    f"de salario final, recibirías alrededor de RD$ {tasa_p50 * 100:,.0f} de pensión inicial."
)
pp1, pp2, pp3 = st.columns(3)
pp1.metric("Poder adquisitivo de hoy", rd(pension_p50), help="Es la cifra más útil para comparar con tus gastos actuales: descuenta la inflación futura estimada.")
pp2.metric("Monto nominal estimado al retiro", rd(nominal_p50), help="Es el monto en pesos corrientes del año de retiro. Será mayor por la inflación, pero no significa que podrás comprar más.")
pp3.metric("Aumento estimado de precios", f"{factor_ipc_mediano:.2f} veces", help="Factor mediano de inflación acumulada desde hoy hasta el retiro.")
st.caption(
    f"Ejemplo: aunque el estado futuro pudiera mostrar cerca de **{rd(nominal_p50)} al mes**, "
    f"su capacidad de compra sería parecida a **{rd(pension_p50)} de hoy**. Para planificar gastos, "
    "compara siempre los valores en pesos de hoy."
)

# ---------------------------------------------------------------- cost of living gap
st.subheader("¿Te alcanzaría para el nivel de vida que quieres?")
st.caption(
    "Escribe cuánto dinero quisieras tener cada mes cuando te retires, en pesos de hoy "
    "(por ejemplo, lo que gastas ahora o lo que te gustaría gastar). La aplicación compara ese monto con tu pensión estimada."
)
costo_vida = st.number_input(
    "Costo de vida mensual que quieres tener al retirarte (RD$ de hoy)",
    min_value=0, max_value=5_000_000, value=None, step=5_000,
    key="costo_vida_deseado", placeholder="Ej.: 60,000",
    help="Usa pesos de hoy, no pesos del futuro: la aplicación ya descuenta la inflación para que la comparación sea justa. "
         "Piensa en todo lo que necesitarías cada mes: vivienda, comida, transporte, salud y ocio."
)
if costo_vida:
    meta_mensual = float(costo_vida)
    pen_p10, pen_p50_cv, pen_p90 = np.percentile(pension, [10, 50, 90])
    brecha = meta_mensual - float(pen_p50_cv)
    prob_cubrir = float((pension >= meta_mensual).mean())
    cobertura = float(pen_p50_cv) / meta_mensual
    cv1, cv2 = st.columns(2)
    cv1.metric("Lo que quieres gastar al mes", rd(meta_mensual))
    cv2.metric("Tu pensión estimada (mediana)", rd(pen_p50_cv))
    cv3, cv4 = st.columns(2)
    if brecha > 0:
        cv3.metric("Lo que te faltaría al mes", rd(brecha))
    else:
        cv3.metric("Lo que te sobraría al mes", rd(-brecha))
    cv4.metric(
        "Probabilidad de cubrirlo", f"{prob_cubrir:.1%}",
        help="De los 10,000 futuros simulados, en qué porcentaje tu pensión es igual o mayor a lo que quieres gastar."
    )
    if brecha > 0:
        factor_cv = factor_actuarial_retiro_programado(int(edad_retiro) * 12, sexo)
        capital_extra = brecha * factor_cv
        st.warning(
            f"Tu pensión estimada cubriría el **{cobertura:.0%}** de lo que quieres gastar. "
            f"Te faltarían unos **{rd(brecha)} al mes** (en pesos de hoy). "
            f"Para cubrir esa diferencia solo con tu cuenta individual necesitarías acumular unos "
            f"**{rd(capital_extra)} adicionales** (en pesos de hoy) al momento del retiro."
        )
        st.caption(
            "Algunas formas de acercarte: retirarte más tarde, aumentar tu aporte voluntario o reducir los períodos "
            "sin cotizar (puedes probarlo en el panel izquierdo), o complementar tu pensión con ahorro o inversión propios."
        )
    else:
        st.success(
            f"Con los supuestos actuales, tu pensión estimada cubriría el **{cobertura:.0%}** de lo que quieres gastar "
            f"y te sobrarían unos **{rd(-brecha)} al mes** (en pesos de hoy). "
            "Recuerda que es el escenario central: revisa también el conservador."
        )
    fig, ax = plt.subplots(figsize=(8, 4))
    etiquetas = ["Escenario\nconservador", "Escenario\ncentral", "Escenario\nfavorable"]
    valores = [float(pen_p10), float(pen_p50_cv), float(pen_p90)]
    tope_y = max(valores + [meta_mensual]) * 1.3
    for i, v in enumerate(valores):
        alcanza = v >= meta_mensual
        ax.bar(i, v, color=VERDE if alcanza else "#5B9A94", width=0.72, zorder=3)
        # monto y porcentaje de la meta sobre la barra
        # evita que la línea de la meta cruce el texto de la barra
        y_txt = next((c for c in (v / 2, v * 0.25, v * 0.75, v * 0.12)
                      if abs(c - meta_mensual) >= tope_y * 0.09), v / 2)
        ax.text(i, y_txt, f"RD$ {v:,.0f}\n{v / meta_mensual:.0%} de tu meta",
                ha="center", va="center", color="white", fontsize=9.5, fontweight="bold", zorder=4)
        if not alcanza:
            ax.bar(i, meta_mensual - v, bottom=v, width=0.72, color="#FEF3C7",
                   edgecolor="#F59E0B", hatch="//", linewidth=0.8, zorder=2)
            falta = meta_mensual - v
            if falta > tope_y * 0.12:
                ax.text(i, v + falta / 2, f"Faltan RD$ {falta:,.0f}", ha="center", va="center",
                        color="#92400E", fontsize=9, fontweight="bold", zorder=4)
    ax.axhline(meta_mensual, color="#F59E0B", lw=2, ls="--", zorder=5,
               label=f"Tu meta: RD$ {meta_mensual:,.0f} al mes")
    ax.legend(loc="upper left", fontsize=10)
    ax.set_xticks(range(3))
    ax.set_xticklabels(etiquetas)
    ax.set_xlim(-0.6, 2.6)
    ax.set_ylim(0, tope_y)
    ax.set_ylabel("RD$ al mes (de hoy)")
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax.set_title("Tu pensión frente a lo que quieres gastar")
    ax.grid(axis="x", visible=False)
    fig.tight_layout()
    st.pyplot(fig)
    plt.close(fig)
    st.caption(
        "**Cómo leerlo:** el escenario central es el resultado del medio. El conservador es un resultado malo pero posible "
        "(solo 1 de cada 10 futuros simulados sale peor) y el favorable es uno bueno (solo 1 de cada 10 sale mejor). "
        "La zona rayada es lo que faltaría para llegar a tu meta."
    )
    st.caption(
        "Es una estimación educativa con los supuestos que elegiste: no garantiza un resultado ni es una recomendación financiera."
    )

cap1, cap2 = st.columns(2)
cap1.metric("Aportes modelados acumulados", rd(aporte_total_p50), help="Suma de aportes obligatorios y voluntarios que el modelo acredita durante el período simulado. No incluye el saldo inicial.")
cap2.metric("Intereses que generan tus aportes", rd(ganancia_neta_modelada), help="Son los intereses (rendimientos) que genera tu dinero por estar invertido en el fondo, sin contar lo que tú pones. Ya está descontado lo que cobra la AFP y el efecto de la inflación, así que se expresa en pesos de hoy. Ejemplo: si en total aportas RD\\$2 millones y tu saldo final es de RD\\$5 millones, los intereses generados son RD\\$3 millones. Es el resultado de un escenario típico (la mediana).")
st.caption("Si ingresaste tu saldo actual, los aportes modelados corresponden únicamente al período futuro desde hoy. Si no lo ingresaste, incluyen la reconstrucción desde el inicio declarado o desde el primer mes del archivo cargado.")

g1, g2 = st.columns(2)
with g1:
    fig, ax = plt.subplots(figsize=(6, 4))
    edades = np.array([sim_ini + min(12 * i, meses_simulados) / 12
                       for i in range(tray.shape[1])])
    p5, p25, p50, p75, p95 = np.percentile(tray, [5, 25, 50, 75, 95], axis=0) / 1e6
    ax.fill_between(edades, p5, p95, color=VERDE, alpha=0.18, label="P5–P95")
    ax.fill_between(edades, p25, p75, color=VERDE, alpha=0.40, label="P25–P75")
    ax.plot(edades, p50, lw=2, color=VERDE_OSCURO, label="Mediana")
    ax.set_xlabel("Edad")
    ax.set_ylabel("Saldo (millones de RD$ de hoy)")
    ax.set_title("Evolución del saldo")
    ax.legend()
    fig.tight_layout()
    st.pyplot(fig)
    plt.close(fig)
with g2:
    fig, ax = plt.subplots(figsize=(6, 4))
    ax.hist(pension, bins=60, color=VERDE, alpha=0.85)
    ax.axvline(np.median(pension), color="k", ls="--", label="Mediana")
    ax.set_xlabel("Pensión mensual (RD$ de hoy)")
    ax.set_ylabel("Número de simulaciones")
    ax.set_title("Distribución de la pensión")
    ax.legend()
    fig.tight_layout()
    st.pyplot(fig)
    plt.close(fig)

# ---------------------------------------------------------------- contribution sensitivity
with st.expander("¿Cuánto cambiaría si aportas 1 punto porcentual adicional?"):
    tasa_aporte_extra = tasa_aporte + 0.01
    saldo_extra, _, ipc_extra, _ = simular(
        saldo0, salarios_mensuales, tasa_aporte_extra, nominal, inflacion,
        anio_inicio_sim, mes_inicio_sim,
        meses_pre_hoy=max(0, edad_meses_actual - sim_ini_meses))
    pension_extra = pension_retiro_programado(saldo_extra, edad_retiro_meses, sexo)
    cambio_extra = (np.median(pension_extra) / max(np.median(pension), 1e-9) - 1) * 100
    k1, k2, k3 = st.columns(3)
    k1.metric("Aporte actual a la CCI", f"{APORTE_BASE + tasa_aporte:.2%} → {APORTE_BASE + tasa_aporte_extra:.2%}")
    k2.metric("Pensión mediana actual", rd(np.median(pension)))
    k3.metric("Pensión con +1 p.p.", rd(np.median(pension_extra)), f"{cambio_extra:+.1f}%")
    st.caption("Comparación con los mismos escenarios aleatorios de rentabilidad e inflación; solo cambia el aporte acreditado a la cuenta individual.")

# ---------------------------------------------------------------- compare retirement ages
st.subheader("¿Y si te retiras a otra edad?")
st.caption(
    "Mismos supuestos, cambiando solo la edad de retiro. En cada edad se calcula el factor actuarial "
    "correspondiente; no se impone una edad final de cobro."
)

edades_comp = sorted({e for e in [55, 60, 62, 65, 67, 70, edad_retiro] if max(edad + 1, 55) <= e <= EDAD_MAX})
filas = []
meds = []
for e in edades_comp:
    salarios_e = tramo_mensual(e)
    s, _, ipc_e, _ = simular(saldo0, salarios_e, tasa_aporte, nominal, inflacion,
                          anio_inicio_sim, mes_inicio_sim,
                          meses_pre_hoy=max(0, edad_meses_actual - sim_ini_meses))
    p = pension_retiro_programado(s, e * 12, sexo)
    sal_e = float(min(sal_full[e - edad_ini - 1], TOPE))
    t = p / sal_e
    meds.append(np.median(p))
    filas.append({
        "Edad de retiro": f"{e} años" + (" ← la tuya" if e == edad_retiro else ""),
        "Años de aporte": e - edad_ini,
        "Factor actuarial": factor_actuarial_retiro_programado(e * 12, sexo),
        "Pensión mensual (mediana)": rd(np.median(p)),
        "Tasa de reemplazo (mediana)": f"{np.median(t):.1%}",
        "Prob. de superar 40%": f"{(t > 0.40).mean():.1%}",
    })

st.dataframe(pd.DataFrame(filas), hide_index=True, width="stretch")

fig, ax = plt.subplots(figsize=(8, 3.5))
ax.plot(edades_comp, meds, marker="o", lw=2, label="Pensión mediana")
ax.set_xlabel("Edad de retiro")
ax.set_ylabel("Pensión mensual mediana (RD$ de hoy)")
ax.set_title("Pensión según la edad de retiro")
ax.legend()
fig.tight_layout()
st.pyplot(fig)
plt.close(fig)

# ---------------------------------------------------------------- explanations
with st.expander("¿Hasta cuándo se cobra la pensión en República Dominicana?"):
    st.markdown(
        """
Al pensionarte por vejez en el régimen contributivo existen dos modalidades principales:

**1. Renta vitalicia (con una compañía de seguros)**
- El afiliado contrata una renta con una aseguradora, que asume el riesgo de longevidad conforme al contrato y la normativa aplicable.
- El pago se mantiene durante la vida del pensionado, de acuerdo con las condiciones de la póliza.

**2. Retiro programado (con tu AFP)**
- El saldo permanece en la cuenta individual y la AFP paga la pensión con cargo a ese saldo.
- La pensión inicial se calcula dividiendo el saldo entre el capital necesario por unidad de pensión, un factor actuarial que considera edad en meses cumplidos, probabilidades de supervivencia y tasa técnica.
- No puedes escoger una edad final para que la AFP deje de pagarte. La tabla actuarial no predice la fecha de muerte de una persona; pondera estadísticamente los pagos futuros.
- La AFP debe recalcular el monto cada 12 meses utilizando el saldo de la cuenta en esa fecha y la nueva edad actuarial.
- Si el pensionado fallece, el saldo que permanezca en la cuenta se tramita conforme a las reglas aplicables a los beneficiarios/herederos.

**Cómo lo calcula esta aplicación:**
- Utiliza la tabla de mortalidad de activos EMSS 1997 publicada en la Circular SIPEN 77-11, diferenciada por sexo.
- Aplica la tasa técnica real anual del 5% establecida en esa circular.
- Convierte la edad a meses enteros cumplidos y calcula el factor `rp(13)` de la Resolución 334-12, con la corrección de la Resolución 337-12.
- Incluye el pago adicional de Navidad mediante el factor de 13 pagos.
- El resultado es una estimación educativa de la pensión inicial. No reproduce validaciones internas, datos particulares ni todos los controles operativos que aplica una AFP.

*Fuentes: Ley 87-01, art. 54; Decreto 969-02; Resoluciones SIPEN 334-12 y 337-12; Circular SIPEN 77-11.*
        """
    )

with st.expander("¿Cómo funciona y cuáles son sus límites?"):
    st.markdown(
        """
- **Modelo:** cada mes se aplica el rendimiento real simulado y la comisión sobre saldo. El aporte obligatorio acreditado a la CCI es 8.0% antes de 2020 y 8.4% desde 2020; el aporte voluntario que declares se aplica desde hoy. Los meses incluidos en períodos sin cotizar reciben cero aportes.
- **Azar:** se simulan 10,000 futuros de rentabilidad nominal e inflación como normales correlacionadas. Si no está el CSV histórico 2009–2026 en el repositorio, se usan supuestos ilustrativos editables (8% nominal y 4% de inflación), no datos observados.
- **Pesos de hoy:** los salarios de 1991–2008 usan la serie de IPC proporcionada e incorporada en el código. Para 2009–2026 se usa el CSV histórico si lo agregas al repositorio; si falta, la app usa la inflación supuesta y lo advierte.
- **Pensión:** el saldo se convierte mediante el factor actuarial `rp(13)` de SIPEN, con tabla de mortalidad, tasa técnica del 5% real y pago de Navidad. La pensión se recalcula cada 12 meses en la realidad; esta app estima la pensión inicial, no simula los futuros recálculos con rendimientos reales observados.
- **Límites:** los salarios se introducen por etapas de edad, no mediante el historial mensual certificado de TSS. Entre etapas futuras el salario se mantiene constante en pesos de hoy; cada etapa futura sustituye el salario proyectado a partir de esa edad. Las interrupciones se introducen por intervalos de años completos, no por meses exactos. Si pones tu saldo actual, la simulación parte de ese saldo y no vuelve a reconstruir ni descontar los períodos históricos. Si no lo pones, la reconstrucción de aportes y rendimientos pasados es aproximada. Antes de 2020 no se modela la antigua comisión sobre aportes. El tope salarial se mantiene constante en pesos reales de 2026. Los rendimientos futuros son escenarios estadísticos, no una garantía.
        """
    )

with st.expander("¿Qué significa cada control de la izquierda?"):
    st.markdown(
        """
**1. Tus datos**
- **Fecha de nacimiento:** permite calcular la edad actual en años y meses cumplidos. La edad actuarial se convierte internamente a meses enteros.
- **Sexo:** selecciona la tabla de mortalidad correspondiente.
- **Edad de retiro:** edad proyectada en años; para el cálculo actuarial la app la convierte a meses (por ejemplo, 65 años = 780 meses). La fecha proyectada corresponde al cumpleaños en que se alcanza esa edad.
- **Edad a la que empezaste a cotizar:** si ya llevas años aportando, pon cuándo empezaste. Con eso
  la app calcula tus años de cotización.
- **Salario con el que empezaste a cotizar:** tu sueldo de ese momento, tal como lo ganabas entonces.
  La app lo convierte a pesos de hoy con la inflación real de cada año. Para la cuenta se considera
  hasta el tope salarial de 20 veces el salario mínimo de referencia utilizado por el modelo. El código no aplica un piso salarial mínimo.
- **Saldo actual en tu cuenta de AFP:** opcional. Si lo pones, la simulación arranca desde hoy con
  ese saldo (más exacto). Está en el estado de cuenta de tu AFP.

**2. Tu salario y trayectoria laboral**
- **Salario inicial:** lo que ganabas cuando comenzaste a cotizar. Si es un salario histórico, se convierte a pesos de hoy usando el IPC disponible.
- **Salario actual:** tu remuneración actual en pesos de hoy; es el punto de partida de la proyección futura.
- **Etapas salariales:** cada etapa indica desde qué edad cambia el salario. Para edades pasadas, escribe el salario nominal que ganabas en ese momento; la app lo convierte a pesos de hoy. Para edades futuras, escribe el salario en pesos de hoy.
- **Períodos sin cotizar:** intervalos de edades completas en los que no se acredita aporte. Si incluyes el saldo actual de tu AFP, no se vuelve a descontar ningún período pasado, porque ya está incorporado en ese saldo.
- **Aporte voluntario:** dinero extra, como porcentaje de tu salario, además del aporte obligatorio que entra a tu cuenta individual. El aporte voluntario se proyecta desde hoy; no se aplica retroactivamente.

**3. Supuestos avanzados**
- **Rentabilidad nominal:** lo que rinde el fondo en pesos de cada año. Si incluyes el CSV histórico 2009–2026 en el repositorio, se calculan los promedios y la volatilidad a partir de él; de lo contrario se muestran supuestos ilustrativos editables.
- **Inflación:** cuánto suben los precios. Rentabilidad real ≈ (1 + nominal) ÷ (1 + inflación) − 1.
- **Comisión anual:** la app aplica la escala legal sobre saldo de la Ley 13-20 desde 2020: 0.90% en 2026, 0.85% en 2027, 0.80% en 2028 y 0.75% desde 2029. No reconstruye el esquema de comisiones anterior a 2020.
        """
    )

with st.expander("¿Qué significan los resultados y los percentiles?"):
    st.markdown(
        """
**¿De dónde salen los resultados?** La app corre 10,000 futuros posibles (con rentabilidades e
inflaciones distintas cada año). Cada futuro termina en un saldo y una pensión diferentes. Los
resultados te muestran cómo se reparten esos 10,000 finales.

**Pesos de hoy vs. pesos del futuro:** los montos principales están en pesos de hoy, es decir, lo
que podrías comprar con los precios de hoy. En el futuro los precios serán más altos, por eso la
nota gris debajo de los resultados muestra el mismo monto en pesos de ese año (un número más grande
con el mismo poder de compra).

**Mediana:** el resultado del medio. Si ordenas los 10,000 futuros de peor a mejor, la mediana es el que
queda en el puesto 5,000. En la mitad de los casos te va mejor y en la otra mitad peor.

**Tasa de reemplazo:** tu pensión dividida entre tu último salario. Por ejemplo, 40% significa que
cobrarías RD$40 de pensión por cada RD$100 que ganabas trabajando.

**Prob. de superar 40%:** el porcentaje de futuros en los que tu tasa de reemplazo es mayor a 40%.
Si dice 70%, en 70 de cada 100 futuros simulados tu pensión pasa del 40% de tu último salario.

**Prob. bajo la pensión mínima:** el porcentaje de futuros en los que tu pensión mensual queda por debajo
de la pensión mínima (RD$16,993 al mes, el salario mínimo legal más bajo vigente).

**Percentiles (P10, P50 y P90):** un percentil "Pn" es el valor por debajo del cual cae el n% de los futuros.
- **P10 (conservador):** 10 de cada 100 futuros terminan por debajo.
- **P50 (central):** es la mediana. La mitad queda por debajo y la mitad por encima.
- **P90 (favorable):** 90 de cada 100 futuros terminan por debajo; solo 10 terminan mejor.

La tabla presenta la pensión y el último salario tanto en pesos de hoy como en pesos nominales estimados del año de retiro. El valor nominal se obtiene con la inflación acumulada de cada trayectoria simulada.

**Cómo leer la tabla:** cada fila te dice el saldo final, la pensión mensual y la tasa de
reemplazo en ese escenario. Todo está en pesos de hoy. En la gráfica "Evolución del saldo", la banda
oscura (P25–P75) es donde cae la mitad de los futuros y la banda clara (P5–P95) es donde cae el 90%.

**Requisitos para pensionarte:** la tabla "¿Cumplirías los requisitos para pensionarte?" revisa, con tus
datos, si cumples alguna de las vías de la Resolución SIPEN 72-03: vejez (60 años y 360 meses cotizados),
vejez anticipada (55 años y un fondo suficiente) o pensión mínima con apoyo del Fondo de Solidaridad
(65 años y 300 meses).

**Comparación por edad de retiro:** la tabla y la gráfica de "¿Y si te retiras a otra edad?" repiten
toda la simulación cambiando solo la edad en que dejas de aportar, para que veas cuánto ganas (o
pierdes) por retirarte antes o después.
        """
    )
