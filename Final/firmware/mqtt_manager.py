# =============================================================================
#  PROYECTO FINAL - CIUDAD INTELIGENTE (ESP32, MICROPYTHON Y MQTT)
#  Laboratorio de Arquitectura de Hardware - Politecnico Colombiano JIC
#  Grupo: TMV                      Semestre: 2026-2
#
#  Archivo: mqtt_manager.py
#  Gestor no bloqueante de WiFi y MQTT con reconexion con backoff, respaldo
#  entre broker primario/secundario, validacion defensiva de payloads y
#  manejo tolerante a fallos (OSError / MQTTException).
#
#  Reglas de contrato (CONTRATO_SISTEMA.md):
#    - PROHIBIDO usar client.wait_msg() o llamadas bloqueantes a sleep().
#    - Toda temporizacion utiliza ticks_ms() y ticks_diff().
#    - Desacoplamiento: _on_message nunca llama a publish() de forma reentrante.
#    - Compatible con MicroPython (ESP32 / Wokwi) y CPython (tests en PC)
#      mediante inyeccion opcional de `wlan`, `client_factory` y `client_id`.
# =============================================================================

import gc

try:
    import uerrno as errno
except ImportError:
    import errno

try:
    import utime as time
except ImportError:
    import time

try:
    import ubinascii as binascii
except ImportError:
    import binascii

try:
    import network
except ImportError:
    network = None

try:
    import machine
except ImportError:
    machine = None

from umqtt_simple import MQTTClient, MQTTException

import config


# Estados oficiales de la FSM de red no bloqueante
ESTADO_WIFI_DESCONECTADO = "WIFI_DESCONECTADO"
ESTADO_WIFI_CONECTANDO = "WIFI_CONECTANDO"
ESTADO_MQTT_CONECTANDO = "MQTT_CONECTANDO"
ESTADO_CONECTADO = "CONECTADO"

# Excepciones de red o tramas truncadas que puede lanzar umqtt_simple
_ERRORES_MQTT = (OSError, MQTTException, ValueError, IndexError, TypeError, AssertionError)

# Limite acotado de mensajes entrantes por iteracion para no bloquear el semaforo
_MAX_MENSAJES_POR_PASO = 4

# Codigos errno de lectura no bloqueante sin datos disponibles (no son desconexion)
_EAGAIN_ERRNOS = (
    11,
    getattr(errno, "EAGAIN", 11),
    getattr(errno, "EWOULDBLOCK", 11),
)


def _es_error_no_bloqueante(exc):
    """True si el OSError corresponde a EAGAIN/EWOULDBLOCK en lectura no bloqueante."""
    return (
        isinstance(exc, OSError)
        and bool(exc.args)
        and exc.args[0] in _EAGAIN_ERRNOS
    )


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


def _log(*args):
    """Imprime mensajes de diagnostico solo cuando DEPURACION esta activo."""
    if config.DEPURACION:
        print(*args)


def _generar_client_id():
    """Deriva un client_id unico `tmv-esp32-<hex>` desde machine.unique_id()."""
    sufijo = None
    if machine is not None and hasattr(machine, "unique_id"):
        try:
            uid = machine.unique_id()
            if uid:
                sufijo = binascii.hexlify(uid).decode("ascii")
        except Exception:
            sufijo = None
    if not sufijo:
        sufijo = "{:08x}".format(_ticks_ms() & 0xFFFFFFFF)
    return config.MQTT_CLIENT_ID_PREFIX + sufijo


def _normalizar_topico(topico):
    """Garantiza que el topico tenga el prefijo MQTT oficial; None si es invalido."""
    if topico is None:
        return None
    if isinstance(topico, (bytes, bytearray)):
        try:
            topico_str = topico.decode("utf-8")
        except Exception:
            return None
    else:
        topico_str = str(topico)

    topico_str = topico_str.strip()
    if not topico_str:
        return None

    prefijo = config.MQTT_PREFIX + "/"
    if topico_str.startswith(prefijo):
        resto = topico_str[len(prefijo):].strip("/")
        return (prefijo + resto) if resto else None

    subtopico = topico_str.lstrip("/")
    if not subtopico:
        return None
    return prefijo + subtopico


class GestorMQTT:
    """Maquina de estados no bloqueante para WiFi (STA) y cliente MQTT.

    Estados de la FSM:
      1. WIFI_DESCONECTADO -> activa STA_IF, llama wlan.connect() -> WIFI_CONECTANDO.
      2. WIFI_CONECTANDO   -> sondea wlan.isconnected() con timeout T_TIMEOUT_WIFI_MS.
      3. MQTT_CONECTANDO   -> conecta broker (primario/respaldo) y suscribe 3 topicos.
      4. CONECTADO         -> ejecuta check_msg() y ping() periodico cada T_KEEPALIVE_PING_MS.

    Ante cualquier OSError o MQTTException, cierra el socket de forma segura y
    programa reconexion tras T_REINTENTO_RED_MS sin bloquear el bucle principal.
    """

    def __init__(
        self,
        ssid,
        password,
        on_alumbrado_modo=None,
        on_alumbrado_cmd=None,
        on_alarma_cmd=None,
        broker_primario=config.MQTT_BROKER_PRIMARIO,
        broker_respaldo=config.MQTT_BROKER_RESPALDO,
        port=config.MQTT_PORT,
        wlan=None,
        client_factory=None,
        client_id=None,
    ):
        self._ssid = ssid if ssid is not None else ""
        self._password = password if password is not None else ""
        self._on_alumbrado_modo = on_alumbrado_modo
        self._on_alumbrado_cmd = on_alumbrado_cmd
        self._on_alarma_cmd = on_alarma_cmd

        self._brokers = []
        for b in (broker_primario, broker_respaldo):
            if b:
                b_str = str(b).strip()
                if b_str and b_str not in self._brokers:
                    self._brokers.append(b_str)
        self._indice_broker = 0
        self._broker_actual = None

        self._port = port
        self._wlan = wlan
        self._client_factory = client_factory if client_factory is not None else MQTTClient
        self._client_id = client_id if client_id else _generar_client_id()

        self._client = None
        self._estado = ESTADO_WIFI_DESCONECTADO
        self._recien_conectado = False

        self._esperando_reintento = False
        self._t_reintento = 0
        self._t_wifi_inicio = 0
        self._t_ultimo_ping = 0
        self._ultimo_ahora = None

    @property
    def conectado(self):
        """True si existe una sesion MQTT activa y lista para publicar."""
        return self._estado == ESTADO_CONECTADO and self._client is not None

    @property
    def estado(self):
        """Estado actual de la FSM de red/MQTT (solo lectura)."""
        return self._estado

    @property
    def client_id(self):
        """Identificador unico usado para el cliente MQTT (solo lectura)."""
        return self._client_id

    @property
    def broker_actual(self):
        """Nombre del broker actualmente conectado, o None si esta desconectado."""
        return self._broker_actual

    def _obtener_wlan(self):
        """Obtiene o inicializa la interfaz WiFi STA de forma segura."""
        if self._wlan is not None:
            return self._wlan
        if network is None:
            return None
        try:
            self._wlan = network.WLAN(network.STA_IF)
            return self._wlan
        except OSError as exc:
            _log("WIFI: error al inicializar interfaz STA:", exc)
            return None

    def _wifi_esta_conectado(self):
        """Consulta wlan.isconnected() protegiendo contra OSError."""
        if self._wlan is None:
            return False
        try:
            return bool(self._wlan.isconnected())
        except OSError:
            return False

    def _fijar_timeout_socket(self, client):
        """Aplica timeout corto al socket del cliente si expone `sock.settimeout`."""
        sock = getattr(client, "sock", None)
        if sock is not None and hasattr(sock, "settimeout"):
            try:
                sock.settimeout(config.T_SOCKET_TIMEOUT_S)
            except OSError:
                pass

    def _cerrar_cliente(self, enviar_disconnect=False):
        """Cierra de forma segura el cliente MQTT actual y libera el socket."""
        cliente = self._client
        self._client = None
        self._broker_actual = None
        if cliente is None:
            return
        cerro_con_disconnect = False
        if enviar_disconnect:
            self._fijar_timeout_socket(cliente)
            try:
                cliente.disconnect()
                cerro_con_disconnect = True
            except (_ERRORES_MQTT + (AttributeError,)):
                pass
        if not cerro_con_disconnect:
            sock = getattr(cliente, "sock", None)
            if sock is not None and hasattr(sock, "close"):
                try:
                    sock.close()
                except OSError:
                    pass
        gc.collect()

    def _programar_reintento(self, ahora, siguiente_estado):
        """Transiciona al estado dado activando el backoff no bloqueante."""
        self._estado = siguiente_estado
        self._esperando_reintento = True
        self._t_reintento = ahora

    def _manejar_error_mqtt(self, ahora, rotar_broker=True):
        """Maneja caidas de socket/broker sin lanzar excepcion al bucle principal."""
        self._cerrar_cliente(enviar_disconnect=False)
        self._recien_conectado = False
        if rotar_broker and len(self._brokers) > 1:
            self._indice_broker = (self._indice_broker + 1) % len(self._brokers)
        if self._wifi_esta_conectado():
            self._programar_reintento(ahora, ESTADO_MQTT_CONECTANDO)
        else:
            self._programar_reintento(ahora, ESTADO_WIFI_DESCONECTADO)

    def _on_message(self, topic, msg):
        """Callback defensivo de mensajes entrantes (sin publicaciones reentrantes)."""
        try:
            if isinstance(topic, (bytes, bytearray)):
                topico_str = topic.decode("utf-8").strip()
            else:
                topico_str = str(topic).strip()

            if isinstance(msg, (bytes, bytearray)):
                payload = msg.decode("utf-8").strip().upper()
            else:
                payload = str(msg).strip().upper()
        except Exception as exc:
            _log("MQTT: mensaje malformado descartado:", exc)
            return

        if not payload:
            _log("MQTT: payload vacio descartado en", topico_str)
            return

        if topico_str == config.TOPIC_ALUMBRADO_MODO_SET:
            if payload in (config.PAYLOAD_AUTO, config.PAYLOAD_MANUAL):
                if self._on_alumbrado_modo is not None:
                    try:
                        self._on_alumbrado_modo(payload)
                    except Exception as exc:
                        _log("MQTT: error en callback alumbrado_modo:", exc)
            else:
                _log("MQTT: payload invalido para modo alumbrado:", payload)

        elif topico_str == config.TOPIC_ALUMBRADO_CMD:
            if payload in (config.PAYLOAD_ON, config.PAYLOAD_OFF):
                if self._on_alumbrado_cmd is not None:
                    try:
                        self._on_alumbrado_cmd(payload == config.PAYLOAD_ON)
                    except Exception as exc:
                        _log("MQTT: error en callback alumbrado_cmd:", exc)
            else:
                _log("MQTT: payload invalido para comando alumbrado:", payload)

        elif topico_str == config.TOPIC_ALARMA_CMD:
            if payload in (config.PAYLOAD_ON, config.PAYLOAD_OFF):
                if self._on_alarma_cmd is not None:
                    try:
                        self._on_alarma_cmd(payload == config.PAYLOAD_ON)
                    except Exception as exc:
                        _log("MQTT: error en callback alarma_cmd:", exc)
            else:
                _log("MQTT: payload invalido para comando alarma:", payload)

        else:
            _log("MQTT: topico no reconocido descartado:", topico_str, payload)

    def _paso_wifi_desconectado(self, ahora):
        if (
            self._esperando_reintento
            and _ticks_diff(ahora, self._t_reintento) < config.T_REINTENTO_RED_MS
        ):
            return

        wlan = self._obtener_wlan()
        if wlan is None:
            _log("WIFI: modulo network no disponible; reintento diferido.")
            self._programar_reintento(ahora, ESTADO_WIFI_DESCONECTADO)
            return

        if not self._ssid:
            _log("WIFI: SSID vacio; operando en modo local.")
            self._programar_reintento(ahora, ESTADO_WIFI_DESCONECTADO)
            return

        try:
            wlan.active(True)
            if wlan.isconnected():
                self._estado = ESTADO_MQTT_CONECTANDO
                self._esperando_reintento = False
                return
            _log("WIFI: conectando a '{}'...".format(self._ssid))
            wlan.connect(self._ssid, self._password)
            self._t_wifi_inicio = ahora
            self._esperando_reintento = False
            self._estado = ESTADO_WIFI_CONECTANDO
        except OSError as exc:
            _log("WIFI: error al iniciar conexion:", exc)
            if hasattr(wlan, "disconnect"):
                try:
                    wlan.disconnect()
                except OSError:
                    pass
            self._programar_reintento(ahora, ESTADO_WIFI_DESCONECTADO)

    def _paso_wifi_conectando(self, ahora):
        if self._wifi_esta_conectado():
            if hasattr(self._wlan, "ifconfig"):
                try:
                    _log("WIFI: conectado, IP =", self._wlan.ifconfig()[0])
                except OSError:
                    _log("WIFI: conectado.")
            else:
                _log("WIFI: conectado.")
            self._estado = ESTADO_MQTT_CONECTANDO
            self._esperando_reintento = False
            return

        if _ticks_diff(ahora, self._t_wifi_inicio) >= config.T_TIMEOUT_WIFI_MS:
            _log("WIFI: timeout esperando asociacion; reintento con backoff.")
            if self._wlan is not None and hasattr(self._wlan, "disconnect"):
                try:
                    self._wlan.disconnect()
                except OSError:
                    pass
            self._programar_reintento(ahora, ESTADO_WIFI_DESCONECTADO)

    def _paso_mqtt_conectando(self, ahora):
        if not self._wifi_esta_conectado():
            _log("MQTT: WiFi no disponible; regresando a WIFI_DESCONECTADO.")
            self._programar_reintento(ahora, ESTADO_WIFI_DESCONECTADO)
            return

        if (
            self._esperando_reintento
            and _ticks_diff(ahora, self._t_reintento) < config.T_REINTENTO_RED_MS
        ):
            return

        if not self._brokers:
            _log("MQTT: sin brokers configurados; operando en modo local.")
            self._programar_reintento(ahora, ESTADO_MQTT_CONECTANDO)
            return

        broker = self._brokers[self._indice_broker]
        self._cerrar_cliente(enviar_disconnect=False)

        cliente = None
        try:
            _log(
                "MQTT: conectando a {}:{} como {}...".format(
                    broker, self._port, self._client_id
                )
            )
            cliente = self._client_factory(
                self._client_id,
                broker,
                port=self._port,
                keepalive=config.MQTT_KEEPALIVE_S,
            )
            cliente.set_callback(self._on_message)
            try:
                cliente.connect(timeout=config.T_SOCKET_TIMEOUT_S)
            except TypeError as exc:
                msg_err = str(exc)
                if getattr(cliente, "sock", None) is None and (
                    "timeout" in msg_err
                    or "keyword" in msg_err
                    or "positional" in msg_err
                ):
                    cliente.connect()
                    self._fijar_timeout_socket(cliente)
                else:
                    raise

            for topico in config.TOPICOS_SUSCRIPCION:
                self._fijar_timeout_socket(cliente)
                cliente.subscribe(topico.encode("utf-8"))

            self._client = cliente
            self._broker_actual = broker
            self._estado = ESTADO_CONECTADO
            self._t_ultimo_ping = ahora
            self._esperando_reintento = False
            self._recien_conectado = True
            _log("MQTT: conectado a {} y suscrito a {} topicos.".format(
                broker, len(config.TOPICOS_SUSCRIPCION)
            ))
        except _ERRORES_MQTT as exc:
            _log("MQTT: fallo al conectar con {}:".format(broker), exc)
            self._client = cliente
            self._manejar_error_mqtt(ahora, rotar_broker=True)

    def _paso_conectado(self, ahora):
        if not self._wifi_esta_conectado():
            _log("MQTT: perdida de enlace WiFi detectada.")
            self._cerrar_cliente(enviar_disconnect=False)
            self._recien_conectado = False
            self._programar_reintento(ahora, ESTADO_WIFI_DESCONECTADO)
            return

        if self._client is None:
            self._manejar_error_mqtt(ahora, rotar_broker=False)
            return

        try:
            for _ in range(_MAX_MENSAJES_POR_PASO):
                if not self.conectado:
                    break
                op = self._client.check_msg()
                if op is None:
                    break
        except _ERRORES_MQTT as exc:
            if not _es_error_no_bloqueante(exc):
                _log("MQTT: error en check_msg():", exc)
                self._manejar_error_mqtt(ahora, rotar_broker=True)
                return

        if not self.conectado:
            return

        if _ticks_diff(ahora, self._t_ultimo_ping) >= config.T_KEEPALIVE_PING_MS:
            try:
                self._fijar_timeout_socket(self._client)
                self._client.ping()
                self._t_ultimo_ping = ahora
            except _ERRORES_MQTT as exc:
                _log("MQTT: error en ping():", exc)
                self._manejar_error_mqtt(ahora, rotar_broker=True)

    def paso(self, ahora):
        """Ejecuta una iteracion no bloqueante de la FSM WiFi -> MQTT."""
        if ahora is None:
            ahora = _ticks_ms()
        self._ultimo_ahora = ahora

        if self._estado == ESTADO_WIFI_DESCONECTADO:
            self._paso_wifi_desconectado(ahora)
        elif self._estado == ESTADO_WIFI_CONECTANDO:
            self._paso_wifi_conectando(ahora)
        elif self._estado == ESTADO_MQTT_CONECTANDO:
            self._paso_mqtt_conectando(ahora)
        elif self._estado == ESTADO_CONECTADO:
            self._paso_conectado(ahora)
        else:
            self._programar_reintento(ahora, ESTADO_WIFI_DESCONECTADO)

    def publicar(self, topico, valor, retain=False):
        """Publica un mensaje MQTT protegido contra OSError.

        Acepta tanto topicos completos (`config.TOPIC_*`) como subtopicos
        relativos al prefijo oficial. Devuelve True si se envio correctamente.
        """
        if not self.conectado:
            return False

        topico_completo = _normalizar_topico(topico)
        if not topico_completo:
            _log("MQTT: topico invalido descartado al publicar:", topico)
            return False

        if isinstance(valor, (bytes, bytearray)):
            payload_bytes = bytes(valor)
        else:
            payload_bytes = str(valor).encode("utf-8")

        try:
            self._fijar_timeout_socket(self._client)
            self._client.publish(
                topico_completo.encode("utf-8"),
                payload_bytes,
                retain=bool(retain),
            )
            return True
        except _ERRORES_MQTT as exc:
            _log("MQTT: error al publicar en {}:".format(topico_completo), exc)
            ahora_ref = self._ultimo_ahora if self._ultimo_ahora is not None else _ticks_ms()
            self._manejar_error_mqtt(ahora_ref, rotar_broker=True)
            return False

    def consumir_recien_conectado(self):
        """Devuelve True una sola vez tras establecer o recuperar conexion MQTT."""
        if self._recien_conectado:
            self._recien_conectado = False
            return True
        return False

    def desconectar(self):
        """Cierra limpiamente la sesion MQTT (usado en bloque finally)."""
        self._cerrar_cliente(enviar_disconnect=True)
        self._recien_conectado = False
        self._esperando_reintento = False
        self._estado = ESTADO_WIFI_DESCONECTADO
