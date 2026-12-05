"""The site's one design system, put into every page at build time (owner 2026-12-05: "establish a compact design
system"; "consistent styling across Fade Tape, Books, position detail, history, and setup pages").

``templates/theme.css`` holds the tokens (colours, type, radii, motion) and the shared component polish. A page
template carries markers instead of colours of its own:

    <!--SGT-FONTS-->        the font links
    /*SGT-TOKENS*/          first thing in its <style>: tokens and base
    /*SGT-POLISH*/          last thing in its <style>: the shared components, over the page's own layout rules
    /*SGT-THEME-EARLY*/     a script in the head: the remembered light / dark choice, set before the first paint
    /*SGT-THEME-JS*/        in the page's script: the theme switch and the "built ... ago" helper

Presentation only: nothing here reads a ledger or touches a number. A template without a marker is left as it is.
"""
from __future__ import annotations

from pathlib import Path

CSS = Path(__file__).with_name("templates") / "theme.css"
FONTS = ('<link rel="preconnect" href="https://fonts.googleapis.com">\n'
         '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>\n'
         '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@500;600;700&'
         'family=IBM+Plex+Sans:wght@400;500;600&family=IBM+Plex+Mono:wght@400;500;600&display=swap">')
# Dark is the terminal's own look. "light" is remembered on this device only (no cookie, nothing sent anywhere).
EARLY = ('try { if (localStorage.getItem("sgt-theme") === "light") document.documentElement.dataset.theme = "light"; } '
         'catch (e) { /* storage blocked: the default look */ }')
JS = r'''
// --- shared by every page (sgt.ops.theme) ---
function sgtTheme() {                      // the light / dark switch; charts repaint through their own observers
  const root = document.documentElement, b = document.getElementById("theme-toggle");
  if (!b) return;
  const label = () => { const light = root.dataset.theme === "light"; b.textContent = light ? "Dark" : "Light";
    b.setAttribute("aria-label", "Switch to the " + (light ? "dark" : "light") + " look"); b.setAttribute("aria-pressed", String(light)); };
  label();
  b.addEventListener("click", () => { const light = root.dataset.theme !== "light";
    if (light) root.dataset.theme = "light"; else delete root.dataset.theme;
    try { localStorage.setItem("sgt-theme", light ? "light" : "dark"); } catch (e) { /* not remembered */ }
    label(); });
}
function sgtAge(iso) {                     // "3 h ago": how old this snapshot is. null when the time is unknown
  const t = Date.parse(iso || ""); if (!isFinite(t)) return null;
  const m = Math.max(0, Math.round((Date.now() - t) / 60000));
  return { minutes: m, text: m < 1 ? "just now" : m < 90 ? m + " min ago" : m < 2880 ? Math.round(m / 60) + " h ago" : Math.round(m / 1440) + " days ago" };
}
function sgtStamp(node, prefix, generated, iso) {   // the status pill: a snapshot's build time and age, never "live"
  if (!node) return;
  const age = sgtAge(iso);
  node.textContent = prefix + generated + (age ? " · " + age.text : "");
  const pill = node.closest(".status"); if (pill && age) pill.classList.toggle("old", age.minutes > 80 * 60);
}
'''


def parts() -> tuple[str, str]:
    """(tokens, polish) from the theme file."""
    text = CSS.read_text()
    tokens, polish = text.split("/* ==== POLISH ==== */", 1)
    return tokens.split("/* ==== TOKENS ==== */", 1)[1].strip(), polish.strip()


def apply(page: str) -> str:
    """``page`` with every marker it carries filled in. Markers are literal comments, so none can come from data:
    the data payload is put in after this (or is escaped JSON, where "/*" and "<!--" never open a comment)."""
    tokens, polish = parts()
    for marker, text in (("<!--SGT-FONTS-->", FONTS), ("/*SGT-TOKENS*/", tokens), ("/*SGT-POLISH*/", polish),
                         ("/*SGT-THEME-EARLY*/", EARLY), ("/*SGT-THEME-JS*/", JS)):
        page = page.replace(marker, text, 1)
    return page
