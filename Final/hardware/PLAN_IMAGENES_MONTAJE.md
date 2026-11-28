# Plan de imágenes del montaje físico

La próxima sesión preparará las imágenes para armar Ciudad Inteligente. Su prioridad es una lámina que permita reproducir el cableado del ESP32 en las protoboards. Las fuentes de trabajo son el [contrato del sistema](../CONTRATO_SISTEMA.md), el [pinout del firmware](../firmware/config.py), la [guía de banco](GUIA_MONTAJE_Y_CALIBRACION.md) y la [guía de maqueta](GUIA_MAQUETA_Y_PRUEBAS.md).

## Lámina principal para la próxima sesión

**Archivo previsto** `06_esp32_protoboard_pin_a_pin.png`

- Pedir una foto cenital y nítida del **ESP32 DevKitC de 38 pines que se va a usar**, con ambos lados de la serigrafía y el USB visibles. Si las placas de los sensores, OLED o buzzer difieren de las guías, usar también fotos de sus conectores. Confirmar el orden de las patas de cada 2N2222 con la referencia de su encapsulado.
- Dibujar una vista cenital de las dos protoboards de 830 puntos, B1 arriba y B2 abajo, con el ESP32 a caballo y el USB a la izquierda. Mostrar el canal central, los rieles exteriores, los cortes de riel que correspondan y las filas y columnas que se usen para indicar agujeros concretos. La posición y numeración de agujeros se fijan después de verificar la placa real.
- Representar el cableado de alimentación completo. Un jumper desde **3V3 a B1**, otro desde **5V/VIN a B2**, y **GND común** entre ambos negativos. Mostrar los puentes de continuidad de cada riel partido únicamente si están presentes en las protoboards del equipo. Etiquetar los ramales hacia OLED, LDR, buzzer, MQ-9 y las dos etapas NPN.
- Dibujar las conexiones de los **17 GPIO** con etiquetas legibles en ambos extremos. Usar un recuadro por ramal para revisar las borneras, las resistencias y el punto de medida sin improvisar al montar.

| Ramal | Señales que debe mostrar |
| --- | --- |
| Semáforos | Principal GPIO23/19/18, secundaria GPIO5/17/16 y peatonal GPIO4/25, en el orden de colores del contrato. Una resistencia por LED y cátodo a GND. |
| OLED y pulsadores | GPIO21 → SDA, GPIO22 → SCL, VCC a 3,3 V y GND. GPIO32 → paso peatonal y GPIO33 → RESET. El otro contacto de cada pulsador va a GND. |
| LED azul y farola | GPIO26 → LED azul, GPIO27 → LED blanco. Mostrar dos etapas 2N2222, con 1 kΩ a la base, 150 Ω por rama de LED, 5 V y retorno a GND. |
| Sensores y buzzer | LDR DO → GPIO35 a 3,3 V. MQ-9 AO → divisor 10 kΩ/10 kΩ → GPIO34, con la alimentación del módulo a 5 V. Buzzer I/O → GPIO15 con alimentación a 3,3 V. |

Crear la lámina con un dibujo técnico controlado y exportarla en PNG de alta resolución. Comprobar que cada cable se pueda seguir desde un pin rotulado hasta su destino, que cada cruce conserve la distinción entre unión y paso, y que el punto de medida del MQ-9 quede accesible. La prueba de lectura es recorrer una conexión de cada ramal y los tres rieles en la imagen sin consultar otra lámina.

## Imágenes complementarias

| Archivo | Qué debe verse | Cómo se comprueba |
| --- | --- | --- |
| `01_vista_maqueta.png` | Referencia visual de una base de 45 × 35 cm con cruce, paso cebra, zona residencial, zona industrial y bahía técnica accesible. Farola y LDR separados, MQ-9 ventilado y pantalla orientada al frente. | Comparar la distribución con la guía de maqueta. Identificarla como referencia ilustrativa. |
| `02_bahia_y_rieles.png` | Vista superior del ESP32 DevKitC de 38 pines entre dos protoboards, USB accesible y rieles separados. Ruteo de los mazos hacia cada zona. | B1 a 3,3 V, B2 a 5 V, GND común. Los números de pin corresponden a la serigrafía del componente real. |
| `03_cruce_oled_y_botones.png` | Ocho LED de tráfico con una resistencia cada uno, OLED SH1106 y pulsadores peatonal y RESET. Mostrar señales, destinos y caminos de retorno a GND. | Comparar los 12 GPIO de esta lámina con `config.py`. Comprobar SDA, SCL y los pulsadores activos en bajo. |
| `04_farola_y_solicitud.png` | Las dos etapas NPN de los LED de 5 V. Indicar ánodo, cátodo, base, colector y emisor, con su resistencia y su riel. | GPIO26 para azul y GPIO27 para blanco. En cada etapa, 1 kΩ en la base, 150 Ω en la rama del LED y emisor a GND. |
| `05_sensores_y_buzzer.png` | Cableado del LDR, MQ-9 y buzzer con detalle del divisor y del punto de medida. | Confirmar las alimentaciones de 3,3/5 V, GPIO35/34/15 y el orden AO → 10 kΩ → nodo ADC → 10 kΩ → GND. |

## Producción y revisión

1. Preparar primero el plano pin a pin del ESP32 y las protoboards. Conservar la orientación del hardware real y usar rojo para 5 V, naranja para 3,3 V y negro para GND. Identificar cada señal por GPIO y por el nombre de su terminal.
2. Usar las imágenes complementarias como referencia para la distribución física y los bloques del circuito. Si se prepara otra vista general, la indicación visual es una maqueta universitaria sobre MDF de 45 × 35 cm, vista elevada desde el frente, con cruce, zona residencial, zona industrial ventilada y bahía con acceso al USB.
3. Verificar los 17 GPIO contra el firmware, la polaridad de los LED y los módulos, los valores de las resistencias y la separación de los rieles. Revisar el orden B/C/E del 2N2222 según su encapsulado real y el punto donde se medirá el nodo ADC antes de conectarlo a GPIO34.
4. Revisar los rótulos y cruces a tamaño de uso. Guardar las imágenes en `hardware/imagenes_montaje/` y las fotos y capturas de las pruebas reales en `reporte/evidencias/`.

El orden de montaje es bahía y rieles, cruce y controles, etapas de LED, sensores y buzzer. Tras las comprobaciones eléctricas de la guía, el ESP32 se puede verificar desde el PC por USB con `mpremote` y los cuatro scripts de banco. Thonny es una opción gráfica para esa misma tarea.
