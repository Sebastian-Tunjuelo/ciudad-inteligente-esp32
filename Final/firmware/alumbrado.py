# =============================================================================
#  PROYECTO FINAL - CIUDAD INTELIGENTE (ESP32, MICROPYTHON Y MQTT)
#  Laboratorio de Arquitectura de Hardware - Politecnico Colombiano JIC
#  Grupo: TMV                      Semestre: 2026-2
#
#  Archivo: alumbrado.py
#  Controlador de alumbrado publico (LED blanco via 2N2222 en GPIO27 y sensor
#  LDR digital TAR-LDR-2 en GPIO35) con modos AUTO / MANUAL y filtro
#  anti-parpadeo no bloqueante.
#
#  Reglas de contrato (CONTRATO_SISTEMA.md):
#    - GPIO35 (PIN_LDR_DO) es solo entrada: NUNCA usar Pin.PULL_UP ni Pin.OUT.
#    - Cero llamadas bloqueantes a sleep().
#    - Toda temporizacion usa ticks_ms() y ticks_diff().
#    - Compatible con MicroPython (ESP32 / Wokwi) y CPython (tests en PC)
#      mediante inyeccion opcional de `pin_factory`.
# =============================================================================

try:
    import utime as time
except ImportError:
    import time

try:
    from machine import Pin
except ImportError:
    Pin = None

import config


_PIN_IN = Pin.IN if Pin is not None else "IN"
_PIN_OUT = Pin.OUT if Pin is not None else "OUT"


def _ticks_ms():
    """Devuelve el contador monotono en milisegundos (MicroPython o CPython)."""
    if hasattr(time, "ticks_ms"):
        return time.ticks_ms()
    return int(time.monotonic() * 1000)


def _ticks_diff(ahora, inicio):
    """Diferencia segura entre marcas de tiempo (tolera overflow en ESP32)."""
    if hasattr(time, "ticks_diff"):
        return time.ticks_diff(ahora, inicio)
    return ahora - inicio


def _crear_pin_entrada_sin_pullup(gpio, pin_factory=None):
    """Construye un pin de solo entrada SIN pull-up interno (obligatorio GPIO34/35)."""
    ctor = pin_factory if pin_factory is not None else Pin
    if ctor is None:
        raise RuntimeError(
            "machine.Pin no disponible; proporcione pin_factory para pruebas en PC."
        )
    return ctor(gpio, _PIN_IN)


def _crear_pin_salida(gpio, valor=0, pin_factory=None):
    """Construye un pin de salida usando `pin_factory` o `machine.Pin`."""
    ctor = pin_factory if pin_factory is not None else Pin
    if ctor is None:
        raise RuntimeError(
            "machine.Pin no disponible; proporcione pin_factory para pruebas en PC."
        )
    return ctor(gpio, _PIN_OUT, value=valor)


def _log(*args):
    """Imprime mensajes de diagnostico solo cuando DEPURACION esta activo."""
    if config.DEPURACION:
        print(*args)


# =============================================================================
#  CONTROLADOR DE ALUMBRADO PUBLICO (AUTO / MANUAL)
# =============================================================================
class ControladorAlumbrado:
    """Gestiona la farola publica (LED blanco) en modo AUTO (LDR) o MANUAL.

    Politicas de contrato (CONTRATO_SISTEMA.md 5.1):
      - Modo inicial: "AUTO".
      - Muestreo del LDR cada `T_MUESTREO_LDR_MS` con `LDR_LECTURAS_ESTABLES`
        lecturas iguales consecutivas para filtrar sombras o parpadeos.
      - Polaridad configurable via `LDR_OSCURO_EN_ALTO`.
      - MANUAL -> AUTO reevalua de inmediato el LDR y aplica al LED blanco.
      - AUTO -> MANUAL conserva el estado actual del LED blanco.
      - Comando manual en modo AUTO se ignora (no altera el LED) y marca
        `cambio_pendiente = True` para republicar el estado real en MQTT.
    """

    def __init__(self, ahora=0, pin_factory=None):
        if ahora is None:
            ahora = _ticks_ms()

        # GPIO35 es solo entrada en ESP32: Pin.IN sin Pin.PULL_UP
        self._pin_ldr = _crear_pin_entrada_sin_pullup(
            config.PIN_LDR_DO, pin_factory=pin_factory
        )
        # GPIO27 excita la base del transistor 2N2222 del LED blanco (arranca OFF)
        self._pin_led = _crear_pin_salida(
            config.PIN_LED_ALUMBRADO, valor=0, pin_factory=pin_factory
        )

        self._modo = config.MODO_ALUMBRADO_INICIAL
        self._encendido = False
        self._t_muestreo = ahora
        self._candidato_oscuro = None
        self._conteo_estable = 0
        self._cambio_pendiente = False

    @property
    def modo(self):
        """Modo actual de operacion: 'AUTO' o 'MANUAL' (solo lectura)."""
        return self._modo

    @property
    def encendido(self):
        """True si el LED de alumbrado publico esta encendido (solo lectura)."""
        return self._encendido

    def _leer_oscuro(self):
        """Lee el pin DO del LDR y traduce polaridad segun LDR_OSCURO_EN_ALTO."""
        lectura = 1 if self._pin_ldr.value() else 0
        nivel_oscuro = 1 if config.LDR_OSCURO_EN_ALTO else 0
        return lectura == nivel_oscuro

    def _aplicar_led(self, encender):
        """Actualiza el LED blanco y marca cambio pendiente si el estado varia."""
        nuevo = bool(encender)
        self._pin_led.value(1 if nuevo else 0)
        if nuevo != self._encendido:
            self._encendido = nuevo
            self._cambio_pendiente = True
            _log("ALUMBRADO: LED -> {}".format(self.estado_str()))

    def paso(self, ahora):
        """Ejecuta una iteracion no bloqueante de muestreo y filtro del LDR."""
        if _ticks_diff(ahora, self._t_muestreo) < config.T_MUESTREO_LDR_MS:
            return
        self._t_muestreo = ahora

        oscuro = self._leer_oscuro()
        if oscuro == self._candidato_oscuro:
            if self._conteo_estable < config.LDR_LECTURAS_ESTABLES:
                self._conteo_estable += 1
        else:
            self._candidato_oscuro = oscuro
            self._conteo_estable = 1

        if self._conteo_estable >= config.LDR_LECTURAS_ESTABLES:
            if self._modo == config.PAYLOAD_AUTO:
                self._aplicar_led(oscuro)

    def set_modo(self, modo):
        """Cambia entre modo 'AUTO' y 'MANUAL'. Devuelve False si es invalido."""
        if not isinstance(modo, str):
            return False
        modo_norm = modo.strip().upper()
        if modo_norm not in (config.PAYLOAD_AUTO, config.PAYLOAD_MANUAL):
            return False

        cambio_modo = modo_norm != self._modo
        self._modo = modo_norm

        if cambio_modo:
            self._cambio_pendiente = True
            _log("ALUMBRADO: modo -> {}".format(self._modo))
            if self._modo == config.PAYLOAD_AUTO:
                # Reevaluacion inmediata del LDR al regresar de MANUAL a AUTO
                oscuro = self._leer_oscuro()
                self._candidato_oscuro = oscuro
                self._conteo_estable = config.LDR_LECTURAS_ESTABLES
                self._aplicar_led(oscuro)

        return True

    def set_manual(self, encender):
        """Aplica comando manual ON/OFF si el modo es MANUAL.

        Si el modo actual es AUTO, ignora el comando sin alterar el LED blanco
        y marca `cambio_pendiente = True` para resincronizar el dashboard MQTT.
        """
        if self._modo != config.PAYLOAD_MANUAL:
            self._cambio_pendiente = True
            _log("ALUMBRADO: comando manual ignorado en modo AUTO")
            return False

        self._aplicar_led(bool(encender))
        return True

    def estado_str(self):
        """Devuelve el payload MQTT del estado actual del LED: 'ON' o 'OFF'."""
        return config.PAYLOAD_ON if self._encendido else config.PAYLOAD_OFF

    def modo_str(self):
        """Devuelve el payload MQTT del modo actual: 'AUTO' o 'MANUAL'."""
        return self._modo

    def consumir_cambio(self):
        """Devuelve True una sola vez si hubo cambio pendiente de publicar."""
        if self._cambio_pendiente:
            self._cambio_pendiente = False
            return True
        return False

    def apagar(self):
        """Apaga el LED blanco de forma segura (cierre en bloque finally)."""
        self._encendido = False
        self._pin_led.value(0)
