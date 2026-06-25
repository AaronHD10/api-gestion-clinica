<!DOCTYPE html>
<html lang="es">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Gestión de Accesorios Médicos - UPCH</title>
    <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
    <script src="https://cdnjs.cloudflare.com/ajax/libs/qrious/4.0.2/qrious.min.js"></script>
    <link href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.0.0/css/all.min.css" rel="stylesheet">
    <style>
        :root { --bg-dark: #111c2a; --primary-green: #0e7942; --text-dark: #333; --text-light: #666; --bg-light: #f8f9fa; --border-color: #eaeaea; }
        * { margin: 0; padding: 0; box-sizing: border-box; font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; }
        body { background-color: var(--bg-light); color: var(--text-dark); display: flex; height: 100vh; overflow: hidden; }

        #login-screen { position: fixed; top: 0; left: 0; width: 100%; height: 100%; background-color: var(--bg-dark); display: flex; justify-content: center; align-items: center; z-index: 2000; }
        .login-box { background: white; padding: 40px; border-radius: 12px; width: 400px; text-align: center; box-shadow: 0 4px 15px rgba(0,0,0,0.2); }
        .login-box h2 { margin-bottom: 20px; color: var(--bg-dark); }
        .login-box input { width: 100%; padding: 12px; margin-bottom: 15px; border: 1px solid var(--border-color); border-radius: 6px; }
        .login-box button { width: 100%; padding: 12px; background: var(--primary-green); color: white; border: none; border-radius: 6px; cursor: pointer; font-weight: bold; }
        .error-msg { color: #dc3545; font-size: 0.9em; margin-bottom: 15px; display: none; }

        .sidebar { width: 250px; background-color: var(--bg-dark); color: white; display: flex; flex-direction: column; padding-top: 20px; justify-content: space-between;}
        .top-sidebar {flex: 1;}
        .logo-area { padding: 0 20px 30px 20px; display: flex; align-items: center; gap: 10px; font-weight: bold; font-size: 1.1em; }
        .logo-area i { color: #28a745; font-size: 1.5em; }
        .nav-item { padding: 15px 20px; display: flex; align-items: center; gap: 15px; cursor: pointer; color: #adb5bd; transition: 0.3s; }
        .nav-item:hover, .nav-item.active { background-color: var(--primary-green); color: white; border-radius: 0 25px 25px 0; margin-right: 15px; }
        .user-profile { padding: 20px; display: flex; align-items: center; gap: 10px; border-top: 1px solid rgba(255,255,255,0.1); background-color: #0b131e; }

        .main-content { flex: 1; padding: 30px; overflow-y: auto; display: none; position: relative;}
        .header-top { display: flex; justify-content: space-between; align-items: center; margin-bottom: 30px; }
        .header-top h1 { font-size: 1.8em; } .header-top p { color: var(--text-light); }

        .summary-cards { display: grid; grid-template-columns: repeat(3, 1fr); gap: 20px; margin-bottom: 30px; }
        .card { background: white; padding: 20px; border-radius: 12px; border: 1px solid var(--border-color); display: flex; align-items: center; gap: 20px; }
        .card-icon { width: 50px; height: 50px; border-radius: 50%; display: flex; justify-content: center; align-items: center; font-size: 1.5em; color: white; }
        .card-icon.green { background: #28a745; } .card-icon.orange { background: #ffc107; } .card-icon.blue { background: #007bff; }
        .card-info h2 { font-size: 1.8em; } .card-info span { color: var(--text-light); font-size: 0.9em; }

        .section-box { background: white; padding: 20px; border-radius: 12px; border: 1px solid var(--border-color); margin-bottom: 30px; }
        .quick-actions { display: flex; gap: 15px; }
        .action-btn { flex: 1; padding: 15px; background: white; border: 1px solid var(--border-color); border-radius: 10px; display: flex; align-items: center; gap: 10px; cursor: pointer; font-weight: bold; justify-content: center; transition: 0.2s; }
        .action-btn:hover { background: #f1f1f1; }
        
        .action-bar { display: flex; gap: 15px; margin-bottom: 20px; }
        .btn-primary { background: var(--bg-light); border: 1px solid var(--border-color); padding: 15px 25px; border-radius: 10px; display: flex; align-items: center; gap: 10px; cursor: pointer; font-weight: bold; transition: 0.2s;}
        .btn-primary:hover { filter: brightness(0.95); }
        .btn-primary.new { background: #e8f5e9; color: var(--primary-green); border-color: #c8e6c9; }
        .filters { display: flex; gap: 15px; margin-bottom: 20px; background: white; padding: 15px; border-radius: 10px; border: 1px solid var(--border-color); }
        .filters input, .filters select { padding: 10px; border: 1px solid var(--border-color); border-radius: 6px; flex: 1; outline: none; }
        
        table { width: 100%; border-collapse: collapse; background: white; border-radius: 10px; overflow: visible; border: 1px solid var(--border-color); }
        th, td { padding: 15px; text-align: left; border-bottom: 1px solid var(--border-color); font-size: 0.9em; }
        th { background-color: var(--bg-light); font-weight: 600; color: var(--text-light); }
        .qr-icon { font-size: 1.5em; color: var(--text-light); cursor: pointer; }
        
        .action-cell { position: relative; }
        .action-menu { position: absolute; right: 40px; top: 10px; background: white; border: 1px solid #ccc; border-radius: 6px; box-shadow: 0 4px 6px rgba(0,0,0,0.1); display: none; z-index: 100; min-width: 140px; overflow: hidden;}
        .action-menu div { padding: 10px 15px; cursor: pointer; color: #333; font-size: 0.9em; transition: background 0.2s; }
        .action-menu div:hover { background: #f1f1f1; }
        .action-menu .delete-btn { color: #dc3545; }

        .charts-container { display: grid; grid-template-columns: 1fr 1fr; gap: 20px; margin-bottom: 20px; }
        .chart-box { background: white; padding: 20px; border-radius: 12px; border: 1px solid var(--border-color); }
        .full-width-chart { grid-column: span 2; }
        /* LA SOLUCIÓN AL BUG DEL GRÁFICO GIGANTE: */
        .canvas-wrapper { position: relative; height: 320px; width: 100%; }

        .modal-overlay { position: fixed; top: 0; left: 0; width: 100%; height: 100%; background: rgba(0,0,0,0.5); display: flex; justify-content: center; align-items: center; z-index: 1500; }
        .modal-box { background: white; padding: 30px; border-radius: 12px; width: 500px; }
        .form-group { margin-bottom: 15px; display: flex; flex-direction: column; }
        .form-group label { font-size: 0.85em; font-weight: bold; color: var(--text-light); margin-bottom: 5px; }
        .form-group input, .form-group select { padding: 10px; border: 1px solid #ccc; border-radius: 6px; }
        .modal-actions { display: flex; justify-content: flex-end; gap: 10px; margin-top: 20px; }
        .btn-cancel { padding: 10px 20px; background: #e0e0e0; border: none; border-radius: 6px; cursor: pointer; }
        .btn-save { padding: 10px 20px; background: var(--primary-green); color: white; border: none; border-radius: 6px; cursor: pointer; font-weight: bold; }

        .hidden { display: none !important; }
    </style>
</head>
<body>

    <div id="login-screen">
        <div class="login-box">
            <h2 style="color: #0e7942;"><i class="fas fa-heartbeat"></i> Activos Clínicos</h2>
            <div id="login-error" class="error-msg">Credenciales incorrectas. Verifique su correo.</div>
            <input type="email" id="email" placeholder="Correo (@upch.pe)" required>
            <input type="password" id="password" placeholder="Contraseña" required>
            <button onclick="verificarLogin()">Ingresar al Sistema</button>
        </div>
    </div>

    <div class="sidebar">
        <div class="top-sidebar">
            <div class="logo-area">
                <i class="fas fa-heartbeat"></i>
                <span>Gestión de<br>Accesorios Médicos</span>
            </div>
            <div class="nav-menu">
                <div class="nav-item active" onclick="switchTab('inicio', this)"><i class="fas fa-home"></i> Inicio</div>
                <div class="nav-item" onclick="switchTab('accesorios', this)"><i class="fas fa-box"></i> Accesorios</div>
                <div class="nav-item" id="nav-trazabilidad" onclick="switchTab('trazabilidad', this)"><i class="fas fa-qrcode"></i> Trazabilidad</div>
                <div class="nav-item" id="nav-reportes" onclick="switchTab('reportes', this)"><i class="fas fa-file-pdf"></i> Reportes Oficiales</div>
            </div>
        </div>
        <div class="user-profile">
            <i class="fas fa-user-circle" style="font-size: 2.2em; color: #28a745;"></i>
            <div>
                <div id="sidebar-user-name" style="font-weight: bold;">Usuario</div>
                <div id="sidebar-user-role" style="font-size: 0.8em; color: #adb5bd;">Cargando...</div>
            </div>
        </div>
    </div>

    <div id="modal-registro" class="modal-overlay hidden">
        <div class="modal-box">
            <h3>Registrar Nuevo Accesorio</h3>
            <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 15px;">
                <div class="form-group"><label>Código</label><input type="text" id="nuevo-codigo"></div>
                <div class="form-group"><label>Nombre del Accesorio</label><input type="text" id="nuevo-nombre"></div>
                <div class="form-group"><label>Tipo</label>
                    <select id="nuevo-tipo"><option value="Sensor">Sensor</option><option value="Cable">Cable</option><option value="Circuito">Circuito</option><option value="Manguito">Manguito</option></select>
                </div>
                <div class="form-group"><label>Marca / Modelo</label><input type="text" id="nuevo-marca"></div>
                <div class="form-group"><label>Cantidad</label><input type="number" id="nuevo-cantidad" value="1"></div>
                <div class="form-group"><label>Ubicación (UPSS)</label>
                    <select id="nuevo-ubicacion"><option value="Almacén Central">Almacén Central</option><option value="UCI">UCI</option><option value="Emergencia">Emergencia</option><option value="Hospitalización">Hospitalización</option><option value="Quirófano">Quirófano</option></select>
                </div>
            </div>
            <div class="modal-actions">
                <button class="btn-cancel" onclick="cerrarModal()">Cancelar</button>
                <button class="btn-save" onclick="guardarNuevoAccesorio()">Guardar Accesorio</button>
            </div>
        </div>
    </div>

    <div id="modal-edicion" class="modal-overlay hidden">
        <div class="modal-box">
            <h3><i class="fas fa-edit" style="color: #007bff;"></i> Editar Accesorio</h3>
            <div class="form-group"><label>Código del Equipo</label><input type="text" id="edit-codigo"></div>
            <div class="form-group"><label>Nombre del Accesorio</label><input type="text" id="edit-nombre"></div>
            <div class="modal-actions">
                <button class="btn-cancel" onclick="cerrarModalEdicion()">Cancelar</button>
                <button class="btn-save" style="background: #007bff;" onclick="guardarEdicionAccesorio()">Guardar Cambios</button>
            </div>
        </div>
    </div>

    <div id="tab-inicio" class="main-content" style="display: block;">
        <div class="header-top">
            <div><h1>Inicio</h1><p>Resumen general del sistema</p></div>
        </div>
        <div class="summary-cards">
            <div class="card"><div class="card-icon green"><i class="fas fa-clipboard-list"></i></div><div class="card-info"><h2 id="kpi-registrados">0</h2><span>Accesorios registrados</span></div></div>
            <div class="card"><div class="card-icon orange"><i class="fas fa-cube"></i></div><div class="card-info"><h2 id="kpi-stock-bajo" style="color: #ffc107;">0</h2><span>Stock bajo</span></div></div>
        </div>
    </div>

    <div id="tab-accesorios" class="main-content">
        <div class="header-top"><div><h1>Accesorios</h1><p>Registro y administración de inventario</p></div></div>
        <div class="action-bar">
            <div class="btn-primary new" onclick="abrirModal()"><i class="fas fa-plus-circle" style="font-size: 1.5em;"></i><div>Registrar accesorio</div></div>
        </div>
        <div class="filters">
            <input type="text" id="filtro-busqueda" placeholder="Buscar por código, nombre o tipo..." onkeyup="aplicarFiltrosYRoles()">
            <select id="filtro-tipo" onchange="aplicarFiltrosYRoles()">
                <option value="Todos">Tipo: Todos</option><option value="Sensor">Sensores</option><option value="Cable">Cables</option><option value="Circuito">Circuitos</option><option value="Manguito">Manguitos</option>
            </select>
            <select id="filtro-estado" onchange="aplicarFiltrosYRoles()">
                <option value="Todos">Estado: Todos</option><option value="En uso">En uso</option><option value="Almacén">Almacén</option><option value="Inoperativo">Inoperativo</option>
            </select>
            <select id="filtro-ubicacion" onchange="aplicarFiltrosYRoles()">
                <option value="Todas">Servicio (UPSS): Todas</option><option value="Almacén Central">Almacén Central</option><option value="UCI">UCI</option><option value="Emergencia">Emergencia</option><option value="Hospitalización">Hospitalización</option><option value="Quirófano">Quirófano</option>
            </select>
        </div>
        <table>
            <thead><tr><th>Código</th><th>Accesorio</th><th>Tipo</th><th>Ubicación</th><th>Estado</th><th>Acciones</th></tr></thead>
            <tbody id="tabla-accesorios"></tbody>
        </table>
    </div>

    <div id="tab-trazabilidad" class="main-content">
        <div class="header-top"><div><h1>Trazabilidad y KPIs</h1><p>Indicadores dinámicos filtrables</p></div></div>
        
        <div class="filters" style="background: #e9ecef; border-color: #ced4da;">
            <input type="text" id="traz-filtro-codigo" placeholder="Filtrar KPI por nombre o código del accesorio..." onkeyup="renderCharts()">
            <select id="traz-filtro-tipo" onchange="renderCharts()">
                <option value="Todos">Tipo: Todos</option><option value="Sensor">Sensores</option><option value="Cable">Cables</option><option value="Circuito">Circuitos</option><option value="Manguito">Manguitos</option>
            </select>
            <select id="traz-filtro-ubicacion" onchange="renderCharts()">
                <option value="Todas">Servicio (UPSS): Todas</option><option value="Almacén Central">Almacén Central</option><option value="UCI">UCI</option><option value="Emergencia">Emergencia</option><option value="Hospitalización">Hospitalización</option><option value="Quirófano">Quirófano</option>
            </select>
        </div>

        <div class="charts-container">
            <div class="chart-box"><h3 style="text-align: center; margin-bottom: 10px;">KPIs Críticos Generales (%)</h3>
                <div class="canvas-wrapper"><canvas id="kpiGeneralChart"></canvas></div>
            </div>
            <div class="chart-box"><h3 style="text-align: center; margin-bottom: 10px;">Tiempos Medios (Horas/Meses)</h3>
                <div class="canvas-wrapper"><canvas id="kpiTiemposChart"></canvas></div>
            </div>
            <div class="chart-box full-width-chart"><h3 id="titulo-grafico-inferior" style="text-align: center; color: var(--primary-green); margin-bottom: 10px;">Análisis de Criticidad e Inoperatividad</h3>
                <div class="canvas-wrapper"><canvas id="kpiUciChart"></canvas></div>
            </div>
        </div>
    </div>

    <div id="tab-reportes" class="main-content">
        <div class="header-top">
            <div><h1>Reportes Oficiales</h1><p>Gestión de documentos en PDF y Word</p></div>
            <label class="btn-primary new" style="cursor: pointer; background: #007bff; color: white; border: none;">
                <i class="fas fa-upload"></i> Subir Nuevo Reporte
                <input type="file" id="input-archivo-reporte-tab" accept=".pdf,.docx,.doc" style="display: none;" onchange="procesarSubidaReporte(this)">
            </label>
        </div>
        <table>
            <thead><tr><th>ID</th><th>Nombre del Archivo</th><th>Formato</th><th>Subido por</th><th>Fecha</th><th>Descargar</th></tr></thead>
            <tbody id="tabla-reportes"></tbody>
        </table>
    </div>

    <script>
        let usuarioActual = "";
        let usuarioRol = "Administrador";
        let listaGlobalAccesorios = []; 
        let usuarioNivel = 1;           
        let usuarioAreaAsignada = "Todas";
        let codigoAntiguoAEditar = "";

        const API_URL = "https://api-gestion-clinica.onrender.com/api"; 

        document.addEventListener('click', function(e) {
            if (!e.target.matches('.fa-ellipsis-v')) {
                document.querySelectorAll('.action-menu').forEach(menu => menu.style.display = 'none');
            }
        });

        async function verificarLogin() {
            const emailInput = document.getElementById('email').value;
            const passwordInput = document.getElementById('password').value;
            try {
                const respuesta = await fetch(`${API_URL}/login`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ email: emailInput, password: passwordInput })
                });

                if (respuesta.ok) {
                    const usuarioLogueado = await respuesta.json();
                    usuarioActual = usuarioLogueado.nombre;
                    usuarioRol = usuarioLogueado.rol || 'Asistencial';
                    usuarioAreaAsignada = usuarioLogueado.area || 'Todas';
                    
                    configurarPermisosUsuario(usuarioRol);
                    document.getElementById('login-screen').style.display = 'none';
                    document.getElementById('sidebar-user-name').innerText = usuarioActual;
                    document.getElementById('sidebar-user-role').innerText = usuarioRol;
                    
                    await cargarAccesoriosDesdeDB();
                    renderCharts();
                    if(usuarioNivel >= 2) cargarReportes();
                } else {
                    document.getElementById('login-error').style.display = 'block';
                }
            } catch (error) { alert("Error conectando al backend."); }
        }

        // ==================== LÓGICA DE ROLES (NIVEL 2 Y 3 ENTRAN A REPORTES) ====================
        function configurarPermisosUsuario(rolBD) {
            if (rolBD.includes('Administrador') || rolBD.includes('Ingeniero')) {
                usuarioNivel = 3;
                usuarioAreaAsignada = "Todas";
                document.getElementById('nav-reportes').style.display = 'flex';
                document.getElementById('filtro-ubicacion').disabled = false;
                document.getElementById('traz-filtro-ubicacion').disabled = false;
            } 
            else if (rolBD.includes('Practicante')) {
                // NIVEL 2: Ahora sí ven reportes según tu solicitud
                usuarioNivel = 2;
                usuarioAreaAsignada = "Todas"; 
                document.getElementById('nav-reportes').style.display = 'flex'; 
                document.getElementById('filtro-ubicacion').disabled = false;
                document.getElementById('traz-filtro-ubicacion').disabled = false;
            }
            else {
                // NIVEL 1 y 0
                usuarioNivel = 0; 
                document.getElementById('nav-reportes').style.display = 'none'; 
                document.getElementById('filtro-ubicacion').value = usuarioAreaAsignada;
                document.getElementById('filtro-ubicacion').disabled = true;
                // Bloquea el área también en el gráfico de trazabilidad
                document.getElementById('traz-filtro-ubicacion').value = usuarioAreaAsignada;
                document.getElementById('traz-filtro-ubicacion').disabled = true;
            }
        }

        async function cargarAccesoriosDesdeDB() {
            try {
                const respuesta = await fetch(`${API_URL}/accesorios`);
                listaGlobalAccesorios = await respuesta.json();
                aplicarFiltrosYRoles();
            } catch (error) {}
        }

        function aplicarFiltrosYRoles() {
            const texto = document.getElementById('filtro-busqueda').value.toLowerCase();
            const tipo = document.getElementById('filtro-tipo').value;
            const estado = document.getElementById('filtro-estado').value;
            const ubi = document.getElementById('filtro-ubicacion').value;

            let listaFiltrada = listaGlobalAccesorios.filter(acc => {
                if (usuarioNivel <= 1 && acc.ubicacion !== usuarioAreaAsignada) return false;
                if (ubi !== "Todas" && acc.ubicacion !== ubi) return false;
                if (tipo !== "Todos" && acc.tipo !== tipo) return false;
                if (estado !== "Todos" && acc.estado !== estado) return false;
                if (texto !== "") {
                    const coincideNombre = acc.nombre.toLowerCase().includes(texto);
                    const coincideCodigo = acc.codigo.toLowerCase().includes(texto);
                    if (!coincideNombre && !coincideCodigo) return false;
                }
                return true; 
            });

            dibujarTabla(listaFiltrada);
            document.getElementById('kpi-registrados').innerText = listaFiltrada.length;
            document.getElementById('kpi-stock-bajo').innerText = listaFiltrada.filter(a => a.cantidad < 3 && a.estado === 'Almacén').length;
        }

        function dibujarTabla(datos) {
            const tbody = document.getElementById('tabla-accesorios');
            tbody.innerHTML = ""; 
            datos.forEach(acc => {
                let col = acc.estado === 'Almacén' ? '#28a745' : (acc.estado === 'En uso' ? '#007bff' : '#dc3545');
                const tr = document.createElement('tr');
                tr.innerHTML = `
                    <td><b>${acc.codigo}</b></td><td>${acc.nombre}</td><td>${acc.tipo}</td><td class="ubicacion-td">${acc.ubicacion}</td>
                    <td><span style="color:${col}; font-weight:bold;">${acc.estado}</span></td>
                    <td class="action-cell">
                        <i class="fas fa-ellipsis-v" style="cursor: pointer; padding: 5px;" onclick="toggleMenu(this)"></i>
                        <div class="action-menu">
                            <div onclick="editarUbicacion(this)"><i class="fas fa-map-marker-alt"></i> Editar Ubicación</div>
                            <div onclick="editarEstado(this)"><i class="fas fa-heartbeat"></i> Cambiar Estado</div>
                            <div onclick="abrirModalEdicion(this)"><i class="fas fa-edit" style="color: #007bff;"></i> Editar Código/Nombre</div>
                            <div class="delete-btn" onclick="eliminarFila(this)"><i class="fas fa-trash-alt"></i> Eliminar</div>
                        </div>
                    </td>
                `;
                tbody.appendChild(tr);
            });
        }

        async function guardarNuevoAccesorio() {
            const codigo = document.getElementById('nuevo-codigo').value.trim() || "SIN-CODIGO";
            const nombre = document.getElementById('nuevo-nombre').value.trim() || "Sin nombre";
            const tipo = document.getElementById('nuevo-tipo').value;
            const marca = document.getElementById('nuevo-marca').value || "N/A";
            const cantidad = parseInt(document.getElementById('nuevo-cantidad').value) || 1;
            const ubicacion = document.getElementById('nuevo-ubicacion').value;
            
            try {
                const res = await fetch(`${API_URL}/accesorios`, {
                    method: 'POST', headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ codigo, nombre, tipo, marca_modelo: marca, cantidad, ubicacion, usuario_nombre: usuarioActual })
                });
                if (res.ok) { await cargarAccesoriosDesdeDB(); renderCharts(); cerrarModal(); }
            } catch (e) {}
        }

        function abrirModal() { document.getElementById('modal-registro').classList.remove('hidden'); }
        function cerrarModal() { document.getElementById('modal-registro').classList.add('hidden'); }

        function abrirModalEdicion(btnElement) {
            const fila = btnElement.closest('tr');
            codigoAntiguoAEditar = fila.cells[0].innerText.trim();
            const nombreActual = fila.cells[1].innerText.trim();
            document.getElementById('edit-codigo').value = codigoAntiguoAEditar;
            document.getElementById('edit-nombre').value = nombreActual;
            document.getElementById('modal-edicion').classList.remove('hidden');
        }
        function cerrarModalEdicion() { document.getElementById('modal-edicion').classList.add('hidden'); }

        async function guardarEdicionAccesorio() {
            const nuevoCodigo = document.getElementById('edit-codigo').value.trim();
            const nuevoNombre = document.getElementById('edit-nombre').value.trim();
            if (!nuevoCodigo || !nuevoNombre) return;

            try {
                const res = await fetch(`${API_URL}/accesorios/${encodeURIComponent(codigoAntiguoAEditar)}`, {
                    method: 'PUT', headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ nuevo_codigo: nuevoCodigo, nuevo_nombre: nuevoNombre })
                });
                if (res.ok) { await cargarAccesoriosDesdeDB(); renderCharts(); cerrarModalEdicion(); }
            } catch (e) {}
        }

        function toggleMenu(icon) {
            document.querySelectorAll('.action-menu').forEach(m => m.style.display = 'none');
            icon.nextElementSibling.style.display = 'block'; event.stopPropagation();
        }

        async function eliminarFila(btn) {
            const fila = btn.closest('tr');
            const codigo = fila.cells[0].innerText.trim(); 
            if(confirm(`¿Eliminar ${codigo}?`)) {
                const res = await fetch(`${API_URL}/accesorios/${encodeURIComponent(codigo)}`, { method: 'DELETE' });
                if (res.ok) { await cargarAccesoriosDesdeDB(); renderCharts(); }
            }
        }

        async function editarUbicacion(btn) {
            const fila = btn.closest('tr'); const codigo = fila.cells[0].innerText.trim();
            const celda = fila.querySelector('.ubicacion-td');
            if (celda.querySelector('select')) return;
            const old = celda.innerText.trim();
            const sel = document.createElement('select');
            ["Almacén Central", "UCI", "Emergencia", "Hospitalización", "Quirófano"].forEach(op => {
                const opt = document.createElement('option'); opt.value = op; opt.innerText = op;
                if(op === old) opt.selected = true; sel.appendChild(opt);
            });
            celda.innerHTML = ""; celda.appendChild(sel); sel.focus();
            sel.addEventListener('change', async () => {
                const res = await fetch(`${API_URL}/accesorios/${encodeURIComponent(codigo)}/ubicacion`, {
                    method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ubicacion: sel.value })
                });
                if (res.ok) { await cargarAccesoriosDesdeDB(); renderCharts(); }
            });
            sel.addEventListener('blur', () => { setTimeout(() => { if(celda.contains(sel)) celda.innerText = old; }, 200); });
        }

        async function editarEstado(btn) {
            const fila = btn.closest('tr'); const codigo = fila.cells[0].innerText.trim();
            const celda = fila.cells[4];
            if (celda.querySelector('select')) return;
            const old = celda.innerText.trim();
            const sel = document.createElement('select');
            ["Almacén", "En uso", "Inoperativo"].forEach(op => {
                const opt = document.createElement('option'); opt.value = op; opt.innerText = op;
                if(op === old) opt.selected = true; sel.appendChild(opt);
            });
            celda.innerHTML = ""; celda.appendChild(sel); sel.focus();
            sel.addEventListener('change', async () => {
                const res = await fetch(`${API_URL}/accesorios/${encodeURIComponent(codigo)}/estado`, {
                    method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ estado: sel.value, usuario_nombre: usuarioActual })
                });
                if (res.ok) { await cargarAccesoriosDesdeDB(); renderCharts(); }
            });
            sel.addEventListener('blur', () => { setTimeout(() => { if(celda.contains(sel)) cargarAccesoriosDesdeDB(); }, 200); });
        }

        function switchTab(tabId, element) {
            document.querySelectorAll('.main-content').forEach(tab => tab.style.display = 'none');
            document.querySelectorAll('.nav-item').forEach(nav => nav.classList.remove('active'));
            document.getElementById('tab-' + tabId).style.display = 'block';
            if(element) element.classList.add('active');
        }

        // ==================== GRÁFICOS DINÁMICOS CON CAJA RELATIVA (CORRIGE CRECIMIENTO) ====================
        async function renderCharts() {
            const ubicacionFiltro = document.getElementById('traz-filtro-ubicacion').value;
            const tipoFiltro = document.getElementById('traz-filtro-tipo').value;
            const codigoFiltro = document.getElementById('traz-filtro-codigo').value;

            try {
                const respuesta = await fetch(`${API_URL}/kpis/graficos?ubicacion=${ubicacionFiltro}&tipo=${tipoFiltro}&codigo=${encodeURIComponent(codigoFiltro)}`);
                const kpis = await respuesta.json();

                const commonOptions = { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } } };

                const ctxGeneral = document.getElementById('kpiGeneralChart').getContext('2d');
                if (window.chartGen) window.chartGen.destroy();
                window.chartGen = new Chart(ctxGeneral, {
                    type: 'bar',
                    data: { labels: ['Criticidad Global', 'Inoperatividad', 'Tasa de Fallas'], datasets: [{ data: [kpis.general.criticidad, kpis.general.inoperatividad, kpis.general.tasa_fallas], backgroundColor: ['#dc3545', '#ffc107', '#fd7e14'] }] },
                    options: { ...commonOptions, scales: { y: { min: 0, max: 100 } } }
                });

                const ctxTiempos = document.getElementById('kpiTiemposChart').getContext('2d');
                if (window.chartTime) window.chartTime.destroy();
                window.chartTime = new Chart(ctxTiempos, {
                    type: 'bar',
                    data: { labels: ['MTTR (Horas)', 'Vida Útil (Meses)'], datasets: [{ data: [kpis.general.mttr, kpis.general.vida_util], backgroundColor: ['#007bff', '#28a745'] }] },
                    options: commonOptions
                });

                document.getElementById('titulo-grafico-inferior').innerText = kpis.agrupado_por === 'tipo' ? 'Comparativa por Tipo de Accesorio' : 'Comparativa por Área (Servicio)';
                const ctxDesglose = document.getElementById('kpiUciChart').getContext('2d');
                if (window.chartUci) window.chartUci.destroy();
                window.chartUci = new Chart(ctxDesglose, {
                    type: 'bar',
                    data: {
                        labels: kpis.desglose.length > 0 ? kpis.desglose.map(i => i.categoria) : ['Sin datos'],
                        datasets: [
                            { label: 'Nivel de Criticidad (%)', data: kpis.desglose.map(i => i.promedio_criticidad), backgroundColor: '#dc3545' },
                            { label: '% de Inoperativos', data: kpis.desglose.map(i => i.porc_inoperativos), backgroundColor: '#6c757d' }
                        ]
                    },
                    options: { responsive: true, maintainAspectRatio: false, scales: { y: { beginAtZero: true, max: 100 } }, plugins: { legend: { position: 'bottom' } } }
                });
            } catch (error) {}
        }

        // ==================== LÓGICA DE REPORTES PDF ====================
        async function cargarReportes() {
            try {
                const respuesta = await fetch(`${API_URL}/reportes`);
                const reportes = await respuesta.json();
                const tbody = document.getElementById('tabla-reportes');
                tbody.innerHTML = "";
                reportes.forEach(rep => {
                    let icon = rep.formato === 'pdf' ? '<i class="fas fa-file-pdf" style="color:red;"></i>' : '<i class="fas fa-file-word" style="color:blue;"></i>';
                    tbody.innerHTML += `<tr>
                        <td>${rep.id}</td><td>${icon} ${rep.nombre_original}</td><td>${rep.formato.toUpperCase()}</td>
                        <td>${rep.subido_por || 'Sistema'}</td><td>${rep.fecha}</td>
                        <td><a href="${API_URL}/reportes/descargar/${rep.id}" download class="btn-cancel" style="text-decoration:none; color:black; font-weight:bold;">Descargar</a></td>
                    </tr>`;
                });
            } catch (e) {}
        }

        async function procesarSubidaReporte(inputElement) {
            if (!inputElement.files || inputElement.files.length === 0) return;
            const archivo = inputElement.files[0];
            const formData = new FormData();
            formData.append("file", archivo); formData.append("usuario_nombre", usuarioActual);
            
            try {
                const res = await fetch(`${API_URL}/reportes/subir`, { method: 'POST', body: formData });
                if (res.ok) { alert(`Guardado con éxito`); cargarReportes(); }
                else { const err = await res.json(); alert(`Error: ${err.detail}`); }
            } catch (e) { alert("Error conectando con servidor."); }
            inputElement.value = "";
        }
    </script>
</body>
</html>