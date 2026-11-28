# =============================================================================
#  PROYECTO FINAL - CIUDAD INTELIGENTE (ESP32, MICROPYTHON Y MQTT)
#  Laboratorio de Arquitectura de Hardware - Politecnico Colombiano JIC
#  Grupo: TMV                      Semestre: 2026-2
#
#  Archivo: main.py
#  Orquestador principal con bucle cooperativo no bloqueante que integra:
#    - PantallaOLED          (oled_ui.py)
#    - ControladorSemaforo   (semaforo.py)
#    - ControladorAlumbrado  (alumbrado.py)
#    - MonitorAmbiental      (ambiental.py)
#    - GestorMQTT            (mqtt_manager.py)
#
#  Reglas de contrato (CONTRATO_SISTEMA.md):
#    - Cero llamadas bloqueantes a wait_msg() ni sleep() largos.
#    - Pausa cooperativa minima de 10 ms (`T_CICLO_MAIN_MS`).
#    - Credenciales automaticas Wokwi-GUEST cuando `EN_WOKWI` es True.
#    - Publicacion prioritaria inmediata al superar 90% de gas.
#    - Apagado seguro garantizado de LEDs y buzzer en bloque `finally:`.
# =============================================================================

import gc

try:
    import utime as time
except ImportError:
    import time

import config
from alumbrado import ControladorAlumbrado
from ambiental import MonitorAmbiental
from mqtt_manager import GestorMQTT
from oled_ui import PantallaOLED
from semaforo import ControladorSemaforo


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


def _sleep_ms(ms):
    """Pausa cooperativa minima compatible con MicroPython y CPython."""
    if hasattr(time, "sleep_ms"):
        time.sleep_ms(ms)
    else:
        time.sleep(ms / 1000.0)


def _log(*args):
    """Imprime mensajes de diagnostico solo cuando DEPURACION esta activo."""
    if config.DEPURACION:
        print(*args)


def obtener_credenciales_wifi(en_wokwi=None, secrets_mod=None):
    """Resuelve (ssid, password) usando Wokwi-GUEST automaticamente en Wokwi."""
    modo_wokwi = config.EN_WOKWI if en_wokwi is None else bool(en_wokwi)
    sec = secrets_mod
    if sec is None:
        try:
            import secrets as sec  # type: ignore
        except ImportError:
            sec = None

    # En CPython existe un modulo stdlib `secrets` sin WIFI_SSID/WOKWI_SSID
    if sec is not None and not (
        hasattr(sec, "WIFI_SSID") or hasattr(sec, "WOKWI_SSID")
    ):
        sec = None

    if modo_wokwi:
        ssid = (
            getattr(sec, "WOKWI_SSID", "Wokwi-GUEST")
            if sec is not None
            else "Wokwi-GUEST"
        )
        password = (
            getattr(sec, "WOKWI_PASSWORD", "") if sec is not None else ""
        )
        return ssid, password

    if sec is None:
        _log("AVISO: secrets.py no encontrado; WiFi operara sin credenciales.")
        return "", ""

    return getattr(sec, "WIFI_SSID", ""), getattr(sec, "WIFI_PASSWORD", "")


class SistemaCiudadInteligente:
    """Orquestador cooperativo de los 5 subsistemas de la Ciudad Inteligente."""

    def __init__(
        self,
        ahora=None,
        oled=None,
        semaforo=None,
        alumbrado=None,
        ambiental=None,
        mqtt=None,
        en_wokwi=None,
        secrets_mod=None,
        pin_factory=None,
        adc=None,
        buzzer=None,
        display=None,
        wlan=None,
        client_factory=None,
        client_id=None,
    ):
        if ahora is None:
            ahora = _ticks_ms()

        self.oled = (
            oled if oled is not None else PantallaOLED(display=display)
        )
        self.semaforo = (
            semaforo
            if semaforo is not None
            else ControladorSemaforo(ahora=ahora, pin_factory=pin_factory)
        )
        self.alumbrado = (
            alumbrado
            if alumbrado is not None
            else ControladorAlumbrado(ahora=ahora, pin_factory=pin_factory)
        )
        self.ambiental = (
            ambiental
            if ambiental is not None
            else MonitorAmbiental(
                ahora=ahora,
                adc=adc,
                buzzer=buzzer,
                pin_factory=pin_factory,
            )
        )

        if mqtt is not None:
            self.mqtt = mqtt
        else:
            ssid, password = obtener_credenciales_wifi(
                en_wokwi=en_wokwi, secrets_mod=secrets_mod
            )
            self.mqtt = GestorMQTT(
                ssid=ssid,
                password=password,
                on_alumbrado_modo=self.alumbrado.set_modo,
                on_alumbrado_cmd=self.alumbrado.set_manual,
                on_alarma_cmd=self.ambiental.set_alarma_remota,
                wlan=wlan,
                client_factory=client_factory,
                client_id=client_id,
            )

        self._t_telemetria_gas = ahora
        self._t_heartbeat = ahora
        self._t_gc = ahora

    def _publicar_alumbrado(self):
        self.mqtt.publicar(
            config.TOPIC_ALUMBRADO_MODO, self.alumbrado.modo_str(), retain=True
        )
        self.mqtt.publicar(
            config.TOPIC_ALUMBRADO_ESTADO,
            self.alumbrado.estado_str(),
            retain=True,
        )

    def _publicar_alarma(self):
        self.mqtt.publicar(
            config.TOPIC_ALARMA_PELIGRO,
            self.ambiental.peligro_str(),
            retain=True,
        )
        self.mqtt.publicar(
            config.TOPIC_ALARMA_ESTADO,
            self.ambiental.alarma_str(),
            retain=True,
        )

    def _publicar_alerta_prioritaria(self):
        """Prioridad 1: alerta critica inmediata (>90% gas)."""
        self.mqtt.publicar(
            config.TOPIC_ALARMA_PELIGRO,
            self.ambiental.peligro_str(),
            retain=True,
        )
        self.mqtt.publicar(
            config.TOPIC_ALARMA_ESTADO,
            self.ambiental.alarma_str(),
            retain=True,
        )
        self.mqtt.publicar(
            config.TOPIC_GAS_PORCENTAJE,
            self.ambiental.porcentaje(),
            retain=False,
        )

    def _publicar_estado_completo(self, omitir_alarma=False, omitir_gas=False):
        """Sincroniza todos los topicos de estado al conectar o reconectar."""
        self._publicar_alumbrado()
        if not omitir_alarma:
            self._publicar_alarma()
        if not omitir_gas:
            self.mqtt.publicar(
                config.TOPIC_GAS_PORCENTAJE,
                self.ambiental.porcentaje(),
                retain=False,
            )

    def _publicar_heartbeat(self, omitir_alumbrado=False, omitir_alarma=False):
        """Refresca estados retenidos periodicamente (cada 15 s)."""
        if not omitir_alumbrado:
            self._publicar_alumbrado()
        if not omitir_alarma:
            self._publicar_alarma()

    def _despachar_mqtt(self, ahora):
        """Despacha publicaciones MQTT respetando las 3 prioridades del contrato."""
        if not self.mqtt.conectado:
            return

        publico_alumbrado = False
        publico_alarma = False
        publico_gas = False

        # Prioridad 1 (alerta critica inmediata > 90% de gas)
        if self.ambiental.consumir_prioridad():
            self._publicar_alerta_prioritaria()
            self.ambiental.consumir_cambio()
            publico_alarma = True
            publico_gas = True
            self._t_telemetria_gas = ahora
            if not self.mqtt.conectado:
                return

        # Prioridad 2 (reconexion o eventos de cambio locales/remotos)
        if self.mqtt.consumir_recien_conectado():
            self._publicar_estado_completo(
                omitir_alarma=publico_alarma, omitir_gas=publico_gas
            )
            self.alumbrado.consumir_cambio()
            self.ambiental.consumir_cambio()
            publico_alumbrado = True
            publico_alarma = True
            publico_gas = True
            self._t_telemetria_gas = ahora
            self._t_heartbeat = ahora
            return

        if self.alumbrado.consumir_cambio():
            self._publicar_alumbrado()
            publico_alumbrado = True
            if not self.mqtt.conectado:
                return

        if self.ambiental.consumir_cambio():
            if not publico_alarma:
                self._publicar_alarma()
                publico_alarma = True
                if not self.mqtt.conectado:
                    return

        # Prioridad 3 (telemetria periodica cada 1500 ms y heartbeat cada 15000 ms)
        if (
            not publico_gas
            and _ticks_diff(ahora, self._t_telemetria_gas)
            >= config.T_TELEMETRIA_GAS_MS
        ):
            if self.mqtt.publicar(
                config.TOPIC_GAS_PORCENTAJE,
                self.ambiental.porcentaje(),
                retain=False,
            ):
                self._t_telemetria_gas = ahora
            if not self.mqtt.conectado:
                return

        if _ticks_diff(ahora, self._t_heartbeat) >= config.T_HEARTBEAT_ESTADO_MS:
            self._publicar_heartbeat(
                omitir_alumbrado=publico_alumbrado,
                omitir_alarma=publico_alarma,
            )
            self._t_heartbeat = ahora

    def iteracion(self, ahora=None):
        """Ejecuta una vuelta completa no bloqueante del bucle cooperativo."""
        if ahora is None:
            ahora = _ticks_ms()

        # 1. Semaforo (siempre prioritario y fluido)
        self.semaforo.paso(ahora)

        # 2. Alumbrado publico (LDR / modo)
        self.alumbrado.paso(ahora)

        # 3. Monitoreo ambiental y alarma local (MQ-9 / buzzer)
        self.ambiental.paso(ahora)

        # 4. Conectividad WiFi/MQTT no bloqueante (check_msg / ping)
        self.mqtt.paso(ahora)

        # 5. Despacho priorizado de publicaciones MQTT
        self._despachar_mqtt(ahora)

        # 6. Visualizacion OLED con redibujo diferencial
        self.oled.actualizar(
            self.semaforo.etiqueta_oled(),
            self.semaforo.tiempo_restante_s(ahora),
            self.semaforo.peaton_solicitado,
            mqtt_ok=self.mqtt.conectado,
            alerta_gas=self.ambiental.en_peligro(),
        )

        # 7. Gestion periodica de memoria RAM
        if _ticks_diff(ahora, self._t_gc) >= config.T_GC_COLLECT_MS:
            self._t_gc = ahora
            gc.collect()

    def apagar_seguro(self):
        """Apaga todos los actuadores y cierra sesiones al detener el firmware."""
        for accion in (
            self.semaforo.apagar_todo,
            self.alumbrado.apagar,
            self.ambiental.apagar,
            self.mqtt.desconectar,
            self.oled.limpiar,
        ):
            try:
                accion()
            except Exception as exc:
                _log("AVISO: error durante apagado seguro:", exc)


def ejecutar(sistema=None, max_iteraciones=None):
    """Punto de entrada principal con bucle cooperativo y apagado en finally."""
    if sistema is None:
        sistema = SistemaCiudadInteligente()

    iteraciones = 0
    try:
        sistema.oled.mostrar_mensaje("CIUDAD INTELIG.", "Iniciando...")
        _log(
            "SISTEMA: iniciado (EN_WOKWI={}, client_id={})".format(
                config.EN_WOKWI, getattr(sistema.mqtt, "client_id", "N/A")
            )
        )
        while True:
            sistema.iteracion(_ticks_ms())
            iteraciones += 1
            if max_iteraciones is not None and iteraciones >= max_iteraciones:
                break
            _sleep_ms(config.T_CICLO_MAIN_MS)
    except KeyboardInterrupt:
        _log("SISTEMA: detencion solicitada por usuario (KeyboardInterrupt).")
    finally:
        sistema.apagar_seguro()
        _log("SISTEMA: actuadores apagados de forma segura.")


if __name__ == "__main__":
    ejecutar()
