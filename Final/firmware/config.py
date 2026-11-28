# =============================================================================
#  PROYECTO FINAL - CIUDAD INTELIGENTE (ESP32, MICROPYTHON Y MQTT)
#  Laboratorio de Arquitectura de Hardware - Politecnico Colombiano JIC
#  Grupo: TMV                      Semestre: 2026-2
#
#  Archivo: config.py
#  Fuente Unica de Verdad (SSOT) de parametros en firmware.
#  NOTA: Este modulo contiene SOLO constantes puras de Python (no importa
#        `machine`) para poder importarse directamente en pruebas unitarias
#        en PC sin mocks pesados.
# =============================================================================


# =============================================================================
#  1. ENTORNO DE EJECUCION Y DEPURACION
# =============================================================================
DEPURACION = True  # Imprime eventos clave en consola serie / Thonny.

# None  = autodeteccion segun driver OLED disponible (sh1106 -> fisico, ssd1306 -> Wokwi)
# True  = forzar modo simulacion Wokwi
# False = forzar modo hardware fisico ESP32
EN_WOKWI_FORZADO = None


def _detectar_en_wokwi():
    """Detecta si el firmware corre en Wokwi o en hardware fisico sin usar `machine`."""
    if EN_WOKWI_FORZADO is not None:
        return bool(EN_WOKWI_FORZADO)
    try:
        import sh1106  # noqa: F401
        return False
    except ImportError:
        try:
            import ssd1306  # noqa: F401
            return True
        except ImportError:
            return False


EN_WOKWI = _detectar_en_wokwi()


# =============================================================================
#  2. MAPA DEFINITIVO DE 17 GPIOs (ESP32 DevKitC 38 pines)
# =============================================================================
# Pantalla OLED 1.3" SH1106 I2C (igual a Practica 4)
PIN_OLED_SDA = 21
PIN_OLED_SCL = 22

# Buzzer activo TAR-BUZZER-ACT (VCC a 3.3V, NUNCA 5V; en Wokwi usa PWM)
PIN_BUZZER = 15

# Semaforo Via Principal (3.3V -> R 150-220 ohm -> LED -> GND)
PIN_SEM_P_ROJO = 23
PIN_SEM_P_AMARILLO = 19
PIN_SEM_P_VERDE = 18

# Semaforo Via Secundaria (3.3V -> R 150-220 ohm -> LED -> GND)
PIN_SEM_S_ROJO = 5
PIN_SEM_S_AMARILLO = 17
PIN_SEM_S_VERDE = 16

# Semaforo Peatonal (3.3V -> R 150-220 ohm -> LED -> GND)
PIN_SEM_PEAT_ROJO = 4
PIN_SEM_PEAT_VERDE = 25

# LEDs de alta Vf con etapa transistor 2N2222 desde 5V (RB=1k, RL=150 ohm)
PIN_LED_PEATON_SOLICITADO = 26  # LED azul: indicador de solicitud peatonal
PIN_LED_ALUMBRADO = 27          # LED blanco: farola de alumbrado publico

# Pulsadores (activos en bajo a GND, con Pin.PULL_UP interno o pull-up 10k ext.)
PIN_BTN_PEATON = 32
PIN_BTN_RESET = 33

# Sensores en pines solo-entrada (NUNCA declarar como salida ni usar Pin.PULL_UP)
PIN_MQ9_ADC = 34  # ADC1 obligatorio por compatibilidad WiFi; divisor 10k/10k (0..2.5V)
PIN_LDR_DO = 35   # TAR-LDR-2 alimentado a 3.3V; salida digital segura (0..3.3V)

# Diccionario maestro de asignacion (usado por auditoria y diagnosticos)
PINES_SISTEMA = {
    "OLED_SDA": PIN_OLED_SDA,
    "OLED_SCL": PIN_OLED_SCL,
    "BUZZER": PIN_BUZZER,
    "SEM_P_ROJO": PIN_SEM_P_ROJO,
    "SEM_P_AMARILLO": PIN_SEM_P_AMARILLO,
    "SEM_P_VERDE": PIN_SEM_P_VERDE,
    "SEM_S_ROJO": PIN_SEM_S_ROJO,
    "SEM_S_AMARILLO": PIN_SEM_S_AMARILLO,
    "SEM_S_VERDE": PIN_SEM_S_VERDE,
    "SEM_PEAT_ROJO": PIN_SEM_PEAT_ROJO,
    "SEM_PEAT_VERDE": PIN_SEM_PEAT_VERDE,
    "LED_PEATON_SOLICITADO": PIN_LED_PEATON_SOLICITADO,
    "LED_ALUMBRADO": PIN_LED_ALUMBRADO,
    "BTN_PEATON": PIN_BTN_PEATON,
    "BTN_RESET": PIN_BTN_RESET,
    "MQ9_ADC": PIN_MQ9_ADC,
    "LDR_DO": PIN_LDR_DO,
}

# Clasificacion electrica de pines del ESP32 (referencia de seguridad)
PINES_PROHIBIDOS = (0, 1, 2, 3, 6, 7, 8, 9, 10, 11, 12)
PINES_RESPALDO = (13, 14, 36, 39)
PINES_ADC1 = (32, 33, 34, 35, 36, 39)
PINES_SOLO_ENTRADA = (34, 35, 36, 39)

PINES_SALIDA = (
    PIN_BUZZER,
    PIN_SEM_P_ROJO,
    PIN_SEM_P_AMARILLO,
    PIN_SEM_P_VERDE,
    PIN_SEM_S_ROJO,
    PIN_SEM_S_AMARILLO,
    PIN_SEM_S_VERDE,
    PIN_SEM_PEAT_ROJO,
    PIN_SEM_PEAT_VERDE,
    PIN_LED_PEATON_SOLICITADO,
    PIN_LED_ALUMBRADO,
)

PINES_ENTRADA = (
    PIN_BTN_PEATON,
    PIN_BTN_RESET,
    PIN_MQ9_ADC,
    PIN_LDR_DO,
)


# =============================================================================
#  3. PARAMETROS DE PANTALLA OLED, BUZZER Y PULSADORES
# =============================================================================
OLED_ANCHO = 128
OLED_ALTO = 64
OLED_I2C_ADDR = 0x3C
OLED_I2C_FREQ = 400000
OLED_ROTACION = 0  # 180 si la pantalla queda montada invertida
OLED_MIN_SEG = 1   # Rango decimal obligatorio del PDF: 1 a 99 segundos
OLED_MAX_SEG = 99

# Polaridad del modulo TAR-BUZZER-ACT (verificar en banco en Sesion 6):
# True  = suena con nivel ALTO (reposo en 0)
# False = suena con nivel BAJO (transistor PNP interno, reposo en 1)
BUZZER_ACTIVO_EN_ALTO = True
FREQ_PWM_WOKWI = 2000    # Frecuencia de tono simulado en Wokwi (Hz)
DUTY_PWM_WOKWI = 32768   # Ciclo util 50% en escala u16 (0..65535)

# Antirrebote no bloqueante para pulsadores fisicos
T_ANTIRREBOTE_MS = 25


# =============================================================================
#  4. TIEMPOS DEL CONTROLADOR DE SEMAFOROS (Tabla 1 del PDF, en segundos)
# =============================================================================
T_VERDE1_S = 15  # Tiempo de espera en verde via principal
T_AMAR1_S = 4    # Tiempo de espera en amarillo via principal
T_VERDE2_S = 10  # Tiempo de espera en verde via secundaria
T_AMAR2_S = 3    # Tiempo de espera en amarillo via secundaria
T_VERDE3_S = 5   # Tiempo de espera en verde peatones
T_ROJO_S = 6     # Tiempo de espera en rojo peatones (despeje)
T_RESET_S = 3    # Tiempo despues de RESET (todos en rojo)

TIEMPOS_SEMAFORO_S = {
    "RESET": T_RESET_S,
    "VERDE1": T_VERDE1_S,
    "AMAR1": T_AMAR1_S,
    "VERDE2": T_VERDE2_S,
    "AMAR2": T_AMAR2_S,
    "VERDE3": T_VERDE3_S,
    "ROJO": T_ROJO_S,
}

ETIQUETAS_OLED_SEMAFORO = {
    "RESET": "tReset",
    "VERDE1": "tVerde1",
    "AMAR1": "tAmar1",
    "VERDE2": "tVerde2",
    "AMAR2": "tAmar2",
    "VERDE3": "tVerde3",
    "ROJO": "tRojo",
}


# =============================================================================
#  5. PARAMETROS DE ALUMBRADO PUBLICO (LDR TAR-LDR-2)
# =============================================================================
MODO_ALUMBRADO_INICIAL = "AUTO"

# Polaridad de la salida digital DO del modulo TAR-LDR-2:
# True  = DO == 1 indica oscuridad (enciende farola)
# False = DO == 0 indica oscuridad (invertir segun verificacion en Sesion 6)
LDR_OSCURO_EN_ALTO = True

T_MUESTREO_LDR_MS = 200   # Periodo de lectura del sensor de luz (ms)
LDR_LECTURAS_ESTABLES = 2 # Lecturas iguales consecutivas para filtrar parpadeos


# =============================================================================
#  6. PARAMETROS DE MONITOREO AMBIENTAL (MQ-9) Y ALARMA
# =============================================================================
T_MUESTREO_GAS_MS = 250   # Periodo de muestreo del ADC1 (ms)
MQ9_VENTANA_MUESTRAS = 5  # Tamano de la ventana de promedio movil

# Rango de calibracion en escala `ADC.read_u16()` (0..65535).
# En Wokwi cubre 0..65535; en hardware fisico con divisor 10k/10k (max ~2.5V)
# se calibraran los valores reales de aire limpio y gas pico en la Sesion 6.
MQ9_ADC_MIN = 0
MQ9_ADC_MAX = 65535

# Umbrales porcentuales de alarma con histeresis de 2%
UMBRAL_GAS_ALERTA = 90        # gas_pct > 90 activa alerta automatica prioritaria
UMBRAL_GAS_RECUPERACION = 88  # gas_pct <= 88 normaliza y rearma el sistema


# =============================================================================
#  7. CONTRATO MQTT Y TEMPORIZACIONES DE RED / BUCLE PRINCIPAL
# =============================================================================
MQTT_BROKER_PRIMARIO = "broker.emqx.io"
MQTT_BROKER_RESPALDO = "broker.hivemq.com"
MQTT_PORT = 1883
MQTT_KEEPALIVE_S = 60
MQTT_CLIENT_ID_PREFIX = "tmv-esp32-"
MQTT_PREFIX = "poli_tmv_2026/ciudad"

# Topicos de suscripcion (App -> ESP32)
TOPIC_ALUMBRADO_MODO_SET = MQTT_PREFIX + "/alumbrado/modo/set"
TOPIC_ALUMBRADO_CMD = MQTT_PREFIX + "/alumbrado/cmd"
TOPIC_ALARMA_CMD = MQTT_PREFIX + "/alarma/cmd"

# Topicos de publicacion (ESP32 -> App)
TOPIC_ALUMBRADO_MODO = MQTT_PREFIX + "/alumbrado/modo"
TOPIC_ALUMBRADO_ESTADO = MQTT_PREFIX + "/alumbrado/estado"
TOPIC_GAS_PORCENTAJE = MQTT_PREFIX + "/gas/porcentaje"
TOPIC_ALARMA_ESTADO = MQTT_PREFIX + "/alarma/estado"
TOPIC_ALARMA_PELIGRO = MQTT_PREFIX + "/alarma/peligro"

TOPICOS_SUSCRIPCION = (
    TOPIC_ALUMBRADO_MODO_SET,
    TOPIC_ALUMBRADO_CMD,
    TOPIC_ALARMA_CMD,
)

TOPICOS_PUBLICACION = (
    TOPIC_ALUMBRADO_MODO,
    TOPIC_ALUMBRADO_ESTADO,
    TOPIC_GAS_PORCENTAJE,
    TOPIC_ALARMA_ESTADO,
    TOPIC_ALARMA_PELIGRO,
)

# Payloads estandarizados del contrato
PAYLOAD_AUTO = "AUTO"
PAYLOAD_MANUAL = "MANUAL"
PAYLOAD_ON = "ON"
PAYLOAD_OFF = "OFF"
PAYLOAD_PELIGRO = "PELIGRO"
PAYLOAD_NORMAL = "NORMAL"

# Temporizaciones no bloqueantes de red, telemetria y bucle cooperativo
T_TIMEOUT_WIFI_MS = 10000      # Tiempo maximo esperando asociacion WiFi
T_REINTENTO_RED_MS = 5000      # Backoff entre reintentos de WiFi / MQTT
T_SOCKET_TIMEOUT_S = 3         # Timeout corto de socket para connect()
T_KEEPALIVE_PING_MS = 20000    # Frecuencia de ping MQTT (< keepalive 60s)
T_TELEMETRIA_GAS_MS = 1500     # Publicacion periodica de gas/porcentaje
T_HEARTBEAT_ESTADO_MS = 15000  # Refresco periodico de estados retenidos
T_GC_COLLECT_MS = 30000        # Recoleccion periodica de memoria RAM
T_CICLO_MAIN_MS = 10           # Pausa cooperativa minima del bucle principal
