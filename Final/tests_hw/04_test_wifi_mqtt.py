# =============================================================================
#  PROYECTO FINAL - CIUDAD INTELIGENTE (ESP32, MICROPYTHON Y MQTT)
#  Laboratorio de Arquitectura de Hardware - Politecnico Colombiano JIC
#  Grupo: TMV                      Semestre: 2026-2
#
#  Script de banco 04: Final/tests_hw/04_test_wifi_mqtt.py
#  Verifica la conectividad real del ESP32:
#    1. Conecta WiFi STA al hotspot definido en `secrets.py` (banda 2.4 GHz).
#    2. Conecta al broker MQTT (`config.MQTT_BROKER_PRIMARIO` o respaldo).
#    3. Publica mensajes de prueba en los topicos del contrato.
#    4. Escucha durante 30 s cualquier comando enviado desde `IoT MQTT Panel`.
#
#  Ejecucion rapida:
#    uv run --with mpremote run Final/tests_hw/04_test_wifi_mqtt.py
# =============================================================================

try:
    import utime as time
except ImportError:
    import time

try:
    import ubinascii as binascii
except ImportError:
    import binascii

try:
    import uerrno as errno
except ImportError:
    import errno

import machine
import network

from umqtt_simple import MQTTClient, MQTTException

import config
import secrets


DURACION_ESCUCHA_S = 30
_EAGAIN_ERRNOS = (11, getattr(errno, "EAGAIN", 11), getattr(errno, "EWOULDBLOCK", 11))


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


def _generar_client_id():
    uid_hex = binascii.hexlify(machine.unique_id()).decode("ascii")
    return config.MQTT_CLIENT_ID_PREFIX + uid_hex + "-hwtest"


def _conectar_wifi():
    ssid = getattr(secrets, "WIFI_SSID", "")
    password = getattr(secrets, "WIFI_PASSWORD", "")

    if not ssid or ssid == "TU_RED_WIFI":
        print("ERROR: Configure WIFI_SSID y WIFI_PASSWORD reales en Final/firmware/secrets.py")
        print("       y suba el archivo al ESP32 antes de ejecutar este test.")
        return None

    wlan = network.WLAN(network.STA_IF)
    wlan.active(True)
    if not wlan.isconnected():
        print("WIFI: conectando a '{}' (timeout {} ms)...".format(ssid, config.T_TIMEOUT_WIFI_MS))
        wlan.connect(ssid, password)
        inicio = _ticks_ms()
        while not wlan.isconnected():
            if _ticks_diff(_ticks_ms(), inicio) >= config.T_TIMEOUT_WIFI_MS:
                print("ERROR: Timeout conectando a WiFi '{}'. Verifique banda 2.4 GHz y clave.".format(ssid))
                return None
            _sleep_ms(250)

    ip = wlan.ifconfig()[0]
    try:
        rssi = wlan.status("rssi")
        print("WIFI OK -> IP: {} | RSSI: {} dBm".format(ip, rssi))
    except Exception:
        print("WIFI OK -> IP: {}".format(ip))
    return wlan


def _conectar_mqtt(client_id, callback):
    brokers = [config.MQTT_BROKER_PRIMARIO]
    if config.MQTT_BROKER_RESPALDO and config.MQTT_BROKER_RESPALDO != config.MQTT_BROKER_PRIMARIO:
        brokers.append(config.MQTT_BROKER_RESPALDO)

    for broker in brokers:
        print("MQTT: conectando a {}:{} como '{}'...".format(broker, config.MQTT_PORT, client_id))
        cliente = MQTTClient(
            client_id,
            broker,
            port=config.MQTT_PORT,
            keepalive=config.MQTT_KEEPALIVE_S,
        )
        cliente.set_callback(callback)
        try:
            try:
                cliente.connect(timeout=config.T_SOCKET_TIMEOUT_S)
            except TypeError:
                cliente.connect()
            print("MQTT OK -> conectado a {}".format(broker))
            return cliente, broker
        except (OSError, MQTTException) as exc:
            print("AVISO: Fallo conexion con {}: {}".format(broker, exc))
    return None, None


def main():
    print("=" * 68)
    print(" TEST 04: WiFi REAL (secrets.py) + MQTT (broker.emqx.io:1883)")
    print("=" * 68)

    wlan = _conectar_wifi()
    if wlan is None:
        return

    recibidos = []

    def _on_msg(topic, msg):
        try:
            t_str = topic.decode("utf-8") if isinstance(topic, (bytes, bytearray)) else str(topic)
            p_str = msg.decode("utf-8").strip() if isinstance(msg, (bytes, bytearray)) else str(msg).strip()
        except Exception as exc:
            print("MQTT RX [malformado]:", exc)
            return
        recibidos.append((t_str, p_str))
        print("  << RX #{:02d} | {} -> {}".format(len(recibidos), t_str, p_str))

    client_id = _generar_client_id()
    cliente, broker = _conectar_mqtt(client_id, _on_msg)
    if cliente is None:
        print("ERROR: No se pudo conectar a ningun broker MQTT.")
        return

    try:
        # Suscripcion a los 3 topicos de comandos del contrato
        for topico in config.TOPICOS_SUSCRIPCION:
            cliente.subscribe(topico.encode("utf-8"))
            print("SUB -> {}".format(topico))

        # Publicacion de prueba en los topicos oficiales para validar IoT MQTT Panel
        pruebas_pub = (
            (config.TOPIC_ALUMBRADO_MODO, config.PAYLOAD_AUTO, True),
            (config.TOPIC_ALUMBRADO_ESTADO, config.PAYLOAD_OFF, True),
            (config.TOPIC_GAS_PORCENTAJE, "12", False),
            (config.TOPIC_ALARMA_ESTADO, config.PAYLOAD_OFF, True),
            (config.TOPIC_ALARMA_PELIGRO, config.PAYLOAD_NORMAL, True),
        )
        print("-" * 68)
        for topico, payload, retain in pruebas_pub:
            cliente.publish(topico.encode("utf-8"), payload.encode("utf-8"), retain=retain)
            print("PUB -> {} = {} (retain={})".format(topico, payload, retain))

        print("-" * 68)
        print("Escuchando comandos desde IoT MQTT Panel durante {} s...".format(DURACION_ESCUCHA_S))
        print("Pruebe cambiar modo alumbrado, boton alumbrado o alarma en el celular.")
        print("-" * 68)

        inicio = _ticks_ms()
        ultimo_ping = inicio
        duracion_ms = DURACION_ESCUCHA_S * 1000

        while _ticks_diff(_ticks_ms(), inicio) < duracion_ms:
            try:
                cliente.check_msg()
            except OSError as exc:
                if not (exc.args and exc.args[0] in _EAGAIN_ERRNOS):
                    print("AVISO: Error en check_msg():", exc)
                    break

            ahora = _ticks_ms()
            if _ticks_diff(ahora, ultimo_ping) >= config.T_KEEPALIVE_PING_MS:
                cliente.ping()
                ultimo_ping = ahora

            _sleep_ms(100)

        print("-" * 68)
        print("TEST 04 FINALIZADO (broker: {}). Mensajes recibidos: {}.".format(
            broker, len(recibidos)
        ))
    except KeyboardInterrupt:
        print("\nTEST 04 interrumpido por el usuario.")
    finally:
        try:
            cliente.disconnect()
            print("Cliente MQTT desconectado limpiamente.")
        except Exception:
            pass


if __name__ == "__main__":
    main()
