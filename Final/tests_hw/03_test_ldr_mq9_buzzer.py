# =============================================================================
#  PROYECTO FINAL - CIUDAD INTELIGENTE (ESP32, MICROPYTHON Y MQTT)
#  Laboratorio de Arquitectura de Hardware - Politecnico Colombiano JIC
#  Grupo: TMV                      Semestre: 2026-2
#
#  Script de banco 03: Final/tests_hw/03_test_ldr_mq9_buzzer.py
#  Verifica y calibra:
#    1. Buzzer activo (`PIN_BUZZER`, VCC a 3.3V): 2 bips de 300 ms al iniciar
#       para confirmar `config.BUZZER_ACTIVO_EN_ALTO`.
#    2. Sensor de luz `TAR-LDR-2` (`PIN_LDR_DO`, VCC a 3.3V, Pin.IN sin PULL_UP):
#       lectura en vivo para ajustar potenciometro y `config.LDR_OSCURO_EN_ALTO`.
#    3. Sensor de gas `TAR-MQ-9` (`PIN_MQ9_ADC`, VCC a 5V con divisor 10k/10k
#       verificado <= 2.6V antes de conectar GPIO34, ADC1 ATTN_11DB):
#       imprime `read_u16()`, voltaje estimado y rango min/max para fijar
#       `config.MQ9_ADC_MIN` y `config.MQ9_ADC_MAX`.
#
#  Ejecucion rapida:
#    uv run --with mpremote run Final/tests_hw/03_test_ldr_mq9_buzzer.py
# =============================================================================

try:
    import utime as time
except ImportError:
    import time

from machine import ADC, Pin

import config


def _sleep_ms(ms):
    if hasattr(time, "sleep_ms"):
        time.sleep_ms(ms)
    else:
        time.sleep(ms / 1000.0)


def _crear_adc_mq9(gpio):
    """Inicializa ADC1 en pin solo-entrada (SIN Pin.PULL_UP) con ATTN_11DB."""
    pin = Pin(gpio, Pin.IN)
    try:
        return ADC(pin, atten=ADC.ATTN_11DB)
    except TypeError:
        adc = ADC(pin)
        adc.atten(ADC.ATTN_11DB)
        return adc


def _calcular_pct(valor_u16):
    rango = config.MQ9_ADC_MAX - config.MQ9_ADC_MIN
    if rango <= 0:
        return 0
    pct = round(((valor_u16 - config.MQ9_ADC_MIN) / rango) * 100.0)
    if pct < 0:
        return 0
    if pct > 100:
        return 100
    return int(pct)


def main():
    print("=" * 72)
    print(" TEST 03: BUZZER (3.3V) + TAR-LDR-2 (3.3V) + TAR-MQ-9 (5V + 10k/10k)")
    print("=" * 72)
    print("SEGURIDAD: Confirme con multimetro que Nodo_ADC <= 2.6V antes de GPIO{}.".format(
        config.PIN_MQ9_ADC
    ))
    print("           Espere 2-3 min de precalentamiento del MQ-9 antes de calibrar.")
    print("-" * 72)

    # 1. Prueba inicial de polaridad del buzzer (2 bips cortos de 300 ms)
    nivel_on = 1 if config.BUZZER_ACTIVO_EN_ALTO else 0
    nivel_off = 1 - nivel_on
    pin_buzzer = Pin(config.PIN_BUZZER, Pin.OUT, value=nivel_off)

    # 2. Inicializacion estricta de pines solo-entrada (NUNCA Pin.PULL_UP)
    pin_ldr = Pin(config.PIN_LDR_DO, Pin.IN)
    adc_mq9 = _crear_adc_mq9(config.PIN_MQ9_ADC)

    try:
        print("Buzzer en GPIO{} (BUZZER_ACTIVO_EN_ALTO={}): emitiendo 2 bips de 300 ms...".format(
            config.PIN_BUZZER, config.BUZZER_ACTIVO_EN_ALTO
        ))
        for n in (1, 2):
            print("  Bip {}/2 ON".format(n))
            pin_buzzer.value(nivel_on)
            _sleep_ms(300)
            pin_buzzer.value(nivel_off)
            print("  Bip {}/2 OFF".format(n))
            _sleep_ms(300)
        print("Si sono al reves (callo en los bips), invierta BUZZER_ACTIVO_EN_ALTO en config.py.")
        print("-" * 72)
        print("Leyendo cada 500 ms: LDR=GPIO{} (OSCURO_EN_ALTO={}) | MQ-9=GPIO{} (MIN={}, MAX={})".format(
            config.PIN_LDR_DO,
            config.LDR_OSCURO_EN_ALTO,
            config.PIN_MQ9_ADC,
            config.MQ9_ADC_MIN,
            config.MQ9_ADC_MAX,
        ))
        print("Tape/ilumine el LDR y acerque gas SIN LLAMA (o alcohol) al MQ-9. Ctrl+C para salir.")
        print("-" * 72)

        u16_min = 65535
        u16_max = 0
        muestra = 0
        tiene_read_uv = hasattr(adc_mq9, "read_uv")

        while True:
            muestra += 1
            ldr_do = pin_ldr.value()
            esta_oscuro = (ldr_do == (1 if config.LDR_OSCURO_EN_ALTO else 0))
            txt_luz = "OSCURO (farola ON)" if esta_oscuro else "CLARO  (farola OFF)"

            u16 = adc_mq9.read_u16()
            if u16 < u16_min:
                u16_min = u16
            if u16 > u16_max:
                u16_max = u16

            if tiene_read_uv:
                v_est = adc_mq9.read_uv() / 1000000.0
            else:
                v_est = (u16 / 65535.0) * 3.3

            pct = _calcular_pct(u16)
            print("#{:04d} | LDR DO={} -> {:<19s} | MQ9 u16={:5d} (min={:5d}, max={:5d}) | V~{:.2f}V | {:3d}%".format(
                muestra, ldr_do, txt_luz, u16, u16_min, u16_max, v_est, pct
            ))
            _sleep_ms(500)
    except KeyboardInterrupt:
        print("\n" + "-" * 72)
        print("TEST 03 finalizado. Resumen MQ-9 observado: min={} | max={}".format(
            u16_min, u16_max
        ))
        print("Actualice MQ9_ADC_MIN, MQ9_ADC_MAX, LDR_OSCURO_EN_ALTO y BUZZER_ACTIVO_EN_ALTO en config.py.")
    finally:
        pin_buzzer.value(nivel_off)
        print("Buzzer apagado de forma segura.")


if __name__ == "__main__":
    main()
