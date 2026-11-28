# =============================================================================
#  PROYECTO FINAL - CIUDAD INTELIGENTE (ESP32, MICROPYTHON Y MQTT)
#  Laboratorio de Arquitectura de Hardware - Politecnico Colombiano JIC
#  Grupo: TMV                      Semestre: 2026-2
#
#  Archivo: Final/tests/test_mqtt_e2e.py
#  Prueba End-to-End (E2E) contra la simulacion en vivo de Wokwi (o ESP32 real)
#  usando el broker MQTT real (broker.emqx.io:1883).
#
#  Ejecucion:
#      uv run --with paho-mqtt Final/tests/test_mqtt_e2e.py
# =============================================================================

import argparse
import queue
import sys
import time
import uuid
from pathlib import Path

import paho.mqtt.client as mqtt

# Importar constantes oficiales del contrato desde Final/firmware/config.py
FIRMWARE_DIR = Path(__file__).resolve().parent.parent / "firmware"
sys.path.insert(0, str(FIRMWARE_DIR))
import config  # noqa: E402


class MqttE2EClient:
    """Cliente de prueba sincrono sobre paho-mqtt para verificar ecos del ESP32."""

    def __init__(self, broker: str, port: int):
        self.broker = broker
        self.port = port
        self.client_id = f"tmv-e2e-{uuid.uuid4().hex[:8]}"
        self.connected = False
        self.messages: queue.Queue[tuple[str, str, bool, float]] = queue.Queue()
        self.latest: dict[str, str] = {}

        if hasattr(mqtt, "CallbackAPIVersion"):
            self.client = mqtt.Client(
                callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
                client_id=self.client_id,
            )
            self.client.on_connect = self._on_connect_v2
        else:
            self.client = mqtt.Client(client_id=self.client_id)
            self.client.on_connect = self._on_connect_v1

        self.client.on_message = self._on_message

    def _on_connect_v2(self, client, userdata, flags, reason_code, properties):
        if reason_code == 0:
            self.connected = True
            for topic in config.TOPICOS_PUBLICACION:
                client.subscribe(topic)

    def _on_connect_v1(self, client, userdata, flags, rc):
        if rc == 0:
            self.connected = True
            for topic in config.TOPICOS_PUBLICACION:
                client.subscribe(topic)

    def _on_message(self, client, userdata, msg):
        payload = msg.payload.decode("utf-8", errors="replace").strip()
        self.latest[msg.topic] = payload
        self.messages.put((msg.topic, payload, bool(msg.retain), time.monotonic()))

    def connect(self, timeout: float = 10.0):
        self.client.connect(self.broker, self.port, keepalive=60)
        self.client.loop_start()
        deadline = time.monotonic() + timeout
        while not self.connected and time.monotonic() < deadline:
            time.sleep(0.1)
        if not self.connected:
            raise TimeoutError(
                f"No se pudo conectar al broker {self.broker}:{self.port} en {timeout}s"
            )

    def close(self):
        self.client.loop_stop()
        self.client.disconnect()

    def drain(self):
        """Descarta mensajes encolados previos para esperar ecos frescos."""
        while True:
            try:
                self.messages.get_nowait()
            except queue.Empty:
                break

    def publish(self, topic: str, payload: str):
        info = self.client.publish(topic, payload, qos=0, retain=False)
        info.wait_for_publish(timeout=5.0)

    def wait_for(
        self,
        topic: str,
        expected: str | None = None,
        timeout: float = 8.0,
        ignore_retained: bool = False,
    ) -> str:
        """Espera un mensaje en `topic` que cumpla `expected` (o cualquiera si None)."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            remaining = max(0.05, deadline - time.monotonic())
            try:
                msg_topic, payload, retain, _ = self.messages.get(timeout=min(0.25, remaining))
            except queue.Empty:
                continue
            if msg_topic != topic:
                continue
            if ignore_retained and retain:
                continue
            if expected is None or payload == expected:
                return payload
        raise TimeoutError(
            f"Timeout ({timeout}s) esperando topic='{topic}' expected='{expected}'. "
            f"Ultimo visto: {self.latest.get(topic)!r}"
        )


def run_suite(broker: str, port: int, timeout: float) -> int:
    print(f"=== Prueba MQTT E2E Ciudad Inteligente ({broker}:{port}) ===")
    cli = MqttE2EClient(broker, port)
    results: list[tuple[str, bool, str]] = []

    try:
        cli.connect(timeout=timeout)
        print(f"[OK] Conectado como {cli.client_id}")
        # Dar 0.8 s para recibir mensajes retenidos iniciales y limpiar cola
        time.sleep(0.8)
        cli.drain()

        # 1. Telemetria en vivo de gas/porcentaje (no retenido, cada 1.5 s)
        try:
            gas_val = cli.wait_for(
                config.TOPIC_GAS_PORCENTAJE,
                expected=None,
                timeout=timeout,
                ignore_retained=True,
            )
            gas_int = int(gas_val)
            assert 0 <= gas_int <= 100, f"Valor fuera de rango: {gas_int}"
            results.append(("1. Telemetria gas/porcentaje en vivo", True, f"gas={gas_int}%"))
        except Exception as exc:
            results.append(("1. Telemetria gas/porcentaje en vivo", False, str(exc)))
            raise

        # 2. Alumbrado: cambiar a MANUAL y probar ON -> OFF
        try:
            cli.drain()
            cli.publish(config.TOPIC_ALUMBRADO_MODO_SET, config.PAYLOAD_MANUAL)
            modo = cli.wait_for(config.TOPIC_ALUMBRADO_MODO, config.PAYLOAD_MANUAL, timeout=timeout)

            cli.drain()
            cli.publish(config.TOPIC_ALUMBRADO_CMD, config.PAYLOAD_ON)
            est_on = cli.wait_for(config.TOPIC_ALUMBRADO_ESTADO, config.PAYLOAD_ON, timeout=timeout)

            cli.drain()
            cli.publish(config.TOPIC_ALUMBRADO_CMD, config.PAYLOAD_OFF)
            est_off = cli.wait_for(config.TOPIC_ALUMBRADO_ESTADO, config.PAYLOAD_OFF, timeout=timeout)

            results.append((
                "2. Alumbrado MANUAL + ON/OFF",
                True,
                f"modo={modo}, ON={est_on}, OFF={est_off}",
            ))
        except Exception as exc:
            results.append(("2. Alumbrado MANUAL + ON/OFF", False, str(exc)))

        # 3. Alumbrado: volver a AUTO y comprobar que ignora comando manual opuesto
        try:
            cli.drain()
            cli.publish(config.TOPIC_ALUMBRADO_MODO_SET, config.PAYLOAD_AUTO)
            modo_auto = cli.wait_for(config.TOPIC_ALUMBRADO_MODO, config.PAYLOAD_AUTO, timeout=timeout)
            # Esperar estado sincronizado en AUTO (o usar ultimo conocido)
            try:
                est_auto = cli.wait_for(config.TOPIC_ALUMBRADO_ESTADO, None, timeout=2.0)
            except TimeoutError:
                est_auto = cli.latest.get(config.TOPIC_ALUMBRADO_ESTADO, config.PAYLOAD_OFF)

            cmd_opuesto = config.PAYLOAD_OFF if est_auto == config.PAYLOAD_ON else config.PAYLOAD_ON
            cli.drain()
            cli.publish(config.TOPIC_ALUMBRADO_CMD, cmd_opuesto)
            est_confirmado = cli.wait_for(
                config.TOPIC_ALUMBRADO_ESTADO, est_auto, timeout=timeout
            )
            results.append((
                "3. Alumbrado AUTO ignora comando manual",
                True,
                f"modo={modo_auto}, cmd={cmd_opuesto} ignorado -> estado={est_confirmado}",
            ))
        except Exception as exc:
            results.append(("3. Alumbrado AUTO ignora comando manual", False, str(exc)))

        # 4. Alarma sonora preventiva: ON -> OFF
        try:
            cli.drain()
            cli.publish(config.TOPIC_ALARMA_CMD, config.PAYLOAD_ON)
            al_on = cli.wait_for(config.TOPIC_ALARMA_ESTADO, config.PAYLOAD_ON, timeout=timeout)

            time.sleep(0.5)
            cli.drain()
            cli.publish(config.TOPIC_ALARMA_CMD, config.PAYLOAD_OFF)
            al_off = cli.wait_for(config.TOPIC_ALARMA_ESTADO, config.PAYLOAD_OFF, timeout=timeout)

            peligro = cli.latest.get(config.TOPIC_ALARMA_PELIGRO, "N/A")
            results.append((
                "4. Alarma preventiva ON/OFF",
                True,
                f"ON={al_on}, OFF={al_off}, peligro={peligro}",
            ))
        except Exception as exc:
            results.append(("4. Alarma preventiva ON/OFF", False, str(exc)))

    finally:
        cli.close()

    print("\n--- Resumen E2E ---")
    all_ok = True
    for name, ok, detail in results:
        tag = "PASS" if ok else "FAIL"
        print(f"  [{tag}] {name}: {detail}")
        if not ok:
            all_ok = False

    return 0 if all_ok else 1


def main():
    parser = argparse.ArgumentParser(
        description="Prueba MQTT E2E contra simulacion Wokwi / ESP32 Ciudad Inteligente."
    )
    parser.add_argument("--broker", default=config.MQTT_BROKER_PRIMARIO)
    parser.add_argument("--port", type=int, default=config.MQTT_PORT)
    parser.add_argument("--timeout", type=float, default=10.0)
    args = parser.parse_args()
    sys.exit(run_suite(args.broker, args.port, args.timeout))


if __name__ == "__main__":
    main()
