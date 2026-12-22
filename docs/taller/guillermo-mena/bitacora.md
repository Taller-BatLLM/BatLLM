# Bitácora de trabajo

Una fila por sesión de trabajo, de la más antigua a la más reciente. Los detalles que no entran en la tabla (comandos, versiones, dificultades) están en [Notas por sesión](#notas-por-sesión).

**Total acumulado:** _22 h 20 min_ (actualizar en cada entrada)

| Fecha | Horas | Qué se hizo | Dudas |
| --- | --- | --- | --- |
| 2026-10-21 | 1 h 30 min<br>(19:30–21:00) | **Tareas 0 y 1.** Cloné `krahd/BatLLM`, creé el fork y configuré los remotes. Creé el entorno virtual con Python 3.12.10 e instalé las dependencias. Corrí los tests sin Ollama sobre `645189b`: 192 pasan, 2 se omiten, 1 falla ([propuesta 1](errores/propuestas.md)). Instalé Ollama 0.40.8 y descargué `smollm2`, `llama3.2:3b` y `qwen2.5:7b`. | Ninguna |
| 2026-10-22 | 2 h<br>(9:00–11:00) | **Tarea 0.** Creé [`scriptOllama.py`](scripts/scriptOllama.py) (con asistencia de IA) y probé `llama3.2:3b` sin memoria y con memoria, a temperatura 0 ([experimento](experimentos/2026-10-22-tarea0-memoria.md)). Sin memoria el modelo no recordó el nombre; con memoria, sí. Los tokens de entrada crecieron 38 → 110 → 178 → 347 en 4 turnos. Repasé tokens, ventana de contexto, roles, temperatura y la plantilla de chat del modelo. | ¿La mención a la fecha de corte viene de la plantilla o del entrenamiento del modelo? |
| 2026-10-24 | 1 h 30 min<br>(9:00–10:30) | **Tareas 0 y 1.** Actualicé modelito a la 1.4.6 (BatLLM seguía usando la 1.4.5). Leí el paper. | — |
| 2026-10-26 | 4 h 30 min<br>(19:00–23:30) | **Tareas 1, 2 y 4.** Jugué BatLLM y documenté las partidas ([experimento](experimentos/2026-10-26-primera-partida.md), [sesiones guardadas](sesiones/)). Empecé el recorrido del código. | — |
| 2026-10-26 | 1 h 15 min<br>(23:30–00:45) | **Tarea 2.** Completé la tabla del [recorrido 3](recorrido-codigo.md) (`HistoryManager` → Game Analyzer, commit `d86ae05`) y escribí el ejemplo de la jugada `A` → `ERR`. Creé el repositorio `guixe16/Documentos_BatLLM` y subí la bitácora. | — |
| 2026-11-01 | 1 h 45 min<br>(14:45–16:30) | **Tareas 1 y 5.** Actualicé BatLLM al commit `b8a7b91` (modelito 1.4.8). Tests sin Ollama: 312 pasan, 4 se omiten. Medí el problema de la pantalla Settings (con asistencia de IA): el contenido mide 1255 px y la ventana 1009 px, así que la barra de botones queda casi oculta ([propuesta 3](errores/propuestas.md)). | — |
| 2026-11-02 | 20 min<br>(17:40–18:00) | **Tareas 3 y 4.** Revisé qué faltaba para la clase, corregí fechas, tareas y total de la bitácora, y escribí la hipótesis del experimento de la primera partida. | Coordinar con los compañeros qué recorrido cubre cada uno. |
| 2026-11-09 | 30 min<br> | Actualización y subida de documentación al repo. | - |
| 2026-11-10 | 1 h<br> | Fork nuevo, cambio en formato de bitácora y PR creado | - |
| 2026-11-23 | 1 h<br> | Creación de Issue #5. Comienzo de trabajo en fixes de la ventana del programa | - |
| 2026-12-01 | 2 h<br> | Lectura sobre Kivy. Arreglos en pantalla de Settings | - |
| 2026-12-08 | 1 h<br> | Se agrega un mínimo de ventana | - |
| 2026-12-19 | 2 h<br> | Rebase, ajustes en tamaño mínimo, correcciones en título y botones cortados | - |
| 2026-12-20 | 1 h<br> | Tests para los cambios hechos | - |
| 2026-12-21 | 1 h<br> | PR para integrar cambios. Revisión de CI. Elección de contribución principal al proyecto | - |





## Notas por sesión


