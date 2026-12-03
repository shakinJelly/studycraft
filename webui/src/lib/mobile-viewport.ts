/**
 * Mobile-browser viewport handling.
 *
 * The app is a fixed, non-scrolling shell (`#root` fills the viewport and
 * scrolling happens in inner containers). Mobile browsers break that model in
 * two ways:
 *
 * 1. The on-screen keyboard shrinks only the *visual* viewport. The layout
 *    viewport — and therefore `#root` — keeps its height, so the composer
 *    stays hidden behind the keyboard while iOS "helpfully" pans the page.
 * 2. iOS pans the page (visualViewport.offsetTop > 0) to reveal the focused
 *    field, sliding the header off-screen.
 *
 * Fix: on touch devices, track `window.visualViewport` and pin `#root` to the
 * visible height while the keyboard is up, then release it (back to the CSS
 * `100dvh`) when the keyboard closes. Android Chrome mostly handles this via
 * `interactive-widget=resizes-content` in the viewport meta; this handler is
 * the iOS Safari path and a fallback for browsers that ignore that hint.
 */

const KEYBOARD_MIN_OVERLAP_PX = 80;

export function installMobileViewport(): () => void {
  if (typeof window === "undefined") return () => {};
  const viewport = window.visualViewport;
  if (!viewport) return () => {};
  // Desktop browsers resize the layout viewport directly; only touch devices
  // need the keyboard workaround (and only they have an on-screen keyboard).
  if (!window.matchMedia?.("(pointer: coarse)").matches) return () => {};
  const root = document.getElementById("root");
  if (!root) return () => {};

  const update = () => {
    // Ignore pinch-zoom: the visual viewport shrinks but the keyboard is not
    // involved, and forcing heights while zoomed fights the browser.
    if (viewport.scale !== 1) return;
    const keyboardOverlap = window.innerHeight - viewport.height;
    if (keyboardOverlap > KEYBOARD_MIN_OVERLAP_PX) {
      root.style.height = `${Math.round(viewport.height)}px`;
      // Keep the shell pinned to the top of the visual viewport; iOS pans the
      // page to the focused field otherwise, pushing the header off-screen.
      if (viewport.offsetTop > 0) window.scrollTo(0, 0);
    } else if (root.style.height) {
      root.style.height = "";
    }
  };

  viewport.addEventListener("resize", update);
  viewport.addEventListener("scroll", update);
  update();
  return () => {
    viewport.removeEventListener("resize", update);
    viewport.removeEventListener("scroll", update);
    root.style.height = "";
  };
}
