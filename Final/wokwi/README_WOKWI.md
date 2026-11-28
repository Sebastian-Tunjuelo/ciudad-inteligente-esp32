# Simulación Wokwi — Ciudad Inteligente (Grupo TMV)

> **Proyecto Final:** Ciudad Inteligente con ESP32, MicroPython y MQTT  
> **Curso:** Arquitectura de Hardware — Politécnico Colombiano Jaime Isaza Cadavid (2026-2)  
> **Contrato de referencia:** `Final/CONTRATO_SISTEMA.md`

---

## 1. Enlace del proyecto en Wokwi

- **Plantilla base:** `https://wokwi.com/projects/new/micropython-esp32`
- **Enlace guardado del equipo:** *(Pendiente de inicio de sesión en Wokwi — inicia sesión en la pestaña abierta de Wokwi y pulsa **SAVE** para pegar aquí el enlace permanente).*

---

## 2. Archivos que se cargan en Wokwi (10 archivos exactos)

Carga **únicamente** estos 10 archivos en el proyecto de Wokwi:

| # | Archivo origen en el repositorio | Función en Wokwi |
|---:|---|---|
| 1 | `Final/wokwi/diagram.json` | Circuito completo con los 17 GPIOs del contrato |
| 2 | `Final/wokwi/ssd1306.py` | Driver OLED `SSD1306` (habilita `EN_WOKWI = True`) |
| 3 | `Final/firmware/main.py` | Bucle cooperativo principal no bloqueante |
| 4 | `Final/firmware/config.py` | Constantes, pinout y tópicos MQTT (SSOT) |
| 5 | `Final/firmware/semaforo.py` | FSM de semáforos y pulsadores con antirrebote |
| 6 | `Final/firmware/oled_ui.py` | Pantalla OLED 128×64 con redibujo diferencial |
| 7 | `Final/firmware/alumbrado.py` | Controlador de alumbrado público (`AUTO`/`MANUAL`) |
| 8 | `Final/firmware/ambiental.py` | Monitor MQ-9 + buzzer PWM + FSM de alarma |
| 9 | `Final/firmware/mqtt_manager.py` | Gestor WiFi/MQTT no bloqueante con reconexión |
| 10 | `Final/firmware/umqtt_simple.py` | Cliente MQTT MicroPython (MIT) |

> [!CAUTION]
> **NO subir `sh1106.py` a Wokwi.**  
> La autodetección en `config.py` y `oled_ui.py` verifica `try: import sh1106 ... except ImportError: import ssd1306`. Si `sh1106.py` existe en Wokwi, el firmware creerá que corre en hardware físico (`EN_WOKWI = False`), intentará usar el driver SH1106 sobre el panel SSD1306 y el buzzer no emitirá tono PWM.

> [!NOTE]
> **NO es necesario subir `secrets.py` a Wokwi.**  
> Cuando `EN_WOKWI` es `True`, `main.py` selecciona automáticamente `SSID = "Wokwi-GUEST"` y contraseña `""`, evitando exponer credenciales WiFi personales en proyectos públicos.

---

## 3. Componentes y Mapa de Conexiones (17 GPIOs)

Todos los pines fueron verificados contra la documentación oficial de Wokwi (`board-esp32-devkit-c-v4`, `wokwi-photoresistor-sensor`, `wokwi-potentiometer`) y validados automáticamente contra `Final/firmware/config.py`:

| Zona | Componente Wokwi | ID | Pin ESP32 | Detalles / Control interactivo |
|---|---|---|---|---|
| **MCU** | `board-esp32-devkit-c-v4` | `esp` | — | `env: "micropython-20260406-v1.28.0"` |
| **OLED** | `board-ssd1306` | `oled` | `21` (SDA), `22` (SCL) | `i2cAddress: "0x3c"`, `VCC -> 3V3`, `GND -> GND.2` |
| **Alarma** | `wokwi-buzzer` | `bz` | `15` | `bz:2 -> esp:15`, `bz:1 -> GND.1` (tono PWM 2000 Hz) |
| **Vía Principal** | `wokwi-led` + `220 Ω` | `led_p_r/a/v` | `23` (R), `19` (A), `18` (V) | Etiquetas `P-R`, `P-A`, `P-V` |
| **Vía Secundaria** | `wokwi-led` + `220 Ω` | `led_s_r/a/v` | `5` (R), `17` (A), `16` (V) | Etiquetas `S-R`, `S-A`, `S-V` |
| **Peatonal** | `wokwi-led` + `220 Ω` | `led_pt_r/v` | `4` (R), `25` (V) | Etiquetas `PT-R`, `PT-V` |
| **Solicitud Peatón** | `wokwi-led` azul + `220 Ω` | `led_solic` | `26` | Etiqueta `SOLIC` *(ver nota 2N2222 abajo)* |
| **Alumbrado** | `wokwi-led` blanco + `220 Ω` | `led_alumb` | `27` | Etiqueta `FAROLA` *(ver nota 2N2222 abajo)* |
| **Pulsador Peatón** | `wokwi-pushbutton` azul | `btn_peaton` | `32` | Activo en bajo a GND · Tecla **`p`** |
| **Pulsador Reset** | `wokwi-pushbutton` rojo | `btn_reset` | `33` | Activo en bajo a GND · Tecla **`r`** |
| **Sensor Gas MQ-9** | `wokwi-potentiometer` | `pot_mq9` | `34` (`SIG`) | `VCC -> 3V3`, `GND -> GND.1` · Simula `0–100%` gas |
| **Sensor Luz LDR** | `wokwi-photoresistor-sensor` | `ldr` | `35` (`DO`) | `VCC -> 3V3`, `GND -> GND` · Polaridad verificada: oscuro ⇒ `DO = 1` (`LDR_OSCURO_EN_ALTO = True`) |

> [!IMPORTANT]
> **Diferencia eléctrica Wokwi vs. Hardware Físico (Sesión 6):**  
> En Wokwi, los LEDs azul (`GPIO26`) y blanco (`GPIO27`) se conectan directamente a los pines con resistencia de `220 Ω` para validar la lógica. En el **montaje físico en protoboard** es obligatorio utilizar la etapa con transistor **2N2222** ($R_B = 1\,\text{k}\Omega$, colector a `5 V` con $R_L = 150\,\Omega$) definida en `CONTRATO_SISTEMA.md` §2.2, ya que los LEDs azul y blanco tienen $V_f \approx 3.0\text{--}3.4\,\text{V}$.

---

## 4. Cómo reproducir y probar la simulación

### 4.1 Montaje rápido en Wokwi
1. Abre `https://wokwi.com/projects/new/micropython-esp32`.
2. En el panel de archivos, elimina `diagram.json` y `main.py` por defecto (o reemplázalos) y selecciona **Upload file(s)...** para subir los 10 archivos listados en la Sección 2.
3. Verifica que **no** esté presente `sh1106.py`.
4. Pulsa el botón verde **Play**.
5. En el **Serial Monitor** deberás ver:
   ```text
   SEMAFORO -> RESET (3 s)
   SISTEMA: iniciado (EN_WOKWI=True, client_id=tmv-esp32-...)
   WIFI: conectando a 'Wokwi-GUEST'...
   MQTT: conectado a broker.emqx.io y suscrito a 3 topicos.
   ```
6. En la pantalla OLED verás `CIUDAD   MQTT:OK`, la etapa actual (`tReset`, `tVerde1`, etc.), la cuenta regresiva decimal (`1..99`, nunca `0`) y el estado peatonal / `!GAS!`.

### 4.2 Verificación automatizada MQTT (End-to-End)
Con la simulación **corriendo en vivo** en Wokwi, ejecuta desde la raíz del repositorio:

```powershell
uv run --with paho-mqtt Final/tests/test_mqtt_e2e.py
```

El script valida contra `broker.emqx.io:1883`:
1. Recepción en vivo de `poli_tmv_2026/ciudad/gas/porcentaje` (`0..100`).
2. Cambio a `MANUAL` + encendido (`ON`) y apagado (`OFF`) de alumbrado con eco confirmado.
3. Retorno a `AUTO` y confirmación de que el ESP32 ignora comandos manuales en `AUTO` republicando el estado real.
4. Activación (`ON`) y desactivación (`OFF`) de la alarma sonora preventiva con eco confirmado.

### 4.3 Validación interactiva de sensores y pulsadores
- **Tecla `p` (`PEATON`):** pulsar en `VERDE1` → enciende LED azul `SOLIC` y OLED muestra `PEATON: SOLIC.`; al terminar `AMAR2` entra a `VERDE3 (5 s)` y apaga `SOLIC` automáticamente. En `RESET` y `VERDE3` queda bloqueado.
- **Tecla `r` (`RESET`):** reinicia inmediatamente a `tReset (3 s)` (todos rojos, `SOLIC` apagado) sin desconectar MQTT.
- **Fotoresistor (`ldr`):** bajar lux por debajo de `50` (oscuro) → enciende `FAROLA` (`ON`); subir lux por encima de `500` (claro) → apaga `FAROLA` (`OFF`).
- **Potenciómetro (`pot_mq9`):** girar por encima de `90%` → suena el buzzer (`AUTO_ALERTA`), OLED muestra `!GAS!` y MQTT publica `PELIGRO`; bajar por debajo de `88%` → silencia y vuelve a `NORMAL`.
