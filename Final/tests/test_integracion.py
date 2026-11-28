#!/usr/bin/env python3
"""Suite de pruebas de integracion deterministicas para la Sesion 4.

Valida sin requerir ESP32 fisico ni red real:
- Ausencia total de `wait_msg()` en todo el firmware propio y cero `sleep()`
  en `mqtt_manager.py` (y sin `sleep()` largos en `main.py`).
- Credenciales automaticas `Wokwi-GUEST` cuando `EN_WOKWI` es True.
- GestorMQTT: FSM no bloqueante (WIFI_DESCONECTADO -> WIFI_CONECTANDO ->
  MQTT_CONECTANDO -> CONECTADO), timeout WiFi, backoff, rotacion a broker de
  respaldo, keepalive ping, manejo de OSError, payloads corruptos y overflow.
- Integracion completa (`main.SistemaCiudadInteligente` y `main.ejecutar`):
  * Semaforo, OLED, alumbrado y alarma local operan intactos con WiFi/MQTT caidos.
  * Comandos MQTT (`alumbrado/modo/set`, `alumbrado/cmd`, `alarma/cmd`) sin
    publicacion reentrante dentro del callback y con eco retenido inmediato.
  * Pico de gas > 90% dispara publicacion prioritaria en la misma iteracion
    sin esperar los 1500 ms de telemetria periodica.
  * Payloads malformados/corruptos nunca tumban el bucle principal.
  * Reconexion tras caida del broker republica todos los estados vigentes.
  * Apagado seguro garantizado en bloque `finally:` de `ejecutar()`.
"""

import ast
import errno
import struct
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

FIRMWARE_DIR = Path(__file__).resolve().parents[1] / "firmware"
if str(FIRMWARE_DIR) not in sys.path:
    sys.path.insert(0, str(FIRMWARE_DIR))

import alumbrado  # noqa: E402
import ambiental  # noqa: E402
import config  # noqa: E402
import main as app_main  # noqa: E402
import mqtt_manager  # noqa: E402
import oled_ui  # noqa: E402
import semaforo  # noqa: E402
import umqtt_simple  # noqa: E402


# =============================================================================
#  MOCKS LIVIANOS (RELOJ, HARDWARE, DISPLAY, WIFI Y BROKER MQTT)
# =============================================================================
TICKS_PERIOD = 1 << 30
TICKS_MASK = TICKS_PERIOD - 1
TICKS_HALF = TICKS_PERIOD // 2


class RelojSimulado:
    """Reloj deterministico compatible con utime.ticks_ms(), ticks_diff() y sleep_ms()."""

    def __init__(self, inicio_ms=0):
        self._ahora = inicio_ms & TICKS_MASK
        self.sleeps_ms = []

    def ticks_ms(self):
        return self._ahora

    @staticmethod
    def ticks_diff(a, b):
        return ((a - b + TICKS_HALF) & TICKS_MASK) - TICKS_HALF

    def sleep_ms(self, ms):
        self.sleeps_ms.append(ms)
        self.avanzar(ms)

    def avanzar(self, delta_ms):
        self._ahora = (self._ahora + delta_ms) & TICKS_MASK
        return self._ahora


class MockPin:
    """Pin simulado compatible con machine.Pin."""

    def __init__(self, gpio, mode, pull=None, value=None):
        self.gpio = gpio
        self.mode = mode
        self.pull = pull
        if value is not None:
            self._val = 1 if value else 0
        elif pull is not None:
            self._val = 1  # Pull-up reposo en 1
        else:
            self._val = 0

    def value(self, nuevo=None):
        if nuevo is None:
            return self._val
        self._val = 1 if nuevo else 0
        return self._val


class FabricaPines:
    """Registra todos los MockPin creados por numero de GPIO."""

    def __init__(self):
        self.pines = {}

    def __call__(self, gpio, mode, pull=None, value=None):
        pin = MockPin(gpio, mode, pull=pull, value=value)
        self.pines[gpio] = pin
        return pin

    def fijar(self, gpio, valor):
        self.pines[gpio].value(valor)


class MockADC:
    """ADC1 simulado compatible con read_u16()."""

    def __init__(self, valor_inicial=0):
        self.valor = valor_inicial

    def read_u16(self):
        return self.valor


class MockDisplay:
    """Display OLED simulado compatible con SH1106/SSD1306."""

    def __init__(self):
        self.show_count = 0
        self.textos = []
        self.ultimo_frame = []

    def fill(self, color):
        if color == 0:
            self.textos = []

    def fill_rect(self, x, y, w, h, color):
        pass

    def text(self, texto, x, y, color=1):
        self.textos.append((texto, x, y, color))

    def show(self):
        self.show_count += 1
        self.ultimo_frame = list(self.textos)


class MockSocket:
    """Socket simulado para verificar timeouts y cierres limpios."""

    def __init__(self):
        self.timeouts = []
        self.cerrado = False

    def settimeout(self, t):
        self.timeouts.append(t)

    def close(self):
        self.cerrado = True


class MockWLAN:
    """Interfaz WiFi STA simulada (no bloqueante)."""

    def __init__(self, conectado=False, fallar_connect=False):
        self.activo = False
        self._conectado = conectado
        self.fallar_connect = fallar_connect
        self.fallar_isconnected = False
        self.intentos_connect = []
        self.desconexiones = 0

    def active(self, estado=None):
        if estado is not None:
            self.activo = bool(estado)
        return self.activo

    def isconnected(self):
        if self.fallar_isconnected:
            raise OSError("Error leyendo estado WiFi")
        return self._conectado

    def connect(self, ssid, password):
        self.intentos_connect.append((ssid, password))
        if self.fallar_connect:
            raise OSError("Error WiFi simulado")

    def disconnect(self):
        self.desconexiones += 1
        self._conectado = False

    def ifconfig(self):
        return ("192.168.1.50", "255.255.255.0", "192.168.1.1", "8.8.8.8")

    def fijar_conectado(self, estado):
        self._conectado = bool(estado)


class MockMQTTClient:
    """Cliente MQTT simulado con cola de entrada y verificacion de reentrada."""

    def __init__(self, client_id, server, port=1883, keepalive=0, controlador=None):
        self.client_id = client_id
        self.server = server
        self.port = port
        self.keepalive = keepalive
        self._ctrl = controlador
        self.cb = None
        self.sock = MockSocket()
        self.conectado = False
        self.suscripciones = []
        self.publicaciones = []
        self.pings = 0
        self.check_msgs = 0
        self.desconectado = False
        self.en_callback = False
        self.publico_reentrante = False
        self.timeout_connect = None

    def set_callback(self, f):
        self.cb = f

    def connect(self, clean_session=True, timeout=None):
        self.timeout_connect = timeout
        if self._ctrl is not None and self._ctrl.debe_fallar_connect(self.server):
            raise OSError("Broker inaccesible: {}".format(self.server))
        self.conectado = True

    def subscribe(self, topic, qos=0):
        if self._ctrl is not None and self._ctrl.fallar_subscribe:
            raise OSError("Error en subscribe")
        self.suscripciones.append(topic)

    def publish(self, topic, msg, retain=False, qos=0):
        if self.en_callback:
            self.publico_reentrante = True
        if self._ctrl is not None and self._ctrl.fallar_publish:
            raise OSError("Error en publish")
        registro = (topic, msg, retain)
        self.publicaciones.append(registro)
        if self._ctrl is not None:
            self._ctrl.publicaciones_globales.append(registro)

    def check_msg(self):
        self.check_msgs += 1
        if self._ctrl is not None and self._ctrl.fallar_check_msg:
            raise OSError("Conexion perdida en check_msg")
        if self._ctrl is not None and self._ctrl.cola_entrada:
            topic, msg = self._ctrl.cola_entrada.pop(0)
            if self.cb is not None:
                self.en_callback = True
                try:
                    self.cb(topic, msg)
                finally:
                    self.en_callback = False
            return 0x30
        return None

    def ping(self):
        if self._ctrl is not None and self._ctrl.fallar_ping:
            raise OSError("Error en ping")
        self.pings += 1

    def disconnect(self):
        self.desconectado = True
        self.conectado = False
        self.sock.close()


class ControladorBrokerMock:
    """Fabrica e inspector centralizado de instancias MockMQTTClient."""

    def __init__(self):
        self.clientes = []
        self.cola_entrada = []
        self.publicaciones_globales = []
        self.brokers_caidos = set()
        self.fallar_todo_connect = False
        self.fallar_subscribe = False
        self.fallar_publish = False
        self.fallar_check_msg = False
        self.fallar_ping = False

    def __call__(self, client_id, server, port=1883, keepalive=0):
        cli = MockMQTTClient(
            client_id, server, port=port, keepalive=keepalive, controlador=self
        )
        self.clientes.append(cli)
        return cli

    def debe_fallar_connect(self, server):
        return self.fallar_todo_connect or (server in self.brokers_caidos)

    def inyectar_mensaje(self, topic, msg):
        self.cola_entrada.append((topic, msg))

    @property
    def ultimo_cliente(self):
        return self.clientes[-1] if self.clientes else None


def pct_a_u16(pct):
    return int(round(config.MQ9_ADC_MIN + (pct / 100.0) * (config.MQ9_ADC_MAX - config.MQ9_ADC_MIN)))


# =============================================================================
#  1. PRUEBAS ESTATICAS DE CONTRATO (CERO wait_msg, CERO sleep LARGO)
# =============================================================================
class TestReglasEstaticasSesion4(unittest.TestCase):
    def test_cero_wait_msg_en_todo_el_firmware_propio(self):
        archivos_propios = (
            "config.py",
            "semaforo.py",
            "oled_ui.py",
            "alumbrado.py",
            "ambiental.py",
            "mqtt_manager.py",
            "main.py",
        )
        for nombre in archivos_propios:
            ruta = FIRMWARE_DIR / nombre
            arbol = ast.parse(ruta.read_text(encoding="utf-8"), filename=str(ruta))
            for nodo in ast.walk(arbol):
                if isinstance(nodo, ast.Call):
                    if isinstance(nodo.func, ast.Name):
                        self.assertNotEqual(
                            nodo.func.id,
                            "wait_msg",
                            f"{nombre} invoca wait_msg() (prohibido)",
                        )
                    elif isinstance(nodo.func, ast.Attribute):
                        self.assertNotEqual(
                            nodo.func.attr,
                            "wait_msg",
                            f"{nombre} invoca .wait_msg() (prohibido)",
                        )

    def test_cero_sleep_bloqueante_en_mqtt_manager(self):
        prohibidos = {"sleep", "sleep_ms", "sleep_us"}
        ruta = FIRMWARE_DIR / "mqtt_manager.py"
        arbol = ast.parse(ruta.read_text(encoding="utf-8"), filename=str(ruta))
        for nodo in ast.walk(arbol):
            if isinstance(nodo, ast.Call):
                if isinstance(nodo.func, ast.Name):
                    self.assertNotIn(nodo.func.id, prohibidos)
                elif isinstance(nodo.func, ast.Attribute):
                    self.assertNotIn(nodo.func.attr, prohibidos)

    def test_main_solo_usa_pausa_cooperativa_minima(self):
        # Verifica que main.py no tenga llamadas directas a sleep(N) con literales >= 1
        ruta = FIRMWARE_DIR / "main.py"
        arbol = ast.parse(ruta.read_text(encoding="utf-8"), filename=str(ruta))
        for nodo in ast.walk(arbol):
            if isinstance(nodo, ast.Call):
                nombre_fn = None
                if isinstance(nodo.func, ast.Name):
                    nombre_fn = nodo.func.id
                elif isinstance(nodo.func, ast.Attribute):
                    nombre_fn = nodo.func.attr
                if nombre_fn in ("sleep", "sleep_ms", "sleep_us"):
                    if nodo.args and isinstance(nodo.args[0], ast.Constant):
                        valor = nodo.args[0].value
                        if nombre_fn == "sleep":
                            self.assertLess(valor, 0.1)
                        elif nombre_fn == "sleep_ms":
                            self.assertLessEqual(valor, config.T_CICLO_MAIN_MS)


# =============================================================================
#  2. PRUEBAS DE CREDENCIALES AUTOMATICAS WOKWI vs HARDWARE FISICO
# =============================================================================
class TestCredencialesWokwi(unittest.TestCase):
    def test_en_wokwi_true_usa_wokwi_guest_automaticamente(self):
        fake_secrets = types.SimpleNamespace(
            WIFI_SSID="RedLaboratorio",
            WIFI_PASSWORD="ClaveSecreta123",
            WOKWI_SSID="Wokwi-GUEST",
            WOKWI_PASSWORD="",
        )
        ssid, pwd = app_main.obtener_credenciales_wifi(
            en_wokwi=True, secrets_mod=fake_secrets
        )
        self.assertEqual(ssid, "Wokwi-GUEST")
        self.assertEqual(pwd, "")

    def test_en_wokwi_false_usa_credenciales_de_secrets(self):
        fake_secrets = types.SimpleNamespace(
            WIFI_SSID="RedLaboratorio",
            WIFI_PASSWORD="ClaveSecreta123",
            WOKWI_SSID="Wokwi-GUEST",
            WOKWI_PASSWORD="",
        )
        ssid, pwd = app_main.obtener_credenciales_wifi(
            en_wokwi=False, secrets_mod=fake_secrets
        )
        self.assertEqual(ssid, "RedLaboratorio")
        self.assertEqual(pwd, "ClaveSecreta123")

    def test_en_wokwi_lee_config_dinamicamente_sin_secrets(self):
        orig = config.EN_WOKWI
        config.EN_WOKWI = True
        self.addCleanup(setattr, config, "EN_WOKWI", orig)
        with mock.patch.dict(sys.modules, {"secrets": None}):
            ssid, pwd = app_main.obtener_credenciales_wifi()
        self.assertEqual(ssid, "Wokwi-GUEST")
        self.assertEqual(pwd, "")

    def test_modulo_secrets_stdlib_sin_credenciales_no_crashea(self):
        fake_stdlib_secrets = types.SimpleNamespace(token_hex=lambda n: "00" * n)
        ssid_w, pwd_w = app_main.obtener_credenciales_wifi(
            en_wokwi=True, secrets_mod=fake_stdlib_secrets
        )
        self.assertEqual((ssid_w, pwd_w), ("Wokwi-GUEST", ""))

        ssid_f, pwd_f = app_main.obtener_credenciales_wifi(
            en_wokwi=False, secrets_mod=fake_stdlib_secrets
        )
        self.assertEqual((ssid_f, pwd_f), ("", ""))


# =============================================================================
#  3. PRUEBAS UNITARIAS DE GestorMQTT (FSM NO BLOQUEANTE Y RESILIENCIA)
# =============================================================================
class TestGestorMQTT(unittest.TestCase):
    def setUp(self):
        self.dep_orig = config.DEPURACION
        config.DEPURACION = False
        self.addCleanup(setattr, config, "DEPURACION", self.dep_orig)

        self.reloj = RelojSimulado(0)
        self.patch_time = mock.patch.object(mqtt_manager, "time", self.reloj)
        self.patch_time.start()
        self.addCleanup(self.patch_time.stop)

    def test_client_id_derivado_de_machine_unique_id(self):
        fake_machine = types.SimpleNamespace(unique_id=lambda: b"\xde\xad\xbe\xef")
        with mock.patch.object(mqtt_manager, "machine", fake_machine):
            gestor = mqtt_manager.GestorMQTT("Red", "Clave")
        self.assertEqual(gestor.client_id, "tmv-esp32-deadbeef")

    def test_fsm_conexion_wifi_timeout_backoff_y_broker_respaldo(self):
        wlan = MockWLAN(conectado=False)
        broker = ControladorBrokerMock()
        broker.brokers_caidos.add(config.MQTT_BROKER_PRIMARIO)

        gestor = mqtt_manager.GestorMQTT(
            ssid="MiRed",
            password="Clave",
            wlan=wlan,
            client_factory=broker,
            client_id="tmv-esp32-test01",
        )

        # Paso 0: inicia conexion WiFi
        gestor.paso(self.reloj.ticks_ms())
        self.assertEqual(gestor.estado, mqtt_manager.ESTADO_WIFI_CONECTANDO)
        self.assertEqual(len(wlan.intentos_connect), 1)
        self.assertEqual(wlan.intentos_connect[0], ("MiRed", "Clave"))

        # Antes de 10 s sigue esperando sin bloquear
        gestor.paso(self.reloj.avanzar(config.T_TIMEOUT_WIFI_MS - 1))
        self.assertEqual(gestor.estado, mqtt_manager.ESTADO_WIFI_CONECTANDO)

        # Al alcanzar 10 s expira timeout WiFi -> vuelve a WIFI_DESCONECTADO con backoff
        gestor.paso(self.reloj.avanzar(1))
        self.assertEqual(gestor.estado, mqtt_manager.ESTADO_WIFI_DESCONECTADO)
        self.assertEqual(wlan.desconexiones, 1)

        # Durante backoff (5 s) no reintenta
        gestor.paso(self.reloj.avanzar(config.T_REINTENTO_RED_MS - 1))
        self.assertEqual(len(wlan.intentos_connect), 1)

        # Al vencer backoff reintenta WiFi
        gestor.paso(self.reloj.avanzar(1))
        self.assertEqual(gestor.estado, mqtt_manager.ESTADO_WIFI_CONECTANDO)
        self.assertEqual(len(wlan.intentos_connect), 2)

        # WiFi logra asociarse
        wlan.fijar_conectado(True)
        gestor.paso(self.reloj.avanzar(500))
        self.assertEqual(gestor.estado, mqtt_manager.ESTADO_MQTT_CONECTANDO)

        # Primer intento MQTT: broker primario caido -> falla y programa backoff + rotacion
        gestor.paso(self.reloj.avanzar(10))
        self.assertFalse(gestor.conectado)
        self.assertEqual(gestor.estado, mqtt_manager.ESTADO_MQTT_CONECTANDO)
        self.assertEqual(broker.clientes[0].server, config.MQTT_BROKER_PRIMARIO)
        self.assertEqual(broker.clientes[0].timeout_connect, config.T_SOCKET_TIMEOUT_S)

        # Tras backoff de 5 s conecta al broker de respaldo (broker.hivemq.com)
        gestor.paso(self.reloj.avanzar(config.T_REINTENTO_RED_MS))
        self.assertTrue(gestor.conectado)
        self.assertEqual(gestor.estado, mqtt_manager.ESTADO_CONECTADO)
        self.assertEqual(gestor.broker_actual, config.MQTT_BROKER_RESPALDO)
        self.assertTrue(gestor.consumir_recien_conectado())
        self.assertFalse(gestor.consumir_recien_conectado())

        # Suscripcion exacta a los 3 topicos de comando
        subs_esperadas = [t.encode("utf-8") for t in config.TOPICOS_SUSCRIPCION]
        self.assertEqual(broker.ultimo_cliente.suscripciones, subs_esperadas)
        self.assertEqual(broker.ultimo_cliente.keepalive, config.MQTT_KEEPALIVE_S)

    def test_keepalive_ping_y_manejo_oserror_en_publicar_y_ping(self):
        wlan = MockWLAN(conectado=True)
        broker = ControladorBrokerMock()
        gestor = mqtt_manager.GestorMQTT(
            "Wokwi-GUEST", "", wlan=wlan, client_factory=broker, client_id="tmv-esp32-ping"
        )
        gestor.paso(self.reloj.ticks_ms())  # WIFI_DESCONECTADO -> MQTT_CONECTANDO
        gestor.paso(self.reloj.avanzar(10))  # MQTT_CONECTANDO -> CONECTADO
        self.assertTrue(gestor.conectado)

        # Antes de 20 s no envia ping
        gestor.paso(self.reloj.avanzar(config.T_KEEPALIVE_PING_MS - 1))
        self.assertEqual(broker.ultimo_cliente.pings, 0)

        # A los 20 s envia ping
        gestor.paso(self.reloj.avanzar(1))
        self.assertEqual(broker.ultimo_cliente.pings, 1)

        # Publicacion con subtopico relativo y con topico completo
        self.assertTrue(gestor.publicar("gas/porcentaje", 42, retain=False))
        self.assertTrue(gestor.publicar(config.TOPIC_ALUMBRADO_MODO, "AUTO", retain=True))
        self.assertEqual(
            broker.ultimo_cliente.publicaciones,
            [
                (config.TOPIC_GAS_PORCENTAJE.encode("utf-8"), b"42", False),
                (config.TOPIC_ALUMBRADO_MODO.encode("utf-8"), b"AUTO", True),
            ],
        )

        # Error OSError en publish desconecta sin lanzar excepcion
        broker.fallar_publish = True
        self.assertFalse(gestor.publicar(config.TOPIC_GAS_PORCENTAJE, 55))
        self.assertFalse(gestor.conectado)
        self.assertEqual(gestor.estado, mqtt_manager.ESTADO_MQTT_CONECTANDO)

        # Publicar estando desconectado retorna False
        self.assertFalse(gestor.publicar(config.TOPIC_GAS_PORCENTAJE, 60))

        # Reconectar y probar OSError en ping()
        broker.fallar_publish = False
        gestor.paso(self.reloj.avanzar(config.T_REINTENTO_RED_MS))
        self.assertTrue(gestor.conectado)
        broker.fallar_ping = True
        gestor.paso(self.reloj.avanzar(config.T_KEEPALIVE_PING_MS))
        self.assertFalse(gestor.conectado)
        self.assertEqual(gestor.estado, mqtt_manager.ESTADO_MQTT_CONECTANDO)

        # Reconectar y probar caida de WiFi estando CONECTADO
        broker.fallar_ping = False
        gestor.paso(self.reloj.avanzar(config.T_REINTENTO_RED_MS))
        self.assertTrue(gestor.conectado)
        wlan.fijar_conectado(False)
        gestor.paso(self.reloj.avanzar(10))
        self.assertFalse(gestor.conectado)
        self.assertEqual(gestor.estado, mqtt_manager.ESTADO_WIFI_DESCONECTADO)

    def test_overflow_ticks_ms_en_backoff_y_ping(self):
        reloj_ovf = RelojSimulado(TICKS_PERIOD - 100)
        wlan = MockWLAN(conectado=True)
        broker = ControladorBrokerMock()
        broker.fallar_todo_connect = True

        with mock.patch.object(mqtt_manager, "time", reloj_ovf):
            gestor = mqtt_manager.GestorMQTT(
                "Wokwi-GUEST", "", wlan=wlan, client_factory=broker, client_id="tmv-esp32-ovf"
            )
            gestor.paso(reloj_ovf.ticks_ms())
            gestor.paso(reloj_ovf.avanzar(10))  # Falla connect cerca de overflow
            self.assertFalse(gestor.conectado)

            # Cruza overflow de 30 bits y cumple backoff de 5000 ms
            broker.fallar_todo_connect = False
            gestor.paso(reloj_ovf.avanzar(config.T_REINTENTO_RED_MS))
            self.assertTrue(gestor.conectado)

            # Ping tambien funciona cruzando overflow
            gestor.paso(reloj_ovf.avanzar(config.T_KEEPALIVE_PING_MS))
            self.assertEqual(broker.ultimo_cliente.pings, 1)

    def test_publicar_topico_bytes_y_rechazo_de_topicos_invalidos(self):
        wlan = MockWLAN(conectado=True)
        broker = ControladorBrokerMock()
        gestor = mqtt_manager.GestorMQTT(
            "Wokwi-GUEST", "", wlan=wlan, client_factory=broker, client_id="tmv-esp32-top"
        )
        gestor.paso(self.reloj.ticks_ms())
        gestor.paso(self.reloj.avanzar(10))
        self.assertTrue(gestor.conectado)

        # Topico en bytes relativo y completo se normalizan sin prefijo b'...'
        self.assertTrue(gestor.publicar(b"gas/porcentaje", 75, retain=False))
        self.assertTrue(
            gestor.publicar(config.TOPIC_ALARMA_ESTADO.encode("utf-8"), b"ON", retain=True)
        )
        self.assertEqual(
            broker.ultimo_cliente.publicaciones,
            [
                (config.TOPIC_GAS_PORCENTAJE.encode("utf-8"), b"75", False),
                (config.TOPIC_ALARMA_ESTADO.encode("utf-8"), b"ON", True),
            ],
        )

        # Topicos vacios, espacios, None o bytes invalidos se rechazan sin desconectar
        self.assertFalse(gestor.publicar("", "ON"))
        self.assertFalse(gestor.publicar("   ", "ON"))
        self.assertFalse(gestor.publicar("/", "ON"))
        self.assertFalse(gestor.publicar(None, "ON"))
        self.assertFalse(gestor.publicar(b"\xff\xfe", "ON"))
        self.assertTrue(gestor.conectado)
        self.assertEqual(len(broker.ultimo_cliente.publicaciones), 2)

    def test_eagain_en_check_msg_no_desconecta_y_desconectar_sin_socket_no_falla(self):
        wlan = MockWLAN(conectado=True)
        broker = ControladorBrokerMock()
        gestor = mqtt_manager.GestorMQTT(
            "Wokwi-GUEST", "", wlan=wlan, client_factory=broker, client_id="tmv-esp32-eagain"
        )
        gestor.paso(self.reloj.ticks_ms())
        gestor.paso(self.reloj.avanzar(10))
        self.assertTrue(gestor.conectado)

        # EAGAIN / EWOULDBLOCK en lectura no bloqueante debe mantener la sesion viva
        cli = broker.ultimo_cliente
        cli.check_msg = mock.Mock(side_effect=OSError(errno.EAGAIN, "EAGAIN"))
        gestor.paso(self.reloj.avanzar(10))
        self.assertTrue(gestor.conectado)

        # desconectar() aplica timeout al socket antes de disconnect() y tolera sock=None
        gestor.desconectar()
        self.assertFalse(gestor.conectado)
        self.assertEqual(cli.sock.timeouts[-1], config.T_SOCKET_TIMEOUT_S)

        # Simular umqtt_simple.MQTTClient con sock=None al desconectar
        class ClienteSinSock(umqtt_simple.MQTTClient):
            def connect(self, clean_session=True, timeout=None):
                self.sock = None

            def subscribe(self, topic, qos=0):
                pass

        gestor2 = mqtt_manager.GestorMQTT(
            "Wokwi-GUEST", "", wlan=wlan, client_factory=ClienteSinSock, client_id="tmv-nosock"
        )
        gestor2.paso(self.reloj.avanzar(10))
        gestor2.paso(self.reloj.avanzar(10))
        self.assertTrue(gestor2.conectado)
        gestor2.desconectar()  # No debe lanzar AttributeError
        self.assertFalse(gestor2.conectado)

    def test_connect_typeerror_interno_no_reintenta_sin_timeout_y_brokers_vacios(self):
        wlan = MockWLAN(conectado=True)
        llamadas_timeout = []

        class ClienteTypeErrorInterno:
            def __init__(self, cid, srv, port=1883, keepalive=0):
                self.sock = None

            def set_callback(self, cb):
                pass

            def connect(self, clean_session=True, timeout=None):
                llamadas_timeout.append(timeout)
                self.sock = MockSocket()
                raise TypeError("error interno de trama")

        gestor = mqtt_manager.GestorMQTT(
            "Wokwi-GUEST",
            "",
            wlan=wlan,
            client_factory=ClienteTypeErrorInterno,
            client_id="tmv-te",
        )
        gestor.paso(self.reloj.ticks_ms())
        gestor.paso(self.reloj.avanzar(10))
        self.assertFalse(gestor.conectado)
        # Solo debe haber intentado una vez con timeout=3, nunca con timeout=None
        self.assertEqual(llamadas_timeout, [config.T_SOCKET_TIMEOUT_S])

        # Cliente legado sin argumento `timeout` si debe usar fallback seguro + settimeout
        llamadas_legado = []

        class ClienteLegado:
            def __init__(self, cid, srv, port=1883, keepalive=0):
                self.sock = None

            def set_callback(self, cb):
                pass

            def connect(self, clean_session=True):
                llamadas_legado.append(clean_session)
                self.sock = MockSocket()

            def subscribe(self, topic, qos=0):
                pass

        gestor_leg = mqtt_manager.GestorMQTT(
            "Wokwi-GUEST", "", wlan=wlan, client_factory=ClienteLegado, client_id="tmv-leg"
        )
        gestor_leg.paso(self.reloj.avanzar(10))
        gestor_leg.paso(self.reloj.avanzar(10))
        self.assertTrue(gestor_leg.conectado)
        self.assertEqual(llamadas_legado, [True])

        # Brokers vacios no crashean ni bloquean
        gestor_vacio = mqtt_manager.GestorMQTT(
            "Wokwi-GUEST", "", broker_primario="", broker_respaldo="", wlan=wlan
        )
        gestor_vacio.paso(self.reloj.avanzar(10))
        gestor_vacio.paso(self.reloj.avanzar(10))
        self.assertFalse(gestor_vacio.conectado)

    def test_integracion_real_con_umqtt_simple_y_rafaga_en_mismo_paquete_tcp(self):
        class FakeMicroPythonSocket:
            def __init__(self, rx_chunks):
                self.rx = bytearray()
                self.rx_chunks = list(rx_chunks)
                self.tx = bytearray()
                self.timeout = None
                self.blocking = True
                self.closed = False

            def settimeout(self, t):
                self.timeout = t
                self.blocking = t is None

            def setblocking(self, flag):
                self.blocking = bool(flag)
                self.timeout = None if flag else 0

            def connect(self, addr):
                pass

            def write(self, data, length=None):
                if isinstance(data, str):
                    data = data.encode("utf-8")
                if length is not None:
                    data = data[:length]
                self.tx.extend(data)
                return len(data)

            def read(self, n):
                if not self.rx and self.rx_chunks:
                    nxt = self.rx_chunks.pop(0)
                    if nxt is None:
                        return None
                    if nxt == b"":
                        return b""
                    self.rx.extend(nxt)
                if not self.rx:
                    return None if not self.blocking else b""
                out = bytes(self.rx[:n])
                del self.rx[:n]
                return out

            def close(self):
                self.closed = True

        def armar_publish(topico, payload):
            t_b = topico.encode("utf-8")
            m_b = payload.encode("utf-8")
            cuerpo = struct.pack("!H", len(t_b)) + t_b + m_b
            return bytes([0x30, len(cuerpo)]) + cuerpo

        rx_tramas = [
            b"\x20\x02\x00\x00",  # CONNACK aceptado
            b"\x90\x03\x00\x01\x00",  # SUBACK pid=1
            b"\x90\x03\x00\x02\x00",  # SUBACK pid=2
            b"\x90\x03\x00\x03\x00",  # SUBACK pid=3
            # Dos comandos concatenados en el mismo segmento TCP
            armar_publish(config.TOPIC_ALUMBRADO_MODO_SET, "MANUAL")
            + armar_publish(config.TOPIC_ALUMBRADO_CMD, "ON"),
            None,  # Sin mas datos por ahora
            b"\xd0\x00",  # PINGRESP
            b"",  # EOF del broker
        ]
        fake_sock = FakeMicroPythonSocket(rx_tramas)
        wlan = MockWLAN(conectado=True)
        eventos = []

        with (
            mock.patch.object(umqtt_simple.socket, "socket", return_value=fake_sock),
            mock.patch.object(
                umqtt_simple.socket,
                "getaddrinfo",
                return_value=[(2, 1, 6, "", ("127.0.0.1", 1883))],
            ),
        ):
            gestor = mqtt_manager.GestorMQTT(
                "Wokwi-GUEST",
                "",
                on_alumbrado_modo=lambda m: eventos.append(("modo", m)),
                on_alumbrado_cmd=lambda c: eventos.append(("cmd", c)),
                wlan=wlan,
                client_id="tmv-esp32-real",
            )
            gestor.paso(self.reloj.ticks_ms())
            gestor.paso(self.reloj.avanzar(10))
            self.assertTrue(gestor.conectado)

            # En una sola iteracion drena ambos comandos recibidos en el mismo segmento TCP
            gestor.paso(self.reloj.avanzar(10))
            self.assertEqual(eventos, [("modo", "MANUAL"), ("cmd", True)])

            # Publicacion real via umqtt_simple escribe topico y payload exactos
            self.assertTrue(gestor.publicar(b"gas/porcentaje", 88))
            self.assertIn(
                config.TOPIC_GAS_PORCENTAJE.encode("utf-8") + b"88",
                bytes(fake_sock.tx),
            )

            # Keepalive ping + PINGRESP mantiene sesion viva
            gestor.paso(self.reloj.avanzar(config.T_KEEPALIVE_PING_MS))
            self.assertTrue(gestor.conectado)

            # EOF del broker cierra el socket y programa reconexion
            gestor.paso(self.reloj.avanzar(10))
            self.assertFalse(gestor.conectado)
            self.assertTrue(fake_sock.closed)


# =============================================================================
#  4. PRUEBAS DE INTEGRACION COMPLETA (`main.py` + TODOS LOS SUBSISTEMAS)
# =============================================================================
class TestIntegracionSistema(unittest.TestCase):
    def setUp(self):
        self.dep_orig = config.DEPURACION
        config.DEPURACION = False
        self.addCleanup(setattr, config, "DEPURACION", self.dep_orig)

        self.ldr_orig = config.LDR_OSCURO_EN_ALTO
        config.LDR_OSCURO_EN_ALTO = True
        self.addCleanup(setattr, config, "LDR_OSCURO_EN_ALTO", self.ldr_orig)

        self.min_orig = config.MQ9_ADC_MIN
        self.max_orig = config.MQ9_ADC_MAX
        config.MQ9_ADC_MIN = 0
        config.MQ9_ADC_MAX = 65535
        self.addCleanup(setattr, config, "MQ9_ADC_MIN", self.min_orig)
        self.addCleanup(setattr, config, "MQ9_ADC_MAX", self.max_orig)

        self.reloj = RelojSimulado(0)
        self.patchers = [
            mock.patch.object(semaforo, "time", self.reloj),
            mock.patch.object(alumbrado, "time", self.reloj),
            mock.patch.object(ambiental, "time", self.reloj),
            mock.patch.object(mqtt_manager, "time", self.reloj),
            mock.patch.object(app_main, "time", self.reloj),
        ]
        for p in self.patchers:
            p.start()
            self.addCleanup(p.stop)

    def _crear_sistema(self, wifi_conectado=True, fallar_wifi=False, fallar_broker=False):
        fabrica = FabricaPines()
        adc = MockADC(0)
        display = MockDisplay()
        buzzer = ambiental.Buzzer(
            gpio=config.PIN_BUZZER,
            en_wokwi=False,
            activo_en_alto=True,
            pin_factory=fabrica,
        )
        wlan = MockWLAN(conectado=wifi_conectado, fallar_connect=fallar_wifi)
        broker = ControladorBrokerMock()
        broker.fallar_todo_connect = fallar_broker

        sistema = app_main.SistemaCiudadInteligente(
            ahora=self.reloj.ticks_ms(),
            en_wokwi=True,
            pin_factory=fabrica,
            adc=adc,
            buzzer=buzzer,
            display=display,
            wlan=wlan,
            client_factory=broker,
            client_id="tmv-esp32-int01",
        )
        return sistema, fabrica, adc, display, wlan, broker

    def _avanzar_sistema(self, sistema, total_ms, paso_ms=10):
        restante = total_ms
        while restante > 0:
            delta = paso_ms if restante >= paso_ms else restante
            self.reloj.avanzar(delta)
            sistema.iteracion(self.reloj.ticks_ms())
            restante -= delta

    def _conectar_sistema(self, sistema):
        # 2 iteraciones con WiFi ya asociado: WIFI_DESCONECTADO -> MQTT_CONECTANDO -> CONECTADO
        sistema.iteracion(self.reloj.ticks_ms())
        self.reloj.avanzar(10)
        sistema.iteracion(self.reloj.ticks_ms())
        self.assertTrue(sistema.mqtt.conectado)

    def test_semaforo_y_alarma_local_operan_sin_congelarse_con_wifi_y_mqtt_caidos(self):
        sistema, fabrica, adc, display, wlan, broker = self._crear_sistema(
            wifi_conectado=False, fallar_wifi=True, fallar_broker=True
        )

        # Arranca en RESET y solicita conexion a Wokwi-GUEST cuando en_wokwi=True
        sistema.iteracion(self.reloj.ticks_ms())
        self.assertEqual(sistema.semaforo.estado, "RESET")
        self.assertFalse(sistema.mqtt.conectado)
        self.assertEqual(wlan.intentos_connect[0], ("Wokwi-GUEST", ""))
        self.assertTrue(any("MQTT:OFF" in t[0] for t in display.ultimo_frame))

        # Transicion RESET (3 s) -> VERDE1
        self._avanzar_sistema(sistema, 3000, paso_ms=100)
        self.assertEqual(sistema.semaforo.estado, "VERDE1")

        # Presionar BTN_PEATON (>= 25 ms antirrebote) durante VERDE1
        fabrica.fijar(config.PIN_BTN_PEATON, 0)
        self._avanzar_sistema(sistema, 50, paso_ms=10)
        fabrica.fijar(config.PIN_BTN_PEATON, 1)
        self.assertTrue(sistema.semaforo.peaton_solicitado)
        self.assertEqual(fabrica.pines[config.PIN_LED_PEATON_SOLICITADO].value(), 1)

        # Activar oscuridad en LDR y gas peligroso > 90% mientras la red sigue caida
        fabrica.fijar(config.PIN_LDR_DO, 1)
        adc.valor = pct_a_u16(95)
        self._avanzar_sistema(sistema, 1500, paso_ms=50)

        # Alumbrado local y alarma sonora local operan con total autonomia sin WiFi
        self.assertEqual(sistema.alumbrado.estado_str(), "ON")
        self.assertEqual(fabrica.pines[config.PIN_LED_ALUMBRADO].value(), 1)
        self.assertTrue(sistema.ambiental.alarma_activa())
        self.assertTrue(sistema.ambiental.en_peligro())
        self.assertTrue(any("!GAS!" in t[0] for t in display.ultimo_frame))

        # Completar VERDE1 (restaban 15000 - 1550 = 13450 ms) -> AMAR1
        self._avanzar_sistema(sistema, 13450, paso_ms=100)
        self.assertEqual(sistema.semaforo.estado, "AMAR1")

        # AMAR1 (4 s) -> VERDE2 -> AMAR2 (10 s) -> VERDE3 (3 s) -> ROJO (5 s) -> VERDE1 (6 s)
        self._avanzar_sistema(sistema, 4000, paso_ms=100)
        self.assertEqual(sistema.semaforo.estado, "VERDE2")
        self._avanzar_sistema(sistema, 10000, paso_ms=100)
        self.assertEqual(sistema.semaforo.estado, "AMAR2")
        self._avanzar_sistema(sistema, 3000, paso_ms=100)
        self.assertEqual(sistema.semaforo.estado, "VERDE3")
        self.assertFalse(sistema.semaforo.peaton_solicitado)  # Apagado automatico
        self._avanzar_sistema(sistema, 5000, paso_ms=100)
        self.assertEqual(sistema.semaforo.estado, "ROJO")
        self._avanzar_sistema(sistema, 6000, paso_ms=100)
        self.assertEqual(sistema.semaforo.estado, "VERDE1")
        self.assertFalse(sistema.mqtt.conectado)

    def test_comandos_mqtt_actuadores_eco_sin_reentrada_y_payloads_corruptos(self):
        sistema, fabrica, adc, display, wlan, broker = self._crear_sistema()
        self._conectar_sistema(sistema)

        # Al conectar se publicaron los 5 topicos con sus banderas retain exactas
        pubs_iniciales = {
            (t.decode("utf-8"), m.decode("utf-8"), r)
            for (t, m, r) in broker.publicaciones_globales
        }
        self.assertIn((config.TOPIC_ALUMBRADO_MODO, "AUTO", True), pubs_iniciales)
        self.assertIn((config.TOPIC_ALUMBRADO_ESTADO, "OFF", True), pubs_iniciales)
        self.assertIn((config.TOPIC_ALARMA_ESTADO, "OFF", True), pubs_iniciales)
        self.assertIn((config.TOPIC_ALARMA_PELIGRO, "NORMAL", True), pubs_iniciales)
        self.assertIn((config.TOPIC_GAS_PORCENTAJE, "0", False), pubs_iniciales)
        self.assertTrue(any("MQTT:OK" in t[0] for t in display.ultimo_frame))

        # 1) Comando manual ON en modo AUTO: debe ignorarse y republicar estado OFF
        broker.publicaciones_globales.clear()
        broker.inyectar_mensaje(config.TOPIC_ALUMBRADO_CMD.encode(), b"  on \n")
        self._avanzar_sistema(sistema, 10, paso_ms=10)
        self.assertEqual(fabrica.pines[config.PIN_LED_ALUMBRADO].value(), 0)
        self.assertEqual(sistema.alumbrado.estado_str(), "OFF")
        self.assertIn(
            (config.TOPIC_ALUMBRADO_ESTADO.encode(), b"OFF", True),
            broker.publicaciones_globales,
        )

        # 2) Cambiar a MANUAL y encender/apagar alumbrado manualmente
        broker.publicaciones_globales.clear()
        broker.inyectar_mensaje(config.TOPIC_ALUMBRADO_MODO_SET.encode(), b"manual")
        self._avanzar_sistema(sistema, 10, paso_ms=10)
        self.assertEqual(sistema.alumbrado.modo_str(), "MANUAL")
        self.assertIn(
            (config.TOPIC_ALUMBRADO_MODO.encode(), b"MANUAL", True),
            broker.publicaciones_globales,
        )

        broker.publicaciones_globales.clear()
        broker.inyectar_mensaje(config.TOPIC_ALUMBRADO_CMD.encode(), b"ON")
        self._avanzar_sistema(sistema, 10, paso_ms=10)
        self.assertEqual(fabrica.pines[config.PIN_LED_ALUMBRADO].value(), 1)
        self.assertIn(
            (config.TOPIC_ALUMBRADO_ESTADO.encode(), b"ON", True),
            broker.publicaciones_globales,
        )

        broker.publicaciones_globales.clear()
        broker.inyectar_mensaje(config.TOPIC_ALUMBRADO_CMD.encode(), b"OFF")
        self._avanzar_sistema(sistema, 10, paso_ms=10)
        self.assertEqual(fabrica.pines[config.PIN_LED_ALUMBRADO].value(), 0)
        self.assertIn(
            (config.TOPIC_ALUMBRADO_ESTADO.encode(), b"OFF", True),
            broker.publicaciones_globales,
        )

        # Volver a AUTO con LDR oscuro -> enciende inmediatamente y publica eco
        fabrica.fijar(config.PIN_LDR_DO, 1)
        broker.publicaciones_globales.clear()
        broker.inyectar_mensaje(config.TOPIC_ALUMBRADO_MODO_SET.encode(), b"AUTO")
        self._avanzar_sistema(sistema, 10, paso_ms=10)
        self.assertEqual(sistema.alumbrado.modo_str(), "AUTO")
        self.assertEqual(fabrica.pines[config.PIN_LED_ALUMBRADO].value(), 1)
        self.assertIn(
            (config.TOPIC_ALUMBRADO_ESTADO.encode(), b"ON", True),
            broker.publicaciones_globales,
        )

        # 3) Comando remoto alarma ON (preventivo) y OFF
        broker.publicaciones_globales.clear()
        broker.inyectar_mensaje(config.TOPIC_ALARMA_CMD.encode(), b"ON")
        self._avanzar_sistema(sistema, 10, paso_ms=10)
        self.assertTrue(sistema.ambiental.alarma_activa())
        self.assertEqual(sistema.ambiental.estado_alarma, "MANUAL_ON")
        self.assertIn(
            (config.TOPIC_ALARMA_ESTADO.encode(), b"ON", True),
            broker.publicaciones_globales,
        )
        self.assertIn(
            (config.TOPIC_ALARMA_PELIGRO.encode(), b"NORMAL", True),
            broker.publicaciones_globales,
        )

        broker.publicaciones_globales.clear()
        broker.inyectar_mensaje(config.TOPIC_ALARMA_CMD.encode(), b"OFF")
        self._avanzar_sistema(sistema, 10, paso_ms=10)
        self.assertFalse(sistema.ambiental.alarma_activa())
        self.assertEqual(sistema.ambiental.estado_alarma, "NORMAL")
        self.assertIn(
            (config.TOPIC_ALARMA_ESTADO.encode(), b"OFF", True),
            broker.publicaciones_globales,
        )

        # 4) Payloads corruptos, vacios, invalidos y topico desconocido nunca tumban el bucle
        broker.publicaciones_globales.clear()
        broker.inyectar_mensaje(config.TOPIC_ALUMBRADO_MODO_SET.encode(), b"HOLA")
        broker.inyectar_mensaje(config.TOPIC_ALUMBRADO_CMD.encode(), b"")
        broker.inyectar_mensaje(config.TOPIC_ALARMA_CMD.encode(), b"\xff\xfe\xfd")
        broker.inyectar_mensaje(b"otro/topico/desconocido", b"ON")
        self._avanzar_sistema(sistema, 50, paso_ms=10)
        self.assertTrue(sistema.mqtt.conectado)
        self.assertEqual(sistema.alumbrado.modo_str(), "AUTO")
        self.assertFalse(sistema.ambiental.alarma_activa())
        self.assertEqual(broker.publicaciones_globales, [])

        # Verificar desacoplamiento: NUNCA se llamo publish() de forma reentrante dentro del callback
        self.assertFalse(broker.ultimo_cliente.publico_reentrante)

    def test_pico_gas_mayor_90_dispara_publicacion_prioritaria_inmediata(self):
        sistema, fabrica, adc, display, wlan, broker = self._crear_sistema()
        self._conectar_sistema(sistema)

        # Llenar ventana con 85% y dejar correr telemetria inicial
        adc.valor = pct_a_u16(85)
        self._avanzar_sistema(sistema, 1500, paso_ms=50)
        self.assertEqual(sistema.ambiental.porcentaje(), 85)
        self.assertEqual(sistema.ambiental.estado_alarma, "NORMAL")

        # Limpiar historial justo despues de telemetria; faltan 1500 ms para la siguiente
        broker.publicaciones_globales.clear()

        # Subir gas a 100%: con 4 muestras de 85% y 2 muestras de 100% -> 91% (>90%) en 500 ms (< 1500 ms)
        adc.valor = pct_a_u16(100)
        tiempo_hasta_alerta = 0
        for _ in range(10):
            self._avanzar_sistema(sistema, 50, paso_ms=50)
            tiempo_hasta_alerta += 50
            if broker.publicaciones_globales:
                break

        # Debio dispararse mucho antes de los 1500 ms de telemetria periodica
        self.assertLess(tiempo_hasta_alerta, config.T_TELEMETRIA_GAS_MS)
        self.assertGreater(sistema.ambiental.porcentaje(), config.UMBRAL_GAS_ALERTA)
        self.assertTrue(sistema.ambiental.alarma_activa())

        topicos_enviados = [t.decode("utf-8") for (t, _, _) in broker.publicaciones_globales]
        self.assertEqual(
            topicos_enviados[:3],
            [
                config.TOPIC_ALARMA_PELIGRO,
                config.TOPIC_ALARMA_ESTADO,
                config.TOPIC_GAS_PORCENTAJE,
            ],
        )
        self.assertEqual(
            broker.publicaciones_globales[0],
            (config.TOPIC_ALARMA_PELIGRO.encode(), b"PELIGRO", True),
        )
        self.assertEqual(
            broker.publicaciones_globales[1],
            (config.TOPIC_ALARMA_ESTADO.encode(), b"ON", True),
        )
        self.assertFalse(broker.publicaciones_globales[2][2])  # gas/porcentaje retain=False

        # Silenciar por MQTT -> apaga buzzer pero mantiene PELIGRO
        broker.publicaciones_globales.clear()
        broker.inyectar_mensaje(config.TOPIC_ALARMA_CMD.encode(), b"OFF")
        self._avanzar_sistema(sistema, 10, paso_ms=10)
        self.assertFalse(sistema.ambiental.alarma_activa())
        self.assertTrue(sistema.ambiental.en_peligro())
        self.assertIn(
            (config.TOPIC_ALARMA_ESTADO.encode(), b"OFF", True),
            broker.publicaciones_globales,
        )
        self.assertIn(
            (config.TOPIC_ALARMA_PELIGRO.encode(), b"PELIGRO", True),
            broker.publicaciones_globales,
        )

        # Normalizar gas a 80% (<= 88%) -> publica NORMAL inmediatamente
        broker.publicaciones_globales.clear()
        adc.valor = pct_a_u16(80)
        self._avanzar_sistema(sistema, 1250, paso_ms=50)
        self.assertFalse(sistema.ambiental.en_peligro())
        self.assertIn(
            (config.TOPIC_ALARMA_PELIGRO.encode(), b"NORMAL", True),
            broker.publicaciones_globales,
        )

    def test_reconexion_tras_caida_de_broker_republica_todos_los_estados(self):
        sistema, fabrica, adc, display, wlan, broker = self._crear_sistema()
        self._conectar_sistema(sistema)
        self.assertEqual(sistema.mqtt.broker_actual, config.MQTT_BROKER_PRIMARIO)

        # Caida abrupta del broker primario durante check_msg()
        broker.fallar_check_msg = True
        self._avanzar_sistema(sistema, 10, paso_ms=10)
        self.assertFalse(sistema.mqtt.conectado)
        self.assertTrue(any("MQTT:OFF" in t[0] for t in display.ultimo_frame))

        # Mientras esta desconectado, cambian condiciones locales (noche + gas > 90%)
        fabrica.fijar(config.PIN_LDR_DO, 1)
        adc.valor = pct_a_u16(96)
        self._avanzar_sistema(sistema, 1500, paso_ms=50)
        self.assertEqual(sistema.alumbrado.estado_str(), "ON")
        self.assertTrue(sistema.ambiental.alarma_activa())

        # Recuperar broker y esperar fin del backoff (5000 ms totales desde la caida)
        broker.fallar_check_msg = False
        broker.publicaciones_globales.clear()
        self._avanzar_sistema(sistema, config.T_REINTENTO_RED_MS, paso_ms=50)

        self.assertTrue(sistema.mqtt.conectado)
        self.assertEqual(sistema.mqtt.broker_actual, config.MQTT_BROKER_RESPALDO)

        pubs = {
            (t.decode("utf-8"), m.decode("utf-8"), r)
            for (t, m, r) in broker.publicaciones_globales
        }
        self.assertIn((config.TOPIC_ALUMBRADO_MODO, "AUTO", True), pubs)
        self.assertIn((config.TOPIC_ALUMBRADO_ESTADO, "ON", True), pubs)
        self.assertIn((config.TOPIC_ALARMA_ESTADO, "ON", True), pubs)
        self.assertIn((config.TOPIC_ALARMA_PELIGRO, "PELIGRO", True), pubs)
        self.assertTrue(
            any(t == config.TOPIC_GAS_PORCENTAJE and r is False for (t, _, r) in pubs)
        )

    def test_telemetria_1500ms_y_heartbeat_15000ms(self):
        sistema, fabrica, adc, display, wlan, broker = self._crear_sistema()
        self._conectar_sistema(sistema)
        broker.publicaciones_globales.clear()

        # Avanzar 1490 ms: aun no toca telemetria
        self._avanzar_sistema(sistema, config.T_TELEMETRIA_GAS_MS - 10, paso_ms=10)
        self.assertEqual(broker.publicaciones_globales, [])

        # +10 ms (1500 ms exactos): publica gas/porcentaje
        self._avanzar_sistema(sistema, 10, paso_ms=10)
        self.assertEqual(
            broker.publicaciones_globales,
            [(config.TOPIC_GAS_PORCENTAJE.encode(), b"0", False)],
        )

        # Avanzar hasta cumplir 15000 ms totales -> heartbeat refresca 4 estados retenidos
        broker.publicaciones_globales.clear()
        self._avanzar_sistema(
            sistema,
            config.T_HEARTBEAT_ESTADO_MS - config.T_TELEMETRIA_GAS_MS,
            paso_ms=50,
        )
        retenidos = {
            t.decode("utf-8")
            for (t, _, r) in broker.publicaciones_globales
            if r is True
        }
        self.assertEqual(
            retenidos,
            {
                config.TOPIC_ALUMBRADO_MODO,
                config.TOPIC_ALUMBRADO_ESTADO,
                config.TOPIC_ALARMA_ESTADO,
                config.TOPIC_ALARMA_PELIGRO,
            },
        )

        # Verificar recoleccion periodica de memoria RAM cada 30 s
        with mock.patch.object(app_main.gc, "collect") as mock_gc:
            self._avanzar_sistema(
                sistema,
                config.T_GC_COLLECT_MS - config.T_HEARTBEAT_ESTADO_MS,
                paso_ms=100,
            )
            self.assertGreaterEqual(mock_gc.call_count, 1)

    def test_ejecutar_apaga_todos_los_actuadores_en_finally_ante_keyboard_interrupt(self):
        sistema, fabrica, adc, display, wlan, broker = self._crear_sistema()
        self._conectar_sistema(sistema)

        # Encender farola y alarma para comprobar que finally los apaga
        sistema.alumbrado.set_modo("MANUAL")
        sistema.alumbrado.set_manual(True)
        sistema.ambiental.set_alarma_remota(True)
        self.assertEqual(fabrica.pines[config.PIN_LED_ALUMBRADO].value(), 1)
        self.assertTrue(sistema.ambiental.alarma_activa())

        iteracion_orig = sistema.iteracion
        conteo = {"n": 0}

        def iteracion_con_interrupcion(ahora=None):
            conteo["n"] += 1
            iteracion_orig(ahora)
            if conteo["n"] >= 3:
                raise KeyboardInterrupt()

        sistema.iteracion = iteracion_con_interrupcion
        app_main.ejecutar(sistema=sistema)

        # Todos los 9 LEDs del semaforo, LED blanco, buzzer apagados y MQTT desconectado
        for clave, valor in sistema.semaforo.estado_luces().items():
            self.assertEqual(valor, 0, f"LED {clave} quedo encendido tras finally")
        self.assertEqual(fabrica.pines[config.PIN_LED_ALUMBRADO].value(), 0)
        self.assertFalse(sistema.ambiental.alarma_activa())
        self.assertEqual(fabrica.pines[config.PIN_BUZZER].value(), 0)
        self.assertFalse(sistema.mqtt.conectado)
        self.assertTrue(broker.ultimo_cliente.desconectado)
        # Se uso la pausa cooperativa exacta de 10 ms
        self.assertEqual(self.reloj.sleeps_ms, [config.T_CICLO_MAIN_MS, config.T_CICLO_MAIN_MS])

    def test_ejecutar_tolera_mqtt_estricto_de_contrato_sin_client_id(self):
        fabrica = FabricaPines()
        adc = MockADC(0)
        display = MockDisplay()
        buzzer = ambiental.Buzzer(
            gpio=config.PIN_BUZZER,
            en_wokwi=False,
            activo_en_alto=True,
            pin_factory=fabrica,
        )

        class MQTTContratoEstricto:
            def __init__(self):
                self.conectado = False
                self.estado = "WIFI_DESCONECTADO"
                self.desconectado = False

            def paso(self, ahora):
                pass

            def publicar(self, topico, valor, retain=False):
                return False

            def consumir_recien_conectado(self):
                return False

            def desconectar(self):
                self.desconectado = True

        mqtt_estricto = MQTTContratoEstricto()
        sistema = app_main.SistemaCiudadInteligente(
            ahora=self.reloj.ticks_ms(),
            pin_factory=fabrica,
            adc=adc,
            buzzer=buzzer,
            display=display,
            mqtt=mqtt_estricto,
        )
        app_main.ejecutar(sistema=sistema, max_iteraciones=2)
        self.assertTrue(mqtt_estricto.desconectado)
        for valor in sistema.semaforo.estado_luces().values():
            self.assertEqual(valor, 0)


if __name__ == "__main__":
    unittest.main()
