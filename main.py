from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import psycopg2
from psycopg2.extras import RealDictCursor
from fastapi import UploadFile, File, Form
import os
import shutil

app = FastAPI()

# Permitir que el archivo index.html local o de Netlify se comunique con el servidor
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# --- CONEXIÓN A LA BASE DE DATOS EN LA NUBE ---
DATABASE_URL = "postgresql://neondb_owner:npg_5xeVZa6qEDJY@ep-delicate-voice-acylz3cw-pooler.sa-east-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require"

def obtener_conexion():
    return psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor)

# Modelos de datos para recibir información desde la página web
class LoginRequest(BaseModel):
    email: str
    password: str

class AccesorioRequest(BaseModel):
    codigo: str
    nombre: str
    tipo: str
    marca_modelo: str
    cantidad: int
    ubicacion: str
    usuario_nombre: str

class UbicacionRequest(BaseModel):
    ubicacion: str

class EstadoRequest(BaseModel):
    estado: str
    usuario_nombre: str

@app.get("/")
def raiz():
    return {"mensaje": "Servidor de Gestión de Activos funcionando"}

@app.get("/api/test-db")
def probar_db():
    try:
        conn = obtener_conexion()
        conn.close()
        return {"estado": "Éxito", "mensaje": "Base de datos conectada correctamente."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# --- RUTA DE LOGIN REAL ---
@app.post("/api/login")
def login(datos: LoginRequest):
    conn = obtener_conexion()
    cursor = conn.cursor()
    # AHORA PEDIMOS TAMBIÉN EL ÁREA ASIGNADA
    cursor.execute("SELECT nombre, rol, area_asignada FROM Usuarios WHERE email = %s AND password_hash = %s", 
                   (datos.email, datos.password))
    usuario = cursor.fetchone()
    cursor.close()
    conn.close()
    
    if usuario:
        # Si el área es nula por alguna razón, le ponemos "Todas" por seguridad
        area = usuario["area_asignada"] if usuario["area_asignada"] else "Todas"
        return {"nombre": usuario["nombre"], "rol": usuario["rol"], "area": area}
    else:
        raise HTTPException(status_code=401, detail="Credenciales incorrectas")

# --- RUTA PARA OBTENER TODOS LOS ACCESORIOS ---
@app.get("/api/accesorios")
def listar_accesorios():
    conn = obtener_conexion()
    cursor = conn.cursor()
    # Traemos los accesorios ordenados por el más reciente
    cursor.execute("SELECT * FROM Accesorios ORDER BY id DESC")
    accesorios = cursor.fetchall()
    cursor.close()
    conn.close()
    return accesorios

# --- RUTA PARA GUARDAR UN NUEVO ACCESORIO CON CRITICIDAD AUTOMÁTICA ---
@app.post("/api/accesorios")
def guardar_accesorio(datos: AccesorioRequest):
    try:
        conn = obtener_conexion()
        cursor = conn.cursor()
        
        # Buscamos el ID del usuario usando su nombre
        cursor.execute("SELECT id FROM Usuarios WHERE nombre = %s", (datos.usuario_nombre,))
        user = cursor.fetchone()
        user_id = user['id'] if user else None

        # MAPEO DE CRITICIDAD: Asigna un porcentaje automático según el tipo de accesorio
        criticidad_por_defecto = {
            "Cable": 85,      #Alta criticidad (ej. transmisión de señales ECG)
            "Sensor": 80,     #Alta criticidad (ej. saturación de oxígeno SpO2)
            "Circuito": 95,   #Ultra criticidad (ej. circuitos de ventilación mecánica)
            "Manguito": 65    #Criticidad media (ej. presión no invasiva NIBP)
        }
        
        # Si el tipo no coincide con ninguno, le asigna 70% por defecto
        nivel_crit = criticidad_por_defecto.get(datos.tipo, 70)

        # Insertamos incluyendo la columna nivel_criticidad
        cursor.execute(
            """INSERT INTO Accesorios (codigo, nombre, tipo, marca_modelo, cantidad, ubicacion, nivel_criticidad, usuario_registro_id)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id;""",
            (datos.codigo, datos.nombre, datos.tipo, datos.marca_modelo, datos.cantidad, datos.ubicacion, nivel_crit, user_id)
        )
        nuevo_id = cursor.fetchone()['id']
        conn.commit()
        cursor.close()
        conn.close()
        return {"estado": "Éxito", "id_registrado": nuevo_id}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    
# --- RUTA PARA ELIMINAR UN ACCESORIO DE LA BASE DE DATOS ---
@app.delete("/api/accesorios/{codigo}")
def eliminar_accesorio(codigo: str):
    try:
        conn = obtener_conexion()
        cursor = conn.cursor()
        # Borramos el accesorio que coincida con el código único
        cursor.execute("DELETE FROM Accesorios WHERE codigo = %s", (codigo,))
        conn.commit()
        cursor.close()
        conn.close()
        return {"estado": "Éxito", "mensaje": f"Accesorio {codigo} eliminado correctamente"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# --- RUTA PARA MODIFICAR LA UBICACIÓN DE UN ACCESORIO ---
@app.put("/api/accesorios/{codigo}/ubicacion")
def actualizar_ubicacion(codigo: str, datos: UbicacionRequest):
    try:
        conn = obtener_conexion()
        cursor = conn.cursor()
        # Modificamos la columna ubicación del accesorio correspondiente
        cursor.execute(
            "UPDATE Accesorios SET ubicacion = %s WHERE codigo = %s",
            (datos.ubicacion, codigo)
        )
        conn.commit()
        cursor.close()
        conn.close()
        return {"estado": "Éxito", "mensaje": f"Ubicación de {codigo} actualizada"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# --- RUTA PARA CALCULAR EN TIEMPO REAL LOS KPIS DE TRAZABILIDAD (FUSIONADA) ---
@app.get("/api/kpis/graficos")
def obtener_datos_graficos():
    try:
        conn = obtener_conexion()
        cursor = conn.cursor()

        # 1. Indicadores Generales (Corregido: Usa AVG y SUM condicional correctamente)
        cursor.execute("""
            SELECT 
                COALESCE(AVG(nivel_criticidad), 0) as criticidad_global,
                COALESCE(SUM(CASE WHEN estado = 'Inoperativo' THEN 1 ELSE 0 END) * 100.0 / NULLIF(COUNT(*), 0), 0) as inoperatividad_global
            FROM Accesorios
        """)
        general = cursor.fetchone()

        # 2. Desglose detallado por tipo DENTRO de la UPSS: UCI
        cursor.execute("""
            SELECT 
                tipo,
                COUNT(*) as cantidad_total,
                COALESCE(AVG(nivel_criticidad), 70) as promedio_criticidad,
                COALESCE(SUM(CASE WHEN estado = 'Inoperativo' THEN 1 ELSE 0 END) * 100.0 / NULLIF(COUNT(*), 0), 0) as porc_inoperativos
            FROM Accesorios 
            WHERE UPPER(TRIM(ubicacion)) = 'UCI'
            GROUP BY tipo;
        """)
        datos_uci = cursor.fetchall()

        # 3. Cálculo matemático del MTTR real en horas (Lógica original de ingeniería conservada)
        cursor.execute("""
            SELECT COALESCE(EXTRACT(EPOCH FROM AVG(fecha_fin - fecha_inicio))/3600.0, 0) as mttr_horas
            FROM Historial_Eventos
            WHERE tipo_evento = 'Falla Reportada' AND fecha_fin IS NOT NULL;
        """)
        mttr_data = cursor.fetchone()
        mttr_real = round(float(mttr_data['mttr_horas']), 3)

        cursor.close()
        conn.close()

        # Empaquetamos todo de manera limpia
        return {
            "general": {
                "criticidad": round(float(general["criticidad_global"]), 1),
                "inoperatividad": round(float(general["inoperatividad_global"]), 1),
                "tasa_fallas": 12.5, # Placeholder para futuras expansiones
                "mttr": mttr_real    
            },
            "uci": datos_uci
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    
# --- RUTA PARA CAMBIAR EL ESTADO (OPERATIVIDAD Y EVENTOS) ---
@app.put("/api/accesorios/{codigo}/estado")
def actualizar_estado(codigo: str, datos: EstadoRequest):
    try:
        conn = obtener_conexion()
        cursor = conn.cursor()

        # 1. Buscamos el ID interno del accesorio y su estado actual
        cursor.execute("SELECT id, estado FROM Accesorios WHERE codigo = %s", (codigo,))
        acc = cursor.fetchone()
        if not acc:
            raise HTTPException(status_code=404, detail="Accesorio no encontrado")
        
        estado_anterior = acc['estado']

        cursor.execute("SELECT id FROM Usuarios WHERE nombre = %s", (datos.usuario_nombre,))
        user = cursor.fetchone()
        user_id = user['id'] if user else None

        # 2. Actualizamos el estado en el inventario principal
        cursor.execute("UPDATE Accesorios SET estado = %s WHERE codigo = %s", (datos.estado, codigo))

        # 3. LÓGICA DE INGENIERÍA CLÍNICA PARA EL MTTR (Cronómetro)
        if datos.estado == 'Inoperativo' and estado_anterior != 'Inoperativo':
            # Se reporta una falla: Abrimos un evento (Inicia el reloj de inoperatividad)
            cursor.execute("""
                INSERT INTO Historial_Eventos (accesorio_id, tipo_evento, detalles, registrado_por)
                VALUES (%s, 'Falla Reportada', 'Equipo reportado como Inoperativo', %s)
            """, (acc['id'], user_id))

        elif datos.estado in ['En uso', 'Almacén'] and estado_anterior == 'Inoperativo':
            # El equipo fue reparado: Cerramos el evento de falla (Se detiene el reloj)
            cursor.execute("""
                UPDATE Historial_Eventos
                SET fecha_fin = CURRENT_TIMESTAMP, 
                    detalles = detalles || ' | Reparado y devuelto a ' || %s
                WHERE accesorio_id = %s AND fecha_fin IS NULL AND tipo_evento = 'Falla Reportada'
            """, (datos.estado, acc['id']))

        conn.commit()
        cursor.close()
        conn.close()
        return {"estado": "Éxito", "mensaje": f"Estado de {codigo} actualizado a {datos.estado}"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    
# Carpeta local en el servidor donde se almacenarán físicamente los PDFs y Word
CARPETA_ALMACENAMIENTO = "reportes_firmados"
os.makedirs(CARPETA_ALMACENAMIENTO, exist_ok=True)

# --- RUTA PARA CARGAR Y GUARDAR UN REPORTE EXTERNO (.DOCX o .PDF) ---
@app.post("/api/reportes/subir")
async def subir_reporte_externo(
    file: UploadFile = File(...), 
    usuario_nombre: str = Form(...)
):
    try:
        # 1. Validar la extensión del archivo
        extension = file.filename.split(".")[-1].lower()
        if extension not in ["pdf", "docx", "doc"]:
            raise HTTPException(status_code=400, detail="Formato no permitido. Solo se aceptan archivos .pdf o .docx")

        conn = obtener_conexion()
        cursor = conn.cursor()

        # 2. Buscar el ID del usuario que sube el archivo
        cursor.execute("SELECT id FROM Usuarios WHERE nombre = %s", (usuario_nombre,))
        user = cursor.fetchone()
        user_id = user['id'] if user else None

        # 3. Generar un nombre único para evitar que archivos con el mismo nombre se sobreescriban
        timestamp_str = os.urandom(4).hex() # Código aleatorio corto
        nombre_guardado = f"doc_{timestamp_str}_{file.filename}"
        ruta_final = os.path.join(CARPETA_ALMACENAMIENTO, nombre_guardado)

        # 4. Guardar físicamente el archivo en el disco del servidor
        with open(ruta_final, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

        # 5. Registrar los metadatos en PostgreSQL
        cursor.execute(
            """INSERT INTO Reportes_Guardados (nombre_original, nombre_guardado, formato, subido_por)
               VALUES (%s, %s, %s, %s) RETURNING id;""",
            (file.filename, nombre_guardado, extension, user_id)
        )
        nuevo_id = cursor.fetchone()['id']
        conn.commit()
        
        cursor.close()
        conn.close()

        return {
            "estado": "Éxito", 
            "mensaje": "Archivo guardado correctamente en el repositorio",
            "id_registro": nuevo_id
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))