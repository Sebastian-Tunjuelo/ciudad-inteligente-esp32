#!/usr/bin/env python3
"""Suite de pruebas unitarias deterministicas para la Sesion 3.

Valida sin requerir ESP32 fisico:
- Ausencia total de llamadas bloqueantes a `sleep()` en alumbrado.py y ambiental.py.
- Inicializacion segura de GPIO34 y GPIO35 como Pin.IN sin Pin.PULL_UP.
- ControladorAlumbrado: modos AUTO/MANUAL, filtro anti-parpadeo del LDR,
  inversion de polaridad LDR_OSCURO_EN_ALTO, ignorar comando manual en AUTO
  con republicacion, reevaluacion inmediata al volver a AUTO y overflow ticks_ms.
- Buzzer dual: hardware fisico (activo en alto / activo en bajo) y Wokwi (PWM 2000 Hz).
- MonitorAmbiental: validacion MQ9_ADC_MAX > MQ9_ADC_MIN, promedio movil sobre
  read_u16(), mapeo calibrado con saturacion [0..100], histeresis (>90% / <=88%)
  y todas las transiciones de la FSM de 4 estados
  (NORMAL, MANUAL_ON, AUTO_ALERTA, SILENCIADA).
"""

import ast
import sys
import unittest
from pathlib import Path
from unittest import mock

FIRMWARE_DIR = Path(__file__).resolve().parents[1] / "firmware"
if str(FIRMWARE_DIR) not in sys.path:
    sys.path.insert(0, str(FIRMWARE_DIR))

import alumbrado  # noqa: E402
import ambiental  # noqa: E402
import config  # noqa: E402


# =============================================================================
#  MOCKS LIVIANOS (RELOJ MICROPYTHON, PINES, PWM Y ADC)
# =============================================================================
TICKS_PERIOD = 1 << 30
TICKS_MASK = TICKS_PERIOD - 1
TICKS_HALF = TICKS_PERIOD // 2


class RelojSimulado:
    """Reloj deterministico compatible con utime.ticks_ms() y ticks_diff()."""

    def __init__(self, inicio_ms=0):
        self._ahora = inicio_ms & TICKS_MASK

    def ticks_ms(self):
        return self._ahora

    @staticmethod
    def ticks_diff(a, b):
        return ((a - b + TICKS_HALF) & TICKS_MASK) - TICKS_HALF

    def avanzar(self, delta_ms):
        self._ahora = (self._ahora + delta_ms) & TICKS_MASK
        return self._ahora


class MockPin:
    """Pin simulado compatible con la firma de machine.Pin."""

    def __init__(self, gpio, mode, pull=None, value=None):
        self.gpio = gpio
        self.mode = mode
        self.pull = pull
        self._val = 1 if value else 0

    def value(self, nuevo=None):
        if nuevo is None:
            return self._val
        self._val = 1 if nuevo else 0
        return self._val


class FabricaPines:
    """Registra todos los MockPin creados indexados por numero de GPIO."""

    def __init__(self):
        self.pines = {}

    def __call__(self, gpio, mode, pull=None, value=None):
        pin = MockPin(gpio, mode, pull=pull, value=value)
        self.pines[gpio] = pin
        return pin

    def fijar(self, gpio, valor):
        self.pines[gpio].value(valor)


class MockPWM:
    """Generador PWM simulado para probar Buzzer en modo Wokwi."""

    def __init__(self, pin):
        self.pin = pin
        self.frecuencia = None
        self.duty = 0

    def freq(self, hz=None):
        if hz is not None:
            self.frecuencia = hz
        return self.frecuencia

    def duty_u16(self, val=None):
        if val is not None:
            self.duty = val
        return self.duty


class MockADC:
    """ADC1 simulado compatible con read_u16()."""

    def __init__(self, valor_inicial=0):
        self.valor = valor_inicial
        self.lecturas = 0

    def read_u16(self):
        self.lecturas += 1
        return self.valor


def pct_a_u16(pct, adc_min=config.MQ9_ADC_MIN, adc_max=config.MQ9_ADC_MAX):
    """Convierte un porcentaje deseado a lectura cruda u16 equivalente."""
    return int(round(adc_min + (pct / 100.0) * (adc_max - adc_min)))


# =============================================================================
#  1. PRUEBAS ESTATICAS DE CONTRATO (CERO SLEEP BLOQUEANTE)
# =============================================================================
class TestReglasEstaticas(unittest.TestCase):
    def test_cero_sleep_bloqueante_en_sesion_3(self):
        prohibidos = {"sleep", "sleep_ms", "sleep_us"}
        for nombre in ("alumbrado.py", "ambiental.py"):
            ruta = FIRMWARE_DIR / nombre
            arbol = ast.parse(ruta.read_text(encoding="utf-8"), filename=str(ruta))
            for nodo in ast.walk(arbol):
                if isinstance(nodo, ast.Call):
                    if isinstance(nodo.func, ast.Name):
                        self.assertNotIn(
                            nodo.func.id,
                            prohibidos,
                            f"{nombre} llama funcion bloqueante {nodo.func.id}()",
                        )
                    elif isinstance(nodo.func, ast.Attribute):
                        self.assertNotIn(
                            nodo.func.attr,
                            prohibidos,
                            f"{nombre} llama metodo bloqueante .{nodo.func.attr}()",
                        )


# =============================================================================
#  2. PRUEBAS DE CONTROLADOR DE ALUMBRADO PUBLICO
# =============================================================================
class TestControladorAlumbrado(unittest.TestCase):
    def setUp(self):
        self.depuracion_orig = config.DEPURACION
        config.DEPURACION = False
        self.addCleanup(setattr, config, "DEPURACION", self.depuracion_orig)

        self.ldr_pol_orig = config.LDR_OSCURO_EN_ALTO
        config.LDR_OSCURO_EN_ALTO = True
        self.addCleanup(setattr, config, "LDR_OSCURO_EN_ALTO", self.ldr_pol_orig)

        self.reloj = RelojSimulado(0)
        self.fabrica = FabricaPines()
        self.patcher = mock.patch.object(alumbrado, "time", self.reloj)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

        self.ctrl = alumbrado.ControladorAlumbrado(
            ahora=self.reloj.ticks_ms(), pin_factory=self.fabrica
        )

    def _muestrear(self, veces=1):
        for _ in range(veces):
            self.ctrl.paso(self.reloj.avanzar(config.T_MUESTREO_LDR_MS))

    def test_configuracion_pines_gpio35_sin_pullup_y_gpio27_salida(self):
        pin_ldr = self.fabrica.pines[config.PIN_LDR_DO]
        pin_led = self.fabrica.pines[config.PIN_LED_ALUMBRADO]

        self.assertEqual(pin_ldr.gpio, 35)
        self.assertEqual(pin_ldr.mode, alumbrado._PIN_IN)
        self.assertIsNone(pin_ldr.pull)

        self.assertEqual(pin_led.gpio, 27)
        self.assertEqual(pin_led.mode, alumbrado._PIN_OUT)
        self.assertEqual(pin_led.value(), 0)

        self.assertEqual(self.ctrl.modo_str(), "AUTO")
        self.assertEqual(self.ctrl.estado_str(), "OFF")
        self.assertFalse(self.ctrl.consumir_cambio())

    def test_auto_transicion_luz_oscuridad_luz_con_filtro_estabilidad(self):
        # Inicialmente con luz (DO=0 -> claro cuando LDR_OSCURO_EN_ALTO=True)
        self.fabrica.fijar(config.PIN_LDR_DO, 0)
        self._muestrear(2)
        self.assertEqual(self.ctrl.estado_str(), "OFF")
        self.assertEqual(self.fabrica.pines[config.PIN_LED_ALUMBRADO].value(), 0)

        # Sombra pasajera (1 sola lectura en 1): NO debe encender (anti-parpadeo)
        self.fabrica.fijar(config.PIN_LDR_DO, 1)
        self._muestrear(1)
        self.assertEqual(self.ctrl.estado_str(), "OFF")
        self.assertFalse(self.ctrl.consumir_cambio())

        # Vuelve la luz antes de confirmar estabilidad: LED sigue apagado
        self.fabrica.fijar(config.PIN_LDR_DO, 0)
        self._muestrear(1)
        self.assertEqual(self.ctrl.estado_str(), "OFF")

        # Oscuridad sostenida: 1a lectura aun no confirma, 2a lectura enciende
        self.fabrica.fijar(config.PIN_LDR_DO, 1)
        self._muestrear(1)
        self.assertEqual(self.ctrl.estado_str(), "OFF")
        self._muestrear(1)
        self.assertEqual(self.ctrl.estado_str(), "ON")
        self.assertEqual(self.fabrica.pines[config.PIN_LED_ALUMBRADO].value(), 1)
        self.assertTrue(self.ctrl.consumir_cambio())
        self.assertFalse(self.ctrl.consumir_cambio())

        # Destello breve de luz (1 lectura) NO apaga la farola
        self.fabrica.fijar(config.PIN_LDR_DO, 0)
        self._muestrear(1)
        self.assertEqual(self.ctrl.estado_str(), "ON")
        self.fabrica.fijar(config.PIN_LDR_DO, 1)
        self._muestrear(1)
        self.assertEqual(self.ctrl.estado_str(), "ON")

        # Amanece de forma estable (2 lecturas en 0): apaga LED
        self.fabrica.fijar(config.PIN_LDR_DO, 0)
        self._muestrear(1)
        self.assertEqual(self.ctrl.estado_str(), "ON")
        self._muestrear(1)
        self.assertEqual(self.ctrl.estado_str(), "OFF")
        self.assertEqual(self.fabrica.pines[config.PIN_LED_ALUMBRADO].value(), 0)
        self.assertTrue(self.ctrl.consumir_cambio())

    def test_inversion_polaridad_ldr_oscuro_en_alto_false(self):
        config.LDR_OSCURO_EN_ALTO = False

        # Con polaridad invertida, DO=0 significa oscuridad -> enciende
        self.fabrica.fijar(config.PIN_LDR_DO, 0)
        self._muestrear(config.LDR_LECTURAS_ESTABLES)
        self.assertEqual(self.ctrl.estado_str(), "ON")
        self.assertEqual(self.fabrica.pines[config.PIN_LED_ALUMBRADO].value(), 1)

        # DO=1 significa luz -> apaga
        self.fabrica.fijar(config.PIN_LDR_DO, 1)
        self._muestrear(config.LDR_LECTURAS_ESTABLES)
        self.assertEqual(self.ctrl.estado_str(), "OFF")
        self.assertEqual(self.fabrica.pines[config.PIN_LED_ALUMBRADO].value(), 0)

    def test_modos_manual_auto_y_comando_manual_ignorado_en_auto(self):
        # En AUTO con luz (LED OFF), un comando manual ON se ignora pero marca republicacion
        self.assertFalse(self.ctrl.set_manual(True))
        self.assertEqual(self.ctrl.estado_str(), "OFF")
        self.assertEqual(self.fabrica.pines[config.PIN_LED_ALUMBRADO].value(), 0)
        self.assertTrue(self.ctrl.consumir_cambio())

        # Pasar AUTO -> MANUAL conserva estado actual (OFF)
        self.assertTrue(self.ctrl.set_modo("MANUAL"))
        self.assertEqual(self.ctrl.modo_str(), "MANUAL")
        self.assertEqual(self.ctrl.estado_str(), "OFF")
        self.assertTrue(self.ctrl.consumir_cambio())

        # En MANUAL, cambios del LDR NO alteran el LED
        self.fabrica.fijar(config.PIN_LDR_DO, 1)
        self._muestrear(4)
        self.assertEqual(self.ctrl.estado_str(), "OFF")

        # Comandos manuales ON y OFF funcionan en MANUAL
        self.assertTrue(self.ctrl.set_manual(True))
        self.assertEqual(self.ctrl.estado_str(), "ON")
        self.assertEqual(self.fabrica.pines[config.PIN_LED_ALUMBRADO].value(), 1)
        self.assertTrue(self.ctrl.consumir_cambio())

        self.assertTrue(self.ctrl.set_manual(False))
        self.assertEqual(self.ctrl.estado_str(), "OFF")
        self.assertEqual(self.fabrica.pines[config.PIN_LED_ALUMBRADO].value(), 0)
        self.assertTrue(self.ctrl.consumir_cambio())

        # Retorno MANUAL -> AUTO con LDR oscuro (1): reevalua de inmediato sin esperar muestreo
        self.fabrica.fijar(config.PIN_LDR_DO, 1)
        self.assertTrue(self.ctrl.set_modo("  auto "))
        self.assertEqual(self.ctrl.modo_str(), "AUTO")
        self.assertEqual(self.ctrl.estado_str(), "ON")
        self.assertEqual(self.fabrica.pines[config.PIN_LED_ALUMBRADO].value(), 1)
        self.assertTrue(self.ctrl.consumir_cambio())

        # Modo invalido es rechazado
        self.assertFalse(self.ctrl.set_modo("INVALIDO"))
        self.assertFalse(self.ctrl.set_modo(123))
        self.assertEqual(self.ctrl.modo_str(), "AUTO")

    def test_apagar_y_overflow_ticks(self):
        self.ctrl.set_modo("MANUAL")
        self.ctrl.set_manual(True)
        self.assertEqual(self.ctrl.estado_str(), "ON")

        self.ctrl.apagar()
        self.assertEqual(self.ctrl.estado_str(), "OFF")
        self.assertEqual(self.fabrica.pines[config.PIN_LED_ALUMBRADO].value(), 0)

        # Overflow de 30 bits en ticks_ms
        reloj_ovf = RelojSimulado(TICKS_PERIOD - 100)
        fabrica_ovf = FabricaPines()
        with mock.patch.object(alumbrado, "time", reloj_ovf):
            ctrl_ovf = alumbrado.ControladorAlumbrado(
                ahora=reloj_ovf.ticks_ms(), pin_factory=fabrica_ovf
            )
            fabrica_ovf.fijar(config.PIN_LDR_DO, 1)
            ctrl_ovf.paso(reloj_ovf.avanzar(config.T_MUESTREO_LDR_MS))
            ctrl_ovf.paso(reloj_ovf.avanzar(config.T_MUESTREO_LDR_MS))
            self.assertEqual(ctrl_ovf.estado_str(), "ON")


# =============================================================================
#  3. PRUEBAS DE BUZZER DUAL (FISICO Y WOKWI)
# =============================================================================
class TestBuzzer(unittest.TestCase):
    def test_buzzer_fisico_activo_en_alto(self):
        fabrica = FabricaPines()
        buz = ambiental.Buzzer(
            gpio=config.PIN_BUZZER,
            en_wokwi=False,
            activo_en_alto=True,
            pin_factory=fabrica,
        )
        pin = fabrica.pines[config.PIN_BUZZER]
        self.assertFalse(buz.activo)
        self.assertEqual(pin.value(), 0)

        buz.encender()
        self.assertTrue(buz.activo)
        self.assertEqual(pin.value(), 1)

        buz.apagar()
        self.assertFalse(buz.activo)
        self.assertEqual(pin.value(), 0)

    def test_buzzer_fisico_activo_en_bajo(self):
        fabrica = FabricaPines()
        buz = ambiental.Buzzer(
            gpio=config.PIN_BUZZER,
            en_wokwi=False,
            activo_en_alto=False,
            pin_factory=fabrica,
        )
        pin = fabrica.pines[config.PIN_BUZZER]
        self.assertFalse(buz.activo)
        self.assertEqual(pin.value(), 1)  # Reposo en 1

        buz.encender()
        self.assertTrue(buz.activo)
        self.assertEqual(pin.value(), 0)  # Activo en 0

        buz.apagar()
        self.assertFalse(buz.activo)
        self.assertEqual(pin.value(), 1)

    def test_buzzer_wokwi_usa_pwm_2000hz(self):
        fabrica = FabricaPines()
        pwms = []

        def pwm_factory(pin):
            p = MockPWM(pin)
            pwms.append(p)
            return p

        buz = ambiental.Buzzer(
            gpio=config.PIN_BUZZER,
            en_wokwi=True,
            pin_factory=fabrica,
            pwm_factory=pwm_factory,
        )
        self.assertEqual(len(pwms), 1)
        self.assertEqual(pwms[0].frecuencia, config.FREQ_PWM_WOKWI)
        self.assertEqual(pwms[0].duty, 0)
        self.assertFalse(buz.activo)

        buz.encender()
        self.assertTrue(buz.activo)
        self.assertEqual(pwms[0].duty, config.DUTY_PWM_WOKWI)

        buz.apagar()
        self.assertFalse(buz.activo)
        self.assertEqual(pwms[0].duty, 0)


# =============================================================================
#  4. PRUEBAS DE MONITOR AMBIENTAL (MQ-9 + PROMEDIO MOVIL + FSM 4 ESTADOS)
# =============================================================================
class TestMonitorAmbiental(unittest.TestCase):
    def setUp(self):
        self.depuracion_orig = config.DEPURACION
        config.DEPURACION = False
        self.addCleanup(setattr, config, "DEPURACION", self.depuracion_orig)

        self.min_orig = config.MQ9_ADC_MIN
        self.max_orig = config.MQ9_ADC_MAX
        config.MQ9_ADC_MIN = 0
        config.MQ9_ADC_MAX = 65535
        self.addCleanup(setattr, config, "MQ9_ADC_MIN", self.min_orig)
        self.addCleanup(setattr, config, "MQ9_ADC_MAX", self.max_orig)

        self.reloj = RelojSimulado(0)
        self.fabrica = FabricaPines()
        self.adc = MockADC(0)
        self.buzzer = ambiental.Buzzer(
            gpio=config.PIN_BUZZER,
            en_wokwi=False,
            activo_en_alto=True,
            pin_factory=self.fabrica,
        )
        self.patcher = mock.patch.object(ambiental, "time", self.reloj)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

        self.mon = ambiental.MonitorAmbiental(
            ahora=self.reloj.ticks_ms(),
            adc=self.adc,
            buzzer=self.buzzer,
            pin_factory=self.fabrica,
        )

    def _fijar_gas_estable(self, pct, adc_min=None, adc_max=None):
        """Fija un nivel de gas y llena la ventana del promedio movil (5 muestras)."""
        a_min = config.MQ9_ADC_MIN if adc_min is None else adc_min
        a_max = config.MQ9_ADC_MAX if adc_max is None else adc_max
        self.adc.valor = pct_a_u16(pct, a_min, a_max)
        for _ in range(config.MQ9_VENTANA_MUESTRAS):
            self.mon.paso(self.reloj.avanzar(config.T_MUESTREO_GAS_MS))

    def test_validacion_adc_max_mayor_que_min(self):
        config.MQ9_ADC_MIN = 30000
        config.MQ9_ADC_MAX = 30000
        with self.assertRaises(ValueError):
            ambiental.MonitorAmbiental(ahora=0, adc=self.adc, buzzer=self.buzzer)

        config.MQ9_ADC_MAX = 10000
        with self.assertRaises(ValueError):
            ambiental.MonitorAmbiental(ahora=0, adc=self.adc, buzzer=self.buzzer)

    def test_creacion_adc_gpio34_sin_pullup_y_attn_11db(self):
        fabrica = FabricaPines()
        creados = []

        class FakeADC:
            ATTN_11DB = 3

            def __init__(self, pin, atten=None):
                self.pin = pin
                self.atten_val = atten
                creados.append(self)

            def read_u16(self):
                return 0

        with mock.patch.object(ambiental, "ADC", FakeADC):
            ambiental.MonitorAmbiental(
                ahora=0, adc=None, buzzer=self.buzzer, pin_factory=fabrica
            )

        pin_mq9 = fabrica.pines[config.PIN_MQ9_ADC]
        self.assertEqual(pin_mq9.gpio, 34)
        self.assertEqual(pin_mq9.mode, ambiental._PIN_IN)
        self.assertIsNone(pin_mq9.pull)
        self.assertEqual(len(creados), 1)
        self.assertEqual(creados[0].atten_val, FakeADC.ATTN_11DB)

    def test_mapeo_calibrado_y_saturacion_0_a_100(self):
        # Escala calibrada personalizada (ej. hardware fisico con divisor 10k/10k)
        config.MQ9_ADC_MIN = 10000
        config.MQ9_ADC_MAX = 50000

        mon = ambiental.MonitorAmbiental(
            ahora=0, adc=self.adc, buzzer=self.buzzer, pin_factory=self.fabrica
        )
        self.mon = mon

        for esperado in (0, 50, 90, 91, 100):
            self._fijar_gas_estable(esperado, adc_min=10000, adc_max=50000)
            self.assertEqual(mon.porcentaje(), esperado)

        # Fuera de rango inferior (< MQ9_ADC_MIN) -> satura en 0
        self.adc.valor = 2000
        for _ in range(config.MQ9_VENTANA_MUESTRAS):
            mon.paso(self.reloj.avanzar(config.T_MUESTREO_GAS_MS))
        self.assertEqual(mon.porcentaje(), 0)

        # Fuera de rango superior (> MQ9_ADC_MAX) -> satura en 100
        self.adc.valor = 65535
        for _ in range(config.MQ9_VENTANA_MUESTRAS):
            mon.paso(self.reloj.avanzar(config.T_MUESTREO_GAS_MS))
        self.assertEqual(mon.porcentaje(), 100)

    def test_promedio_movil_filtra_pico_aislado_y_respeta_periodo_250ms(self):
        # Llenar ventana con 0%
        self._fijar_gas_estable(0)
        self.assertEqual(self.mon.porcentaje(), 0)
        lecturas_antes = self.adc.lecturas

        # Llamar antes de 250 ms no debe muestrear de nuevo
        self.adc.valor = 65535
        self.mon.paso(self.reloj.avanzar(config.T_MUESTREO_GAS_MS - 1))
        self.assertEqual(self.adc.lecturas, lecturas_antes)
        self.assertEqual(self.mon.porcentaje(), 0)

        # Un pico aislado de 100% en ventana de 5 -> promedio 20%, NO dispara alarma
        self.mon.paso(self.reloj.avanzar(1))
        self.assertEqual(self.adc.lecturas, lecturas_antes + 1)
        self.assertEqual(self.mon.porcentaje(), 20)
        self.assertEqual(self.mon.estado_alarma, "NORMAL")
        self.assertFalse(self.mon.alarma_activa())

    def test_fsm_alarma_completa_4_estados_silenciado_y_rearme(self):
        # Estado inicial: NORMAL
        self.assertEqual(self.mon.estado_alarma, "NORMAL")
        self.assertFalse(self.mon.en_peligro())
        self.assertEqual(self.mon.peligro_str(), "NORMAL")
        self.assertFalse(self.mon.alarma_activa())
        self.assertEqual(self.mon.alarma_str(), "OFF")

        # 90% exacto NO dispara alerta (regla estricta > 90%)
        self._fijar_gas_estable(90)
        self.assertEqual(self.mon.porcentaje(), 90)
        self.assertEqual(self.mon.estado_alarma, "NORMAL")
        self.assertFalse(self.mon.alarma_activa())
        self.assertFalse(self.mon.consumir_prioridad())

        # 1) Gas sube a 91% -> dispara AUTO_ALERTA + buzzer ON + prioridad
        self._fijar_gas_estable(91)
        self.assertEqual(self.mon.porcentaje(), 91)
        self.assertEqual(self.mon.estado_alarma, "AUTO_ALERTA")
        self.assertTrue(self.mon.en_peligro())
        self.assertEqual(self.mon.peligro_str(), "PELIGRO")
        self.assertTrue(self.mon.alarma_activa())
        self.assertEqual(self.mon.alarma_str(), "ON")
        self.assertTrue(self.mon.consumir_prioridad())
        self.assertFalse(self.mon.consumir_prioridad())
        self.assertTrue(self.mon.consumir_cambio())
        self.assertFalse(self.mon.consumir_cambio())

        # 2) Gas sube a 95% y llega comando remoto OFF -> SILENCIADA
        self._fijar_gas_estable(95)
        self.mon.set_alarma_remota(False)
        self.assertEqual(self.mon.estado_alarma, "SILENCIADA")
        self.assertFalse(self.mon.alarma_activa())
        self.assertEqual(self.mon.alarma_str(), "OFF")
        self.assertTrue(self.mon.en_peligro())
        self.assertEqual(self.mon.peligro_str(), "PELIGRO")
        self.assertTrue(self.mon.consumir_cambio())

        # 3) En los siguientes 20 ciclos con gas en 95%, NO debe reactivarse sola
        for _ in range(20):
            self.mon.paso(self.reloj.avanzar(config.T_MUESTREO_GAS_MS))
            self.assertEqual(self.mon.estado_alarma, "SILENCIADA")
            self.assertFalse(self.mon.alarma_activa())
            self.assertTrue(self.mon.en_peligro())
            self.assertFalse(self.mon.consumir_prioridad())

        # 4) Desde SILENCIADA, comando remoto ON reactiva buzzer (vuelve a AUTO_ALERTA)
        self.mon.set_alarma_remota(True)
        self.assertEqual(self.mon.estado_alarma, "AUTO_ALERTA")
        self.assertTrue(self.mon.alarma_activa())
        self.assertTrue(self.mon.en_peligro())
        self.assertTrue(self.mon.consumir_cambio())

        # Volver a silenciar para probar histeresis (89%) y rearme (85%)
        self.mon.set_alarma_remota(False)
        self.assertEqual(self.mon.estado_alarma, "SILENCIADA")
        self.mon.consumir_cambio()

        # En banda de histeresis (89%), sigue en SILENCIADA / PELIGRO
        self._fijar_gas_estable(89)
        self.assertEqual(self.mon.estado_alarma, "SILENCIADA")
        self.assertTrue(self.mon.en_peligro())

        # 5) Gas baja a 85% (<= 88%) -> pasa a NORMAL y se rearma
        self._fijar_gas_estable(85)
        self.assertEqual(self.mon.estado_alarma, "NORMAL")
        self.assertFalse(self.mon.en_peligro())
        self.assertEqual(self.mon.peligro_str(), "NORMAL")
        self.assertFalse(self.mon.alarma_activa())
        self.assertTrue(self.mon.consumir_cambio())

        # 6) Gas vuelve a subir a 92% -> vuelve a disparar AUTO_ALERTA + prioridad
        self._fijar_gas_estable(92)
        self.assertEqual(self.mon.estado_alarma, "AUTO_ALERTA")
        self.assertTrue(self.mon.alarma_activa())
        self.assertTrue(self.mon.en_peligro())
        self.assertTrue(self.mon.consumir_prioridad())

        # 7) Recuperacion automatica desde AUTO_ALERTA al bajar a 88%
        self._fijar_gas_estable(88)
        self.assertEqual(self.mon.estado_alarma, "NORMAL")
        self.assertFalse(self.mon.alarma_activa())
        self.assertFalse(self.mon.en_peligro())

    def test_activacion_preventiva_manual_on_y_escalado_a_auto_alerta(self):
        # Con gas bajo (20%), usuario activa alarma preventiva -> MANUAL_ON
        self._fijar_gas_estable(20)
        self.mon.set_alarma_remota(True)
        self.assertEqual(self.mon.estado_alarma, "MANUAL_ON")
        self.assertTrue(self.mon.alarma_activa())
        self.assertEqual(self.mon.alarma_str(), "ON")
        self.assertFalse(self.mon.en_peligro())
        self.assertEqual(self.mon.peligro_str(), "NORMAL")
        self.assertTrue(self.mon.consumir_cambio())

        # Seguir muestreando gas bajo (20%) NO apaga la alarma preventiva
        for _ in range(5):
            self.mon.paso(self.reloj.avanzar(config.T_MUESTREO_GAS_MS))
        self.assertEqual(self.mon.estado_alarma, "MANUAL_ON")
        self.assertTrue(self.mon.alarma_activa())

        # Apagado remoto en MANUAL_ON -> NORMAL
        self.mon.set_alarma_remota(False)
        self.assertEqual(self.mon.estado_alarma, "NORMAL")
        self.assertFalse(self.mon.alarma_activa())
        self.assertTrue(self.mon.consumir_cambio())

        # Volver a MANUAL_ON y subir gas > 90% -> escala a AUTO_ALERTA con prioridad
        self.mon.set_alarma_remota(True)
        self.mon.consumir_cambio()
        self._fijar_gas_estable(93)
        self.assertEqual(self.mon.estado_alarma, "AUTO_ALERTA")
        self.assertTrue(self.mon.alarma_activa())
        self.assertTrue(self.mon.en_peligro())
        self.assertEqual(self.mon.peligro_str(), "PELIGRO")
        self.assertTrue(self.mon.consumir_prioridad())

    def test_apagar_y_overflow_ticks(self):
        self._fijar_gas_estable(95)
        self.assertTrue(self.mon.alarma_activa())

        self.mon.apagar()
        self.assertFalse(self.mon.alarma_activa())
        self.assertEqual(self.mon.estado_alarma, "NORMAL")

        # Overflow de 30 bits en ticks_ms
        reloj_ovf = RelojSimulado(TICKS_PERIOD - 100)
        adc_ovf = MockADC(pct_a_u16(95))
        fabrica_ovf = FabricaPines()
        buz_ovf = ambiental.Buzzer(
            gpio=config.PIN_BUZZER,
            en_wokwi=False,
            activo_en_alto=True,
            pin_factory=fabrica_ovf,
        )
        with mock.patch.object(ambiental, "time", reloj_ovf):
            mon_ovf = ambiental.MonitorAmbiental(
                ahora=reloj_ovf.ticks_ms(),
                adc=adc_ovf,
                buzzer=buz_ovf,
                pin_factory=fabrica_ovf,
            )
            mon_ovf.paso(reloj_ovf.avanzar(config.T_MUESTREO_GAS_MS))
            self.assertEqual(mon_ovf.estado_alarma, "AUTO_ALERTA")
            self.assertTrue(mon_ovf.alarma_activa())


if __name__ == "__main__":
    unittest.main()
