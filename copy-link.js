/* Copy buttons: <button data-copy="text">. The label reports the result, then returns.
   Vanilla, no deps, CSP-safe (script-src 'self'). */
(function () {
  "use strict";
  document.querySelectorAll("[data-copy]").forEach(function (button) {
    var label = button.textContent, timer;
    button.setAttribute("aria-live", "polite");
    function say(text) {
      button.textContent = text;
      clearTimeout(timer);
      timer = setTimeout(function () { button.textContent = label; }, 1800);
    }
    button.addEventListener("click", function () {
      if (!navigator.clipboard) { say("Copying isn't available"); return; }
      navigator.clipboard.writeText(button.dataset.copy).then(
        function () { say("Copied"); },
        function () { say("Couldn't copy"); });
    });
  });
})();
