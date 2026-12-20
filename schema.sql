CREATE TABLE IF NOT EXISTS Usuarios (
    id SERIAL PRIMARY KEY,
    nombre VARCHAR(120) NOT NULL,
    email VARCHAR(150) UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    rol VARCHAR(60) NOT NULL,
    area_asignada VARCHAR(80) NOT NULL DEFAULT 'Todas',
    fecha_creacion TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS Accesorios (
    id SERIAL PRIMARY KEY,
    codigo VARCHAR(60) UNIQUE NOT NULL,
    nombre VARCHAR(150) NOT NULL,
    tipo VARCHAR(40) NOT NULL,
    marca_modelo VARCHAR(120) NOT NULL DEFAULT 'N/A',
    cantidad INTEGER NOT NULL DEFAULT 1 CHECK (cantidad >= 0),
    ubicacion VARCHAR(80) NOT NULL,
    estado VARCHAR(30) NOT NULL DEFAULT 'Almacén',
    nivel_criticidad INTEGER NOT NULL DEFAULT 70,
    usuario_registro_id INTEGER REFERENCES Usuarios(id) ON DELETE SET NULL,
    fecha_registro TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS Historial_Eventos (
    id SERIAL PRIMARY KEY,
    accesorio_id INTEGER NOT NULL REFERENCES Accesorios(id) ON DELETE CASCADE,
    tipo_evento VARCHAR(60) NOT NULL,
    detalles TEXT NOT NULL DEFAULT '',
    registrado_por INTEGER REFERENCES Usuarios(id) ON DELETE SET NULL,
    fecha_inicio TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    fecha_fin TIMESTAMP NULL
);

CREATE TABLE IF NOT EXISTS Reportes_Guardados (
    id SERIAL PRIMARY KEY,
    nombre_original VARCHAR(255) NOT NULL,
    nombre_guardado VARCHAR(255) NOT NULL,
    formato VARCHAR(15) NOT NULL,
    subido_por INTEGER REFERENCES Usuarios(id) ON DELETE SET NULL,
    ubicacion VARCHAR(80) NOT NULL DEFAULT 'Todas',
    tipo_accesorio VARCHAR(40) NOT NULL DEFAULT 'Todos',
    archivo_bytes BYTEA,
    fecha_subida TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

ALTER TABLE Reportes_Guardados
    ADD COLUMN IF NOT EXISTS archivo_bytes BYTEA;

CREATE INDEX IF NOT EXISTS idx_accesorios_ubicacion ON Accesorios(ubicacion);
CREATE INDEX IF NOT EXISTS idx_accesorios_estado ON Accesorios(estado);
CREATE INDEX IF NOT EXISTS idx_historial_accesorio ON Historial_Eventos(accesorio_id);
CREATE INDEX IF NOT EXISTS idx_reportes_ubicacion ON Reportes_Guardados(ubicacion);

INSERT INTO Usuarios (nombre, email, password_hash, rol, area_asignada)
VALUES
    ('Dra. Valeria Mendoza', 'admin@upch.pe', 'pbkdf2_sha256$4998249335797a2dce9cee233d3332dd$f4a2996bd24542d8f454423d4171a7a01c0ebec544239b322878f37ff8137f8c', 'Administrador', 'Todas'),
    ('Ing. Carlos Paredes', 'ingeniero@upch.pe', 'pbkdf2_sha256$b644eca6568be2eb53a4ea48a34f8338$ccdbdb41d7e1fe6e6ad9a7593577164447886fd847eea9c4f6ba9bfb3c9b44f2', 'Ingeniero Biomédico', 'UCI'),
    ('Lic. Sofía Rojas', 'operador@upch.pe', 'pbkdf2_sha256$6536f38a706cd523251e4783cc85c9ac$900bfed7b2af5efc4e1f9396210982aa2c42dfbad5594e51067946dcd58b2a51', 'Operador Clínico', 'Quirófano')
ON CONFLICT (email) DO NOTHING;

INSERT INTO Accesorios (codigo, nombre, tipo, marca_modelo, cantidad, ubicacion, estado, nivel_criticidad, usuario_registro_id)
SELECT v.codigo, v.nombre, v.tipo, v.marca_modelo, v.cantidad, v.ubicacion, v.estado, v.nivel_criticidad, u.id
FROM (VALUES
    ('SEN-UCI-001', 'Sensor SpO2 Adulto Reusable', 'Sensor', 'Masimo LNCS DCI', 4, 'UCI', 'En uso', 88),
    ('CAB-UCI-002', 'Cable Troncal ECG 5 Derivaciones', 'Cable', 'Philips M1668A', 2, 'UCI', 'Inoperativo', 90),
    ('CIR-UCI-003', 'Circuito Respiratorio Dual Adulto', 'Circuito', 'Dräger VentStar', 6, 'UCI', 'Almacén', 95),
    ('MAN-UCI-004', 'Manguito PANI Adulto Estándar', 'Manguito', 'Mindray CM1203', 5, 'UCI', 'En uso', 65),
    ('SEN-EMG-005', 'Sensor Capnografía Mainstream', 'Sensor', 'Respironics LoFlo', 1, 'Emergencia', 'Almacén', 85),
    ('CAB-EMG-006', 'Cable Interface Temperatura', 'Cable', 'GE Marquette 210', 3, 'Emergencia', 'En uso', 80),
    ('CIR-QX-007', 'Circuito Anestesia Corrugado', 'Circuito', 'Intersurgical 22mm', 2, 'Quirófano', 'Inoperativo', 95),
    ('SEN-QX-008', 'Sensor BIS Cuatro Electrodos', 'Sensor', 'Medtronic BIS Quatro', 7, 'Quirófano', 'En uso', 82),
    ('MAN-HSP-009', 'Manguito PANI Pediátrico', 'Manguito', 'Welch Allyn FlexiPort', 2, 'Hospitalización', 'Almacén', 65),
    ('CAB-ALM-010', 'Cable Paciente ECG 3 Latiguillos', 'Cable', 'Nihon Kohden BR-903P', 8, 'Almacén Central', 'Almacén', 85)
) AS v(codigo, nombre, tipo, marca_modelo, cantidad, ubicacion, estado, nivel_criticidad)
LEFT JOIN Usuarios u ON u.email = 'admin@upch.pe'
ON CONFLICT (codigo) DO NOTHING;

INSERT INTO Historial_Eventos (accesorio_id, tipo_evento, detalles, registrado_por, fecha_inicio, fecha_fin)
SELECT a.id, 'Falla Reportada', 'Conector sulfatado | Reparado', u.id, CURRENT_TIMESTAMP - INTERVAL '18 hours', CURRENT_TIMESTAMP - INTERVAL '13 hours'
FROM Accesorios a
JOIN Usuarios u ON u.email = 'ingeniero@upch.pe'
WHERE a.codigo = 'SEN-UCI-001'
  AND NOT EXISTS (SELECT 1 FROM Historial_Eventos);

INSERT INTO Historial_Eventos (accesorio_id, tipo_evento, detalles, registrado_por, fecha_inicio, fecha_fin)
SELECT a.id, 'Falla Reportada', 'Falso contacto en derivación RA | Reparado', u.id, CURRENT_TIMESTAMP - INTERVAL '10 hours', CURRENT_TIMESTAMP - INTERVAL '6 hours'
FROM Accesorios a
JOIN Usuarios u ON u.email = 'admin@upch.pe'
WHERE a.codigo = 'CAB-EMG-006'
  AND (SELECT COUNT(*) FROM Historial_Eventos) = 1;

INSERT INTO Historial_Eventos (accesorio_id, tipo_evento, detalles, registrado_por, fecha_inicio, fecha_fin)
SELECT a.id, 'Falla Reportada', 'Equipo reportado como Inoperativo', u.id, CURRENT_TIMESTAMP - INTERVAL '4 hours', NULL
FROM Accesorios a
JOIN Usuarios u ON u.email = 'ingeniero@upch.pe'
WHERE a.codigo = 'CAB-UCI-002'
  AND NOT EXISTS (
      SELECT 1 FROM Historial_Eventos h WHERE h.accesorio_id = a.id AND h.fecha_fin IS NULL
  );

INSERT INTO Historial_Eventos (accesorio_id, tipo_evento, detalles, registrado_por, fecha_inicio, fecha_fin)
SELECT a.id, 'Falla Reportada', 'Equipo reportado como Inoperativo', u.id, CURRENT_TIMESTAMP - INTERVAL '2 hours', NULL
FROM Accesorios a
JOIN Usuarios u ON u.email = 'admin@upch.pe'
WHERE a.codigo = 'CIR-QX-007'
  AND NOT EXISTS (
      SELECT 1 FROM Historial_Eventos h WHERE h.accesorio_id = a.id AND h.fecha_fin IS NULL
  );
