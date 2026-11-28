#!/usr/bin/env python3
"""Suite de pruebas unitarias deterministicas para la Sesion 2.

Valida sin requerir ESP32 fisico:
- Antirrebote no bloqueante y deteccion de flanco descendente de `Pulsador`.
- Los 7 estados, tiempos exactos (Tabla 1), salidas LED y transiciones de
  `ControladorSemaforo`.
- Solicitud peatonal aceptada en VERDE1, AMAR1, VERDE2, AMAR2 y ROJO.
- Bloqueo de solicitud peatonal en RESET y VERDE3, y proteccion ante boton
  mantenido al salir de VERDE3.
- Apagado automatico del LED azul al entrar a VERDE3 y al hacer RESET.
- Invariante de seguridad vial en cada milisegundo simulado.
- Rango decimal estricto [1..99] (nunca 0) y redibujo diferencial en `PantallaOLED`.
- Compatibilidad dual SH1106 / SSD1306 (EN_WOKWI) y tolerancia a fallos I2C.
- Ausencia total de llamadas bloqueantes a `sleep()` en el firmware.
"""

import ast
import sys
import unittest
from pathlib import Path
from unittest import mock

FIRMWARE_DIR = Path(__file__).resolve().parents[1] / "firmware"
if str(FIRMWARE_DIR) not in sys.path:
    sys.path.insert(0, str(FIRMWARE_DIR))

import config  # noqa: E402
import oled_ui  # noqa: E402
import semaforo  # noqa: E402


# =============================================================================
#  MOCKS LIVIANOS (RELOJ MICROPYTHON, PINES Y OLED)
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
        if value is not None:
            self._val = 1 if value else 0
        elif mode == semaforo._PIN_IN and pull == semaforo._PIN_PULL_UP:
            self._val = 1  # Reposo alto para pulsador activo en bajo
        else:
            self._val = 0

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


class MockOLED:
    """Driver OLED simulado que registra textos dibujados y conteo de show()."""

    def __init__(self, fallar_en_show=False):
        self.fallar_en_show = fallar_en_show
        self.show_count = 0
        self.fill_count = 0
        self.textos = []
        self.ultimo_frame = []
        self.rectangulos = []

    def fill(self, color):
        self.fill_count += 1
        if color == 0:
            self.textos = []
            self.rectangulos = []

    def fill_rect(self, x, y, w, h, color):
        self.rectangulos.append((x, y, w, h, color))

    def text(self, texto, x, y, color=1):
        self.textos.append((texto, x, y, color))

    def show(self):
        if self.fallar_en_show:
            raise OSError("Error I2C simulado")
        self.show_count += 1
        self.ultimo_frame = list(self.textos)


def verificar_invariante_luces(test_case, luces, estado):
    """Invariante vial: 1 LED por semaforo y nunca mas de 1 verde activo."""
    p_total = luces["SEM_P_ROJO"] + luces["SEM_P_AMARILLO"] + luces["SEM_P_VERDE"]
    s_total = luces["SEM_S_ROJO"] + luces["SEM_S_AMARILLO"] + luces["SEM_S_VERDE"]
    peat_total = luces["SEM_PEAT_ROJO"] + luces["SEM_PEAT_VERDE"]
    verdes = luces["SEM_P_VERDE"] + luces["SEM_S_VERDE"] + luces["SEM_PEAT_VERDE"]

    test_case.assertEqual(p_total, 1, f"Principal invalido en {estado}: {luces}")
    test_case.assertEqual(s_total, 1, f"Secundaria invalida en {estado}: {luces}")
    test_case.assertEqual(peat_total, 1, f"Peatonal invalido en {estado}: {luces}")
    test_case.assertLessEqual(verdes, 1, f"Multiples verdes en {estado}: {luces}")


# =============================================================================
#  1. PRUEBAS ESTATICAS DE CONTRATO (CERO SLEEP BLOQUEANTE)
# =============================================================================
class TestReglasEstaticas(unittest.TestCase):
    def test_cero_sleep_bloqueante_en_firmware(self):
        prohibidos = {"sleep", "sleep_ms", "sleep_us"}
        for nombre in ("semaforo.py", "oled_ui.py"):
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
#  2. PRUEBAS DE PULSADOR (ANTIRREBOTE Y DETECCION DE FLANCO)
# =============================================================================
class TestPulsador(unittest.TestCase):
    def setUp(self):
        self.reloj = RelojSimulado(1000)
        self.fabrica = FabricaPines()
        self.patcher = mock.patch.object(semaforo, "time", self.reloj)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def test_filtra_rebotes_y_confirma_flanco_a_25ms(self):
        btn = semaforo.Pulsador(config.PIN_BTN_PEATON, pin_factory=self.fabrica)
        pin = self.fabrica.pines[config.PIN_BTN_PEATON]

        # Rebote corto de 10 ms: no debe disparar
        pin.value(0)
        self.assertFalse(btn.actualizar(self.reloj.avanzar(1)))
        self.assertFalse(btn.actualizar(self.reloj.avanzar(10)))
        pin.value(1)
        self.assertFalse(btn.actualizar(self.reloj.avanzar(5)))

        # Pulsacion real sostenida >= 25 ms
        pin.value(0)
        self.assertFalse(btn.actualizar(self.reloj.avanzar(1)))
        self.assertFalse(btn.actualizar(self.reloj.avanzar(24)))  # 24 ms: aun no
        self.assertTrue(btn.actualizar(self.reloj.avanzar(1)))    # 25 ms: confirmado
        self.assertTrue(btn.presionado())

        # Mantener presionado no vuelve a disparar
        for _ in range(10):
            self.assertFalse(btn.actualizar(self.reloj.avanzar(50)))

        # Soltar estabilizado no dispara flanco descendente
        pin.value(1)
        self.assertFalse(btn.actualizar(self.reloj.avanzar(1)))
        self.assertFalse(btn.actualizar(self.reloj.avanzar(25)))
        self.assertFalse(btn.presionado())

        # Nueva pulsacion vuelve a disparar
        pin.value(0)
        self.assertFalse(btn.actualizar(self.reloj.avanzar(1)))
        self.assertTrue(btn.actualizar(self.reloj.avanzar(25)))


# =============================================================================
#  3. PRUEBAS DE CONTROLADOR DE SEMAFOROS (FSM COMPLETA)
# =============================================================================
class TestControladorSemaforo(unittest.TestCase):
    def setUp(self):
        self.depuracion_orig = config.DEPURACION
        config.DEPURACION = False
        self.addCleanup(setattr, config, "DEPURACION", self.depuracion_orig)

        self.reloj = RelojSimulado(0)
        self.fabrica = FabricaPines()
        self.patcher = mock.patch.object(semaforo, "time", self.reloj)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

        self.ctrl = semaforo.ControladorSemaforo(
            ahora=self.reloj.ticks_ms(), pin_factory=self.fabrica
        )

    def _avanzar_ms(self, duracion_ms, paso_ms=10, validar_invariante=True):
        """Avanza el reloj simulado ejecutando `ctrl.paso()` en cada paso."""
        restante = duracion_ms
        while restante > 0:
            delta = paso_ms if restante >= paso_ms else restante
            ahora = self.reloj.avanzar(delta)
            self.ctrl.paso(ahora)
            if validar_invariante:
                verificar_invariante_luces(
                    self, self.ctrl.estado_luces(), self.ctrl.estado
                )
                seg = self.ctrl.tiempo_restante_s(ahora)
                self.assertIsInstance(seg, int)
                self.assertGreaterEqual(seg, 1)
                self.assertLessEqual(seg, 99)
            restante -= delta

    def _pulsar_boton(self, gpio):
        """Simula una pulsacion fisica valida (>= 25 ms presionado y soltado)."""
        self.fabrica.fijar(gpio, 0)
        self._avanzar_ms(1, paso_ms=1)
        self._avanzar_ms(config.T_ANTIRREBOTE_MS, paso_ms=5)
        self.fabrica.fijar(gpio, 1)
        self._avanzar_ms(1, paso_ms=1)
        self._avanzar_ms(config.T_ANTIRREBOTE_MS, paso_ms=5)

    def _ir_a_estado(self, objetivo):
        """Avanza hasta entrar al estado objetivo (maximo 60 s simulados)."""
        for _ in range(6000):
            if self.ctrl.estado == objetivo:
                return
            self._avanzar_ms(10, paso_ms=10)
        self.fail(f"No se alcanzo el estado {objetivo}; actual={self.ctrl.estado}")

    def test_atributos_publicos_son_solo_lectura(self):
        with self.assertRaises(AttributeError):
            self.ctrl.estado = "VERDE1"
        with self.assertRaises(AttributeError):
            self.ctrl.peaton_solicitado = True

    def test_ciclo_completo_sin_peaton_tiempos_exactos_y_salidas(self):
        # Arranque en RESET (3 s)
        self.assertEqual(self.ctrl.estado, "RESET")
        self.assertEqual(self.ctrl.etiqueta_oled(), "tReset")
        self.assertEqual(self.ctrl.tiempo_restante_s(self.reloj.ticks_ms()), 3)
        self.assertEqual(
            self.ctrl.estado_luces(),
            {
                "SEM_P_ROJO": 1, "SEM_P_AMARILLO": 0, "SEM_P_VERDE": 0,
                "SEM_S_ROJO": 1, "SEM_S_AMARILLO": 0, "SEM_S_VERDE": 0,
                "SEM_PEAT_ROJO": 1, "SEM_PEAT_VERDE": 0,
                "LED_PEATON_SOLICITADO": 0,
            },
        )

        secuencia = [
            ("RESET", 3000, "tReset", (1, 0, 0, 1, 0, 0, 1, 0)),
            ("VERDE1", 15000, "tVerde1", (0, 0, 1, 1, 0, 0, 1, 0)),
            ("AMAR1", 4000, "tAmar1", (0, 1, 0, 1, 0, 0, 1, 0)),
            ("VERDE2", 10000, "tVerde2", (1, 0, 0, 0, 0, 1, 1, 0)),
            ("AMAR2", 3000, "tAmar2", (1, 0, 0, 0, 1, 0, 1, 0)),
        ]

        for estado, dur_ms, etiqueta, patron in secuencia:
            self.assertEqual(self.ctrl.estado, estado)
            self.assertEqual(self.ctrl.etiqueta_oled(), etiqueta)
            luces = self.ctrl.estado_luces()
            actual = tuple(luces[k] for k in semaforo._CLAVES_LEDS_TRAFICO)
            self.assertEqual(actual, patron, f"Patron incorrecto en {estado}")

            # 1 ms antes de vencer debe seguir en el mismo estado y reportar 1 s
            self._avanzar_ms(dur_ms - 1, paso_ms=10)
            self.assertEqual(self.ctrl.estado, estado)
            self.assertEqual(self.ctrl.tiempo_restante_s(self.reloj.ticks_ms()), 1)

            # Al cumplir el milisegundo exacto debe transitar
            self._avanzar_ms(1, paso_ms=1)

        # Al terminar AMAR2 sin solicitud peatonal vuelve a VERDE1
        self.assertEqual(self.ctrl.estado, "VERDE1")
        self.assertFalse(self.ctrl.peaton_solicitado)

    def test_solicitud_peatonal_en_todos_los_estados_permitidos(self):
        estados_permitidos = ("VERDE1", "AMAR1", "VERDE2", "AMAR2", "ROJO")

        for estado_disparo in estados_permitidos:
            with self.subTest(estado_disparo=estado_disparo):
                # Reinicio limpio por subtest
                self.reloj = RelojSimulado(0)
                self.fabrica = FabricaPines()
                with mock.patch.object(semaforo, "time", self.reloj):
                    self.ctrl = semaforo.ControladorSemaforo(
                        ahora=0, pin_factory=self.fabrica
                    )
                    if estado_disparo == "ROJO":
                        # Llegar a ROJO mediante una primera solicitud en VERDE1
                        self._ir_a_estado("VERDE1")
                        self._pulsar_boton(config.PIN_BTN_PEATON)
                        self._ir_a_estado("ROJO")
                        self.assertFalse(self.ctrl.peaton_solicitado)
                    else:
                        self._ir_a_estado(estado_disparo)

                    # Pulsar BTN_PEATON en el estado bajo prueba
                    self._pulsar_boton(config.PIN_BTN_PEATON)
                    self.assertTrue(self.ctrl.peaton_solicitado)
                    self.assertEqual(
                        self.ctrl.estado_luces()["LED_PEATON_SOLICITADO"], 1
                    )

                    # Esperar a que llegue a VERDE3 tras finalizar AMAR2
                    self._ir_a_estado("VERDE3")
                    self.assertEqual(self.ctrl.etiqueta_oled(), "tVerde3")
                    # Al entrar a VERDE3 el LED azul se apaga automaticamente
                    self.assertFalse(self.ctrl.peaton_solicitado)
                    luces_v3 = self.ctrl.estado_luces()
                    self.assertEqual(luces_v3["LED_PEATON_SOLICITADO"], 0)
                    self.assertEqual(luces_v3["SEM_PEAT_VERDE"], 1)
                    self.assertEqual(luces_v3["SEM_P_ROJO"], 1)
                    self.assertEqual(luces_v3["SEM_S_ROJO"], 1)

                    # VERDE3 dura exactamente 5000 ms -> ROJO (6000 ms) -> VERDE1
                    self._avanzar_ms(4999, paso_ms=10)
                    self.assertEqual(self.ctrl.estado, "VERDE3")
                    self._avanzar_ms(1, paso_ms=1)
                    self.assertEqual(self.ctrl.estado, "ROJO")
                    self.assertEqual(self.ctrl.etiqueta_oled(), "tRojo")

                    self._avanzar_ms(5999, paso_ms=10)
                    self.assertEqual(self.ctrl.estado, "ROJO")
                    self._avanzar_ms(1, paso_ms=1)
                    self.assertEqual(self.ctrl.estado, "VERDE1")

    def test_bloqueo_peatonal_en_reset_y_verde3(self):
        # 1) Durante RESET: rechazado por boton y por API directa
        self.assertEqual(self.ctrl.estado, "RESET")
        self.assertFalse(self.ctrl.solicitar_peaton())
        self._pulsar_boton(config.PIN_BTN_PEATON)
        self.assertFalse(self.ctrl.peaton_solicitado)
        self.assertEqual(self.ctrl.estado_luces()["LED_PEATON_SOLICITADO"], 0)

        # 2) Activar solicitud en VERDE1 para entrar a VERDE3
        self._ir_a_estado("VERDE1")
        self._pulsar_boton(config.PIN_BTN_PEATON)
        self._ir_a_estado("VERDE3")
        self.assertFalse(self.ctrl.peaton_solicitado)
        self.assertEqual(self.ctrl.estado_luces()["LED_PEATON_SOLICITADO"], 0)

        # Durante VERDE3: rechazado por API directa y por boton
        self.assertFalse(self.ctrl.solicitar_peaton())
        self._pulsar_boton(config.PIN_BTN_PEATON)
        self.assertFalse(self.ctrl.peaton_solicitado)
        self.assertEqual(self.ctrl.estado_luces()["LED_PEATON_SOLICITADO"], 0)

        # Al terminar el ciclo completo siguiente, NO entra a VERDE3 otra vez
        self._ir_a_estado("AMAR2")
        self._avanzar_ms(3000, paso_ms=10)
        self.assertEqual(self.ctrl.estado, "VERDE1")

    def test_boton_peaton_mantenido_durante_verde3_no_dispara_fantasma_en_rojo(self):
        self._ir_a_estado("VERDE1")
        self._pulsar_boton(config.PIN_BTN_PEATON)
        self._ir_a_estado("VERDE3")

        # Mantener hundido BTN_PEATON desde mitad de VERDE3 hasta dentro de ROJO
        self._avanzar_ms(1000, paso_ms=10)
        self.fabrica.fijar(config.PIN_BTN_PEATON, 0)
        self._avanzar_ms(4500, paso_ms=10)  # Cruza de VERDE3 a ROJO con boton hundido
        self.assertEqual(self.ctrl.estado, "ROJO")
        self.assertFalse(self.ctrl.peaton_solicitado)
        self.assertEqual(self.ctrl.estado_luces()["LED_PEATON_SOLICITADO"], 0)

        # Soltar boton tampoco dispara
        self.fabrica.fijar(config.PIN_BTN_PEATON, 1)
        self._avanzar_ms(100, paso_ms=10)
        self.assertFalse(self.ctrl.peaton_solicitado)

    def test_reset_a_mitad_de_verde2_con_solicitud_activa(self):
        self._ir_a_estado("VERDE2")
        self._pulsar_boton(config.PIN_BTN_PEATON)
        self.assertTrue(self.ctrl.peaton_solicitado)
        self.assertEqual(self.ctrl.estado_luces()["LED_PEATON_SOLICITADO"], 1)

        # Avanzar 4 s dentro de VERDE2 y pulsar BTN_RESET
        self._avanzar_ms(4000, paso_ms=10)
        self.assertEqual(self.ctrl.estado, "VERDE2")

        self._pulsar_boton(config.PIN_BTN_RESET)
        self.assertEqual(self.ctrl.estado, "RESET")
        self.assertFalse(self.ctrl.peaton_solicitado)
        luces = self.ctrl.estado_luces()
        self.assertEqual(luces["LED_PEATON_SOLICITADO"], 0)
        self.assertEqual(luces["SEM_P_ROJO"], 1)
        self.assertEqual(luces["SEM_S_ROJO"], 1)
        self.assertEqual(luces["SEM_PEAT_ROJO"], 1)

        # Debe permanecer en RESET durante los 3 s completos (restan 3000 - 26 ms de soltar)
        # Verificamos directamente llamando reiniciar() en instante exacto para medir 3000 ms
        self.ctrl.reiniciar(self.reloj.ticks_ms())
        self._avanzar_ms(2999, paso_ms=10)
        self.assertEqual(self.ctrl.estado, "RESET")
        self._avanzar_ms(1, paso_ms=1)
        self.assertEqual(self.ctrl.estado, "VERDE1")
        self.assertFalse(self.ctrl.peaton_solicitado)

    def test_invariante_seguridad_cada_milisegundo_ciclo_completo_con_peaton(self):
        # Simula 46 segundos completos a resolucion de 1 ms (46 000 ticks)
        # RESET(3) + VERDE1(15) + AMAR1(4) + VERDE2(10) + AMAR2(3) + VERDE3(5) + ROJO(6) = 46 s
        self._avanzar_ms(3500, paso_ms=1, validar_invariante=True)
        self.assertEqual(self.ctrl.estado, "VERDE1")
        self.assertTrue(self.ctrl.solicitar_peaton())
        self._avanzar_ms(42500, paso_ms=1, validar_invariante=True)
        self.assertEqual(self.ctrl.estado, "VERDE1")

    def test_overflow_ticks_ms_micropython(self):
        # Arranca 1000 ms antes del desbordamiento de 30 bits
        reloj_ovf = RelojSimulado(TICKS_PERIOD - 1000)
        fabrica = FabricaPines()
        with mock.patch.object(semaforo, "time", reloj_ovf):
            ctrl = semaforo.ControladorSemaforo(
                ahora=reloj_ovf.ticks_ms(), pin_factory=fabrica
            )
            self.assertEqual(ctrl.estado, "RESET")
            # Avanza 2999 ms cruzando TICKS_PERIOD -> 0
            for _ in range(2999):
                ctrl.paso(reloj_ovf.avanzar(1))
            self.assertEqual(ctrl.estado, "RESET")
            self.assertEqual(ctrl.tiempo_restante_s(reloj_ovf.ticks_ms()), 1)
            ctrl.paso(reloj_ovf.avanzar(1))
            self.assertEqual(ctrl.estado, "VERDE1")

    def test_apagar_todo_apaga_los_9_leds(self):
        self._ir_a_estado("VERDE1")
        self.ctrl.solicitar_peaton()
        self.ctrl.apagar_todo()
        luces = self.ctrl.estado_luces()
        self.assertEqual(len(luces), 9)
        self.assertTrue(all(v == 0 for v in luces.values()))
        self.assertFalse(self.ctrl.peaton_solicitado)


# =============================================================================
#  4. PRUEBAS DE PANTALLA OLED (REDIBUJO DIFERENCIAL, RANGO 1..99 Y DUAL DRIVER)
# =============================================================================
class TestPantallaOLED(unittest.TestCase):
    def setUp(self):
        self.depuracion_orig = config.DEPURACION
        config.DEPURACION = False
        self.addCleanup(setattr, config, "DEPURACION", self.depuracion_orig)

    def test_redibujo_diferencial_y_formato_visual(self):
        drv = MockOLED()
        pantalla = oled_ui.PantallaOLED(display=drv)
        self.assertTrue(pantalla.disponible)

        # Primer dibujado -> debe llamar show()
        self.assertTrue(pantalla.actualizar("tVerde1", 15, False, mqtt_ok=False))
        self.assertEqual(drv.show_count, 1)
        lineas = [t[0] for t in drv.ultimo_frame]
        self.assertIn("CIUDAD  MQTT:OFF", lineas)
        self.assertIn("tVerde1", lineas)
        self.assertIn("15 Seg", lineas)
        self.assertIn("PEATON: ---", lineas)
        for texto in lineas:
            self.assertLessEqual(len(texto), 16)

        # Repetir mismos datos -> NO debe llamar show()
        self.assertFalse(pantalla.actualizar("tVerde1", 15, False, mqtt_ok=False))
        self.assertEqual(drv.show_count, 1)

        # Cambio de segundo -> redibuja
        self.assertTrue(pantalla.actualizar("tVerde1", 14, False, mqtt_ok=False))
        self.assertEqual(drv.show_count, 2)

        # Cambio de solicitud peatonal -> redibuja
        self.assertTrue(pantalla.actualizar("tVerde1", 14, True, mqtt_ok=False))
        self.assertEqual(drv.show_count, 3)
        self.assertIn("PEATON: SOLIC.", [t[0] for t in drv.ultimo_frame])

        # Cambio de MQTT -> redibuja
        self.assertTrue(pantalla.actualizar("tVerde1", 14, True, mqtt_ok=True))
        self.assertEqual(drv.show_count, 4)
        self.assertIn("CIUDAD   MQTT:OK", [t[0] for t in drv.ultimo_frame])

        # Cambio de alerta de gas -> redibuja con indicador !GAS! <= 16 chars
        self.assertTrue(
            pantalla.actualizar("tVerde1", 14, True, mqtt_ok=True, alerta_gas=True)
        )
        self.assertEqual(drv.show_count, 5)
        lineas_gas = [t[0] for t in drv.ultimo_frame]
        self.assertTrue(any("!GAS!" in l for l in lineas_gas))
        for texto in lineas_gas:
            self.assertLessEqual(len(texto), 16)

    def test_rango_decimal_estricto_1_a_99_nunca_cero(self):
        drv = MockOLED()
        pantalla = oled_ui.PantallaOLED(display=drv)

        # 0 y negativos se acotan a 1 (nunca "0 Seg")
        self.assertTrue(pantalla.actualizar("tReset", 0, False))
        lineas = [t[0] for t in drv.ultimo_frame]
        self.assertIn("1 Seg", lineas)
        self.assertNotIn("0 Seg", lineas)

        # -5 tambien se normaliza a 1 -> mismo estado que 0 -> no redibuja
        self.assertFalse(pantalla.actualizar("tReset", -5, False))
        self.assertEqual(drv.show_count, 1)

        # >99 se acota a 99
        self.assertTrue(pantalla.actualizar("tReset", 150, False))
        self.assertIn("99 Seg", [t[0] for t in drv.ultimo_frame])
        self.assertEqual(drv.show_count, 2)

    def test_limpiar_y_mostrar_mensaje_invalidan_cache(self):
        drv = MockOLED()
        pantalla = oled_ui.PantallaOLED(display=drv)

        self.assertTrue(pantalla.actualizar("tVerde1", 10, False))
        self.assertEqual(drv.show_count, 1)

        pantalla.mostrar_mensaje("INICIANDO", "CIUDAD TMV")
        self.assertEqual(drv.show_count, 2)
        self.assertIn("INICIANDO", [t[0] for t in drv.ultimo_frame])
        self.assertIn("CIUDAD TMV", [t[0] for t in drv.ultimo_frame])

        # Mismos valores anteriores ahora SI deben redibujar
        self.assertTrue(pantalla.actualizar("tVerde1", 10, False))
        self.assertEqual(drv.show_count, 3)

        pantalla.limpiar()
        self.assertEqual(drv.show_count, 4)
        self.assertTrue(pantalla.actualizar("tVerde1", 10, False))
        self.assertEqual(drv.show_count, 5)

    def test_tolerancia_a_fallos_i2c_en_arranque_y_ejecucion(self):
        # 1) OSError en arranque: no lanza excepcion y disponible=False
        def driver_con_fallo(*args, **kwargs):
            raise OSError("Bus I2C sin respuesta")

        with mock.patch.object(oled_ui, "OLED_I2C", driver_con_fallo):
            pantalla = oled_ui.PantallaOLED(i2c=object())
            self.assertFalse(pantalla.disponible)
            self.assertIsNone(pantalla.oled)
            self.assertFalse(pantalla.actualizar("tReset", 3, False))
            pantalla.mostrar_mensaje("PRUEBA")
            pantalla.limpiar()

        # 2) OSError transitorio durante show(): absorbido sin caer
        drv_roto = MockOLED(fallar_en_show=True)
        pantalla2 = oled_ui.PantallaOLED(display=drv_roto)
        self.assertFalse(pantalla2.actualizar("tVerde1", 15, False))
        pantalla2.mostrar_mensaje("PRUEBA")
        pantalla2.limpiar()

    def test_compatibilidad_dual_sh1106_y_ssd1306(self):
        llamadas = []

        def fake_driver(*args, **kwargs):
            llamadas.append((args, kwargs))
            return MockOLED()

        bus_mock = object()

        # Modo fisico SH1106 (EN_WOKWI=False) pasa rotate=rotacion
        with mock.patch.object(oled_ui, "OLED_I2C", fake_driver), \
             mock.patch.object(oled_ui, "EN_WOKWI", False):
            p_fisico = oled_ui.PantallaOLED(i2c=bus_mock, rotacion=180)
            self.assertTrue(p_fisico.disponible)
            self.assertFalse(p_fisico.en_wokwi)
            self.assertEqual(llamadas[-1], ((128, 64, bus_mock), {"rotate": 180}))

        # Modo Wokwi SSD1306 (EN_WOKWI=True) NO pasa rotate=
        with mock.patch.object(oled_ui, "OLED_I2C", fake_driver), \
             mock.patch.object(oled_ui, "EN_WOKWI", True):
            p_wokwi = oled_ui.PantallaOLED(i2c=bus_mock, rotacion=180)
            self.assertTrue(p_wokwi.disponible)
            self.assertTrue(p_wokwi.en_wokwi)
            self.assertEqual(llamadas[-1], ((128, 64, bus_mock), {}))


if __name__ == "__main__":
    unittest.main()
