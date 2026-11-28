# =============================================================================
#  PROYECTO FINAL - CIUDAD INTELIGENTE (ESP32, MICROPYTHON Y MQTT)
#  Laboratorio de Arquitectura de Hardware - Politecnico Colombiano JIC
#  Grupo: TMV                      Semestre: 2026-2
#
#  Script de banco 02: Final/tests_hw/02_test_oled_y_botones.py
#  Verifica:
#    1. Escaneo I2C en PIN_OLED_SDA / PIN_OLED_SCL (esperado: ['0x3c']).
#    2. Pantalla OLED 1.3" SH1106 y orientacion (`config.OLED_ROTACION`).
#    3. Pulsadores `BTN_PEATON` y `BTN_RESET` con antirrebote no bloqueante.
#
#  Ejecucion rapida:
#    uv run --with mpremote run Final/tests_hw/02_test_oled_y_botones.py
# =============================================================================

try:
    import utime as time
except ImportError:
    import time

from machine import I2C, Pin

import config


def _ticks_ms():
    if hasattr(time, "ticks_ms"):
        return time.ticks_ms()
    return int(time.monotonic() * 1000)


def _ticks_diff(ahora, inicio):
    if hasattr(time, "ticks_diff"):
        return time.ticks_diff(ahora, inicio)
    return ahora - inicio


def _sleep_ms(ms):
    if hasattr(time, "sleep_ms"):
        time.sleep_ms(ms)
    else:
        time.sleep(ms / 1000.0)


class _PulsadorDiagnostico:
    """Detector de flanco descendente con antirrebote no bloqueante."""

    def __init__(self, gpio, antirrebote_ms):
        self.gpio = gpio
        self._pin = Pin(gpio, Pin.IN, Pin.PULL_UP)
        self._antirrebote_ms = antirrebote_ms
        self._estable = self._pin.value()
        self._ultimo_crudo = self._estable
        self._t_cambio = _ticks_ms()

    def actualizar(self, ahora):
        crudo = self._pin.value()
        if crudo != self._ultimo_crudo:
            self._ultimo_crudo = crudo
            self._t_cambio = ahora
            return False

        if crudo != self._estable and _ticks_diff(ahora, self._t_cambio) >= self._antirrebote_ms:
            anterior = self._estable
            self._estable = crudo
            return anterior == 1 and crudo == 0
        return False


def _dibujar_oled(oled, cont_peaton, cont_reset, ultimo_evento):
    if oled is None:
        return
    try:
        oled.fill(0)
        oled.text("TEST 02 SH1106", 0, 0, 1)
        oled.fill_rect(0, 11, config.OLED_ANCHO, 1, 1)
        oled.text("ROT: {} deg".format(config.OLED_ROTACION), 0, 16, 1)
        oled.text("PEATON: {}".format(cont_peaton), 0, 29, 1)
        oled.text("RESET : {}".format(cont_reset), 0, 41, 1)
        oled.text(ultimo_evento[:16], 0, 54, 1)
        oled.show()
    except OSError as exc:
        print("AVISO: Error I2C al actualizar OLED:", exc)


def main():
    print("=" * 64)
    print(" TEST 02: OLED SH1106 (I2C) + BTN_PEATON + BTN_RESET")
    print("=" * 64)
    print("I2C0 -> SDA=GPIO{}, SCL=GPIO{}, freq={} Hz".format(
        config.PIN_OLED_SDA, config.PIN_OLED_SCL, config.OLED_I2C_FREQ
    ))

    i2c = I2C(
        0,
        scl=Pin(config.PIN_OLED_SCL),
        sda=Pin(config.PIN_OLED_SDA),
        freq=config.OLED_I2C_FREQ,
    )
    dispositivos = i2c.scan()
    hex_addrs = [hex(d) for d in dispositivos]
    print("I2C encontrado:", hex_addrs)

    if config.OLED_I2C_ADDR not in dispositivos:
        print("AVISO: No se detecto OLED en {} (revise SDA/SCL y VCC a 3.3V).".format(
            hex(config.OLED_I2C_ADDR)
        ))

    oled = None
    try:
        from sh1106 import SH1106_I2C
        if config.OLED_I2C_ADDR in dispositivos:
            oled = SH1106_I2C(
                config.OLED_ANCHO,
                config.OLED_ALTO,
                i2c,
                rotate=config.OLED_ROTACION,
            )
            print("OLED SH1106 inicializada (OLED_ROTACION={}).".format(config.OLED_ROTACION))
            print("Si el texto se ve invertido, cambie OLED_ROTACION = 180 en config.py.")
    except ImportError:
        print("AVISO: `sh1106.py` no esta cargado en el ESP32. Suba Final/firmware/sh1106.py.")
    except OSError as exc:
        print("AVISO: Error al inicializar SH1106:", exc)

    btn_peaton = _PulsadorDiagnostico(config.PIN_BTN_PEATON, config.T_ANTIRREBOTE_MS)
    btn_reset = _PulsadorDiagnostico(config.PIN_BTN_RESET, config.T_ANTIRREBOTE_MS)

    print("-" * 64)
    print("Pulsadores activos en BAJO (Pin.PULL_UP interno, antirrebote {} ms):".format(
        config.T_ANTIRREBOTE_MS
    ))
    print("  BTN_PEATON -> GPIO{}".format(config.PIN_BTN_PEATON))
    print("  BTN_RESET  -> GPIO{}".format(config.PIN_BTN_RESET))
    print("Presione los pulsadores para validar. Detenga con Ctrl+C.")
    print("-" * 64)

    cont_peaton = 0
    cont_reset = 0
    _dibujar_oled(oled, cont_peaton, cont_reset, "Pulse botones...")

    try:
        while True:
            ahora = _ticks_ms()
            if btn_peaton.actualizar(ahora):
                cont_peaton += 1
                print("[{:>8d} ms] PULSADO: BTN_PEATON (GPIO{}) -> total={}".format(
                    ahora, config.PIN_BTN_PEATON, cont_peaton
                ))
                _dibujar_oled(oled, cont_peaton, cont_reset, "Ult: BTN_PEATON")

            if btn_reset.actualizar(ahora):
                cont_reset += 1
                print("[{:>8d} ms] PULSADO: BTN_RESET  (GPIO{}) -> total={}".format(
                    ahora, config.PIN_BTN_RESET, cont_reset
                ))
                _dibujar_oled(oled, cont_peaton, cont_reset, "Ult: BTN_RESET")

            _sleep_ms(10)
    except KeyboardInterrupt:
        print("\nTEST 02 finalizado por el usuario (PEATON={}, RESET={}).".format(
            cont_peaton, cont_reset
        ))
    finally:
        if oled is not None:
            try:
                oled.fill(0)
                oled.text("TEST 02 FIN", 16, 28, 1)
                oled.show()
            except OSError:
                pass


if __name__ == "__main__":
    main()
