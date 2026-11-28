const form = document.getElementById("login-form");
const usernameInput = document.getElementById("username");
const passwordInput = document.getElementById("password");
const toggleBtn = document.getElementById("toggle-password");
const submitBtn = document.getElementById("submit-btn");
const alertBox = document.getElementById("login-alert");

function mostrarError(mensaje) {
  alertBox.textContent = mensaje;
  alertBox.classList.add("visible");
}

function limpiarError() {
  alertBox.textContent = "";
  alertBox.classList.remove("visible");
}

toggleBtn.addEventListener("click", () => {
  const esOculta = passwordInput.type === "password";
  passwordInput.type = esOculta ? "text" : "password";
  toggleBtn.textContent = esOculta ? "Ocultar" : "Ver";
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  limpiarError();

  const username = usernameInput.value.trim();
  const password = passwordInput.value;

  if (!username || !password) {
    mostrarError("Completa tu usuario y contraseña.");
    return;
  }

  submitBtn.disabled = true;
  submitBtn.textContent = "Verificando...";

  try {
    const respuesta = await fetch("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      body: JSON.stringify({ username, password }),
    });

    const data = await respuesta.json().catch(() => ({}));

    if (!respuesta.ok) {
      mostrarError(data.detail || "No se pudo iniciar sesión. Revisa tus credenciales.");
      return;
    }

    window.location.replace("/dashboard");
  } catch (err) {
    mostrarError("No fue posible conectar con el servidor. Verifica que FastAPI esté activo.");
  } finally {
    submitBtn.disabled = false;
    submitBtn.textContent = "Iniciar sesión";
  }
});
