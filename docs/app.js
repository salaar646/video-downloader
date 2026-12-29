"use strict";
const $ = selector => document.querySelector(selector);
const desktop = document.documentElement.dataset.mode === "desktop";
const input = $("#url");
const form = $("form");
const quality = $("#quality");
const progress = $("progress");
const defaultReason = $("#reason").textContent;
let active = false;
let controller;

function show(id, reason = defaultReason) {
  $("dialog[open]")?.close();
  $("#reason").textContent = reason;
  document.getElementById(id).showModal();
}
document.querySelectorAll("[data-show]").forEach(button => {
  button.onclick = () => show(button.dataset.show);
});
document.querySelectorAll("dialog").forEach(dialog => {
  dialog.querySelector(".close").onclick = () => dialog.close();
  dialog.onclick = event => {
    if (event.target === dialog && !dialog.matches(":hover")) dialog.close();
  };
});

function notice(message = "", type = "", percent = null) {
  $("#notice").hidden = !message;
  $("#notice").dataset.type = type;
  $("#message").textContent = message;
  $("#source").hidden = true;
  progress.hidden = type !== "busy";
  if (percent == null) progress.removeAttribute("value");
  else progress.value = percent;
}

function busy(value) {
  active = value;
  for (const el of form.querySelectorAll("input, select, button:not(#cancel)")) el.disabled = value;
  $("#cancel").hidden = !value;
  $("#cancel").disabled = false;
}

function changed() {
  $("#paste").hidden = Boolean(input.value);
  $("#clear").hidden = !input.value;
  if (!active) notice();
}
input.oninput = changed;
$("#paste").onclick = async () => {
  try {
    input.value = (await navigator.clipboard.readText()).trim();
    changed();
  } catch {
    notice("Paste your link using the keyboard or the device’s paste menu.");
  }
  input.focus();
};
$("#clear").onclick = () => {
  input.value = "";
  changed();
  input.focus();
};
function formatChanged() {
  const audio = form.elements.format.value === "audio";
  quality.hidden = audio;
  $("#mp3").hidden = !audio;
  if (!active) notice();
}
form.onchange = event => {
  if (event.target !== input) formatChanged();
};

async function api(path, data) {
  const response = await fetch("/api/" + path, data && {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(data)
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.message || "The desktop app rejected this request.");
  return result;
}

async function monitor() {
  while (true) {
    const job = await api("status");
    if (job.phase === "idle") return;
    if (job.phase === "done") return notice("Saved " + job.title + " in " + job.folder, "success");
    if (job.phase === "error") return notice(job.message, "error");
    if (job.phase === "cancelled") return notice("Download cancelled.");
    if (!active) busy(true);
    const title = (job.title || "").slice(0, 90);
    const speed = job.speed ? " · " + (job.speed / 1048576).toFixed(1) + " MB/s" : "";
    const percent = job.percent == null ? "" : " · " + Math.floor(job.percent) + "%";
    const text = job.phase === "starting" ? "Finding formats…" :
      (job.phase === "processing" ? "Processing " : "Downloading ") + title + percent + speed;
    notice($("#cancel").disabled ? "Stopping download…" : text, "busy", job.percent);
    await new Promise(resolve => setTimeout(resolve, 450));
  }
}

$("#cancel").onclick = async () => {
  if (!desktop) return controller?.abort();
  $("#cancel").disabled = true;
  try {
    await api("cancel", {});
  } catch {
    notice("Couldn’t cancel. Check that Dropframe is still running.", "error");
    $("#cancel").disabled = false;
  }
};

const types = new Map(Object.entries({
  "video/mp4": "mp4", "video/webm": "webm", "video/quicktime": "mov",
  "video/x-matroska": "mkv", "video/x-msvideo": "avi", "video/mpeg": "mpeg",
  "video/ogg": "ogv", "video/mp2t": "ts", "video/3gpp": "3gp", "video/x-flv": "flv",
  "video/x-m4v": "m4v", "video/x-ms-wmv": "wmv"
}));
const videoFile = /\.(mp4|m4v|webm|mov|mkv|avi|mpe?g|ogv|ts|3gp|flv|wmv)$/i;
const site = /(^|\.)(youtube\.com|youtu\.be|youtube-nocookie\.com|facebook\.com|fb\.watch|instagram\.com|vimeo\.com|tiktok\.com|twitter\.com|x\.com|twitch\.tv)$/i;

function openSource(url, message) {
  notice(message, "error");
  $("#source").href = url.href;
  $("#source").hidden = false;
}

// Keep browser memory bounded. The desktop engine streams larger files to disk.
async function direct(url, signal) {
  if (site.test(url.hostname) && !videoFile.test(url.pathname)) return show("setup");
  let response;
  try {
    response = await fetch(url, {signal, credentials:"omit", referrerPolicy:"no-referrer"});
  } catch (error) {
    if (signal.aborted) throw error;
    return openSource(url, "The browser couldn’t access the file. Try saving the original or use the desktop app.");
  }
  if (!response.ok) {
    await response.body?.cancel();
    return openSource(url, "The source returned HTTP " + response.status + ". Check the link or open the original.");
  }
  const type = response.headers.get("content-type")?.split(";")[0].toLowerCase();
  const part = new URL(response.url).pathname.split("/").pop();
  const ext = types.get(type) || (type === "application/octet-stream" && part.match(videoFile)?.[1]);
  if (!ext || !response.body) {
    await response.body?.cancel();
    return show("setup", "This link didn’t return a direct video file. Try the desktop app for video pages and streaming links.");
  }
  const limit = 512 * 1024 * 1024;
  const total = Number(response.headers.get("content-length"));
  const reader = response.body.getReader();
  const chunks = [];
  let received = 0;
  while (true) {
    const {done, value} = await reader.read();
    if (done) break;
    received += value.byteLength;
    if (Math.max(total, received) > limit) {
      await reader.cancel();
      return openSource(url, "For files over 512 MB, save the original or use the desktop app.");
    }
    chunks.push(value);
    notice("Downloading · " + (received / 1048576).toFixed(1) + " MB", "busy", total ? 100 * received / total : null);
  }
  if (!received) throw new Error("The file is empty.");
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob(chunks, {type}));
  const stem = part.replace(videoFile, "").replace(/[^a-z0-9_-]+/gi, " ").trim().slice(0, 100);
  link.download = (stem || "Dropframe") + "." + ext;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(link.href), 60000);
  notice("Sent " + link.download + " to your browser’s downloads.", "success");
}

function report(error) {
  if (error.name === "AbortError") return notice("Download cancelled.");
  const hint = desktop ? "Check that the desktop app is running, then reload this tab." :
    "Couldn’t finish downloading. Check your connection and try again.";
  notice(error instanceof TypeError ? hint : error.message, "error");
}

form.onsubmit = async event => {
  event.preventDefault();
  if (active) return;
  let url;
  try {
    url = new URL(input.value.trim());
    if (!["http:", "https:"].includes(url.protocol) || url.username || url.password) throw new Error();
  } catch {
    input.focus();
    return notice("Enter a valid HTTP or HTTPS video link.", "error");
  }
  const choice = form.elements.format.value === "audio" ? "audio" : quality.value;
  if (!desktop && choice !== "best") return show("setup");
  busy(true);
  notice("Connecting…", "busy");
  try {
    if (desktop) {
      await api("download", {url: url.href, quality: choice});
      await monitor();
    } else {
      controller = new AbortController();
      await direct(url, controller.signal);
      if ($("#notice").dataset.type === "busy") notice();
    }
  } catch (error) {
    report(error);
  } finally {
    busy(false);
  }
};
changed();
formatChanged();
if (desktop) monitor().catch(report).finally(() => busy(false));
