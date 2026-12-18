// Slide deck: shows one <section class="slide"> at a time. Keys: → / Space / PageDown next, ← / PageUp back,
// Home / End first / last. Click: right half next, left half back. The slide number is kept in the URL (#5).
(() => {
  const slides = [...document.querySelectorAll(".slide")];
  const count = document.getElementById("count");
  let i = Math.min(Math.max(parseInt(location.hash.slice(1), 10) - 1 || 0, 0), slides.length - 1);
  const show = (n) => {
    i = Math.min(Math.max(n, 0), slides.length - 1);
    slides.forEach((s, k) => s.classList.toggle("on", k === i));
    if (count) count.textContent = `${i + 1} / ${slides.length}`;
    history.replaceState(null, "", `#${i + 1}`);
  };
  document.addEventListener("keydown", (e) => {
    if (["ArrowRight", " ", "PageDown"].includes(e.key)) { e.preventDefault(); show(i + 1); }
    else if (["ArrowLeft", "PageUp"].includes(e.key)) { e.preventDefault(); show(i - 1); }
    else if (e.key === "Home") show(0);
    else if (e.key === "End") show(slides.length - 1);
  });
  document.addEventListener("click", (e) => {
    if (e.target.closest("a")) return;
    show(e.clientX > innerWidth / 2 ? i + 1 : i - 1);
  });
  show(i);
})();
