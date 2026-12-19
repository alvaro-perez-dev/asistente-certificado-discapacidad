# Asistente Certificado de Discapacidad (Colombia) — MVP con IA y Accesibilidad LSC

Asistente web conversacional construido con **Python (Flask)** y la **API de Google Gemini** para orientar a ciudadanos sobre requisitos, costos, tiempos y pasos del trámite del Certificado de Discapacidad en Colombia (Resolución 1239 de 2022).

🔗 **Demo en vivo:** https://asistente-certificado-discapacidad.onrender.com  
🔒 **Panel administrativo:** `/panel` (protegido mediante HTTP Basic Auth)

---

## ✨ Características y diferenciales

- **Modo Glosas (LSC):** Interruptor que transforma las respuestas del asistente a una estructura aproximada de glosas de Lengua de Señas Colombiana, acompañado de espacio reservado para video de intérprete humano certificado y lectura en voz alta (*Escuchar*).
- **Control de alucinaciones (RAG básico / JSON estructurado):** El modelo responde únicamente a partir de la base de conocimiento local (`conocimiento.json`), evitando inventar requisitos o leyes.
- **Interfaz propia y responsive:** Diseño limpio adaptado a móvil y escritorio con tarjetas en vidrio esmerilado (*glassmorphism*), acentos verde esmeralda y sección de preguntas frecuentes desplegable.
- **Seguridad básica de producción:**
  - Gestión de credenciales mediante variables de entorno (`.env` excluido del repositorio).
  - Protección de rutas administrativas (`/panel`) usando **HTTP Basic Auth** y comparación segura con `hmac.compare_digest`.

---

## 🛠️ Stack tecnológico

- **Backend:** Python, Flask, Flask-CORS, Python-dotenv
- **IA:** Google Gemini API (`google-genai`)
- **Frontend:** HTML5, CSS3, JavaScript (Vanilla)
- **Despliegue y CI/CD:** GitHub + Render

---

## 📂 Estructura del proyecto

```text
├── cerebro.py           # Servidor Flask, conexión a Gemini API y autenticación del panel
├── conocimiento.json    # Base de conocimiento estructurada (Resolución 1239 de 2022)
├── index.html           # Interfaz de chat responsive con Modo Glosas (LSC)
├── panel.html           # Panel administrativo de consultas/citas
├── requirements.txt     # Dependencias de Python
└── .env                 # Variables de entorno (no incluido en el repositorio)
