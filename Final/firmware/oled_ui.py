# =============================================================================
#  PROYECTO FINAL - CIUDAD INTELIGENTE (ESP32, MICROPYTHON Y MQTT)
#  Laboratorio de Arquitectura de Hardware - Politecnico Colombiano JIC
#  Grupo: TMV                      Semestre: 2026-2
#
#  Archivo: oled_ui.py
#  Capa de visualizacion para OLED 128x64 con deteccion dual SH1106 / SSD1306,
#  tolerancia a fallos I2C y redibujo diferencial para reducir trafico I2C.
#
#  Reglas de contrato (CONTRATO_SISTEMA.md):
#    - Cero llamadas bloqueantes a sleep().
#    - Tiempo restante siempre en formato decimal entero [1..99] (nunca 0).
#    - Si la OLED no responde en arranque o ejecucion, el sistema continua.
# =============================================================================

try:
    from machine import I2C, Pin
except ImportError:
    I2C = None
    Pin = None

import config

# Deteccion automatica del driver OLED:
#   - sh1106  -> montaje fisico ESP32 (EN_WOKWI = False)
#   - ssd1306 -> simulacion Wokwi     (EN_WOKWI = True)
OLED_I2C = None
try:
    from sh1106 import SH1106_I2C as OLED_I2C
    EN_WOKWI = False
except ImportError:
    try:
        from ssd1306 import SSD1306_I2C as OLED_I2C
        EN_WOKWI = True
    except ImportError:
        OLED_I2C = None
        EN_WOKWI = bool(config.EN_WOKWI)


def _log(*args):
    """Imprime mensajes de diagnostico solo cuando DEPURACION esta activo."""
    if config.DEPURACION:
        print(*args)


def _normalizar_segundos(segundos):
    """Asegura que el contador decimal mostrado este siempre en [1..99]."""
    valor = int(segundos)
    if valor < config.OLED_MIN_SEG:
        return config.OLED_MIN_SEG
    if valor > config.OLED_MAX_SEG:
        return config.OLED_MAX_SEG
    return valor


class PantallaOLED:
    """Capa de presentacion OLED 128x64 con redibujo diferencial.

    Disposicion visual (128x64, fuente 8x8 -> 16 caracteres por linea):
      - y = 0  : Encabezado y estado MQTT ("CIUDAD   MQTT:OK" / "CIUDAD  MQTT:OFF")
      - y = 11 : Linea separadora horizontal de 1 px
      - y = 18 : Etiqueta exacta de la etapa centrada ("tVerde1", "tReset", ...)
      - y = 34 : Tiempo restante decimal centrado ("15 Seg", ..., "1 Seg")
      - y = 54 : Estado de solicitud peatonal y aviso "!GAS!" si hay peligro
    """

    def __init__(self, sda=config.PIN_OLED_SDA, scl=config.PIN_OLED_SCL,
                 i2c=None, display=None, rotacion=config.OLED_ROTACION):
        self.ancho = config.OLED_ANCHO
        self.alto = config.OLED_ALTO
        self.en_wokwi = EN_WOKWI
        self.oled = None
        self.disponible = False
        self._ultimo_estado = None

        if display is not None:
            self.oled = display
            self.disponible = True
            return

        if OLED_I2C is None:
            _log("AVISO: Driver OLED (sh1106/ssd1306) no disponible; modo sin pantalla.")
            return

        try:
            bus_i2c = i2c
            if bus_i2c is None:
                if I2C is None or Pin is None:
                    _log("AVISO: machine.I2C no disponible; modo sin pantalla.")
                    return
                bus_i2c = I2C(
                    0,
                    scl=Pin(scl),
                    sda=Pin(sda),
                    freq=config.OLED_I2C_FREQ,
                )

            if self.en_wokwi:
                self.oled = OLED_I2C(self.ancho, self.alto, bus_i2c)
            else:
                self.oled = OLED_I2C(self.ancho, self.alto, bus_i2c, rotate=rotacion)
            self.disponible = True
        except OSError:
            _log(
                "AVISO: OLED no detectada en I2C (SDA=GPIO{}, SCL=GPIO{}). "
                "El sistema continuara sin pantalla.".format(sda, scl)
            )
            self.oled = None
            self.disponible = False

    def _dibujar_centrado(self, y, texto):
        x = (self.ancho - 8 * len(texto)) // 2
        if x < 0:
            x = 0
        self.oled.text(texto, x, y, 1)

    def limpiar(self):
        """Limpia la pantalla e invalida la cache de redibujo diferencial."""
        self._ultimo_estado = None
        if self.oled is None:
            return
        try:
            self.oled.fill(0)
            self.oled.show()
        except OSError:
            _log("AVISO: Error I2C al limpiar la OLED.")

    def mostrar_mensaje(self, linea1, linea2=""):
        """Muestra un mensaje centrado de 1 o 2 lineas (arranque/diagnostico)."""
        self._ultimo_estado = None
        if self.oled is None:
            return
        try:
            self.oled.fill(0)
            self._dibujar_centrado(20, str(linea1)[:16])
            if linea2:
                self._dibujar_centrado(36, str(linea2)[:16])
            self.oled.show()
        except OSError:
            _log("AVISO: Error I2C al mostrar mensaje en OLED.")

    def actualizar(self, etiqueta, segundos, peaton_solicitado,
                   mqtt_ok=False, alerta_gas=False):
        """Redibuja la vista principal solo si cambio al menos un campo.

        Devuelve True si se envio una nueva imagen a la pantalla, False si no
        hubo cambios o la OLED no esta disponible.
        """
        seg = _normalizar_segundos(segundos)
        etiqueta_txt = str(etiqueta)[:16]
        peaton_flag = bool(peaton_solicitado)
        mqtt_flag = bool(mqtt_ok)
        gas_flag = bool(alerta_gas)

        estado_actual = (etiqueta_txt, seg, peaton_flag, mqtt_flag, gas_flag)
        if estado_actual == self._ultimo_estado:
            return False

        self._ultimo_estado = estado_actual
        if self.oled is None:
            return False

        encabezado = "CIUDAD   MQTT:OK" if mqtt_flag else "CIUDAD  MQTT:OFF"
        tiempo_txt = "{} Seg".format(seg)

        if gas_flag:
            pie = "PEAT:SOLIC !GAS!" if peaton_flag else "PEAT:---   !GAS!"
        else:
            pie = "PEATON: SOLIC." if peaton_flag else "PEATON: ---"

        try:
            self.oled.fill(0)
            self.oled.text(encabezado, 0, 0, 1)
            self.oled.fill_rect(0, 11, self.ancho, 1, 1)
            self._dibujar_centrado(18, etiqueta_txt)
            self._dibujar_centrado(34, tiempo_txt)
            self.oled.text(pie, 0, 54, 1)
            self.oled.show()
            return True
        except OSError:
            _log("AVISO: Error I2C al redibujar la OLED.")
            return False
