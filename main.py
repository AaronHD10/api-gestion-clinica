from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import psycopg2
from psycopg2.extras import RealDictCursor
from fastapi import UploadFile, File, Form
from fastapi.responses import FileResponse
import os
import shutil

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

DATABASE_URL = "postgresql://neondb_owner:npg_5xeVZa6qEDJY@ep-delicate-voice-acylz3cw-pooler.sa-east-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require"

def obtener_conexion():
    return psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor)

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

class EditarAccesorioRequest(BaseModel):
    nuevo_codigo: str
    nuevo_nombre: str
    nuevo_tipo: str
    nuevo_marca_modelo: str

@app.get("/")
def raiz():
    return {"mensaje": "Servidor de Gestión de Activos funcionando"}

@app.post("/api/login")
def login(datos: LoginRequest):
    conn = obtener_conexion()
    cursor = conn.cursor()
    cursor.execute("SELECT nombre, rol, area_asignada FROM Usuarios WHERE email = %s AND password_hash = %s", 
                   (datos.email, datos.password))
    usuario = cursor.fetchone()
    cursor.close()
    conn.close()
    
    if usuario:
        area = usuario["area_asignada"] if usuario["area_asignada"] else "Todas"
        return {"nombre": usuario["nombre"], "rol": usuario["rol"], "area": area}
    else:
        raise HTTPException(status_code=401, detail="Credenciales incorrectas")

@app.get("/api/accesorios")
def listar_accesorios(area: str = "Todas", nivel: int = 3):
    conn = obtener_conexion()
    cursor = conn.cursor()
    
    # Si el usuario es Nivel 2 o inferior y tiene un área restringida, filtramos en la base de datos
    if nivel <= 2 and area != "Todas":
        cursor.execute("SELECT * FROM Accesorios WHERE ubicacion = %s ORDER BY id DESC", (area,))
    else:
        # Administradores (Nivel 3) o áreas "Todas" ven todo
        cursor.execute("SELECT * FROM Accesorios ORDER BY id DESC")
        
    accesorios = cursor.fetchall()
    cursor.close()
    conn.close()
    return accesorios

@app.post("/api/accesorios")
def guardar_accesorio(datos: AccesorioRequest):
    try:
        conn = obtener_conexion()
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM Usuarios WHERE nombre = %s", (datos.usuario_nombre,))
        user = cursor.fetchone()
        user_id = user['id'] if user else None

        criticidad_por_defecto = { "Cable": 85, "Sensor": 80, "Circuito": 95, "Manguito": 65 }
        nivel_crit = criticidad_por_defecto.get(datos.tipo, 70)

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

@app.delete("/api/accesorios/{codigo}")
def eliminar_accesorio(codigo: str):
    try:
        conn = obtener_conexion()
        cursor = conn.cursor()
        cursor.execute("DELETE FROM Accesorios WHERE codigo = %s", (codigo,))
        conn.commit()
        cursor.close()
        conn.close()
        return {"estado": "Éxito", "mensaje": f"Accesorio {codigo} eliminado correctamente"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.put("/api/accesorios/{codigo}/ubicacion")
def actualizar_ubicacion(codigo: str, datos: UbicacionRequest):
    try:
        conn = obtener_conexion()
        cursor = conn.cursor()
        cursor.execute("UPDATE Accesorios SET ubicacion = %s WHERE codigo = %s", (datos.ubicacion, codigo))
        conn.commit()
        cursor.close()
        conn.close()
        return {"estado": "Éxito"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.put("/api/accesorios/{codigo}")
def editar_accesorio_general(codigo: str, datos: EditarAccesorioRequest):
    try:
        conn = obtener_conexion()
        cursor = conn.cursor()
        cursor.execute(
            """UPDATE Accesorios 
               SET codigo = %s, nombre = %s, tipo = %s, marca_modelo = %s 
               WHERE codigo = %s""",
            (datos.nuevo_codigo, datos.nuevo_nombre, datos.nuevo_tipo, datos.nuevo_marca_modelo, codigo)
        )
        conn.commit()
        cursor.close()
        conn.close()
        return {"estado": "Éxito", "mensaje": "Accesorio actualizado correctamente"}
    except Exception as e:
        raise HTTPException(status_code=400, detail="Error al actualizar. Posible código duplicado.")

# --- RUTA DE KPIS ACTUALIZADA CON LOS 6 INDICADORES DE EVIDENCIA CRÍTICA ---
@app.get("/api/kpis/graficos")
def obtener_datos_graficos(ubicacion: str = "Todas", tipo: str = "Todos", codigo: str = ""):
    try:
        conn = obtener_conexion()
        cursor = conn.cursor()

        where_acc = []
        where_hist = []
        params = []
        
        if ubicacion and ubicacion != "Todas":
            where_acc.append("ubicacion = %s")
            where_hist.append("a.ubicacion = %s")
            params.append(ubicacion)
            
        if tipo and tipo != "Todos":
            where_acc.append("tipo = %s")
            where_hist.append("a.tipo = %s")
            params.append(tipo)
            
        if codigo:
            where_acc.append("(codigo ILIKE %s OR nombre ILIKE %s)")
            where_hist.append("(a.codigo ILIKE %s OR a.nombre ILIKE %s)")
            params.extend([f"%{codigo}%", f"%{codigo}%"])

        filtro_acc_sql = "WHERE " + " AND ".join(where_acc) if where_acc else ""
        filtro_hist_sql = " AND " + " AND ".join(where_hist) if where_hist else ""

        # 1. Base Stats (Para la Evidencia Crítica)
        cursor.execute(f"""
            SELECT 
                COUNT(*) as total_equipos,
                COALESCE(SUM(CASE WHEN estado = 'Inoperativo' THEN 1 ELSE 0 END), 0) as inoperativos,
                COALESCE(SUM(CASE WHEN estado = 'En uso' THEN 1 ELSE 0 END), 0) as en_uso,
                COALESCE(SUM(CASE WHEN estado = 'Almacén' THEN 1 ELSE 0 END), 0) as en_almacen,
                COALESCE(AVG(nivel_criticidad), 0) as criticidad_global
            FROM Accesorios {filtro_acc_sql}
        """, tuple(params))
        base_stats = cursor.fetchone()

        total = base_stats["total_equipos"]
        inop = base_stats["inoperativos"]
        en_uso = base_stats["en_uso"]
        almacen = base_stats["en_almacen"]
        crit = base_stats["criticidad_global"]

        # 2. Historial Stats (Fallas y MTTR)
        cursor.execute(f"""
            SELECT 
                COUNT(h.id) as total_fallas,
                COALESCE(EXTRACT(EPOCH FROM AVG(h.fecha_fin - h.fecha_inicio))/3600.0, 0) as mttr_horas
            FROM Historial_Eventos h JOIN Accesorios a ON h.accesorio_id = a.id
            WHERE h.tipo_evento = 'Falla Reportada' {filtro_hist_sql}
        """, tuple(params))
        hist_stats = cursor.fetchone()
        
        fallas = hist_stats["total_fallas"]
        mttr_real = hist_stats["mttr_horas"]

        # === CÁLCULOS DE EVIDENCIA CRÍTICA MATEMÁTICOS ===
        pct_inoperativos = (inop / total * 100) if total > 0 else 0
        rotacion_pct = (en_uso / total * 100) if total > 0 else 0
        
        # Cobertura: Si hay fallas, estimamos las fallas por día (asumiendo 30 días base de operación). 
        fallas_por_dia = (fallas / 30.0) if fallas > 0 else 0.033 # Por defecto asume 1 falla al mes para no dar error
        cobertura_dias = almacen / fallas_por_dia
        
        tasa_obsolescencia = (almacen / total * 100) if total > 0 else 0

        # 3. Desglose Analítico por Categoría (Gráfico Inferior)
        columna_agrupacion = "tipo" if ubicacion != "Todas" else "ubicacion"
        cursor.execute(f"""
            SELECT {columna_agrupacion} as categoria,
                COALESCE(AVG(nivel_criticidad), 0) as promedio_criticidad,
                COALESCE(SUM(CASE WHEN estado = 'Inoperativo' THEN 1 ELSE 0 END) * 100.0 / NULLIF(COUNT(*), 0), 0) as porc_inoperativos
            FROM Accesorios {filtro_acc_sql} GROUP BY {columna_agrupacion};
        """, tuple(params))
        kpis_desglose = cursor.fetchall()

        cursor.close()
        conn.close()

        tasa_fallas_general = (fallas / total * 100) if total > 0 else 0

        return {
            "general": {
                "criticidad": round(float(crit), 1),
                "inoperatividad": round(pct_inoperativos, 1),
                "tasa_fallas": round(tasa_fallas_general, 1),
                "mttr": round(float(mttr_real), 1), 
                "vida_util": 0 
            },
            "evidencia": {
                "inoperativos_pct": round(pct_inoperativos, 1),
                "mttr_horas": round(float(mttr_real), 1),
                "rotacion_pct": round(rotacion_pct, 1),
                "cobertura_dias": round(cobertura_dias, 0),
                "obsolescencia_pct": round(tasa_obsolescencia, 1),
                "criticidad_idx": round(float(crit), 1)
            },
            "desglose": kpis_desglose, 
            "agrupado_por": columna_agrupacion
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    
@app.put("/api/accesorios/{codigo}/estado")
def actualizar_estado(codigo: str, datos: EstadoRequest):
    try:
        conn = obtener_conexion()
        cursor = conn.cursor()
        cursor.execute("SELECT id, estado FROM Accesorios WHERE codigo = %s", (codigo,))
        acc = cursor.fetchone()
        estado_anterior = acc['estado']

        cursor.execute("SELECT id FROM Usuarios WHERE nombre = %s", (datos.usuario_nombre,))
        user = cursor.fetchone()
        user_id = user['id'] if user else None

        cursor.execute("UPDATE Accesorios SET estado = %s WHERE codigo = %s", (datos.estado, codigo))

        if datos.estado == 'Inoperativo' and estado_anterior != 'Inoperativo':
            cursor.execute("""
                INSERT INTO Historial_Eventos (accesorio_id, tipo_evento, detalles, registrado_por)
                VALUES (%s, 'Falla Reportada', 'Equipo reportado como Inoperativo', %s)
            """, (acc['id'], user_id))
        elif datos.estado in ['En uso', 'Almacén'] and estado_anterior == 'Inoperativo':
            cursor.execute("""
                UPDATE Historial_Eventos SET fecha_fin = CURRENT_TIMESTAMP, 
                    detalles = detalles || ' | Reparado'
                WHERE accesorio_id = %s AND fecha_fin IS NULL AND tipo_evento = 'Falla Reportada'
            """, (acc['id'],))

        conn.commit()
        cursor.close()
        conn.close()
        return {"estado": "Éxito"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

CARPETA_ALMACENAMIENTO = "reportes_firmados"
os.makedirs(CARPETA_ALMACENAMIENTO, exist_ok=True)

@app.post("/api/reportes/subir")
async def subir_reporte_externo(
    file: UploadFile = File(...), 
    usuario_nombre: str = Form(...),
    ubicacion: str = Form(...),
    tipo_accesorio: str = Form(...)
):
    try:
        extension = file.filename.split(".")[-1].lower()
        if extension not in ["pdf", "docx", "doc"]:
            raise HTTPException(status_code=400, detail="Solo se aceptan .pdf o .docx")

        conn = obtener_conexion()
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM Usuarios WHERE nombre = %s", (usuario_nombre,))
        user = cursor.fetchone()
        user_id = user['id'] if user else None

        timestamp_str = os.urandom(4).hex() 
        nombre_guardado = f"doc_{timestamp_str}_{file.filename}"
        ruta_final = os.path.join(CARPETA_ALMACENAMIENTO, nombre_guardado)

        with open(ruta_final, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

        cursor.execute(
            """INSERT INTO Reportes_Guardados (nombre_original, nombre_guardado, formato, subido_por, ubicacion, tipo_accesorio)
               VALUES (%s, %s, %s, %s, %s, %s) RETURNING id;""",
            (file.filename, nombre_guardado, extension, user_id, ubicacion, tipo_accesorio)
        )
        conn.commit()
        cursor.close()
        conn.close()
        return {"estado": "Éxito", "mensaje": "Guardado"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# --- LÓGICA DE REVISIÓN DE REPORTES (RESTRICCIÓN FILTRADA PARA NIVEL 2) ---
@app.get("/api/reportes")
def listar_reportes(ubicacion_usuario: str = "Todas", nivel: int = 3):
    # 1. Bloqueo absoluto para Nivel 0 y 1: No pueden listar nada
    if nivel <= 1:
        return []

    try:
        conn = obtener_conexion()
        cursor = conn.cursor()
        
        query = """
            SELECT r.id, r.nombre_original, r.formato, r.ubicacion, r.tipo_accesorio, 
                   TO_CHAR(r.fecha_subida, 'YYYY-MM-DD HH24:MI') as fecha, u.nombre as subido_por
            FROM Reportes_Guardados r
            LEFT JOIN Usuarios u ON r.subido_por = u.id
        """
        params = []

        # 2. Si es Nivel 2, filtramos la tabla para que solo vea su área asignada o reportes generales ('Todas')
        if nivel == 2 and ubicacion_usuario != "Todas":
            query += " WHERE TRIM(r.ubicacion) = %s OR TRIM(r.ubicacion) = 'Todas'"
            params.append(ubicacion_usuario.strip())

        query += " ORDER BY r.id DESC"

        if params:
            cursor.execute(query, tuple(params))
        else:
            cursor.execute(query)
            
        reportes = cursor.fetchall()
        cursor.close()
        conn.close()
        return reportes
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/reportes/descargar/{reporte_id}")
def descargar_reporte(reporte_id: int):
    conn = obtener_conexion()
    cursor = conn.cursor()
    cursor.execute("SELECT nombre_guardado, nombre_original FROM Reportes_Guardados WHERE id = %s", (reporte_id,))
    reporte = cursor.fetchone()
    cursor.close()
    conn.close()

    if not reporte:
        raise HTTPException(status_code=404, detail="No encontrado")

    ruta_archivo = os.path.join(CARPETA_ALMACENAMIENTO, reporte["nombre_guardado"])
    if not os.path.exists(ruta_archivo):
        raise HTTPException(status_code=404, detail="Archivo físico no existe")

    return FileResponse(path=ruta_archivo, filename=reporte["nombre_original"])

@app.delete("/api/reportes/{reporte_id}")
def eliminar_reporte(reporte_id: int):
    try:
        conn = obtener_conexion()
        cursor = conn.cursor()
        
        cursor.execute("SELECT nombre_guardado FROM Reportes_Guardados WHERE id = %s", (reporte_id,))
        reporte = cursor.fetchone()
        
        if not reporte:
            raise HTTPException(status_code=404, detail="Reporte no encontrado")

        cursor.execute("DELETE FROM Reportes_Guardados WHERE id = %s", (reporte_id,))
        conn.commit()
        cursor.close()
        conn.close()

        ruta_archivo = os.path.join(CARPETA_ALMACENAMIENTO, reporte["nombre_guardado"])
        if os.path.exists(ruta_archivo):
            os.remove(ruta_archivo)

        return {"estado": "Éxito", "mensaje": "Reporte eliminado"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))