// Render Lucide icons on load and after every HTMX swap.
function renderIcons() {
  if (window.lucide) window.lucide.createIcons();
}
document.addEventListener("DOMContentLoaded", renderIcons);
document.addEventListener("htmx:afterSwap", renderIcons);
