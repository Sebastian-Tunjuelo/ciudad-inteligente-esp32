# =============================================================================
#  PROYECTO FINAL - CIUDAD INTELIGENTE (ESP32, MICROPYTHON Y MQTT)
#  Laboratorio de Arquitectura de Hardware - Politecnico Colombiano JIC
#  Grupo: TMV                      Semestre: 2026-2
#
#  Script de banco 01: Final/tests_hw/01_test_leds_y_2n2222.py
#  Enciende secuencialmente los 10 LEDs del sistema (1 s cada uno) importando
#  todos los pines desde `config.py`:
#    - 8 LEDs de semaforo directos a GPIO (3.3V -> R 150-220 ohm -> LED -> GND)
#    - 2 LEDs de alta Vf (Azul y Blanco) via transistor 2N2222 desde 5V
#
#  Ejecucion rapida:
#    uv run --with mpremote run Final/tests_hw/01_test_leds_y_2n2222.py
# =============================================================================

try:
    import utime as time
except ImportError:
    import time

from machine import Pin

import config


def _sleep_ms(ms):
    if hasattr(time, "sleep_ms"):
        time.sleep_ms(ms)
    else:
        time.sleep(ms / 1000.0)


# Lista ordenada de los 10 LEDs usando exclusivamente constantes de config.py
LEDS_PRUEBA = (
    ("Semaforo Principal - ROJO", config.PIN_SEM_P_ROJO, "Directo GPIO"),
    ("Semaforo Principal - AMARILLO", config.PIN_SEM_P_AMARILLO, "Directo GPIO"),
    ("Semaforo Principal - VERDE", config.PIN_SEM_P_VERDE, "Directo GPIO"),
    ("Semaforo Secundaria - ROJO", config.PIN_SEM_S_ROJO, "Directo GPIO"),
    ("Semaforo Secundaria - AMARILLO", config.PIN_SEM_S_AMARILLO, "Directo GPIO"),
    ("Semaforo Secundaria - VERDE", config.PIN_SEM_S_VERDE, "Directo GPIO"),
    ("Semaforo Peatonal - ROJO", config.PIN_SEM_PEAT_ROJO, "Directo GPIO"),
    ("Semaforo Peatonal - VERDE", config.PIN_SEM_PEAT_VERDE, "Directo GPIO"),
    ("Peaton Solicitado - AZUL", config.PIN_LED_PEATON_SOLICITADO, "2N2222 desde 5V"),
    ("Alumbrado Publico - BLANCO", config.PIN_LED_ALUMBRADO, "2N2222 desde 5V"),
)


def main():
    print("=" * 64)
    print(" TEST 01: 10 LEDs (8 directos a GPIO + 2 etapas 2N2222 a 5V)")
    print("=" * 64)

    pines = []
    for nombre, gpio, etapa in LEDS_PRUEBA:
        pines.append((nombre, gpio, etapa, Pin(gpio, Pin.OUT, value=0)))

    try:
        total = len(pines)
        for idx, (nombre, gpio, etapa, pin) in enumerate(pines, 1):
            print("[{:02d}/{:02d}] ON  -> {} (GPIO{}) [{}]".format(
                idx, total, nombre, gpio, etapa
            ))
            pin.value(1)
            _sleep_ms(1000)
            pin.value(0)
            _sleep_ms(200)

        # Comprobacion simultanea de las 2 etapas de potencia 2N2222 (Azul + Blanco)
        print("-" * 64)
        print("Prueba simultanea 2N2222: LED AZUL (GPIO{}) + LED BLANCO (GPIO{}) por 1.5 s...".format(
            config.PIN_LED_PEATON_SOLICITADO, config.PIN_LED_ALUMBRADO
        ))
        pines[8][3].value(1)
        pines[9][3].value(1)
        _sleep_ms(1500)
        pines[8][3].value(0)
        pines[9][3].value(0)

        print("TEST 01 FINALIZADO. Confirme que los 10 LEDs brillaron en orden.")
    except KeyboardInterrupt:
        print("\nTEST 01 interrumpido por el usuario.")
    finally:
        for _, _, _, pin in pines:
            pin.value(0)
        print("Todos los LEDs apagados de forma segura.")


if __name__ == "__main__":
    main()
