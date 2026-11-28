# Ciudad Inteligente con ESP32

Maqueta de ciudad inteligente con ESP32 DevKitC, MicroPython y MQTT. Integra control vehicular y peatonal, cuenta regresiva en OLED SH1106, alumbrado automático o manual y monitoreo de gas con buzzer.

- [Contrato, GPIO y tópicos MQTT](Final/CONTRATO_SISTEMA.md)
- [Montaje y calibración en protoboard](Final/hardware/GUIA_MONTAJE_Y_CALIBRACION.md)
- [Montaje en maqueta y pruebas físicas](Final/hardware/GUIA_MAQUETA_Y_PRUEBAS.md)
- [Plan para las imágenes de montaje](Final/hardware/PLAN_IMAGENES_MONTAJE.md)
- [Simulación Wokwi](Final/wokwi/README_WOKWI.md)
- [Configuración de IoT MQTT Panel](Final/dashboard/GUIA_IOT_MQTT_PANEL.md)

## Uso

Copia la plantilla Final/firmware/secrets.example.py como Final/firmware/secrets.py y completa las credenciales en tu equipo. La guía de montaje describe la carga por USB con mpremote y los cuatro scripts de diagnóstico.

Para ejecutar las pruebas de firmware en PC:

    python -B -m unittest discover -s Final/tests -p 'test_[asi]*.py'

La prueba MQTT de extremo a extremo requiere paho-mqtt y un ESP32 o una simulación en ejecución. La validación física y la calibración de los módulos están pendientes.
