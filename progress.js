// Current phase and a timer, for commands that run for minutes. Shown above the editor (setWidget, visible)
// and in the footer (setStatus, Pi's dim last footer line, easy to miss).

export function elapsed(ms) {
  const s = Math.floor(ms / 1000);
  return s < 60 ? s + " s" : Math.floor(s / 60) + " min " + String(s % 60).padStart(2, "0") + " s";
}

export function startProgress(ctx, title) {
  const start = Date.now();
  let phase = "";
  const render = () => {
    const text = "WSP · " + title + (phase ? " · " + phase : "") + " · " + elapsed(Date.now() - start);
    ctx.ui.setWidget?.("pi-wsp", ["⏳ " + text]);
    ctx.ui.setStatus?.("pi-wsp", text);
  };
  const timer = setInterval(render, 1000);
  timer.unref?.();
  render();
  return {
    set(next) { phase = next; render(); },
    stop() {
      clearInterval(timer);
      ctx.ui.setWidget?.("pi-wsp", undefined);
      ctx.ui.setStatus?.("pi-wsp", undefined);
      return elapsed(Date.now() - start);
    },
  };
}

// True while the process exists (EPERM: it exists but belongs to someone else).
export function alive(pid) {
  try {
    process.kill(pid, 0);
    return true;
  } catch (error) {
    return error.code === "EPERM";
  }
}
