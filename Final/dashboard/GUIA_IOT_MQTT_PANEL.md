# Guía de Configuración del Dashboard — IoT MQTT Panel

> **Proyecto Final:** Ciudad Inteligente con ESP32, MicroPython y MQTT  
> **Curso:** Arquitectura de Hardware — Politécnico Colombiano Jaime Isaza Cadavid (2026-2)  
> **Referencia obligatoria:** `Final/Proyecto_Final_2026_2.pdf` (Sección 4.5) y `Final/CONTRATO_SISTEMA.md` (Sección 3)

---

## 1. Requisitos previos

1. Instalar la app **IoT MQTT Panel** en tu celular (disponible en Google Play Store y Apple App Store).
2. Tener en ejecución la simulación de Wokwi (`Final/wokwi/README_WOKWI.md`) o el ESP32 físico conectado a Internet.
3. Confirmar en el Serial Monitor que el ESP32 reporta:
   ```text
   MQTT: conectado a broker.emqx.io y suscrito a 3 topicos.
   ```

---

## 2. Configuración de la conexión (Connection)

En **IoT MQTT Panel**, crea una nueva conexión (**Add Connection**) con exactamente estos parámetros:

| Parámetro | Valor exacto | Notas |
|---|---|---|
| **Connection name** | `Ciudad Inteligente TMV` | Nombre libre para identificar el proyecto |
| **Client ID** | `panel-tmv-01` | **Debe ser único** por celular (si hay dos celulares conectados a la vez, usar `panel-tmv-02`, etc.) |
| **Broker Web/IP Address** | `broker.emqx.io` | Respaldo automático del firmware: `broker.hivemq.com` |
| **Port** | `1883` | Puerto TCP estándar sin cifrado |
| **Network Protocol** | `TCP` | **No** activar TLS/SSL ni WebSockets |
| **Username / Password** | *(vacío)* | El broker público EMQX no requiere autenticación |
| **Clean Session** | `Activado (True)` | Recomendado |
| **Keep Alive** | `60` | Segundos (coincide con `MQTT_KEEPALIVE_S = 60`) |

Pulsa **Create** y verifica que el indicador de conexión aparezca en **verde (Connected)**.

---

## 3. Creación de los 6 widgets obligatorios (Sección 4.5 del PDF)

Dentro del dashboard de `Ciudad Inteligente TMV`, agrega **exactamente estos 6 paneles** respetando mayúsculas, barras `/` y payloads literales:

### Widget 1 — Selector de Modo de Alumbrado (Manual / Automático)
- **Tipo recomendado:** `Switch` (o `Radio Buttons` / `Combo Box`)
- **Panel name:** `Modo Alumbrado`
- **Topic (Publish):** `poli_tmv_2026/ciudad/alumbrado/modo/set`
- **Topic (Subscribe / Feedback):** `poli_tmv_2026/ciudad/alumbrado/modo`
- **Payload ON (o Opción 1):** `AUTO`
- **Payload OFF (o Opción 2):** `MANUAL`
- **Retain:** `OFF` (desactivado) · **QoS:** `0`
- **Comportamiento esperado:** Al cambiar a `AUTO`, el ESP32 reevalúa de inmediato el sensor LDR; al cambiar a `MANUAL`, habilita el control desde el Widget 2.

---

### Widget 2 — Botón de Control Manual del Alumbrado
- **Tipo recomendado:** `Switch` (o `Button` doble ON/OFF)
- **Panel name:** `Alumbrado Manual`
- **Topic (Publish):** `poli_tmv_2026/ciudad/alumbrado/cmd`
- **Topic (Subscribe / Feedback):** `poli_tmv_2026/ciudad/alumbrado/estado`
- **Payload ON:** `ON`
- **Payload OFF:** `OFF`
- **Retain:** `OFF` (desactivado) · **QoS:** `0`
- **Comportamiento esperado:** Solo cambia el LED blanco cuando el modo es `MANUAL`. Si se acciona estando en `AUTO`, el ESP32 ignora el comando y republica el estado real para que el switch vuelva a su posición verdadera.

---

### Widget 3 — Indicador Visual del Estado Actual del Alumbrado
- **Tipo recomendado:** `LED Indicator` (o `Text Log` / `Multi-State Indicator`)
- **Panel name:** `Estado Farola`
- **Topic (Subscribe):** `poli_tmv_2026/ciudad/alumbrado/estado`
- **Payload ON:** `ON` → Color **amarillo / verde** (Encendido)
- **Payload OFF:** `OFF` → Color **gris** (Apagado)
- **QoS:** `0`
- **Comportamiento esperado:** Refleja el estado físico real del LED blanco tanto en modo `AUTO` (por cambios de luz en el LDR) como en modo `MANUAL`.

---

### Widget 4 — Indicador Gráfico de Concentración de Gases (%)
- **Tipo recomendado:** `Gauge` o `Line Graph` (también funciona `Progress`)
- **Panel name:** `Concentración Gases`
- **Topic (Subscribe):** `poli_tmv_2026/ciudad/gas/porcentaje`
- **Rango mínimo / máximo:** `0` a `100`
- **Unidad (Unit):** `%`
- **Zona de alerta visual:** Rojo a partir de `90` (`90–100%`)
- **QoS:** `0`
- **Comportamiento esperado:** Se actualiza cada `1.5 s` en operación normal y de forma **inmediata** si supera `90%`.

---

### Widget 5 — Botón de Alarma Sonora (Preventiva / Silenciar)
- **Tipo recomendado:** `Switch` (o `Button`)
- **Panel name:** `Alarma Sonora`
- **Topic (Publish):** `poli_tmv_2026/ciudad/alarma/cmd`
- **Topic (Subscribe / Feedback):** `poli_tmv_2026/ciudad/alarma/estado`
- **Payload ON:** `ON`
- **Payload OFF:** `OFF`
- **Retain:** `OFF` (desactivado) · **QoS:** `0`
- **Comportamiento esperado:**
  - Con gas normal (`<= 90%`): permite activar/desactivar la alarma de forma preventiva (`MANUAL_ON` ↔ `NORMAL`).
  - Con gas en peligro (`> 90%`): al enviar `OFF`, silencia el buzzer (`SILENCIADA`) sin que vuelva a sonar solo mientras el gas siga alto; al enviar `ON`, reactiva el buzzer.

---

### Widget 6 — Indicador Visual de Estado de Peligro de la Ciudad
- **Tipo recomendado:** `LED Indicator` (o `Multi-State Indicator`)
- **Panel name:** `Estado de la Ciudad`
- **Topic (Subscribe):** `poli_tmv_2026/ciudad/alarma/peligro`
- **Payload Peligro:** `PELIGRO` → Color **rojo brillante**
- **Payload Normal:** `NORMAL` → Color **verde**
- **QoS:** `0`
- **Comportamiento esperado:** Cambia inmediatamente a `PELIGRO` cuando `gas > 90%`, permanece en `PELIGRO` incluso si se silencia la alarma sonora, y regresa a `NORMAL` únicamente cuando `gas <= 88%` (histéresis de 2%).

---

## 4. Tabla resumen de los 8 tópicos del contrato

| # | Tópico completo | Dirección | Payload exacto | Retain | Widget(s) |
|---:|---|---|---|---|---|
| 1 | `poli_tmv_2026/ciudad/alumbrado/modo/set` | App → ESP32 | `AUTO` \| `MANUAL` | No | W1 |
| 2 | `poli_tmv_2026/ciudad/alumbrado/cmd` | App → ESP32 | `ON` \| `OFF` | No | W2 |
| 3 | `poli_tmv_2026/ciudad/alarma/cmd` | App → ESP32 | `ON` \| `OFF` | No | W5 |
| 4 | `poli_tmv_2026/ciudad/alumbrado/modo` | ESP32 → App | `AUTO` \| `MANUAL` | Sí | W1 |
| 5 | `poli_tmv_2026/ciudad/alumbrado/estado` | ESP32 → App | `ON` \| `OFF` | Sí | W2, W3 |
| 6 | `poli_tmv_2026/ciudad/gas/porcentaje` | ESP32 → App | `"0"`..`"100"` | No | W4 |
| 7 | `poli_tmv_2026/ciudad/alarma/estado` | ESP32 → App | `ON` \| `OFF` | Sí | W5 |
| 8 | `poli_tmv_2026/ciudad/alarma/peligro` | ESP32 → App | `PELIGRO` \| `NORMAL` | Sí | W6 |

---

## 5. Checklist de pruebas desde el celular (P7–P12)

- [ ] **P7 (Alumbrado AUTO):** Con Widget 1 en `AUTO`, oscurecer el LDR → LED blanco enciende y Widget 3 muestra `ON`; iluminar el LDR → apaga y muestra `OFF`.
- [ ] **P8 (Alumbrado MANUAL):** Cambiar Widget 1 a `MANUAL` → encender y apagar con Widget 2 y confirmar sincronización en LED blanco y Widget 3.
- [ ] **P9 (Alerta crítica > 90%):** Subir el potenciómetro MQ-9 por encima de `90%` → suena el buzzer, Widget 4 supera `90%`, Widget 5 pasa a `ON` y Widget 6 cambia a `PELIGRO` (rojo).
- [ ] **P10 (Silencio sin reactivación):** Estando en `95%`, apagar Widget 5 (`OFF`) → buzzer calla, Widget 5 queda en `OFF` y Widget 6 permanece en `PELIGRO` sin reactivarse solo.
- [ ] **P11 (Histéresis y rearme <= 88%):** Bajar potenciómetro por debajo de `88%` → Widget 6 regresa a `NORMAL` (verde). Al subir nuevamente sobre `90%`, la alarma vuelve a sonar.
- [ ] **P12 (Alarma preventiva):** Con gas alrededor de `20%`, activar Widget 5 (`ON`) → suena el buzzer mientras Widget 6 sigue `NORMAL`; apagar (`OFF`) → buzzer calla.

---

## 6. Solución de problemas frecuentes

| Síntoma | Causa más común | Solución |
|---|---|---|
| La app conecta y se desconecta en bucle | Dos dispositivos usando el mismo `Client ID` en `broker.emqx.io` | Cambia `Client ID` a un nombre único (ej. `panel-tmv-sebas-01`). |
| No conecta en red WiFi universitaria | El firewall de la red bloquea el puerto TCP `1883` | Usa datos móviles o un hotspot personal del celular. |
| Los botones no cambian nada en el ESP32 | Error de escritura en el tópico o espacios al final | Verifica el prefijo exacto `poli_tmv_2026/ciudad/...` sin barra `/` inicial. |
| El Switch de Alumbrado Manual regresa solo a su estado anterior | El sistema está en modo `AUTO` | Cambia primero el Widget 1 (`Modo Alumbrado`) a `MANUAL`. |
| `broker.emqx.io` presenta lentitud o caída | Sobrecarga temporal del broker público | El ESP32 cambia automáticamente a `broker.hivemq.com:1883`; crea una conexión espejo en la app apuntando a `broker.hivemq.com`. |
| La gráfica de gas no se mueve | El ESP32 no está ejecutando o perdió WiFi | Revisa en la OLED que la esquina superior derecha diga `MQTT:OK` y no `MQTT:OFF`. |
