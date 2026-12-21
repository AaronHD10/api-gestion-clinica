const isLocalHost =
    window.location.hostname === "localhost" ||
    window.location.hostname === "127.0.0.1" ||
    window.location.protocol === "file:";

window.APP_CONFIG = {
    API_URL: isLocalHost
        ? "http://127.0.0.1:8000/api"
        : "https://api-gestion-clinica-1.onrender.com/api",
};
