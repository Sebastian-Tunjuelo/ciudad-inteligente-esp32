# Guía de Integración en Maqueta Física, Despliegue y Pruebas de Campo — Sesión 7

> **Proyecto Final:** Ciudad Inteligente con ESP32, MicroPython y MQTT  
> **Curso:** Arquitectura de Hardware — Politécnico Colombiano Jaime Isaza Cadavid (Semestre 2026-2)  
> **Grupo:** TMV  
> **Referencias normativas:** `Final/CONTRATO_SISTEMA.md` · `Final/Proyecto_Final_2026_2.pdf` (Secs. 4.1, 4.5 y 5d) · `Final/hardware/GUIA_MONTAJE_Y_CALIBRACION.md` · `Final/firmware/config.py`

Esta guía documenta la **transferencia del circuito validado en protoboard hacia la maqueta física por zonas urbanas**, el **despliegue definitivo de los 10 archivos `.py`** en la memoria flash del ESP32 con autoarranque, la **verificación automatizada MQTT End-to-End**, la **matriz completa de pruebas funcionales y de estrés**, y el **listado estandarizado de evidencias (`shot list`)** que alimentarán el reporte PDF de la Sesión 8.

> **Prerrequisito obligatorio:** Haber completado la Sesión 6 (`Final/hardware/GUIA_MONTAJE_Y_CALIBRACION.md`), con los 4 scripts de banco aprobados y las constantes calibradas actualizadas en `Final/firmware/config.py` (`OLED_ROTACION`, `BUZZER_ACTIVO_EN_ALTO`, `LDR_OSCURO_EN_ALTO`, `MQ9_ADC_MIN`, `MQ9_ADC_MAX`) y `Final/firmware/secrets.py` (`WIFI_SSID`, `WIFI_PASSWORD`).

---

## 1. Zonificación física de la maqueta (Sección 4.1 del PDF)

La maqueta debe organizarse en **cuatro áreas funcionales claramente diferenciadas** sobre una base rígida, garantizando visibilidad frontal para el evaluador y acceso rápido de servicio el día de la sustentación (salones `P13-302` / `P17-303`):

### 1.1 Estructura base
- **Tablero rígido:** MDF (3–5 mm) o cartón piedra/paja reforzado (sugerido `40 × 30 cm` o `45 × 35 cm`) con un zócalo o doble fondo de `2.5–4 cm` si se oculta el cableado por debajo.
- **Trazado urbano:** Vía Principal (horizontal) y Vía Secundaria (vertical) formando una intersección clara, con carriles pintados/delimitados, aceras perimetrales, paso cebra frente al semáforo peatonal y rótulos legibles de cada zona.

### 1.2 Sector residencial y de vialidad
- **Alumbrado público:**
  - **1 Farola con LED blanco (`GPIO27`, etapa `2N2222` desde `5 V`)** instalada sobre la acera residencial.
  - **Sensor de luz `TAR-LDR-2` (`GPIO35`, `VCC 3.3 V`)** orientado hacia arriba para censar la luz ambiente del salón, ubicado a distancia y con pantalla opaca respecto al haz directo del LED blanco (ver Sección 2.2).
- **Cruce vial principal:**
  - **Semáforo Vía Principal:** LEDs Rojo (`GPIO23`), Amarillo (`GPIO19`), Verde (`GPIO18`) en poste visible.
  - **Semáforo Vía Secundaria:** LEDs Rojo (`GPIO5`), Amarillo (`GPIO17`), Verde (`GPIO16`) en poste perpendicular.
  - **1 Semáforo Peatonal representativo:** LEDs Rojo (`GPIO4`) y Verde (`GPIO25`) junto al paso cebra.
  - **1 LED Azul (`Semáforo Peatón Solicitado`, `GPIO26`, etapa `2N2222` desde `5 V`)** montado junto al cruce/botón peatonal con etiqueta visible.
  - **1 Pulsador de Paso Peatonal (`BTN_PEATON`, `GPIO32`)** accesible en la esquina del cruce, fijado mecánicamente para soportar pulsaciones firmes sin hundirse.
  - **Pantalla OLED 1.3" `SH1106` (`GPIO21 SDA`, `GPIO22 SCL`, `3.3 V`, `0x3C`)** montada con inclinación frontal (`30°–45°`) hacia el evaluador para lectura clara del estado (`tVerde1`, etc.) y el conteo decimal (`1..99`).
- **Pulsador de reinicio (`BTN_RESET`, `GPIO33`):** Ubicado en el borde frontal/lateral o junto a la bahía técnica, claramente rotulado **`RESET`**.

### 1.3 Sector industrial
- Área delimitada visualmente y rotulada **`ZONA INDUSTRIAL`**, separada del sector residencial.
- **Sensor de gas `TAR-MQ-9` (`GPIO34` vía divisor `10 kΩ / 10 kΩ`, `VCC 5 V`)** montado **al aire libre y con ventilación total** (nunca dentro de una caja cerrada ni tapado por cartón), permitiendo acercar fácilmente el algodón con alcohol o el gas de encendedor sin llama/sin chispa y ventilar rápido tras la prueba.
- **Buzzer activo `TAR-BUZZER-ACT` (`GPIO15`, `VCC 3.3 V` — NUNCA `5 V`)** instalado junto al sector industrial sin obstruir su orificio acústico.

### 1.4 Bahía técnica (electrónica oculta pero accesible)
- Aloja las **dos protoboards (`B1 3.3 V` y `B2 5 V`) + ESP32 DevKitC**, los transistores `2N2222` y el divisor `10 kΩ / 10 kΩ` del MQ-9.
- Debe dejar acceso libre y directo desde el borde exterior a:
  1. **Puerto USB del ESP32** (para alimentación estable y diagnóstico por consola si hiciera falta).
  2. **Botón físico `EN`** del ESP32 (reinicio de emergencia).
  3. **Tornillo del potenciómetro del `TAR-LDR-2`** (indispensable para calibrar el umbral luz/oscuridad a la iluminación real del salón `P13-302` o `P17-303` antes de sustentar).

### 1.5 Plano de referencia (vista superior)

```text
+-------------------------------------------------------------------------+
|                    MAQUETA CIUDAD INTELIGENTE (TMV)                     |
|                                                                         |
|  [SECTOR RESIDENCIAL]       || VIA SECUNDARIA ||   [ZONA INDUSTRIAL]    |
|                             ||   (Sem. Sec.)  ||                        |
|   (O) Farola LED Blanco     ||   [R][A][V]    ||   [TAR-MQ-9] (abierto) |
|       (GPIO27 / 2N2222)     ||   5 / 17 / 16  ||   (GPIO34, div 10k/10k)|
|                             ||                ||                        |
|   [TAR-LDR-2] (hacia arriba,||                ||   [TAR-BUZZER-ACT]     |
|    protegido del LED blanco)||                ||   (GPIO15, VCC 3.3V)   |
|    (GPIO35, VCC 3.3V)       ||   ===CEBRA===  ||                        |
|=============================++================++========================|
|  VIA PRINCIPAL              ||  CRUCE VIAL    ||  VIA PRINCIPAL         |
|  [R][A][V] (23/19/18)       ||  [Peat R/V]    ||                        |
|                             ||  (4 / 25)      ||                        |
|=============================++================++========================|
|                             ||                ||                        |
|  [OLED 1.3" SH1106]         || (o) LED Azul   ||  [BAHIA TECNICA]       |
|  (inclinada al frente,      ||     (GPIO26)   ||  - Protoboards B1+B2   |
|   cables I2C <= 20-25 cm)   || [BTN_PEATON]   ||  - ESP32 (USB al borde)|
|                             ||     (GPIO32)   ||  - Acceso EN + Pot LDR |
|  [BTN_RESET] (GPIO33)       ||                ||                        |
+-----------------------------++----------------++------------------------+
```

---

## 2. Estándar de cableado y reglas anti-interferencia

### 2.1 Estándar de cableado físico (cable de timbre `2x24 AWG` y jumpers)
1. **Conductores:** Usar **cable de timbre `2x24 AWG`** (Ref. [6] del PDF) para tiradas firmes desde las protoboards hasta los postes de semáforos, farola, pulsadores y zona industrial; reservar jumpers cortos macho-hembra para módulos con pines (`OLED`, `TAR-LDR-2`, `TAR-MQ-9`, `TAR-BUZZER-ACT`).
2. **Código de colores obligatorio:**
   - **Rojo:** Riel `5 V` (`MQ-9 VCC`, colectores `2N2222` vía `RL = 150 Ω`).
   - **Naranja / Amarillo:** Riel `3.3 V` (`OLED VCC`, `TAR-LDR-2 VCC`, `TAR-BUZZER-ACT VCC`).
   - **Negro / Azul oscuro:** `GND` común.
   - **Colores diferenciados:** Señales GPIO y bus I2C (`SDA`/`SCL`).
3. **Etiquetado y sujeción mecánica:**
   - Etiquetar con cinta de enmascarar los extremos de cada mazo (`SEM_P`, `SEM_S`, `PEAT`, `OLED`, `MQ9`, `LDR`, `BTN`).
   - Fijar los cables a la base con cinta aislante, silicona fría o bridas para que **ninguna tensión mecánica recaiga sobre las patas de los LEDs ni sobre los pines del ESP32**.
   - Mantener las resistencias limitadoras (`150–220 Ω`, `1 kΩ`, `150 Ω`, `10 kΩ / 10 kΩ`) y los transistores `2N2222` firmemente alojados en la protoboard de la bahía técnica.
4. **Re-verificación eléctrica post-traslado:** Antes de conectar el USB tras cablear la maqueta, repetir el **Paso S1 (continuidad en frío)** y confirmar nuevamente que `Nodo_ADC` del MQ-9 no supere **`2.6 V`** (Paso S2 de `GUIA_MONTAJE_Y_CALIBRACION.md`).

### 2.2 Reglas anti-interferencia (trampas conocidas)
1. **Evitar realimentación óptica (`LED blanco → TAR-LDR-2`):**
   - Si la luz de la farola ilumina directamente la fotoresistencia, en modo `AUTO` el sistema entrará en oscilación infinita (*oscuro → enciende farola → LDR detecta luz → apaga farola → oscuro*).
   - **Solución física:** Colocar el `TAR-LDR-2` orientado verticalmente hacia el techo (luz ambiente del salón), alejado de la farola o separado por una pequeña pantalla opaca (cartulina/pared de edificio).
2. **Longitud y ruteo del bus I2C (`GPIO21 SDA` y `GPIO22 SCL`):**
   - Mantener los cables de la OLED **lo más cortos posible ($\le 20\text{--}25\,\text{cm}$)**.
   - Alejarlos de los cables de `5 V` del calefactor del `TAR-MQ-9` para evitar caídas de bus (`OSError: [Errno 116] ETIMEDOUT`) o caracteres corruptos.
3. **Ventilación y seguridad del `TAR-MQ-9`:**
   - El sensor debe quedar expuesto al aire libre y alejado de materiales inflamables. Usar únicamente vapor de alcohol antiséptico en algodón o gas de encendedor **sin llama ni chispa**.
4. **Alimentación estable:**
   - Usar un cable USB de datos corto y grueso conectado a un puerto USB 3.0 de portátil o a un powerbank estable de `5 V / 2 A` para prevenir reinicios por *brownout* ante picos simultáneos de WiFi (~250 mA) + calefactor MQ-9 (~150 mA).
5. **No subir `ssd1306.py` al ESP32 físico:**
   - En `config.py`, `EN_WOKWI` se autodetecta como `False` cuando existe `sh1106.py` y se evita cualquier conflicto con el driver de simulación de Wokwi.

---

## 3. Despliegue definitivo de los 10 archivos `.py` al ESP32

### 3.1 Lista exacta de los 10 archivos a cargar en la raíz del ESP32

| # | Archivo local (`Final/firmware/`) | Destino en ESP32 | Rol en el sistema |
|---:|---|---|---|
| 1 | `sh1106.py` | `:sh1106.py` | Driver OLED 1.3" SH1106 (**NO** subir `ssd1306.py`) |
| 2 | `umqtt_simple.py` | `:umqtt_simple.py` | Cliente MQTT ligero (MIT, sin dependencias externas) |
| 3 | `config.py` | `:config.py` | Constantes calibradas en S6 (pines, tiempos, MQ-9, LDR, MQTT) |
| 4 | `secrets.py` | `:secrets.py` | `WIFI_SSID` y `WIFI_PASSWORD` del hotspot 2.4 GHz de sustentación |
| 5 | `semaforo.py` | `:semaforo.py` | `Pulsador` (antirrebote) y `ControladorSemaforo` (7 estados) |
| 6 | `oled_ui.py` | `:oled_ui.py` | `PantallaOLED` con redibujo diferencial y conteo `1..99` |
| 7 | `alumbrado.py` | `:alumbrado.py` | `ControladorAlumbrado` (`AUTO` / `MANUAL` + filtro LDR) |
| 8 | `ambiental.py` | `:ambiental.py` | `Buzzer` y `MonitorAmbiental` (MQ-9 + FSM de alarma 4 estados) |
| 9 | `mqtt_manager.py` | `:mqtt_manager.py` | `GestorMQTT` no bloqueante con reconexión y broker de respaldo |
| 10 | `main.py` | `:main.py` | Orquestador cooperativo (`10 ms`) con autoarranque al energizar |

> **Archivos que NO deben subirse al ESP32:** `Final/wokwi/ssd1306.py`, `Final/firmware/secrets.example.py`, ni ningún archivo de `Final/tests/` o `Final/tests_hw/`.

### 3.2 Método principal (recomendado): despliegue vía `uv run --with mpremote`

Ejecutar desde la raíz del repositorio (`c:\Users\sebas\OneDrive\Desktop\arquitectura`) con **Thonny cerrado** (para no bloquear el puerto serie `COM`):

```powershell
# 1. Confirmar que el ESP32 es detectado por USB
uv run --with mpremote devs

# 2. Subir los 10 archivos exactos a la raiz de la flash del ESP32 en un solo comando
uv run --with mpremote cp `
  Final/firmware/sh1106.py `
  Final/firmware/umqtt_simple.py `
  Final/firmware/config.py `
  Final/firmware/secrets.py `
  Final/firmware/semaforo.py `
  Final/firmware/oled_ui.py `
  Final/firmware/alumbrado.py `
  Final/firmware/ambiental.py `
  Final/firmware/mqtt_manager.py `
  Final/firmware/main.py `
  :

# 3. Verificar listado en flash: deben aparecer los 10 .py y NO debe existir ssd1306.py
uv run --with mpremote ls
```

Si en `mpremote ls` apareciera un `ssd1306.py` residual, eliminarlo de inmediato:

```powershell
uv run --with mpremote rm :ssd1306.py
```

Reiniciar la placa y observar el arranque en consola serie para confirmar el modo hardware real:

```powershell
# 4. Reiniciar ESP32 y monitorear salida de arranque (Ctrl+] para salir del monitor)
uv run --with mpremote reset
uv run --with mpremote repl
```

> **Tip multi-puerto:** Si Windows muestra varios puertos `COM`, anteponga `connect COMx` (ejemplo: `uv run --with mpremote connect COM4 ls`).  
> **Salida esperada en consola al arrancar `main.py`:**
> - `SISTEMA: iniciado (EN_WOKWI=False, client_id=tmv-esp32-...)`
> - Conexión al hotspot 2.4 GHz y al broker `broker.emqx.io:1883` (o respaldo `broker.hivemq.com:1883`).
> - Si aparece `EN_WOKWI=True`, revise que `sh1106.py` esté presente, que `ssd1306.py` no exista y que `EN_WOKWI_FORZADO` en `config.py` sea `None` o `False`.

### 3.3 Método de respaldo: despliegue vía Thonny

Si `mpremote` no está disponible o prefiere interfaz gráfica:
1. Conectar el ESP32 por USB y abrir **Thonny**.
2. Ir a **Herramientas → Opciones → Intérprete** → seleccionar **MicroPython (ESP32)** y el puerto `COM` correspondiente.
3. Activar **Ver → Archivos** para visualizar el panel local (`Este equipo`) y la memoria del **Dispositivo MicroPython**.
4. Navegar a `Final/firmware/`, seleccionar los **10 archivos exactos** listados en la Sección 3.1 y hacer clic derecho → **Subir a /**.
5. En el panel del **Dispositivo MicroPython**, verificar que estén exactamente los 10 `.py` (junto con `boot.py` si viene de fábrica) y **eliminar `ssd1306.py`** si estuviera presente.
6. Presionar **Ctrl+D** (soft reboot) en la consola de Thonny y verificar la línea `SISTEMA: iniciado (EN_WOKWI=False, client_id=tmv-esp32-...)`.

### 3.4 Verificación obligatoria de autoarranque autónomo (sin PC / sin Thonny)
1. Cerrar Thonny y salir de `mpremote repl` (`Ctrl+]`).
2. Desconectar el cable USB durante 3 segundos y volver a conectarlo (o alimentar desde powerbank `5 V / 2 A`).
3. Confirmar que **sin intervención manual**:
   - La OLED muestra `CIUDAD INTELIG. / Iniciando...` brevemente y pasa a **`tReset` (`3 Seg`)** con todos los semáforos en rojo.
   - Al terminar los 3 s pasa automáticamente a **`tVerde1` (`15 Seg`)**.
   - En `< 10–15 s` el encabezado superior de la OLED cambia de `MQTT:OFF` a **`MQTT:OK`**.

---

## 4. Verificación automatizada MQTT End-to-End contra la maqueta real

Con la maqueta energizada, conectada al hotspot 2.4 GHz (`MQTT:OK` en la OLED) y el MQ-9 en aire limpio (`gas_pct <= 88%`), ejecutar desde el PC:

```powershell
uv run --with paho-mqtt Final/tests/test_mqtt_e2e.py
```

Si la red del laboratorio estuviera usando el broker de respaldo o mayor latencia, usar:

```powershell
uv run --with paho-mqtt Final/tests/test_mqtt_e2e.py --broker broker.hivemq.com --timeout 15
```

### Validaciones que ejecuta `test_mqtt_e2e.py` (las 4 deben imprimir `[PASS]`)
1. **`1. Telemetria gas/porcentaje en vivo`:** Recibe publicación no retenida de `poli_tmv_2026/ciudad/gas/porcentaje` con entero válido en `[0..100]`.
2. **`2. Alumbrado MANUAL + ON/OFF`:** Publica `MANUAL` en `alumbrado/modo/set`, luego `ON` y `OFF` en `alumbrado/cmd`, y verifica los ecos físicos en `alumbrado/modo` y `alumbrado/estado` (confirmar visualmente que la farola LED blanca enciende y apaga en la maqueta).
3. **`3. Alumbrado AUTO ignora comando manual`:** Regresa a `AUTO`, envía el comando manual opuesto al estado actual del LDR y verifica que el ESP32 **ignora el comando** y republica el estado real del alumbrado.
4. **`4. Alarma preventiva ON/OFF`:** Publica `ON` y luego `OFF` en `alarma/cmd`, verifica los ecos en `alarma/estado` y que el buzzer suena brevemente (~0.5 s) y se apaga manteniendo `alarma/peligro = NORMAL`.

---

## 5. Matriz de pruebas integrales y pruebas de estrés en maqueta

### 5.1 Pruebas funcionales integrales (10 casos)

| ID | Subsistema | Acción en maqueta / `IoT MQTT Panel` | Resultado esperado (contrato) | Estado |
|---|---|---|---|---|
| **F1** | Autoarranque y `RESET` | Energizar ESP32 sin Thonny | Inicia en `RESET` (`tReset`, `3 s`), todos los semáforos en rojo, LED azul OFF, luego pasa a `VERDE1` | `[ ]` |
| **F2** | Ciclo regular de semáforos | Observar 1 ciclo completo sin pulsar botones | `VERDE1 (15 s)` → `AMAR1 (4 s)` → `VERDE2 (10 s)` → `AMAR2 (3 s)` → `VERDE1`. Nunca dos vías en verde | `[ ]` |
| **F3** | Visualización OLED | Observar pantalla durante los 7 estados | Muestra `tReset`/`tVerde1`/`tAmar1`/`tVerde2`/`tAmar2`/`tVerde3`/`tRojo` y tiempo decimal `1..99` (nunca `0`) | `[ ]` |
| **F4** | Solicitud peatonal normal | Pulsar `BTN_PEATON` durante `VERDE1` o `VERDE2` | LED azul enciende; OLED muestra `PEATON: SOLIC.`; al concluir `AMAR2` entra a `VERDE3 (5 s)` y **apaga LED azul automáticamente**; luego `ROJO (6 s)` → `VERDE1` | `[ ]` |
| **F5** | Bloqueo peatonal | Pulsar `BTN_PEATON` durante `RESET` y durante `VERDE3` | Ignorado: LED azul permanece apagado y `PEATON: ---` | `[ ]` |
| **F6** | Pulsador `BTN_RESET` | Pulsar `BTN_RESET` en medio de `VERDE2` (con LED azul encendido) | Transición inmediata a `RESET (3 s)`, todo rojo, LED azul OFF, reinicio limpio del ciclo | `[ ]` |
| **F7** | Alumbrado `AUTO` | En modo `AUTO`, tapar `TAR-LDR-2` y luego destaparlo | Tapado → farola LED blanco ON y dashboard `ON` (sin parpadear por luz propia); destapado → OFF y dashboard `OFF` | `[ ]` |
| **F8** | Alumbrado `MANUAL` y rechazo en `AUTO` | Cambiar a `MANUAL` en app → `ON` / `OFF`; volver a `AUTO` y presionar botón manual | En `MANUAL` obedece `ON`/`OFF`. En `AUTO` ignora comando manual y el indicador del dashboard vuelve al estado real del LDR | `[ ]` |
| **F9** | Alerta gas `> 90%`, silenciado y rearme | Acercar gas de prueba al `MQ-9` hasta `> 90%`; silenciar desde app (`OFF`); ventilar hasta `<= 88%` | Al superar `90%`: buzzer ON inmediato, `PELIGRO` en app, `!GAS!` en OLED. Al enviar `OFF`: buzzer calla, `PELIGRO` sigue activo y **no se reactiva solo**. Al bajar a `<= 88%`: pasa a `NORMAL` y rearma | `[ ]` |
| **F10** | Alarma preventiva remota | Con gas normal (`<= 88%`), activar y desactivar botón de alarma en app | `ON` → buzzer suena y `alarma/estado=ON` con `peligro=NORMAL`; `OFF` → buzzer calla y `alarma/estado=OFF` | `[ ]` |

### 5.2 Pruebas de estrés y resiliencia (3 escenarios obligatorios)

| ID | Escenario de estrés | Procedimiento exacto | Criterio de aprobación | Estado |
|---|---|---|---|---|
| **E1** | **Caída de WiFi / Hotspot (15 s) y reconexión automática** | Con el sistema corriendo en `VERDE1` o `VERDE2`, **apagar el hotspot móvil durante 15–20 s**. Observar semáforos y OLED durante la desconexión. Luego volver a encender el hotspot. | Durante los 15–20 s sin red, el semáforo **nunca se congela** y la OLED sigue descontando segundos con precisión mostrando `MQTT:OFF`. Al encender el hotspot, el ESP32 reconecta solo en **`< 15 s`**, vuelve a `MQTT:OK` y resincroniza todos los widgets en `IoT MQTT Panel`. | `[ ]` |
| **E2** | **Precalentamiento MQ-9 y ciclo completo de disparo/silenciado/rearme** | Energizar maqueta y esperar **2–3 minutos** de estabilización térmica del MQ-9. Exponer a gas hasta `> 90%`, silenciar desde app, mantener el gas alto 5 s, ventilar hasta `<= 88%` y repetir una segunda exposición `> 90%`. | La primera alerta se dispara con latencia `< 1 s`, el silenciado evita reactivación mientras gas `> 90%`, la ventilación normaliza en `<= 88%` y la **segunda exposición vuelve a disparar el buzzer** confirmando rearme correcto. | `[ ]` |
| **E3** | **Pulsaciones rápidas + `BTN_RESET` + carga MQTT simultánea** | Pulsar `BTN_PEATON` 5 veces seguidas durante `VERDE3` y `RESET`; pulsar `BTN_RESET` en medio de `AMAR1`; simultáneamente alternar `MANUAL`/`AUTO` y `alarma/cmd` desde `IoT MQTT Panel`. | Cero bloqueos, cero disparos fantasma del LED azul en estados bloqueados, cero reinicios del ESP32 y coherencia total entre LEDs físicos, OLED y dashboard. | `[ ]` |

### 5.3 Ajuste rápido en salón el día de la sustentación (`P13-302` / `P17-303`)
1. Energizar la maqueta **al menos 3 minutos antes** del turno para que el `TAR-MQ-9` alcance estabilidad térmica.
2. Ajustar el **potenciómetro azul del `TAR-LDR-2`** desde el acceso de la bahía técnica hasta que la luz del salón mantenga la farola apagada y tapar el sensor con la mano la encienda de inmediato.
3. Verificar `MQTT:OK` en la OLED y confirmar en `IoT MQTT Panel` que la gráfica de gas actualiza cada `1.5 s`.

---

## 6. Lista estandarizada de evidencias (`shot list`) para Sesión 8

Guardar todas las fotografías reales de la maqueta y capturas de `IoT MQTT Panel` en la carpeta **`Final/reporte/evidencias/`** con los **nombres exactos** de la tabla siguiente (requeridos por la Sección 5d del PDF para el reporte final):

| # | Nombre exacto del archivo | Tipo | Qué debe mostrarse claramente en la toma |
|---:|---|---|---|
| 1 | `01_maqueta_general.jpg` | Foto maqueta | Vista general en ángulo 3/4 de toda la maqueta mostrando claramente el sector residencial/vialidad (farola, cruce, semáforos, OLED) y la Zona Industrial rotulada (MQ-9 + buzzer) |
| 2 | `02_semaforo_verde1_oled.jpg` | Foto maqueta | Encuadre del cruce con Vía Principal en **Verde**, Vía Secundaria en **Rojo**, Peatonal en **Rojo**, y pantalla **OLED nítida y legible** mostrando `tVerde1` y el tiempo decimal (`1..15 Seg`) |
| 3 | `03_solicitud_peatonal_azul.jpg` | Foto maqueta | Momento inmediatamente posterior a pulsar `BTN_PEATON`: **LED Azul (`Peatón Solicitado`) encendido** con claridad y OLED mostrando `PEATON: SOLIC.` |
| 4 | `04_semaforo_verde3_peatonal.jpg` | Foto maqueta | Semáforo **Peatonal en Verde**, Principal y Secundaria en **Rojo**, **LED Azul apagado automáticamente** y OLED mostrando `tVerde3` |
| 5 | `05_alumbrado_auto_manual.jpg` | Foto maqueta | Farola de alumbrado público (**LED Blanco encendido**) en prueba de oscuridad (`AUTO`) o control manual en el sector residencial |
| 6 | `05b_dashboard_alumbrado.png` | Captura app | Captura de `IoT MQTT Panel` mostrando el selector de modo (`AUTO`/`MANUAL`), el botón de control y el indicador de alumbrado en **`ON`** |
| 7 | `06_alerta_gas_maqueta.jpg` | Foto maqueta | Prueba en la Zona Industrial acercando gas seguro al **MQ-9** (`> 90%`) con el buzzer activo (y, si entra en el encuadre, `!GAS!` visible en la OLED) |
| 8 | `06b_dashboard_alerta_gas.png` | Captura app | Captura de `IoT MQTT Panel` en el instante de alerta mostrando la gráfica/medidor de gas **`> 90%`**, indicador de peligro en **`PELIGRO`** y alarma sonora en **`ON`** |
| 9 | `07_dashboard_normal.png` | Captura app | Captura completa del dashboard en estado normal mostrando los **6 widgets obligatorios** de la Sección 4.5 del PDF (`alumbrado/modo`, control manual, estado alumbrado, gráfica gas `0..100%`, control alarma, indicador `NORMAL`) |

### Consejos rápidos para fotos nítidas en el reporte PDF
- Tomar las fotos con **buena iluminación ambiental sin flash directo** sobre la OLED (el flash borra los píxeles de la pantalla; si hace falta, bajar ligeramente la exposición tocando sobre la OLED en la cámara del celular).
- Usar orientación **horizontal (landscape)** en las fotos de la maqueta (`01` a `06`) y capturas de pantalla limpias (sin notificaciones superpuestas) para el dashboard (`05b`, `06b`, `07`).
- Verificar que cada archivo en `Final/reporte/evidencias/` coincida **carácter por carácter** con los nombres de la tabla anterior antes de iniciar la Sesión 8.

---

## 7. Checklist de cierre de Sesión 7

- [ ] Maqueta física armada con las 4 zonas de la Sección 4.1 (estructura base, sector residencial/vialidad, zona industrial ventilada y bahía técnica accesible).
- [ ] Reglas anti-interferencia verificadas (cero realimentación óptica LED blanco → LDR, cables I2C $\le 25\,\text{cm}$, MQ-9 abierto al aire, rieles `3.3 V` y `5 V` separados).
- [ ] Los **10 archivos `.py`** cargados en la raíz del ESP32 vía `uv run --with mpremote` (o Thonny) y confirmado que **no existe `ssd1306.py`** (`EN_WOKWI=False`).
- [ ] Autoarranque autónomo verificado al energizar sin Thonny (`RESET 3 s` → `VERDE1` → `MQTT:OK`).
- [ ] `uv run --with paho-mqtt Final/tests/test_mqtt_e2e.py` ejecutado contra la maqueta real con los **4/4 casos en `[PASS]`**.
- [ ] Matriz funcional (`F1`–`F10`) y las 3 pruebas de estrés (`E1`–`E3`) aprobadas en hardware real.
- [ ] Las **9 evidencias** guardadas y verificadas en `Final/reporte/evidencias/` con los nombres exactos.
