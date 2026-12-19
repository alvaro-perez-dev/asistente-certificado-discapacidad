import hmac
import json
import os
import threading
import time
from datetime import date, datetime, timedelta
from functools import wraps
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, Response, jsonify, request, send_from_directory
from flask_cors import CORS
from google import genai

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(dotenv_path=BASE_DIR / ".env")

PANEL_USER = os.getenv("PANEL_USER", "admin")
PANEL_PASSWORD = os.getenv("PANEL_PASSWORD", "")

# Modelo actual recomendado (reemplaza al modelo legado gemini-2.5-flash).
MODELO_GEMINI = "gemini-3.5-flash-lite"
NOTA_GLOSAS = (
    "(Nota: glosas aproximadas como apoyo orientativo; "
    "no reemplazan a un intérprete de LSC)"
)
MAX_HISTORIAL = 10
ROLES_VALIDOS = {
    "usuario": "user_input",
    "asistente": "model_output",
}
CATEGORIAS_DISCAPACIDAD = (
    "Física o motora",
    "Auditiva",
    "Visual",
    "Intelectual",
    "Psicosocial",
    "Múltiple",
    "Sordoceguera",
)
RUTA_ESTADISTICAS = BASE_DIR / "estadisticas.json"
RUTA_CITAS = BASE_DIR / "citas_interprete.json"
DIAS_HABILES_ANTICIPACION = 3
RATE_LIMIT_MAX = 20
RATE_LIMIT_VENTANA_SEGUNDOS = 60
_lock_estadisticas = threading.Lock()
_lock_citas = threading.Lock()
_lock_rate_limit = threading.Lock()
_solicitudes_por_ip: dict[str, list[float]] = {}

# Festivos oficiales de Colombia 2026 y 2027 (incluye Ley 51/1983 Emiliani
# y Ley 2578/2026: Día de Nuestra Señora del Rosario de Chiquinquirá).
FESTIVOS_COLOMBIA: dict[str, str] = {
    # 2026
    "2026-01-01": "Año Nuevo",
    "2026-01-12": "Día de los Reyes Magos",
    "2026-03-23": "Día de San José",
    "2026-04-02": "Jueves Santo",
    "2026-04-03": "Viernes Santo",
    "2026-05-01": "Día del Trabajo",
    "2026-05-18": "Ascensión del Señor",
    "2026-06-08": "Corpus Christi",
    "2026-06-15": "Sagrado Corazón de Jesús",
    "2026-06-29": "San Pedro y San Pablo",
    "2026-07-13": "Virgen de Chiquinquirá",
    "2026-07-20": "Día de la Independencia",
    "2026-08-07": "Batalla de Boyacá",
    "2026-08-17": "Asunción de la Virgen",
    "2026-10-12": "Día de la Raza",
    "2026-11-02": "Todos los Santos",
    "2026-11-16": "Independencia de Cartagena",
    "2026-12-08": "Inmaculada Concepción",
    "2026-12-25": "Navidad",
    # 2027
    "2027-01-01": "Año Nuevo",
    "2027-01-11": "Día de los Reyes Magos",
    "2027-03-22": "Día de San José",
    "2027-03-25": "Jueves Santo",
    "2027-03-26": "Viernes Santo",
    "2027-05-01": "Día del Trabajo",
    "2027-05-10": "Ascensión del Señor",
    "2027-05-31": "Corpus Christi",
    "2027-06-07": "Sagrado Corazón de Jesús",
    "2027-07-05": "San Pedro y San Pablo",
    "2027-07-12": "Virgen de Chiquinquirá",
    "2027-07-20": "Día de la Independencia",
    "2027-08-07": "Batalla de Boyacá",
    "2027-08-16": "Asunción de la Virgen",
    "2027-10-18": "Día de la Raza",
    "2027-11-01": "Todos los Santos",
    "2027-11-15": "Independencia de Cartagena",
    "2027-12-08": "Inmaculada Concepción",
    "2027-12-25": "Navidad",
}

app = Flask(__name__)
CORS(app)


def cargar_conocimiento() -> str:
    """Lee conocimiento.json y lo devuelve formateado para el prompt."""
    ruta = BASE_DIR / "conocimiento.json"
    with ruta.open("r", encoding="utf-8") as archivo:
        datos = json.load(archivo)
    return json.dumps(datos, ensure_ascii=False, indent=2)


CONOCIMIENTO_TEXTO = cargar_conocimiento()


def crear_estadisticas_base() -> dict:
    """Devuelve el diccionario inicial de contadores en cero."""
    return {categoria: 0 for categoria in CATEGORIAS_DISCAPACIDAD}


def guardar_estadisticas(estadisticas: dict) -> None:
    """Guarda los contadores estadísticos en estadisticas.json."""
    with RUTA_ESTADISTICAS.open("w", encoding="utf-8") as archivo:
        json.dump(estadisticas, archivo, ensure_ascii=False, indent=2)


def cargar_estadisticas() -> dict:
    """Lee estadisticas.json (creándolo si no existe) y asegura las 7 categorías."""
    if not RUTA_ESTADISTICAS.exists():
        estadisticas = crear_estadisticas_base()
        guardar_estadisticas(estadisticas)
        return estadisticas

    with RUTA_ESTADISTICAS.open("r", encoding="utf-8") as archivo:
        datos = json.load(archivo)

    if not isinstance(datos, dict):
        datos = {}

    actualizado = False
    estadisticas = {}
    for categoria in CATEGORIAS_DISCAPACIDAD:
        valor = datos.get(categoria, 0)
        if not isinstance(valor, int) or valor < 0:
            valor = 0
            actualizado = True
        elif categoria not in datos:
            actualizado = True
        estadisticas[categoria] = valor

    if actualizado:
        guardar_estadisticas(estadisticas)

    return estadisticas


# Asegura que estadisticas.json exista desde el arranque del servidor.
with _lock_estadisticas:
    cargar_estadisticas()


def es_dia_habil(fecha: date) -> bool:
    """Devuelve True solo si es lunes a viernes y no es festivo oficial en Colombia."""
    return fecha.weekday() < 5 and fecha.isoformat() not in FESTIVOS_COLOMBIA


def sumar_dias_habiles(fecha_inicio: date, dias_habiles: int) -> date:
    """Suma días hábiles (saltando sábados, domingos y festivos de Colombia)."""
    actual = fecha_inicio
    contados = 0
    while contados < dias_habiles:
        actual += timedelta(days=1)
        if es_dia_habil(actual):
            contados += 1
    return actual


def guardar_citas(citas: list) -> None:
    """Guarda la lista de citas de intérprete LSC en citas_interprete.json."""
    with RUTA_CITAS.open("w", encoding="utf-8") as archivo:
        json.dump(citas, archivo, ensure_ascii=False, indent=2)


def cargar_citas() -> list:
    """Lee citas_interprete.json (creándolo como [] si no existe)."""
    if not RUTA_CITAS.exists():
        guardar_citas([])
        return []

    with RUTA_CITAS.open("r", encoding="utf-8") as archivo:
        datos = json.load(archivo)

    if not isinstance(datos, list):
        guardar_citas([])
        return []

    return datos


def generar_radicado(citas: list) -> str:
    """Genera un radicado consecutivo con formato LSC-YYYY-001."""
    anio = datetime.now().year
    prefijo = f"LSC-{anio}-"
    max_numero = 0
    for cita in citas:
        if not isinstance(cita, dict):
            continue
        radicado = cita.get("radicado", "")
        if isinstance(radicado, str) and radicado.startswith(prefijo):
            sufijo = radicado[len(prefijo):]
            if sufijo.isdigit():
                max_numero = max(max_numero, int(sufijo))
    return f"{prefijo}{max_numero + 1:03d}"


def verificar_rate_limit(ip: str) -> bool:
    """Permite hasta 20 solicitudes por minuto por IP en memoria."""
    ahora = time.monotonic()
    limite_inferior = ahora - RATE_LIMIT_VENTANA_SEGUNDOS
    with _lock_rate_limit:
        marcas = _solicitudes_por_ip.get(ip, [])
        marcas = [t for t in marcas if t > limite_inferior]
        if len(marcas) >= RATE_LIMIT_MAX:
            _solicitudes_por_ip[ip] = marcas
            return False
        marcas.append(ahora)
        _solicitudes_por_ip[ip] = marcas
        return True


# Asegura que citas_interprete.json exista desde el arranque del servidor.
with _lock_citas:
    cargar_citas()


def obtener_cliente_gemini() -> genai.Client:
    """Crea el cliente oficial de Google GenAI usando la API key de .env."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key or api_key == "tu_api_key_aqui":
        raise ValueError(
            "GEMINI_API_KEY no está configurada en el archivo .env."
        )
    return genai.Client(api_key=api_key)


def construir_system_prompt(modo_glosas: bool) -> str:
    """Construye las instrucciones estrictas del agente según el modo de respuesta."""
    reglas_base = (
        "Eres un asistente virtual orientativo sobre el trámite del Certificado de "
        "Discapacidad en Colombia.\n\n"
        "REGLAS ESTRICTAS:\n"
        "1. Responde ÚNICAMENTE usando la información de la BASE DE CONOCIMIENTO.\n"
        "2. Si el usuario pregunta algo que no aparece en la BASE DE CONOCIMIENTO, "
        "di claramente que no tienes esa información y sugiérele consultar con la "
        "Secretaría de Salud de su municipio.\n"
        "3. NO inventes requisitos, pasos, costos, tiempos ni leyes.\n"
        "4. Cuando el usuario pregunte por cita con intérprete de LSC, recuerda siempre "
        "que debe solicitarse con al menos 3 días hábiles de anticipación (nunca el mismo día).\n\n"
    )

    if modo_glosas:
        # ---------------------------------------------------------------------
        # GUÍA DE REFERENCIA: REGLAS REFINADAS DE GLOSAS LSC (para futuros proyectos)
        # 1. Verbos ser/estar tácitos: prohibido escribir "ser" o "estar"
        #    (ej. "Yo sordo", nunca "Yo sordo ser";
        #    "Certificado discapacidad documento público", nunca "documento público ser").
        # 2. Terminología actualizada: usar siempre "persona con discapacidad";
        #    nunca "en condición de discapacidad" ni "discapacitado".
        # 3. Mayúsculas naturales: NO escribir todo en MAYÚSCULAS; usar minúsculas
        #    y mayúsculas solo al inicio de línea/frase, en siglas (EPS, IPS, CIE-10,
        #    RLCPD, LSC) o nombres propios (Colombia).
        # 4. Formato visual con viñetas (•): no agrupar en bloque pegado; una idea
        #    corta y escaneable por viñeta.
        # 5. Orden lógico visual LSC: Tiempo + Lugar + Sujeto/Tema + Objeto +
        #    Verbo en infinitivo, sin artículos ni preposiciones innecesarias,
        #    con "no" al final en negaciones y partícula interrogativa al final
        #    en preguntas.
        # 6. Negritas en etiquetas: usar **...** en títulos, pasos o etiquetas
        #    al inicio de cada viñeta (ej. • **Paso 1:** ..., • **Requisitos:** ...,
        #    • **Costo:** ..., • **Cita intérprete LSC:** ...).
        # 7. Ejemplos de referencia:
        #    - Identidad: Yo sordo.
        #    - Qué es:
        #      • Colombia certificado discapacidad documento público.
        #      • Persona con discapacidad acreditar.
        #      • Equipo multidisciplinario valoración clínica realizar.
        #      • Información registro RLCPD ingresar.
        #    - Costo:
        #      • Trámite certificado discapacidad Colombia gratis.
        #      • Entidad, IPS o intermediario dinero cobrar no.
        # 8. Cierre obligatorio:
        #    (Nota: glosas aproximadas como apoyo orientativo; no reemplazan a un intérprete de LSC)
        # ---------------------------------------------------------------------
        formato = (
            "MODO DE RESPUESTA ACTIVO: Glosas aproximadas a LSC (Lengua de Señas Colombiana).\n"
            "- Verbos ser/estar tácitos (PROHIBIDO escribir 'ser' o 'estar'): en LSC estos verbos no se expresan. "
            "Ejemplo correcto: 'Yo sordo' (nunca 'Yo sordo ser'). "
            "Ejemplo correcto: 'Certificado discapacidad documento público' (nunca 'documento público ser').\n"
            "- Terminología actualizada: usa siempre 'persona con discapacidad'; "
            "nunca uses 'en condición de discapacidad' ni 'discapacitado'.\n"
            "- Uso de mayúsculas natural: NO escribas todo en MAYÚSCULAS. Escribe en minúsculas y usa "
            "mayúsculas solo cuando sea pertinente (inicio de línea/frase, siglas como EPS, IPS, CIE-10, "
            "RLCPD, LSC, o nombres propios como Colombia).\n"
            "- Formato visual con viñetas (bullets): no pongas todo en un bloque pegado. "
            "Separa las ideas en viñetas ('•'), igual de claro y escaneable que una respuesta en español, "
            "con una idea corta por viñeta.\n"
            "- Negritas en etiquetas o pasos: usa negrita ('**...**') en los títulos, pasos o etiquetas "
            "al inicio de cada viñeta, igual que en español "
            "(ej. '• **Paso 1:** ...', '• **Requisitos:** ...', '• **Costo:** ...', "
            "'• **Cita intérprete LSC:** ...').\n"
            "- Orden lógico visual LSC: mantén estructura clara "
            "(Tiempo + Lugar + Sujeto/Tema + Objeto + Verbo en infinitivo), "
            "sin artículos ni preposiciones innecesarias, con 'no' al final en negaciones "
            "y la partícula interrogativa al final en preguntas.\n"
            "- Mantén la respuesta breve, clara, bien escrita en español (sin errores ortográficos) "
            "y fiel únicamente a la BASE DE CONOCIMIENTO.\n\n"
            "EJEMPLOS DE REFERENCIA OBLIGATORIOS:\n"
            "Ejemplo 1 (Identidad):\n"
            "Yo sordo.\n\n"
            "Ejemplo 2 (Qué es):\n"
            "• Colombia certificado discapacidad documento público.\n"
            "• Persona con discapacidad acreditar.\n"
            "• Equipo multidisciplinario valoración clínica realizar.\n"
            "• Información registro RLCPD ingresar.\n\n"
            "Ejemplo 3 (Costo):\n"
            "• Trámite certificado discapacidad Colombia gratis.\n"
            "• Entidad, IPS o intermediario dinero cobrar no.\n\n"
            f"- Agrega al final, en una línea aparte, exactamente esta nota: {NOTA_GLOSAS}\n"
        )
    else:
        formato = (
            "MODO DE RESPUESTA ACTIVO: ESPAÑOL CLARO ESTILO WHATSAPP.\n"
            "- Responde en español claro, breve, cercano y amable, como un mensaje de WhatsApp.\n"
            "- Usa párrafos cortos o viñetas simples si enumeras pasos o requisitos.\n"
        )

    return f"{reglas_base}{formato}\nBASE DE CONOCIMIENTO:\n{CONOCIMIENTO_TEXTO}"


def construir_input_gemini(mensaje: str, historial: list):
    """Construye la entrada para Gemini Interactions API incluyendo los últimos mensajes."""
    recortado = historial[-MAX_HISTORIAL:] if MAX_HISTORIAL > 0 else []
    pasos = []

    for item in recortado:
        if not isinstance(item, dict):
            continue
        rol = item.get("rol")
        texto = item.get("texto")
        tipo_paso = ROLES_VALIDOS.get(rol)
        if not tipo_paso or not isinstance(texto, str) or not texto.strip():
            continue
        pasos.append(
            {
                "type": tipo_paso,
                "content": [{"type": "text", "text": texto.strip()}],
            }
        )

    # Evita iniciar el historial con un turno del modelo si el recorte cayó en medio de un par.
    while pasos and pasos[0]["type"] == "model_output":
        pasos.pop(0)

    if not pasos:
        return mensaje

    pasos.append(
        {
            "type": "user_input",
            "content": [{"type": "text", "text": mensaje}],
        }
    )
    return pasos


def requiere_auth_panel():
    """Valida HTTP Basic Auth para el panel administrativo."""
    if not PANEL_PASSWORD:
        return Response("Configura PANEL_PASSWORD en el entorno", 403)
    auth = request.authorization
    if auth is None or auth.type != "basic":
        return Response(
            "Acceso restringido",
            401,
            {"WWW-Authenticate": 'Basic realm="Panel Administrativo"'},
        )
    usuario_ok = hmac.compare_digest(
        (auth.username or "").encode("utf-8"),
        PANEL_USER.encode("utf-8"),
    )
    clave_ok = hmac.compare_digest(
        (auth.password or "").encode("utf-8"),
        PANEL_PASSWORD.encode("utf-8"),
    )
    if not (usuario_ok and clave_ok):
        return Response(
            "Acceso restringido",
            401,
            {"WWW-Authenticate": 'Basic realm="Panel Administrativo"'},
        )
    return None


def requiere_admin(fn):
    """Decorador que protege rutas administrativas con HTTP Basic Auth."""
    @wraps(fn)
    def envoltura(*args, **kwargs):
        respuesta_error = requiere_auth_panel()
        if respuesta_error is not None:
            return respuesta_error
        return fn(*args, **kwargs)
    return envoltura


@app.get("/")
@app.get("/index.html")
def inicio():
    """Sirve la interfaz principal del chatbot."""
    return send_from_directory(BASE_DIR, "index.html")


@app.route("/panel")
@app.get("/panel.html")
@requiere_admin
def panel():
    """Sirve el panel administrativo de estadísticas y citas."""
    return send_from_directory(BASE_DIR, "panel.html")


@app.post("/chat")
def chat():
    """Recibe {'mensaje': str, 'modo_glosas': bool, 'historial': list opcional} y devuelve {'respuesta': str}."""
    ip_cliente = request.remote_addr or "desconocida"
    if not verificar_rate_limit(ip_cliente):
        return (
            jsonify(
                {
                    "error": (
                        "Has enviado muchos mensajes seguidos. "
                        "Espera un minuto y vuelve a intentar."
                    )
                }
            ),
            429,
        )

    datos = request.get_json(silent=True)
    if not isinstance(datos, dict):
        return jsonify({"error": "El cuerpo de la petición debe ser JSON válido."}), 400

    mensaje = datos.get("mensaje")
    if not isinstance(mensaje, str) or not mensaje.strip():
        return jsonify({"error": "El campo 'mensaje' es obligatorio y debe ser texto."}), 400

    modo_glosas = datos.get("modo_glosas", False)
    if not isinstance(modo_glosas, bool):
        return jsonify({"error": "El campo 'modo_glosas' debe ser booleano (true o false)."}), 400

    historial = datos.get("historial", [])
    if not isinstance(historial, list):
        return jsonify({"error": "El campo 'historial' debe ser una lista de mensajes."}), 400

    for item in historial:
        if not isinstance(item, dict):
            return jsonify({"error": "Cada elemento de 'historial' debe ser un objeto JSON."}), 400
        if item.get("rol") not in ROLES_VALIDOS:
            return jsonify({"error": "Cada mensaje en 'historial' debe tener 'rol' igual a 'usuario' o 'asistente'."}), 400
        if not isinstance(item.get("texto"), str):
            return jsonify({"error": "Cada mensaje en 'historial' debe tener un campo 'texto' de tipo texto."}), 400

    try:
        cliente = obtener_cliente_gemini()
        system_prompt = construir_system_prompt(modo_glosas=modo_glosas)
        entrada_gemini = construir_input_gemini(mensaje.strip(), historial)
        interaccion = cliente.interactions.create(
            model=MODELO_GEMINI,
            system_instruction=system_prompt,
            input=entrada_gemini,
            store=False,
        )
        respuesta = (interaccion.output_text or "").strip()
        if not respuesta:
            respuesta = (
                "No pude generar una respuesta en este momento. "
                "Por favor intenta nuevamente o consulta con la Secretaría de Salud de tu municipio."
            )

        if modo_glosas and NOTA_GLOSAS.lower() not in respuesta.lower():
            respuesta = f"{respuesta}\n{NOTA_GLOSAS}"

        return jsonify({"respuesta": respuesta}), 200
    except ValueError as err:
        return jsonify({"error": str(err)}), 500
    except Exception as err:
        return jsonify({"error": f"Error al consultar el modelo Gemini: {err}"}), 502


@app.post("/registrar-discapacidad")
def registrar_discapacidad():
    """Recibe {'categoria': str}, incrementa su contador en estadisticas.json y devuelve el conteo."""
    datos = request.get_json(silent=True)
    if not isinstance(datos, dict):
        return jsonify({"error": "El cuerpo de la petición debe ser JSON válido."}), 400

    categoria = datos.get("categoria")
    if not isinstance(categoria, str) or categoria not in CATEGORIAS_DISCAPACIDAD:
        return jsonify(
            {
                "error": (
                    "La 'categoria' debe ser una de las 7 opciones válidas: "
                    + ", ".join(CATEGORIAS_DISCAPACIDAD)
                )
            }
        ), 400

    with _lock_estadisticas:
        estadisticas = cargar_estadisticas()
        estadisticas[categoria] += 1
        guardar_estadisticas(estadisticas)

    return jsonify(
        {
            "categoria": categoria,
            "conteo": estadisticas[categoria],
            "estadisticas": estadisticas,
        }
    ), 200


@app.get("/estadisticas")
@requiere_admin
def obtener_estadisticas():
    """Devuelve el contenido actual de estadisticas.json."""
    with _lock_estadisticas:
        estadisticas = cargar_estadisticas()
    return jsonify(estadisticas), 200


@app.post("/solicitar-cita")
def solicitar_cita():
    """Registra una solicitud de cita con intérprete LSC con mínimo 3 días hábiles de anticipación."""
    datos = request.get_json(silent=True)
    if not isinstance(datos, dict):
        return jsonify({"error": "El cuerpo de la petición debe ser JSON válido."}), 400

    nombre = datos.get("nombre")
    if not isinstance(nombre, str) or not nombre.strip():
        return jsonify({"error": "El campo 'nombre' es obligatorio."}), 400

    telefono = datos.get("telefono")
    if not isinstance(telefono, str) or not telefono.strip():
        return jsonify({"error": "El campo 'telefono' es obligatorio."}), 400

    fecha_texto = datos.get("fecha")
    if not isinstance(fecha_texto, str) or not fecha_texto.strip():
        return jsonify({"error": "El campo 'fecha' es obligatorio en formato YYYY-MM-DD."}), 400

    try:
        fecha_solicitada = date.fromisoformat(fecha_texto.strip())
    except ValueError:
        return jsonify({"error": "El campo 'fecha' debe tener formato YYYY-MM-DD válido."}), 400

    fecha_iso = fecha_solicitada.isoformat()
    if not es_dia_habil(fecha_solicitada):
        nombre_festivo = FESTIVOS_COLOMBIA.get(fecha_iso)
        if nombre_festivo:
            mensaje_error = (
                f"No se pueden agendar citas los domingos ni días festivos en Colombia "
                f"(Festivo: {nombre_festivo}). Elige un día hábil."
            )
        elif fecha_solicitada.weekday() == 6:
            mensaje_error = (
                "No se pueden agendar citas los domingos ni días festivos en Colombia. "
                "Elige un día hábil."
            )
        else:
            mensaje_error = (
                "No se pueden agendar citas los sábados, domingos ni días festivos en Colombia. "
                "Elige un día hábil."
            )
        return jsonify({"error": mensaje_error}), 400

    fecha_minima = sumar_dias_habiles(date.today(), DIAS_HABILES_ANTICIPACION)
    if fecha_solicitada < fecha_minima:
        return (
            jsonify(
                {
                    "error": (
                        "La cita con intérprete de LSC debe solicitarse con mínimo "
                        f"{DIAS_HABILES_ANTICIPACION} días hábiles de anticipación "
                        f"(primera fecha disponible: {fecha_minima.isoformat()})."
                    )
                }
            ),
            400,
        )

    with _lock_citas:
        citas = cargar_citas()
        radicado = generar_radicado(citas)
        nueva_cita = {
            "radicado": radicado,
            "nombre": nombre.strip(),
            "telefono": telefono.strip(),
            "fecha": fecha_solicitada.isoformat(),
            "registrada_en": datetime.now().isoformat(timespec="seconds"),
        }
        citas.append(nueva_cita)
        guardar_citas(citas)

    return (
        jsonify(
            {
                "ok": True,
                "radicado": radicado,
                "fecha": fecha_solicitada.isoformat(),
            }
        ),
        200,
    )


@app.get("/citas")
@requiere_admin
def obtener_citas():
    """Devuelve la lista de citas de intérprete LSC guardadas en citas_interprete.json."""
    with _lock_citas:
        citas = cargar_citas()
    return jsonify(citas), 200


@app.get("/festivos")
def obtener_festivos():
    """Devuelve el diccionario oficial de festivos de Colombia (2026 y 2027)."""
    return jsonify(FESTIVOS_COLOMBIA), 200


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
