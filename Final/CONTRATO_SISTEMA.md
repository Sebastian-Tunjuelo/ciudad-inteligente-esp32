# CONTRATO_SISTEMA.md — Fuente Única de Verdad (SSOT)

> **Proyecto Final:** Ciudad Inteligente con ESP32, MicroPython y MQTT  
> **Curso:** Arquitectura de Hardware — Politécnico Colombiano Jaime Isaza Cadavid (Semestre 2026-2)  
> **Grupo:** TMV  
> **Documento base:** `Final/Proyecto_Final_2026_2.pdf`  
> **Estado del contrato:** **CONGELADO en Sesión 1** — Todas las sesiones posteriores (S2–S9) deben obedecer estrictamente los pines, tópicos, payloads, tiempos, estados y firmas definidos en este documento.

---

## 1. Arquitectura de Hardware y Pinout Definitivo (17 GPIOs)

**Microcontrolador:** ESP32 DevKitC de 38 pines (`ESP32-WROOM-32D`) con MicroPython v1.20+.

| # | Constante en `config.py` | Módulo / Señal | GPIO | Dirección | Notas eléctricas |
|---:|---|---|---:|---|---|
| 1 | `PIN_OLED_SDA` | OLED 1.3" SH1106 — SDA | `21` | I2C | 3.3 V, dirección `0x3C` (heredado de Práctica 4) |
| 2 | `PIN_OLED_SCL` | OLED 1.3" SH1106 — SCL | `22` | I2C | 3.3 V, frecuencia `400 kHz` (heredado de Práctica 4) |
| 3 | `PIN_BUZZER` | Buzzer activo (`TAR-BUZZER-ACT`) | `15` | Salida | **VCC a 3.3 V (nunca 5 V)**. Polaridad `BUZZER_ACTIVO_EN_ALTO`. En Wokwi usa PWM (`2000 Hz`) |
| 4 | `PIN_SEM_P_ROJO` | Semáforo Vía Principal — Rojo | `23` | Salida | 3.3 V → $R$ (150–220 Ω) → LED rojo → GND |
| 5 | `PIN_SEM_P_AMARILLO` | Semáforo Vía Principal — Amarillo | `19` | Salida | 3.3 V → $R$ (150–220 Ω) → LED amarillo → GND |
| 6 | `PIN_SEM_P_VERDE` | Semáforo Vía Principal — Verde | `18` | Salida | 3.3 V → $R$ (150–220 Ω) → LED verde → GND |
| 7 | `PIN_SEM_S_ROJO` | Semáforo Vía Secundaria — Rojo | `5` | Salida | 3.3 V → $R$ (150–220 Ω) → LED rojo → GND |
| 8 | `PIN_SEM_S_AMARILLO` | Semáforo Vía Secundaria — Amarillo | `17` | Salida | 3.3 V → $R$ (150–220 Ω) → LED amarillo → GND |
| 9 | `PIN_SEM_S_VERDE` | Semáforo Vía Secundaria — Verde | `16` | Salida | 3.3 V → $R$ (150–220 Ω) → LED verde → GND |
| 10 | `PIN_SEM_PEAT_ROJO` | Semáforo Peatonal — Rojo | `4` | Salida | 3.3 V → $R$ (150–220 Ω) → LED rojo → GND |
| 11 | `PIN_SEM_PEAT_VERDE` | Semáforo Peatonal — Verde | `25` | Salida | 3.3 V → $R$ (150–220 Ω) → LED verde → GND |
| 12 | `PIN_LED_PEATON_SOLICITADO` | LED Peatón Solicitado (Azul) | `26` | Salida | Base de **2N2222** ($R_B = 1\,\text{k}\Omega$); colector a 5 V + $R_L = 150\,\Omega$ + LED azul |
| 13 | `PIN_LED_ALUMBRADO` | LED Alumbrado Público (Blanco) | `27` | Salida | Base de **2N2222** ($R_B = 1\,\text{k}\Omega$); colector a 5 V + $R_L = 150\,\Omega$ + LED blanco |
| 14 | `PIN_BTN_PEATON` | Pulsador Paso Peatonal (`BTN_PEATON`) | `32` | Entrada | Activo en bajo a GND (`Pin.PULL_UP` interno o pull-up externo `10 kΩ`) |
| 15 | `PIN_BTN_RESET` | Pulsador Reset Semáforo (`BTN_RESET`) | `33` | Entrada | Activo en bajo a GND (`Pin.PULL_UP` interno o pull-up externo `10 kΩ`) |
| 16 | `PIN_MQ9_ADC` | Sensor MQ-9 (`AO` tras divisor) | `34` | Entrada ADC1 | Divisor resistivo `10 kΩ / 10 kΩ` (máx. `2.5 V`). **Solo entrada, sin pull-up interno. ADC1 obligatorio por WiFi** |
| 17 | `PIN_LDR_DO` | Sensor LDR (`TAR-LDR-2`, pin `DO`) | `35` | Entrada digital | Módulo alimentado a **3.3 V** (salida segura `0..3.3 V`). **Solo entrada, sin pull-up interno**. Configurable vía `LDR_OSCURO_EN_ALTO` |

### Restricciones de pines (no negociables)

- **Pines prohibidos:** `{0, 1, 2, 3, 6, 7, 8, 9, 10, 11, 12}` (strapping pins, UART0 de consola/flasheo y bus SPI flash interno).
- **Pines libres de respaldo:** `{13, 14, 36 (VP), 39 (VN)}`.
- **Pines solo entrada (input-only):** `{34, 35, 36, 39}` no poseen drivers de salida ni resistencias `PULL_UP`/`PULL_DOWN` internas en el silicio del ESP32. Nunca inicializar `GPIO34` o `GPIO35` con `Pin.OUT` ni `Pin.PULL_UP`.
- **Incompatibilidad WiFi + ADC2:** El radio WiFi del ESP32 bloquea ADC2. El sensor MQ-9 **solo** puede conectarse a canales ADC1 (`GPIO32, 33, 34, 35, 36, 39`); queda fijado en `GPIO34`.

---

## 2. Cálculos Eléctricos de Diseño

### 2.1 LEDs de semáforo directos a GPIO (Rojo, Amarillo y Verde)

- Voltaje de salida lógica del ESP32: $V_{OH} \approx 3.3\,\text{V}$.
- Caída directa típica de LEDs 5 mm: $V_f \approx 1.8\text{--}2.2\,\text{V}$ (tomando $2.0\,\text{V}$ nominal).
- Con resistencia limitadora $R = 220\,\Omega$:
  $$I_F = \frac{V_{OH} - V_f}{R} = \frac{3.3\,\text{V} - 2.0\,\text{V}}{220\,\Omega} \approx 5.9\,\text{mA}$$
- Con resistencia limitadora $R = 150\,\Omega$:
  $$I_F = \frac{3.3\,\text{V} - 2.0\,\text{V}}{150\,\Omega} \approx 8.7\,\text{mA}$$
- **Margen de seguridad:** En cualquier estado del semáforo solo hay **3 LEDs de tráfico** encendidos simultáneamente ($3 \times 8.7\,\text{mA} \approx 26\,\text{mA}$ totales), muy por debajo del límite recomendado de $12\text{--}20\,\text{mA}$ por pin y del límite global de los puertos GPIO.

### 2.2 Etapas de conmutación con transistor 2N2222 (LED Azul y LED Blanco)

Los LEDs blanco y azul presentan $V_f \approx 3.0\text{--}3.4\,\text{V}$, dejando margen insuficiente si se alimentan directamente desde `3.3 V`. Cada uno se conmuta en emisor común desde el riel de **5 V (`VIN`)**:

- **Corriente de base ($R_B = 1\,\text{k}\Omega$, $V_{BE(\text{sat})} \approx 0.7\,\text{V}$):**
  $$I_B = \frac{3.3\,\text{V} - 0.7\,\text{V}}{1000\,\Omega} = 2.6\,\text{mA}$$
- **Corriente de colector / LED ($V_{CC} = 5.0\,\text{V}$, $V_{CE(\text{sat})} \approx 0.2\,\text{V}$, $V_f \approx 3.2\,\text{V}$, $R_L = 150\,\Omega$):**
  $$I_C = \frac{5.0\,\text{V} - 3.2\,\text{V} - 0.2\,\text{V}}{150\,\Omega} \approx 10.7\,\text{mA} \quad (\text{rango } 9.3\text{--}12.0\,\text{mA}\text{ para } V_f \in [3.0, 3.4]\,\text{V})$$
- **Verificación de saturación:** Para un `2N2222` con $h_{FE(\min)} \ge 50$, se cumple $I_C / I_B \approx 4.1 < 10 \ll h_{FE(\min)}$, garantizando saturación plena, mínima disipación térmica en el transistor ($P \approx 2.1\,\text{mW}$) y brillo uniforme.

### 2.3 Divisor resistivo para sensor de gas MQ-9 (`GPIO34`)

El módulo `TAR-MQ-9` se alimenta a **5 V** (por su resistencia calefactora interna) y su salida analógica `AO` varía entre `0 V` y `5 V`. Se intercala un divisor $R_1 = 10\,\text{k}\Omega$ (serie desde `AO`) y $R_2 = 10\,\text{k}\Omega$ (a `GND`):

$$V_{\text{ADC}} = V_{AO} \cdot \frac{R_2}{R_1 + R_2} = 0.5 \cdot V_{AO}$$

- Para $V_{AO(\max)} = 5.0\,\text{V}$: $V_{\text{ADC}(\max)} = 2.5\,\text{V} < 3.3\,\text{V}$ (protege el silicio del ESP32 y evita la zona no lineal del ADC1 por encima de $\sim 2.6\,\text{V}$ con `ADC.ATTN_11DB`).
- Corriente de carga sobre la salida `AO`: $I = 5\,\text{V} / 20\,\text{k}\Omega = 0.25\,\text{mA}$ (despreciable).

### 2.4 Alimentación obligatoria a 3.3 V de `TAR-LDR-2` y `TAR-BUZZER-ACT`

- **`TAR-LDR-2` a 3.3 V:** Garantiza que su salida digital `DO` esté acotada a `0..3.3 V` y pueda conectarse directamente a `GPIO35` sin divisor resistivo.
- **`TAR-BUZZER-ACT` a 3.3 V:** Evita la polarización permanente del transistor PNP interno que ocurre al alimentarlo a `5 V` y controlarlo con lógica de `3.3 V` (hallazgo verificado en la Práctica 4).

---

## 3. Contrato MQTT y Mapeo con `IoT MQTT Panel`

### 3.1 Parámetros de conexión

- **Broker primario:** `broker.emqx.io` · **Puerto:** `1883` (TCP sin TLS) · **Keepalive:** `60 s`
- **Broker de respaldo:** `broker.hivemq.com` · **Puerto:** `1883`
- **Prefijo base único:** `poli_tmv_2026/ciudad`
- **ID de cliente:** `tmv-esp32-<hex>` derivado de `ubinascii.hexlify(machine.unique_id())` (único por placa para evitar expulsiones en brokers públicos).
- **Credenciales automáticas:** Si `EN_WOKWI` es `True`, el firmware usa `Wokwi-GUEST` / `""`; en hardware físico usa `WIFI_SSID` / `WIFI_PASSWORD` definidos en `secrets.py`.

### 3.2 Tabla definitiva de tópicos (8 tópicos)

| Tópico completo | Dirección | Payload exacto | Retain | Frecuencia / Disparo |
|---|---|---|---|---|
| `poli_tmv_2026/ciudad/alumbrado/modo/set` | App → ESP32 | `"AUTO"` \| `"MANUAL"` | No | Al cambiar selector de modo en el dashboard |
| `poli_tmv_2026/ciudad/alumbrado/cmd` | App → ESP32 | `"ON"` \| `"OFF"` | No | Al accionar control manual de alumbrado |
| `poli_tmv_2026/ciudad/alarma/cmd` | App → ESP32 | `"ON"` \| `"OFF"` | No | Al activar preventivamente o silenciar la alarma |
| `poli_tmv_2026/ciudad/alumbrado/modo` | ESP32 → App | `"AUTO"` \| `"MANUAL"` | **Sí** | Al iniciar, al cambiar y al reconectar |
| `poli_tmv_2026/ciudad/alumbrado/estado` | ESP32 → App | `"ON"` \| `"OFF"` | **Sí** | Al cambiar estado real del LED blanco, tras ignorar comando en `AUTO`, y heartbeat (`15 s`) |
| `poli_tmv_2026/ciudad/gas/porcentaje` | ESP32 → App | Entero `"0"`..`"100"` | No | Periódico cada `1500 ms` + **inmediato** al cruzar `90%` |
| `poli_tmv_2026/ciudad/alarma/estado` | ESP32 → App | `"ON"` \| `"OFF"` | **Sí** | Al cambiar estado físico del buzzer y al reconectar |
| `poli_tmv_2026/ciudad/alarma/peligro` | ESP32 → App | `"PELIGRO"` \| `"NORMAL"` | **Sí** | **Prioritario inmediato** al cruzar `>90%` o normalizar (`<=88%`), y al reconectar |

### 3.3 Reglas de manejo de mensajes y prioridades

1. **Normalización defensiva:** Todo mensaje recibido se decodifica en `utf-8`, se limpia con `.strip().upper()` dentro de `try/except`. Payloads desconocidos o malformados se registran en consola (si `DEPURACION=True`) y se descartan sin lanzar excepción.
2. **Desacoplamiento del callback:** El callback de `umqtt_simple` nunca llama a `client.publish()` de forma reentrante; únicamente actualiza el controlador local (`alumbrado`/`ambiental`), que marca su bandera de cambio pendiente para publicarse en la misma iteración del bucle principal.
3. **Prioridades de despacho en `main.py`:**
   - **Prioridad 1 (alerta crítica):** `ambiental.consumir_prioridad()` → publica de inmediato `alarma/peligro`, `alarma/estado` y `gas/porcentaje`.
   - **Prioridad 2 (eventos y sincronización):** `mqtt.consumir_recien_conectado()`, `alumbrado.consumir_cambio()` o `ambiental.consumir_cambio()` → publica estados actualizados.
   - **Prioridad 3 (telemetría periódica):** cada `1500 ms` publica `gas/porcentaje` y cada `15000 ms` refresca estados retenidos.

### 3.4 Trazabilidad con los 6 widgets obligatorios de `IoT MQTT Panel` (Sec. 4.5 del PDF)

| # | Requisito PDF (Sec. 4.5) | Widget sugerido | Tópico(s) vinculados |
|---:|---|---|---|
| 1 | Selector modo alumbrado (manual/automático) | Switch / Combo / Buttons | Pub: `.../alumbrado/modo/set` · Sub: `.../alumbrado/modo` |
| 2 | Botón encender/apagar manualmente alumbrado | Switch / Button | Pub: `.../alumbrado/cmd` · Sub: `.../alumbrado/estado` |
| 3 | Indicador visual estado actual del alumbrado | LED / Text Indicator | Sub: `.../alumbrado/estado` (`ON`/`OFF`) |
| 4 | Indicador gráfico % concentración de gases | Gauge / Line Graph (`0..100`) | Sub: `.../gas/porcentaje` |
| 5 | Botón encender/apagar alarma sonora | Switch / Button | Pub: `.../alarma/cmd` · Sub: `.../alarma/estado` |
| 6 | Indicador visual estado de peligro de la ciudad | LED / Multi-state Indicator | Sub: `.../alarma/peligro` (`PELIGRO`/`NORMAL`) |

---

## 4. Máquina de Estados del Semáforo y Pantalla OLED

### 4.1 Tiempos oficiales (Tabla 1 del PDF)

| Estado | Constante | Símbolo PDF | Duración (s) | Etiqueta OLED |
|---|---|---|---:|---|
| `RESET` | `T_RESET_S` | `tRESET` | **3** | `tReset` |
| `VERDE1` | `T_VERDE1_S` | `tVERDE1` | **15** | `tVerde1` |
| `AMAR1` | `T_AMAR1_S` | `tAMAR1` | **4** | `tAmar1` |
| `VERDE2` | `T_VERDE2_S` | `tVERDE2` | **10** | `tVerde2` |
| `AMAR2` | `T_AMAR2_S` | `tAMAR2` | **3** | `tAmar2` |
| `VERDE3` | `T_VERDE3_S` | `tVERDE3` | **5** | `tVerde3` |
| `ROJO` | `T_ROJO_S` | `tROJO` | **6** | `tRojo` |

### 4.2 Salidas por estado y política de solicitud peatonal

| Estado | Principal (R/A/V) | Secundaria (R/A/V) | Peatonal (R/V) | ¿Acepta `BTN_PEATON`? | Acción al entrar sobre LED Azul |
|---|---|---|---|---|---|
| `RESET` | **R** (1,0,0) | **R** (1,0,0) | **R** (1,0) | **NO (bloqueado)** | Apaga automáticamente (`peaton_solicitado = False`) |
| `VERDE1` | **V** (0,0,1) | **R** (1,0,0) | **R** (1,0) | Sí | Conserva estado actual |
| `AMAR1` | **A** (0,1,0) | **R** (1,0,0) | **R** (1,0) | Sí | Conserva estado actual |
| `VERDE2` | **R** (1,0,0) | **V** (0,0,1) | **R** (1,0) | Sí | Conserva estado actual |
| `AMAR2` | **R** (1,0,0) | **A** (0,1,0) | **R** (1,0) | Sí | Conserva estado actual |
| `VERDE3` | **R** (1,0,0) | **R** (1,0,0) | **V** (0,1) | **NO (bloqueado)** | **Apaga automáticamente** (`peaton_solicitado = False`) |
| `ROJO` | **R** (1,0,0) | **R** (1,0,0) | **R** (1,0) | Sí | Conserva estado actual |

### 4.3 Tabla de transiciones del semáforo

| Estado actual | Condición / Evento | Estado siguiente | Efectos adicionales |
|---|---|---|---|
| *Cualquiera* | Flanco descendente confirmado en `BTN_RESET` (o encendido inicial) | `RESET` | `peaton_solicitado = False`, LED azul OFF, reinicia `t_estado = ahora` |
| `RESET` | `ticks_diff(ahora, t_estado) >= 3000` | `VERDE1` | — |
| `VERDE1` | `ticks_diff(ahora, t_estado) >= 15000` | `AMAR1` | — |
| `AMAR1` | `ticks_diff(ahora, t_estado) >= 4000` | `VERDE2` | — |
| `VERDE2` | `ticks_diff(ahora, t_estado) >= 10000` | `AMAR2` | — |
| `AMAR2` | `ticks_diff(ahora, t_estado) >= 3000` y `peaton_solicitado == False` | `VERDE1` | Ciclo regular sin extensión peatonal |
| `AMAR2` | `ticks_diff(ahora, t_estado) >= 3000` y `peaton_solicitado == True` | `VERDE3` | **Desactiva automáticamente** `peaton_solicitado = False` y LED azul OFF |
| `VERDE3` | `ticks_diff(ahora, t_estado) >= 5000` | `ROJO` | Todos los semáforos a rojo de despeje |
| `ROJO` | `ticks_diff(ahora, t_estado) >= 6000` | `VERDE1` | Si se pulsó `BTN_PEATON` durante `ROJO`, queda memorizado para el fin de `AMAR2` |

### 4.4 Invariantes y visualización OLED

- **Invariante de seguridad vial:** En todo instante, exactamente un LED está encendido en Vía Principal, exactamente uno en Vía Secundaria y exactamente uno en Peatonal; nunca existen dos vías en verde simultáneamente.
- **Tiempo restante OLED (1 a 99 segundos en decimal, nunca 0):**
  ```python
  restante_ms = max(0, duracion_ms - ticks_diff(ahora, t_estado))
  restante_s = max(1, min(99, (restante_ms + 999) // 1000))
  ```
- **Redibujo diferencial:** `PantallaOLED` memoriza `(etiqueta, segundos, peaton_solicitado, mqtt_ok, alerta_gas)` y solo llama a `oled.show()` cuando al menos un campo cambia.
- **Disposición visual (128×64):**
  - `y = 0`: Encabezado y conectividad (`CIUDAD  MQTT:OK` / `OFF`).
  - `y = 18` y `y = 34`: Etapa (`tVerde1`, etc.) y tiempo restante decimal (`15 Seg`).
  - `y = 54`: Estado de solicitud peatonal (`PEATON: SOLIC.` / `PEATON: ---`) e indicador `!GAS!` si hay peligro ambiental.

---

## 5. Políticas de Negocio: Alumbrado Público y Alarma Ambiental

### 5.1 Sistema de Alumbrado Público (`ControladorAlumbrado`)

- **Modo inicial:** `"AUTO"`.
- **Lectura LDR:** Muestreo cada `T_MUESTREO_LDR_MS = 200 ms`, exigiendo `LDR_LECTURAS_ESTABLES = 2` lecturas consecutivas iguales para confirmar cambio de iluminación (filtro anti-parpadeo).
- **Polaridad:** `esta_oscuro = (lectura == (1 if LDR_OSCURO_EN_ALTO else 0))`.
- **Cambio de modo (`set_modo`):**
  - `MANUAL → AUTO`: reevalúa de inmediato el estado del LDR y aplica el valor correspondiente al LED blanco.
  - `AUTO → MANUAL`: conserva el estado actual del LED blanco hasta recibir un comando manual.
- **Política de comando manual en `AUTO`:** Si llega `alumbrado/cmd` mientras el modo es `"AUTO"`, **se ignora el comando** (no se altera el LED blanco) y se marca `cambio_pendiente = True` para republicar inmediatamente `alumbrado/estado` real y mantener sincronizado el dashboard.

### 5.2 Monitoreo Ambiental (MQ-9) y FSM de Alarma (`MonitorAmbiental`)

- **Muestreo ADC1:** Lectura de `ADC(Pin(34), atten=ADC.ATTN_11DB)` (equivalente a `adc.atten(ADC.ATTN_11DB)`, rango lineal aprox. `150–2450 mV` en MicroPython ESP32, compatible con el divisor `10 kΩ / 10 kΩ`) vía `read_u16()` (`0..65535`) cada `T_MUESTREO_GAS_MS = 250 ms` con promedio móvil de `MQ9_VENTANA_MUESTRAS = 5` muestras.
- **Cálculo de porcentaje:**
  $$\text{gas\_pct} = \text{clamp}\left(\text{round}\left(\frac{\text{adc\_prom} - \text{MQ9\_ADC\_MIN}}{\text{MQ9\_ADC\_MAX} - \text{MQ9\_ADC\_MIN}} \times 100\right),\ 0,\ 100\right)$$
- **Umbrales con histéresis:** Alerta automática con `gas_pct > 90` (`UMBRAL_GAS_ALERTA = 90`); recuperación segura con `gas_pct <= 88` (`UMBRAL_GAS_RECUPERACION = 88`).

#### Tabla de estados y transiciones de la alarma (4 estados)

| Estado actual | Salida Buzzer | `alarma/peligro` | Evento | Estado siguiente | Efectos / Publicación |
|---|---|---|---|---|---|
| `NORMAL` | `OFF` | `"NORMAL"` | `gas_pct > 90` | `AUTO_ALERTA` | Enciende buzzer, `alerta_prioritaria = True` (envío MQTT inmediato) |
| `NORMAL` | `OFF` | `"NORMAL"` | `alarma/cmd = "ON"` | `MANUAL_ON` | Enciende buzzer (alarma preventiva), marca cambio |
| `MANUAL_ON` | `ON` | `"NORMAL"` | `alarma/cmd = "OFF"` | `NORMAL` | Apaga buzzer, marca cambio |
| `MANUAL_ON` | `ON` | `"NORMAL"` | `gas_pct > 90` | `AUTO_ALERTA` | Mantiene buzzer ON, `peligro = "PELIGRO"`, `alerta_prioritaria = True` |
| `AUTO_ALERTA` | `ON` | `"PELIGRO"` | `alarma/cmd = "OFF"` | `SILENCIADA` | Apaga buzzer; `peligro` sigue `"PELIGRO"` (no se reactiva sola mientras gas > 90%) |
| `AUTO_ALERTA` | `ON` | `"PELIGRO"` | `gas_pct <= 88` | `NORMAL` | Apaga buzzer automáticamente, `peligro = "NORMAL"`, marca cambio |
| `SILENCIADA` | `OFF` | `"PELIGRO"` | `gas_pct > 90` (sigue alto) | `SILENCIADA` | **Mantiene buzzer apagado** (evita reactivación inmediata tras silenciar) |
| `SILENCIADA` | `OFF` | `"PELIGRO"` | `alarma/cmd = "ON"` | `AUTO_ALERTA` | Reactiva buzzer, `peligro` sigue `"PELIGRO"`, marca cambio |
| `SILENCIADA` | `OFF` | `"PELIGRO"` | `gas_pct <= 88` | `NORMAL` | Rearma el sistema de alerta, `peligro = "NORMAL"`, marca cambio |

---

## 6. Contratos de Módulos y Firmas Públicas (Sesiones 2 a 4)

Ninguna sesión puede inventar nombres de módulos, clases ni métodos fuera de estas firmas:

### 6.1 `Final/firmware/config.py` (Sesión 1)
- Módulo de **constantes puras en Python** (prohibido importar `machine` dentro de `config.py`).
- Expone `PIN_*`, `PINES_SISTEMA`, `PINES_PROHIBIDOS`, `PINES_ADC1`, `PINES_SOLO_ENTRADA`, `T_*_S`, `TIEMPOS_SEMAFORO_S`, `ETIQUETAS_OLED_SEMAFORO`, `EN_WOKWI`, `BUZZER_ACTIVO_EN_ALTO`, `LDR_OSCURO_EN_ALTO`, `MQ9_ADC_MIN`, `MQ9_ADC_MAX`, `UMBRAL_GAS_ALERTA`, `UMBRAL_GAS_RECUPERACION`, `MQTT_*`, `TOPIC_*`, `TOPICOS_SUSCRIPCION`, `TOPICOS_PUBLICACION`, `PAYLOAD_*`.

### 6.2 `Final/firmware/secrets.py` y `secrets.example.py` (Sesión 1)
- Expone `WIFI_SSID`, `WIFI_PASSWORD`, `WOKWI_SSID`, `WOKWI_PASSWORD`.

### 6.3 `Final/firmware/semaforo.py` (Sesión 2)
```python
class Pulsador:
    def __init__(self, gpio, antirrebote_ms=config.T_ANTIRREBOTE_MS, pull_up=True, pin_factory=None): ...
    def actualizar(self, ahora: int) -> bool: ...  # True solo en flanco descendente confirmado

class ControladorSemaforo:
    def __init__(self, ahora: int = 0, pin_factory=None): ...
    def paso(self, ahora: int) -> None: ...
    def reiniciar(self, ahora: int) -> None: ...
    def solicitar_peaton(self) -> bool: ...        # False si estado en ("RESET", "VERDE3")
    def tiempo_restante_s(self, ahora: int) -> int: ...  # Siempre entero en [1..99]
    def etiqueta_oled(self) -> str: ...            # "tReset", "tVerde1", ...
    def estado_luces(self) -> dict: ...            # Snapshot de los 9 LEDs para inspección/tests
    def apagar_todo(self) -> None: ...
    # Atributos públicos de solo lectura: estado (str), peaton_solicitado (bool)
```

### 6.4 `Final/firmware/oled_ui.py` (Sesión 2)
```python
class PantallaOLED:
    def __init__(self, sda=config.PIN_OLED_SDA, scl=config.PIN_OLED_SCL,
                 i2c=None, display=None, rotacion=config.OLED_ROTACION): ...
    def actualizar(self, etiqueta: str, segundos: int, peaton_solicitado: bool,
                   mqtt_ok: bool = False, alerta_gas: bool = False) -> bool: ...  # True si redibujó
    def mostrar_mensaje(self, linea1: str, linea2: str = "") -> None: ...
    def limpiar(self) -> None: ...
    # Atributos públicos: disponible (bool), en_wokwi (bool)
```

### 6.5 `Final/firmware/alumbrado.py` (Sesión 3)
```python
class ControladorAlumbrado:
    def __init__(self, ahora: int = 0, pin_factory=None): ...
    def paso(self, ahora: int) -> None: ...
    def set_modo(self, modo: str) -> bool: ...     # "AUTO" | "MANUAL"
    def set_manual(self, encender: bool) -> bool: ...
    def estado_str(self) -> str: ...               # "ON" | "OFF"
    def modo_str(self) -> str: ...                 # "AUTO" | "MANUAL"
    def consumir_cambio(self) -> bool: ...
    def apagar(self) -> None: ...
```

### 6.6 `Final/firmware/ambiental.py` (Sesión 3)
```python
class Buzzer:
    def __init__(self, gpio=config.PIN_BUZZER, en_wokwi=config.EN_WOKWI,
                 activo_en_alto=config.BUZZER_ACTIVO_EN_ALTO, pin_factory=None, pwm_factory=None): ...
    def encender(self) -> None: ...
    def apagar(self) -> None: ...
    # Atributo público: activo (bool)

class MonitorAmbiental:
    def __init__(self, ahora: int = 0, adc=None, buzzer=None, pin_factory=None): ...
    def paso(self, ahora: int) -> None: ...
    def set_alarma_remota(self, encender: bool) -> None: ...
    def porcentaje(self) -> int: ...               # Entero 0..100
    def en_peligro(self) -> bool: ...
    def peligro_str(self) -> str: ...              # "PELIGRO" | "NORMAL"
    def alarma_activa(self) -> bool: ...
    def alarma_str(self) -> str: ...               # "ON" | "OFF"
    def consumir_prioridad(self) -> bool: ...
    def consumir_cambio(self) -> bool: ...
    def apagar(self) -> None: ...
    # Atributo público: estado_alarma (str: NORMAL | MANUAL_ON | AUTO_ALERTA | SILENCIADA)
```

### 6.7 `Final/firmware/mqtt_manager.py` (Sesión 4)
```python
class GestorMQTT:
    def __init__(self, ssid: str, password: str,
                 on_alumbrado_modo=None, on_alumbrado_cmd=None, on_alarma_cmd=None,
                 broker_primario=config.MQTT_BROKER_PRIMARIO,
                 broker_respaldo=config.MQTT_BROKER_RESPALDO,
                 port=config.MQTT_PORT, wlan=None, client_factory=None, client_id=None): ...
    def paso(self, ahora: int) -> None: ...        # FSM no bloqueante: WIFI -> MQTT -> check_msg/ping
    def publicar(self, topico: str, valor, retain: bool = False) -> bool: ...
    def consumir_recien_conectado(self) -> bool: ...
    def desconectar(self) -> None: ...
    # Atributos públicos: conectado (bool), estado (str)
```

### 6.8 `Final/firmware/main.py` (Sesión 4)
- Orquesta `PantallaOLED`, `ControladorSemaforo`, `ControladorAlumbrado`, `MonitorAmbiental` y `GestorMQTT` dentro de un único bucle cooperativo no bloqueante (`sleep_ms(config.T_CICLO_MAIN_MS)` = `10 ms`) con `gc.collect()` periódico y apagado seguro en `finally:`.

---

## 7. Reglas No Negociables de Implementación

1. **Cero bloqueos:** Prohibido usar `time.sleep()` largos o `client.wait_msg()`. Toda temporización utiliza `utime.ticks_ms()` y `utime.ticks_diff()`.
2. **Resiliencia ante desconexión:** Si el WiFi o el broker MQTT caen o lanzan `OSError`, el semáforo, la OLED, el alumbrado automático y la alarma sonora local continúan operando normalmente.
3. **Compatibilidad con pruebas unitarias en PC (CPython):** Los módulos soportan `try: import utime as time / except ImportError: import time` e inyección opcional de dependencias (`pin_factory`, `adc`, `display`, `wlan`, `client_factory`).
4. **Licencias de drivers locales:** `sh1106.py` se reutiliza intacto de Práctica 4; `umqtt_simple.py` corresponde al módulo oficial de `micropython-lib` (licencia MIT), sin dependencias externas.
