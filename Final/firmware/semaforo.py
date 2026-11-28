# =============================================================================
#  PROYECTO FINAL - CIUDAD INTELIGENTE (ESP32, MICROPYTHON Y MQTT)
#  Laboratorio de Arquitectura de Hardware - Politecnico Colombiano JIC
#  Grupo: TMV                      Semestre: 2026-2
#
#  Archivo: semaforo.py
#  Controlador de semaforos (FSM no bloqueante de 7 estados) y pulsadores
#  con antirrebote por software.
#
#  Reglas de contrato (CONTRATO_SISTEMA.md):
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
_PIN_PULL_UP = Pin.PULL_UP if Pin is not None else "PULL_UP"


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


def _crear_pin_entrada(gpio, pull_up=True, pin_factory=None):
    """Construye un pin de entrada usando `pin_factory` o `machine.Pin`."""
    ctor = pin_factory if pin_factory is not None else Pin
    if ctor is None:
        raise RuntimeError(
            "machine.Pin no disponible; proporcione pin_factory para pruebas en PC."
        )
    if pull_up:
        return ctor(gpio, _PIN_IN, _PIN_PULL_UP)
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
#  1. PULSADOR CON ANTIRREBOTE NO BLOQUEANTE
# =============================================================================
class Pulsador:
    """Pulsador activo en bajo (0 = presionado, 1 = suelto) con antirrebote.

    Cada cambio en la lectura cruda reinicia la ventana de estabilizacion de
    `antirrebote_ms`. El nuevo estado solo se acepta cuando la lectura se
    mantiene constante durante ese intervalo. `actualizar(ahora)` devuelve True
    unicamente en el flanco descendente confirmado (1 -> 0), evitando rebotes y
    disparos repetidos mientras el boton permanece presionado.
    """

    def __init__(self, gpio, antirrebote_ms=config.T_ANTIRREBOTE_MS,
                 pull_up=True, pin_factory=None):
        self.gpio = gpio
        self.antirrebote_ms = antirrebote_ms
        self.pin = _crear_pin_entrada(gpio, pull_up=pull_up, pin_factory=pin_factory)
        self.crudo = self.pin.value()
        self.estable = self.crudo
        self.t_cambio = _ticks_ms()

    def actualizar(self, ahora):
        """Lee el pin y devuelve True solo en un flanco descendente confirmado."""
        lectura = self.pin.value()
        if lectura != self.crudo:
            self.crudo = lectura
            self.t_cambio = ahora
        elif (lectura != self.estable and
              _ticks_diff(ahora, self.t_cambio) >= self.antirrebote_ms):
            self.estable = lectura
            return lectura == 0
        return False

    def presionado(self):
        """Indica si el estado filtrado actual corresponde al boton presionado."""
        return self.estable == 0


# =============================================================================
#  2. CONTROLADOR DE SEMAFOROS (FSM DE 7 ESTADOS)
# =============================================================================
# Combinacion exacta de los 8 LEDs de trafico por estado (CONTRATO_SISTEMA 4.2):
#   (P_R, P_A, P_V, S_R, S_A, S_V, PEAT_R, PEAT_V)
_SALIDAS_POR_ESTADO = {
    "RESET":  (1, 0, 0,  1, 0, 0,  1, 0),
    "VERDE1": (0, 0, 1,  1, 0, 0,  1, 0),
    "AMAR1":  (0, 1, 0,  1, 0, 0,  1, 0),
    "VERDE2": (1, 0, 0,  0, 0, 1,  1, 0),
    "AMAR2":  (1, 0, 0,  0, 1, 0,  1, 0),
    "VERDE3": (1, 0, 0,  1, 0, 0,  0, 1),
    "ROJO":   (1, 0, 0,  1, 0, 0,  1, 0),
}

_CLAVES_LEDS_TRAFICO = (
    "SEM_P_ROJO",
    "SEM_P_AMARILLO",
    "SEM_P_VERDE",
    "SEM_S_ROJO",
    "SEM_S_AMARILLO",
    "SEM_S_VERDE",
    "SEM_PEAT_ROJO",
    "SEM_PEAT_VERDE",
)

_ESTADOS_BLOQUEO_PEATON = ("RESET", "VERDE3")


class ControladorSemaforo:
    """Maquina de estados no bloqueante para cruce vehicular y paso peatonal.

    Estados y tiempos oficiales (Tabla 1):
      RESET (3 s) -> VERDE1 (15 s) -> AMAR1 (4 s) -> VERDE2 (10 s) ->
      AMAR2 (3 s) -> [si peaton_solicitado: VERDE3 (5 s) -> ROJO (6 s)] -> VERDE1
    """

    def __init__(self, ahora=0, pin_factory=None):
        if ahora is None:
            ahora = _ticks_ms()

        self._leds = {
            "SEM_P_ROJO": _crear_pin_salida(config.PIN_SEM_P_ROJO, 0, pin_factory),
            "SEM_P_AMARILLO": _crear_pin_salida(config.PIN_SEM_P_AMARILLO, 0, pin_factory),
            "SEM_P_VERDE": _crear_pin_salida(config.PIN_SEM_P_VERDE, 0, pin_factory),
            "SEM_S_ROJO": _crear_pin_salida(config.PIN_SEM_S_ROJO, 0, pin_factory),
            "SEM_S_AMARILLO": _crear_pin_salida(config.PIN_SEM_S_AMARILLO, 0, pin_factory),
            "SEM_S_VERDE": _crear_pin_salida(config.PIN_SEM_S_VERDE, 0, pin_factory),
            "SEM_PEAT_ROJO": _crear_pin_salida(config.PIN_SEM_PEAT_ROJO, 0, pin_factory),
            "SEM_PEAT_VERDE": _crear_pin_salida(config.PIN_SEM_PEAT_VERDE, 0, pin_factory),
            "LED_PEATON_SOLICITADO": _crear_pin_salida(
                config.PIN_LED_PEATON_SOLICITADO, 0, pin_factory
            ),
        }

        self._btn_peaton = Pulsador(
            config.PIN_BTN_PEATON,
            antirrebote_ms=config.T_ANTIRREBOTE_MS,
            pull_up=True,
            pin_factory=pin_factory,
        )
        self._btn_reset = Pulsador(
            config.PIN_BTN_RESET,
            antirrebote_ms=config.T_ANTIRREBOTE_MS,
            pull_up=True,
            pin_factory=pin_factory,
        )

        self._estado = "RESET"
        self._t_estado = ahora
        self._peaton_solicitado = False

        self.reiniciar(ahora)

    @property
    def estado(self):
        """Nombre del estado actual de la FSM (solo lectura)."""
        return self._estado

    @property
    def peaton_solicitado(self):
        """True si existe una solicitud peatonal pendiente (solo lectura)."""
        return self._peaton_solicitado

    def _fijar_led_peaton(self, activo):
        self._peaton_solicitado = bool(activo)
        self._leds["LED_PEATON_SOLICITADO"].value(1 if self._peaton_solicitado else 0)

    def _aplicar_luces(self, estado):
        """Aplica salidas apagando primero los LEDs en 0 para evitar solapes."""
        patron = _SALIDAS_POR_ESTADO[estado]
        for clave, nivel in zip(_CLAVES_LEDS_TRAFICO, patron):
            if nivel == 0:
                self._leds[clave].value(0)
        for clave, nivel in zip(_CLAVES_LEDS_TRAFICO, patron):
            if nivel == 1:
                self._leds[clave].value(1)

    def _entrar_estado(self, nuevo_estado, ahora):
        self._estado = nuevo_estado
        self._t_estado = ahora
        if nuevo_estado in _ESTADOS_BLOQUEO_PEATON:
            self._fijar_led_peaton(False)
        self._aplicar_luces(nuevo_estado)
        _log("SEMAFORO -> {} ({} s)".format(
            nuevo_estado, config.TIEMPOS_SEMAFORO_S[nuevo_estado]
        ))

    def reiniciar(self, ahora):
        """Fuerza transicion inmediata a RESET y limpia solicitud peatonal."""
        self._entrar_estado("RESET", ahora)

    def solicitar_peaton(self):
        """Registra una solicitud peatonal salvo en RESET o VERDE3."""
        if self._estado in _ESTADOS_BLOQUEO_PEATON:
            return False
        self._fijar_led_peaton(True)
        _log("SEMAFORO: solicitud peatonal activada en {}".format(self._estado))
        return True

    def _avanzar_estado(self, ahora):
        if self._estado == "RESET":
            siguiente = "VERDE1"
        elif self._estado == "VERDE1":
            siguiente = "AMAR1"
        elif self._estado == "AMAR1":
            siguiente = "VERDE2"
        elif self._estado == "VERDE2":
            siguiente = "AMAR2"
        elif self._estado == "AMAR2":
            siguiente = "VERDE3" if self._peaton_solicitado else "VERDE1"
        elif self._estado == "VERDE3":
            siguiente = "ROJO"
        elif self._estado == "ROJO":
            siguiente = "VERDE1"
        else:
            siguiente = "RESET"
        self._entrar_estado(siguiente, ahora)

    def paso(self, ahora):
        """Ejecuta una iteracion no bloqueante de pulsadores y temporizador."""
        evento_reset = self._btn_reset.actualizar(ahora)
        evento_peaton = self._btn_peaton.actualizar(ahora)

        if evento_reset:
            self.reiniciar(ahora)
            return

        if evento_peaton:
            self.solicitar_peaton()

        duracion_ms = config.TIEMPOS_SEMAFORO_S[self._estado] * 1000
        if _ticks_diff(ahora, self._t_estado) >= duracion_ms:
            self._avanzar_estado(ahora)

    def tiempo_restante_s(self, ahora):
        """Devuelve el tiempo restante del estado actual en enteros [1..99]."""
        duracion_ms = config.TIEMPOS_SEMAFORO_S[self._estado] * 1000
        transcurrido_ms = _ticks_diff(ahora, self._t_estado)
        if transcurrido_ms < 0:
            transcurrido_ms = 0
        restante_ms = duracion_ms - transcurrido_ms
        if restante_ms < 0:
            restante_ms = 0
        restante_s = (restante_ms + 999) // 1000
        if restante_s < config.OLED_MIN_SEG:
            return config.OLED_MIN_SEG
        if restante_s > config.OLED_MAX_SEG:
            return config.OLED_MAX_SEG
        return restante_s

    def etiqueta_oled(self):
        """Devuelve la etiqueta oficial OLED de la etapa actual."""
        return config.ETIQUETAS_OLED_SEMAFORO[self._estado]

    def estado_luces(self):
        """Devuelve una fotografia del estado logico (0/1) de los 9 LEDs."""
        return {clave: pin.value() for clave, pin in self._leds.items()}

    def apagar_todo(self):
        """Apaga los 9 LEDs del subsistema de semaforos (cierre seguro)."""
        self._peaton_solicitado = False
        for pin in self._leds.values():
            pin.value(0)
