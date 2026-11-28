# Guía de Montaje en Protoboard, Seguridad Eléctrica y Calibración — Sesión 6

> **Proyecto Final:** Ciudad Inteligente con ESP32, MicroPython y MQTT  
> **Curso:** Arquitectura de Hardware — Politécnico Colombiano Jaime Isaza Cadavid (Semestre 2026-2)  
> **Grupo:** TMV  
> **Referencias normativas:** `Final/CONTRATO_SISTEMA.md` · `Final/firmware/config.py` · `practica4/Guía de montaje – Batack ESP32.pdf`

Esta guía cubre el **montaje en banco sobre dos protoboards**, las **verificaciones de seguridad eléctrica con multímetro** (obligatorias antes de conectar el ESP32 por USB o el pin `GPIO34`), la ejecución de los **4 micro-scripts de diagnóstico** (`Final/tests_hw/01` a `04`) y el **procedimiento de calibración real** para actualizar `Final/firmware/config.py` y `Final/firmware/secrets.py`.

> **Alcance de esta sesión:** Todo se arma y valida sobre protoboard. **No fijar ni pegar cables todavía a la maqueta definitiva** hasta aprobar las 4 pruebas de banco.

### Láminas para el montaje

La [vista completa en dos protoboards](imagenes_montaje/07_montaje_completo_en_protoboards.png) muestra la ubicación de los componentes y el recorrido de los jumpers. En la [lámina pin a pin](imagenes_montaje/06_esp32_protoboard_pin_a_pin.png) se puede seguir cada uno de los 17 GPIO hasta su terminal. Las filas, columnas y posiciones de los componentes son una distribución de referencia. Confirme en sus piezas la continuidad de los rieles, la serigrafía de los módulos y el patillaje de ambos transistores.

Para medir el divisor del MQ-9, deje libre GPIO34 durante el paso S2. El jumper entre el punto de prueba y GPIO34 aparece instalado en la vista completa, que representa el circuito después de verificar la tensión.

| Detalle | Lámina |
| --- | --- |
| Alimentación y tierra común | [Bahía y rieles](imagenes_montaje/02_bahia_y_rieles.png) |
| Ocho LED, pantalla y pulsadores | [Cruce, OLED y botones](imagenes_montaje/03_cruce_oled_y_botones.png) |
| Dos etapas con 2N2222 | [Farola y solicitud peatonal](imagenes_montaje/04_farola_y_solicitud.png) |
| Divisor y punto de prueba | [Sensores y buzzer](imagenes_montaje/05_sensores_y_buzzer.png) |
| Distribución en la base de MDF | [Vista ilustrativa de la maqueta](imagenes_montaje/01_vista_maqueta.png) |

---

## 1. Lista de materiales (BOM)

| Cantidad | Componente | Notas técnicas / Contrato |
|---:|---|---|
| 1 | ESP32 DevKitC de 38 pines (`ESP32-WROOM-32D`) | MicroPython v1.20+ |
| 1 | Cable USB de **datos** corto y de buena calidad | Evita *brownout resets* ante picos combinados de MQ-9 (~150 mA) + WiFi (~250 mA) |
| 2 | Protoboards de 830 puntos (rieles desprendibles) | Mismo formato en paralelo de la Práctica 4 |
| 8 | LEDs de 5 mm para semáforos (3 rojos, 2 amarillos, 3 verdes) | Alimentación directa desde GPIO (`3.3 V`) |
| 8 | Resistencias de `150 Ω` a `220 Ω` (recomendado `220 Ω`, rojo-rojo-café) | Una por cada LED de semáforo ($I_F \approx 5.9\text{--}8.7\,\text{mA}$) |
| 1 | LED de 5 mm **Azul** (Peatón Solicitado) | Etapa `2N2222` desde riel `5 V` |
| 1 | LED de 5 mm **Blanco** (Alumbrado Público) | Etapa `2N2222` desde riel `5 V` |
| 2 | Transistores NPN `2N2222` / `2N2222A` (encapsulado TO-92) | Emisor común para LED Azul y LED Blanco |
| 2 | Resistencias de `1 kΩ` (café-negro-rojo) | Resistencias de base $R_B$ de los `2N2222` |
| 2 | Resistencias de `150 Ω` (café-verde-café) | Resistencias limitadoras de colector $R_L$ (LED Azul y Blanco) |
| 2 | Pulsadores táctiles de 4 patas (`BTN_PEATON`, `BTN_RESET`) | Activos en bajo a `GND` con `Pin.PULL_UP` interno |
| 1 | Pantalla OLED 1.3" I2C `SH1106` (4 pines) | `3.3 V`, dirección `0x3C`, `400 kHz` |
| 1 | Módulo Buzzer activo `TAR-BUZZER-ACT` (3 pines) | **VCC a `3.3 V` (NUNCA 5 V)** |
| 1 | Módulo sensor de luz `TAR-LDR-2` | **VCC a `3.3 V`**, salida digital `DO` segura (`0..3.3 V`) |
| 1 | Módulo sensor de gas `TAR-MQ-9` | **VCC a `5 V`**, salida `AO` por divisor `10 kΩ / 10 kΩ` |
| 2 | Resistencias de `10 kΩ` (café-negro-naranja) | Divisor resistivo $R_1 / R_2$ para `MQ-9 AO → GPIO34` |
| ~50 | Cables macho-macho y macho-hembra | Colores diferenciados: rojo (`5 V`), naranja/amarillo (`3.3 V`), negro (`GND`) |
| 1 | Multímetro digital | **Obligatorio** para continuidad y medición del divisor MQ-9 |
| 1 | Fuente segura de gas de prueba | Encendedor **sin llama/sin chispa** o algodón con alcohol antiséptico |

---

## 2. Disposición en dos protoboards y separación de rieles

Se reutiliza la disposición física a caballo de la Práctica 4 (`practica4/Guía de montaje – Batack ESP32.pdf`), adaptando los rieles para separar **`3.3 V`** y **`5 V`**:

1. **Preparar las protoboards (USB desconectado):**
   - Retire el riel inferior de la **Protoboard 1 (`B1`, arriba)** y el riel superior de la **Protoboard 2 (`B2`, abajo)**.
   - Coloque `B1` arriba y `B2` abajo separadas aproximadamente **`1.7 cm`** y fíjelas con cinta a una base firme.
2. **Insertar el ESP32 DevKitC (38 pines):**
   - Oriente el conector **USB hacia la izquierda**.
   - Inserte la fila superior del ESP32 (`3V3 … 5V`) en **`B1` fila `j`**, columnas `2–20`, y la fila inferior (`GND … CLK`) en **`B2` fila `a`**, columnas `2–20`.
   - Verifique siempre la **serigrafía impresa en su placa ESP32**: lo que manda es el número `GPIO`, no la columna.
3. **Rieles de alimentación estrictamente separados (¡MUY IMPORTANTE!):**
   - **Riel `+` de `B1` = `3.3 V`:** Conecte el pin `3V3` del ESP32 al riel `+` de `B1`. Alimenta **OLED SH1106**, **`TAR-LDR-2`** y **`TAR-BUZZER-ACT`**.
   - **Riel `+` de `B2` = `5 V` (`VIN`):** Conecte el pin `5V` / `VIN` del ESP32 al riel `+` de `B2`. Alimenta **`TAR-MQ-9` (VCC)** y las **ramas de colector de los 2 transistores `2N2222`** (LED Azul y LED Blanco).
   - **NUNCA puentee el riel `+` de `B1` (`3.3 V`) con el riel `+` de `B2` (`5 V`).**
   - **Riel `−` de `B1` y riel `−` de `B2` = `GND` común:** Conecte el pin `GND` del ESP32 al riel `−` de `B1` y **sí puentee** el riel `−` de `B1` con el riel `−` de `B2` en el extremo derecho.
   - Si alguna protoboard tiene rieles partidos en la mitad (línea roja/azul interrumpida), puentee las mitades del mismo riel manteniendo separados `3.3 V` y `5 V`.

---

## 3. Protocolo obligatorio de seguridad eléctrica (ANTES de conectar USB y GPIO34)

No omita ninguno de estos 4 pasos. Un error de alimentación o un voltaje `> 3.3 V` en `GPIO34` puede dañar permanentemente el ESP32.

### Paso S1 — Prueba de continuidad en frío (USB desconectado)
Con el multímetro en modo **continuidad (pitido / Ω)** y el ESP32 **sin cable USB**:
- [ ] Medir entre **`5 V` (riel `+` de `B2`)** y **`GND` (riel `−`)**: **NO debe pitar** (circuito abierto).
- [ ] Medir entre **`3.3 V` (riel `+` de `B1`)** y **`GND` (riel `−`)**: **NO debe pitar**.
- [ ] Medir entre **`5 V` (riel `+` de `B2`)** y **`3.3 V` (riel `+` de `B1`)**: **NO debe pitar** (confirma separación de rieles).
- [ ] Medir entre **`GND` de `B1`** y **`GND` de `B2`**: **SÍ debe pitar** ($\approx 0\,\Omega$, confirma tierra común).

### Paso S2 — Verificación obligatoria del divisor `10 kΩ / 10 kΩ` del MQ-9 ($\le 2.6\,\text{V}$) ANTES de conectar `GPIO34`
1. Arme el divisor resistivo del `TAR-MQ-9` dejando **`Nodo_ADC` DESCONECTADO del ESP32 (`GPIO34` libre)**:
   - `MQ-9 VCC` → riel **`5 V`** (`B2 +`)
   - `MQ-9 GND` → **`GND`** (`B2 −`)
   - `MQ-9 AO` → `R1 (10 kΩ)` → **`Nodo_ADC`** → `R2 (10 kΩ)` → **`GND`**
2. Conecte el cable USB para energizar el riel `5 V` del MQ-9 y **espere 2 a 3 minutos de precalentamiento** (la resistencia calefactora interna se entibia y la salida `AO` se estabiliza).
3. Coloque el multímetro en **Voltaje DC (`20 V DC`)**, punta negra en `GND` y punta roja en **`Nodo_ADC`**:
   - **En aire limpio:** anote el voltaje medido (típicamente `0.2 V – 0.9 V`).
   - **Con gas de prueba** (acerque gas de encendedor **sin llama ni chispa**, o un algodón con alcohol antiséptico a 1–2 cm del sensor): observe el voltaje máximo en `Nodo_ADC`.
4. **Criterio de aprobación obligatorio:**
   - El voltaje en `Nodo_ADC` **NUNCA debe superar `2.6 V`** (con `AO` máx. `5.0 V`, el divisor `10 kΩ / 10 kΩ` entrega $V_{\text{ADC}} = 0.5 \cdot V_{AO} \le 2.5\,\text{V}$, muy por debajo del límite absoluto de `3.3 V` del ESP32).
   - Si mide más de `2.6 V`, **NO conecte `GPIO34`**: desconecte USB y revise los valores de `R1` y `R2` (deben ser ambos `10 kΩ`, café-negro-naranja) y la conexión a `GND` de `R2`.
5. Solo cuando confirme $V_{\text{Nodo\_ADC}} \le 2.6\,\text{V}$ bajo gas máximo, desconecte USB y conecte **`Nodo_ADC` → `GPIO34`**.

### Paso S3 — Verificación de pines de los transistores `2N2222`
- Mire la **cara plana** del encapsulado TO-92 con las patas hacia abajo:
  - En **`2N2222A` / `PN2222A`**: de izquierda a derecha son **E – B – C** (Emisor, Base, Colector).
  - En algunos lotes `2N2222` metálicos o variantes `P2N2222A`, el orden puede ser **C – B – E**; verifique la serigrafía del encapsulado o pruebe la ganancia/diodo base-emisor con el multímetro antes de energizar.

### Paso S4 — Reglas de seguridad en laboratorio
- **Nunca usar fuego abierto** cerca del `TAR-MQ-9`. Use únicamente vapor de alcohol antiséptico en algodón o gas de encendedor **presionando solo la válvula sin activar la chispa**.
- **Nunca conectar `TAR-LDR-2` ni `TAR-BUZZER-ACT` a `5 V`:** ambos van estrictamente a **`3.3 V`**.
- **Nunca usar pines prohibidos** `{0, 1, 2, 3, 6, 7, 8, 9, 10, 11, 12}` ni activar `Pin.PULL_UP` en `GPIO34` o `GPIO35` (son *input-only*).

---

## 4. Tabla definitiva de conexiones pin-a-pin (17 GPIOs)

Coherente 100 % con `Final/CONTRATO_SISTEMA.md` y `Final/firmware/config.py`:

| # | Constante en `config.py` | Módulo / Señal | GPIO | Dirección | Riel VCC | Conexión eléctrica exacta |
|---:|---|---|---:|---|---|---|
| 1 | `PIN_OLED_SDA` | OLED 1.3" SH1106 — SDA | `21` | I2C | `3.3 V` | `GPIO21 → SDA` (OLED `VCC → 3.3 V`, `GND → GND`) |
| 2 | `PIN_OLED_SCL` | OLED 1.3" SH1106 — SCL | `22` | I2C | `3.3 V` | `GPIO22 → SCL` (bus `0x3C`, `400 kHz`) |
| 3 | `PIN_BUZZER` | Buzzer activo `TAR-BUZZER-ACT` | `15` | Salida | **`3.3 V`** | `GPIO15 → I/O`, `VCC → 3.3 V` (**nunca 5 V**), `GND → GND` |
| 4 | `PIN_SEM_P_ROJO` | Semáforo Principal — Rojo | `23` | Salida | GPIO | `GPIO23 → R (150–220 Ω) → Ánodo (+) LED Rojo → Cátodo (−) → GND` |
| 5 | `PIN_SEM_P_AMARILLO` | Semáforo Principal — Amarillo | `19` | Salida | GPIO | `GPIO19 → R (150–220 Ω) → Ánodo (+) LED Amarillo → Cátodo (−) → GND` |
| 6 | `PIN_SEM_P_VERDE` | Semáforo Principal — Verde | `18` | Salida | GPIO | `GPIO18 → R (150–220 Ω) → Ánodo (+) LED Verde → Cátodo (−) → GND` |
| 7 | `PIN_SEM_S_ROJO` | Semáforo Secundaria — Rojo | `5` | Salida | GPIO | `GPIO5 → R (150–220 Ω) → Ánodo (+) LED Rojo → Cátodo (−) → GND` |
| 8 | `PIN_SEM_S_AMARILLO` | Semáforo Secundaria — Amarillo | `17` | Salida | GPIO | `GPIO17 → R (150–220 Ω) → Ánodo (+) LED Amarillo → Cátodo (−) → GND` |
| 9 | `PIN_SEM_S_VERDE` | Semáforo Secundaria — Verde | `16` | Salida | GPIO | `GPIO16 → R (150–220 Ω) → Ánodo (+) LED Verde → Cátodo (−) → GND` |
| 10 | `PIN_SEM_PEAT_ROJO` | Semáforo Peatonal — Rojo | `4` | Salida | GPIO | `GPIO4 → R (150–220 Ω) → Ánodo (+) LED Rojo → Cátodo (−) → GND` |
| 11 | `PIN_SEM_PEAT_VERDE` | Semáforo Peatonal — Verde | `25` | Salida | GPIO | `GPIO25 → R (150–220 Ω) → Ánodo (+) LED Verde → Cátodo (−) → GND` |
| 12 | `PIN_LED_PEATON_SOLICITADO` | LED Peatón Solicitado (Azul) | `26` | Salida | **`5 V`** | `GPIO26 → RB (1 kΩ) → Base 2N2222`; `5 V → RL (150 Ω) → LED Azul → Colector`; `Emisor → GND` |
| 13 | `PIN_LED_ALUMBRADO` | LED Alumbrado Público (Blanco) | `27` | Salida | **`5 V`** | `GPIO27 → RB (1 kΩ) → Base 2N2222`; `5 V → RL (150 Ω) → LED Blanco → Colector`; `Emisor → GND` |
| 14 | `PIN_BTN_PEATON` | Pulsador Paso Peatonal | `32` | Entrada | Interno | `GPIO32 → Pata 1 pulsador` · `Pata diagonal → GND` (`Pin.PULL_UP` interno) |
| 15 | `PIN_BTN_RESET` | Pulsador Reset Semáforo | `33` | Entrada | Interno | `GPIO33 → Pata 1 pulsador` · `Pata diagonal → GND` (`Pin.PULL_UP` interno) |
| 16 | `PIN_MQ9_ADC` | Sensor Gas `TAR-MQ-9` (`AO`) | `34` | Entrada ADC1 | **`5 V`** | `AO → R1 (10 kΩ) → GPIO34` y `GPIO34 → R2 (10 kΩ) → GND` (**sin `PULL_UP`**) |
| 17 | `PIN_LDR_DO` | Sensor Luz `TAR-LDR-2` (`DO`) | `35` | Entrada digital | **`3.3 V`** | `VCC → 3.3 V`, `GND → GND`, `DO → GPIO35` (**sin `PULL_UP`**) |

> **Identificación de LEDs:** La **pata larga** es el **ánodo (`+`)**; la **pata corta** (lado plano del borde plástico) es el **cátodo (`−`)**.

---

## 5. Diagramas de los circuitos críticos

### 5.1 Etapas de conmutación con transistor `2N2222` (LED Azul `GPIO26` y LED Blanco `GPIO27`)

Los LEDs azul y blanco tienen $V_f \approx 3.0\text{--}3.4\,\text{V}$, por lo que se alimentan desde **`5 V`** mediante un transistor `2N2222` en emisor común ($I_B = 2.6\,\text{mA}$, $I_C \approx 10.7\,\text{mA}$, saturación plena):

```text
                        Riel 5 V (B2 +)
                              │
                             ┌┴┐
                             │ │  RL = 150 Ω (café-verde-café)
                             └┬┘
                              │
                            ──┴──  Ánodo (+)  [LED Azul (GPIO26) o LED Blanco (GPIO27)]
                            \   /
                             \ /
                            ──┬──  Cátodo (−)
                              │
                              ├── Colector (C)
              RB = 1 kΩ     │/
  GPIO26/27 ──[▓▓▓▓▓]───────┤  2N2222A (TO-92 cara plana: E - B - C)
  (3.3 V)   (café-neg-rojo) │\
                              ├── Emisor (E)
                              │
                             ─┴─  GND común
```

Arme **dos circuitos idénticos**:
1. **Peatón Solicitado:** `GPIO26` → `1 kΩ` → Base Q1; `5 V` → `150 Ω` → LED **Azul** → Colector Q1; Emisor Q1 → `GND`.
2. **Alumbrado Público:** `GPIO27` → `1 kΩ` → Base Q2; `5 V` → `150 Ω` → LED **Blanco** → Colector Q2; Emisor Q2 → `GND`.

### 5.2 Divisor resistivo `10 kΩ / 10 kΩ` del sensor de gas `TAR-MQ-9` (`GPIO34`)

```text
  Riel 5 V (B2 +) ──► TAR-MQ-9 [VCC]
  GND común       ──► TAR-MQ-9 [GND]
                      TAR-MQ-9 [DO]  (sin conectar)
                      TAR-MQ-9 [AO] (0..5.0 V)
                                 │
                                ┌┴┐
                                │ │  R1 = 10 kΩ (café-negro-naranja)
                                └┬┘
                                 │
                                 ├──────────────► [MEDIR AQUÍ CON MULTÍMETRO <= 2.6 V]
                                 │                  Solo tras confirmar <= 2.6 V:
                                 │                  conectar a ESP32 GPIO34 (ADC1)
                                ┌┴┐
                                │ │  R2 = 10 kΩ (café-negro-naranja)
                                └┬┘
                                 │
                                ─┴─  GND común
```

### 5.3 Sensor de luz `TAR-LDR-2` (`GPIO35`) y Buzzer activo `TAR-BUZZER-ACT` (`GPIO15`)

```text
  TAR-LDR-2 (alimentación 3.3 V OBLIGATORIA)          TAR-BUZZER-ACT (alimentación 3.3 V OBLIGATORIA)
  ┌──────────────┐                                    ┌──────────────────┐
  │ VCC ─────────┼──► Riel 3.3 V (B1 +)               │ VCC ─────────────┼──► Riel 3.3 V (B1 +)  [NUNCA 5 V]
  │ GND ─────────┼──► GND común                       │ GND ─────────────┼──► GND común
  │ DO  ─────────┼──► ESP32 GPIO35 (Pin.IN sin PU)    │ I/O ─────────────┼──► ESP32 GPIO15 (Pin.OUT)
  │ AO  (libre)  │                                    └──────────────────┘
  └──────────────┘
```

### 5.4 Pulsadores táctiles de 4 patas (`GPIO32` y `GPIO33`)

Coloque cada pulsador sobre el canal central de la protoboard y use **patas diagonalmente opuestas** (garantiza que siempre quedan en lados distintos del interruptor interno, sin importar la orientación):

```text
  ESP32 GPIO32 (BTN_PEATON) ──► Pata superior-izq  [●  ●]
                                                    [●  ●] Pata inferior-der ──► GND común

  ESP32 GPIO33 (BTN_RESET)  ──► Pata superior-izq  [●  ●]
                                                    [●  ●] Pata inferior-der ──► GND común
```

---

## 6. Carga de archivos y ejecución de los 4 micro-scripts de banco

Antes de correr los scripts de `Final/tests_hw/`, el ESP32 debe tener en su memoria flash raíz los 4 archivos de soporte:
- `config.py`
- `secrets.py` (copiado desde `Final/firmware/secrets.example.py` con el SSID/clave del hotspot real)
- `sh1106.py`
- `umqtt_simple.py`

### Opción A (rápida desde terminal): `uv run --with mpremote`

Ejecute desde la carpeta raíz del proyecto (`c:\Users\sebas\OneDrive\Desktop\arquitectura`):

```powershell
# 1. Verificar que el ESP32 sea detectado por USB
uv run --with mpremote devs

# 2. Subir archivos base de soporte al ESP32
uv run --with mpremote cp Final/firmware/config.py :config.py
uv run --with mpremote cp Final/firmware/secrets.py :secrets.py
uv run --with mpremote cp Final/firmware/sh1106.py :sh1106.py
uv run --with mpremote cp Final/firmware/umqtt_simple.py :umqtt_simple.py

# 3. Comprobar archivos en la flash del ESP32
uv run --with mpremote ls

# 4. Ejecutar los 4 scripts de diagnostico en orden (se ejecutan en RAM sin sobrescribir main.py)
uv run --with mpremote run Final/tests_hw/01_test_leds_y_2n2222.py
uv run --with mpremote run Final/tests_hw/02_test_oled_y_botones.py
uv run --with mpremote run Final/tests_hw/03_test_ldr_mq9_buzzer.py
uv run --with mpremote run Final/tests_hw/04_test_wifi_mqtt.py
```

> **Tip:** Si tiene varios puertos COM conectados, especifique el puerto con `connect COMx`, por ejemplo:  
> `uv run --with mpremote connect COM4 run Final/tests_hw/01_test_leds_y_2n2222.py`  
> Para detener los scripts continuos (`02` y `03`), presione `Ctrl+C` (el bloque `finally:` apaga LEDs y buzzer automáticamente).

Durante el test `04_test_wifi_mqtt.py`, también puede validar el flujo MQTT desde el PC con:
```powershell
uv run --with paho-mqtt Final/tests/test_mqtt_e2e.py
```

### Opción B (alternativa visual): Thonny

1. Conecte el ESP32 por USB. En Thonny vaya a **Herramientas → Opciones → Intérprete** y elija **MicroPython (ESP32)** + el puerto `COM` de la placa.
   - Si la placa no tiene MicroPython, use **Instalar o actualizar MicroPython (esptool)** → familia `ESP32`, variante `Espressif • ESP32 / WROOM`.
   - Si no aparece puerto `COM`, instale el driver `CP210x` o `CH340` y pruebe otro cable USB de datos.
2. Abra cada uno de estos archivos en Thonny y guárdelos en **Dispositivo MicroPython** con el mismo nombre:
   - `Final/firmware/config.py` → `config.py`
   - `Final/firmware/secrets.py` → `secrets.py`
   - `Final/firmware/sh1106.py` → `sh1106.py`
   - `Final/firmware/umqtt_simple.py` → `umqtt_simple.py`
3. Abra cada script de `Final/tests_hw/` en orden (`01` → `04`) y ejecútelo con **F5 (Run)**. Use el botón **Stop** de Thonny para terminar `02` y `03` de forma segura.

---

## 7. Procedimiento de calibración real (valores para `Final/firmware/config.py`)

Ejecute los 4 scripts en orden y registre los resultados reales del hardware:

### 7.1 Test `01_test_leds_y_2n2222.py` — Validación de los 10 LEDs
- Confirme visualmente que los 8 LEDs de semáforo encienden uno por uno durante 1 s en el orden impreso en consola.
- Confirme que los LEDs **Azul (`GPIO26`)** y **Blanco (`GPIO27`)** encienden con brillo nítido a través de sus transistores `2N2222` (tanto individualmente como al encender ambos al final del barrido).

### 7.2 Test `02_test_oled_y_botones.py` — OLED SH1106 y pulsadores
- Confirme que el escaneo I2C imprime `['0x3c']`.
- Observe el texto en la pantalla OLED:
  - Si se lee al derecho: deje `OLED_ROTACION = 0`.
  - Si se lee invertida: cambie a `OLED_ROTACION = 180` en `Final/firmware/config.py`.
- Pulse varias veces `BTN_PEATON` (`GPIO32`) y `BTN_RESET` (`GPIO33`) y confirme que cada pulsación incrementa exactamente en `+1` sin rebotes ni disparos fantasma.

### 7.3 Test `03_test_ldr_mq9_buzzer.py` — Buzzer, LDR y MQ-9
1. **Polaridad del Buzzer (`BUZZER_ACTIVO_EN_ALTO`):**
   - Al iniciar el script se emiten **2 bips de 300 ms**.
   - Si sonaron los 2 bips cortos y luego quedó en silencio: deje `BUZZER_ACTIVO_EN_ALTO = True`.
   - Si estuvo sonando en las pausas y se calló durante los 2 bips: cambie a `BUZZER_ACTIVO_EN_ALTO = False` en `Final/firmware/config.py`.
2. **Polaridad y potenciómetro del `TAR-LDR-2` (`LDR_OSCURO_EN_ALTO`):**
   - Con luz ambiente del salón, gire suavemente el potenciómetro azul del módulo `TAR-LDR-2` hasta que el LED indicador `DO` del módulo se apague (o cambie de estado) justo cuando tape la fotoresistencia con la mano/dedo.
   - Observe en consola el valor de `LDR DO` al **tapar completamente** el sensor (oscuridad):
     - Si en oscuridad imprime `DO=1`: deje `LDR_OSCURO_EN_ALTO = True`.
     - Si en oscuridad imprime `DO=0`: cambie a `LDR_OSCURO_EN_ALTO = False` en `Final/firmware/config.py`.
3. **Calibración del `TAR-MQ-9` (`MQ9_ADC_MIN` y `MQ9_ADC_MAX`):**
   - **Espere 2–3 minutos** con el MQ-9 energizado hasta que la lectura `read_u16()` en aire limpio deje de descender y se estabilice.
   - Anote `U16_AIRE` (valor promedio estable en aire limpio).
   - Acerque gas de encendedor **sin llama/sin chispa** (o algodón con alcohol) a 1–2 cm del sensor durante 5–10 s y anote `U16_GAS_MAX` (pico máximo alcanzado, verificado con $V_{\text{ADC}} \le 2.6\,\text{V}$).
   - Calcule las constantes para que aire limpio marque $\approx 5\text{--}15\%$ y el gas de prueba supere $92\%$ (disparando la alerta `> 90%`):
     - `MQ9_ADC_MIN = max(0, int(U16_AIRE - 0.10 * (U16_GAS_MAX - U16_AIRE)))`
     - `MQ9_ADC_MAX = int(U16_GAS_MAX * 0.98)` *(o ligeramente por debajo del pico máximo para garantizar $> 92\%$ repetible)*
   - Actualice `MQ9_ADC_MIN` y `MQ9_ADC_MAX` en `Final/firmware/config.py`, vuelva a subir `config.py` y re-ejecute `03_test_ldr_mq9_buzzer.py` para confirmar que en aire limpio muestra `~5–15%` y con gas `> 92%`.

### 7.4 Test `04_test_wifi_mqtt.py` — Conectividad real WiFi + MQTT
- Configure `WIFI_SSID` y `WIFI_PASSWORD` en `Final/firmware/secrets.py` con el hotspot móvil (banda **2.4 GHz**, el ESP32 no soporta 5 GHz) y súbalo al ESP32.
- Ejecute `04_test_wifi_mqtt.py` y verifique:
  - Obtención de IP local sin reinicios por *brownout*.
  - Conexión a `broker.emqx.io:1883` (o respaldo `broker.hivemq.com:1883`).
  - Publicación inicial visible en `IoT MQTT Panel`.
  - Durante los 30 s de escucha, accione los botones en `IoT MQTT Panel` (`alumbrado/modo/set`, `alumbrado/cmd`, `alarma/cmd`) y confirme que llegan impresos en la consola del ESP32.

### 7.5 Plantilla de registro de calibración del equipo

| Parámetro / Medición | Valor medido en banco | Constante final en `config.py` |
|---|---|---|
| Continuidad `5V–GND` / `3V3–GND` / `5V–3V3` | Sin corto (OK) | — |
| Multímetro `Nodo_ADC` aire limpio / gas máx. | `____ V` / `____ V` ($\le 2.6\,\text{V}$) | — |
| Orientación OLED SH1106 | Derecha / Invertida | `OLED_ROTACION = ____` |
| Polaridad `TAR-BUZZER-ACT` | Activo en ALTO / BAJO | `BUZZER_ACTIVO_EN_ALTO = ____` |
| Polaridad `TAR-LDR-2` en oscuridad | `DO = 1` / `DO = 0` | `LDR_OSCURO_EN_ALTO = ____` |
| `MQ-9 read_u16()` aire limpio (tras 3 min) | `____` | `MQ9_ADC_MIN = ____` |
| `MQ-9 read_u16()` gas de prueba (pico) | `____` | `MQ9_ADC_MAX = ____` |
| Hotspot WiFi 2.4 GHz + `broker.emqx.io` | IP `____` / Latencia OK | `secrets.py` actualizado |

---

## 8. Solución rápida de problemas (Troubleshooting)

| Síntoma | Causa probable | Solución |
|---|---|---|
| El ESP32 se reinicia (`Brownout detector was triggered`) al encender WiFi | Cable USB de mala calidad o puerto con poca corriente (MQ-9 ~150 mA + WiFi ~250 mA) | Cambiar a cable USB de datos corto y grueso, puerto USB 3.0 de portátil o powerbank estable de 5 V / 2 A |
| `I2C encontrado: []` o OLED no enciende | `SDA`/`SCL` cruzados o sin `3.3 V` / `GND` | Revisar `GPIO21 → SDA`, `GPIO22 → SCL`, `VCC → 3.3 V`, `GND → GND` |
| OLED con rayas o texto corrido | Falta `sh1106.py` en la flash del ESP32 | Subir `Final/firmware/sh1106.py` con `mpremote cp` o Thonny |
| OLED al revés | Montaje girado 180° | Cambiar `OLED_ROTACION = 180` en `config.py` |
| Buzzer suena todo el tiempo | `VCC` conectado a `5 V` | Mover `VCC` del `TAR-BUZZER-ACT` al riel **`3.3 V`** |
| Buzzer calla en los bips y suena en las pausas | Polaridad invertida (módulo activo en bajo) | Cambiar `BUZZER_ACTIVO_EN_ALTO = False` en `config.py` |
| LED Azul o Blanco no enciende o brilla muy tenue | Patas `E-B-C` del `2N2222` invertidas, LED al revés o colector en `3.3 V` | Confirmar `5 V → 150 Ω → Ánodo LED → Cátodo → Colector`, `Emisor → GND`, `GPIO → 1 kΩ → Base` |
| `MQ-9` lee `0` o `65535` fijo | `R1`/`R2` mal puestos, `GND` abierto o `MQ-9` sin `5 V` | Desconectar `GPIO34` y medir `AO` y `Nodo_ADC` con multímetro |
| `MQ-9` deriva mucho al encender | Sensor frío (< 2 min de calentamiento) | Esperar 2–3 minutos antes de tomar `MQ9_ADC_MIN` |
| `LDR DO` no cambia al tapar con la mano | Potenciómetro del `TAR-LDR-2` en un extremo | Girar el potenciómetro lentamente hasta encontrar el punto de conmutación luz/sombra |
| WiFi no conecta al celular | Hotspot en banda 5 GHz o credenciales erróneas en `secrets.py` | Activar compatibilidad **2.4 GHz** en el hotspot móvil y verificar `WIFI_SSID`/`WIFI_PASSWORD` |

---

## 9. Checklist de cierre de Sesión 6

- [ ] `python -m py_compile Final/tests_hw/*.py` pasa sin errores.
- [ ] Multímetro confirma cero cortocircuitos (`5V–GND`, `3V3–GND`, `5V–3V3`) y `Nodo_ADC` del MQ-9 $\le 2.6\,\text{V}$ bajo gas máximo.
- [ ] `01_test_leds_y_2n2222.py`: los 10 LEDs encienden con brillo nítido en orden exacto (Azul y Blanco vía `2N2222`).
- [ ] `02_test_oled_y_botones.py`: I2C detecta `0x3c`, SH1106 se lee derecha y ambos pulsadores responden sin rebotes.
- [ ] `03_test_ldr_mq9_buzzer.py`: `LDR_OSCURO_EN_ALTO`, `BUZZER_ACTIVO_EN_ALTO`, `MQ9_ADC_MIN` y `MQ9_ADC_MAX` calibrados (aire limpio $\approx 5\text{--}15\%$, gas de prueba $> 92\%$).
- [ ] `04_test_wifi_mqtt.py`: conexión estable vía hotspot 2.4 GHz a `broker.emqx.io:1883` y comunicación bidireccional con `IoT MQTT Panel`.
- [ ] Constantes calibradas actualizadas en `Final/firmware/config.py` y credenciales reales en `Final/firmware/secrets.py`.
