# Simulador personalizado de pensiones AFP — República Dominicana

Aplicación interactiva desarrollada con Streamlit para que una persona pueda estimar **cuánto podría recibir de pensión al retirarse**, utilizando su edad, historial salarial, salario actual, períodos sin cotizar, saldo actual de AFP, aportes voluntarios y escenarios de rentabilidad e inflación.

El objetivo principal es educativo: ayudar especialmente a los trabajadores jóvenes a visualizar desde temprano cómo sus decisiones laborales y de ahorro pueden cambiar su pensión futura. La aplicación busca explicar el resultado, no limitarse a mostrar una cifra.

**Aplicación en vivo:** [simulador-de-pensiones-afp-rd.streamlit.app](https://simulador-de-pensiones-afp-rd.streamlit.app/)

> **Importante:** los resultados son estimaciones estadísticas y actuariales para planificación. No son una cotización oficial de una AFP, una garantía de rentabilidad ni una promesa de pensión. Para decisiones o trámites, deben verificarse los datos y requisitos con la AFP y la SIPEN.

---

## 1. ¿Qué hace diferente a esta aplicación?

La calculadora de pensión de la SIPEN es una referencia institucional importante. Este proyecto tiene otro enfoque: ofrece una experiencia educativa más amplia y permite que el usuario explore cómo se construye su posible pensión durante toda su vida laboral.

Entre sus funcionalidades están:

- **Edad actuarial exacta:** utiliza la fecha de nacimiento y calcula los meses completos de edad.
- **Historial salarial:** permite introducir el salario con el que comenzó a cotizar y cambios salariales por etapas.
- **Ajuste por inflación:** convierte los salarios históricos a pesos de hoy utilizando la serie del IPC del Banco Central.
- **Salario actual y futuro:** separa el salario inicial del salario actual y permite registrar cambios salariales por etapas.
- **Interrupciones laborales:** permite registrar períodos en los que el afiliado dejó de cotizar.
- **Saldo real de la CCI:** si el usuario conoce su saldo actual, la proyección parte de ese monto en lugar de reconstruir los aportes pasados.
- **Aportes voluntarios:** permite estimar el efecto de aportar un porcentaje adicional a la cuenta individual.
- **Simulación Monte Carlo:** genera 10,000 trayectorias posibles de rentabilidad e inflación.
- **Escenarios de pensión:** presenta resultados conservadores, centrales y favorables (P10, P50 y P90).
- **Pesos reales y nominales:** muestra el poder adquisitivo de hoy y una estimación del monto nominal que se vería al momento del retiro.
- **Requisitos de pensión:** indica si, con los meses cotizados proyectados, se cumplirían los requisitos de vejez, vejez anticipada y pensión mínima con Fondo de Solidaridad.
- **Comparador de retiro:** permite observar cómo cambia la pensión al retirarse a diferentes edades.
- **Sensibilidad del ahorro:** estima cuánto podría cambiar la pensión al aumentar el aporte voluntario.
- **Cálculo actuarial de retiro programado:** utiliza la tabla de mortalidad, la tasa técnica y la metodología normativa incorporadas en el código.

La diferencia no es que la aplicación sustituya la herramienta oficial, sino que busca ofrecer más contexto, personalización y educación previsional, especialmente a quienes todavía tienen muchos años para planificar.

---

## 2. Datos y fuentes

### 2.1. Inflación histórica — Banco Central de la República Dominicana

La inflación utilizada para actualizar los salarios históricos procede del **Banco Central de la República Dominicana**, mediante su herramienta de cálculo de variaciones del Índice de Precios al Consumidor (IPC):

- [Banco Central — Cálculo de variaciones del IPC](https://www.bancentral.gov.do/a/ipc-consulta)
- [Banco Central — Actualización de valores por variación del IPC](https://www.bancentral.gov.do/a/avpd-consulta)

La aplicación incorpora dos tramos:

| Período | Fuente y archivo | Uso |
|---|---|---|
| 1991–2008 | Serie anual suministrada para el proyecto y atribuida al Banco Central; archivo `Inlfacion 1991-2008.txt` | Actualizar los salarios históricos de esos años a pesos de hoy |
| 2009–2026 | Columna de inflación del archivo `Rentabilidad AFP e inflacion (2009-2026 oct).csv` | Actualizar salarios y construir la distribución histórica conjunta de rentabilidad e inflación |

Los valores de 1991–2008 también están incorporados como respaldo dentro de `app.py`, por lo que el archivo de texto es auxiliar y no indispensable para que la aplicación cargue esa serie. Si el archivo está presente, la aplicación lo lee y utiliza sus valores.

**Nota sobre 2003 y 2004:** el archivo de la serie identifica esos años con una nota relacionada con Baninter. Se conservan los valores suministrados para el proyecto; no se presenta esa nota como una validación independiente de la metodología estadística del IPC.

### 2.2. Rentabilidad y estadísticas de los fondos — SIPEN

- [SIPEN — Resúmenes estadísticos](https://sipen.gob.do/estadisticas/resumenes-estadisticos)
- [SIPEN — Estadísticas de fondos de pensiones](https://sipen.gob.do/estadisticas/fondos-de-pensiones)
- [SIPEN — Fondos de pensiones 2026](https://sipen.gob.do/estadisticas/estadisticas-de-patrimonio-y-fondos-de-pensiones/estados-financieros-fondos-de-pensiones/estados-financieros-mensuales/972-estados-financieros-mensuales-2026)

El archivo CSV utilizado por el modelo contiene 18 observaciones anuales, desde 2009 hasta octubre de 2026. El dato de 2026 es un corte parcial, no un año completo. SIPEN informa que desde agosto de 2026 sus estadísticas previsionales se están actualizando con una nueva metodología y que los datos publicados son preliminares; por eso conviene revisar la serie cuando se publiquen actualizaciones.

### 2.3. Metodología actuarial de retiro programado

La pensión inicial se estima mediante la metodología de retiro programado publicada por SIPEN:

1. [Resolución SIPEN 334-12 — Metodología de cálculo para retiro programado](https://sipen.gob.do/documentos/norm_resolucion_sipen_334_12.pdf)
2. [Resolución SIPEN 337-12 — Modifica la Resolución 334-12](https://www.sipen.gob.do/documentos/norm_resolucion_sipen_337_12.pdf)
3. [Circular SIPEN 77-11 — Tasa técnica y tablas de mortalidad](https://sipen.gob.do/documentos/norm_circular_77-11.pdf) (citada como vigente en resoluciones posteriores de SIPEN)
4. [Decreto 969-02 — Reglamento de Pensiones](https://www.sipen.gob.do/transparencia/index.php/descarga/reglamento-de-pensiones_2002_12_20200906114434.pdf)
5. [SIPEN — Base legal](https://sipen.gob.do/contenido/base-legal)

La aplicación incorpora la tabla de mortalidad de activos EMSS 1997 diferenciada por sexo, la tasa técnica real anual del 5% y el cálculo actuarial `rp(13)`, con la conversión de supervivientes a edades mensuales y los redondeos descritos en la Resolución 334-12, modificada por la 337-12.

El factor de 13 pagos contempla el pago adicional de Navidad previsto en la metodología. La aplicación calcula la **pensión inicial estimada**; no proyecta los recálculos anuales que la AFP realiza en la vida real con el saldo y la edad actuarial de cada nuevo período.

### 2.4. Aportes y comisiones

- [Ley 87-01 y modificaciones — Base legal SIPEN](https://sipen.gob.do/contenido/base-legal)
- [Ley 13-20 — Modificación del esquema de comisiones AFP](https://sipen.gob.do/index.php/descarga/leyes_2022_02_20220210032506.pdf)
- [SIPEN — Preguntas frecuentes](https://sipen.gob.do/contenido/preguntas-frecuentes)

El modelo distingue el porcentaje que se acredita a la Cuenta de Capitalización Individual (CCI): **8.0% bajo el esquema anterior a 2020 y 8.4% desde 2020**. El aporte total obligatorio del régimen contributivo no se acredita íntegramente a la cuenta individual; incluye otros componentes del sistema.

La comisión sobre saldo se modela desde 2020 con el calendario máximo establecido por la Ley 13-20: 1.20% en 2020, reduciéndose gradualmente hasta 0.75% desde 2029. Antes de 2020 no se modela una comisión sobre saldo; el cambio del porcentaje acreditado a la CCI sí está contemplado.

### 2.5. Herramienta oficial de referencia

- [SIPEN — Calculadora de pensión](https://sipen.gob.do/servicios/calculadora-de-pension)

Se incluye como referencia para que el usuario pueda contrastar los campos básicos y realizar una consulta institucional. La aplicación de este proyecto ofrece un análisis más amplio de la trayectoria laboral y de los escenarios, pero no reemplaza el cálculo oficial de una AFP o de SIPEN.

---

## 3. Cómo utiliza la aplicación los datos del usuario

### Datos personales y laborales

- **Fecha de nacimiento:** determina la edad actual en años y meses completos.
- **Sexo actuarial:** selecciona la tabla de mortalidad correspondiente.
- **Edad de inicio de cotización:** define desde cuándo se reconstruyen aportes si no se proporciona el saldo actual.
- **Salario inicial:** salario que tenía la persona cuando comenzó a cotizar. Si es histórico, se convierte a pesos de hoy.
- **Salario actual:** se introduce en pesos de hoy y sirve como punto de partida de la proyección futura.
- **Etapas salariales:** cada etapa indica la edad a partir de la cual cambia el salario. Para etapas pasadas se introduce el salario nominal que se ganaba en ese momento; para etapas futuras se introduce el salario en pesos de hoy.
- **Saldo actual de AFP:** opcional, pero muy recomendable para afiliados que ya cotizan. Se toma del estado de cuenta de la AFP.
- **Períodos sin cotizar:** intervalos por años completos durante los cuales no se acreditan aportes.
- **Edad de retiro:** edad proyectada en que dejaría de cotizar y comenzaría a recibir la pensión estimada.
- **Aporte voluntario:** porcentaje adicional que se proyecta desde hoy en adelante; no se aplica retroactivamente a los años pasados.

### Uso del saldo actual

Hay dos formas de utilizar el simulador:

**A. El usuario conoce su saldo actual de AFP**

La simulación comienza con ese saldo y proyecta los aportes futuros. Es la opción recomendada para quien ya lleva años trabajando. Los períodos sin cotizar anteriores a la fecha actual no se descuentan de nuevo porque ya están reflejados en el saldo real.

**B. El usuario no conoce su saldo actual**

La aplicación reconstruye los aportes desde la edad de inicio, utilizando el salario histórico declarado y los supuestos de rentabilidad del modelo. Esta reconstrucción es ilustrativa: no equivale al historial real de movimientos ni a los rendimientos efectivamente recibidos en su AFP.

---

## 4. Supuestos del modelo

| Parámetro | Tratamiento en la aplicación |
|---|---|
| Aporte acreditado a la CCI | 8.0% antes de 2020; 8.4% desde 2020 |
| Aporte voluntario | Porcentaje adicional seleccionado por el usuario; se aplica desde hoy |
| Comisión sobre saldo | Calendario de la Ley 13-20 desde 2020 |
| Tope salarial | 20 × RD$23,223 = RD$464,460, expresado en pesos de 2026 y mantenido constante en términos reales |
| Rentabilidad nominal e inflación | Medias y covarianza de la serie CSV, si está disponible |
| Simulaciones | 10,000 trayectorias por cálculo |
| Generador aleatorio | Semilla 42 para permitir comparaciones reproducibles |
| Distribución | Normal bivariada correlacionada mediante descomposición de Cholesky |
| Tasa técnica actuarial | 5% real anual |
| Pensión mínima de referencia | RD$16,993.20 mensuales, usada para estimar la probabilidad de quedar por debajo de ella |
| Tabla de mortalidad | EMSS 1997, diferenciada por sexo, según Circular SIPEN 77-11 |
| Pagos de retiro programado | Factor actuarial de 13 pagos, conforme a la metodología implementada |

### Si falta el CSV de rentabilidad e inflación

La aplicación puede funcionar sin el archivo histórico, pero muestra una advertencia y utiliza supuestos ilustrativos:

- Rentabilidad nominal media: 8% anual.
- Inflación media: 4% anual.
- Volatilidad nominal: 4%.
- Volatilidad de inflación: 1.5%.
- Correlación entre ambas: 0.25.

Estos valores son supuestos de respaldo, no observaciones históricas ni pronósticos oficiales. Para utilizar la calibración histórica, el CSV debe estar en la misma carpeta que `app.py`.

---

## 5. Metodología de cálculo

### 5.1. Actualización de salarios históricos

Los salarios de años anteriores se convierten a pesos de hoy mediante la acumulación de las variaciones anuales del IPC disponibles. Para los años 1991–2008 se utiliza la serie del Banco Central incorporada en el proyecto; para 2009–2026 se utiliza la columna de inflación del CSV histórico.

Si falta un año de inflación, la aplicación utiliza la inflación media seleccionada para completar esa conversión y advierte que el resultado es aproximado.

### 5.2. Acumulación de la cuenta individual

La simulación avanza mes a mes. Para cada trayectoria:

1. Genera rentabilidad nominal e inflación anual correlacionadas.
2. Convierte ambas a una rentabilidad real.
3. Aplica la rentabilidad real mensual al saldo.
4. Descuenta la comisión sobre saldo que corresponda al año calendario.
5. Acredita el aporte obligatorio aplicable al año (8.0% antes de 2020 y 8.4% desde 2020), más el aporte voluntario futuro seleccionado.
6. Si el mes pertenece a un período sin cotizar declarado, no acredita aportes.

Los salarios cotizables se limitan al tope salarial configurado en el modelo. El tope se mantiene constante en pesos reales de 2026.

### 5.3. Simulación Monte Carlo

Se ejecutan 10,000 escenarios de rentabilidad e inflación. Cuando está disponible el CSV, la media y la matriz de covarianza se estiman con las observaciones históricas. La descomposición de Cholesky permite generar pares de valores correlacionados.

En cada escenario se obtiene un saldo final distinto. El saldo se convierte en pensión inicial mediante el factor actuarial de retiro programado.

### 5.4. Conversión actuarial a pensión

La aplicación utiliza la metodología `rp(13)` de la Resolución SIPEN 334-12, modificada por la Resolución 337-12. La edad actuarial se expresa en meses completos. Los sobrevivientes mensuales se obtienen mediante interpolación lineal de la tabla anual de mortalidad.

La pensión inicial se calcula como el saldo acumulado dividido entre el factor actuarial correspondiente a la edad de retiro y al sexo seleccionado. No se utiliza una edad final de cobro elegida por el usuario: el factor incorpora probabilidades actuariales de supervivencia.

### 5.5. Pesos reales y pesos nominales

- **Pesos reales o de hoy:** representan el poder adquisitivo actual de la pensión y del salario.
- **Pesos nominales al retiro:** convierten el resultado de cada trayectoria a los pesos corrientes estimados del año de retiro, utilizando la inflación acumulada simulada desde hoy hasta ese momento.

Ambas cifras representan el mismo poder adquisitivo expresado en unidades monetarias diferentes.

---

## 6. Cómo interpretar los resultados

La aplicación presenta tres escenarios principales:

- **P10 — Conservador:** 10% de las trayectorias termina por debajo de ese valor.
- **P50 — Central:** mediana; la mitad de las trayectorias termina por debajo y la otra mitad por encima.
- **P90 — Favorable:** 90% de las trayectorias termina por debajo; el 10% restante termina por encima.

La tabla de resultados incluye saldo final, pensión mensual real, pensión nominal estimada al retiro, último salario nominal estimado y tasa de reemplazo.

La **tasa de reemplazo** es la pensión mensual dividida entre el último salario cotizable, ambos expresados en términos reales. Por ejemplo, una tasa de 40% significa que la pensión equivaldría a RD$40 por cada RD$100 del último salario, en poder adquisitivo de hoy.

La aplicación también muestra:

- La probabilidad simulada de superar una tasa de reemplazo de 40%.
- La probabilidad simulada de que la pensión quede por debajo de la pensión mínima de referencia.
- Una tabla de requisitos de pensión según la edad de retiro y los meses cotizados proyectados.
- La evolución del saldo acumulado a lo largo de la vida laboral.
- La distribución de las pensiones simuladas.
- La comparación de la pensión al cambiar la edad de retiro.
- El efecto estimado de aumentar el aporte voluntario en un punto porcentual.

Los percentiles son resultados de escenarios, no intervalos de confianza oficiales ni garantías de que la pensión futura caerá dentro de ese rango.

---

## 7. Limitaciones y aspectos que no modela

1. **No utiliza el historial certificado de la TSS.** Los salarios se introducen por etapas de edad y las interrupciones se especifican por años completos. No se importan automáticamente los meses cotizados ni los salarios reportados por el empleador.
2. **La reconstrucción sin saldo actual es aproximada.** Los rendimientos pasados se simulan; no son los rendimientos históricos efectivamente acreditados a la cuenta individual de esa persona.
3. **La opción con saldo actual es preferible para afiliados activos.** El saldo real resume los aportes y rendimientos pasados y evita reconstruirlos con supuestos.
4. **La rentabilidad histórica tiene una muestra limitada.** El CSV contiene 18 observaciones anuales y el dato de 2026 es parcial. La media, volatilidad y correlación pueden cambiar con nuevas publicaciones.
5. **La distribución normal puede subestimar eventos extremos.** El modelo Monte Carlo es una herramienta de escenarios, no una predicción exacta del mercado.
6. **El salario futuro se mantiene constante en pesos de hoy**, salvo que el usuario registre etapas salariales. Las etapas futuras son supuestos del usuario, no una promesa de aumentos ni una proyección del mercado laboral.
7. **Las interrupciones son aproximadas.** Se introducen en intervalos de años completos; no se especifican meses exactos ni atrasos patronales.
8. **El tope salarial se mantiene constante en pesos reales de 2026.** No se proyectan cambios futuros en el salario mínimo ni en el tope legal.
9. **La comisión anterior a 2020 no se reconstruye por separado.** Se ajusta el porcentaje acreditado a la CCI (8.0% antes de 2020), pero no se reproduce todo el detalle histórico de cada partida del sistema.
10. **No se modelan todos los derechos y requisitos legales.** La aplicación muestra una verificación orientativa de requisitos (edad y meses cotizados) y compara la pensión con una pensión mínima de referencia, pero no determina la elegibilidad real ni modela ingreso tardío, bono de reconocimiento, beneficios de discapacidad o sobrevivencia. El modelo usa las reglas vigentes; posibles reformas no están incorporadas.
11. **No proyecta los recálculos anuales reales de retiro programado.** Estima la pensión inicial con el saldo proyectado al retiro y el factor actuarial correspondiente. Una AFP recalcula la pensión periódicamente con el saldo y la edad actuarial de ese momento.
12. **No compara contratos de renta vitalicia.** La estimación actuarial implementada corresponde a retiro programado; no reproduce las cotizaciones de aseguradoras.
13. **Los parámetros legales pueden cambiar.** Aportes, topes, comisiones, tablas, tasas técnicas y reglas de pensión deben revisarse cuando se publiquen nuevas disposiciones.

Este proyecto es una herramienta de educación y planificación previsional. No constituye asesoría financiera, previsional ni una oferta de pensión.

---

## 8. Referencias principales

- Banco Central de la República Dominicana. [Cálculo de variaciones del IPC](https://www.bancentral.gov.do/a/ipc-consulta).
- Superintendencia de Pensiones. [Resúmenes estadísticos](https://sipen.gob.do/estadisticas/resumenes-estadisticos).
- Superintendencia de Pensiones. [Calculadora de pensión](https://sipen.gob.do/servicios/calculadora-de-pension).
- Superintendencia de Pensiones. [Resolución 334-12](https://sipen.gob.do/documentos/norm_resolucion_sipen_334_12.pdf).
- Superintendencia de Pensiones. [Resolución 337-12](https://sipen.gob.do/documentos/norm_resolucion_sipen_337_12.pdf).
- Superintendencia de Pensiones. [Circular 77-11](https://sipen.gob.do/documentos/norm_circular_77-11.pdf).
- Poder Ejecutivo / SIPEN. [Decreto 969-02 — Reglamento de Pensiones](https://sipen.gob.do/transparencia/index.php/descarga/reglamento-de-pensiones_2002_12_20200906114434.pdf).
- Congreso Nacional / SIPEN. [Ley 13-20](https://sipen.gob.do/index.php/descarga/leyes_2022_02_20220210032506.pdf).
- SIPEN. [Base legal del Sistema Dominicano de Pensiones](https://sipen.gob.do/contenido/base-legal).
