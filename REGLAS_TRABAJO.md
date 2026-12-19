# REGLAS DE TRABAJO — Estándar de Calidad y Desarrollo

Este documento establece el estándar permanente de calidad, diseño, accesibilidad y rigor técnico aplicable a **todos los proyectos futuros**.

---

## 1. Auditoría obligatoria de puntos ciegos (Cero fisuras)

Antes de dar por cerrada cualquier fase o entrega de código, se deben revisar activamente posibles puntos ciegos y proponer/aplicar solución de inmediato en estas 4 áreas:

- **Negocio y operación:**
  - Que los formularios o solicitudes se guarden de forma real (con número de radicado o registro persistente).
  - Validaciones en **días hábiles** cuando aplique (descartando sábados y domingos).
  - Derivación clara a un humano o canal oficial en casos complejos.
- **Seguridad y privacidad (Ley 1581 de 2012 en Colombia):**
  - Avisos visibles del uso que se dará a los datos personales.
  - Advertencia para no ingresar cédulas, historias clínicas ni datos sensibles en chats públicos.
  - *Rate limiting* básico para proteger los endpoints y APIs.
- **Técnica y despliegue:**
  - Separar toda configuración sensible (API keys, credenciales) en `.env`.
  - Verificar sintaxis y validez antes de entregar (`py_compile` para Python, validación de JSON, sintaxis JS y cierre `</html>`).
  - Prever almacenamiento persistente si la aplicación se despliega en la nube.
- **Accesibilidad e inclusión:**
  - Garantizar alto contraste en textos, bordes y botones.
  - Navegación cómoda sin scroll horizontal forzado.
  - Lectura en voz alta (`SpeechSynthesis`) cuando aporte valor al usuario.
  - Etiquetas claras y semánticas (`aria-label`, `role`, estados de foco) para lectores de pantalla.

---

## 2. Identidad visual y diseño (Firma personal)

- **Vidrio esmerilado (*Glassmorphism*):**
  - Usar superficies translúcidas con desenfoque (`backdrop-filter: blur`), bordes sutiles y sombras suaves para recuadros destacados o de apoyo multimedia.
  - Incluir botón **`Agrandar` / `Reducir`** cuando el recuadro contenga video o contenido visual clave.
- **Organización accesible de botones:**
  - Agrupar siempre con `flex-wrap` para que todos queden visibles y organizados, sin scroll horizontal escondido.
  - Mantener una jerarquía de colores consistente:
    - **Naranja suave:** Acciones o preguntas generales.
    - **Azul destacado:** Acciones prioritarias o agendamiento de citas.
    - **Amarillo / ámbar:** Avisos legales, alertas o información importante.
    - **Verde azulado (*teal*):** Selectores de perfil o categorías.

---

## 3. Estándar lingüístico y de accesibilidad para LSC / Glosas

Cuando un proyecto incluya Lengua de Señas Colombiana (LSC) o modo de glosas:

- **Verbos *ser/estar* tácitos:** Prohibido escribir *"ser"* o *"estar"* de forma forzada (ej. `Yo sordo`, nunca `Yo sordo ser`).
- **Terminología actualizada (enfoque de derechos):** Usar siempre **"persona con discapacidad"**; nunca *"en condición de discapacidad"* ni *"discapacitado"*.
- **Mayúsculas naturales:** Escribir en minúsculas, reservando mayúsculas solo para inicio de frase, siglas (`EPS`, `IPS`, `CIE-10`, `RLCPD`, `LSC`) o nombres propios (`Colombia`).
- **Formato escaneable:** Organizar siempre en **viñetas (`•`) con encabezados o pasos en negrita** (ej. `• **Paso 1:** ...`).
- **Orden lógico visual LSC:** `Tiempo + Lugar + Sujeto/Tema + Objeto + Verbo en infinitivo`, con `no` al final en negaciones y partícula interrogativa al final en preguntas.
- **Nota orientativa obligatoria:** Aclarar que las glosas son un apoyo orientativo y **no reemplazan a un intérprete humano certificado de LSC**.

---

## 4. Rigor normativo y lucha contra la desinformación

- Verificar siempre que cualquier trámite o guía cite la **normativa legal vigente** (en Colombia, para el Certificado de Discapacidad: **Resolución 1197 de 2024** del Ministerio de Salud y Protección Social; nunca la derogada Resolución 1239 de 2022).
- Incluir un acceso visible de **Información importante** cuando el tema sea propenso a mitos o desinformación.

---

## 5. Forma de trabajo por fases

- Ejecutar cambios de forma quirúrgica, sin romper funcionalidades ya aprobadas.
- Verificar siempre el resultado real antes de dar por terminada una fase.
