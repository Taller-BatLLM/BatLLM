# Trazas V3 y Game Analyzer - Acuerdo

## 1. Objetivo y reparto de trabajo

Incorporar soporte para trazas V3 desde el juego y en Game Analyzer, conservando las funcionalidades actuales de V2 y aprovechando la información adicional de V3.

- **Alan:** generación de trazas V3 desde el juego.
- **Agustín:** carga, reproducción, análisis y visualización de trazas V3 en Game Analyzer, sin volver a invocar los modelos.

## 2. Criterios de diseño compartidos

- Separar la lógica de generación, carga y análisis de los componentes específicos de Kivy, para facilitar su reutilización en una eventual interfaz web.
- Mantener una interfaz de análisis accesible, con los detalles técnicos en una sección avanzada.

## 3. Información a conservar y aprovechar

**Base V2:** prompts, respuestas, comandos, estados, reglas, reproducción y metadatos del modelo. Mantener la compatibilidad con V2.

**Información adicional de V3:**

- Instrucciones de sistema, historial y solicitud completa (`full`).
- Estado suministrado al modelo, amplificación de prompts y contextos compartidos o independientes.
- Latencias, intentos y errores.
- Hashes de integridad, versiones de dependencias y commit de BatLLM.

Contemplar los modos `full`, `redacted` y `hashed`; comenzar por `full` y respetar las restricciones de cada modo.

## 4. Contrato de generación y lectura

Partir de Research y conservar el esquema formal V3. Los siguientes campos constituyen una propuesta de línea de base, ajustable de común acuerdo.

### Consideraciones sobre la pestaña Model de Game Analyzer

Los siguientes apartados se refieren específicamente a la información de los modelos y sus invocaciones, tomando como referencia la pestaña Model del Analyzer actual. Se busca conservar la información de V2 y ampliarla con nuevos datos, sin modificar el esquema formal de V3 ni definir todavía dónde se visualizarán esos datos.

#### Información procedente de V2

**Mantener los campos existentes:**

- `requested_model`: modelo solicitado.
- `endpoint`: dirección del servicio.

**Incorporar o completar:**

- `last_served_model`: último modelo efectivamente utilizado.
- `request_timeout`: tiempo máximo de solicitud (segundos).
- `warmup_timeout`: tiempo máximo de inicialización (segundos).
- Configuración, cuando corresponda:
  - `path`
  - `num_ctx`
  - `num_predict`
  - `num_thread`
  - `max_tokens`
  - `temperature`
  - `top_k`
  - `top_p`
- `provider_metadata`: metadatos adicionales del proveedor.

#### Información nueva propuesta para V3

- `max_attempts` (entero): máximo de intentos configurado.
- Por jugada, registrar los datos de la respuesta del último intento, cuando estén disponibles:
  - `served_model` (texto): modelo efectivo.
  - `finish_reason` (texto): motivo de finalización.
  - `response_complete` (booleano): indicador de completitud.
  - `input_tokens` (entero): tokens de entrada.
  - `output_tokens` (entero): tokens de salida.

#### Ubicación inicial propuesta

- `model_provenance`: datos generales y configuración.
- `request.payload.options`: opciones realmente enviadas.
- `model_provenance.invocations[play_id]`: nuevos metadatos por jugada.

No agregar campos a la estructura cerrada de cada jugada. Respetar las restricciones de privacidad y representar los datos no disponibles mediante omisión o `null`, sin valores supuestos.

Queda pendiente confirmar cómo obtener los datos adicionales y su disponibilidad según el proveedor. Su registro no obliga a visualizarlos en la primera versión.

---

**Referencias** — `Taller-BatLLM/BatLLM` (`main`):

- [`src/game/research_runtime.py`](https://github.com/Taller-BatLLM/BatLLM/blob/main/src/game/research_runtime.py)
- [`src/game/session_v3.py`](https://github.com/Taller-BatLLM/BatLLM/blob/main/src/game/session_v3.py)
- [`src/analyzer_model.py`](https://github.com/Taller-BatLLM/BatLLM/blob/main/src/analyzer_model.py)
- [`research/urucon2026/schema/batllm-session-v3.schema.json`](https://github.com/Taller-BatLLM/BatLLM/blob/main/research/urucon2026/schema/batllm-session-v3.schema.json)
