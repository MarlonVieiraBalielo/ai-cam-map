// Utilidades compartilhadas pelo painel do gerente e pela tela do garçom.
// Tons sóbrios (legíveis no fundo creme), mesmo significado de antes.
const COLORS = {
  livre: "#3f6b3a", ocupada: "#b5562a", amarelo: "#a86a12",
  vermelho: "#b3261e", atendida: "#2f5d8a", revisit: "#6e4a8a",
};
const LEVEL_TEXT = {
  livre: "Livre", ocupada: "Aguardando", amarelo: "Espera longa", vermelho: "Prioridade",
  atendida: "Atendida", revisit: "Voltar à mesa",
};

// Sessão vencida ou sem login: vai para a tela de entrar e volta depois.
function irParaEntrar() {
  const aqui = location.pathname;
  location.href = aqui === "/" ? "/entrar" : "/entrar?volta=" + encodeURIComponent(aqui);
}

async function sair() {
  try { await fetch("/api/sair", { method: "POST" }); } catch (_) {}
  location.href = "/entrar";
}

function fmtClock(s) {
  s = Math.floor(s);
  return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0");
}

// Conecta no WebSocket e reconecta sozinho. handlers: {state, alert, status}
function connectWS(handlers) {
  let ws, retry = 500;
  function open() {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    ws = new WebSocket(`${proto}://${location.host}/ws`);
    ws.onopen = () => { retry = 500; handlers.status && handlers.status(true); };
    ws.onclose = (e) => {
      if (e.code === 4401) return irParaEntrar();
      handlers.status && handlers.status(false);
      setTimeout(open, retry); retry = Math.min(retry * 1.7, 5000);
    };
    ws.onerror = () => ws.close();
    ws.onmessage = (e) => {
      const m = JSON.parse(e.data);
      if (handlers[m.type]) handlers[m.type](m);
    };
  }
  open();
  setInterval(() => { if (ws && ws.readyState === 1) ws.send("ping"); }, 20000);
}

async function api(path, method = "GET", body) {
  const r = await fetch(path, {
    method, headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (r.status === 401) { irParaEntrar(); throw new Error("sem login"); }
  if (!r.ok) throw new Error(path + " -> " + r.status);
  return r.json();
}
