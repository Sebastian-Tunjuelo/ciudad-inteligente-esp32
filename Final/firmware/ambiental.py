# =============================================================================
#  PROYECTO FINAL - CIUDAD INTELIGENTE (ESP32, MICROPYTHON Y MQTT)
#  Laboratorio de Arquitectura de Hardware - Politecnico Colombiano JIC
#  Grupo: TMV                      Semestre: 2026-2
#
#  Archivo: ambiental.py
#  Controlador de buzzer dual (digital en hardware fisico / PWM en Wokwi) y
#  monitor ambiental de gas MQ-9 (ADC1 GPIO34 con promedio movil sobre
#  read_u16()) con maquina de estados de alarma de 4 estados:
#    NORMAL | MANUAL_ON | AUTO_ALERTA | SILENCIADA
#
#  Reglas de contrato (CONTRATO_SISTEMA.md):
#    - GPIO34 (PIN_MQ9_ADC) es solo entrada: NUNCA usar Pin.PULL_UP ni Pin.OUT.
#    - ADC configurado con ADC.ATTN_11DB y lectura uniforme mediante read_u16().
#    - Cero llamadas bloqueantes a sleep().
#    - Compatible con MicroPython (ESP32 / Wokwi) y CPython (tests en PC)
#      mediante inyeccion opcional de `adc`, `buzzer`, `pin_factory` y
#      `pwm_factory`.
# =============================================================================

try:
    import utime as time
except ImportError:
    import time

try:
    from machine import ADC, PWM, Pin
except ImportError:
    ADC = None
    PWM = None
    Pin = None

import config


_PIN_IN = Pin.IN if Pin is not None else "IN"
_PIN_OUT = Pin.OUT if Pin is not None else "OUT"

# Estados oficiales de la FSM de alarma (CONTRATO_SISTEMA.md 5.2 y 6.6)
ESTADO_NORMAL = "NORMAL"
ESTADO_MANUAL_ON = "MANUAL_ON"
ESTADO_AUTO_ALERTA = "AUTO_ALERTA"
ESTADO_SILENCIADA = "SILENCIADA"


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


def _crear_adc_mq9(gpio, pin_factory=None):
    """Configura ADC1 en `gpio` (Pin.IN sin pull-up) con atenuacion ATTN_11DB."""
    if ADC is None:
        raise RuntimeError(
            "machine.ADC no disponible; proporcione adc para pruebas en PC."
        )
    pin = _crear_pin_entrada_sin_pullup(gpio, pin_factory=pin_factory)
    try:
        return ADC(pin, atten=ADC.ATTN_11DB)
    except TypeError:
        adc = ADC(pin)
        adc.atten(ADC.ATTN_11DB)
        return adc


def _log(*args):
    """Imprime mensajes de diagnostico solo cuando DEPURACION esta activo."""
    if config.DEPURACION:
        print(*args)


# =============================================================================
#  1. BUZZER DUAL (DIGITAL EN HARDWARE FISICO / PWM 2000 Hz EN WOKWI)
# =============================================================================
class Buzzer:
    """Controlador de alarma sonora adaptado de Practica 4 (main_TMV.py).

    - En Wokwi (`en_wokwi=True`): usa PWM a `FREQ_PWM_WOKWI` (2000 Hz) con
      `duty_u16(DUTY_PWM_WOKWI)` al encender y `0` al apagar.
    - En hardware fisico (`en_wokwi=False`): salida digital respetando
      `activo_en_alto` (True = suena con 1, False = suena con 0).
    """

    def __init__(self, gpio=config.PIN_BUZZER, en_wokwi=None,
                 activo_en_alto=None, pin_factory=None, pwm_factory=None):
        self.gpio = gpio
        self._en_wokwi = config.EN_WOKWI if en_wokwi is None else bool(en_wokwi)
        self._activo_en_alto = (
            config.BUZZER_ACTIVO_EN_ALTO
            if activo_en_alto is None
            else bool(activo_en_alto)
        )
        self._activo = False
        self._pwm = None
        self._pin = None

        if self._en_wokwi:
            ctor_pwm = pwm_factory if pwm_factory is not None else PWM
            if ctor_pwm is None:
                raise RuntimeError(
                    "machine.PWM no disponible; proporcione pwm_factory para pruebas en PC."
                )
            self._pin = _crear_pin_salida(gpio, valor=0, pin_factory=pin_factory)
            self._pwm = ctor_pwm(self._pin)
            self._pwm.freq(config.FREQ_PWM_WOKWI)
        else:
            self._nivel_on = 1 if self._activo_en_alto else 0
            self._nivel_off = 1 - self._nivel_on
            self._pin = _crear_pin_salida(
                gpio, valor=self._nivel_off, pin_factory=pin_factory
            )

        self.apagar()

    @property
    def activo(self):
        """True si el buzzer esta sonando actualmente (solo lectura)."""
        return self._activo

    def encender(self):
        """Activa la senal sonora del buzzer."""
        if self._pwm is not None:
            self._pwm.duty_u16(config.DUTY_PWM_WOKWI)
        else:
            self._pin.value(self._nivel_on)
        self._activo = True

    def apagar(self):
        """Silencia el buzzer."""
        if self._pwm is not None:
            self._pwm.duty_u16(0)
        else:
            self._pin.value(self._nivel_off)
        self._activo = False


# =============================================================================
#  2. MONITOR AMBIENTAL (MQ-9 ADC1 + PROMEDIO MOVIL + FSM DE 4 ESTADOS)
# =============================================================================
class MonitorAmbiental:
    """Monitorea concentracion de gas MQ-9 (0..100%) y gestiona alarma sonora.

    FSM de 4 estados (CONTRATO_SISTEMA.md 5.2):
      - NORMAL:      buzzer OFF, peligro = NORMAL.
      - MANUAL_ON:   buzzer ON,  peligro = NORMAL (activacion preventiva).
      - AUTO_ALERTA: buzzer ON,  peligro = PELIGRO (disparo automatico > 90%).
      - SILENCIADA:  buzzer OFF, peligro = PELIGRO (silenciada con gas > 90%;
                     no se reactiva sola hasta que gas <= 88% rearme el sistema).
    """

    def __init__(self, ahora=0, adc=None, buzzer=None, pin_factory=None):
        if config.MQ9_ADC_MAX <= config.MQ9_ADC_MIN:
            raise ValueError(
                "MQ9_ADC_MAX ({}) debe ser mayor que MQ9_ADC_MIN ({})".format(
                    config.MQ9_ADC_MAX, config.MQ9_ADC_MIN
                )
            )

        if ahora is None:
            ahora = _ticks_ms()

        self._adc = (
            adc
            if adc is not None
            else _crear_adc_mq9(config.PIN_MQ9_ADC, pin_factory=pin_factory)
        )
        self._buzzer = (
            buzzer
            if buzzer is not None
            else Buzzer(
                gpio=config.PIN_BUZZER,
                en_wokwi=config.EN_WOKWI,
                activo_en_alto=config.BUZZER_ACTIVO_EN_ALTO,
                pin_factory=pin_factory,
            )
        )

        self._t_muestreo = ahora
        self._muestras = []
        self._porcentaje = 0
        self._estado_alarma = ESTADO_NORMAL
        self._alerta_prioritaria = False
        self._cambio_pendiente = False

    @property
    def estado_alarma(self):
        """Estado actual de la FSM de alarma (solo lectura)."""
        return self._estado_alarma

    def _calcular_porcentaje(self, adc_prom):
        """Convierte el promedio ADC (escala u16) a porcentaje entero [0..100]."""
        rango = config.MQ9_ADC_MAX - config.MQ9_ADC_MIN
        if rango <= 0:
            raise ValueError("MQ9_ADC_MAX debe ser mayor que MQ9_ADC_MIN")
        pct = round(((adc_prom - config.MQ9_ADC_MIN) / rango) * 100.0)
        if pct < 0:
            return 0
        if pct > 100:
            return 100
        return int(pct)

    def _evaluar_gas(self):
        """Aplica las reglas de disparo (>90%) y recuperacion (<=88%) con histeresis."""
        if self._porcentaje > config.UMBRAL_GAS_ALERTA:
            if self._estado_alarma in (ESTADO_NORMAL, ESTADO_MANUAL_ON):
                self._estado_alarma = ESTADO_AUTO_ALERTA
                self._buzzer.encender()
                self._alerta_prioritaria = True
                self._cambio_pendiente = True
                _log("AMBIENTAL: ALERTA GAS {}% -> AUTO_ALERTA".format(self._porcentaje))
            # En AUTO_ALERTA mantiene buzzer ON; en SILENCIADA mantiene buzzer OFF

        elif self._porcentaje <= config.UMBRAL_GAS_RECUPERACION:
            if self._estado_alarma in (ESTADO_AUTO_ALERTA, ESTADO_SILENCIADA):
                self._estado_alarma = ESTADO_NORMAL
                self._buzzer.apagar()
                self._cambio_pendiente = True
                _log("AMBIENTAL: gas normalizado ({}%) -> NORMAL".format(self._porcentaje))
            # En MANUAL_ON mantiene buzzer ON (alarma preventiva del usuario)

    def paso(self, ahora):
        """Muestrea el MQ-9 por ADC1 read_u16() con promedio movil y actualiza la FSM."""
        if self._muestras and _ticks_diff(ahora, self._t_muestreo) < config.T_MUESTREO_GAS_MS:
            return
        self._t_muestreo = ahora

        crudo = self._adc.read_u16()
        self._muestras.append(crudo)
        ventana = config.MQ9_VENTANA_MUESTRAS
        if ventana < 1:
            ventana = 1
        while len(self._muestras) > ventana:
            self._muestras.pop(0)

        adc_prom = sum(self._muestras) / len(self._muestras)
        self._porcentaje = self._calcular_porcentaje(adc_prom)
        self._evaluar_gas()

    def set_alarma_remota(self, encender):
        """Procesa comando remoto MQTT (`alarma/cmd`: ON / OFF)."""
        activar = bool(encender)

        if activar:
            if self.en_peligro() or self._porcentaje > config.UMBRAL_GAS_ALERTA:
                if self._estado_alarma != ESTADO_AUTO_ALERTA:
                    self._estado_alarma = ESTADO_AUTO_ALERTA
                    self._buzzer.encender()
                    self._cambio_pendiente = True
                    _log("AMBIENTAL: alarma reactivada remotamente -> AUTO_ALERTA")
            else:
                if self._estado_alarma != ESTADO_MANUAL_ON:
                    self._estado_alarma = ESTADO_MANUAL_ON
                    self._buzzer.encender()
                    self._cambio_pendiente = True
                    _log("AMBIENTAL: alarma preventiva remota -> MANUAL_ON")
        else:
            if self._estado_alarma == ESTADO_AUTO_ALERTA:
                self._estado_alarma = ESTADO_SILENCIADA
                self._buzzer.apagar()
                self._cambio_pendiente = True
                _log("AMBIENTAL: alarma silenciada remotamente -> SILENCIADA")
            elif self._estado_alarma == ESTADO_MANUAL_ON:
                self._estado_alarma = ESTADO_NORMAL
                self._buzzer.apagar()
                self._cambio_pendiente = True
                _log("AMBIENTAL: alarma preventiva apagada -> NORMAL")

    def porcentaje(self):
        """Devuelve la concentracion filtrada de gas como entero [0..100]."""
        return self._porcentaje

    def en_peligro(self):
        """True mientras la ciudad este en condicion de peligro ambiental."""
        return self._estado_alarma in (ESTADO_AUTO_ALERTA, ESTADO_SILENCIADA)

    def peligro_str(self):
        """Devuelve el payload MQTT de peligro: 'PELIGRO' o 'NORMAL'."""
        return config.PAYLOAD_PELIGRO if self.en_peligro() else config.PAYLOAD_NORMAL

    def alarma_activa(self):
        """True si el buzzer se encuentra sonando fisicamente."""
        return self._buzzer.activo

    def alarma_str(self):
        """Devuelve el payload MQTT del estado del buzzer: 'ON' o 'OFF'."""
        return config.PAYLOAD_ON if self._buzzer.activo else config.PAYLOAD_OFF

    def consumir_prioridad(self):
        """Devuelve True una sola vez cuando se dispara una alerta critica >90%."""
        if self._alerta_prioritaria:
            self._alerta_prioritaria = False
            return True
        return False

    def consumir_cambio(self):
        """Devuelve True una sola vez si hubo cambio de estado pendiente de publicar."""
        if self._cambio_pendiente:
            self._cambio_pendiente = False
            return True
        return False

    def apagar(self):
        """Apaga el buzzer de forma segura (cierre en bloque finally)."""
        self._buzzer.apagar()
        self._estado_alarma = ESTADO_NORMAL
